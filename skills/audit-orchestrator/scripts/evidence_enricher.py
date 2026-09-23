#!/usr/bin/env python3
"""
evidence_enricher.py — Centralized deterministic evidence & recommendation enricher.

Phase 10C: Enhances audit findings with:
  1. Contextual, traceable URL-associated evidence.
  2. Grounded what_detected and observed_signal (never invented).
  3. Real quantified crawl scope with actual denominators and sample caveats.
  4. Conservative "Why AI Cares" explanations (no ranking/citation promises).
  5. Actionable mechanism, recommendation, expected benefit, and heuristic effort.
  6. Preserves backward compatibility and existing finding schema.

Usage:
    from evidence_enricher import enrich_finding, enrich_all_findings
"""

import re
import sys
from typing import Any

# Tag priority order: specific defect tags are prioritized before generic category tags
TAG_PRIORITY_ORDER = [
    # Defect-specific tags first
    "anchor-text",
    "isolated-page",
    "dead-end",
    "broken-link",
    "page-title",
    "meta-description",
    "h1-tag",
    "heading-structure",
    "entity-name",
    "identity-drift",
    "entity-disambiguation",
    "entity-identity",
    "author-attribution",
    "social-profiles",
    "price-conflict",
    "schema-conflict",
    "stale-date",
    "freshness",
    "contradiction",
    "robots-txt",
    "noindex",
    "http-error",
    "redirect",
    "canonical",
    "js-render",
    "thin-content",
    "contact-page",
    "cta",
    "about-page",
    "navigation",
    "internal-linking",
    "json-ld",
    "schema-org",
    "structured-data",
    # Broad category tags last
    "crawlability",
    "discoverability",
    "engagement"
]

# Conservative "Why AI Cares" mapping based on technical categories / tags
WHY_AI_CARES_MAP = {
    "anchor-text": (
        "Non-descriptive link anchor text (such as 'click here' or 'learn more') can make it harder "
        "for retrieval agents to infer destination content and link relevance without fetching the target page."
    ),
    "isolated-page": (
        "Core orientation and brand identity pages that are not reachable from primary navigation "
        "may be overlooked by automated crawlers traversing from top-level entry points."
    ),
    "navigation": (
        "Clear top-level navigation enables retrieval crawlers to efficiently traverse the site hierarchy "
        "and index primary brand orientation pages, which may otherwise require deep traversal."
    ),
    "dead-end": (
        "Terminal dead-end pages lack onward links, causing automated crawlers to stop traversing "
        "and potentially leaving related content undiscovered."
    ),
    "broken-link": (
        "Broken internal links cause crawler traversal failures and can lead automated agents "
        "to attempt retrieving nonexistent resources."
    ),
    "about-page": (
        "The absence or isolation of an orientation page can make it harder for AI systems "
        "to verify brand background, leadership, and organization mission."
    ),
    "author-attribution": (
        "Missing author bylines and credentials may reduce content authority and provenance signals "
        "used by AI evaluation systems to verify editorial expertise."
    ),
    "social-profiles": (
        "Unlinked or missing official social channels can make cross-platform entity verification "
        "and disambiguation harder for automated knowledge graphs."
    ),
    "page-title": (
        "Missing or generic title tags reduce machine-readable document relevance signals, "
        "which can make it harder for AI retrieval agents to accurately determine page subject matter."
    ),
    "meta-description": (
        "Missing meta descriptions reduce concise summary signals, which may cause retrieval agents "
        "to rely on heuristic text snippets that can misrepresent page content."
    ),
    "h1-tag": (
        "Missing top-level H1 headings make it harder for language models and semantic extractors "
        "to identify the primary topic of the page."
    ),
    "heading-structure": (
        "Unstructured or missing H1/heading hierarchies make it harder for language models to segment "
        "the document and determine core page topics."
    ),
    "entity-name": (
        "Inconsistent brand naming across pages can cause entity disambiguation ambiguity for AI models, "
        "potentially conflating the brand with separate entities or subsidiaries."
    ),
    "entity-disambiguation": (
        "Ambiguous entity naming makes automated entity resolution harder for AI agents, "
        "which may result in fragmented or inconsistent brand representations."
    ),
    "identity-drift": (
        "Variations in brand naming across pages can reduce the reliability of entity extraction, "
        "making it harder for AI models to associate content with the correct brand."
    ),
    "entity-identity": (
        "Inconsistent or absent brand identity attributes make entity disambiguation difficult for AI models, "
        "potentially causing the brand to be conflated with competitors or unrelated entities."
    ),
    "crawlability": (
        "Retrieval agents and search bots may be blocked or delayed from indexing this page, "
        "which can cause brand content to be absent from agent knowledge bases."
    ),
    "robots-txt": (
        "Crawler directives restrict automated user-agents from accessing these paths, "
        "which may prevent AI retrieval systems from inspecting or summarizing the underlying content."
    ),
    "noindex": (
        "Noindex directives instruct search engines and indexing bots to omit the page, "
        "which can make the content inaccessible to standard retrieval pipelines."
    ),
    "redirect": (
        "Excessive or broken redirect chains consume crawler request budgets and may lead "
        "to incomplete content retrieval or dropped citations."
    ),
    "http-error": (
        "Server and client HTTP errors prevent retrieval agents from reading page content, "
        "potentially leading to failed lookups and missing answers."
    ),
    "canonical": (
        "Missing or conflicting canonical declarations can cause retrieval agents to treat "
        "identical pages as separate documents, potentially reducing machine-readable clarity and citation consistency."
    ),
    "js-render": (
        "Primary content requiring client-side JavaScript execution may fail to render for static "
        "HTTP retrieval bots, reducing machine-readable clarity."
    ),
    "thin-content": (
        "Sparse text content provides insufficient semantic context for AI agents, which may "
        "reduce answer confidence or produce shallow summaries."
    ),
    "schema-org": (
        "Without explicit Schema.org structured data, agents must rely on heuristic text parsing, "
        "which can reduce confidence in extracted facts and entity relationships."
    ),
    "json-ld": (
        "Structured data blocks that are missing or invalid cannot be parsed by semantic extractors, "
        "limiting machine comprehension of products, services, or organization details."
    ),
    "freshness": (
        "Outdated dates or stale copyright indicators can cause retrieval agents to lower the temporal "
        "confidence of extracted information, favoring newer third-party sources."
    ),
    "stale-date": (
        "Stale date indicators can cause temporal reasoning agents to assume content is obsolete, "
        "potentially discounting valid brand policies or pricing."
    ),
    "contradiction": (
        "Conflicting factual claims between visible content and structured markup create ambiguity, "
        "which may prompt agents to flag findings as unverified or reduce citation confidence."
    ),
    "internal-linking": (
        "Isolated pages and broken internal links can prevent automated crawlers from traversing the site graph, "
        "which may leave secondary content undiscovered."
    ),
    "cta": (
        "Ambiguous action points or missing structured contact endpoints can make it harder for AI agents "
        "to guide users through reliable conversion or inquiry flows."
    ),
    "contact-page": (
        "Without clear machine-readable contact mechanisms, AI agents may be unable to reliably answer direct inquiries "
        "about customer support or official communication channels."
    )
}

# Mechanism explanation map
MECHANISM_MAP = {
    "anchor-text": "Descriptive link anchor text conveys destination context and semantic relationships to automated parsers and language models.",
    "isolated-page": "Pages isolated from primary navigation require deep traversal to locate, reducing crawler discovery probability.",
    "navigation": "Primary navigation menus establish the core information architecture and topic hierarchy traversed by discovery crawlers.",
    "dead-end": "Pages without outbound internal links terminate crawler traversal and leave visitors without next steps.",
    "broken-link": "Broken internal links returning 4xx/5xx HTTP status codes break traversal pathways for automated indexing systems.",
    "about-page": "About and team pages provide foundational entity identity, mission, and background metadata for organization verification.",
    "author-attribution": "Author metadata establishes editorial accountability and domain expertise (E-E-A-T) signals.",
    "social-profiles": "External profile links corroborate organization identity across third-party knowledge bases.",
    "page-title": "HTML title elements serve as primary machine-readable identifiers for document topic categorization.",
    "meta-description": "Meta description tags provide concise, author-curated summaries consumed by search indexing and retrieval pipelines.",
    "h1-tag": "The top-level H1 element is the primary semantic heading used by automated extractors to establish document context.",
    "heading-structure": "Semantic heading trees (H1-H6) outline content structure for automated document summarizers.",
    "entity-name": "Entity resolution algorithms match organization and brand names across documents to build coherent knowledge graph nodes.",
    "entity-disambiguation": "Entity extractors require consistent naming signals across URLs to resolve entity identity without ambiguity.",
    "identity-drift": "Name variations across crawled pages create conflicting signals for automated entity deduplication pipelines.",
    "entity-identity": "Entity extractors require corroborated name, URL, and description signals to verify identity.",
    "crawlability": "Retrieval bots encounter HTTP-level blocking or crawler exclusions during page fetch.",
    "robots-txt": "robots.txt Disallow directives prevent AI scrapers and web spiders from requesting the resource.",
    "noindex": "Noindex directives in meta robots or X-Robots-Tag headers instruct automated indexers to drop the document.",
    "redirect": "Multi-hop redirect chains or loops exceed crawler budget limits or cause connection aborts.",
    "http-error": "HTTP status codes >= 400 indicate unreachable resources or server configuration errors.",
    "canonical": "Absence of canonical links prevents agents from identifying the authoritative source URL.",
    "js-render": "Page content relies on client-side JS hydration that is skipped by lightweight HTTP retrieval tools.",
    "thin-content": "Low visible text volume yields insufficient tokens for document embedding and retrieval.",
    "schema-org": "Search engines and LLM crawlers parse JSON-LD to build knowledge graphs; absence forces heuristic text parsing.",
    "json-ld": "Malformed JSON-LD syntax or missing mandatory @context/@type breaks semantic JSON-LD parsers.",
    "freshness": "Temporal markers (dates, copyright) are evaluated by agents to assess information obsolescence.",
    "stale-date": "Stale timestamps and temporal markers signal outdated data to freshness-sensitive retrieval engines.",
    "contradiction": "Cross-page discrepancies undermine automated consistency checks in answer generation.",
    "internal-linking": "Orphan pages with zero inbound internal links are often skipped during discovery crawls.",
    "cta": "Actionable interactive elements lacking clear action intent or contact metadata cannot be acted on by autonomous agents.",
    "contact-page": "Missing contact endpoints leave retrieval bots unable to resolve support or communication intents."
}

# Expected benefit map
EXPECTED_BENEFIT_MAP = {
    "anchor-text": "Can help automated crawlers and language models infer destination context more accurately and traverse navigation paths efficiently.",
    "isolated-page": "Can make primary orientation and brand identity pages easier for automated crawlers to discover directly from top-level navigation.",
    "navigation": "Can improve site hierarchy traversal and make core resources easier for automated systems to discover from entry pages.",
    "dead-end": "Can help maintain navigation flow across the site graph, making related content easier for automated crawlers to discover.",
    "broken-link": "Can reduce traversal errors and help automated crawlers reach valid internal resources without encountering broken endpoints.",
    "about-page": "Can provide clearer organization background, leadership, and mission context to assist automated entity verification.",
    "author-attribution": "Can provide explicit editorial attribution and improve machine-readable provenance signals for content evaluation.",
    "social-profiles": "Can assist automated systems with multi-source entity verification across official brand channels.",
    "page-title": "Can provide clearer document topic signals for automated indexing and retrieval systems.",
    "meta-description": "Can provide concise summary context to help automated systems interpret and summarize page content.",
    "h1-tag": "Can provide a clear top-level topic heading to assist automated document segmentation and content extraction.",
    "heading-structure": "Can improve machine-readable document structure and reduce ambiguity during automated topic extraction.",
    "entity-name": "Can improve consistency in automated entity resolution and reduce naming ambiguity across systems.",
    "entity-disambiguation": "Can help automated models more reliably associate crawled content with the canonical brand identity.",
    "identity-drift": "Can reduce naming variations across site pages, assisting automated entity resolution.",
    "entity-identity": "Can reduce ambiguity for automated entity resolution across external knowledge platforms.",
    "crawlability": "Can make public content accessible to search crawlers and automated retrieval systems.",
    "robots-txt": "Can allow automated crawlers and retrieval tools to access and inspect approved public content.",
    "noindex": "Can make approved content eligible for discovery and inclusion in search and retrieval databases.",
    "redirect": "Can reduce request latency and make destination URLs easier for automated crawlers to resolve directly.",
    "http-error": "Can restore resource availability for visitors and automated retrieval systems.",
    "canonical": "Can help automated systems identify the authoritative URL and reduce duplicate document ambiguity.",
    "js-render": "Can make complete page content readable by lightweight, static HTTP retrieval systems.",
    "thin-content": "Can provide richer semantic context to assist automated summarization and extraction systems.",
    "schema-org": "Can provide explicit machine-readable metadata that makes facts and entity relationships easier for automated systems to interpret.",
    "json-ld": "Can allow JSON-LD parsers to cleanly ingest structured brand, product, or service records.",
    "freshness": "Can provide clearer temporal signals to help automated systems interpret content currency.",
    "stale-date": "Can reduce the risk of automated systems misinterpreting current offerings as outdated.",
    "contradiction": "Can reduce discrepancies between markup and visible text, helping automated systems extract consistent facts.",
    "internal-linking": "Can make deeper content easier for automated discovery crawlers to locate across the site graph.",
    "cta": "Can make official action endpoints and contact pathways clearer for automated systems.",
    "contact-page": "Can make official support channels and contact points easier for automated systems to locate."
}


def estimate_effort(finding: dict, reach: int = 1) -> str:
    """
    Deterministic heuristic effort estimation: 'low', 'medium', or 'high'.
    Low: metadata, title, meta-description, headings, simple JSON-LD additions, text.
    Medium: templates, components, internal linking, contact forms, or multi-page metadata fixes.
    High: rendering architecture (SPA/SSR), server routing, major infrastructure overhaul.
    """
    tags = set(finding.get("tags", []))
    cat = finding.get("category", "")
    check_id = finding.get("check_id", "")
    title_lower = finding.get("title", "").lower()

    # Check high effort
    if "js-render" in tags or "spa" in title_lower or "single-page" in title_lower:
        return "high"
    if "http-error" in tags or check_id in ("CRA-003", "CRA-004") or "redirect loop" in title_lower:
        return "high"
    if "crawlability" in tags and check_id == "CRA-001":
        return "medium"

    # Check medium effort
    if reach > 3:
        return "medium"
    if any(t in tags for t in ("internal-linking", "navigation", "dead-end", "broken-link", "cta", "contact-page", "thin-content", "content-disparity", "extractability")):
        return "medium"

    # Check low effort
    if any(t in tags for t in ("page-title", "meta-description", "h1-tag", "heading-structure", "alt-text", "json-ld", "schema-org", "structured-data", "canonical", "url-hygiene", "stale-date", "price-conflict", "schema-conflict", "author-attribution")):
        return "low"

    if cat == "discoverability":
        return "medium"
    return "low"


def compute_quantified_scope(
    affected_urls: list[str],
    snapshot: dict | None = None,
    total_crawled: int = 1,
    pages_discovered: int = 1,
    is_partial: bool = False
) -> str:
    """
    Calculate scope strictly from real crawl information.
    Uses actual denominators from crawled pages.
    """
    unique_affected = list(dict.fromkeys(affected_urls))
    aff_count = len(unique_affected)

    if snapshot and isinstance(snapshot, dict):
        pages = snapshot.get("pages", [])
        if isinstance(pages, list):
            crawled_urls = {p.get("url") for p in pages if isinstance(p, dict) and p.get("url")}
            crawled_urls |= {p.get("final_url") for p in pages if isinstance(p, dict) and p.get("final_url")}
            crawled_affected = [u for u in unique_affected if u in crawled_urls]
            if crawled_affected:
                aff_count = len(crawled_affected)
            total_crawled = len(pages)
            meta = snapshot.get("crawl_meta", {})
            if isinstance(meta, dict):
                pages_discovered = meta.get("pages_discovered", total_crawled)
                is_partial = total_crawled < pages_discovered or meta.get("pages_skipped", 0) > 0

    if total_crawled > 1:
        if is_partial:
            return f"Affects {aff_count} of {total_crawled} crawled pages (partial crawl sample)."
        else:
            return f"Affects {aff_count} of {total_crawled} crawled pages."
    elif total_crawled == 1:
        return "Observed on 1 crawled page; broader site-wide scope was not established."
    else:
        if aff_count == 1:
            return "Observed on 1 affected page; broader site-wide scope was not established."
        return f"Observed on {aff_count} affected pages; broader site-wide scope was not established."


def _match_prioritized_tag(tags: set[str], target_map: dict[str, str]) -> str | None:
    """Helper to select map value by prioritized tag order before alphabetical fallback."""
    for tag in TAG_PRIORITY_ORDER:
        if tag in tags and tag in target_map:
            return target_map[tag]
    for tag in sorted(list(tags)):
        if tag in target_map:
            return target_map[tag]
    return None


def get_why_ai_cares(finding: dict) -> str:
    """
    Generate conservative 'Why AI Cares' rationale without ranking or citation guarantees.
    Follows: Technical issue -> Agent consequence -> Potential user/business consequence.
    """
    tags = set(finding.get("tags", []))
    cat = finding.get("category", "discoverability")

    matched = _match_prioritized_tag(tags, WHY_AI_CARES_MAP)
    if matched:
        return matched

    if cat == "discoverability":
        return (
            "This issue may reduce machine-readable clarity and make content extraction "
            "more difficult for retrieval agents, potentially leading to incomplete answers."
        )
    return (
        "This issue may make it harder for AI agents to guide users toward verified "
        "conversion or inquiry channels, potentially reducing user engagement."
    )


def get_mechanism(finding: dict) -> str:
    """Return technical mechanism explaining why this issue impedes AI systems."""
    tags = set(finding.get("tags", []))
    cat = finding.get("category", "discoverability")

    matched = _match_prioritized_tag(tags, MECHANISM_MAP)
    if matched:
        return matched

    if cat == "discoverability":
        return "Retrieval systems require structured, well-formatted signals to parse and index web documents accurately."
    return "User interaction channels must be discoverable and well-defined for autonomous agents to complete action flows."


def get_expected_benefit(finding: dict) -> str:
    """Return conservative, non-guaranteed expected benefit of remediating the finding."""
    tags = set(finding.get("tags", []))
    cat = finding.get("category", "discoverability")

    matched = _match_prioritized_tag(tags, EXPECTED_BENEFIT_MAP)
    if matched:
        return matched

    if cat == "discoverability":
        return "Improves machine-readable discoverability and clarity for automated retrieval agents."
    return "Enhances user interaction clarity and allows agents to recommend verifiable contact pathways."


def extract_grounded_detection_and_signal(
    finding: dict,
    snapshot: dict | None = None,
    primary_url: str = ""
) -> tuple[str, str]:
    """
    Extract what_detected and observed_signal grounded in actual evidence.
    Never invents unobserved technical details.
    Prefers the most specific defect semantic signal available without broad category conflation.
    """
    check_id = str(finding.get("check_id", ""))
    title = str(finding.get("title", ""))
    raw_ev = str(finding.get("evidence", "")).strip()
    tags = set(finding.get("tags", []))
    t_lower = title.lower()

    observed_signal = raw_ev

    # Determine crawl coverage context
    is_partial_crawl = False
    if snapshot and isinstance(snapshot, dict):
        meta = snapshot.get("crawl_meta", {})
        pages = snapshot.get("pages", [])
        total_c = len(pages)
        disc_c = meta.get("pages_discovered", total_c)
        is_partial_crawl = total_c < disc_c or meta.get("pages_skipped", 0) > 0 or meta.get("crawl_timeout_hit", False)

    # 1. Anchor text semantics (isolated from general navigation or CTAs)
    if "anchor" in t_lower or "anchor-text" in tags or check_id == "ENG-009":
        what_detected = "Non-descriptive link anchor text detected."
    # 2. Navigation isolation (isolated core orientation pages)
    elif "isolated" in t_lower or ("navigation" in t_lower and "homepage" in t_lower) or check_id == "ENG-010":
        if "secondary" in t_lower:
            what_detected = "Secondary informational page(s) not linked from primary navigation."
        else:
            what_detected = "Core orientation page(s) isolated from primary navigation."
    # 3. Dead-end pages
    elif "dead-end" in t_lower or check_id == "ENG-004":
        what_detected = "Dead-end page lacking onward navigation detected."
    # 4. Stub / placeholder pages
    elif "stub" in t_lower or check_id == "ENG-007":
        what_detected = "Placeholder or stub page with minimal content detected."
    # 5. Deep URL architecture
    elif "deep url" in t_lower or check_id == "ENG-006":
        what_detected = "Deep URL hierarchy exceeding four path segments detected."
    # 6. Crawlability: robots.txt
    elif "robots.txt" in t_lower or check_id == "CRA-001":
        what_detected = "robots.txt crawler restriction detected."
    # 7. Crawlability: noindex
    elif "noindex" in t_lower or check_id in ("CRA-002", "CRA-015"):
        what_detected = "noindex directive detected on crawled content."
    # 8. Crawlability: HTTP error
    elif "status" in t_lower or "http" in t_lower or check_id == "CRA-003":
        what_detected = "Non-200 HTTP response observed on crawled URL."
    # 9. Crawlability: redirects
    elif "redirect" in t_lower or check_id in ("CRA-004", "CRA-013"):
        what_detected = "Redirect chain or loop detected on target URL."
    # 10. Crawlability: broken links
    elif ("broken" in t_lower and "link" in t_lower) or check_id == "CRA-007":
        what_detected = "Broken internal link detected on crawled page."
    # 11. Canonical link issues
    elif "canonical" in t_lower or check_id in ("CRA-006", "CRA-009", "CRA-016"):
        what_detected = "Missing or improper canonical link element."
    # 12. Headings: H1
    elif "h1" in t_lower or check_id in ("SDC-005", "SDC-207"):
        what_detected = "Missing top-level H1 heading on page."
    # 13. Images: alt text
    elif "alt text" in t_lower or ("image" in t_lower and "alt" in t_lower) or check_id in ("SDC-201", "SDC-203"):
        what_detected = "Missing or insufficient image alt text attributes."
    # 14. Thin content
    elif "thin" in t_lower and "content" in t_lower or check_id == "SDC-202":
        what_detected = "Thin text content with minimal extractable tokens."
    # 15. Price conflict
    elif "price" in t_lower and "conflict" in t_lower or check_id == "SDC-013":
        what_detected = "Conflict between visible price and structured data price."
    # 16. Semantic contradiction
    elif "contradiction" in t_lower or check_id == "SDC-209":
        what_detected = "Contradiction between visible content and structured markup."
    # 17. Incomplete Schema.org declarations
    elif check_id == "SDC-208" or ("incomplete" in t_lower and "schema" in t_lower):
        what_detected = "Incomplete Schema.org entity declaration lacking required properties."
    # 18. Missing or invalid JSON-LD / structured data
    elif "json-ld" in t_lower or "schema" in t_lower or check_id in ("SDC-001", "SDC-002", "SDC-003", "SDC-004"):
        what_detected = "Structured data markup missing, invalid, or incomplete."
    # 19. Page title issues
    elif "title" in t_lower and ("missing" in t_lower or "short" in t_lower or "boilerplate" in t_lower) or check_id in ("SDC-205", "SDC-206", "CRA-011"):
        what_detected = "Missing, short, or generic HTML title tag."
    # 20. Meta description
    elif "meta description" in t_lower:
        what_detected = "Missing or empty meta description tag."
    # 21. Freshness: future dates
    elif "future" in t_lower or check_id == "FRS-004":
        what_detected = "Future timestamp contradiction observed on crawled content."
    # 22. Freshness: stale copyright / dates
    elif "stale" in t_lower or "freshness" in t_lower or "outdated" in t_lower or check_id in ("FRS-001", "FRS-002", "FRS-003"):
        what_detected = "Outdated copyright or stale temporal reference observed."
    # 23. Entity: Author attribution
    elif "author" in t_lower or check_id == "ENT-005":
        what_detected = "Author attribution missing from editorial content."
    # 24. Entity: Brand logo
    elif "logo" in t_lower or check_id == "ENT-002":
        what_detected = "Brand logo missing from structured data markup."
    # 25. Entity: Name inconsistency
    elif ("inconsistent" in t_lower and "name" in t_lower) or check_id == "ENT-004":
        what_detected = "Organisation name inconsistency detected across crawled pages."
    # 26. Entity: Social profiles
    elif "social" in t_lower or check_id in ("ENT-006", "ENT-007"):
        what_detected = "Official social media profiles missing or unlinked for entity corroboration."
    # 27. Orientation / About page (coverage-aware)
    elif "about" in t_lower or check_id in ("ENG-005", "ENT-003"):
        if "sample" in t_lower or is_partial_crawl:
            what_detected = "About or company orientation page not observed in crawl sample."
        else:
            what_detected = "About or company orientation page missing or unlinked."
    # 28. Contact / Support channels
    elif "contact" in t_lower or check_id in ("ENG-008",):
        if "sample" in t_lower or is_partial_crawl:
            what_detected = "Machine-readable contact channels or support endpoint not observed in crawl sample."
        else:
            what_detected = "Machine-readable contact channels or support endpoint missing."
    # 29. Primary Call to action (CTA)
    elif "call-to-action" in t_lower or "cta" in t_lower or check_id in ("ENG-001", "ENG-002", "ENG-003"):
        what_detected = "Clear call-to-action missing from evaluated page."
    else:
        what_detected = title if title else "Technical issue observed on evaluated URL."

    return what_detected, observed_signal


def clean_prohibited_phrases(text: str) -> str:
    """
    Strip or neutralize non-conservative claims like 'invisible to AI assistants'
    or 'ignored by search engines' or specific ranking/exclusion guarantees.
    """
    clean = text
    clean = re.sub(r'These pages are invisible to AI assistants\.?', 'These pages may be inaccessible to standard AI retrieval agents.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'invisible to AI assistants that do not execute JS\.?', 'harder to access for AI retrieval tools that do not execute JavaScript.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'Image content is invisible to AI crawlers\.?', 'Image content lacks text descriptions for retrieval agents.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'will be ignored by search engines\.?', 'may not be parsed by structured data extractors.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'dilutes AI citation quality\.?', 'can reduce machine-readable clarity.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'AI search engines will exclude these foundational brand pages from search indexes\.?', 'Noindex directives instruct automated crawlers to omit these pages from index databases.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'AI cannot extract product details, prices, or specs\.?', 'In the absence of structured markup, automated retrieval agents must rely on heuristic text extraction.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'AI assistants cannot extract machine-readable facts about this site\.?', 'In the absence of structured markup, automated retrieval agents must rely on heuristic text parsing.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'AI assistants specifically surface upcoming events for brand queries\.?', 'Automated agents may surface upcoming events from structured data.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'HowTo schema is among the highest-ROI types for \'how do I\' AI assistant queries\.?', 'HowTo structured data provides clear machine-readable procedural steps for autonomous assistance agents.', clean, flags=re.IGNORECASE)
    clean = re.sub(r'Event schema is one of the highest-ROI structured data types —?', 'Event structured data provides machine-readable scheduling and venue metadata for autonomous discovery agents —', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\bhighest-ROI\b', 'high-impact', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\b(we fixed|fixed by|has been fixed)\b', 'recommended to improve', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\bguarantees? indexing\b', 'can enable indexing', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\bguarantees? retrieval\b', 'can enable retrieval', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\bguarantees? citations?\b', 'can improve citation consistency', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\bensures ranking\b', 'may improve machine-readable understanding', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\b(models|AI search engines) will definitely\b', r'\1 may', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\bwill definitely\b', 'may', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\blanguage models will rank\b', 'language models may evaluate', clean, flags=re.IGNORECASE)
    clean = re.sub(r'\beliminates ambiguity completely\b', 'reduces ambiguity', clean, flags=re.IGNORECASE)
    return clean


def make_advisory_recommendation(text: str) -> str:
    """
    Ensure recommendation language is strictly advisory and recommendation-only.
    Never presents recommendations as completed fixes or claims website modification.
    Transforms imperative phrasing into actionable advisory recommendations.
    """
    if not text:
        return "Recommend reviewing the detected configuration and aligning with best practices."

    t = text.strip()

    # Strip any fix-claiming or past-tense claims
    t = re.sub(r'^(We have fixed|We fixed|The issue has been fixed|The issue has been resolved|Fixed|Resolved)\s*(by)?\s*[:,\-]?\s*', '', t, flags=re.IGNORECASE)

    # If already using standard advisory prefixes, return with first-letter capitalized
    advisory_prefixes = (
        "consider ", "recommend ", "recommends ", "the site would benefit from ",
        "suggest ", "it is recommended ", "we recommend "
    )
    if any(t.lower().startswith(p) for p in advisory_prefixes):
        return t[0].upper() + t[1:]

    # Map imperative leading verbs to preferred advisory style
    verb_replacements = [
        (r'^Add\b', 'Consider adding'),
        (r'^Systematically add\b', 'Consider adding'),
        (r'^Create\b', 'Consider creating'),
        (r'^Provide\b', 'Consider providing'),
        (r'^Populate\b', 'Consider providing'),
        (r'^Standardise\b', 'Recommend standardising'),
        (r'^Standardize\b', 'Recommend standardizing'),
        (r'^Maintain\b', 'Recommend maintaining'),
        (r'^Update\b', 'Recommend updating'),
        (r'^Review\b', 'Recommend reviewing'),
        (r'^Ensure\b', 'Recommend ensuring'),
        (r'^Implement\b', 'Consider implementing'),
        (r'^Change\b', 'Consider updating'),
        (r'^Fix this by\b', 'Consider addressing this by'),
        (r'^Fix\b', 'Recommend addressing'),
        (r'^Remove\b', 'Consider removing'),
        (r'^Allow\b', 'Consider allowing'),
        (r'^Resolve\b', 'Recommend resolving'),
        (r'^Consolidate\b', 'Consider consolidating'),
        (r'^Configure\b', 'Recommend configuring'),
        (r'^Align\b', 'Recommend aligning'),
        (r'^Include\b', 'Consider including'),
        (r'^Establish\b', 'Consider establishing'),
        (r'^Audit\b', 'Recommend auditing'),
        (r'^Verify\b', 'Recommend verifying'),
        (r'^Adopt\b', 'Consider adopting'),
        (r'^Eliminate\b', 'Consider eliminating'),
        (r'^Replace\b', 'Consider replacing'),
        (r'^Migrate\b', 'Consider migrating'),
        (r'^Set\b', 'Consider setting'),
        (r'^Specify\b', 'Consider specifying'),
        (r'^Define\b', 'Consider defining'),
        (r'^Use\b', 'Consider using'),
        (r'^Investigate\b', 'Recommend investigating'),
    ]

    for pattern, repl in verb_replacements:
        if re.search(pattern, t, flags=re.IGNORECASE):
            return re.sub(pattern, repl, t, count=1, flags=re.IGNORECASE)

    # Default advisory wrapper if no verb matched
    return f"Consider reviewing and improving: {t[0].lower() + t[1:]}"


def enrich_finding(
    finding: dict,
    snapshot: dict | None = None,
    total_crawled: int = 1,
    pages_discovered: int = 1,
    is_partial: bool = False
) -> dict:
    """
    Enrich a single finding with contextual evidence, quantified scope,
    conservative Why AI Cares, and actionable recommendations.
    Preserves all required finding fields and exact test substring matches.
    """
    affected_urls = list(dict.fromkeys(finding.get("affected_urls", [])))
    primary_url = affected_urls[0] if affected_urls else ""

    # 1. Quantified scope
    scope_str = compute_quantified_scope(
        affected_urls,
        snapshot=snapshot,
        total_crawled=total_crawled,
        pages_discovered=pages_discovered,
        is_partial=is_partial
    )

    # 2. Grounded detection & observed signal
    what_detected, observed_signal = extract_grounded_detection_and_signal(
        finding,
        snapshot=snapshot,
        primary_url=primary_url
    )

    # 3. Why AI Cares (conservative)
    why_it_matters = get_why_ai_cares(finding)

    # 4. Clean prohibited claims from raw evidence while preserving keywords
    raw_ev = clean_prohibited_phrases(str(finding.get("evidence", "")).strip())

    # Strip any previously appended Scope: and Why AI Cares: before re-formatting
    clean_ev = re.sub(r'\s*Scope:.*?Why AI Cares:.*$', '', raw_ev).strip()
    if not clean_ev:
        clean_ev = re.sub(r'\s*Scope:.*$', '', raw_ev).strip()
    if clean_ev:
        raw_ev = clean_ev

    # Strip leading [url] if already present to avoid duplicate prefixes
    raw_ev = re.sub(r'^\[https?://[^\]]+\]\s*', '', raw_ev)
    observed_signal = raw_ev

    # 5. Format evidence string with URL, scope, and Why AI Cares while keeping raw_ev
    formatted_ev = raw_ev
    if primary_url and primary_url not in formatted_ev:
        formatted_ev = f"[{primary_url}] {formatted_ev}"

    if scope_str:
        formatted_ev = f"{formatted_ev} Scope: {scope_str}"

    if why_it_matters:
        formatted_ev = f"{formatted_ev} Why AI Cares: {why_it_matters}"

    finding["evidence"] = formatted_ev

    # 6. Structured evidence_details
    finding["evidence_details"] = {
        "url": primary_url,
        "what_detected": what_detected,
        "evidence": observed_signal,
        "why_it_matters": why_it_matters,
        "scope": scope_str
    }

    # 7. Actionable recommendation enrichment (strictly advisory)
    sa = finding.get("suggested_action", {})
    if not isinstance(sa, dict):
        sa = {"summary": str(sa)}

    summary = make_advisory_recommendation(str(sa.get("summary", "")).strip())
    priority = str(sa.get("priority", finding.get("severity", "medium"))).lower()
    if priority not in {"critical", "high", "medium", "low"}:
        priority = finding.get("severity", "medium")

    effort = sa.get("effort")
    if not effort or effort not in {"low", "medium", "high"}:
        effort = estimate_effort(finding, reach=len(affected_urls))

    mechanism = sa.get("mechanism") or get_mechanism(finding)
    raw_rec = str(sa.get("recommendation", "")).strip() or summary or "Review and remediate the detected technical issue."
    recommendation = make_advisory_recommendation(raw_rec)
    expected_benefit = sa.get("expected_benefit") or get_expected_benefit(finding)

    finding["suggested_action"] = {
        "summary": summary,
        "priority": priority,
        "effort": effort,
        "problem": what_detected,
        "mechanism": mechanism,
        "recommendation": recommendation,
        "expected_benefit": expected_benefit
    }

    return finding


def enrich_all_findings(
    findings: list[dict],
    snapshot: dict | None = None,
    total_crawled: int = 1,
    pages_discovered: int = 1,
    is_partial: bool = False
) -> list[dict]:
    """Enrich a list of findings with crawl context."""
    for f in findings:
        enrich_finding(
            f,
            snapshot=snapshot,
            total_crawled=total_crawled,
            pages_discovered=pages_discovered,
            is_partial=is_partial
        )
    return findings
