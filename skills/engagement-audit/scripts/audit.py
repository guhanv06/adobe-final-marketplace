#!/usr/bin/env python3
"""
audit.py — engagement-audit skill

Checks visitor orientation, navigation clarity, CTA presence, and dead-end pages
from snapshot.json.

Usage:
    python audit.py --snapshot snapshot.json --output engagement_findings.json
"""

import argparse
import json
import re
import sys
from urllib.parse import urlparse

SKILL_NAME = "engagement-audit"

CTA_KEYWORDS = [
    "get started", "try", "sign up", "register", "buy", "shop", "contact us",
    "book", "request a demo", "request demo", "learn more", "start free",
    "free trial", "demo", "download", "subscribe", "join", "explore",
    "get access", "start now", "order now", "get quote", "schedule",
    "apply", "apply now", "admissions", "enroll", "inquire",
    "quickstart", "installation", "docs", "documentation", "api reference",
    "shop now", "add to cart", "menu", "view menu", "reserve",
    "view jobs", "open positions", "get tickets", "rsvp"
]
VALUE_PROP_KEYWORDS = [
    "help", "solution", "platform", "service", "product", "tool",
    "enables", "makes", "provides", "lets you", "for teams", "for business",
    "for companies", "we build", "we create", "we provide", "we help"
]
CONTACT_LINK_KEYWORDS = ["contact", "support", "help", "chat", "reach us", "get help"]
ABOUT_URL_PATTERNS = ["/about", "/who", "/story", "/team", "/company"]
ABOUT_TITLE_PATTERNS = ["about", "who we are", "our team"]
NAVIGATION_STOP_WORDS = {"home", "back", "next", "previous", "menu", "close", "open", "", "#"}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--snapshot", default="snapshot.json")
    p.add_argument("--output", default="engagement_findings.json")
    return p.parse_args()


def load_snapshot(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def url_depth(url: str) -> int:
    """Return path depth (number of segments, ignoring trailing slash)."""
    path = urlparse(url).path.rstrip("/")
    if not path:
        return 0
    return len(path.split("/")) - 1


def has_cta(link_texts: list) -> bool:
    combined = " ".join(t.lower().strip() for t in link_texts)
    return any(kw in combined for kw in CTA_KEYWORDS)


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

    # --- ENG-001: No primary CTA on homepage ---
    if homepage:
        hp_link_texts = [lnk.get("text", "") for lnk in homepage.get("links", [])
                         if lnk.get("is_internal")]
        hp_all_texts = [lnk.get("text", "") for lnk in homepage.get("links", [])]
        all_texts_sample = [t for t in hp_all_texts if t.strip()][:20]

        if not has_cta(hp_all_texts):
            findings.append({
                "check_id": "ENG-001",
                "title": "No primary call-to-action found on homepage",
                "category": "engagement",
                "severity": "high",
                "confidence": "medium",
                "affected_urls": [homepage["url"]],
                "evidence": (
                    f"Homepage ({homepage['url']}) has no link text matching CTA patterns. "
                    f"Actual link texts found: {all_texts_sample[:10]}."
                ),
                "tags": ["cta", "value-proposition"],
                "suggested_action": {
                    "summary": "Add a prominent primary CTA button above the fold (e.g. 'Get Started', 'Try Free').",
                    "priority": "high",
                    "effort": "low"
                }
            })
        else:
            strengths.append({
                "title": "Homepage has a clear primary call-to-action",
                "category": "engagement"
            })

    # --- ENG-002: Homepage lacks value proposition ---
    if homepage:
        hp_sample = homepage.get("visible_text_sample", "") or ""
        hp_h1_h2_texts = " ".join(
            h["text"] for h in homepage.get("headings", [])
            if h["level"] <= 2
        )
        has_value_prop = (
            len(hp_h1_h2_texts) >= 50 or
            any(kw in hp_sample.lower() for kw in VALUE_PROP_KEYWORDS)
        )
        if not has_value_prop and homepage.get("visible_text_length", 0) < 200:
            findings.append({
                "check_id": "ENG-002",
                "title": "Homepage lacks a clear value proposition",
                "category": "engagement",
                "severity": "high",
                "confidence": "medium",
                "affected_urls": [homepage["url"]],
                "evidence": (
                    f"Homepage heading text: '{hp_h1_h2_texts[:200] or 'none'}'. "
                    f"Visible text sample: '{hp_sample[:200] or 'empty'}'. "
                    "No clear statement of who the product/service is for or what it does."
                ),
                "tags": ["value-proposition"],
                "suggested_action": {
                    "summary": "Add an H1 stating who you help and how; add a sub-headline with one key benefit.",
                    "priority": "high",
                    "effort": "low"
                }
            })

    # --- ENG-003: Navigation has no visible labels ---
    if homepage:
        internal_link_texts = [
            lnk.get("text", "").strip()
            for lnk in homepage.get("links", [])
            if lnk.get("is_internal") and lnk.get("text", "").strip()
        ]
        meaningful_nav_texts = [
            t for t in internal_link_texts
            if len(t) > 2 and t.lower() not in NAVIGATION_STOP_WORDS
        ]
        if len(meaningful_nav_texts) < 3:
            findings.append({
                "check_id": "ENG-003",
                "title": "Navigation has fewer than 3 meaningful text labels",
                "category": "engagement",
                "severity": "high",
                "confidence": "medium",
                "affected_urls": [homepage["url"]],
                "evidence": (
                    f"Homepage has only {len(meaningful_nav_texts)} meaningful internal link "
                    f"text(s): {meaningful_nav_texts}. Navigation may be icon-only or unlabelled."
                ),
                "tags": ["navigation"],
                "suggested_action": {
                    "summary": "Add visible text labels to all navigation items; avoid icon-only navigation.",
                    "priority": "high",
                    "effort": "medium"
                }
            })
        else:
            strengths.append({
                "title": "Site navigation has descriptive text labels",
                "category": "engagement"
            })

    # --- ENG-004: Dead-end pages (Req 9, 23) ---
    # Terminal pages (docs, careers, policies) or pages with breadcrumbs should not be flagged blindly as dead ends.
    terminal_types = {"Documentation", "Careers", "Contact"}
    ok_pages = [p for p in pages if p.get("status_code", 200) == 200]
    dead_end_pages = [
        p for p in ok_pages
        if not any(lnk.get("is_internal") for lnk in p.get("links", []))
        and p.get("page_type") not in terminal_types
        and not any(term in p.get("url", "").lower() for term in ("/docs", "/careers", "/privacy", "/terms", "/support"))
    ]
    dead_end_ratio = len(dead_end_pages) / max(len(ok_pages), 1)
    if dead_end_ratio > 0.15:
        findings.append({
            "check_id": "ENG-004",
            "title": f"Dead-end pages with no internal links on {len(dead_end_pages)}/{len(ok_pages)} pages",
            "category": "engagement",
            "severity": "medium",
            "confidence": "high",
            "affected_urls": [p["url"] for p in dead_end_pages],
            "evidence": (
                f"{len(dead_end_pages)} of {len(ok_pages)} non-terminal pages ({dead_end_ratio*100:.0f}%) "
                "have no outbound internal links. Visitors arriving at these pages have no "
                "clear next step."
            ),
            "tags": ["dead-end", "navigation"],
            "suggested_action": {
                "summary": "Add navigation links, related content, or a footer to all dead-end pages.",
                "priority": "medium",
                "effort": "medium"
            }
        })
    elif len(dead_end_pages) == 0:
        strengths.append({
            "title": "No dead-end pages found — all pages have onward navigation",
            "category": "engagement"
        })

    # Determine crawl coverage context
    pages_crawled = meta.get("pages_crawled", total)
    pages_discovered = meta.get("pages_discovered", pages_crawled)
    is_partial_crawl = pages_crawled < pages_discovered or meta.get("pages_skipped", 0) > 0 or meta.get("crawl_timeout_hit", False)

    # --- ENG-005: No About/orientation page ---
    all_urls_lower = [p["url"].lower() for p in pages]
    all_titles_lower = [p.get("title", "").lower() for p in pages]
    has_about = (
        any(p.get("page_type") == "About" for p in pages) or
        any(any(pat in u for pat in ABOUT_URL_PATTERNS) for u in all_urls_lower) or
        any(any(pat in t for pat in ABOUT_TITLE_PATTERNS) for t in all_titles_lower)
    )
    is_doc_site = any(p.get("page_type") == "Documentation" or "/docs" in p.get("url", "").lower() for p in pages)

    # In a partial crawl, inspect internal link evidence across crawled pages and unsampled types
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
            title_text = "No About or team page observed in crawl sample"
            conf = "low"
            sev = "medium"
            ev_text = (
                f"None of {total} crawled page(s) in the inspected sample ({total} of {pages_discovered} discovered pages) "
                "match about/team page patterns. Uncrawled pages may contain this content."
            )
            rec_text = "Consider ensuring the About or team page is linked from primary navigation and discoverable by crawlers, or adding one if absent."
        else:
            title_text = "No About or team page detected"
            conf = "medium"
            sev = "medium"
            ev_text = (
                f"None of {total} crawled URLs match about/team page patterns, and no title "
                "contains 'About' or 'Our Team'. First-time visitors cannot learn who is "
                "behind the site."
            )
            rec_text = "Consider creating an About page introducing the team/company and mission."

        findings.append({
            "check_id": "ENG-005",
            "title": title_text,
            "category": "engagement",
            "severity": sev,
            "confidence": conf,
            "affected_urls": [start_url],
            "evidence": ev_text,
            "tags": ["about-page", "navigation", "value-proposition"],
            "suggested_action": {
                "summary": rec_text,
                "priority": sev,
                "effort": "medium"
            }
        })

    # --- ENG-006: Navigation depth > 4 ---
    deep_pages = [p for p in pages if url_depth(p["url"]) > 4]
    deep_ratio = len(deep_pages) / total
    if deep_ratio > 0.25:
        findings.append({
            "check_id": "ENG-006",
            "title": f"Deep URL structure on {len(deep_pages)}/{total} pages (depth > 4)",
            "category": "engagement",
            "severity": "medium",
            "confidence": "medium",
            "affected_urls": [p["url"] for p in deep_pages],
            "evidence": (
                f"{len(deep_pages)} pages ({deep_ratio*100:.0f}%) have URL path depth > 4 "
                f"(e.g. {deep_pages[0]['url'] if deep_pages else 'N/A'}). "
                "Deep structures make content hard to discover."
            ),
            "tags": ["navigation"],
            "suggested_action": {
                "summary": "Flatten site architecture; important content should be reachable within 3 clicks.",
                "priority": "medium",
                "effort": "high"
            }
        })

    # --- ENG-007: Thin pages with no engagement signals ---
    stub_pages = [
        p for p in pages
        if (p.get("visible_text_length", 9999) < 150 and
            not any(lnk.get("is_internal") for lnk in p.get("links", [])) and
            not p.get("images") and
            p.get("status_code", 200) == 200)
    ]
    if stub_pages:
        findings.append({
            "check_id": "ENG-007",
            "title": f"Stub/placeholder pages with no content or navigation ({len(stub_pages)} pages)",
            "category": "engagement",
            "severity": "medium",
            "confidence": "medium",
            "affected_urls": [p["url"] for p in stub_pages],
            "evidence": (
                f"{len(stub_pages)} page(s) have <150 visible characters, zero internal links, "
                "and zero images. These appear to be placeholders served to live users."
            ),
            "tags": ["dead-end", "thin-content"],
            "suggested_action": {
                "summary": "Remove or consolidate stub pages; ensure every published page has meaningful content.",
                "priority": "medium",
                "effort": "medium"
            }
        })

    # --- ENG-008: No contact/support link ---
    all_link_texts = []
    for p in pages:
        for lnk in p.get("links", []):
            all_link_texts.append(lnk.get("text", "").lower())
    has_contact_link = any(
        any(kw in t for kw in CONTACT_LINK_KEYWORDS)
        for t in all_link_texts
    )
    has_unsampled_contact = "Contact" in meta.get("unsampled_page_types", [])
    has_contact_in_links = any(
        is_internal_to_site(lnk.get("href", "")) and (
            any(kw in (lnk.get("text") or "").lower() for kw in CONTACT_LINK_KEYWORDS) or
            any(pat in (lnk.get("href") or "").lower() for pat in ("/contact", "/support", "/help"))
        )
        for p in pages for lnk in p.get("links", [])
    )
    if is_partial_crawl and (has_unsampled_contact or has_contact_in_links):
        has_contact_link = True

    if not has_contact_link:
        if is_partial_crawl:
            title_text = "No contact or support link observed in crawl sample"
            conf = "low"
            ev_text = (
                f"No link text across {total} crawled pages in the inspected sample "
                f"({total} of {pages_discovered} discovered pages) matches contact/support patterns. "
                "Uncrawled pages may contain support links."
            )
            rec_text = "Consider ensuring contact and support links are present in primary navigation or site-wide footer."
        else:
            title_text = "No contact or support link found across any crawled page"
            conf = "medium"
            ev_text = (
                f"No link text across {total} crawled pages matches contact/support patterns "
                f"({', '.join(CONTACT_LINK_KEYWORDS[:4])}, ...)."
            )
            rec_text = "Consider adding a 'Contact' or 'Support' link to the site header or footer."

        findings.append({
            "check_id": "ENG-008",
            "title": title_text,
            "category": "engagement",
            "severity": "low",
            "confidence": conf,
            "affected_urls": [start_url],
            "evidence": ev_text,
            "tags": ["contact-page", "navigation", "cta"],
            "suggested_action": {
                "summary": rec_text,
                "priority": "low",
                "effort": "low"
            }
        })

    # --- ENG-009: Non-descriptive internal link anchors in primary navigation ---
    # Guardrail: No rigid >40% threshold as sole trigger. Combines proportion and navigational prominence.
    vague_anchors = {"click here", "read more", "here", "learn more", "more", "details", "link", "view"}
    vague_links_found = []
    total_internal_links = 0
    vague_on_homepage = 0

    for p in pages:
        is_home = (p["url"] == start_url or p.get("final_url") == start_url or p == homepage)
        for l in p.get("links", []):
            if l.get("is_internal"):
                total_internal_links += 1
                txt = (l.get("text") or "").strip().lower()
                if txt in vague_anchors:
                    vague_links_found.append((p["url"], l.get("href"), txt))
                    if is_home:
                        vague_on_homepage += 1

    if total_internal_links >= 5:
        vague_ratio = len(vague_links_found) / total_internal_links
        if (vague_ratio > 0.35 and len(vague_links_found) >= 3) or vague_on_homepage >= 3:
            affected = list(dict.fromkeys(url for url, _, _ in vague_links_found))
            sample_vague = [f"'{txt}'" for _, _, txt in vague_links_found[:3]]
            findings.append({
                "check_id": "ENG-009",
                "title": f"Non-descriptive link anchor text ({len(vague_links_found)} links on {len(affected)} page(s))",
                "category": "engagement",
                "severity": "medium",
                "confidence": "high",
                "affected_urls": affected,
                "evidence": (
                    f"{len(vague_links_found)} internal links use generic anchor text (e.g. "
                    f"{', '.join(sample_vague)}). "
                    "Vague anchors impede autonomous AI agents and assistive tools from predicting destination context."
                ),
                "tags": ["anchor-text", "navigation"],
                "suggested_action": {
                    "summary": "Consider replacing generic anchor text like 'click here' or 'read more' with descriptive destination labels.",
                    "priority": "medium",
                    "effort": "low"
                }
            })

    # --- ENG-010: Core orientation page isolated from primary navigation ---
    if homepage:
        def normalize_link_target(u: str) -> str:
            if not u:
                return ""
            p = urlparse(u)
            netloc = p.netloc.lower().removeprefix("www.")
            path = p.path.lower().rstrip("/")
            return f"{netloc}{path}"

        def is_corroborated_orientation_page(p: dict) -> bool:
            pt = p.get("page_type", "")
            if pt not in ("About", "Contact", "Pricing"):
                return False
            t_lower = (p.get("title") or "").lower()
            h1_lower = " ".join((h or "").lower() for h in p.get("h1", []))
            schemas = set()
            for b in p.get("json_ld", []):
                if isinstance(b, dict):
                    t = b.get("@type", "")
                    types = t if isinstance(t, list) else [t]
                    schemas.update(types)

            has_nav_prominence = p.get("nav_count", 0) > 0 or p.get("depth", 1) <= 1 or p.get("importance_score", 0) >= 75

            if pt == "About":
                has_schema = bool(schemas & {"AboutPage"})
                has_content = any(w in t_lower or w in h1_lower for w in (
                    "about us", "about our", "who we are", "company overview", "our story", "our mission", "leadership"
                ))
                return has_schema or (has_content and has_nav_prominence)
            elif pt == "Contact":
                has_schema = bool(schemas & {"ContactPage"})
                has_content = any(w in t_lower or w in h1_lower for w in (
                    "contact us", "contact our", "get in touch", "reach us"
                ))
                return has_schema or (has_content and has_nav_prominence)
            elif pt == "Pricing":
                has_schema = bool(schemas & {"Offer", "AggregateOffer", "PriceSpecification"})
                has_content = any(w in t_lower or w in h1_lower for w in (
                    "pricing", "plans & pricing", "choose your plan", "subscription rates"
                ))
                return has_schema or (has_content and has_nav_prominence)
            return False

        homepage_targets = set()
        base_netloc = urlparse(start_url).netloc.lower().removeprefix("www.")
        for l in homepage.get("links", []):
            href = l.get("href") or ""
            if href:
                norm = normalize_link_target(href)
                if norm:
                    homepage_targets.add(norm)
                if href.startswith("/"):
                    homepage_targets.add(f"{base_netloc}{href.lower().split('?')[0].split('#')[0].rstrip('/')}")

        isolated_pages = []
        for p in pages:
            if p["url"] == start_url or p.get("final_url") == start_url or p == homepage:
                continue
            pt = p.get("page_type")
            if pt in ("About", "Contact", "Pricing"):
                target_u = normalize_link_target(p.get("url", ""))
                target_fu = normalize_link_target(p.get("final_url", ""))
                if target_u not in homepage_targets and target_fu not in homepage_targets:
                    is_corroborated = is_corroborated_orientation_page(p)
                    isolated_pages.append((p["url"], pt, is_corroborated))

        if isolated_pages and len(homepage.get("links", [])) >= 2:
            corroborated_isolated = [item for item in isolated_pages if item[2]]
            secondary_isolated = [item for item in isolated_pages if not item[2]]

            if corroborated_isolated:
                findings.append({
                    "check_id": "ENG-010",
                    "title": f"Core orientation page(s) isolated from homepage navigation ({len(corroborated_isolated)} page(s))",
                    "category": "engagement",
                    "severity": "medium",
                    "confidence": "high",
                    "affected_urls": [url for url, _, _ in corroborated_isolated],
                    "evidence": (
                        f"{len(corroborated_isolated)} core orientation page(s) exist in the site crawl but are not directly linked "
                        f"from the homepage: {', '.join(f'{url} ({pt})' for url, pt, _ in corroborated_isolated[:3])}. "
                        "Key brand identity, about, and contactability pages should be reachable from top-level site navigation."
                    ),
                    "tags": ["isolated-page", "navigation"],
                    "suggested_action": {
                        "summary": "Consider adding clear header or footer navigation links on the homepage to all core orientation pages.",
                        "priority": "medium",
                        "effort": "low"
                    }
                })
            elif secondary_isolated:
                findings.append({
                    "check_id": "ENG-010",
                    "title": f"Secondary informational page(s) not linked from homepage navigation ({len(secondary_isolated)} page(s))",
                    "category": "engagement",
                    "severity": "low",
                    "confidence": "medium",
                    "affected_urls": [url for url, _, _ in secondary_isolated],
                    "evidence": (
                        f"{len(secondary_isolated)} secondary informational page(s) exist in the site crawl but are not directly linked "
                        f"from the homepage: {', '.join(f'{url} ({pt})' for url, pt, _ in secondary_isolated[:3])}. "
                        "Informational and support endpoints benefit from clear navigation discovery."
                    ),
                    "tags": ["isolated-page", "navigation"],
                    "suggested_action": {
                        "summary": "Consider reviewing whether these secondary pages should be linked in site navigation or footer.",
                        "priority": "low",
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
