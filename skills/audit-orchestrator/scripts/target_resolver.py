#!/usr/bin/env python3
"""
target_resolver.py — Target Resolution & User Experience for audit-orchestrator.

Distinguishes between:
  A. Explicit URLs and domains (deterministic, bypasses brand discovery)
  B. Natural-language brand/company names (candidate discovery with confirmation)

Core Principles:
  - NO hardcoded brand-to-domain database in production code.
  - Candidate discovery uses generic official-domain heuristics and identity checks.
  - Third-party domains (social, wiki, reviews, directories) act as a safety filter only.
  - Inferred single candidates require explicit user confirmation.
  - Multiple candidates are presented as a concise numbered list.
  - Multiple targets in one request are resolved independently.
  - Unidentifiable / ambiguous targets prompt for an exact URL/domain.
  - URL normalization preserves paths, strips fragments and tracking noise.
"""

from __future__ import annotations

import re
import socket
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode


class TargetResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    MULTIPLE_CANDIDATES = "MULTIPLE_CANDIDATES"
    MULTIPLE_TARGETS = "MULTIPLE_TARGETS"
    MULTIPLE_URLS = "MULTIPLE_URLS"
    AMBIGUOUS_BRAND = "AMBIGUOUS_BRAND"
    THIRD_PARTY_ONLY = "THIRD_PARTY_ONLY"
    NO_TARGET = "NO_TARGET"


@dataclass
class TargetResolutionResult:
    status: TargetResolutionStatus
    selected_url: str | None = None
    candidates: list[str] = field(default_factory=list)
    target_candidates: dict[str, list[str]] = field(default_factory=dict)
    message: str = ""
    query: str = ""
    is_ready_to_audit: bool = False


# Safety-layer only: generic list of third-party domains (not used to define "official")
THIRD_PARTY_DOMAINS = {
    # Social networks
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com",
    "youtube.com", "tiktok.com", "reddit.com", "pinterest.com", "threads.net",
    # Encyclopedias & wikis
    "wikipedia.org", "wikimedia.org", "wikidata.org", "fandom.com",
    # Review & directory platforms
    "yelp.com", "tripadvisor.com", "trustpilot.com", "g2.com", "capterra.com",
    "yellowpages.com", "bbb.org", "crunchbase.com", "glassdoor.com",
    # Marketplaces & app stores
    "amazon.com", "ebay.com", "apps.apple.com", "play.google.com", "etsy.com",
    # News & aggregators
    "bloomberg.com", "reuters.com", "forbes.com", "nytimes.com", "cnn.com",
    "techcrunch.com", "wsj.com", "medium.com"
}

# Standard tracking parameters to strip during normalization
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "msclkid", "ref", "source", "mc_eid"
}

# Standard action phrases to strip when extracting brand names
ACTION_PREFIXES = (
    "audit the website for",
    "audit the website of",
    "audit the site of",
    "audit the site for",
    "audit the",
    "audit",
    "check the website for",
    "check the website of",
    "check the site of",
    "check the site for",
    "check the",
    "check",
    "inspect the website for",
    "inspect the website of",
    "inspect the site of",
    "inspect the site for",
    "inspect the",
    "inspect",
    "analyze the website for",
    "analyze the site for",
    "analyze the",
    "analyze",
    "generate report for",
    "generate a report for",
    "report on the website of",
    "report on",
    "run an audit on",
    "run audit on",
    "run audit for",
    "test the website of",
    "test the site for",
    "test",
)

ACTION_SUFFIXES = (
    "for ai discoverability and engagement",
    "for ai discoverability",
    "for ai readiness",
    "for engagement",
    "and generate a report",
    "and generate report",
    "generate a report",
    "website please",
    "site please",
    "website",
    "site",
    "portal",
    "web page",
    "homepage",
    "please",
)


def normalize_target_url(url: str) -> str:
    """
    Canonical URL normalization:
    - Default scheme to https if missing.
    - Lowercase scheme and netloc.
    - Remove fragments (#...).
    - Strip tracking parameters while keeping functional query params.
    - Set empty path to '/'.
    - Preserve meaningful paths (e.g. /us, /pricing).
    """
    url_clean = url.strip().rstrip(".,;!?'\"")
    if not url_clean:
        return ""

    if not (url_clean.startswith("http://") or url_clean.startswith("https://")):
        url_clean = "https://" + url_clean

    parsed = urlparse(url_clean)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()

    # Normalize path: empty path becomes /
    path = parsed.path or "/"

    # Clean query parameters: remove tracking noise only
    clean_query = ""
    if parsed.query:
        qs = parse_qs(parsed.query, keep_blank_values=True)
        filtered_qs = {k: v for k, v in qs.items() if k.lower() not in TRACKING_PARAMS}
        if filtered_qs:
            clean_query = urlencode(filtered_qs, doseq=True)

    # Reassemble without fragment
    normalized = urlunparse((scheme, netloc, path, parsed.params, clean_query, ""))
    return normalized


def is_third_party_domain(url_or_domain: str) -> bool:
    """Check if domain or URL matches third-party safety layer."""
    parsed = urlparse(url_or_domain if "://" in url_or_domain else f"https://{url_or_domain}")
    netloc = parsed.netloc.lower() or parsed.path.lower()
    # Strip port if present
    netloc = netloc.split(":")[0]

    for tp in THIRD_PARTY_DOMAINS:
        if netloc == tp or netloc.endswith("." + tp):
            return True
    return False


def extract_explicit_urls(text: str) -> list[str]:
    """Extract explicit http/https URLs from a text string."""
    pattern = r'https?://[a-zA-Z0-9][-a-zA-Z0-9.]*(?::\d+)?(?:/[^\s\'"<>]*)?'
    matches = re.findall(pattern, text)
    cleaned = []
    for m in matches:
        norm = normalize_target_url(m)
        if norm and norm not in cleaned:
            cleaned.append(norm)
    return cleaned


def is_explicit_domain(token: str) -> bool:
    """
    Check if a single token or clean string is an explicit domain
    (e.g., example.com, store.apple.com, subdomain.org).
    """
    t = token.strip().rstrip(".,;!?'\"/").lower()
    # Basic domain regex with valid TLD
    domain_re = r'^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}(?:/[^\s]*)?$'
    if re.match(domain_re, t):
        # Must not contain whitespace
        if " " not in t and "\t" not in t:
            return True
    return False


def extract_explicit_domain(text: str) -> str | None:
    """
    If the text represents a single explicit domain without scheme
    (or wrapped in a trivial request like 'Audit example.com'), extract it.
    """
    q = text.strip()
    # Remove leading audit action words
    q_clean = q
    for prefix in ACTION_PREFIXES:
        if q_clean.lower().startswith(prefix):
            q_clean = q_clean[len(prefix):].strip()
            break
    for suffix in ACTION_SUFFIXES:
        if q_clean.lower().endswith(suffix):
            q_clean = q_clean[:-len(suffix)].strip()
            break

    tokens = q_clean.split()
    if len(tokens) == 1 and is_explicit_domain(tokens[0]):
        return tokens[0]

    # Check if the whole cleaned query is an explicit domain
    if is_explicit_domain(q_clean):
        return q_clean

    return None


CONVERSATIONAL_FILLERS = (
    "please", "kindly", "can you", "could you", "would you",
    "i want to", "i would like to", "help me", "do a", "do an",
    "run a", "run an", "perform a", "perform an", "execute a", "execute an",
)


def extract_brand_names(text: str) -> list[str]:
    """
    Extract brand or company name targets from a natural-language query.
    Supports single targets or multiple targets joined by 'and', 'vs', or commas.
    """
    q = text.strip()

    # Repeatedly clean prefixes, suffixes, and conversational fillers
    changed = True
    while changed:
        changed = False
        q_lower = q.lower()
        for filler in CONVERSATIONAL_FILLERS:
            if q_lower.startswith(filler + " ") or q_lower == filler:
                q = q[len(filler):].strip()
                changed = True
                break
        q_lower = q.lower()
        for prefix in ACTION_PREFIXES:
            if q_lower.startswith(prefix + " ") or q_lower == prefix:
                q = q[len(prefix):].strip()
                changed = True
                break
        q_lower = q.lower()
        for suffix in ACTION_SUFFIXES:
            if q_lower.endswith(" " + suffix) or q_lower == suffix:
                q = q[:-len(suffix)].strip()
                changed = True
                break

    q = q.strip().strip("\"'.,;:!?")
    if not q:
        return []

    # If the remaining string is a generic action/noun, there is no target
    generic_words = {
        "audit", "audits", "inspect", "check", "test", "analyze", "report",
        "website", "site", "webpage", "page", "portal", "company", "brand",
        "business", "organization", "target", "something", "an audit", "a site"
    }
    if q.lower() in generic_words:
        return []

    # Check for multi-brand separators: ' and ', ' vs ', ' versus ', ','
    parts = []
    if " vs " in q.lower():
        parts = re.split(r'\s+vs\.?\s+', q, flags=re.IGNORECASE)
    elif " versus " in q.lower():
        parts = re.split(r'\s+versus\s+', q, flags=re.IGNORECASE)
    elif " and " in q.lower():
        split_parts = [p.strip() for p in re.split(r'\s+and\s+', q, flags=re.IGNORECASE) if p.strip()]
        if len(split_parts) == 2 and split_parts[0].lower() != split_parts[1].lower():
            parts = split_parts
        else:
            parts = [q]
    elif "," in q and not any(c.isdigit() for c in q):
        parts = [p.strip() for p in q.split(",") if p.strip()]
    else:
        parts = [q]

    cleaned_brands = []
    for p in parts:
        b = p.strip().strip("\"'.,;:")
        if b and b.lower() not in ("a", "the", "an", "site", "website", "company", "and", "or") and b.lower() not in generic_words:
            cleaned_brands.append(b)

    return cleaned_brands


def generate_candidate_domains(brand: str) -> list[str]:
    """
    Generic candidate generator for unseen brands:
    - Derives slug from brand name (e.g. 'Example Company' -> 'examplecompany', 'example')
    - Proposes plausible official candidates with standard TLDs.
    - Strictly deterministic, does not contain hardcoded brand entries.
    """
    clean = re.sub(r'[^a-zA-Z0-9\s-]', '', brand).strip().lower()
    tokens = clean.split()
    if not tokens:
        return []

    slug_full = "".join(tokens)
    slug_hyphen = "-".join(tokens)

    # Generate candidate domains without hardcoding any brand
    candidates = []
    # Primary full name
    candidates.append(f"https://www.{slug_full}.com/")
    candidates.append(f"https://{slug_full}.com/")

    # Hyphenated variation if multiple tokens
    if len(tokens) > 1:
        candidates.append(f"https://www.{slug_hyphen}.com/")
        # If last token is 'company', 'corp', 'inc', 'tech', 'group', also try stem
        if tokens[-1] in ("company", "corp", "inc", "group", "tech", "technologies", "studios"):
            stem = "".join(tokens[:-1])
            candidates.append(f"https://www.{stem}.com/")
            candidates.append(f"https://{stem}.com/")

    # Alternative standard TLDs
    candidates.append(f"https://www.{slug_full}.org/")
    candidates.append(f"https://{slug_full}.io/")

    # Deduplicate while preserving order
    seen = set()
    ordered = []
    for c in candidates:
        norm = normalize_target_url(c)
        if norm and norm not in seen:
            seen.add(norm)
            ordered.append(norm)

    return ordered


def evaluate_official_confidence(brand: str, url: str) -> float:
    """
    Generic confidence scoring for whether a candidate URL is the official site:
    - Checks brand token overlap with domain netloc.
    - Excludes third-party domains (score = 0.0).
    - Penalizes deep paths or subdomains.
    - Score between 0.0 and 1.0.
    """
    if is_third_party_domain(url):
        return 0.0

    parsed = urlparse(url)
    netloc = parsed.netloc.lower()
    # Strip port and www.
    clean_host = netloc.split(":")[0]
    if clean_host.startswith("www."):
        clean_host = clean_host[4:]

    domain_sld = clean_host.split(".")[0] if "." in clean_host else clean_host

    clean_brand = re.sub(r'[^a-zA-Z0-9\s]', '', brand).strip().lower()
    tokens = clean_brand.split()
    if not tokens:
        return 0.0

    brand_slug = "".join(tokens)
    primary_token = tokens[0]

    score = 0.0

    # Exact match between domain SLD and full brand slug
    if domain_sld == brand_slug:
        score = 0.95
    # Exact match between domain SLD and primary token
    elif domain_sld == primary_token:
        score = 0.85
    # Brand slug contained in domain SLD
    elif brand_slug in domain_sld or domain_sld in brand_slug:
        score = 0.70
    # Any brand token in domain SLD
    elif any(t in domain_sld for t in tokens if len(t) > 2):
        score = 0.50
    else:
        score = 0.20

    # Penalize deep path (official homepages typically have root path /)
    if parsed.path and parsed.path not in ("/", ""):
        score -= 0.15

    return max(0.0, min(1.0, score))


def is_nonexistent_domain(host: str, timeout: float = 0.5) -> bool:
    """
    Check if a host is definitively nonexistent (NXDOMAIN).
    Treats DNS existence as evidence only, not proof of official ownership.
    Returns True ONLY if DNS lookup explicitly fails with WSAHOST_NOT_FOUND (11001) / EAI_NONAME (-2).
    Returns False if domain exists or if network/DNS is unreachable/timed out.
    """
    clean_host = host.split(":")[0].strip().lower()
    if not clean_host:
        return True
    try:
        socket.setdefaulttimeout(timeout)
        socket.gethostbyname(clean_host)
        return False
    except socket.gaierror as e:
        if getattr(e, "errno", None) in (11001, -2, -3) or "11001" in str(e) or "not known" in str(e).lower():
            return True
        return False
    except (socket.timeout, OSError):
        return False


class TargetResolver:
    """
    Target resolver component separating natural-language target resolution
    from crawler and audit execution.
    """

    def __init__(
        self,
        candidate_discoverer: Callable[[str], list[str]] | None = None,
        check_domain_existence: bool = True
    ):
        """
        candidate_discoverer: optional callable to supply candidate URLs
        check_domain_existence: whether to verify that generated candidate domains actually exist
        """
        self.candidate_discoverer = candidate_discoverer
        self.check_domain_existence = check_domain_existence

    def resolve(self, query: str | None) -> TargetResolutionResult:
        """
        Resolve a user query or URL into a TargetResolutionResult.
        Follows the 10 target-resolution behaviors:
        1. Explicit URL -> normalize, audit directly without confirmation
        2. Explicit domain -> resolve to https://domain/, audit directly
        3. Single discovered candidate -> require confirmation
        4. Multiple candidates -> numbered list selection
        5. Multiple brands/targets -> resolve each independently
        6. Third-party results -> filter out, never treat as official
        7. No target -> prompt for URL or domain
        8. Ambiguous brand -> prompt for exact domain or URL
        9. Multiple explicit URLs -> preserve all, prompt for selection
        10. Canonical URL normalization preserved
        """
        if not query or not query.strip():
            return TargetResolutionResult(
                status=TargetResolutionStatus.NO_TARGET,
                message="Please provide the website URL or domain you want me to audit.",
                query=""
            )

        q = query.strip()

        # ── 1. Check for Explicit URLs ──────────────────────────────────────────
        explicit_urls = extract_explicit_urls(q)
        if len(explicit_urls) == 1:
            target = explicit_urls[0]
            return TargetResolutionResult(
                status=TargetResolutionStatus.RESOLVED,
                selected_url=target,
                candidates=[target],
                message=f"Auditing {target} for AI discoverability.",
                query=q,
                is_ready_to_audit=True
            )
        elif len(explicit_urls) > 1:
            candidates_formatted = "\n".join(f"{i+1}. {u}" for i, u in enumerate(explicit_urls))
            return TargetResolutionResult(
                status=TargetResolutionStatus.MULTIPLE_URLS,
                candidates=explicit_urls,
                message=f"I found multiple explicit audit targets:\n\n{candidates_formatted}\n\nWhich one would you like me to audit?",
                query=q,
                is_ready_to_audit=False
            )

        # ── 2. Check for Explicit Domain ────────────────────────────────────────
        explicit_domain = extract_explicit_domain(q)
        if explicit_domain:
            target = normalize_target_url(explicit_domain)
            return TargetResolutionResult(
                status=TargetResolutionStatus.RESOLVED,
                selected_url=target,
                candidates=[target],
                message=f"Auditing {target}.",
                query=q,
                is_ready_to_audit=True
            )

        # ── 3. Natural Language Target Extraction ──────────────────────────────
        brands = extract_brand_names(q)
        if not brands:
            return TargetResolutionResult(
                status=TargetResolutionStatus.NO_TARGET,
                message="Please provide the website URL or domain you want me to audit.",
                query=q
            )

        # ── 4. Multiple Brands / Targets in One Request (Rule 5, 8) ─────────────
        if len(brands) > 1:
            target_candidates = {}
            for b in brands:
                cands = self._discover_and_rank_candidates(b)
                target_candidates[b] = cands

            lines = []
            for b, cands in target_candidates.items():
                lines.append(f"{b}")
                if cands:
                    for i, c in enumerate(cands):
                        lines.append(f"{i+1}. {c}")
                else:
                    lines.append("  (No reliable official website found)")
                lines.append("")

            lines.append("Please select the exact website(s) you want audited.")
            return TargetResolutionResult(
                status=TargetResolutionStatus.MULTIPLE_TARGETS,
                target_candidates=target_candidates,
                message="\n".join(lines).strip(),
                query=q,
                is_ready_to_audit=False
            )

        # ── 5. Single Brand / Company Name Candidate Discovery ──────────────────
        brand = brands[0]
        raw_candidates = self._get_raw_candidates(brand)

        # Apply third-party filter as safety layer (Rule 6, 9)
        official_candidates = [c for c in raw_candidates if not is_third_party_domain(c)]

        # Check if third-party-only candidates were produced
        if raw_candidates and not official_candidates:
            return TargetResolutionResult(
                status=TargetResolutionStatus.THIRD_PARTY_ONLY,
                message="I couldn't identify a reliable official website for this target.\nPlease provide the exact website URL or domain.",
                query=q,
                is_ready_to_audit=False
            )

        # Score and rank official candidates generically
        scored = []
        for c in official_candidates:
            norm_c = normalize_target_url(c)
            conf = evaluate_official_confidence(brand, norm_c)
            if conf >= 0.3:  # minimum confidence threshold
                scored.append((conf, norm_c))

        # Deterministic sort: confidence DESC, URL ASC
        scored.sort(key=lambda item: (-item[0], item[1]))

        # Deduplicate while preserving rank order
        seen_cands = set()
        ranked_candidates = []
        for conf, c_url in scored:
            if c_url not in seen_cands:
                seen_cands.add(c_url)
                ranked_candidates.append(c_url)

        if len(ranked_candidates) == 0:
            return TargetResolutionResult(
                status=TargetResolutionStatus.AMBIGUOUS_BRAND,
                message="I couldn't identify the intended website.\nPlease provide the exact URL or domain.",
                query=q,
                is_ready_to_audit=False
            )
        elif len(ranked_candidates) == 1:
            cand = ranked_candidates[0]
            return TargetResolutionResult(
                status=TargetResolutionStatus.NEEDS_CONFIRMATION,
                selected_url=cand,
                candidates=[cand],
                message=f"I found a possible official website:\n\n{cand}\n\nWould you like me to audit this website?",
                query=q,
                is_ready_to_audit=False
            )
        else:
            candidates_formatted = "\n".join(f"{i+1}. {c}" for i, c in enumerate(ranked_candidates))
            return TargetResolutionResult(
                status=TargetResolutionStatus.MULTIPLE_CANDIDATES,
                candidates=ranked_candidates,
                message=f"I found multiple possible websites:\n\n{candidates_formatted}\n\nWhich one would you like me to audit?",
                query=q,
                is_ready_to_audit=False
            )

    def _get_raw_candidates(self, brand: str) -> list[str]:
        """Fetch raw candidates via custom discoverer if provided, else generic generator."""
        if self.candidate_discoverer:
            discovered = self.candidate_discoverer(brand)
            if discovered is not None:
                return discovered
        candidates = generate_candidate_domains(brand)
        if self.check_domain_existence:
            verified = []
            for c in candidates:
                p = urlparse(c)
                if not is_nonexistent_domain(p.netloc):
                    verified.append(c)
            return verified
        return candidates

    def _discover_and_rank_candidates(self, brand: str) -> list[str]:
        """Helper to discover and rank official candidates for a brand."""
        raw = self._get_raw_candidates(brand)
        filtered = [c for c in raw if not is_third_party_domain(c)]
        scored = []
        for c in filtered:
            norm_c = normalize_target_url(c)
            conf = evaluate_official_confidence(brand, norm_c)
            if conf >= 0.3:
                scored.append((conf, norm_c))
        scored.sort(key=lambda item: (-item[0], item[1]))
        seen = set()
        out = []
        for conf, u in scored:
            if u not in seen:
                seen.add(u)
                out.append(u)
        return out


# Shared default resolver instance
default_resolver = TargetResolver()


def resolve_target(
    query: str | None,
    discoverer: Callable[[str], list[str]] | None = None,
    check_domain_existence: bool = True
) -> TargetResolutionResult:
    """Convenience functional wrapper around TargetResolver."""
    if discoverer or not check_domain_existence:
        return TargetResolver(
            candidate_discoverer=discoverer,
            check_domain_existence=check_domain_existence
        ).resolve(query)
    return default_resolver.resolve(query)
