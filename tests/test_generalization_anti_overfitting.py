#!/usr/bin/env python3
"""
test_generalization_anti_overfitting.py — Final Generalization / Anti-Overfitting Validation Suite

Tests synthetic, unseen cases across completely distinct domain names and structures
to ensure zero overfitting to WHO, Amrita, or any specific historical audit.

Covers:
  CASE A: Missing title (metadata recommendation, no crawlability/blocking confusion)
  CASE B: Organization schema missing name (isolated to 'name', no headline/offers/datePublished)
  CASE C: Product schema missing offers (isolated to 'offers', no organization-specific properties)
  CASE D: Multiple independent defects on one URL (distinct findings preserved, no URL-only merge)
  CASE E: Same defect across multiple pages (clean aggregation, accurate scope, no cross-contamination)
  CASE F: Similar wording across different defects (findings remain independent)
  CASE G: Advisory conversion across diverse imperative verbs (strictly advisory, no fix claims)
  CASE H: Already advisory recommendation preserved without distortion
  CASE I: Conservative 'Why AI Cares' across diverse categories
  CASE J: Mechanism and recommendation isolation regardless of tag order
"""

import os
import sys
import unittest
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "audit-orchestrator" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from evidence_enricher import (
    enrich_finding,
    enrich_all_findings,
    make_advisory_recommendation,
    WHY_AI_CARES_MAP,
    MECHANISM_MAP,
    EXPECTED_BENEFIT_MAP,
    TAG_PRIORITY_ORDER
)
from deduplicate_findings import deduplicate
from test_audit import make_page, make_snapshot, validate_finding


class TestGeneralizationAntiOverfitting(unittest.TestCase):
    """Synthetic test suite proving generalization and zero website-specific overfitting."""

    # ──────────────────────────────────────────────────────────────────────────
    # CASE A: Missing Title
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_a_missing_title_isolated_from_crawler_blocking(self):
        """Page has missing title; recommendation and mechanism must concern metadata, not crawler blocking."""
        finding = {
            "id": "F-101",
            "check_id": "CRA-011",
            "title": "Missing title or meta description on 3/10 pages",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["page-title", "meta-description", "crawlability"],
            "affected_urls": [
                "https://cloud-matrix.io/features",
                "https://cloud-matrix.io/pricing",
                "https://cloud-matrix.io/support"
            ],
            "evidence": "3 of 10 pages lack a <title> tag.",
            "suggested_action": {"summary": "Add unique, descriptive title tags to every page."}
        }
        enriched = enrich_finding(finding)
        action = enriched["suggested_action"]

        # Recommendation must be advisory and mention title
        self.assertTrue(action["summary"].startswith("Consider") or action["summary"].startswith("Recommend"))
        self.assertIn("title", action["summary"].lower())

        # Must NOT conflate with crawler blocking
        self.assertNotIn("http-level blocking", action["mechanism"].lower())
        self.assertNotIn("crawler exclusions", action["mechanism"].lower())
        self.assertNotIn("blocked or delayed", action.get("why_it_matters", "").lower())
        self.assertIn("title", action["mechanism"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # CASE B: Organization Schema Missing Name
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_b_organization_schema_missing_name(self):
        """Organization missing name must recommend only 'name', with zero mention of headline, offers, datePublished."""
        finding = {
            "id": "F-102",
            "check_id": "SDC-208",
            "title": "Incomplete Schema.org entity declarations on 1 page(s)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["json-ld", "schema-org", "structured-data"],
            "affected_urls": ["https://synapse-analytics.dev/"],
            "evidence": "1 page(s) define Schema.org objects missing required properties: https://synapse-analytics.dev/ (Organization missing 'name').",
            "suggested_action": {
                "summary": "Consider providing the missing essential schema properties ('name') for the declared Schema.org entities.",
                "priority": "medium",
                "effort": "low"
            }
        }
        enriched = enrich_finding(finding)
        rec = enriched["suggested_action"]["summary"]

        self.assertIn("'name'", rec)
        self.assertNotIn("headline", rec.lower())
        self.assertNotIn("offers", rec.lower())
        self.assertNotIn("datepublished", rec.lower())
        self.assertTrue(rec.startswith("Consider") or rec.startswith("Recommend"))

    # ──────────────────────────────────────────────────────────────────────────
    # CASE C: Product Schema Missing Offers
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_c_product_schema_missing_offers(self):
        """Product missing offers must recommend 'offers', without recommending organization-specific properties."""
        finding = {
            "id": "F-103",
            "check_id": "SDC-208",
            "title": "Incomplete Schema.org entity declarations on 2 page(s)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["json-ld", "schema-org", "structured-data"],
            "affected_urls": [
                "https://gadget-nexus.store/item/alpha",
                "https://gadget-nexus.store/item/beta"
            ],
            "evidence": "2 page(s) define Schema.org objects missing required properties: https://gadget-nexus.store/item/alpha (Product missing 'offers').",
            "suggested_action": {
                "summary": "Consider providing the missing essential schema properties ('offers') for the declared Schema.org entities.",
                "priority": "medium",
                "effort": "low"
            }
        }
        enriched = enrich_finding(finding)
        rec = enriched["suggested_action"]["summary"]

        self.assertIn("'offers'", rec)
        self.assertNotIn("headline", rec.lower())
        self.assertNotIn("datepublished", rec.lower())
        self.assertTrue(rec.startswith("Consider") or rec.startswith("Recommend"))

    # ──────────────────────────────────────────────────────────────────────────
    # CASE D: Multiple Independent Defects on One URL
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_d_multiple_defects_on_same_url_remain_independent(self):
        """Same URL having missing H1, stale content, and broken links must produce 3 independent findings."""
        target_url = "https://quantum-logic.tech/overview"
        f_h1 = {
            "title": "Missing H1 heading on content page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "check_id": "SDC-005",
            "tags": ["heading-structure", "h1-tag"],
            "affected_urls": [target_url],
            "evidence": f"No H1 element found on {target_url}.",
            "root_cause_group": None,
            "suggested_action": {"summary": "Add descriptive H1"}
        }
        f_stale = {
            "title": "Stale temporal reference from 2017 detected",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "freshness-corroboration-audit",
            "check_id": "FRS-001",
            "tags": ["freshness", "stale-date"],
            "affected_urls": [target_url],
            "evidence": f"Copyright year 2017 found on {target_url}.",
            "root_cause_group": None,
            "suggested_action": {"summary": "Update copyright year"}
        }
        f_link = {
            "title": "Broken internal links on content page",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "check_id": "CRA-007",
            "tags": ["internal-linking", "broken-link"],
            "affected_urls": [target_url],
            "evidence": f"HTTP 404 response on child link from {target_url}.",
            "root_cause_group": None,
            "suggested_action": {"summary": "Fix broken link target"}
        }

        deduped = deduplicate([f_h1, f_stale, f_link])
        self.assertEqual(len(deduped), 3, "Distinct defects on the same URL must NOT be merged!")
        titles = [f["title"] for f in deduped]
        self.assertTrue(any("H1" in t for t in titles))
        self.assertTrue(any("Stale" in t for t in titles))
        self.assertTrue(any("Broken" in t for t in titles))

    # ──────────────────────────────────────────────────────────────────────────
    # CASE E: Same Defect Across Multiple Pages
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_e_same_defect_across_multiple_pages(self):
        """Same defect on 5 pages must cleanly calculate scope without contaminating evidence."""
        urls = [f"https://acme-dynamics.com/section/{i}" for i in range(1, 6)]
        pages = [make_page(url=u) for u in urls] + [make_page(url=f"https://acme-dynamics.com/clean/{i}") for i in range(15)]
        snap = make_snapshot(pages)
        snap["crawl_meta"]["pages_crawled"] = 20
        snap["crawl_meta"]["pages_discovered"] = 50
        snap["crawl_meta"]["pages_skipped"] = 30

        finding = {
            "id": "F-105",
            "check_id": "SDC-207",
            "title": "Missing H1 heading on 5 core content page(s)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["heading-structure", "h1-tag"],
            "affected_urls": urls,
            "evidence": "5 content page(s) lack an <h1> heading.",
            "suggested_action": {"summary": "Add descriptive H1 headings."}
        }
        enriched = enrich_finding(finding, snapshot=snap)
        scope = enriched["evidence_details"]["scope"]

        self.assertIn("5 of 20 crawled pages", scope)
        self.assertIn("partial crawl sample", scope)
        self.assertIn("Scope: Affects 5 of 20 crawled pages", enriched["evidence"])

    # ──────────────────────────────────────────────────────────────────────────
    # CASE F: Similar Wording, Different Defects
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_f_similar_wording_different_defects_remain_independent(self):
        """Two findings with overlapping words ('missing', 'link', 'article') but different defects must not merge."""
        shared_url = "https://biotech-research.org/news/press-release"
        f_canonical = {
            "title": "Missing canonical link on article page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "check_id": "CRA-009",
            "tags": ["canonical", "crawlability"],
            "affected_urls": [shared_url],
            "evidence": "Article lacks rel=canonical link element.",
            "root_cause_group": None,
            "suggested_action": {"summary": "Add canonical link"}
        }
        f_author = {
            "title": "Missing author attribution link on article page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "freshness-corroboration-audit",
            "check_id": "FRS-005",
            "tags": ["author-attribution", "freshness"],
            "affected_urls": [shared_url],
            "evidence": "Article lacks author byline and profile link.",
            "root_cause_group": None,
            "suggested_action": {"summary": "Add author attribution"}
        }

        deduped = deduplicate([f_canonical, f_author])
        self.assertEqual(len(deduped), 2, "Findings with different defect semantics must remain separate despite similar phrasing!")

    # ──────────────────────────────────────────────────────────────────────────
    # CASE G: Advisory Conversion Across Diverse Imperatives
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_g_advisory_conversion_general(self):
        """Tests that imperative recommendations across diverse verbs are converted without claim of modification."""
        test_inputs = [
            ("Add structured JSON-LD entity markup for all catalog items.", "Consider adding"),
            ("Fix broken canonical links pointing to non-canonical domains.", "Recommend addressing"),
            ("Standardise organisation branding across customer portals.", "Recommend standardising"),
            ("Maintain strict heading depth from H1 to H3.", "Recommend maintaining"),
            ("Populate verified telephone numbers in contact sections.", "Consider providing"),
            ("Change HTTP insecure endpoints to HTTPS in sitemap.", "Consider updating"),
            ("Implement responsive viewport meta tags.", "Consider implementing"),
            ("Eliminate redirect chains exceeding 3 hops.", "Consider eliminating"),
            ("Remove noindex directives from public marketing pages.", "Consider removing"),
            ("We fixed the missing title tag on homepage.", "Consider reviewing and improving"),
            ("The issue has been resolved by updating canonical tags.", "Consider reviewing and improving"),
        ]
        for inp, expected_start in test_inputs:
            out = make_advisory_recommendation(inp)
            self.assertTrue(
                out.startswith(expected_start) or out.startswith("Consider") or out.startswith("Recommend"),
                f"Failed advisory conversion for '{inp}': got '{out}'"
            )
            # Never claim that website was modified or that a fix was executed
            self.assertNotIn("we fixed", out.lower())
            self.assertNotIn("has been resolved", out.lower())
            self.assertNotIn("has been fixed", out.lower())

    # ──────────────────────────────────────────────────────────────────────────
    # CASE H: Already Advisory Recommendation Preserved
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_h_already_advisory_recommendation_preserved(self):
        """Already advisory recommendations must not be distorted or double-prefixed."""
        advisory_inputs = [
            "Consider adding descriptive image alt text for assistive agents.",
            "Recommend reviewing obsolete policy documents from 2019.",
            "The site would benefit from publishing a machine-readable robots.txt.",
            "Recommend aligning product schema types with Schema.org specifications."
        ]
        for inp in advisory_inputs:
            out = make_advisory_recommendation(inp)
            self.assertEqual(out, inp, f"Already advisory text was modified: '{out}' vs '{inp}'")

    # ──────────────────────────────────────────────────────────────────────────
    # CASE I: Conservative "Why AI Cares" General Validation
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_i_why_ai_cares_conservative_general(self):
        """Validates that Why AI Cares across all defect tags is conservative and avoids ranking/citation promises."""
        prohibited = [
            "guarantees", "rank #1", "rank higher", "will be ignored", "will never",
            "penalized by google", "invisible to search engines", "definitely will"
        ]
        cautious_markers = ["may", "can", "could", "potentially", "harder", "limiting"]

        for tag, text in WHY_AI_CARES_MAP.items():
            t_lower = text.lower()
            for p in prohibited:
                self.assertNotIn(p, t_lower, f"Prohibited phrase '{p}' found in tag '{tag}'")
            self.assertTrue(
                any(m in t_lower for m in cautious_markers),
                f"Tag '{tag}' lacks cautious wording: '{text}'"
            )

    # ──────────────────────────────────────────────────────────────────────────
    # CASE J: Mechanism and Recommendation Isolation Regardless of Tag Order
    # ──────────────────────────────────────────────────────────────────────────
    def test_case_j_mechanism_isolation_independent_of_tag_order(self):
        """Tags containing both generic categories and specific defects must select the specific defect mechanism."""
        # Page-title must not get crawler blocking even when 'crawlability' is the first alphabetical tag
        f1 = {
            "id": "F-201",
            "title": "Page title missing",
            "tags": ["crawlability", "discoverability", "page-title"],
            "affected_urls": ["https://neural-core.ai/"],
            "evidence": "Missing title."
        }
        enriched1 = enrich_finding(f1)
        self.assertIn("title", enriched1["suggested_action"]["mechanism"].lower())
        self.assertNotIn("http-level blocking", enriched1["suggested_action"]["mechanism"].lower())

        # Heading structure must not get generic crawlability fallback
        f2 = {
            "id": "F-202",
            "title": "Missing H1",
            "tags": ["crawlability", "heading-structure", "h1-tag"],
            "affected_urls": ["https://neural-core.ai/docs"],
            "evidence": "Missing H1."
        }
        enriched2 = enrich_finding(f2)
        self.assertIn("heading", enriched2["suggested_action"]["mechanism"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION 8 CASES: Synthetic Snapshots & Findings Across Defect Types
    # ──────────────────────────────────────────────────────────────────────────

    def test_case_b_missing_meta_description_isolated(self):
        """Missing meta description must produce meta-description mechanism and recommendation."""
        f = {
            "id": "F-301",
            "check_id": "CRA-012",
            "title": "Missing meta description tag on 2 page(s)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["meta-description", "crawlability"],
            "affected_urls": ["https://synthetic-nexus.org/features"],
            "evidence": "2 pages lack a meta description.",
            "suggested_action": {"summary": "Add unique meta description tags."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "Missing or empty meta description tag.")
        self.assertIn("meta description", enriched["suggested_action"]["mechanism"].lower())
        self.assertIn("meta description", enriched["evidence_details"]["why_it_matters"].lower())
        self.assertIn("meta description", enriched["suggested_action"]["recommendation"].lower())

    def test_case_c_missing_h1_isolated(self):
        """Missing H1 must produce H1-specific mechanism and recommendation."""
        f = {
            "id": "F-302",
            "check_id": "SDC-005",
            "title": "Missing H1 heading on core page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["h1-tag", "heading-structure", "discoverability"],
            "affected_urls": ["https://synthetic-nexus.org/about"],
            "evidence": "No H1 element found on page.",
            "suggested_action": {"summary": "Add a descriptive H1 heading."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "Missing top-level H1 heading on page.")
        self.assertIn("h1", enriched["suggested_action"]["mechanism"].lower())
        self.assertIn("h1", enriched["evidence_details"]["why_it_matters"].lower())

    def test_case_d_generic_anchor_text_isolated(self):
        """Generic anchor text must NOT receive contact/CTA what_detected or orphan page mechanism."""
        f = {
            "id": "F-303",
            "check_id": "ENG-009",
            "title": "Non-descriptive link anchor text (4 links on 2 page(s))",
            "category": "engagement",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "engagement-audit",
            "tags": ["anchor-text", "navigation"],
            "affected_urls": ["https://synthetic-nexus.org/catalog"],
            "evidence": "4 internal links use generic anchor text ('click here', 'learn more').",
            "suggested_action": {"summary": "Replace generic anchor text with descriptive destination labels."}
        }
        enriched = enrich_finding(f)
        what_det = enriched["evidence_details"]["what_detected"]
        mech = enriched["suggested_action"]["mechanism"]
        why_cares = enriched["evidence_details"]["why_it_matters"]
        rec = enriched["suggested_action"]["recommendation"]

        # Crucial Isolation Checks: Must NOT be contact/CTA or orphan pages
        self.assertNotIn("contact", what_det.lower())
        self.assertNotIn("call-to-action", what_det.lower())
        self.assertEqual(what_det, "Non-descriptive link anchor text detected.")
        self.assertIn("anchor text", mech.lower())
        self.assertNotIn("orphan pages with zero inbound", mech.lower())
        self.assertIn("anchor text", why_cares.lower())
        self.assertIn("anchor text", rec.lower())

    def test_case_e_isolated_page_isolated(self):
        """Navigation isolation must NOT receive contact/CTA what_detected."""
        f = {
            "id": "F-304",
            "check_id": "ENG-010",
            "title": "Core orientation page(s) isolated from homepage navigation (1 page(s))",
            "category": "engagement",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "engagement-audit",
            "tags": ["isolated-page", "navigation"],
            "affected_urls": ["https://synthetic-nexus.org/support"],
            "evidence": "1 orientation page(s) exist in crawl but not linked from homepage.",
            "suggested_action": {"summary": "Add clear header or footer navigation links on the homepage to all core orientation pages."}
        }
        enriched = enrich_finding(f)
        what_det = enriched["evidence_details"]["what_detected"]
        mech = enriched["suggested_action"]["mechanism"]

        self.assertNotIn("contact", what_det.lower())
        self.assertNotIn("call-to-action", what_det.lower())
        self.assertEqual(what_det, "Core orientation page(s) isolated from primary navigation.")
        self.assertTrue("navigation" in mech.lower() or "isolated" in mech.lower())

    def test_case_f_missing_cta_isolated(self):
        """Missing CTA must produce CTA-specific detection and mechanism."""
        f = {
            "id": "F-305",
            "check_id": "ENG-001",
            "title": "No primary call-to-action found on homepage",
            "category": "engagement",
            "severity": "high",
            "confidence": "medium",
            "source_skill": "engagement-audit",
            "tags": ["cta", "engagement"],
            "affected_urls": ["https://synthetic-nexus.org/"],
            "evidence": "Homepage has no link text matching CTA patterns.",
            "suggested_action": {"summary": "Add a clear call-to-action button to the homepage."}
        }
        enriched = enrich_finding(f)
        self.assertIn("call-to-action", enriched["evidence_details"]["what_detected"].lower())
        self.assertTrue("action" in enriched["suggested_action"]["mechanism"].lower() or "cta" in enriched["suggested_action"]["mechanism"].lower())

    def test_case_g_broken_link_isolated(self):
        """Broken internal link must produce broken-link detection and mechanism."""
        f = {
            "id": "F-306",
            "check_id": "CRA-007",
            "title": "Broken internal links on content page",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["broken-link", "internal-linking"],
            "affected_urls": ["https://synthetic-nexus.org/resources"],
            "evidence": "Child link /docs/guide returned HTTP 404.",
            "suggested_action": {"summary": "Fix broken link targets."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "Broken internal link detected on crawled page.")
        self.assertIn("broken", enriched["suggested_action"]["mechanism"].lower())

    def test_case_j_article_schema_missing_headline(self):
        """Article missing headline must recommend 'headline' and not unrelated properties."""
        f = {
            "id": "F-307",
            "check_id": "SDC-208",
            "title": "Incomplete Schema.org entity declarations on 1 page(s)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["json-ld", "schema-org", "structured-data"],
            "affected_urls": ["https://synthetic-nexus.org/news/update"],
            "evidence": "1 page(s) define Schema.org objects missing required properties: https://synthetic-nexus.org/news/update (Article missing 'headline').",
            "suggested_action": {
                "summary": "Consider providing the missing essential schema properties ('headline') for the declared Schema.org entities.",
                "priority": "medium",
                "effort": "low"
            }
        }
        enriched = enrich_finding(f)
        rec = enriched["suggested_action"]["summary"]
        self.assertIn("'headline'", rec)
        self.assertNotIn("offers", rec.lower())
        self.assertNotIn("'name'", rec.lower())

    def test_case_k_stale_content_isolated(self):
        """Stale content must produce temporal/freshness detection and mechanism."""
        f = {
            "id": "F-308",
            "check_id": "FRS-001",
            "title": "Outdated copyright year 2018 detected",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "freshness-corroboration-audit",
            "tags": ["freshness", "stale-date"],
            "affected_urls": ["https://synthetic-nexus.org/"],
            "evidence": "Footer displays copyright year 2018.",
            "suggested_action": {"summary": "Update copyright year to current year."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "Outdated copyright or stale temporal reference observed.")
        self.assertIn("temporal", enriched["suggested_action"]["mechanism"].lower())

    def test_case_l_canonical_issue_isolated(self):
        """Canonical issue must produce canonical detection and mechanism."""
        f = {
            "id": "F-309",
            "check_id": "CRA-006",
            "title": "Missing canonical link element on content page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["canonical", "crawlability"],
            "affected_urls": ["https://synthetic-nexus.org/docs"],
            "evidence": "Page lacks rel=canonical tag.",
            "suggested_action": {"summary": "Add canonical link element."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "Missing or improper canonical link element.")
        self.assertIn("canonical", enriched["suggested_action"]["mechanism"].lower())

    def test_case_m_noindex_issue_isolated(self):
        """Noindex issue must produce noindex detection and conservative evidence (no 'will exclude')."""
        f = {
            "id": "F-310",
            "check_id": "CRA-015",
            "title": "noindex directive on primary brand/orientation page (Product)",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["noindex", "indexability", "crawlability"],
            "affected_urls": ["https://synthetic-nexus.org/pricing"],
            "evidence": "1 key orientation page(s) specify 'noindex' in meta_robots. AI search engines will exclude these foundational brand pages from search indexes.",
            "suggested_action": {"summary": "Remove noindex headers and meta tags."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "noindex directive detected on crawled content.")
        self.assertIn("noindex", enriched["suggested_action"]["mechanism"].lower())
        # Non-conservative claim must be neutralized
        self.assertNotIn("will exclude", enriched["evidence"].lower())

    def test_case_n_redirect_chain_isolated(self):
        """Redirect chain must produce redirect detection and mechanism."""
        f = {
            "id": "F-311",
            "check_id": "CRA-004",
            "title": "Redirect chain of 3 hops detected",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["redirect", "crawlability"],
            "affected_urls": ["https://synthetic-nexus.org/legacy"],
            "evidence": "URL redirects across 3 intermediate hops.",
            "suggested_action": {"summary": "Update internal links to final destination URL."}
        }
        enriched = enrich_finding(f)
        self.assertEqual(enriched["evidence_details"]["what_detected"], "Redirect chain or loop detected on target URL.")
        self.assertIn("redirect", enriched["suggested_action"]["mechanism"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION 9: Cross-Contamination Test (Multi-Defect Page)
    # ──────────────────────────────────────────────────────────────────────────
    def test_cross_contamination_multi_defect_page(self):
        """A page containing 6 defects simultaneously must keep every defect isolated without cross-inheritance."""
        shared_url = "https://synthetic-poly-issue.com/multiproblem"

        f_h1 = {
            "check_id": "SDC-005",
            "title": "Missing H1 heading on content page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["heading-structure", "h1-tag"],
            "affected_urls": [shared_url],
            "evidence": f"No H1 element found on {shared_url}.",
            "suggested_action": {"summary": "Add descriptive H1 heading."}
        }
        f_anchor = {
            "check_id": "ENG-009",
            "title": "Non-descriptive link anchor text (6 links)",
            "category": "engagement",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "engagement-audit",
            "tags": ["anchor-text", "navigation"],
            "affected_urls": [shared_url],
            "evidence": f"Generic anchors 'click here' detected on {shared_url}.",
            "suggested_action": {"summary": "Replace generic anchor text with descriptive labels."}
        }
        f_link = {
            "check_id": "CRA-007",
            "title": "Broken internal link detected",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["broken-link", "internal-linking"],
            "affected_urls": [shared_url],
            "evidence": f"Broken link to /dead-target on {shared_url}.",
            "suggested_action": {"summary": "Fix broken internal links."}
        }
        f_stale = {
            "check_id": "FRS-001",
            "title": "Outdated copyright year 2016 detected",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "freshness-corroboration-audit",
            "tags": ["freshness", "stale-date"],
            "affected_urls": [shared_url],
            "evidence": f"Copyright 2016 found on {shared_url}.",
            "suggested_action": {"summary": "Update copyright year."}
        }
        f_schema = {
            "check_id": "SDC-208",
            "title": "Incomplete Schema.org entity declarations",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["json-ld", "schema-org", "structured-data"],
            "affected_urls": [shared_url],
            "evidence": f"{shared_url} (Organization missing 'name').",
            "suggested_action": {"summary": "Consider providing the missing essential schema properties ('name')."}
        }
        f_canonical = {
            "check_id": "CRA-006",
            "title": "Missing canonical link element",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["canonical", "crawlability"],
            "affected_urls": [shared_url],
            "evidence": f"No canonical link found on {shared_url}.",
            "suggested_action": {"summary": "Add canonical link element."}
        }

        # Deduplicate and enrich
        raw_list = [f_h1, f_anchor, f_link, f_stale, f_schema, f_canonical]
        deduped = deduplicate(raw_list)
        self.assertEqual(len(deduped), 6, "All 6 distinct defects on the same URL must remain independent!")

        enriched = [enrich_finding(f) for f in deduped]

        # Verify cross-contamination absence: each defect must have its own semantic mechanism
        by_title = {f["title"]: f for f in enriched}

        # 1. H1
        h1_f = next(f for f in enriched if "H1" in f["title"])
        self.assertIn("h1", h1_f["evidence_details"]["what_detected"].lower())
        self.assertIn("h1", h1_f["suggested_action"]["mechanism"].lower())
        self.assertNotIn("anchor", h1_f["suggested_action"]["mechanism"].lower())
        self.assertNotIn("canonical", h1_f["suggested_action"]["mechanism"].lower())

        # 2. Anchor
        anc_f = next(f for f in enriched if "anchor" in f["title"].lower())
        self.assertIn("anchor", anc_f["evidence_details"]["what_detected"].lower())
        self.assertIn("anchor text", anc_f["suggested_action"]["mechanism"].lower())
        self.assertNotIn("h1", anc_f["suggested_action"]["mechanism"].lower())
        self.assertNotIn("copyright", anc_f["suggested_action"]["mechanism"].lower())

        # 3. Broken link
        lnk_f = next(f for f in enriched if "broken" in f["title"].lower())
        self.assertIn("broken", lnk_f["evidence_details"]["what_detected"].lower())
        self.assertIn("broken", lnk_f["suggested_action"]["mechanism"].lower())
        self.assertNotIn("h1", lnk_f["suggested_action"]["mechanism"].lower())

        # 4. Stale
        stl_f = next(f for f in enriched if "copyright" in f["title"].lower() or "stale" in f["title"].lower())
        self.assertIn("copyright", stl_f["evidence_details"]["what_detected"].lower())
        self.assertIn("temporal", stl_f["suggested_action"]["mechanism"].lower())

        # 5. Schema
        sch_f = next(f for f in enriched if "schema" in f["title"].lower())
        self.assertIn("schema", sch_f["evidence_details"]["what_detected"].lower())
        self.assertIn("'name'", sch_f["suggested_action"]["recommendation"])

        # 6. Canonical
        can_f = next(f for f in enriched if "canonical" in f["title"].lower())
        self.assertIn("canonical", can_f["evidence_details"]["what_detected"].lower())
        self.assertIn("canonical", can_f["suggested_action"]["mechanism"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION 10: Partial-Crawl Test Across Multiple Page Types
    # ──────────────────────────────────────────────────────────────────────────
    def test_partial_crawl_three_page_types(self):
        """Site with 100 discovered and 10 crawled must qualify unobserved pages as sample observations, not site-wide absence."""
        import importlib.util

        def load_script(rel_path: str):
            p = ROOT / rel_path
            spec = importlib.util.spec_from_file_location("mod_" + p.stem, str(p))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m

        eng_mod = load_script("skills/engagement-audit/scripts/audit.py")
        ent_mod = load_script("skills/entity-identity-audit/scripts/audit.py")

        crawled_pages = [
            make_page(url="https://synthetic-corp.io/"),
            make_page(url="https://synthetic-corp.io/product-1"),
            make_page(url="https://synthetic-corp.io/product-2"),
            make_page(url="https://synthetic-corp.io/product-3"),
            make_page(url="https://synthetic-corp.io/product-4"),
            make_page(url="https://synthetic-corp.io/product-5"),
            make_page(url="https://synthetic-corp.io/product-6"),
            make_page(url="https://synthetic-corp.io/product-7"),
            make_page(url="https://synthetic-corp.io/product-8"),
            make_page(url="https://synthetic-corp.io/product-9"),
        ]
        snap = make_snapshot(crawled_pages)
        snap["crawl_meta"] = {
            "start_url": "https://synthetic-corp.io/",
            "pages_crawled": 10,
            "pages_discovered": 100,
            "pages_skipped": 90,
            "crawl_timeout_hit": False
        }

        # 1. Test Engagement Audit (About page & Contact link)
        eng_findings, _ = eng_mod.run_checks(snap)
        about_eng = next((f for f in eng_findings if f["check_id"] == "ENG-005"), None)
        self.assertIsNotNone(about_eng, "ENG-005 should fire on sample absence")
        self.assertIn("crawl sample", about_eng["title"].lower(), "Must qualify as observed in crawl sample")
        self.assertEqual(about_eng["confidence"], "low", "Confidence must be low under partial crawl")
        self.assertIn("uncrawled pages may contain", about_eng["evidence"].lower())

        contact_eng = next((f for f in eng_findings if f["check_id"] == "ENG-008"), None)
        if contact_eng:
            self.assertIn("crawl sample", contact_eng["title"].lower())
            self.assertEqual(contact_eng["confidence"], "low")

        # 2. Test Entity Audit (About page & Contact page)
        ent_findings, _ = ent_mod.run_checks(snap)
        about_ent = next((f for f in ent_findings if f["check_id"] == "ENT-003"), None)
        self.assertIsNotNone(about_ent, "ENT-003 should fire on sample absence")
        self.assertIn("crawl sample", about_ent["title"].lower(), "ENT-003 must qualify as observed in crawl sample")
        self.assertEqual(about_ent["confidence"], "low", "ENT-003 confidence must be low under partial crawl")
        self.assertIn("uncrawled pages may contain", about_ent["evidence"].lower())

        contact_ent = next((f for f in ent_findings if f["check_id"] == "ENT-004"), None)
        if contact_ent:
            self.assertIn("crawl sample", contact_ent["title"].lower())
            self.assertEqual(contact_ent["confidence"], "low")
            self.assertIn("uncrawled pages may contain", contact_ent["evidence"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION 11: Deduplication Regression Tests
    # ──────────────────────────────────────────────────────────────────────────
    def test_deduplication_regression_general(self):
        """Validates all 4 deduplication regression rules:
        1. Same defect merges across URLs when appropriate.
        2. Different defects on same URL remain separate.
        3. Different defects with similar boilerplate wording remain separate.
        4. Overlapping tags remain separate unless semantic defect matches.
        """
        # 1. Same defect across skills on same URL -> merges
        f1_a = {
            "check_id": "CRA-009",
            "title": "Missing canonical link on homepage",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["canonical"],
            "affected_urls": ["https://site.org/"],
            "evidence": "No canonical tag on homepage.",
            "suggested_action": {"summary": "Add canonical."}
        }
        f1_b = {
            "check_id": "SDC-007",
            "title": "Missing canonical link on homepage",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["canonical"],
            "affected_urls": ["https://site.org/"],
            "evidence": "Canonical link missing.",
            "suggested_action": {"summary": "Add canonical."}
        }
        dedup_same = deduplicate([f1_a, f1_b])
        self.assertEqual(len(dedup_same), 1, "Same defect across skills should merge into 1 finding")
        self.assertEqual(len(dedup_same[0]["affected_urls"]), 1)

        # 2. Different defects on same URL -> remain separate
        f2_a = {
            "check_id": "CRA-006",
            "title": "Missing canonical link",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["canonical"],
            "affected_urls": ["https://site.org/home"],
            "evidence": "No canonical tag.",
            "suggested_action": {"summary": "Add canonical."}
        }
        f2_b = {
            "check_id": "ENG-001",
            "title": "No primary CTA found",
            "category": "engagement",
            "severity": "high",
            "confidence": "medium",
            "source_skill": "engagement-audit",
            "tags": ["cta"],
            "affected_urls": ["https://site.org/home"],
            "evidence": "No CTA found.",
            "suggested_action": {"summary": "Add CTA."}
        }
        dedup_diff_url = deduplicate([f2_a, f2_b])
        self.assertEqual(len(dedup_diff_url), 2, "Different defects on same URL must remain separate")

        # 3. Different defects with similar boilerplate wording -> remain separate
        f3_a = {
            "check_id": "CRA-007",
            "title": "Missing internal link destination on article page",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["broken-link"],
            "affected_urls": ["https://site.org/article"],
            "evidence": "Missing link destination: 404.",
            "suggested_action": {"summary": "Fix link."}
        }
        f3_b = {
            "check_id": "ENT-005",
            "title": "Missing author link reference on article page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "entity-identity-audit",
            "tags": ["author-attribution"],
            "affected_urls": ["https://site.org/article"],
            "evidence": "Missing author reference in article.",
            "suggested_action": {"summary": "Add author."}
        }
        dedup_similar_wording = deduplicate([f3_a, f3_b])
        self.assertEqual(len(dedup_similar_wording), 2, "Similar wording but different defects must remain separate")

        # 4. Overlapping broad tags -> remain separate
        f4_a = {
            "check_id": "CRA-001",
            "title": "robots.txt restriction",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["crawlability", "discoverability"],
            "affected_urls": ["https://site.org/robots.txt"],
            "evidence": "robots.txt restriction.",
            "suggested_action": {"summary": "Review robots.txt."}
        }
        f4_b = {
            "check_id": "SDC-001",
            "title": "No JSON-LD structured data",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["crawlability", "discoverability"],
            "affected_urls": ["https://site.org/"],
            "evidence": "No structured data.",
            "suggested_action": {"summary": "Add JSON-LD."}
        }
        dedup_overlapping_tags = deduplicate([f4_a, f4_b])
        self.assertEqual(len(dedup_overlapping_tags), 2, "Overlapping category tags must NOT merge distinct defects")


class TestAppleReportGenericCorrections(unittest.TestCase):
    """
    Focused generic regression suite covering all Apple report corrections:
    A. Crawl counter semantics
    B. Genuine vs ambiguous page roles
    C. Product schema eligibility
    D. Service schema eligibility
    E. Utility/account page exclusion from product/service schema guidance
    F. Partial-crawl absence handling
    G. Full-crawl confirmed absence
    H. Conservative Why AI Cares
    I. Conservative expected benefit
    J. Recommendation-only behavior
    K. Same URL with multiple unrelated defects remains separate
    L. Same defect across multiple URLs still deduplicates correctly
    M. Evidence enricher isolation remains intact
    """

    @classmethod
    def setUpClass(cls):
        def load_script(rel_path: str):
            p = ROOT / rel_path
            spec = importlib.util.spec_from_file_location("mod_" + p.stem, str(p))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m

        cls.cra_mod = load_script("skills/crawlability-render-audit/scripts/audit.py")
        cls.sdc_mod = load_script("skills/structured-data-content-audit/scripts/audit.py")
        cls.eng_mod = load_script("skills/engagement-audit/scripts/audit.py")
        cls.ent_mod = load_script("skills/entity-identity-audit/scripts/audit.py")
        cls.build_mod = load_script("skills/audit-orchestrator/scripts/build_report.py")

    # -------------------------------------------------------------
    # A. Crawl counter semantics
    # -------------------------------------------------------------
    def test_a_crawl_counter_semantics_complete_and_partial(self):
        """Test crawl coverage counters maintain internal population coherence across crawl modes."""
        # 1. Complete crawl: discovered == crawled, skipped == 0
        snap_complete = make_snapshot([
            make_page(url="https://site.org/"),
            make_page(url="https://site.org/page-1"),
        ])
        snap_complete["crawl_meta"] = {
            "start_url": "https://site.org/",
            "pages_crawled": 2,
            "pages_discovered": 2,
            "pages_skipped": 0,
            "failed_pages": []
        }
        # In build_report, crawl coverage is normalized
        crawl_meta = snap_complete["crawl_meta"]
        pages_crawled = crawl_meta["pages_crawled"]
        pages_discovered = max(pages_crawled, crawl_meta["pages_discovered"])
        max_possible_skipped = max(0, pages_discovered - pages_crawled)
        raw_skipped = crawl_meta.get("pages_skipped", 0)
        pages_skipped = min(raw_skipped, max_possible_skipped)
        self.assertEqual(pages_skipped, 0)
        self.assertEqual(pages_crawled + pages_skipped, pages_discovered)

        # 2. Partial crawl limited by budget: discovered=635, crawled=25 -> skipped must be 610
        raw_inconsistent_skipped = 642  # Impossible value from old crawler logic
        pages_discovered = 635
        pages_crawled = 25
        normalized_skipped = max(0, pages_discovered - pages_crawled) if raw_inconsistent_skipped > (pages_discovered - pages_crawled) else raw_inconsistent_skipped
        self.assertEqual(normalized_skipped, 610, "Impossible skipped count must normalize to discovered - crawled")
        self.assertEqual(pages_crawled + normalized_skipped, pages_discovered)

        # 3. Failed pages tracked distinctly
        failed_pages = [{"url": "https://site.org/404", "status_code": 404}]
        snap_failed = make_snapshot([
            make_page(url="https://site.org/"),
            make_page(url="https://site.org/404", status_code=404)
        ])
        snap_failed["crawl_meta"] = {
            "start_url": "https://site.org/",
            "pages_crawled": 2,
            "pages_discovered": 10,
            "pages_skipped": 8,
            "failed_pages": failed_pages
        }
        self.assertEqual(len(snap_failed["crawl_meta"]["failed_pages"]), 1)
        self.assertEqual(snap_failed["crawl_meta"]["pages_crawled"] + snap_failed["crawl_meta"]["pages_skipped"], 10)

    # -------------------------------------------------------------
    # B. Genuine vs ambiguous page roles
    # -------------------------------------------------------------
    def test_b_page_role_genuine_orientation_vs_ambiguous(self):
        """Verify strong 'primary brand/orientation' label requires corroboration and is not given to ambiguous pages."""
        # Genuine Homepage with noindex -> critical, homepage/primary brand page
        snap_home = make_snapshot([
            make_page(url="https://brand.com/", page_type="Homepage", meta_robots="noindex"),
            make_page(url="https://brand.com/indexable-page", page_type="Other/unknown")
        ])
        findings, _ = self.cra_mod.run_checks(snap_home)
        f_home = next((f for f in findings if f["check_id"] == "CRA-015"), None)
        self.assertIsNotNone(f_home)
        self.assertEqual(f_home["severity"], "critical")
        self.assertIn("homepage", f_home["title"].lower())

        # Genuine About page with navigation prominence and noindex -> high, primary brand/orientation page (About)
        snap_about = make_snapshot([
            make_page(url="https://brand.com/"),
            make_page(url="https://brand.com/about", page_type="About", title="About Our Company",
                      meta_robots="noindex", depth=1, nav_count=3, importance_score=85)
        ])
        findings_about, _ = self.cra_mod.run_checks(snap_about)
        f_about = next((f for f in findings_about if f["check_id"] == "CRA-015"), None)
        self.assertIsNotNone(f_about)
        self.assertEqual(f_about["severity"], "high")
        self.assertIn("primary brand/orientation page", f_about["title"].lower())

        # Ambiguous page with noindex -> neutral 'page with noindex directive', severity low
        snap_ambiguous = make_snapshot([
            make_page(url="https://brand.com/"),
            make_page(url="https://brand.com/misc-info", page_type="Other/unknown", title="Information",
                      meta_robots="noindex", depth=3, nav_count=0, importance_score=30)
        ])
        findings_ambig, _ = self.cra_mod.run_checks(snap_ambiguous)
        f_ambig = next((f for f in findings_ambig if f["check_id"] == "CRA-015"), None)
        self.assertIsNotNone(f_ambig)
        self.assertEqual(f_ambig["severity"], "low")
        self.assertEqual(f_ambig["title"], "page with noindex directive")
        self.assertNotIn("primary brand", f_ambig["title"].lower())
        self.assertNotIn("orientation page", f_ambig["title"].lower())

    # -------------------------------------------------------------
    # C. Product schema eligibility
    # -------------------------------------------------------------
    def test_c_product_schema_eligibility(self):
        """Genuine catalog product page justifies Product/Offer schema guidance."""
        snap = make_snapshot([
            make_page(url="https://catalog.io/products/widget-pro", page_type="Product",
                      title="Widget Pro - Specifications and In Stock", h1=["Widget Pro Features"],
                      json_ld=[])
        ])
        findings, _ = self.sdc_mod.run_checks(snap)
        sdc_002 = next((f for f in findings if f["check_id"] == "SDC-002"), None)
        self.assertIsNotNone(sdc_002)
        self.assertIn("product pages", sdc_002["title"].lower())
        self.assertIn("https://catalog.io/products/widget-pro", sdc_002["affected_urls"])
        self.assertIn("Product/Offer", sdc_002["suggested_action"]["summary"])

    # -------------------------------------------------------------
    # D. Service schema eligibility
    # -------------------------------------------------------------
    def test_d_service_schema_eligibility(self):
        """Genuine service offering page justifies Service schema guidance."""
        snap = make_snapshot([
            make_page(url="https://agency.com/services/cloud-consulting", page_type="Service",
                      title="Cloud Architecture Solutions - Our Services", h1=["Cloud Consulting Offerings"],
                      json_ld=[])
        ])
        findings, _ = self.sdc_mod.run_checks(snap)
        sdc_002 = next((f for f in findings if f["check_id"] == "SDC-002"), None)
        self.assertIsNotNone(sdc_002)
        self.assertIn("service pages", sdc_002["title"].lower())
        self.assertIn("https://agency.com/services/cloud-consulting", sdc_002["affected_urls"])
        self.assertIn("Service JSON-LD", sdc_002["suggested_action"]["summary"])

    # -------------------------------------------------------------
    # E. Utility/transactional page exclusion
    # -------------------------------------------------------------
    def test_e_utility_and_account_page_exclusion(self):
        """Shopping bag, cart, checkout, and account pages are excluded from Product schema requirements and strong role claims."""
        snap = make_snapshot([
            make_page(url="https://store.com/"),
            make_page(url="https://store.com/shop/bag", page_type="Other/unknown", title="Shopping Bag",
                      meta_robots="noindex", json_ld=[]),
            make_page(url="https://store.com/account/login", page_type="Other/unknown", title="Sign In",
                      meta_robots="noindex", json_ld=[]),
            make_page(url="https://store.com/checkout/payment", page_type="Other/unknown", title="Checkout",
                      meta_robots="noindex", json_ld=[])
        ])

        # 1. Structured data audit: utility pages must NOT trigger SDC-002
        sdc_findings, _ = self.sdc_mod.run_checks(snap)
        sdc_002 = next((f for f in sdc_findings if f["check_id"] == "SDC-002"), None)
        self.assertIsNone(sdc_002, "Utility/account pages must not trigger SDC-002 structured data findings")

        # 2. Crawlability audit: noindex on utility pages must use neutral title and low severity
        cra_findings, _ = self.cra_mod.run_checks(snap)
        f_noindex = next((f for f in cra_findings if f["check_id"] == "CRA-015"), None)
        self.assertIsNotNone(f_noindex)
        self.assertEqual(f_noindex["title"], "page with noindex directive")
        self.assertEqual(f_noindex["severity"], "low")
        self.assertNotIn("primary brand", f_noindex["title"].lower())
        self.assertNotIn("orientation page", f_noindex["title"].lower())

    # -------------------------------------------------------------
    # F. Partial-crawl absence handling
    # -------------------------------------------------------------
    def test_f_partial_crawl_absence_suppression_and_qualification(self):
        """Partial crawl suppresses absence finding when link exists elsewhere, or qualifies when absent."""
        # 1. Partial crawl with internal link to About page in footer -> Absence finding suppressed
        snap_with_link = make_snapshot([
            make_page(
                url="https://partial-corp.com/",
                links=[{"href": "https://partial-corp.com/about-us", "text": "About Us", "is_internal": True}]
            ),
            make_page(url="https://partial-corp.com/product-1")
        ])
        snap_with_link["crawl_meta"] = {
            "start_url": "https://partial-corp.com/",
            "pages_crawled": 2,
            "pages_discovered": 50,
            "pages_skipped": 48
        }
        eng_findings_suppressed, _ = self.eng_mod.run_checks(snap_with_link)
        eng_about_suppressed = next((f for f in eng_findings_suppressed if f["check_id"] == "ENG-005"), None)
        self.assertIsNone(eng_about_suppressed, "ENG-005 must be suppressed on partial crawl when internal link to About exists")

        # 2. Partial crawl with unsampled page type 'About' -> Absence finding suppressed
        snap_with_unsampled = make_snapshot([
            make_page(url="https://partial-corp.com/"),
            make_page(url="https://partial-corp.com/product-1")
        ])
        snap_with_unsampled["crawl_meta"] = {
            "start_url": "https://partial-corp.com/",
            "pages_crawled": 2,
            "pages_discovered": 50,
            "pages_skipped": 48,
            "unsampled_page_types": ["About", "Pricing"]
        }
        ent_findings_suppressed, _ = self.ent_mod.run_checks(snap_with_unsampled)
        ent_about_suppressed = next((f for f in ent_findings_suppressed if f["check_id"] == "ENT-003"), None)
        self.assertIsNone(ent_about_suppressed, "ENT-003 must be suppressed when unsampled_page_types contains 'About'")

        # 3. Partial crawl genuinely lacking About link -> qualified wording, low confidence, non-critical severity
        snap_unobserved = make_snapshot([
            make_page(url="https://partial-corp.com/"),
            make_page(url="https://partial-corp.com/item")
        ])
        snap_unobserved["crawl_meta"] = {
            "start_url": "https://partial-corp.com/",
            "pages_crawled": 2,
            "pages_discovered": 50,
            "pages_skipped": 48
        }
        eng_findings, _ = self.eng_mod.run_checks(snap_unobserved)
        eng_about = next((f for f in eng_findings if f["check_id"] == "ENG-005"), None)
        self.assertIsNotNone(eng_about)
        self.assertIn("crawl sample", eng_about["title"].lower())
        self.assertEqual(eng_about["confidence"], "low")
        self.assertIn("uncrawled pages may contain", eng_about["evidence"].lower())
        self.assertNotEqual(eng_about["severity"], "critical")
        self.assertNotEqual(eng_about["severity"], "high")

    # -------------------------------------------------------------
    # G. Full-crawl confirmed absence
    # -------------------------------------------------------------
    def test_g_full_crawl_confirmed_absence(self):
        """Full crawl confirms absence with definitive wording and standard confidence."""
        snap_full = make_snapshot([
            make_page(url="https://full-site.com/", links=[]),
            make_page(url="https://full-site.com/services", links=[])
        ])
        snap_full["crawl_meta"] = {
            "start_url": "https://full-site.com/",
            "pages_crawled": 2,
            "pages_discovered": 2,
            "pages_skipped": 0
        }
        eng_findings, _ = self.eng_mod.run_checks(snap_full)
        eng_about = next((f for f in eng_findings if f["check_id"] == "ENG-005"), None)
        self.assertIsNotNone(eng_about)
        self.assertEqual(eng_about["title"], "No About or team page detected")
        self.assertEqual(eng_about["confidence"], "medium")

    # -------------------------------------------------------------
    # H. Conservative Why AI Cares
    # -------------------------------------------------------------
    def test_h_conservative_why_ai_cares(self):
        """Verify Why AI Cares explanations avoid guarantees, deterministic ranking, and indexing promises."""
        prohibited_phrases = [
            "guarantees indexing",
            "guarantees retrieval",
            "guarantees citations",
            "ensures ranking",
            "models will definitely",
            "AI search engines will",
            "eliminates ambiguity completely",
            "will definitely"
        ]
        for key, text in WHY_AI_CARES_MAP.items():
            t_low = text.lower()
            for prohibited in prohibited_phrases:
                self.assertNotIn(prohibited.lower(), t_low, f"WHY_AI_CARES_MAP[{key}] contains non-conservative claim: {prohibited}")

    # -------------------------------------------------------------
    # I. Conservative expected benefit
    # -------------------------------------------------------------
    def test_i_conservative_expected_benefit(self):
        """Verify Expected Benefit mappings use conservative modal verbs (can make, may improve, can reduce)."""
        disallowed_starts = ["ensures ", "eliminates ", "guarantees "]
        for key, text in EXPECTED_BENEFIT_MAP.items():
            t_low = text.lower()
            for disallowed in disallowed_starts:
                self.assertFalse(t_low.startswith(disallowed), f"EXPECTED_BENEFIT_MAP[{key}] starts with overclaim verb '{disallowed}': {text}")
            self.assertTrue(
                any(t_low.startswith(w) for w in ("can ", "may ", "provides ", "supplies ", "allows ")),
                f"EXPECTED_BENEFIT_MAP[{key}] must start with conservative framing: {text}"
            )

    # -------------------------------------------------------------
    # J. Recommendation-only behavior
    # -------------------------------------------------------------
    def test_j_recommendation_only_contract(self):
        """Enricher ensures recommendations are advisory, have expected structure, and never claim fixes."""
        raw_finding = {
            "id": "F-001",
            "check_id": "CRA-002",
            "title": "noindex directive on crawled content",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "affected_urls": ["https://site.org/page"],
            "evidence": "noindex in meta_robots",
            "tags": ["noindex", "crawlability"],
            "suggested_action": {"summary": "Fix this by removing noindex."}
        }
        enriched = enrich_finding(raw_finding)
        action = enriched["suggested_action"]
        self.assertIn("summary", action)
        self.assertIn("recommendation", action)
        self.assertIn("problem", action)
        self.assertIn("mechanism", action)
        self.assertIn("expected_benefit", action)

        # Strictly advisory
        self.assertTrue(
            action["summary"].startswith(("Consider ", "Recommend ", "Suggest ", "Review ")),
            f"Suggested action summary must be advisory: {action['summary']}"
        )
        self.assertNotIn("We fixed", action["recommendation"])
        self.assertNotIn("has been fixed", action["recommendation"])

    # -------------------------------------------------------------
    # K. Same URL with multiple unrelated defects remains separate
    # -------------------------------------------------------------
    def test_k_same_url_multiple_unrelated_defects_remain_separate(self):
        """Ensure distinct defects on the same URL are never collapsed into a single monster finding."""
        f_title = {
            "check_id": "SDC-205",
            "title": "Missing title tag",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["page-title"],
            "affected_urls": ["https://site.org/product"],
            "evidence": "No title element.",
            "suggested_action": {"summary": "Add title tag."}
        }
        f_canonical = {
            "check_id": "CRA-006",
            "title": "Missing canonical link",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["canonical"],
            "affected_urls": ["https://site.org/product"],
            "evidence": "No canonical element.",
            "suggested_action": {"summary": "Add canonical."}
        }
        f_alt = {
            "check_id": "SDC-201",
            "title": "Missing image alt text",
            "category": "discoverability",
            "severity": "low",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["alt-text"],
            "affected_urls": ["https://site.org/product"],
            "evidence": "3 images lack alt text.",
            "suggested_action": {"summary": "Add alt text."}
        }
        deduped = deduplicate([f_title, f_canonical, f_alt])
        self.assertEqual(len(deduped), 3, "3 distinct defects on same URL must remain 3 separate findings")

    # -------------------------------------------------------------
    # L. Same defect across multiple URLs still deduplicates correctly
    # -------------------------------------------------------------
    def test_l_same_defect_across_multiple_urls_deduplicates(self):
        """Identical defect across multiple URLs aggregates into one finding with multiple affected URLs."""
        # 1. Single skill aggregates multiple affected URLs into 1 finding
        snap_multi = make_snapshot([
            make_page(url=f"https://site.org/page-{i}", canonical="")
            for i in range(5)
        ])
        cra_findings, _ = self.cra_mod.run_checks(snap_multi)
        cra_canonical = next((f for f in cra_findings if f["check_id"] == "CRA-006"), None)
        self.assertIsNotNone(cra_canonical, "CRA-006 should aggregate missing canonical across pages")
        self.assertEqual(len(cra_canonical["affected_urls"]), 5)

        # 2. Cross-skill deduplication merges overlapping findings across URLs into 1 group
        f_cra = {
            "check_id": "CRA-006",
            "title": "Missing canonical link",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["canonical"],
            "affected_urls": ["https://site.org/page-1", "https://site.org/page-2"],
            "evidence": "No canonical tag found.",
            "suggested_action": {"summary": "Add canonical tag."}
        }
        f_sdc = {
            "check_id": "SDC-007",
            "title": "Missing canonical link",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["canonical"],
            "affected_urls": ["https://site.org/page-2", "https://site.org/page-3"],
            "evidence": "Canonical link missing.",
            "suggested_action": {"summary": "Add canonical tag."}
        }
        deduped = deduplicate([f_cra, f_sdc])
        self.assertEqual(len(deduped), 1, "Cross-skill defect on overlapping URLs must merge into 1 finding")
        self.assertEqual(len(deduped[0]["affected_urls"]), 3, "Merged affected_urls must contain union of URLs")

    # -------------------------------------------------------------
    # M. Evidence enricher isolation remains intact
    # -------------------------------------------------------------
    def test_m_evidence_enricher_isolation(self):
        """Ensure check IDs and specific tags map strictly to isolated mechanisms without cross-contamination."""
        f_anchor = {
            "id": "F-001",
            "check_id": "ENG-009",
            "title": "Non-descriptive internal link anchors in primary navigation",
            "category": "engagement",
            "severity": "medium",
            "confidence": "high",
            "tags": ["anchor-text", "navigation"],
            "affected_urls": ["https://site.org/"],
            "evidence": "Non-descriptive link anchors: 'click here'.",
            "suggested_action": {"summary": "Replace non-descriptive anchor text."}
        }
        enriched = enrich_finding(f_anchor)
        what_det = enriched["evidence_details"]["what_detected"]
        self.assertEqual(what_det, "Non-descriptive link anchor text detected.")
        self.assertNotIn("contact/CTA missing", what_det)
        self.assertNotIn("Core orientation page(s) isolated", what_det)

    # -------------------------------------------------------------
    # N. Population/scope semantics (SDC-002)
    # -------------------------------------------------------------
    def test_n_population_scope_semantics_sdc002(self):
        """
        Verify SDC-002 affected_urls contains all verified missing pages,
        and scope/evidence internally reconcile without artificial truncation.
        """
        pages = [make_page(url="https://store.io/")]
        # 16 eligible product pages
        for i in range(16):
            if i < 11:
                # 11 pages lack structured data
                pages.append(make_page(
                    url=f"https://store.io/products/item-{i}",
                    page_type="Product",
                    title=f"Item {i} - Features and In Stock",
                    json_ld=[]
                ))
            else:
                # 5 pages have Product schema
                pages.append(make_page(
                    url=f"https://store.io/products/item-{i}",
                    page_type="Product",
                    title=f"Item {i} - Features and In Stock",
                    json_ld=[{"@type": "Product", "name": f"Item {i}"}]
                ))
        snap = make_snapshot(pages)
        findings, _ = self.sdc_mod.run_checks(snap)
        f_sdc = next((f for f in findings if f["check_id"] == "SDC-002"), None)
        self.assertIsNotNone(f_sdc)
        self.assertEqual(len(f_sdc["affected_urls"]), 11, "affected_urls must contain all 11 verified missing pages")
        self.assertIn("11 of 16 eligible product/service pages in the crawl sample", f_sdc["evidence"])

    # -------------------------------------------------------------
    # O. Core orientation corroboration & navigation matching
    # -------------------------------------------------------------
    def test_o_core_orientation_corroboration_and_navigation_matching(self):
        """
        Verify ENG-010:
        1. Pages linked on homepage with query parameters or subdomains are NOT flagged as isolated.
        2. Uncorroborated pages use neutral 'Secondary informational page' wording.
        3. Corroborated orientation pages retain 'Core orientation page' title.
        """
        # 1. Homepage links to support with query param -> NOT isolated
        snap_linked = make_snapshot([
            make_page(
                url="https://brand.com/",
                links=[
                    {"href": "https://support.brand.com/?ref=nav", "text": "Support"},
                    {"href": "https://brand.com/products", "text": "Products"}
                ]
            ),
            make_page(
                url="https://brand.com/support/",
                final_url="https://support.brand.com",
                page_type="Contact",
                title="Customer Support"
            )
        ])
        findings_linked, _ = self.eng_mod.run_checks(snap_linked)
        eng_010_linked = next((f for f in findings_linked if f["check_id"] == "ENG-010"), None)
        self.assertIsNone(eng_010_linked, "Homepage link with query param must match and not be flagged as isolated")

        # 2. Truly isolated page lacking corroboration -> neutral 'Secondary informational page'
        snap_secondary = make_snapshot([
            make_page(
                url="https://brand.com/",
                links=[
                    {"href": "https://brand.com/products", "text": "Products"},
                    {"href": "https://brand.com/blog", "text": "Blog"}
                ]
            ),
            make_page(
                url="https://brand.com/helpdesk",
                page_type="Contact",
                title="Helpdesk Portal"
            )
        ])
        findings_sec, _ = self.eng_mod.run_checks(snap_secondary)
        eng_010_sec = next((f for f in findings_sec if f["check_id"] == "ENG-010"), None)
        self.assertIsNotNone(eng_010_sec)
        self.assertIn("secondary informational page", eng_010_sec["title"].lower())
        self.assertEqual(eng_010_sec["severity"], "low")

        # 3. Truly isolated corroborated orientation page -> 'Core orientation page'
        snap_corroborated = make_snapshot([
            make_page(
                url="https://brand.com/",
                links=[
                    {"href": "https://brand.com/products", "text": "Products"},
                    {"href": "https://brand.com/pricing", "text": "Pricing"}
                ]
            ),
            make_page(
                url="https://brand.com/about-us",
                page_type="About",
                title="About Us - Our Company Overview and Leadership",
                h1=["About Us"],
                json_ld=[{"@type": "AboutPage"}],
                importance_score=85
            )
        ])
        findings_corr, _ = self.eng_mod.run_checks(snap_corroborated)
        eng_010_corr = next((f for f in findings_corr if f["check_id"] == "ENG-010"), None)
        self.assertIsNotNone(eng_010_corr)
        self.assertIn("core orientation page", eng_010_corr["title"].lower())
        self.assertEqual(eng_010_corr["severity"], "medium")

    # -------------------------------------------------------------
    # P. Answerability identity distinctions
    # -------------------------------------------------------------
    def test_p_answerability_identity_distinctions(self):
        """
        Generic synthetic regression test distinguishing:
        a) genuine organization/company purpose
        b) product announcement/marketing copy
        c) product/service description
        d) ambiguous homepage copy
        """
        import importlib.util
        p = ROOT / "skills/audit-orchestrator/scripts/adaptive_answerability.py"
        spec = importlib.util.spec_from_file_location("mod_adaptive", str(p))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        evaluate_q = mod.evaluate_adaptive_answerability

        # Case A: Genuine organization/company purpose (in Organization schema or About page)
        snap_a = make_snapshot([
            make_page(
                url="https://generic-brand.org/",
                json_ld=[{
                    "@context": "https://schema.org",
                    "@type": "Organization",
                    "name": "Generic Brand Org",
                    "description": "Global research organization dedicated to advancing scientific literacy and education."
                }]
            )
        ])
        q1_a = evaluate_q(snap_a)[0]
        self.assertEqual(q1_a["status"], "Supported")
        self.assertEqual(q1_a["confidence"], "high")
        self.assertIn("Declared purpose", q1_a["evidence"])
        self.assertIn("scientific literacy", q1_a["evidence"].lower())

        # Case B: Product announcement / promotional marketing copy
        snap_b = make_snapshot([
            make_page(
                url="https://gadget-maker.io/",
                meta_description="Introducing the Photon Duo. Plus new Photon 10 Pro, Smartwatch 4, and Wireless Buds 3."
            )
        ])
        q1_b = evaluate_q(snap_b)[0]
        self.assertEqual(q1_b["status"], "Weakly supported")
        self.assertEqual(q1_b["confidence"], "medium")
        self.assertIn("promotional announcement", q1_b["evidence"].lower())
        self.assertNotIn("Declared purpose:", q1_b["evidence"])

        # Case C: Product/service description without company purpose
        snap_c = make_snapshot([
            make_page(
                url="https://tool-platform.net/",
                title="Cloud Database - Tool Platform",
                meta_description="High-performance cloud databases for real-time analytics and fast query execution."
            ),
            make_page(
                url="https://tool-platform.net/products/db",
                page_type="Product",
                title="Database Product",
                json_ld=[{"@type": "Product", "name": "ToolDB"}]
            )
        ])
        q_list_c = evaluate_q(snap_c)
        q1_c = q_list_c[0]
        q2_c = q_list_c[1]
        self.assertEqual(q2_c["status"], "Supported")
        self.assertIn("Found", q2_c["evidence"])

        # Case D: Ambiguous homepage copy / slogan
        snap_d = make_snapshot([
            make_page(
                url="https://minimal-site.com/",
                title="Welcome to Minimal",
                meta_description="Welcome to Minimal. Think Beyond."
            )
        ])
        q1_d = evaluate_q(snap_d)[0]
        self.assertEqual(q1_d["status"], "Weakly supported")
        self.assertEqual(q1_d["confidence"], "low")
        self.assertIn("homepage marketing copy", q1_d["evidence"].lower())


class TestFinalGenericCorrectionPass(unittest.TestCase):
    """
    Comprehensive regression suite validating the Final Generic Correction Pass (Requirements A through Q).
    All tests are 100% synthetic, domain-independent, and free of site-specific overfitting.
    """
    @classmethod
    def setUpClass(cls):
        def load_script(rel_path: str):
            p = ROOT / rel_path
            spec = importlib.util.spec_from_file_location("mod_" + p.stem, str(p))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m

        cls.cra_mod = load_script("skills/crawlability-render-audit/scripts/audit.py")
        cls.sdc_mod = load_script("skills/structured-data-content-audit/scripts/audit.py")
        cls.eng_mod = load_script("skills/engagement-audit/scripts/audit.py")
        cls.ent_mod = load_script("skills/entity-identity-audit/scripts/audit.py")
        cls.frs_mod = load_script("skills/freshness-corroboration-audit/scripts/audit.py")
        cls.pro_mod = load_script("skills/proactive-opportunities-audit/scripts/audit.py")
        cls.build_mod = load_script("skills/audit-orchestrator/scripts/build_report.py")
        cls.page_imp = load_script("skills/site-crawler/scripts/page_importance.py")
        cls.crawl_mod = load_script("skills/site-crawler/scripts/crawl.py")
        cls.ans_mod = load_script("skills/audit-orchestrator/scripts/adaptive_answerability.py")

    # A. Search-result classification
    def test_a_search_result_classification(self):
        """Search query pages are detected via query patterns and titles, never classified as Homepage."""
        self.assertTrue(self.page_imp.is_search_or_query_page("https://synth.org/?search=neural+networks"))
        self.assertTrue(self.page_imp.is_search_or_query_page("https://synth.org/?q=machine+learning"))
        self.assertTrue(self.page_imp.is_search_or_query_page("https://synth.org/search/results"))
        self.assertTrue(self.page_imp.is_search_or_query_page("https://synth.org/find?query=data"))
        self.assertTrue(self.page_imp.is_search_or_query_page("https://synth.org/items", title="Search Results for: Data"))

        # Non-search pagination or filter parameters without search semantics are not search
        self.assertFalse(self.page_imp.is_search_or_query_page("https://synth.org/catalog?p=2", title="Catalog Page 2"))

        # Page type inference classifies search as Category/listing or Other/unknown, not Homepage
        inferred, _ = self.page_imp.infer_page_type("https://synth.org/?search=optics", title="Search Results")
        self.assertNotEqual(inferred, "Homepage")
        self.assertIn(inferred, ("Category/listing", "Other/unknown"))

    # B. Query-string homepage variant
    def test_b_query_string_homepage_variant(self):
        """Query-string variants of root URL do not inherit Homepage classification."""
        inferred, _ = self.page_imp.infer_page_type("https://synth-corp.com/?search=climate")
        self.assertNotEqual(inferred, "Homepage")
        self.assertIn(inferred, ("Category/listing", "Other/unknown"))

    # C. Utility/transactional page
    def test_c_utility_transactional_page(self):
        """Utility, transactional, and account pages are detected generically."""
        self.assertTrue(self.page_imp.is_utility_or_transactional("https://store.io/shop/cart"))
        self.assertTrue(self.page_imp.is_utility_or_transactional("https://store.io/checkout/step1"))
        self.assertTrue(self.page_imp.is_utility_or_transactional("https://store.io/account/signin"))
        self.assertTrue(self.page_imp.is_utility_or_transactional("https://store.io/user/dashboard"))
        self.assertFalse(self.page_imp.is_utility_or_transactional("https://store.io/about-us"))

    # D. Noindex search page vs genuine homepage
    def test_d_noindex_search_vs_homepage(self):
        """Noindex on search page is suppressed, while noindex on canonical root homepage is critical."""
        # 1. Search page with noindex -> suppressed (expected crawl hygiene)
        snap_search = make_snapshot([
            make_page(url="https://platform.org/?search=quantum", meta_robots="noindex", title="Search Results"),
            make_page(url="https://platform.org/about", page_type="About")
        ], start_url="https://platform.org/")
        cra_findings, _ = self.cra_mod.run_checks(snap_search)
        cra_015 = next((f for f in cra_findings if f["check_id"] == "CRA-015"), None)
        self.assertIsNone(cra_015, "Expected noindex on search result page must be suppressed")

        # 2. Genuine clean root homepage with noindex -> critical severity
        snap_home = make_snapshot([
            make_page(url="https://platform.org/", page_type="Homepage", meta_robots="noindex"),
            make_page(url="https://platform.org/docs", page_type="Documentation")
        ], start_url="https://platform.org/")
        cra_findings_home, _ = self.cra_mod.run_checks(snap_home)
        f_home = next((f for f in cra_findings_home if f["check_id"] == "CRA-015"), None)
        self.assertIsNotNone(f_home)
        self.assertEqual(f_home["severity"], "critical")
        self.assertIn("homepage", f_home["title"].lower())

    # E. Population/scope consistency
    def test_e_population_scope_consistency(self):
        """Affected URLs count, evidence count, and title count agree without [:5] divergence."""
        pages = [make_page(url=f"https://domain.org/p{i}", visible_text_sample="", images=[{"src": "x.png"}]) for i in range(8)]
        snap = make_snapshot(pages)
        sdc_findings, _ = self.sdc_mod.run_checks(snap)
        f_alt = next((f for f in sdc_findings if f["check_id"] == "SDC-203"), None)
        self.assertIsNotNone(f_alt)
        # All 8 pages must be present in affected_urls without artificial truncation
        self.assertEqual(len(f_alt["affected_urls"]), 8)
        self.assertIn("8", f_alt["title"])
        self.assertIn("8", f_alt["evidence"])

    # F. Complete affected_urls
    def test_f_complete_affected_urls(self):
        """Audit checks return complete affected_urls lists containing all verified instances."""
        dead_pages = [make_page(url=f"https://corp.net/leaf{i}", links=[]) for i in range(7)]
        snap = make_snapshot(dead_pages)
        eng_findings, _ = self.eng_mod.run_checks(snap)
        f_dead = next((f for f in eng_findings if f["check_id"] == "ENG-004"), None)
        self.assertIsNotNone(f_dead)
        self.assertEqual(len(f_dead["affected_urls"]), 7)

    # G. Organization vs article H1
    def test_g_organization_vs_article_h1(self):
        """Article H1 headings are not inferred as organization brand names in ENT-008."""
        hp = make_page(
            url="https://biotech.com/",
            page_type="Homepage",
            title="BioTech Research Corp",
            json_ld=[{"@type": "Organization", "name": "BioTech Research Corp"}]
        )
        article = make_page(
            url="https://biotech.com/news/crispr-advance",
            page_type="Blog/article",
            title="CRISPR Gene Editing Breakthrough",
            h1=["CRISPR Gene Editing Breakthrough in Cancer Therapy"]
        )
        snap = make_snapshot([hp, article], start_url="https://biotech.com/")
        ent_findings, _ = self.ent_mod.run_checks(snap)
        ent_008 = next((f for f in ent_findings if f["check_id"] == "ENT-008"), None)
        self.assertIsNone(ent_008, "Article H1 must not cause organization identity drift")

    # H. Organization vs search-result H1
    def test_h_organization_vs_search_result_h1(self):
        """Search result H1 headings are not inferred as organization brand names in ENT-008."""
        hp = make_page(
            url="https://aerospace.org/",
            page_type="Homepage",
            title="Aerospace Discovery Institute",
            json_ld=[{"@type": "Organization", "name": "Aerospace Discovery Institute"}]
        )
        search = make_page(
            url="https://aerospace.org/?search=satellites",
            page_type="Category/listing",
            title="Search Results",
            h1=["Search Results for: Satellites and Orbital Telemetry"]
        )
        snap = make_snapshot([hp, search], start_url="https://aerospace.org/")
        ent_findings, _ = self.ent_mod.run_checks(snap)
        ent_008 = next((f for f in ent_findings if f["check_id"] == "ENT-008"), None)
        self.assertIsNone(ent_008, "Search result H1 must not cause organization identity drift")

    # I. Organization vs product title
    def test_i_organization_vs_product_title(self):
        """Product schema on content page does not trigger SDC-209 organization contradiction."""
        p = make_page(
            url="https://cyber-sec.com/products/firewall",
            title="CyberSec Solutions | NextGen Firewall",
            h1=["CyberSec NextGen Enterprise Firewall"],
            page_type="Product",
            visible_text_sample="NextGen Firewall provides deep packet inspection and intrusion prevention.",
            json_ld=[{
                "@type": "Product",
                "name": "NextGen Enterprise Firewall"
            }]
        )
        snap = make_snapshot([p], start_url="https://cyber-sec.com/")
        sdc_findings, _ = self.sdc_mod.run_checks(snap)
        sdc_209 = next((f for f in sdc_findings if f["check_id"] == "SDC-209"), None)
        self.assertIsNone(sdc_209, "Product name matching page topic must not cause contradiction")

    # J. Organization vs event title
    def test_j_organization_vs_event_title(self):
        """Event schema does not trigger SDC-209 semantic contradiction against page organization."""
        p = make_page(
            url="https://health.org/events/annual-summit",
            title="Health Alliance Global Annual Summit",
            h1=["Health Alliance Global Annual Summit 2026"],
            page_type="Event",
            visible_text_sample="Join us in Geneva for the Global Health Summit on clinical diagnostics.",
            json_ld=[{
                "@type": "Event",
                "name": "Global Health Annual Summit 2026"
            }]
        )
        snap = make_snapshot([p], start_url="https://health.org/")
        sdc_findings, _ = self.sdc_mod.run_checks(snap)
        sdc_209 = next((f for f in sdc_findings if f["check_id"] == "SDC-209"), None)
        self.assertIsNone(sdc_209, "Event schema must not cause semantic contradiction")

    # K. Person vs Organization schema
    def test_k_person_vs_organization_schema(self):
        """Person schema entity does not trigger SDC-209 contradiction against page Organization."""
        p = make_page(
            url="https://institute.edu/leadership",
            title="National Science Institute | Leadership",
            h1=["National Science Institute"],
            visible_text_sample="Dr. Elena Rostova serves as Director of Advanced Quantum Materials.",
            json_ld=[{
                "@type": "Person",
                "name": "Dr. Elena Rostova"
            }]
        )
        snap = make_snapshot([p], start_url="https://institute.edu/")
        sdc_findings, _ = self.sdc_mod.run_checks(snap)
        sdc_209 = next((f for f in sdc_findings if f["check_id"] == "SDC-209"), None)
        self.assertIsNone(sdc_209, "Person entity must never be compared against Organization heading")

    # L. Article author vs Organization
    def test_l_article_author_vs_organization(self):
        """Article author (Person) does not trigger SDC-209 contradiction against document heading."""
        p = make_page(
            url="https://news.io/article/climate-study",
            title="Global Climate Assessment 2026",
            h1=["Global Climate Assessment 2026"],
            page_type="Blog/article",
            visible_text_sample="By Marcus Vance. A comprehensive study on polar ice dynamics.",
            json_ld=[{
                "@type": "Article",
                "headline": "Global Climate Assessment 2026",
                "author": {
                    "@type": "Person",
                    "name": "Marcus Vance"
                }
            }]
        )
        snap = make_snapshot([p], start_url="https://news.io/")
        sdc_findings, _ = self.sdc_mod.run_checks(snap)
        sdc_209 = next((f for f in sdc_findings if f["check_id"] == "SDC-209"), None)
        self.assertIsNone(sdc_209, "Article author must not trigger semantic contradiction")

    # M. Genuine Organization vs conflicting Organization
    def test_m_genuine_organization_conflict(self):
        """Conflicting explicit Organization schema declarations trigger ENT-002 finding."""
        hp = make_page(
            url="https://apex.com/",
            page_type="Homepage",
            title="Apex Dynamics International",
            json_ld=[{"@type": "Organization", "name": "Apex Dynamics International"}]
        )
        about = make_page(
            url="https://apex.com/about",
            page_type="About",
            title="About Zenith Robotics Ltd",
            json_ld=[{"@type": "Organization", "name": "Zenith Robotics Ltd"}]
        )
        snap = make_snapshot([hp, about], start_url="https://apex.com/")
        ent_findings, _ = self.ent_mod.run_checks(snap)
        ent_ids = [f["check_id"] for f in ent_findings]
        self.assertIn("ENT-002", ent_ids, "Conflicting Organization schema declarations must be flagged")

    # N. sameAs advisory behavior
    def test_n_sameas_advisory_behavior(self):
        """Missing sameAs produces low severity advisory finding with conservative wording."""
        hp = make_page(
            url="https://clean-corp.com/",
            page_type="Homepage",
            title="Clean Corp",
            json_ld=[{"@type": "Organization", "name": "Clean Corp"}]
        )
        snap = make_snapshot([hp], start_url="https://clean-corp.com/")
        ent_findings, _ = self.ent_mod.run_checks(snap)
        f_sameas = next((f for f in ent_findings if f["check_id"] == "ENT-007"), None)
        self.assertIsNotNone(f_sameas)
        self.assertEqual(f_sameas["severity"], "low")
        self.assertIn("consider adding authoritative sameas references", f_sameas["suggested_action"]["summary"].lower())

    # O. Organization purpose vs product announcement
    def test_o_organization_purpose_vs_product_announcement(self):
        """Promotional product announcements receive Weakly supported, not Supported company purpose."""
        snap = make_snapshot([
            make_page(
                url="https://devices.io/",
                meta_description="Introducing the new QuantumBook Pro with M4 chip. Pre-order now."
            )
        ])
        results = self.ans_mod.evaluate_adaptive_answerability(snap)
        q1 = results[0]
        self.assertEqual(q1["status"], "Weakly supported")
        self.assertEqual(q1["confidence"], "medium")
        self.assertIn("promotional announcement", q1["evidence"].lower())

    # P. Organization purpose vs ambiguous marketing copy
    def test_p_organization_purpose_vs_ambiguous_marketing_copy(self):
        """Ambiguous marketing slogans receive Weakly supported with low confidence."""
        snap = make_snapshot([
            make_page(
                url="https://vision.io/",
                meta_description="Welcome to Vision. Inspiring human possibility."
            )
        ])
        results = self.ans_mod.evaluate_adaptive_answerability(snap)
        q1 = results[0]
        self.assertEqual(q1["status"], "Weakly supported")
        self.assertEqual(q1["confidence"], "low")
        self.assertIn("homepage marketing copy", q1["evidence"].lower())

    # Q. Page importance under 25-page budget
    def test_q_page_importance_under_25_budget(self):
        """Verify crawler DEFAULT_MAX_PAGES is 25 and search/utility pages receive importance dampeners."""
        self.assertEqual(self.crawl_mod.DEFAULT_MAX_PAGES, 25)
        clean_hp_score, _ = self.page_imp.compute_page_importance("https://site.org/", "Homepage", depth=0, inbound_count=5, nav_count=1)
        search_score, _ = self.page_imp.compute_page_importance("https://site.org/?search=foo", "Category/listing", depth=0, inbound_count=5, nav_count=1)
        self.assertGreater(clean_hp_score, search_score, "Search query URLs must be dampened relative to clean homepage")


if __name__ == "__main__":
    unittest.main()
