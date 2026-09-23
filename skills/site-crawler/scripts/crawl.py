#!/usr/bin/env python3
"""
crawl.py — Main crawl engine for the Brand AI-Readiness Audit marketplace.

Reads: CLI arguments (--url, --max-pages, --output, --use-js-render, --timeout)
Writes: snapshot.json to --output path

Usage:
    python crawl.py --url https://example.com --max-pages 25 --output snapshot.json
"""

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from robots_check import RobotsChecker
from render_dom import render_with_js, js_render_available
from page_importance import (
    infer_page_type,
    compute_page_importance,
    extract_schema_types,
    PAGE_TYPE_PRIORITY,
)

REQUEST_TIMEOUT = 15  # seconds per request
CRAWL_DELAY = 0.5     # minimum seconds between requests to same host
USER_AGENT = "BrandAuditBot/1.0 (+https://github.com/adobe-hackathon/brand-ai-readiness-audit)"
SKIP_EXTENSIONS = {".pdf", ".zip", ".doc", ".docx", ".xls", ".xlsx", ".ppt",
                   ".pptx", ".mp4", ".mp3", ".avi", ".mov", ".jpg", ".jpeg",
                   ".png", ".gif", ".svg", ".ico", ".woff", ".woff2", ".ttf"}
MAX_REDIRECTS = 5

PAGE_TYPES = [
    "Homepage", "Product", "Service", "Pricing", "About", "Contact",
    "Documentation", "Blog/article", "Event", "Careers", "Category/listing",
    "Landing", "Other/unknown"
]


def detect_page_type(url: str, start_url: str, title: str, h1_list: list,
                     headings: list, json_ld_blocks: list, soup: BeautifulSoup,
                     anchor_texts: list[str] | None = None) -> str:
    """
    Contextually classify the page type into one of the designated types.
    Delegates to infer_page_type in page_importance.py using multi-signal evidence.
    """
    inferred_type, _ = infer_page_type(
        url=url,
        start_url=start_url,
        title=title,
        h1_list=h1_list,
        headings=headings,
        anchor_texts=anchor_texts,
        json_ld_blocks=json_ld_blocks,
        soup=soup
    )
    return inferred_type


DEFAULT_MAX_PAGES = 25


def parse_args():
    p = argparse.ArgumentParser(description="Brand AI-Readiness Audit — Site Crawler")
    p.add_argument("--url", required=True, help="Start URL to crawl")
    p.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES, help="Maximum pages to crawl (default crawl page budget = 25)")
    p.add_argument("--output", default="snapshot.json", help="Output path for snapshot.json")
    p.add_argument("--use-js-render", action="store_true", help="Enable Playwright JS rendering")
    p.add_argument("--timeout", type=float, default=180.0, help="Total crawl timeout in seconds")
    return p.parse_args()


def normalise_url(url: str) -> str:
    """Remove fragment; normalize bare root path to /."""
    parsed = urlparse(url)
    path = parsed.path or "/"
    clean = parsed._replace(fragment="", path=path).geturl()
    return clean


def same_origin(url: str, origin_parsed) -> bool:
    p = urlparse(url)
    return (p.scheme == origin_parsed.scheme and
            p.netloc == origin_parsed.netloc)


def should_skip_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return True
    path = parsed.path.lower()
    for ext in SKIP_EXTENSIONS:
        if path.endswith(ext):
            return True
    return False


def is_repetitive_leaf(url: str) -> tuple[bool, str | None]:
    """
    Check if URL is an individual repetitive leaf page (e.g. specific blog post, specific product)
    rather than a main hub/category page.
    Returns (is_leaf, leaf_type).
    """
    parsed = urlparse(url)
    path = parsed.path.lower().rstrip("/")
    segments = [s for s in path.split("/") if s]
    if not segments:
        return False, None

    # Date-based post path e.g. /2026/01/post-name or /2024/post-name
    if re.search(r'/(?:19|20)\d{2}(?:/\d{1,2})?/[a-z0-9_-]+', path):
        return True, "blog_leaf"

    # Blog / News / Article leaf (depth > 1 under the root segment)
    blog_roots = {"blog", "article", "articles", "posts", "news", "insights"}
    if segments[0] in blog_roots:
        if len(segments) > 1:
            return True, "blog_leaf"
        return False, None  # /blog itself is the hub

    # Product / Item leaf (depth > 1 under the root segment)
    product_roots = {"product", "products", "item", "items", "p", "shop", "store", "catalog"}
    if segments[0] in product_roots:
        if len(segments) > 1:
            return True, "product_leaf"
        return False, None  # /products or /shop itself is the hub

    return False, None


def score_url_priority(url: str, link_text: str = "", depth: int = 1) -> tuple[int, str]:
    """
    Score discovered URL priority to ensure high-value diverse pages are crawled
    within the max-pages budget. Higher score = crawled earlier.

    Priority hierarchy:
      1. Homepage (100)
      2. About (90)
      3. Contact (85)
      4. Products/Services (80)
      5. Pricing (75)
      6. Documentation (70)
      7. Careers (65)
      8. Events (60)
      9. Category / Hub Listing Pages (50)
      10. Representative Internal Pages (40)
      11. Repetitive Leaf Items (30)
      12. Deep / Utility Pages (20)

    Returns (priority_score, estimated_category).
    """
    parsed = urlparse(url)
    path = parsed.path.lower().rstrip("/")
    link_lower = link_text.strip().lower()
    segments = [s for s in path.split("/") if s]

    # 1. Homepage (Score 100)
    if not path or depth == 0 or path in ("/index.html", "/index.php", "/home"):
        return 100, "Homepage"

    # 2. About (Score 90)
    about_patterns = ("/about", "/who-we-are", "/our-story", "/company", "/team", "/mission", "/overview")
    if (any(p == path or path.startswith(p + "/") or path.endswith(p) for p in about_patterns) or \
       any(w in link_lower for w in ("about", "about us", "who we are", "our story", "our team", "company info"))) and \
       not any(cw in link_lower for cw in ("join", "careers", "jobs", "hiring")):
        return 90, "About"

    # 3. Contact (Score 85)
    contact_patterns = ("/contact", "/contact-us", "/reach-us", "/get-in-touch", "/support", "/help-center")
    if any(p == path or path.startswith(p + "/") or path.endswith(p) for p in contact_patterns) or \
       any(w in link_lower for w in ("contact", "contact us", "reach us", "get in touch", "support")):
        return 85, "Contact"

    # 4. Products / Services (Score 80)
    is_leaf, leaf_type = is_repetitive_leaf(url)
    if not is_leaf:
        prod_patterns = ("/products", "/services", "/solutions", "/platform", "/features", "/offerings")
        if any(p == path or path.startswith(p + "/") for p in prod_patterns) or \
           any(w in link_lower for w in ("products", "services", "solutions", "platform", "features", "offerings")):
            return 80, "Products/Services"

    # 5. Pricing (Score 75)
    pricing_patterns = ("/pricing", "/plans", "/cost", "/subscription", "/pricing-plans")
    if any(p == path or path.startswith(p + "/") for p in pricing_patterns) or \
       any(w in link_lower for w in ("pricing", "plans", "pricing & plans", "cost", "subscription")):
        return 75, "Pricing"

    # 6. Documentation (Score 70)
    doc_patterns = ("/docs", "/documentation", "/api", "/developers", "/guide", "/reference", "/quickstart")
    if any(p == path or path.startswith(p + "/") for p in doc_patterns) or \
       any(w in link_lower for w in ("documentation", "docs", "api reference", "developer docs", "quickstart")):
        return 70, "Documentation"

    # 7. Careers (Score 65)
    career_patterns = ("/careers", "/jobs", "/work-with-us", "/join-us", "/openings")
    if any(p == path or path.startswith(p + "/") for p in career_patterns) or \
       any(w in link_lower for w in ("careers", "jobs", "join our team", "open positions", "work with us")):
        return 65, "Careers"

    # 8. Events (Score 60)
    event_patterns = ("/event", "/events", "/webinar", "/webinars", "/conference", "/summit")
    if any(p == path or path.startswith(p + "/") for p in event_patterns) or \
       any(w in link_lower for w in ("events", "conferences", "webinars", "upcoming events")):
        return 60, "Events"

    # Check repetitive leaf before category hubs so /blog/post-1 gets Score 30, not Score 50
    if is_leaf:
        return 30, leaf_type or "Repetitive_Leaf"

    # 9. Important Category / Hub Pages (Score 50)
    # Shallow depth hub pages like /blog, /news, /shop, /catalog, /resources
    hub_roots = {"blog", "news", "articles", "shop", "store", "catalog", "categories", "resources", "case-studies"}
    if segments and segments[0] in hub_roots and len(segments) <= 1:
        return 50, "Category/Hub"
    if any(w in link_lower for w in ("blog", "news", "catalog", "shop all", "resources", "case studies")):
        return 50, "Category/Hub"

    # 10. Representative Internal Pages (Score 40)
    # Direct links from homepage with short, clean paths (<= 2 segments)
    if depth <= 1 and len(segments) <= 2:
        return 40, "Representative"

    # 12. Deep / Utility Pages (Score 20)
    # Long paths, pagination, tag filters
    if any(p in path for p in ("/tag/", "/tags/", "/page/", "/archive/", "/author/")) or len(segments) > 3 or parsed.query:
        return 20, "Utility/Deep"

    return 35, "Internal"


def score_page_importance(
    url: str,
    page_type: str = "",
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
    """Deterministic Page Importance Score (0 to 100) and explainable signals."""
    return compute_page_importance(
        url=url,
        page_type=page_type,
        depth=depth,
        inbound_count=inbound_count,
        nav_count=nav_count,
        footer_count=footer_count,
        body_count=body_count,
        title=title,
        h1_list=h1_list,
        schema_types=schema_types,
        visible_text_length=visible_text_length,
        is_leaf=is_leaf,
        is_repetitive=is_repetitive
    )


def determine_link_location(tag) -> str:
    """Determine link structural location: nav, header, footer, or body."""
    parent = tag.parent
    while parent and parent.name != "[document]":
        p_name = parent.name.lower()
        if p_name == "nav":
            return "nav"
        if p_name == "header":
            return "header"
        if p_name == "footer":
            return "footer"
        p_classes = " ".join(parent.get("class", [])).lower() if isinstance(parent.get("class"), list) else str(parent.get("class", "")).lower()
        p_id = str(parent.get("id", "")).lower()
        p_role = str(parent.get("role", "")).lower()
        if any(k in p_classes or k in p_id or k in p_role for k in ("nav", "menu", "navbar", "navigation")):
            return "nav"
        if any(k in p_classes or k in p_id for k in ("footer", "foot")):
            return "footer"
        if any(k in p_classes or k in p_id for k in ("header", "head")):
            return "header"
        parent = parent.parent
    return "body"


def extract_page_data(url: str, html: str, http_status: int,
                      redirect_chain: list, response_headers: dict,
                      crawled_with_js: bool, start_url: str = "",
                      raw_text_len: int = 0, rendered_text_len: int = 0,
                      js_dependent: bool = False, raw_html_len: int = 0,
                      depth: int = 1, inbound_count: int = 1,
                      nav_count: int = 0, footer_count: int = 0,
                      body_count: int = 0, anchor_texts: list[str] | None = None,
                      js_render_skipped_budget: bool = False) -> dict:
    """Parse HTML and extract all fields required by snapshot.json schema."""
    soup = BeautifulSoup(html, "html.parser")

    # Canonical
    canonical_tag = soup.find("link", rel="canonical")
    canonical = canonical_tag["href"] if canonical_tag and canonical_tag.get("href") else None

    # Final URL
    final_url = redirect_chain[-1] if redirect_chain else url

    # Canonical conflict check (Req 2)
    canonical_conflict = False
    if canonical:
        p_canon = urlparse(canonical)
        p_final = urlparse(final_url)
        # Check if canonical points to a different domain or substantially different path
        if p_canon.netloc and p_final.netloc and p_canon.netloc != p_final.netloc:
            canonical_conflict = True
        elif p_canon.path.rstrip("/") != p_final.path.rstrip("/"):
            canonical_conflict = True

    # Redirect loop check (Req 2)
    redirect_loop = False
    if redirect_chain and len(redirect_chain) > len(set(redirect_chain)):
        redirect_loop = True
    elif len(redirect_chain) >= 5 or http_status == 310:
        redirect_loop = True

    # Meta robots
    meta_robots_tag = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "robots"})
    meta_robots = meta_robots_tag.get("content", "") if meta_robots_tag else ""

    # X-Robots-Tag
    x_robots_tag = response_headers.get("X-Robots-Tag", "") or response_headers.get("x-robots-tag", "")

    # Title
    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else ""

    # Meta description
    meta_desc_tag = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "description"})
    meta_description = meta_desc_tag.get("content", "") if meta_desc_tag else ""

    # H1 tags
    h1_tags = [t.get_text(strip=True) for t in soup.find_all("h1")]

    # All headings in order
    headings = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        level = int(tag.name[1])
        text = tag.get_text(strip=True)
        if text:
            headings.append({"level": level, "text": text})

    # JSON-LD
    json_ld_blocks = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            json_ld_blocks.append(data)
        except (json.JSONDecodeError, TypeError):
            pass

    # Open Graph
    open_graph = {}
    for tag in soup.find_all("meta", property=True):
        prop = tag.get("property", "")
        if prop.startswith("og:"):
            open_graph[prop] = tag.get("content", "")

    # Twitter Card
    twitter_card = {}
    for tag in soup.find_all("meta", attrs={"name": True}):
        name = tag.get("name", "")
        if name.startswith("twitter:"):
            twitter_card[name] = tag.get("content", "")

    # Links
    links = []
    origin_parsed = urlparse(url)
    seen_hrefs = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith("#") or href.startswith("javascript:"):
            continue
        full_href = urljoin(url, href)
        full_href = normalise_url(full_href)
        if full_href in seen_hrefs:
            continue
        seen_hrefs.add(full_href)
        is_internal = same_origin(full_href, origin_parsed)
        loc = determine_link_location(a)
        links.append({
            "href": full_href,
            "text": a.get_text(strip=True)[:200],
            "is_internal": is_internal,
            "location": loc
        })

    # Images
    images = []
    for img in soup.find_all("img"):
        src = img.get("src", "")
        if src:
            src = urljoin(url, src)
        images.append({
            "src": src,
            "alt": img.get("alt", ""),
            "width": img.get("width"),
            "height": img.get("height")
        })

    # Visible text
    for tag in soup(["script", "style", "noscript", "head"]):
        tag.decompose()
    visible_text = soup.get_text(separator=" ", strip=True)
    visible_text_length = len(visible_text)
    visible_text_sample = visible_text[:500]

    # Page type classification & Page Importance Scoring (Req 5 & Phase 10A)
    page_type = detect_page_type(url, start_url or url, title, h1_tags, headings, json_ld_blocks, soup, anchor_texts=anchor_texts)
    schema_types = extract_schema_types(json_ld_blocks)
    importance_score, importance_signals = compute_page_importance(
        url=url,
        page_type=page_type,
        depth=depth,
        inbound_count=inbound_count,
        nav_count=nav_count,
        footer_count=footer_count,
        body_count=body_count,
        title=title,
        h1_list=h1_tags,
        schema_types=schema_types,
        visible_text_length=visible_text_length
    )

    # Last-Modified
    last_modified = response_headers.get("Last-Modified") or response_headers.get("last-modified")
    if not last_modified:
        # Check meta tags for date
        for meta in soup.find_all("meta"):
            prop = (meta.get("property", "") or meta.get("name", "") or "").lower()
            if "modified" in prop or "published" in prop or "date" in prop:
                last_modified = meta.get("content", "")
                break

    actual_raw_len = raw_html_len or len(html)
    actual_raw_text = raw_text_len or visible_text_length
    actual_rend_text = rendered_text_len or (visible_text_length if crawled_with_js else actual_raw_text)

    return {
        "url": url,
        "status_code": http_status,
        "final_url": final_url,
        "redirect_chain": redirect_chain[:-1] if redirect_chain else [],
        "redirect_loop": redirect_loop,
        "canonical": canonical,
        "canonical_conflict": canonical_conflict,
        "meta_robots": meta_robots,
        "x_robots_tag": x_robots_tag,
        "page_type": page_type,
        "importance_score": importance_score,
        "importance_signals": importance_signals,
        "title": title,
        "meta_description": meta_description,
        "h1": h1_tags,
        "headings": headings,
        "json_ld": json_ld_blocks,
        "open_graph": open_graph,
        "twitter_card": twitter_card,
        "links": links,
        "images": images,
        "visible_text_length": visible_text_length,
        "visible_text_sample": visible_text_sample,
        "last_modified": last_modified,
        "crawled_with_js": crawled_with_js,
        "js_render_available": js_render_available(),
        "js_render_skipped_budget": js_render_skipped_budget,
        "raw_html_length": actual_raw_len,
        "raw_text_length": actual_raw_text,
        "rendered_text_length": actual_rend_text,
        "js_dependent_content": js_dependent,
        "content_disparity": max(0, actual_rend_text - actual_raw_text)
    }


def fetch_page(url: str, session: requests.Session, use_js: bool,
               timeout: float = REQUEST_TIMEOUT,
               remaining_time: float = REQUEST_TIMEOUT) -> tuple:
    """
    Returns (html, status, redirect_chain, headers, crawled_with_js,
             raw_html_len, raw_text_len, rendered_text_len, js_dependent,
             js_render_skipped_budget).
    """
    js_render_skipped_budget = False
    effective_timeout = max(0.5, min(timeout, remaining_time))
    try:
        resp = session.get(
            url,
            timeout=effective_timeout,
            allow_redirects=True,
            stream=False
        )
        redirect_chain = [r.url for r in resp.history] + [resp.url]
        raw_html = resp.text
        html = raw_html
        status = resp.status_code
        headers = dict(resp.headers)
        crawled_with_js = False
        raw_html_len = len(raw_html)
        raw_soup = BeautifulSoup(raw_html, "html.parser")
        for tag in raw_soup(["script", "style", "noscript", "head"]):
            tag.decompose()
        raw_text_len = len(raw_soup.get_text(separator=" ", strip=True))
        rendered_text_len = raw_text_len
        js_dependent = False

        # Adaptive JS render check (Req 3 & Phase 10D Req 6):
        # Inspect raw HTML first. Render only when meaningful content appears to depend on JS.
        if use_js and js_render_available():
            has_spa_root = (
                '<div id="root">' in raw_html or
                '<div id="app">' in raw_html or
                'data-reactroot' in raw_html or
                '__NEXT_DATA__' in raw_html or
                '__nuxt' in raw_html
            )
            raw_h1_count = len(BeautifulSoup(raw_html, "html.parser").find_all("h1"))
            # Render if text is suspiciously low (< 1000) with SPA root or missing H1
            if (raw_text_len < 1000 and (has_spa_root or raw_h1_count == 0)):
                # Phase 10D: Check remaining time before launching Playwright browser rendering
                if remaining_time < 4.0:
                    js_render_skipped_budget = True
                    print(f"[INFO] Skipping JS rendering for {url} due to remaining runtime budget ({remaining_time:.2f}s remaining)", file=sys.stderr)
                else:
                    js_html = render_with_js(resp.url)
                    if js_html:
                        html = js_html
                        crawled_with_js = True
                        rend_soup = BeautifulSoup(js_html, "html.parser")
                        for tag in rend_soup(["script", "style", "noscript", "head"]):
                            tag.decompose()
                        rendered_text_len = len(rend_soup.get_text(separator=" ", strip=True))
                        # Check if important content was only available after rendering (Req 3)
                        if (rendered_text_len - raw_text_len > 300) or (raw_h1_count == 0 and len(rend_soup.find_all("h1")) > 0):
                            js_dependent = True

        return html, status, redirect_chain, headers, crawled_with_js, raw_html_len, raw_text_len, rendered_text_len, js_dependent, js_render_skipped_budget

    except requests.exceptions.TooManyRedirects:
        return "", 310, [url], {}, False, 0, 0, 0, False, False
    except requests.exceptions.Timeout:
        return "", 408, [url], {}, False, 0, 0, 0, False, False
    except requests.exceptions.ConnectionError:
        # retry once if sufficient time remains
        if remaining_time >= 3.0:
            time.sleep(1)
            retry_timeout = max(0.5, min(timeout, remaining_time - 1.0))
            try:
                resp = session.get(url, timeout=retry_timeout, allow_redirects=True)
                redirect_chain = [r.url for r in resp.history] + [resp.url]
                raw_len = len(resp.text)
                return resp.text, resp.status_code, redirect_chain, dict(resp.headers), False, raw_len, 0, 0, False, False
            except Exception:
                return "", 0, [url], {}, False, 0, 0, 0, False, False
        return "", 0, [url], {}, False, 0, 0, 0, False, False
    except Exception as e:
        print(f"[WARN] Unexpected error fetching {url}: {e}", file=sys.stderr)
        return "", 0, [url], {}, False, 0, 0, 0, False, False



def main():
    args = parse_args()
    start_url = normalise_url(args.url)
    origin_parsed = urlparse(start_url)
    crawl_start = datetime.now(timezone.utc)
    crawl_mono_start = time.monotonic()
    crawl_deadline = crawl_mono_start + args.timeout

    # robots.txt check
    checker = RobotsChecker(start_url, USER_AGENT)
    robots_status = checker.robots_status
    disallowed_paths = checker.disallowed_paths
    crawl_delay = checker.crawl_delay or CRAWL_DELAY

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    pages = []
    visited = set()
    queue: list[dict] = []
    queued_urls = set()
    discovered_urls = set()
    skipped_urls_count = 0
    failed_pages = []
    page_type_counts = {}
    repetitive_counts = {"blog_leaf": 0, "product_leaf": 0}
    discovery_counter = 0

    discovered_meta: dict[str, dict] = {}

    start_type, start_type_sig = infer_page_type(start_url, start_url=start_url)
    start_score, start_score_sig = compute_page_importance(
        url=start_url,
        page_type=start_type,
        depth=0,
        inbound_count=1,
        nav_count=1
    )
    discovered_meta[start_url] = {
        "inbound_count": 1,
        "nav_count": 1,
        "footer_count": 0,
        "body_count": 0,
        "anchor_texts": ["Home", "Homepage"],
        "min_depth": 0
    }

    if checker.is_allowed(start_url):
        queue.append({
            "url": start_url,
            "priority": start_score,
            "importance_score": start_score,
            "page_type": start_type,
            "importance_signals": start_score_sig,
            "depth": 0,
            "order": discovery_counter
        })
        queued_urls.add(start_url)
        discovered_urls.add(start_url)
    else:
        print(f"[WARN] start_url {start_url} is disallowed by robots.txt. Aborting.", file=sys.stderr)

    timeout_hit = False
    last_request_time = 0.0

    while queue and len(visited) < args.max_pages:
        # Check monotonic deadline
        rem_crawl = crawl_deadline - time.monotonic()
        if rem_crawl <= 0.1:
            timeout_hit = True
            print(f"[INFO] Crawl deadline reached ({rem_crawl:.2f}s remaining). Preserving snapshot.", file=sys.stderr)
            break

        # Deterministic priority ordering:
        # 1. Highest importance score first (-importance_score)
        # 2. Highest page type priority when evidence supports it (-PAGE_TYPE_PRIORITY)
        # 3. Lowest depth first (depth)
        # 4. Earliest discovery order (order)
        # 5. Stable lexicographical URL
        queue.sort(key=lambda item: (
            -item.get("importance_score", item.get("priority", 0)),
            -PAGE_TYPE_PRIORITY.get(item.get("page_type", "Other/unknown"), 0),
            item["depth"],
            item["order"],
            item["url"]
        ))
        current_item = queue.pop(0)
        url = current_item["url"]
        current_depth = current_item["depth"]

        if url in visited:
            continue
        if should_skip_url(url):
            continue
        if not checker.is_allowed(url):
            continue

        # Rate limiting with monotonic deadline check
        now = time.monotonic()
        wait = crawl_delay - (now - last_request_time)
        if wait > 0:
            rem_before_wait = crawl_deadline - time.monotonic()
            if rem_before_wait <= wait:
                timeout_hit = True
                print(f"[INFO] Crawl deadline reached during rate limit delay. Preserving snapshot.", file=sys.stderr)
                break
            time.sleep(wait)
        last_request_time = time.monotonic()

        rem_before_fetch = crawl_deadline - time.monotonic()
        if rem_before_fetch <= 0.1:
            timeout_hit = True
            print(f"[INFO] Crawl deadline reached before fetching {url}. Preserving snapshot.", file=sys.stderr)
            break

        eff_req_timeout = max(0.5, min(REQUEST_TIMEOUT, rem_before_fetch))
        print(f"[INFO] Crawling ({len(visited)+1}/{args.max_pages}): {url}", file=sys.stderr)
        (html, status, redirect_chain, headers, crawled_with_js,
         raw_html_len, raw_text_len, rendered_text_len, js_dependent,
         js_render_skipped_budget) = fetch_page(
            url, session, args.use_js_render, timeout=eff_req_timeout,
            remaining_time=rem_before_fetch
        )
        visited.add(url)

        # Track failed pages
        if status >= 400 or status == 0:
            failed_pages.append({"url": url, "status_code": status})

        # Skip empty responses
        if not html and status == 0:
            pages.append({
                "url": url,
                "status_code": 0,
                "final_url": url,
                "redirect_chain": [],
                "redirect_loop": False,
                "canonical": None,
                "canonical_conflict": False,
                "meta_robots": "",
                "x_robots_tag": "",
                "page_type": "Other/unknown",
                "importance_score": 0,
                "importance_signals": ["failed page fetch"],
                "title": "",
                "meta_description": "",
                "h1": [],
                "headings": [],
                "json_ld": [],
                "open_graph": {},
                "twitter_card": {},
                "links": [],
                "images": [],
                "visible_text_length": 0,
                "visible_text_sample": "",
                "last_modified": None,
                "crawled_with_js": False,
                "js_render_available": js_render_available(),
                "raw_html_length": 0,
                "raw_text_length": 0,
                "rendered_text_length": 0,
                "js_dependent_content": False,
                "content_disparity": 0
            })
            continue

        cur_meta = discovered_meta.get(url, {})
        page_data = extract_page_data(
            url, html, status, redirect_chain, headers, crawled_with_js,
            start_url=start_url, raw_text_len=raw_text_len,
            rendered_text_len=rendered_text_len, js_dependent=js_dependent,
            raw_html_len=raw_html_len,
            depth=current_depth,
            inbound_count=cur_meta.get("inbound_count", 1),
            nav_count=cur_meta.get("nav_count", 0),
            footer_count=cur_meta.get("footer_count", 0),
            body_count=cur_meta.get("body_count", 0),
            anchor_texts=cur_meta.get("anchor_texts", []),
            js_render_skipped_budget=js_render_skipped_budget
        )
        pages.append(page_data)
        p_type = page_data.get("page_type", "Other/unknown")
        page_type_counts[p_type] = page_type_counts.get(p_type, 0) + 1

        # Enqueue internal links from successful pages
        if status < 400:
            for link in page_data["links"]:
                href = link["href"]
                link_text = link.get("text", "")
                link_loc = link.get("location", "body")
                if link["is_internal"]:
                    discovered_urls.add(href)
                    if href not in discovered_meta:
                        discovered_meta[href] = {
                            "inbound_count": 0,
                            "nav_count": 0,
                            "footer_count": 0,
                            "body_count": 0,
                            "anchor_texts": [],
                            "min_depth": current_depth + 1
                        }
                    d_meta = discovered_meta[href]
                    d_meta["inbound_count"] += 1
                    if link_loc in ("nav", "header"):
                        d_meta["nav_count"] += 1
                    elif link_loc == "footer":
                        d_meta["footer_count"] += 1
                    else:
                        d_meta["body_count"] += 1
                    if link_text and link_text not in d_meta["anchor_texts"]:
                        d_meta["anchor_texts"].append(link_text)
                    d_meta["min_depth"] = min(d_meta["min_depth"], current_depth + 1)

                    is_leaf, leaf_type = is_repetitive_leaf(href)
                    cand_page_type, cand_type_signals = infer_page_type(
                        href,
                        start_url=start_url,
                        anchor_texts=d_meta["anchor_texts"]
                    )
                    cand_score, cand_score_signals = compute_page_importance(
                        url=href,
                        page_type=cand_page_type,
                        depth=d_meta["min_depth"],
                        inbound_count=d_meta["inbound_count"],
                        nav_count=d_meta["nav_count"],
                        footer_count=d_meta["footer_count"],
                        body_count=d_meta["body_count"],
                        is_leaf=is_leaf
                    )

                    if (href not in visited and
                            href not in queued_urls and
                            not should_skip_url(href) and
                            checker.is_allowed(href)):
                        # Bound crawl: safeguard against repetitive leaf explosion (max 3 per leaf type)
                        if is_leaf and leaf_type:
                            if repetitive_counts.get(leaf_type, 0) >= 3:
                                skipped_urls_count += 1
                                continue
                            repetitive_counts[leaf_type] = repetitive_counts.get(leaf_type, 0) + 1

                        discovery_counter += 1
                        queue.append({
                            "url": href,
                            "priority": cand_score,
                            "importance_score": cand_score,
                            "page_type": cand_page_type,
                            "importance_signals": cand_score_signals,
                            "depth": d_meta["min_depth"],
                            "order": discovery_counter
                        })
                        queued_urls.add(href)
                    elif href in queued_urls:
                        # Dynamically refresh queued item priority if additional navigation/inbound signals discovered
                        for q_item in queue:
                            if q_item["url"] == href:
                                q_item["priority"] = cand_score
                                q_item["importance_score"] = cand_score
                                q_item["page_type"] = cand_page_type
                                q_item["importance_signals"] = cand_score_signals
                                q_item["depth"] = d_meta["min_depth"]
                                break

    crawl_end = datetime.now(timezone.utc)
    crawl_duration = round(time.monotonic() - crawl_mono_start, 2)

    # Crawl coverage metrics (Req 20 & Phase 10D)
    any_js_budget_skipped = any(p.get("js_render_skipped_budget") for p in pages)
    if any_js_budget_skipped:
        js_status = "skipped_due_to_runtime_budget"
    elif any(p.get("crawled_with_js") for p in pages):
        js_status = "adaptive_rendered"
    elif args.use_js_render:
        js_status = "not_needed"
    else:
        js_status = "disabled"

    snapshot = {
        "crawl_meta": {
            "start_url": start_url,
            "crawl_started_at": crawl_start.isoformat().replace("+00:00", "Z"),
            "crawl_ended_at": crawl_end.isoformat().replace("+00:00", "Z"),
            "crawl_duration_seconds": crawl_duration,
            "pages_discovered": len(discovered_urls),
            "pages_crawled": len(pages),
            "pages_skipped": max(0, len(discovered_urls) - len(pages)),
            "failed_pages": failed_pages,
            "max_pages": args.max_pages,
            "robots_txt_respected": True,
            "robots_txt_url": checker.robots_url,
            "robots_txt_status": robots_status,
            "disallowed_paths": disallowed_paths,
            "sitemaps": checker.sitemaps,
            "ai_agent_rules": checker.ai_agent_rules,
            "js_rendering_status": js_status,
            "page_types_found": page_type_counts,
            "crawl_timeout_hit": timeout_hit
        },
        "pages": pages
    }

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)

    print(f"[OK] Snapshot written to {args.output} ({len(pages)} pages)", file=sys.stderr)
    print(args.output)  # stdout: path for orchestrator to read


if __name__ == "__main__":
    main()
