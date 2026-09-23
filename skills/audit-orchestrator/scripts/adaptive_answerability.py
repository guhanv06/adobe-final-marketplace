#!/usr/bin/env python3
"""
adaptive_answerability.py — Adaptive AI Agent Answerability Engine.

Measures:
    "Can an AI agent reasonably find and answer important questions about
     this website from the content that was successfully crawled?"

Core Features:
1. Deterministic site capability detection (multi-signal inference).
2. Adaptive question generation based on detected capabilities (5–12 compact questions).
3. Representative page selection prioritizing Phase 10A Page Importance and structured data.
4. Explainable classification: Supported, Weakly supported, Conflicting, Not found.
5. Evidence-driven confidence with coverage awareness.
6. Zero reliance on hardcoded single keywords; false-positive protections.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse


PRICE_REGEX = re.compile(
    r'(?:[\$€£¥₹]\s*\d+(?:[.,]\d{2})?|\b\d+(?:[.,]\d{2})?\s*(?:USD|EUR|GBP|INR|CAD|AUD)\b|\b\d+\s*/\s*(?:mo|month|yr|year)\b)',
    re.IGNORECASE
)
EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b')
PHONE_REGEX = re.compile(r'(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b')


def extract_all_schema_types(pages: list[dict]) -> set[str]:
    """Extract all @type values from JSON-LD across all snapshot pages."""
    types = set()
    for p in pages:
        for block in p.get("json_ld", []):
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


def detect_site_capabilities(snapshot: dict) -> list[str]:
    """
    Deterministically detect site capabilities from combined observable evidence:
    - Phase 10A page types
    - Schema.org types
    - Page titles & H1 headings
    - URLs & metadata
    - Visible text & domain context
    """
    pages = snapshot.get("pages", [])
    if not pages:
        return ["identity"]

    all_schema_types = extract_all_schema_types(pages)
    page_types = {p.get("page_type") for p in pages if p.get("page_type")}
    all_urls = [p.get("url", "").lower() for p in pages]
    start_url = snapshot.get("crawl_meta", {}).get("start_url", "")
    domain = urlparse(start_url).netloc.lower() if start_url else ""

    capabilities = ["identity"]  # Base capability always present

    # 1. Products
    has_product_schema = bool(all_schema_types & {"Product", "IndividualProduct", "ProductGroup", "ProductModel", "SoftwareApplication"})
    has_product_page = "Product" in page_types
    has_product_content = False
    if not has_product_schema and not has_product_page:
        for p in pages:
            if p.get("page_type") in ("Blog/article", "Documentation"):
                continue
            h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
            if any(term in h_text for term in ("features", "specifications", "buy now", "add to cart", "in stock", "our products")):
                has_product_content = True
                break
    if has_product_schema or has_product_page or has_product_content:
        capabilities.append("products")

    # 2. Services
    has_service_schema = bool(all_schema_types & {"Service", "ProfessionalService", "FinancialService"})
    has_service_page = "Service" in page_types
    has_service_content = False
    if not has_service_schema and not has_service_page:
        for p in pages:
            if p.get("page_type") in ("Blog/article", "Documentation"):
                continue
            h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
            if any(term in h_text for term in ("our services", "consulting services", "professional services", "client solutions")):
                has_service_content = True
                break
    if has_service_schema or has_service_page or has_service_content:
        capabilities.append("services")

    # 3. Pricing
    has_pricing_schema = bool(all_schema_types & {"Offer", "AggregateOffer", "PriceSpecification"})
    has_price_range = any(
        isinstance(b, dict) and bool(b.get("priceRange"))
        for p in pages for b in p.get("json_ld", [])
    )
    has_pricing_page = "Pricing" in page_types
    has_pricing_content = False
    if not has_pricing_schema and not has_price_range and not has_pricing_page:
        for p in pages:
            if p.get("page_type") in ("Blog/article", "Documentation"):
                continue
            h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
            v_text = p.get("visible_text_sample", "").lower()
            if any(term in h_text for term in ("choose your plan", "pricing plans", "subscription tiers", "rates & plans")) or \
               (PRICE_REGEX.search(v_text) and any(term in v_text for term in ("per month", "/mo", "/month", "billed annually"))):
                has_pricing_content = True
                break
    if has_pricing_schema or has_price_range or has_pricing_page or has_pricing_content:
        capabilities.append("pricing")

    # 4. Location
    has_address_schema = any(
        isinstance(b, dict) and bool(b.get("address"))
        for p in pages for b in p.get("json_ld", [])
    )
    has_local_biz = bool(all_schema_types & {"LocalBusiness", "PostalAddress", "Place"})
    has_address_text = any(
        re.search(r'\b\d{1,5}\s+[A-Za-z0-9\s,]{3,40}\b(?:Street|St|Avenue|Ave|Road|Rd|Blvd|Drive|Dr|Way|Lane|CA|NY|TX|UK|India)\b', p.get("visible_text_sample", ""), re.IGNORECASE)
        for p in pages if p.get("page_type") in ("Contact", "About", "Homepage")
    )
    if has_address_schema or has_local_biz or has_address_text:
        capabilities.append("location")

    # 5. Contact
    has_contact_page = "Contact" in page_types or any("/contact" in u for u in all_urls)
    has_contact_schema = bool(all_schema_types & {"ContactPoint", "ContactPage"})
    has_contact_details = any(
        EMAIL_REGEX.search(p.get("visible_text_sample", "")) or PHONE_REGEX.search(p.get("visible_text_sample", ""))
        for p in pages
    )
    if has_contact_page or has_contact_schema or has_contact_details:
        capabilities.append("contact")

    # 6. Education
    edu_schemas = {"CollegeOrUniversity", "EducationalOrganization", "Course", "EducationalOccupationalProgram", "HighSchool", "MiddleSchool", "ElementarySchool"}
    has_edu_schema = bool(all_schema_types & edu_schemas)
    is_edu_domain = domain.endswith(".edu") or domain.endswith(".ac.uk") or ".edu." in domain
    has_edu_content = False
    for p in pages:
        h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
        v_text = p.get("visible_text_sample", "").lower()
        if any(w in h_text or w in v_text for w in ("admissions", "curriculum", "degree programs", "undergraduate", "postgraduate", "faculty of")):
            has_edu_content = True
            break
    if has_edu_schema or is_edu_domain or has_edu_content:
        capabilities.append("education")

    # 7. Hospitality / Restaurant
    hosp_schemas = {"Restaurant", "FoodEstablishment", "Hotel", "Motel", "LodgingBusiness", "Resort", "Bakery", "BarOrPub", "CafeOrCoffeeShop", "FastFoodRestaurant", "Menu", "MenuItem"}
    has_hosp_schema = bool(all_schema_types & hosp_schemas)
    has_hosp_content = False
    for p in pages:
        h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
        v_text = p.get("visible_text_sample", "").lower()
        if any(w in h_text for w in ("our menu", "dining menu", "dinner menu", "lunch menu", "guest rooms", "room reservations")) or \
           (any(w in v_text for w in ("appetizers", "entrees", "desserts", "wine list")) and has_price_range):
            has_hosp_content = True
            break
    if has_hosp_schema or has_hosp_content:
        capabilities.append("hospitality")

    # 8. Healthcare
    health_schemas = {"Hospital", "MedicalClinic", "MedicalOrganization", "Physician", "Dentist", "MedicalSpecialty", "MedicalProcedure"}
    has_health_schema = bool(all_schema_types & health_schemas)
    has_health_content = False
    for p in pages:
        h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
        if any(w in h_text for w in ("clinical specialties", "medical services", "patient care", "physicians & doctors", "find a doctor")):
            has_health_content = True
            break
    if has_health_schema or has_health_content:
        capabilities.append("healthcare")

    # 9. Events
    event_schemas = {"Event", "BusinessEvent", "ConferenceEvent", "ExhibitionEvent", "Festival", "PublicationEvent", "SaleEvent"}
    has_event_schema = bool(all_schema_types & event_schemas)
    has_event_page = "Event" in page_types or any("/event" in u or "/conference" in u for u in all_urls)
    has_event_content = False
    for p in pages:
        h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
        if any(w in h_text for w in ("upcoming events", "conference schedule", "event agenda", "keynote speakers", "register for event")):
            has_event_content = True
            break
    if has_event_schema or (has_event_page and has_event_content):
        capabilities.append("events")

    # 10. Careers
    career_schemas = {"JobPosting", "OccupationalExperienceRequirements"}
    has_career_schema = bool(all_schema_types & career_schemas)
    has_career_page = "Careers" in page_types or any(pat in u for u in all_urls for pat in ("/careers", "/jobs", "/work-with-us"))
    has_career_content = False
    for p in pages:
        h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
        if any(w in h_text for w in ("open positions", "job openings", "join our team", "careers at", "we are hiring")):
            has_career_content = True
            break
    if has_career_schema or (has_career_page and has_career_content):
        capabilities.append("careers")

    # 11. Documentation
    doc_schemas = {"TechArticle", "APIReference"}
    has_doc_schema = bool(all_schema_types & doc_schemas)
    has_doc_page = "Documentation" in page_types or any("/docs" in u or "/documentation" in u for u in all_urls)
    has_doc_content = False
    for p in pages:
        h_text = " ".join(h.get("text", "").lower() for h in p.get("headings", []) if isinstance(h, dict))
        if any(w in h_text for w in ("api reference", "developer guide", "quickstart", "getting started", "sdk documentation")):
            has_doc_content = True
            break
    if has_doc_schema or (has_doc_page and has_doc_content):
        capabilities.append("documentation")

    # 12. Content / Articles
    article_schemas = {"BlogPosting", "Article", "NewsArticle", "NewsMediaOrganization"}
    has_article_schema = bool(all_schema_types & article_schemas)
    has_article_page = "Blog/article" in page_types or any("/blog" in u or "/news" in u for u in all_urls)
    if has_article_schema or has_article_page:
        capabilities.append("content_articles")

    return list(dict.fromkeys(capabilities))


def locations_compatible(loc1: str, loc2: str) -> bool:
    """Check whether two address strings are corroborating rather than conflicting."""
    t1 = {w for w in re.findall(r'\b[a-zA-Z]{3,}\b', loc1.lower())}
    t2 = {w for w in re.findall(r'\b[a-zA-Z]{3,}\b', loc2.lower())}
    common_words = {"street", "avenue", "road", "drive", "lane", "boulevard", "suite", "floor", "building", "box", "post"}
    t1 -= common_words
    t2 -= common_words
    return bool(t1 & t2)


def evaluate_adaptive_answerability(snapshot: dict, findings: list[dict] | None = None) -> list[dict]:
    """
    Evaluate AI Agent Answerability across baseline questions and adaptive questions
    generated from detected site capabilities.
    """
    pages = snapshot.get("pages", [])
    meta = snapshot.get("crawl_meta", {})
    start_url = meta.get("start_url", "")
    pages_crawled = meta.get("pages_crawled", len(pages))
    crawl_timeout_hit = meta.get("crawl_timeout_hit", False)
    findings = findings or []

    # Coverage caveat for low crawl depth/timeout/partial crawl
    pages_discovered = meta.get("pages_discovered", pages_crawled)
    is_partial_crawl = pages_crawled < pages_discovered or meta.get("pages_skipped", 0) > 0
    coverage_caveat = ""
    if pages_crawled <= 1 or crawl_timeout_hit:
        coverage_caveat = f" (Note: crawl coverage was limited to {pages_crawled} page(s); unobserved pages may contain additional information)."
    elif is_partial_crawl:
        coverage_caveat = f" (Note: partial crawl sample of {pages_crawled} of {pages_discovered} discovered pages; uncrawled pages may contain this information)."

    # Sort pages by Phase 10A importance score to prioritize best evidence sources
    sorted_pages = sorted(pages, key=lambda p: (p.get("importance_score", 0), p.get("visible_text_length", 0)), reverse=True)

    homepage = next(
        (p for p in sorted_pages if p.get("url") == start_url or p.get("final_url") == start_url),
        sorted_pages[0] if sorted_pages else None
    )

    capabilities = detect_site_capabilities(snapshot)

    # ── 1. Question 1: What does this company do? (Identity) ───────────────────
    about_pages = [p for p in sorted_pages if p.get("page_type") == "About" or "/about" in p.get("url", "").lower()]

    # Check Organization schema description first (highest fidelity for organizational purpose)
    org_desc = ""
    org_src = ""
    for p in sorted_pages:
        for b in p.get("json_ld", []):
            if isinstance(b, dict):
                b_type = b.get("@type", "")
                types = b_type if isinstance(b_type, list) else [b_type]
                if any(t in ("Organization", "Corporation", "NGO", "GovernmentOrganization", "EducationalOrganization") for t in types):
                    d_val = str(b.get("description") or "").strip()
                    if len(d_val) > 20:
                        org_desc = d_val
                        org_src = p.get("url", start_url)
                        break
        if org_desc:
            break

    about_desc = ""
    about_src = ""
    if about_pages:
        about_desc = (about_pages[0].get("meta_description") or about_pages[0].get("visible_text_sample") or "").strip()
        about_src = about_pages[0].get("url", "")

    hp_desc = (homepage.get("meta_description") or "").strip() if homepage else ""

    def is_marketing_announcement_copy(text: str) -> bool:
        t = text.strip().lower()
        starters = (
            "introducing ", "announcing ", "pre-order ", "pre order ",
            "shop the new ", "discover the new ", "meet the new ",
            "explore the all-new ", "now available", "available now",
            "order the new ", "buy the new "
        )
        return any(t.startswith(s) for s in starters) or "introducing the " in t or "announcing the " in t

    def is_vague_or_ambiguous_copy(text: str) -> bool:
        t = text.strip().lower()
        if len(t) < 25:
            return True
        generic_starters = ("welcome to ", "the official site of ", "home of ", "official website of ")
        return any(t.startswith(s) for s in generic_starters)

    q1 = {
        "question": "What does this company do?",
        "category": "identity",
        "status": "Not found",
        "confidence": "low",
        "evidence": f"No clear company summary or description found across crawled pages.{coverage_caveat}",
        "sources": [],
        "evidence_details": []
    }

    if org_desc:
        q1["status"] = "Supported"
        q1["confidence"] = "high"
        q1["evidence"] = f"Declared purpose: '{org_desc[:180]}...'"
        q1["sources"] = [org_src]
        q1["evidence_details"] = [{"url": org_src, "reason": "Declared purpose in Organization schema"}]
    elif about_desc and len(about_desc) > 30:
        q1["status"] = "Supported"
        q1["confidence"] = "high"
        q1["evidence"] = f"Identified on About page ({about_src}): '{about_desc[:150]}...'"
        q1["sources"] = [about_src]
        q1["evidence_details"] = [{"url": about_src, "reason": "Declared company background on About page"}]
    elif hp_desc and len(hp_desc) > 25:
        src_url = homepage.get("url", start_url)
        if is_marketing_announcement_copy(hp_desc):
            q1["status"] = "Weakly supported"
            q1["confidence"] = "medium"
            q1["evidence"] = f"Inferred from homepage promotional announcement: '{hp_desc[:180]}' (organizational purpose or mission was not explicitly declared)."
            q1["sources"] = [src_url]
            q1["evidence_details"] = [{"url": src_url, "reason": "Promotional product announcement on homepage"}]
        elif is_vague_or_ambiguous_copy(hp_desc):
            q1["status"] = "Weakly supported"
            q1["confidence"] = "low"
            q1["evidence"] = f"Inferred loosely from homepage marketing copy: '{hp_desc[:180]}'."
            q1["sources"] = [src_url]
            q1["evidence_details"] = [{"url": src_url, "reason": "Ambiguous marketing copy on homepage"}]
        else:
            q1["status"] = "Supported"
            q1["confidence"] = "high"
            q1["evidence"] = f"Declared purpose: '{hp_desc[:180]}...'"
            q1["sources"] = [src_url]
            q1["evidence_details"] = [{"url": src_url, "reason": "Declared purpose in meta description"}]
    elif homepage and homepage.get("title"):
        q1["status"] = "Weakly supported"
        q1["confidence"] = "medium"
        q1["evidence"] = f"Inferred loosely from homepage title: '{homepage.get('title')}'."
        src_url = homepage.get("url", start_url)
        q1["sources"] = [src_url]
        q1["evidence_details"] = [{"url": src_url, "reason": "Loose inference from title tag"}]

    # ── 2. Question 2: What products/services does it offer? (Products/Services) ─
    prod_serv_pages = [p for p in sorted_pages if p.get("page_type") in ("Product", "Service", "Pricing")]
    structured_products = []
    for p in sorted_pages:
        for b in p.get("json_ld", []):
            if isinstance(b, dict):
                b_type = b.get("@type", "")
                types = b_type if isinstance(b_type, list) else [b_type]
                if any(t in ("Product", "Service", "SoftwareApplication", "Course", "IndividualProduct", "MedicalSpecialty", "MedicalProcedure", "Menu", "MenuItem", "EducationalOccupationalProgram") for t in types):
                    p_name = b.get("name") or p.get("title") or "Product/Service"
                    structured_products.append((p_name, p["url"]))

    q2 = {
        "question": "What products/services does it offer?",
        "category": "product_service",
        "status": "Not found",
        "confidence": "low",
        "evidence": f"No dedicated Product or Service pages discovered in snapshot.{coverage_caveat}",
        "sources": [],
        "evidence_details": []
    }
    if prod_serv_pages:
        names = [p.get("title") or p.get("url") for p in prod_serv_pages[:3]]
        q2["status"] = "Supported"
        q2["confidence"] = "high"
        q2["evidence"] = f"Found {len(prod_serv_pages)} product/service page(s): {', '.join(names[:2])}."
        q2["sources"] = [p["url"] for p in prod_serv_pages[:3]]
        q2["evidence_details"] = [{"url": p["url"], "reason": f"Dedicated {p.get('page_type')} page"} for p in prod_serv_pages[:3]]
    elif structured_products:
        names = [sp[0] for sp in structured_products[:3]]
        q2["status"] = "Supported"
        q2["confidence"] = "high"
        q2["evidence"] = f"Found {len(structured_products)} structured product/service offering(s): {', '.join(names[:2])}."
        q2["sources"] = list(dict.fromkeys(sp[1] for sp in structured_products[:3]))
        q2["evidence_details"] = [{"url": sp[1], "reason": f"Structured Schema.org offering: {sp[0]}"} for sp in structured_products[:3]]
    else:
        prod_keywords = ["feature", "service", "solution", "product", "platform", "offering"]
        found_headings = []
        if homepage:
            for h in homepage.get("headings", []):
                text = h.get("text", "")
                if any(k in text.lower() for k in prod_keywords):
                    found_headings.append(text)
        if found_headings:
            q2["status"] = "Weakly supported"
            q2["confidence"] = "medium"
            q2["evidence"] = f"Key offerings mentioned in headings: {found_headings[:2]}."
            q2["sources"] = [homepage.get("url", start_url)]
            q2["evidence_details"] = [{"url": homepage.get("url", start_url), "reason": "Mentioned in page headings"}]

    # ── 3. Question 3: Where is it located? (Location) ─────────────────────────
    locations_found = []
    location_sources = []
    for p in sorted_pages:
        for block in p.get("json_ld", []):
            if isinstance(block, dict):
                addr = block.get("address")
                if isinstance(addr, dict):
                    loc_str = f"{addr.get('streetAddress', '')} {addr.get('addressLocality', '')} {addr.get('addressCountry', '')}".strip()
                    if loc_str and loc_str not in locations_found:
                        locations_found.append(loc_str)
                        location_sources.append(p["url"])
        if p.get("page_type") in ("Contact", "About"):
            sample = p.get("visible_text_sample", "")
            loc_match = re.search(r'\b\d{1,5}\s+[A-Za-z0-9\s,]{3,40}\b(?:Street|St|Avenue|Ave|Road|Rd|Blvd|Drive|Dr|Way|Lane|Ln|CA|NY|TX|UK|India|Germany|France)\b', sample, re.IGNORECASE)
            if loc_match and loc_match.group(0) not in locations_found:
                locations_found.append(loc_match.group(0))
                location_sources.append(p["url"])

    q3 = {
        "question": "Where is it located?",
        "category": "location",
        "status": "Not found",
        "confidence": "low",
        "evidence": f"No physical address or geographic location declared in JSON-LD or contact text.{coverage_caveat}",
        "sources": [],
        "evidence_details": []
    }
    has_location_conflict = False
    if len(locations_found) > 1:
        for i in range(len(locations_found)):
            for j in range(i + 1, len(locations_found)):
                l1, l2 = locations_found[i].lower(), locations_found[j].lower()
                if l1 in l2 or l2 in l1 or locations_compatible(l1, l2):
                    continue
                has_location_conflict = True
                break
            if has_location_conflict:
                break

    if has_location_conflict:
        q3["status"] = "Conflicting"
        q3["confidence"] = "low"
        q3["evidence"] = f"Inconsistent locations declared across pages: {locations_found[:2]}."
        q3["sources"] = location_sources[:2]
        q3["evidence_details"] = [{"url": u, "reason": f"Declared location: {loc}"} for u, loc in zip(location_sources[:2], locations_found[:2])]
    elif len(locations_found) >= 1:
        q3["status"] = "Supported"
        q3["confidence"] = "high"
        q3["evidence"] = f"Official address found: '{locations_found[0]}'."
        q3["sources"] = location_sources[:1]
        q3["evidence_details"] = [{"url": location_sources[0], "reason": f"Official address: {locations_found[0]}"}]

    # ── 4. Question 4: What does the product cost? (Pricing) ───────────────────
    prices_found = []
    price_sources = []
    has_pricing_page = any(p.get("page_type") == "Pricing" or "/pricing" in p.get("url", "").lower() for p in sorted_pages)
    for p in sorted_pages:
        for block in p.get("json_ld", []):
            if isinstance(block, dict):
                pr_range = block.get("priceRange")
                if pr_range and isinstance(pr_range, str):
                    prices_found.append(f"Price range: {pr_range}")
                    price_sources.append(p["url"])
                offers = block.get("offers")
                if isinstance(offers, list):
                    for off in offers:
                        if isinstance(off, dict):
                            p_val = off.get("price") or off.get("lowPrice")
                            if p_val is not None:
                                curr = off.get("priceCurrency", "$")
                                prices_found.append(f"{curr}{p_val}")
                                price_sources.append(p["url"])
                elif isinstance(offers, dict):
                    curr = offers.get("priceCurrency", "$")
                    if "price" in offers:
                        prices_found.append(f"{curr}{offers['price']}")
                        price_sources.append(p["url"])
                    elif "lowPrice" in offers:
                        high = f"-{offers['highPrice']}" if "highPrice" in offers else "+"
                        prices_found.append(f"{curr}{offers['lowPrice']}{high}")
                        price_sources.append(p["url"])
        sample = p.get("visible_text_sample", "")
        pm = PRICE_REGEX.findall(sample)
        if pm:
            for pr in pm:
                if pr not in prices_found:
                    prices_found.append(pr)
                    price_sources.append(p["url"])

    pricing_caveat = coverage_caveat
    if not has_pricing_page and is_partial_crawl and not (pages_crawled <= 1 or crawl_timeout_hit):
        pricing_caveat = " No dedicated pricing page was sampled; unexamined pages may contain this information."

    q4 = {
        "question": "What does the product cost?",
        "category": "pricing",
        "status": "Not found",
        "confidence": "low",
        "evidence": f"No clear pricing, price tiers, or pricing model mentioned in crawled pages.{pricing_caveat}",
        "sources": [],
        "evidence_details": []
    }
    price_conflict = any("price" in f.get("evidence", "").lower() and "conflict" in f.get("title", "").lower() for f in findings)
    if price_conflict:
        q4["status"] = "Conflicting"
        q4["confidence"] = "low"
        q4["evidence"] = "Conflicting pricing found between visible content and structured data."
        q4["sources"] = price_sources[:2]
        q4["evidence_details"] = [{"url": u, "reason": "Price discrepancy detected"} for u in price_sources[:2]]
    elif prices_found:
        q4["status"] = "Supported"
        q4["confidence"] = "high"
        q4["evidence"] = f"Explicit pricing or price range found: {', '.join(prices_found[:3])}."
        q4["sources"] = list(dict.fromkeys(price_sources))[:2]
        q4["evidence_details"] = [{"url": u, "reason": f"Disclosed price/rate: {p}"} for u, p in zip(price_sources[:2], prices_found[:2])]
    elif has_pricing_page:
        q4["status"] = "Weakly supported"
        q4["confidence"] = "medium"
        q4["evidence"] = "Pricing page exists but numeric prices are gated or require contact for quote."
        pricing_url = next((p["url"] for p in sorted_pages if p.get("page_type") == "Pricing"), "")
        q4["sources"] = [pricing_url] if pricing_url else []
        q4["evidence_details"] = [{"url": pricing_url, "reason": "Pricing page detected without explicit numeric prices"}] if pricing_url else []

    # ── 5. Question 5: How can users contact it? (Contact) ─────────────────────
    emails = []
    phones = []
    contact_sources = []
    contact_pages = [p for p in sorted_pages if p.get("page_type") == "Contact" or "/contact" in p.get("url", "").lower()]
    for p in sorted_pages:
        for block in p.get("json_ld", []):
            if isinstance(block, dict):
                cps = block.get("contactPoint")
                if isinstance(cps, dict):
                    cps = [cps]
                elif not isinstance(cps, list):
                    cps = []
                for cp in cps:
                    if isinstance(cp, dict):
                        if cp.get("email"):
                            emails.append(cp["email"])
                            contact_sources.append(p["url"])
                        if cp.get("telephone"):
                            phones.append(cp["telephone"])
                            contact_sources.append(p["url"])
        sample = p.get("visible_text_sample", "")
        em = EMAIL_REGEX.findall(sample)
        if em:
            emails.extend(em)
            contact_sources.append(p["url"])
        ph = PHONE_REGEX.findall(sample)
        if ph:
            phones.extend(ph)
            contact_sources.append(p["url"])

    q5 = {
        "question": "How can users contact it?",
        "category": "contact",
        "status": "Not found",
        "confidence": "low",
        "evidence": f"No email, telephone number, or dedicated contact page discovered.{coverage_caveat}",
        "sources": [],
        "evidence_details": []
    }
    if emails or phones:
        q5["status"] = "Supported"
        q5["confidence"] = "high"
        contact_items = list(dict.fromkeys(emails[:2] + phones[:1]))
        q5["evidence"] = f"Direct contact channels found: {', '.join(contact_items)}."
        q5["sources"] = list(dict.fromkeys(contact_sources))[:2]
        q5["evidence_details"] = [{"url": u, "reason": f"Direct contact information: {c}"} for u, c in zip(contact_sources[:2], contact_items[:2])]
    elif contact_pages:
        q5["status"] = "Weakly supported"
        q5["confidence"] = "medium"
        q5["evidence"] = f"Contact page detected at {contact_pages[0]['url']} (form or support portal)."
        q5["sources"] = [contact_pages[0]["url"]]
        q5["evidence_details"] = [{"url": contact_pages[0]["url"], "reason": "Contact form / support destination"}]

    questions = [q1, q2, q3, q4, q5]

    # ── 6. Adaptive Capabilities Evaluation ───────────────────────────────────

    # Education Capability
    if "education" in capabilities:
        edu_programs = []
        edu_sources = []
        for p in sorted_pages:
            for b in p.get("json_ld", []):
                if isinstance(b, dict) and b.get("@type") in ("Course", "EducationalOccupationalProgram"):
                    name = b.get("name") or p.get("title")
                    if name and name not in edu_programs:
                        edu_programs.append(name)
                        edu_sources.append(p["url"])
            h_text = " ".join(h.get("text", "") for h in p.get("headings", []) if isinstance(h, dict))
            for m in re.finditer(r'\b(?:Bachelor|Master|Doctorate|B\.S\.|M\.S\.|Ph\.D\.|Certificate|Degree)\s+in\s+([A-Za-z\s]{3,30})\b', h_text, re.IGNORECASE):
                prog = m.group(0)
                if prog not in edu_programs:
                    edu_programs.append(prog)
                    edu_sources.append(p["url"])

        q_edu = {
            "question": "What courses or academic programs are offered?",
            "category": "education",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No structured degree programs or courses declared in snapshot.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if edu_programs:
            q_edu["status"] = "Supported"
            q_edu["confidence"] = "high"
            q_edu["evidence"] = f"Academic programs/courses identified: {', '.join(edu_programs[:3])}."
            q_edu["sources"] = list(dict.fromkeys(edu_sources))[:2]
            q_edu["evidence_details"] = [{"url": u, "reason": f"Academic offering: {prog}"} for u, prog in zip(edu_sources[:2], edu_programs[:2])]
        else:
            edu_pages = [p["url"] for p in sorted_pages if any(term in p.get("url", "").lower() for term in ("curriculum", "academics", "degrees", "courses"))]
            if edu_pages:
                q_edu["status"] = "Weakly supported"
                q_edu["confidence"] = "medium"
                q_edu["evidence"] = "Academic pages present but explicit curriculum listings require catalog navigation."
                q_edu["sources"] = edu_pages[:1]
                q_edu["evidence_details"] = [{"url": edu_pages[0], "reason": "Academic navigation path without inline curriculum"}]
        questions.append(q_edu)

    # Hospitality / Restaurant Capability
    if "hospitality" in capabilities:
        menu_items = []
        hosp_sources = []
        for p in sorted_pages:
            for b in p.get("json_ld", []):
                if isinstance(b, dict) and b.get("@type") in ("Menu", "MenuItem"):
                    m_name = b.get("name") or "Menu"
                    if m_name not in menu_items:
                        menu_items.append(m_name)
                        hosp_sources.append(p["url"])
                elif isinstance(b, dict) and b.get("@type") in ("Restaurant", "FoodEstablishment", "Hotel"):
                    if b.get("hasMenu") or b.get("priceRange"):
                        detail = f"{b.get('name', 'Dining')} ({b.get('priceRange', 'Menu')})"
                        if detail not in menu_items:
                            menu_items.append(detail)
                            hosp_sources.append(p["url"])
            sample = p.get("visible_text_sample", "")
            if any(term in sample.lower() for term in ("appetizers", "entrees", "desserts", "reservations", "chef's special")):
                hosp_sources.append(p["url"])

        q_hosp = {
            "question": "What menu, dining, or lodging options are available?",
            "category": "hospitality",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No menu listings, dining options, or lodging amenities discovered.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if menu_items:
            q_hosp["status"] = "Supported"
            q_hosp["confidence"] = "high"
            q_hosp["evidence"] = f"Hospitality/menu details available: {', '.join(menu_items[:2])}."
            q_hosp["sources"] = list(dict.fromkeys(hosp_sources))[:2]
            q_hosp["evidence_details"] = [{"url": u, "reason": "Dining/hospitality offering detected"} for u in hosp_sources[:2]]
        elif hosp_sources:
            q_hosp["status"] = "Weakly supported"
            q_hosp["confidence"] = "medium"
            q_hosp["evidence"] = "Dining/hospitality content referenced in visible text."
            q_hosp["sources"] = hosp_sources[:1]
            q_hosp["evidence_details"] = [{"url": hosp_sources[0], "reason": "Hospitality references in visible text"}]
        questions.append(q_hosp)

    # Healthcare Capability
    if "healthcare" in capabilities:
        specialties = []
        health_sources = []
        for p in sorted_pages:
            for b in p.get("json_ld", []):
                if isinstance(b, dict) and b.get("@type") in ("MedicalSpecialty", "MedicalProcedure"):
                    s_name = b.get("name") or "Medical Service"
                    specialties.append(s_name)
                    health_sources.append(p["url"])
                elif isinstance(b, dict) and b.get("@type") in ("Hospital", "MedicalClinic"):
                    if b.get("medicalSpecialty"):
                        specialties.append(str(b["medicalSpecialty"]))
                        health_sources.append(p["url"])
            h_text = " ".join(h.get("text", "") for h in p.get("headings", []) if isinstance(h, dict))
            for spec_term in ("Cardiology", "Neurology", "Pediatrics", "Oncology", "Orthopedics", "Emergency Care", "Primary Care"):
                if spec_term.lower() in h_text.lower() and spec_term not in specialties:
                    specialties.append(spec_term)
                    health_sources.append(p["url"])

        q_health = {
            "question": "What medical specialties or healthcare services are available?",
            "category": "healthcare",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No clinical specialties or healthcare procedures declared.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if specialties:
            q_health["status"] = "Supported"
            q_health["confidence"] = "high"
            q_health["evidence"] = f"Clinical specialties/services identified: {', '.join(specialties[:3])}."
            q_health["sources"] = list(dict.fromkeys(health_sources))[:2]
            q_health["evidence_details"] = [{"url": u, "reason": f"Medical service offering: {spec}"} for u, spec in zip(health_sources[:2], specialties[:2])]
        elif health_sources:
            q_health["status"] = "Weakly supported"
            q_health["confidence"] = "medium"
            q_health["evidence"] = "Healthcare organization confirmed; explicit specialty listings require navigation."
            q_health["sources"] = health_sources[:1]
            q_health["evidence_details"] = [{"url": health_sources[0], "reason": "Hospital/clinic profile page"}]
        questions.append(q_health)

    # Documentation Capability
    if "documentation" in capabilities:
        doc_topics = []
        doc_sources = []
        for p in sorted_pages:
            if p.get("page_type") == "Documentation" or any(k in p.get("url", "").lower() for k in ("/docs", "/api", "/guide")):
                doc_sources.append(p["url"])
                for h in p.get("headings", []):
                    if isinstance(h, dict) and h.get("level") in (1, 2):
                        ht = h.get("text", "").strip()
                        if ht and ht not in doc_topics and len(ht) < 50:
                            doc_topics.append(ht)

        q_doc = {
            "question": "What technical features or developer APIs are documented?",
            "category": "documentation",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No developer documentation or API reference pages discovered.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if doc_sources and doc_topics:
            q_doc["status"] = "Supported"
            q_doc["confidence"] = "high"
            q_doc["evidence"] = f"Technical documentation available covering: {', '.join(doc_topics[:3])}."
            q_doc["sources"] = list(dict.fromkeys(doc_sources))[:2]
            q_doc["evidence_details"] = [{"url": u, "reason": "Technical documentation topic"} for u in doc_sources[:2]]
        elif doc_sources:
            q_doc["status"] = "Weakly supported"
            q_doc["confidence"] = "medium"
            q_doc["evidence"] = f"Documentation portal detected at {doc_sources[0]}."
            q_doc["sources"] = doc_sources[:1]
            q_doc["evidence_details"] = [{"url": doc_sources[0], "reason": "Documentation portal root"}]
        questions.append(q_doc)

    # Events Capability
    if "events" in capabilities:
        event_names = []
        event_sources = []
        for p in sorted_pages:
            for b in p.get("json_ld", []):
                if isinstance(b, dict) and b.get("@type") in ("Event", "ConferenceEvent", "BusinessEvent"):
                    e_name = b.get("name") or p.get("title")
                    if e_name and e_name not in event_names:
                        event_names.append(e_name)
                        event_sources.append(p["url"])
            if p.get("page_type") == "Event":
                event_sources.append(p["url"])
                if p.get("title") and p["title"] not in event_names:
                    event_names.append(p["title"])

        q_event = {
            "question": "What upcoming events, webinars, or conferences are scheduled?",
            "category": "events",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No scheduled events or conference listings found.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if event_names:
            q_event["status"] = "Supported"
            q_event["confidence"] = "high"
            q_event["evidence"] = f"Scheduled events found: {', '.join(event_names[:2])}."
            q_event["sources"] = list(dict.fromkeys(event_sources))[:2]
            q_event["evidence_details"] = [{"url": u, "reason": f"Event schedule: {ev}"} for u, ev in zip(event_sources[:2], event_names[:2])]
        elif event_sources:
            q_event["status"] = "Weakly supported"
            q_event["confidence"] = "medium"
            q_event["evidence"] = "Event hub detected but individual event dates require calendar selection."
            q_event["sources"] = event_sources[:1]
            q_event["evidence_details"] = [{"url": event_sources[0], "reason": "Event listing hub"}]
        questions.append(q_event)

    # Careers Capability
    if "careers" in capabilities:
        job_titles = []
        career_sources = []
        for p in sorted_pages:
            for b in p.get("json_ld", []):
                if isinstance(b, dict) and b.get("@type") == "JobPosting":
                    j_title = b.get("title") or b.get("name")
                    if j_title and j_title not in job_titles:
                        job_titles.append(j_title)
                        career_sources.append(p["url"])
            if p.get("page_type") == "Careers":
                career_sources.append(p["url"])

        q_career = {
            "question": "What job opportunities or career openings are available?",
            "category": "careers",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No open positions or job listings declared in snapshot.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if job_titles:
            q_career["status"] = "Supported"
            q_career["confidence"] = "high"
            q_career["evidence"] = f"Career openings found: {', '.join(job_titles[:3])}."
            q_career["sources"] = list(dict.fromkeys(career_sources))[:2]
            q_career["evidence_details"] = [{"url": u, "reason": f"Open position: {j}"} for u, j in zip(career_sources[:2], job_titles[:2])]
        elif career_sources:
            q_career["status"] = "Weakly supported"
            q_career["confidence"] = "medium"
            q_career["evidence"] = f"Careers portal detected at {career_sources[0]} (application process referenced)."
            q_career["sources"] = career_sources[:1]
            q_career["evidence_details"] = [{"url": career_sources[0], "reason": "Careers destination page"}]
        questions.append(q_career)

    # Content / Articles Capability
    if "content_articles" in capabilities:
        articles = []
        article_sources = []
        for p in sorted_pages:
            if p.get("page_type") == "Blog/article" or any(k in p.get("url", "").lower() for k in ("/blog/", "/article/", "/news/")):
                t = p.get("title", "").strip()
                if t and t not in articles:
                    articles.append(t)
                    article_sources.append(p["url"])

        q_content = {
            "question": "What research topics or editorial articles are published?",
            "category": "content_articles",
            "status": "Not found",
            "confidence": "low",
            "evidence": f"No published articles or editorial blog posts discovered.{coverage_caveat}",
            "sources": [],
            "evidence_details": []
        }
        if articles:
            q_content["status"] = "Supported"
            q_content["confidence"] = "high"
            q_content["evidence"] = f"Published articles found: {', '.join(articles[:2])}."
            q_content["sources"] = list(dict.fromkeys(article_sources))[:2]
            q_content["evidence_details"] = [{"url": u, "reason": f"Published article: {art}"} for u, art in zip(article_sources[:2], articles[:2])]
        elif article_sources:
            q_content["status"] = "Weakly supported"
            q_content["confidence"] = "medium"
            q_content["evidence"] = "Publication hub detected without readable article summaries."
            q_content["sources"] = article_sources[:1]
            q_content["evidence_details"] = [{"url": article_sources[0], "reason": "Publication hub"}]
        questions.append(q_content)

    return questions
