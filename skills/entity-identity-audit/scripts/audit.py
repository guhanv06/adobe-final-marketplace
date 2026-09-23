#!/usr/bin/env python3
"""
audit.py — entity-identity-audit skill

Checks brand name consistency, About/Contact presence, author attribution,
and entity ambiguity risk from snapshot.json.

Usage:
    python audit.py --snapshot snapshot.json --output entity_findings.json
"""

import argparse
import json
import re
import sys
from collections import Counter
from urllib.parse import urlparse

SKILL_NAME = "entity-identity-audit"

ABOUT_URL_PATTERNS = ["/about", "/who-we-are", "/our-story", "/company", "/team",
                      "/mission", "/history", "/overview"]
ABOUT_TITLE_PATTERNS = ["about", "who we are", "our story", "our team", "company",
                         "about us"]
CONTACT_URL_PATTERNS = ["/contact", "/reach-us", "/get-in-touch", "/contact-us",
                         "/support", "/help", "/connect"]
CONTACT_TEXT_PATTERNS = [
    r'\b[\w.+-]+@[\w-]+\.[\w.]+\b',          # email
    r'\b\+?[\d][\d\s\-().]{7,}\d\b',          # phone number
    r'\b\d{1,5}\s[\w\s]{3,30},\s[\w]{2,}',   # street address
]
BLOG_URL_PATTERNS = ["/blog", "/article", "/news", "/post", "/insight"]
AMBIGUOUS_SHORT_NAMES_STOPWORDS = {
    "a", "i", "the", "and", "or", "in", "at", "by", "for", "my", "our", "your",
    "it", "is", "was", "be", "an", "on", "of", "to", "up", "do"
}
NAME_SUFFIX_STRIP = re.compile(
    r'\s*(inc\.?|llc\.?|ltd\.?|corp\.?|co\.?|gmbh|plc|s\.a\.|s\.a\.s|pvt\.?)$',
    re.IGNORECASE
)
SAME_AS_DOMAINS = ["wikipedia.org", "wikidata.org", "linkedin.com", "crunchbase.com",
                   "twitter.com", "facebook.com"]


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--snapshot", default="snapshot.json")
    p.add_argument("--output", default="entity_findings.json")
    return p.parse_args()


def load_snapshot(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalise_name(name: str) -> str:
    """Strip legal suffixes, extra whitespace, and lowercase for comparison."""
    n = NAME_SUFFIX_STRIP.sub("", name.strip()).strip().lower()
    n = re.sub(r'[^\w\s]', '', n)
    return re.sub(r'\s+', ' ', n).strip()


ORG_SUBSTRINGS = {
    "organization", "corporation", "business", "company", "university", "college",
    "school", "ngo", "institution", "agency", "association", "newsmedia",
    "restaurant", "hospital", "clinic", "hotel", "store", "food", "establishment"
}


def is_org_type(t: str | list) -> bool:
    types = [t] if isinstance(t, str) else (t or [])
    for item in types:
        if not isinstance(item, str):
            continue
        item_lower = item.lower()
        if item in {"Organization", "LocalBusiness", "Corporation", "NGO",
                    "GovernmentOrganization", "WebSite"}:
            return True
        if any(sub in item_lower for sub in ORG_SUBSTRINGS):
            return True
    return False


def get_org_names_from_jsonld(json_ld_blocks: list) -> list[str]:
    names = []
    for block in json_ld_blocks:
        if not isinstance(block, dict):
            continue
        t = block.get("@type", "")
        if is_org_type(t):
            name = block.get("name", "")
            if name:
                names.append(name)
        # Check @graph
        for node in block.get("@graph", []):
            if isinstance(node, dict):
                nt = node.get("@type", "")
                if is_org_type(nt):
                    name = node.get("name", "")
                    if name:
                        names.append(name)
    return names


def has_same_as(json_ld_blocks: list) -> bool:
    for block in json_ld_blocks:
        if not isinstance(block, dict):
            continue
        t = block.get("@type", "")
        if is_org_type(t):
            if block.get("sameAs"):
                return True
        for node in block.get("@graph", []):
            if isinstance(node, dict) and is_org_type(node.get("@type", "")):
                if node.get("sameAs"):
                    return True
    return False


def derive_brand_name(snapshot: dict) -> tuple[str | None, str]:
    """Return (candidate_name, source) from Organization JSON-LD → canonical homepage title → domain."""
    meta = snapshot.get("crawl_meta", {})
    pages = snapshot.get("pages", [])
    start_url = meta.get("start_url", "")
    homepage = next(
        (p for p in pages if p["url"] == start_url or p.get("final_url") == start_url),
        pages[0] if pages else None
    )

    # 1. JSON-LD Organization.name on homepage or core pages
    if homepage:
        org_names = get_org_names_from_jsonld(homepage.get("json_ld", []))
        if org_names:
            return org_names[0], "json-ld"

    for p in pages:
        if p.get("page_type") in ("About", "Contact"):
            org_names = get_org_names_from_jsonld(p.get("json_ld", []))
            if org_names:
                return org_names[0], "json-ld"

    for p in pages:
        org_names = get_org_names_from_jsonld(p.get("json_ld", []))
        if org_names:
            return org_names[0], "json-ld"

    # 2. Canonical root homepage title ONLY when:
    # 1) it is the canonical root homepage (clean path, no query)
    # 2) it clearly declares the brand
    # 3) and it agrees with at least one independent identity signal (e.g. domain token)
    domain_token = ""
    if start_url:
        netloc = urlparse(start_url).netloc.lower()
        parts = [part for part in netloc.split(".") if part not in ("www", "m", "com", "org", "net", "gov", "edu", "io", "co", "ai")]
        domain_token = parts[0] if parts else netloc.split(".")[0]

    parsed_start = urlparse(start_url)
    is_canonical_root = parsed_start.path in ("", "/") and not parsed_start.query
    if homepage and is_canonical_root and homepage.get("title"):
        title_brand = homepage["title"].split("|")[0].split("-")[0].split("–")[0].strip()
        if len(title_brand) > 2:
            if domain_token and (domain_token in title_brand.lower() or title_brand.lower() in domain_token):
                return title_brand, "homepage-title"

    # 3. Domain name
    if domain_token:
        return domain_token.capitalize(), "domain"
    elif start_url:
        domain = urlparse(start_url).netloc.split(".")[0]
        if domain:
            return domain, "domain"

    return None, "none"


def run_checks(snapshot: dict) -> tuple[list[dict], list[dict]]:
    meta = snapshot.get("crawl_meta", {})
    pages = snapshot.get("pages", [])
    findings = []
    strengths = []
    total = len(pages)

    if total == 0:
        return findings, strengths

    start_url = meta.get("start_url", "")
    homepage = next(
        (p for p in pages if p["url"] == start_url or p.get("final_url") == start_url),
        pages[0] if pages else None
    )

    # Derive candidate brand name
    brand_name, brand_source = derive_brand_name(snapshot)

    # --- ENT-001: Brand name not detectable ---
    if not brand_name:
        findings.append({
            "check_id": "ENT-001",
            "title": "Brand name cannot be identified from any crawled page",
            "category": "discoverability",
            "severity": "high",
            "confidence": "medium",
            "affected_urls": [start_url] if start_url else [],
            "evidence": (
                "No Organization JSON-LD with a name field, no H1 text, and domain "
                "name extraction failed. AI assistants cannot identify this brand."
            ),
            "tags": ["entity-disambiguation", "entity-name"],
            "suggested_action": {
                "summary": "Add Organization JSON-LD with a name field to the homepage; add an H1 with the brand name.",
                "priority": "high",
                "effort": "low"
            }
        })
    else:
        if brand_source == "json-ld":
            strengths.append({
                "title": "Brand name declared in Organization JSON-LD",
                "category": "discoverability"
            })

    # --- ENT-002: Inconsistent name across pages (Req 7, 12, 15) ---
    if brand_name:
        norm_brand = normalise_name(brand_name)
        inconsistent_pages = []
        name_variants = set()
        for p in pages:
            # Collect all org names from this page's JSON-LD
            page_org_names = get_org_names_from_jsonld(p.get("json_ld", []))
            for n in page_org_names:
                norm_n = normalise_name(n)
                if norm_n and norm_n != norm_brand and norm_n not in norm_brand and norm_brand not in norm_n:
                    inconsistent_pages.append(p)
                    name_variants.add(n)
                    break
        if inconsistent_pages:
            findings.append({
                "check_id": "ENT-002",
                "title": f"Organisation name is inconsistent across {len(inconsistent_pages)}/{total} pages",
                "category": "discoverability",
                "severity": "high",
                "confidence": "high",
                "affected_urls": [p["url"] for p in inconsistent_pages],
                "evidence": (
                    f"Canonical name '{brand_name}' (from {brand_source}), but {len(name_variants)} variant(s) found: "
                    f"{list(name_variants)[:5]} across {len(inconsistent_pages)}/{total} pages. "
                    "Inconsistent naming confuses AI entity resolution."
                ),
                "tags": ["entity-name", "entity-disambiguation", "identity-drift"],
                "root_cause_group": "entity_identity_drift",
                "suggested_action": {
                    "summary": "Standardise the organisation name across all pages and JSON-LD blocks.",
                    "priority": "high",
                    "effort": "medium"
                }
            })

    # Determine crawl coverage context
    pages_crawled = meta.get("pages_crawled", total)
    pages_discovered = meta.get("pages_discovered", pages_crawled)
    is_partial_crawl = pages_crawled < pages_discovered or meta.get("pages_skipped", 0) > 0 or meta.get("crawl_timeout_hit", False)

    # --- ENT-003: No About page ---
    is_doc_site = any(p.get("page_type") == "Documentation" or "/docs" in p.get("url", "").lower() for p in pages)
    all_urls = [p["url"].lower() for p in pages]
    all_titles = [p.get("title", "").lower() for p in pages]
    has_about = (
        any(p.get("page_type") == "About" for p in pages) or
        any(any(pat in u for pat in ABOUT_URL_PATTERNS) for u in all_urls) or
        any(any(pat in t for pat in ABOUT_TITLE_PATTERNS) for t in all_titles)
    )

    # In a partial crawl, check if About evidence exists in discovered links or unsampled types
    unsampled_types = meta.get("unsampled_page_types", [])
    has_unsampled_about = "About" in unsampled_types
    start_netloc = urlparse(start_url).netloc.lower()

    def is_internal_to_site(href: str) -> bool:
        if not href:
            return False
        p = urlparse(href)
        return not p.netloc or p.netloc.lower() == start_netloc

    all_discovered_links = [lnk for p in pages for lnk in p.get("links", [])]
    has_discovered_about_link = any(
        is_internal_to_site(lnk.get("href", "")) and (
            any(pat in (lnk.get("href") or "").lower() for pat in ABOUT_URL_PATTERNS) or
            any(w in (lnk.get("text") or "").lower() for w in ("about", "about us", "who we are", "our story", "our team", "leadership"))
        )
        for lnk in all_discovered_links
    )

    if not has_about and not is_doc_site and not (is_partial_crawl and (has_unsampled_about or has_discovered_about_link)):
        if is_partial_crawl:
            title_text = "No About page observed in crawl sample"
            conf = "low"
            sev = "medium"
            ev_text = (
                f"None of {total} crawled page(s) in the inspected sample ({total} of {pages_discovered} discovered pages) "
                f"match about-page patterns ({', '.join(ABOUT_URL_PATTERNS[:3])}, ...). "
                "Uncrawled pages may contain this content."
            )
            rec_text = "Consider ensuring an About page with org name, mission, and background is linked from primary navigation, or adding one if absent."
        else:
            sev = "medium" if (total <= 3 or (homepage and get_org_names_from_jsonld(homepage.get("json_ld", [])))) else "high"
            title_text = "No About page detected"
            conf = "low" if total <= 2 else "medium"
            ev_text = (
                f"None of {total} crawled URLs match about-page patterns "
                f"({', '.join(ABOUT_URL_PATTERNS[:3])}, ...) and no page title contains 'About'."
            )
            rec_text = "Consider creating an About page with org name, description, founding year, and mission."

        findings.append({
            "check_id": "ENT-003",
            "title": title_text,
            "category": "discoverability",
            "severity": sev,
            "confidence": conf,
            "affected_urls": [start_url],
            "evidence": ev_text,
            "tags": ["about-page", "entity-identity", "entity-disambiguation"],
            "suggested_action": {
                "summary": rec_text,
                "priority": sev,
                "effort": "medium"
            }
        })
    elif has_about:
        strengths.append({
            "title": "About page present for entity context",
            "category": "discoverability"
        })

    # --- ENT-004: No Contact page or contact info ---
    has_contact_page = any(
        p.get("page_type") == "Contact" or any(pat in u for pat in CONTACT_URL_PATTERNS) for u in all_urls
    )
    has_unsampled_contact = "Contact" in meta.get("unsampled_page_types", [])
    has_contact_in_links = any(
        is_internal_to_site(lnk.get("href", "")) and (
            any(pat in (lnk.get("href") or "").lower() for pat in CONTACT_URL_PATTERNS) or
            any(w in (lnk.get("text") or "").lower() for w in ("contact", "support", "help", "contact us"))
        )
        for lnk in all_discovered_links
    )
    if is_partial_crawl and (has_unsampled_contact or has_contact_in_links):
        has_contact_page = True

    has_contact_info = False
    for p in pages:
        # Check JSON-LD for contactPoint, telephone, email
        for block in p.get("json_ld", []):
            if isinstance(block, dict):
                if block.get("contactPoint") or block.get("telephone") or block.get("email"):
                    has_contact_info = True
                    break
        if has_contact_info:
            break
        sample = p.get("visible_text_sample", "") or ""
        for pat in CONTACT_TEXT_PATTERNS:
            if re.search(pat, sample):
                has_contact_info = True
                break
        if has_contact_info:
            break

    if not has_contact_page and not has_contact_info:
        if is_partial_crawl:
            title_text = "No contact page or contact information observed in crawl sample"
            conf = "low"
            sev = "medium"
            ev_text = (
                f"No URL matches contact-page patterns and no email, phone, or address "
                f"detected in visible text samples across {total} crawled pages in the inspected sample "
                f"({total} of {pages_discovered} discovered pages). Uncrawled pages may contain contact details."
            )
            rec_text = "Consider ensuring contact information or a dedicated Contact page is discoverable from site navigation."
        else:
            title_text = "No contact page or contact information found"
            conf = "medium"
            sev = "high"
            ev_text = (
                f"No URL matches contact-page patterns and no email, phone, or address "
                f"detected in visible text samples across {total} crawled pages."
            )
            rec_text = "Consider adding a Contact page with email, phone, and/or address."

        findings.append({
            "check_id": "ENT-004",
            "title": title_text,
            "category": "discoverability",
            "severity": sev,
            "confidence": conf,
            "affected_urls": [start_url],
            "evidence": ev_text,
            "tags": ["contact-page", "entity-identity"],
            "suggested_action": {
                "summary": rec_text,
                "priority": sev,
                "effort": "low"
            }
        })
    else:
        strengths.append({
            "title": "Contact information accessible",
            "category": "discoverability"
        })

    # --- ENT-005: No author attribution on blog/article pages ---
    blog_pages = []
    for p in pages:
        if p.get("page_type") == "Homepage":
            continue
        p_path = urlparse(p["url"]).path.lower().rstrip("/")
        if not p_path:
            continue
        if p.get("page_type") in ("Blog", "Article", "NewsArticle") or any(pat in p_path for pat in BLOG_URL_PATTERNS):
            blog_pages.append(p)

    if blog_pages:
        no_author_pages = []
        for p in blog_pages:
            # Check JSON-LD for author
            has_author_jsonld = False
            for block in p.get("json_ld", []):
                if isinstance(block, dict) and block.get("author"):
                    has_author_jsonld = True
                    break
            # Check visible text for "by [Name]" pattern
            sample = p.get("visible_text_sample", "") or ""
            has_author_text = bool(re.search(r'\bby\s+[A-Z][a-z]+', sample))
            if not has_author_jsonld and not has_author_text:
                no_author_pages.append(p)
        if no_author_pages:
            findings.append({
                "check_id": "ENT-005",
                "title": f"Author attribution missing on {len(no_author_pages)}/{len(blog_pages)} article pages",
                "category": "discoverability",
                "severity": "medium",
                "confidence": "medium",
                "affected_urls": [p["url"] for p in no_author_pages],
                "evidence": (
                    f"{len(no_author_pages)} blog/article pages have no author in JSON-LD "
                    "and no visible byline. AI agents cannot attribute content."
                ),
                "tags": ["author-attribution", "entity-identity"],
                "suggested_action": {
                    "summary": "Add author to Article JSON-LD and include visible bylines on article pages.",
                    "priority": "medium",
                    "effort": "low"
                }
            })

    # --- ENT-006: Entity name ambiguity risk ---
    if brand_name:
        name_words = normalise_name(brand_name).split()
        is_ambiguous = (
            len(brand_name) < 4 or
            (len(name_words) <= 2 and all(w in AMBIGUOUS_SHORT_NAMES_STOPWORDS for w in name_words))
        )
        if is_ambiguous:
            findings.append({
                "check_id": "ENT-006",
                "title": f"Brand name '{brand_name}' may be ambiguous or generic",
                "category": "discoverability",
                "severity": "medium",
                "confidence": "low",
                "affected_urls": [start_url],
                "evidence": (
                    f"Detected brand name '{brand_name}' is short ({len(brand_name)} chars) "
                    "or uses only common words, creating disambiguation risk for AI agents."
                ),
                "tags": ["entity-disambiguation", "entity-name"],
                "suggested_action": {
                    "summary": "Add disambiguatingDescription and sameAs to Organisation JSON-LD; use full legal name.",
                    "priority": "medium",
                    "effort": "low"
                }
            })

    # --- ENT-007: Missing sameAs in Organisation JSON-LD (Advisory / Optional) ---
    if homepage:
        hp_jsonld = homepage.get("json_ld", [])
        hp_org_names = get_org_names_from_jsonld(hp_jsonld)
        if hp_org_names:  # Has org JSON-LD
            if not has_same_as(hp_jsonld):
                findings.append({
                    "check_id": "ENT-007",
                    "title": "Organisation JSON-LD missing sameAs links",
                    "category": "discoverability",
                    "severity": "low",
                    "confidence": "high",
                    "affected_urls": [homepage["url"]],
                    "evidence": (
                        "Homepage Organization JSON-LD has no sameAs property. "
                        "While optional, authoritative sameAs references can assist AI models with entity disambiguation and cross-source corroboration."
                    ),
                    "tags": ["entity-disambiguation", "schema-org"],
                    "suggested_action": {
                        "summary": "Consider adding authoritative sameAs references where appropriate.",
                        "priority": "low",
                        "effort": "low"
                    }
                })
            else:
                strengths.append({
                    "title": "sameAs links in Organization schema support entity corroboration",
                    "category": "discoverability"
                })

    # --- ENT-008: Name inconsistency across explicit organization declarations (Req 7) ---
    # Organization identity must come only from explicit organization declarations:
    # Organization schema name, corroborated canonical root homepage title, or dedicated About organization content.
    # Do NOT infer organization identity from arbitrary H1 headings (articles, products, events, campaigns, search results, topics).
    declared_names = {}
    if homepage:
        hp_orgs = get_org_names_from_jsonld(homepage.get("json_ld", []))
        if hp_orgs:
            declared_names["homepage_jsonld"] = hp_orgs[0].strip()

        parsed_hp = urlparse(homepage.get("url", ""))
        is_canonical_root = parsed_hp.path in ("", "/") and not parsed_hp.query
        if is_canonical_root and homepage.get("title"):
            title_brand = homepage["title"].split("|")[0].split("-")[0].split("–")[0].strip()
            if len(title_brand) > 2:
                domain_netloc = urlparse(start_url).netloc.lower()
                clean_norm_title = normalise_name(title_brand)
                corroborated = False
                if hp_orgs and any(clean_norm_title in normalise_name(o) or normalise_name(o) in clean_norm_title for o in hp_orgs):
                    corroborated = True
                elif domain_netloc and any(part in clean_norm_title for part in domain_netloc.split(".") if part not in ("www", "com", "org", "net", "gov", "edu")):
                    corroborated = True
                if corroborated:
                    declared_names["homepage_title"] = title_brand

    for p in pages:
        if p.get("page_type") == "About":
            ab_orgs = get_org_names_from_jsonld(p.get("json_ld", []))
            if ab_orgs:
                declared_names["about_jsonld"] = ab_orgs[0].strip()
        elif p.get("page_type") == "Contact":
            ct_orgs = get_org_names_from_jsonld(p.get("json_ld", []))
            if ct_orgs:
                declared_names["contact_jsonld"] = ct_orgs[0].strip()

    # Explicit organization declaration in About heading only (e.g. "About [Brand]")
    HEAD_STRIP_RE = re.compile(r'^(about(\s+us)?|welcome\s+to)\s+', re.IGNORECASE)
    for p in pages:
        if p.get("page_type") == "About" and p.get("h1"):
            raw_h1 = p["h1"][0].strip()
            m = HEAD_STRIP_RE.match(raw_h1)
            if m:
                extracted = HEAD_STRIP_RE.sub("", raw_h1).strip()
                words = extracted.split()
                if 1 <= len(words) <= 4 and not any(w.lower() in ("our", "the", "history", "mission", "vision", "team", "story", "values", "overview", "board", "leadership") for w in words):
                    if any(s in extracted.lower() for s in ("inc", "corp", "ltd", "llc", "organization", "agency", "university", "institute")) or (brand_name and normalise_name(extracted) in normalise_name(brand_name)):
                        declared_names["about_h1"] = extracted

    canonical_norm = normalise_name(brand_name) if brand_name else ""
    distinct_norm_names = {}
    for elem, val in declared_names.items():
        n = normalise_name(val)
        if not n or len(n) <= 2 or n in ("about us", "contact us", "home", "welcome"):
            continue
        if canonical_norm and (n in canonical_norm or canonical_norm in n):
            continue
        distinct_norm_names.setdefault(n, []).append((elem, val))

    if len(distinct_norm_names) > 0 and canonical_norm and not any(f.get("check_id") == "ENT-002" for f in findings):
        names_summary = [f"{v[0][0]} ('{v[0][1]}')" for v in distinct_norm_names.values()]
        findings.append({
            "check_id": "ENT-008",
            "title": f"Inconsistent organization identity across key page elements ({len(distinct_norm_names) + 1} variations)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "affected_urls": [homepage["url"]] if homepage else [start_url],
            "evidence": (
                f"Disparate identity signals detected vs canonical '{brand_name}': {', '.join(names_summary[:3])}. "
                "AI search agents cross-reference title, H1, and JSON-LD to ground entity identity."
            ),
            "tags": ["entity-name", "entity-identity", "identity-drift"],
            "root_cause_group": "entity_identity_drift",
            "suggested_action": {
                "summary": "Align organization name consistently across Title, H1 headings, and JSON-LD schema.",
                "priority": "medium",
                "effort": "low"
            }
        })

    # --- ENT-009: Fact consistency - conflicting founding years or locations (Req 7, 12) ---
    founding_years = set()
    locations = set()
    founding_re = re.compile(r'\b(?:founded|established|est\.?)\s+(?:in\s+)?((?:19|20)\d{2})\b', re.IGNORECASE)

    for p in pages:
        # Check text sample for founding years
        sample = p.get("visible_text_sample", "")
        for m in founding_re.finditer(sample):
            founding_years.add(m.group(1))

        # Check JSON-LD foundingDate
        for block in p.get("json_ld", []):
            if isinstance(block, dict):
                fd = str(block.get("foundingDate") or "")
                if fd and len(fd) >= 4 and fd[:4].isdigit():
                    founding_years.add(fd[:4])
                addr = block.get("address")
                if isinstance(addr, dict):
                    loc_text = f"{addr.get('addressLocality', '')} {addr.get('addressCountry', '')}".strip()
                    if loc_text:
                        locations.add(loc_text)

    if len(founding_years) > 1:
        findings.append({
            "check_id": "ENT-009",
            "title": f"Conflicting founding years detected across pages ({', '.join(sorted(founding_years))})",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "affected_urls": [p["url"] for p in pages],
            "evidence": (
                f"Discrepancy in company founding year: {sorted(founding_years)} found across crawled content. "
                "Factual contradictions severely degrade AI confidence and lead to incorrect answers."
            ),
            "tags": ["entity-identity", "contradiction", "fact-consistency"],
            "root_cause_group": "entity_identity_drift",
            "suggested_action": {
                "summary": "Verify and align founding dates across all website copy and JSON-LD markup.",
                "priority": "high",
                "effort": "low"
            }
        })

    return findings, strengths


def main():
    args = parse_args()
    try:
        snapshot = load_snapshot(args.snapshot)
    except FileNotFoundError:
        print(f"[ERROR] Snapshot not found: {args.snapshot}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"[ERROR] Invalid JSON: {e}", file=sys.stderr)
        sys.exit(1)

    findings, strengths = run_checks(snapshot)
    output = {"skill": SKILL_NAME, "findings": findings, "strengths": strengths}

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"[OK] {SKILL_NAME}: {len(findings)} finding(s), {len(strengths)} strength(s) → {args.output}",
          file=sys.stderr)
    print(args.output)


if __name__ == "__main__":
    main()
