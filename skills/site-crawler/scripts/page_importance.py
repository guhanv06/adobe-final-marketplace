#!/usr/bin/env python3
"""
page_importance.py — Deterministic Page Importance Scoring & Semantic Page Type Inference.

Calculates Page Importance Score using observable evidence:
  - Link Importance (location: nav/header vs main content vs footer)
  - Navigation / Inbound Frequency (internal link counts, site-wide navigation presence)
  - Semantic Page Type Inference (Homepage, Product, Service, Pricing, About, Contact,
    Documentation, Blog/article, Event, Careers, Category/listing, Landing, Other/unknown)
  - Crawl Depth (graduated proximity to root without dominating)
  - Content Signals (title quality, H1 heading, Schema.org types, text richness)

Guarantees:
  - Explainable: outputs importance_score and human-readable importance_signals.
  - Deterministic: stable calculations and tie-breaking.
  - Generic: no hardcoded brand names or mandatory URL paths.
  - Fair: legitimate short pages (e.g. Contact) are not penalized for concise text.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse
from bs4 import BeautifulSoup


PAGE_TYPE_PRIORITY = {
    "Homepage": 100,
    "Pricing": 95,
    "Product": 90,
    "Service": 88,
    "Contact": 85,
    "About": 82,
    "Documentation": 80,
    "Category/listing": 75,
    "Careers": 70,
    "Event": 68,
    "Landing": 65,
    "Blog/article": 50,
    "Other/unknown": 40,
}


def extract_schema_types(json_ld_blocks: list) -> set[str]:
    """Extract all @type strings from JSON-LD blocks."""
    types = set()
    if not json_ld_blocks:
        return types
    for block in json_ld_blocks:
        if isinstance(block, dict):
            t = block.get("@type")
            if isinstance(t, str):
                types.add(t)
            elif isinstance(t, list):
                types.update(t)
            for node in block.get("@graph", []):
                if isinstance(node, dict):
                    nt = node.get("@type")
                    if isinstance(nt, str):
                        types.add(nt)
                    elif isinstance(nt, list):
                        types.update(nt)
    return types


def is_search_or_query_page(
    url: str,
    title: str = "",
    h1_list: list[str] | None = None,
    visible_text_sample: str = ""
) -> bool:
    """
    Detect search-result and query-parameterized listing pages generically.
    Requires strong signals, or supporting signals corroborated by title/H1/content.
    Strong signals:
      - search=, q=, query= in query string
      - /search, /results, /search-results, /find in path
      - "Search Results", "Results for", "Showing results" in title or H1
    Supporting signals (s=, filter=, sort=, p=):
      - Require corroborating search/filter/results semantic terms in title, H1, or content.
    """
    p_url = urlparse(url)
    q_lower = p_url.query.lower()
    path_lower = p_url.path.lower().rstrip("/")
    t_lower = (title or "").lower()
    h1_lower = " ".join((h or "").lower() for h in (h1_list or []))
    sample_lower = (visible_text_sample or "").lower()[:500]

    # Strong search query parameters: search=, q=, query=
    if re.search(r'(?:^|[&?])(?:search|q|query)=', q_lower):
        return True

    # Strong path patterns: /search, /results, /find, /search-results
    path_segs = [s for s in path_lower.split("/") if s]
    if any(s in ("search", "search-results", "results", "find") for s in path_segs):
        return True

    # Strong title/H1 patterns
    search_text_patterns = (
        "search results", "results for", "search for", "showing results", "no results found"
    )
    if any(pat in t_lower or pat in h1_lower for pat in search_text_patterns):
        return True

    # Supporting signals: s=, filter=, sort=, p= require corroboration
    if re.search(r'(?:^|[&?])(?:s|filter|sort)=', q_lower):
        if any(w in t_lower or w in h1_lower or w in sample_lower for w in ("search", "results", "filter", "sort by", "items found")):
            return True

    return False


def is_utility_or_transactional(
    url: str,
    title: str = "",
    h1_list: list[str] | None = None
) -> bool:
    """Identify utility, transactional, cart, checkout, account, or auth pages."""
    p_url = urlparse(url)
    path_lower = p_url.path.lower().rstrip("/")
    path_segs = set(s for s in path_lower.split("/") if s)
    utility_keywords = {
        "bag", "cart", "basket", "checkout", "account", "login", "signin",
        "sign-in", "signup", "sign-up", "register", "auth", "order", "orders",
        "order-status", "order-lookup", "order-history", "tracking", "returns",
        "billing", "invoice", "profile", "settings", "preferences", "wishlist", "password",
        "dashboard", "user"
    }
    if path_segs & utility_keywords or any(
        f"/{k}" in path_lower for k in (
            "/bag", "/cart", "/basket", "/checkout", "/account", "/login", "/signin", "/auth", "/order", "/user", "/dashboard"
        )
    ):
        return True

    t_lower = (title or "").lower()
    h1_lower = " ".join((h or "").lower() for h in (h1_list or []))
    combined_t = f"{t_lower} {h1_lower}"
    if any(w in combined_t for w in (
        "shopping bag", "shopping cart", "your cart", "your bag", "checkout",
        "sign in", "log in", "your account", "my account", "order status",
        "find your order", "track your order", "view order", "my order", "your order"
    )):
        return True

    return False


def infer_page_type(
    url: str,
    start_url: str = "",
    title: str = "",
    h1_list: list[str] | None = None,
    headings: list[dict] | None = None,
    anchor_texts: list[str] | None = None,
    json_ld_blocks: list[dict] | None = None,
    soup: BeautifulSoup | None = None,
    visible_text_sample: str = ""
) -> tuple[str, list[str]]:
    """
    Infer semantic page type from combined observable signals.
    Does NOT require specific URL patterns (e.g. /pricing or /product).
    Returns (page_type, signals_used).
    """
    signals: list[str] = []
    p_url = urlparse(url)
    path = p_url.path.lower().rstrip("/")
    start_path = urlparse(start_url).path.lower().rstrip("/") if start_url else ""

    title_lower = (title or "").lower()
    h1_combined = " ".join((h or "").lower() for h in (h1_list or []))
    anchors_combined = " ".join((a or "").lower() for a in (anchor_texts or []))
    schema_types = extract_schema_types(json_ld_blocks or [])

    # Check for search/query pages first (must not inherit homepage/about roles)
    if is_search_or_query_page(url, title=title, h1_list=h1_list, visible_text_sample=visible_text_sample):
        signals.append("search or query-parameterized listing")
        return "Category/listing", signals

    # Check for utility/transactional pages (must not inherit primary brand roles)
    if is_utility_or_transactional(url, title=title, h1_list=h1_list):
        signals.append("utility or transactional page")
        return "Other/unknown", signals

    # Combine text signals for searching
    combined_headings = h1_combined
    if headings:
        combined_headings += " " + " ".join(h.get("text", "").lower() for h in headings if isinstance(h, dict))

    # 1. Homepage: Requires clean root path without query parameters or search semantics
    is_root_path = (path == "" or path == "/" or path == start_path or path in ("/index.html", "/index.php", "/home"))
    if is_root_path:
        if not p_url.query:
            signals.append("URL path matches site root / homepage")
            return "Homepage", signals
        else:
            signals.append("parameterized query variant of root path")
            return "Other/unknown", signals

    # 2. Check for Blog / Article Context first to prevent /blog/product-launch from becoming a Product page
    blog_prefixes = ("/blog", "/article", "/articles", "/news", "/posts", "/insights")
    is_blog_path = any(path == k or path.startswith(k + "/") or f"{k}/" in path for k in blog_prefixes)
    has_date_path = bool(re.search(r'/(?:19|20)\d{2}(?:/\d{1,2})?/[a-z0-9_-]+', path))
    has_blog_schema = any(st in schema_types for st in ("BlogPosting", "Article", "NewsArticle", "TechArticle"))
    if (is_blog_path or has_date_path) and not any(st in schema_types for st in ("Product", "Offer")):
        signals.append("path or date pattern indicates blog/article content")
        return "Blog/article", signals
    if has_blog_schema and not any(st in schema_types for st in ("Product", "Offer")):
        signals.append(f"Schema.org article type ({', '.join(schema_types & {'BlogPosting', 'Article', 'NewsArticle'})})")
        return "Blog/article", signals

    # 3. Pricing
    pricing_schemas = {"Offer", "AggregateOffer", "PriceSpecification"}
    pricing_terms = ("pricing", "plans", "pricing plans", "pricing & plans", "subscription", "choose your plan", "cost", "rates", "membership")
    has_pricing_schema = bool(schema_types & pricing_schemas)
    has_pricing_anchor = any(t in anchors_combined for t in ("pricing", "plans", "pricing & plans", "cost", "subscription"))
    has_pricing_title = any(t in title_lower for t in ("pricing", "plans", "subscription", "cost", "membership"))
    has_pricing_heading = any(t in combined_headings for t in ("pricing", "plans", "choose your plan", "subscription", "packages"))
    has_pricing_url = any(k in path for k in ("/pricing", "/plans", "/cost", "/subscription", "/rates"))

    # Multi-signal evaluation for Pricing (does NOT require /pricing/)
    pricing_evidence_count = sum([has_pricing_schema, has_pricing_anchor, has_pricing_title, has_pricing_heading, has_pricing_url])
    if pricing_evidence_count >= 2 or has_pricing_schema or (has_pricing_title and has_pricing_heading):
        if has_pricing_schema:
            signals.append("pricing/offer schema detected")
        if has_pricing_title or has_pricing_heading:
            signals.append("title/headings indicate pricing and plans")
        if has_pricing_anchor:
            signals.append("anchor text references pricing")
        return "Pricing", signals

    # 3b. Utility / Transactional / Account / Authentication pages
    # Ensure shopping bags, carts, checkout, account, and auth pages do not become Product/Service pages
    path_segments = [s for s in path.split("/") if s]
    utility_segment_keywords = {
        "bag", "cart", "basket", "checkout", "account", "login", "signin",
        "sign-in", "signup", "sign-up", "register", "auth", "order", "orders", "order-status",
        "order-lookup", "order-history", "tracking", "returns", "billing", "invoice",
        "profile", "settings", "preferences", "wishlist", "search", "password"
    }
    is_utility_path = bool(set(path_segments) & utility_segment_keywords) or any(
        f"/{k}" in path for k in ("/bag", "/cart", "/basket", "/checkout", "/account", "/login", "/signin", "/auth", "/order")
    )
    is_utility_title = any(
        w in title_lower for w in (
            "shopping bag", "shopping cart", "your cart", "your bag", "checkout",
            "sign in", "log in", "create account", "your account", "my account",
            "order status", "find your order", "track your order", "view order",
            "order tracking", "my order", "your order", "user profile"
        )
    )
    if (is_utility_path or is_utility_title) and not (schema_types & pricing_schemas):
        signals.append("utility/transactional page structure (cart/bag/account/auth)")
        return "Other/unknown", signals

    # 4. Product
    product_schemas = {"Product", "IndividualProduct", "ProductGroup", "ProductModel"}
    has_product_schema = bool(schema_types & product_schemas)
    has_product_terms = any(w in title_lower or w in combined_headings for w in ("features", "specifications", "add to cart", "buy now", "in stock", "order now"))
    has_product_anchor = any(w in anchors_combined for w in ("product", "products", "shop", "catalog", "buy"))
    has_product_url = any(k in path for k in ("/product", "/products", "/item", "/shop", "/store", "/catalog"))

    if has_product_schema:
        signals.append("Product schema detected")
        return "Product", signals
    if (has_product_terms and has_product_anchor) or (has_product_url and (has_product_terms or has_product_anchor)):
        signals.append("title, headings, and anchor indicate product offering")
        return "Product", signals
    if has_product_url and not any(k in path for k in ("/blog", "/article", "/news")):
        signals.append("product path structure")
        return "Product", signals

    # 5. Service
    service_schemas = {"Service", "ProfessionalService", "FinancialService"}
    has_service_schema = bool(schema_types & service_schemas)
    has_service_terms = any(w in title_lower or w in combined_headings for w in ("our services", "solutions", "what we do", "consulting", "offerings"))
    has_service_url = any(k in path for k in ("/service", "/services", "/solutions", "/offerings"))
    if has_service_schema or (has_service_terms and any(k in path for k in ("/service", "/solutions", "/offerings"))):
        signals.append("service offering indicated by schema or headings")
        return "Service", signals
    if has_service_url and not any(k in path for k in ("/blog", "/article")):
        signals.append("services path structure")
        return "Service", signals

    # 6. Contact
    contact_schemas = {"ContactPage", "ContactPoint"}
    has_contact_schema = bool(schema_types & contact_schemas)
    has_contact_terms = any(w in title_lower or w in combined_headings or w in anchors_combined for w in ("contact", "contact us", "reach us", "get in touch", "support", "help desk"))
    has_contact_url = any(k in path for k in ("/contact", "/reach-us", "/get-in-touch", "/support", "/help-center", "/help"))
    if has_contact_schema or (has_contact_terms and has_contact_url) or (has_contact_terms and "contact" in title_lower):
        signals.append("contact orientation indicated by schema, headings, or path")
        return "Contact", signals
    if has_contact_url:
        signals.append("contact path structure")
        return "Contact", signals

    # 7. About
    about_schemas = {"AboutPage"}
    has_about_schema = bool(schema_types & about_schemas)
    has_about_terms = any(w in title_lower or w in combined_headings or w in anchors_combined for w in ("about", "about us", "who we are", "our story", "company info", "our team", "leadership", "mission"))
    has_about_url = any(k in path for k in ("/about", "/who-we-are", "/our-story", "/company", "/team", "/mission", "/leadership"))
    if has_about_schema or (has_about_terms and has_about_url) or (has_about_terms and "about" in title_lower):
        signals.append("about/company profile indicated by schema, headings, or path")
        return "About", signals
    if has_about_url:
        signals.append("about path structure")
        return "About", signals

    # 8. Documentation
    doc_schemas = {"TechArticle", "APIReference"}
    has_doc_schema = bool(schema_types & doc_schemas)
    has_doc_terms = any(w in title_lower or w in combined_headings for w in ("documentation", "docs", "api reference", "developer guide", "user guide", "quickstart", "sdk"))
    has_doc_url = any(k in path for k in ("/docs", "/documentation", "/api", "/developers", "/guide", "/reference", "/quickstart"))
    if has_doc_schema or (has_doc_terms and has_doc_url) or (has_doc_terms and "documentation" in title_lower):
        signals.append("documentation/developer guide indicated by headings, schema, or path")
        return "Documentation", signals
    if has_doc_url:
        signals.append("documentation path structure")
        return "Documentation", signals

    # 9. Careers
    if "JobPosting" in schema_types or any(k in path for k in ("/careers", "/jobs", "/work-with-us", "/openings")) or any(w in title_lower for w in ("careers", "jobs", "open positions")):
        signals.append("careers/openings indicated by schema or content")
        return "Careers", signals

    # 10. Event
    if "Event" in schema_types or any(k in path for k in ("/event", "/events", "/webinar", "/webinars", "/conference")) or "webinar" in title_lower:
        signals.append("events/webinars indicated by schema or content")
        return "Event", signals

    # 11. Category / Listing Hub
    segments = [s for s in path.split("/") if s]
    if len(segments) == 1 and segments[0] in ("catalog", "categories", "shop", "products", "services", "solutions", "resources"):
        signals.append("top-level category hub")
        return "Category/listing", signals

    # 12. Landing Page
    if any(k in path for k in ("/landing", "/get-started", "/try-now", "/demo", "/signup")) or "landing" in title_lower:
        signals.append("landing page or conversion flow indicated")
        return "Landing", signals

    # 13. Blog / Article (secondary check)
    if any(w in anchors_combined or w in title_lower for w in ("blog", "articles", "news")):
        signals.append("blog/news indicator in title or anchor")
        return "Blog/article", signals

    signals.append("unclassified general content")
    return "Other/unknown", signals


def compute_page_importance(
    url: str,
    page_type: str,
    depth: int = 1,
    inbound_count: int = 1,
    nav_count: int = 0,
    footer_count: int = 0,
    body_count: int = 0,
    title: str = "",
    h1_list: list[str] | None = None,
    schema_types: set[str] | None = None,
    visible_text_length: int = 0,
    is_leaf: bool = False,
    is_repetitive: bool = False
) -> tuple[int, list[str]]:
    """
    Deterministic Page Importance Score (0 to 100) and explainable signals.

    Components:
      1. Depth & Base Proximity (0–20 pts)
      2. Link Location Context (0–25 pts)
      3. Inbound Link Frequency (0–15 pts)
      4. Semantic Page Type Importance (0–30 pts)
      5. Content Signals & Richness (0–15 pts)
      6. Leaf / Repetitive Dampener (-10 pts)
    """
    signals: list[str] = []
    score = 0.0

    # 1. Depth & Base Proximity (0–20 pts)
    if depth == 0:
        score += 20.0
        signals.append("root level (depth 0)")
    elif depth == 1:
        score += 15.0
        signals.append("shallow crawl depth (depth 1)")
    elif depth == 2:
        score += 10.0
        signals.append("moderate crawl depth (depth 2)")
    elif depth == 3:
        score += 5.0
        signals.append("crawl depth 3")
    else:
        score += 2.0
        signals.append(f"deep crawl depth (depth {depth})")

    # 2. Link Location Context (0–25 pts)
    if nav_count > 0:
        score += 18.0
        signals.append("linked from primary navigation")
        if nav_count >= 2:
            score += 4.0
            signals.append("present across multiple navigation menus")
    elif body_count > 0:
        score += 10.0
        signals.append("linked from main body content")
    elif footer_count > 0:
        score += 3.0
        signals.append("linked from footer")

    # 3. Inbound Link Frequency (0–15 pts)
    if inbound_count >= 5:
        score += 15.0
        signals.append(f"frequently linked internally ({inbound_count} inbound links)")
    elif inbound_count >= 3:
        score += 10.0
        signals.append(f"multiple internal links ({inbound_count} inbound links)")
    elif inbound_count == 2:
        score += 5.0
        signals.append("2 inbound links")
    else:
        score += 2.0
        signals.append("1 inbound link")

    # 4. Semantic Page Type Importance (0–30 pts)
    type_scores = {
        "Homepage": (30.0, "site homepage"),
        "Pricing": (26.0, "pricing/plans content indicated by evidence"),
        "Product": (24.0, "product offering content indicated by evidence"),
        "Service": (22.0, "service offering content indicated by evidence"),
        "Contact": (20.0, "contact/support destination"),
        "About": (18.0, "company about/profile page"),
        "Documentation": (16.0, "documentation/guide page"),
        "Category/listing": (14.0, "category/catalog hub page"),
        "Careers": (12.0, "careers page"),
        "Event": (10.0, "events page"),
        "Landing": (10.0, "landing page"),
        "Blog/article": (4.0, "individual article/blog post"),
        "Other/unknown": (3.0, "unclassified page"),
    }
    pt_score, pt_msg = type_scores.get(page_type, (3.0, "general page"))
    score += pt_score
    signals.append(pt_msg)

    # 5. Content Signals & Richness (0–15 pts)
    # Title quality
    if title and len(title.strip()) >= 5:
        clean_title = title.strip()
        if not any(bp in clean_title.lower() for bp in ("untitled", "default", "blank", "placeholder")):
            score += 4.0
            signals.append(f"descriptive title: '{clean_title[:35]}'")

    # H1 presence
    if h1_list and any(len(h.strip()) > 2 for h in h1_list):
        score += 4.0
        signals.append("clear H1 heading present")

    # Schema.org structured data detected
    if schema_types and bool(schema_types & {"Organization", "Product", "Service", "Offer", "LocalBusiness", "ContactPage", "AboutPage", "Article", "Event"}):
        score += 4.0
        detected = list(schema_types & {"Organization", "Product", "Service", "Offer", "LocalBusiness", "ContactPage", "AboutPage", "Article", "Event"})
        signals.append(f"Schema.org {detected[0]} detected")

    # Visible text richness (fairness: contact page not penalized)
    if visible_text_length >= 500:
        score += 3.0
        signals.append(f"rich text content ({visible_text_length} chars)")
    elif page_type == "Contact":
        score += 3.0
        signals.append("standard concise contact page")
    elif visible_text_length >= 100:
        score += 1.0

    # 6. Leaf / Repetitive Dampener
    if (is_leaf or is_repetitive) and page_type in ("Blog/article", "Other/unknown"):
        score -= 10.0
        signals.append("repetitive leaf dampener")

    # 7. Search / Utility Dampener
    if is_search_or_query_page(url, title=title, h1_list=h1_list) or is_utility_or_transactional(url, title=title, h1_list=h1_list):
        score -= 15.0
        signals.append("search or utility page dampener")

    final_score = int(min(100, max(5, round(score))))
    return final_score, signals
