#!/usr/bin/env python3
"""
test_evidence_and_recommendations.py — Phase 10C Validation Suite

Tests:
  1. Evidence contains the affected URL.
  2. Evidence describes an actual observed signal.
  3. No invented evidence is produced.
  4. Scope uses the correct crawled-page denominator.
  5. Partial crawl is explicitly identified.
  6. Partial crawl does not produce site-wide claims.
  7. Why AI Cares uses conservative language.
  8. No search-engine ranking guarantees exist.
  9. No model-specific citation guarantees exist.
  10. Recommendation contains an actionable mechanism.
  11. Recommendation is tied to the finding.
  12. Expected benefit is meaningful and non-guaranteed.
  13. Priority remains deterministic.
  14. Effort is one of low/medium/high.
  15. No recommendation-confidence field exists.
  16. Findings and proactive opportunities remain distinct.
  17. Existing deduplication still works.
  18. Coverage information appears in the final report.
  19. Uncrawled pages are not treated as verified clean.
  20. Phase 10B answerability remains coverage-aware.
  21. Existing finding schema remains valid.
  22. Existing evidence strings remain backward compatible.
"""

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "audit-orchestrator" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from evidence_enricher import (
    enrich_finding,
    enrich_all_findings,
    estimate_effort,
    compute_quantified_scope,
    get_why_ai_cares,
    get_mechanism,
    get_expected_benefit
)
from normalize_findings import normalize_finding, normalize_all
from deduplicate_findings import deduplicate
from score import compute_summary, compute_top_priorities, evaluate_agent_answerability
import build_report as build_mod
from test_audit import make_page, make_snapshot, validate_finding, validate_report


class TestEvidenceAndRecommendations(unittest.TestCase):
    """Phase 10C Test Suite covering evidence, scope, Why AI Cares, recommendations, and coverage."""

    def setUp(self):
        self.sample_finding = {
            "id": "F-001",
            "check_id": "SDC-005",
            "title": "Homepage has no H1 heading",
            "category": "discoverability",
            "severity": "high",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["heading-structure"],
            "affected_urls": ["https://example.com/"],
            "evidence": "Homepage (https://example.com/) has h1: []. No primary topic signal for crawlers.",
            "suggested_action": {
                "summary": "Add a single, descriptive H1 to the homepage.",
                "priority": "high",
                "effort": "low"
            }
        }

    # 1. Evidence contains the affected URL
    def test_01_evidence_contains_affected_url(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        self.assertIn("https://example.com/", enriched["evidence"])
        self.assertEqual(enriched["evidence_details"]["url"], "https://example.com/")

    # 2. Evidence describes an actual observed signal
    def test_02_evidence_describes_observed_signal(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        signal = enriched["evidence_details"]["evidence"]
        self.assertTrue(len(signal) > 5)
        self.assertIn("h1", signal.lower())

    # 3. No invented evidence is produced
    def test_03_no_invented_evidence_produced(self):
        minimal_finding = {
            "id": "F-002",
            "check_id": "CUSTOM-999",
            "title": "Unspecified custom issue",
            "category": "discoverability",
            "severity": "low",
            "confidence": "low",
            "source_skill": "custom-skill",
            "tags": [],
            "affected_urls": ["https://example.com/custom"],
            "evidence": "Observed custom pattern.",
            "suggested_action": {"summary": "Investigate custom pattern."}
        }
        enriched = enrich_finding(minimal_finding)
        # Verify it doesn't fabricate JSON-LD or pricing claims
        self.assertNotIn("Offer", enriched["evidence_details"]["evidence"])
        self.assertNotIn("$", enriched["evidence_details"]["evidence"])
        self.assertEqual(enriched["evidence_details"]["evidence"], "Observed custom pattern.")

    # 4. Scope uses the correct crawled-page denominator
    def test_04_scope_uses_correct_crawled_page_denominator(self):
        pages = [make_page(url=f"https://example.com/page{i}") for i in range(12)]
        snap = make_snapshot(pages)
        snap["crawl_meta"]["pages_crawled"] = 12
        snap["crawl_meta"]["pages_discovered"] = 12

        finding = dict(self.sample_finding)
        finding["affected_urls"] = ["https://example.com/page0", "https://example.com/page1", "https://example.com/page2"]
        enriched = enrich_finding(finding, snapshot=snap)

        self.assertIn("3 of 12 crawled pages", enriched["evidence_details"]["scope"])
        self.assertIn("3 of 12 crawled pages", enriched["evidence"])

    # 5. Partial crawl is explicitly identified
    def test_05_partial_crawl_explicitly_identified(self):
        pages = [make_page(url=f"https://example.com/page{i}") for i in range(5)]
        snap = make_snapshot(pages)
        snap["crawl_meta"]["pages_crawled"] = 5
        snap["crawl_meta"]["pages_discovered"] = 25
        snap["crawl_meta"]["pages_skipped"] = 20

        finding = dict(self.sample_finding)
        finding["affected_urls"] = ["https://example.com/page0"]
        enriched = enrich_finding(finding, snapshot=snap)

        self.assertIn("partial crawl sample", enriched["evidence_details"]["scope"])
        self.assertIn("1 of 5 crawled pages", enriched["evidence_details"]["scope"])

    # 6. Partial crawl does not produce site-wide claims
    def test_06_partial_crawl_no_sitewide_claims(self):
        snap = make_snapshot([make_page(url="https://example.com/")])
        snap["crawl_meta"]["pages_crawled"] = 1
        snap["crawl_meta"]["pages_discovered"] = 100

        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding, snapshot=snap)

        scope = enriched["evidence_details"]["scope"]
        self.assertNotIn("1% of the website", scope)
        self.assertNotIn("site-wide", scope.lower().replace("broader site-wide scope was not established", ""))
        self.assertIn("broader site-wide scope was not established", scope)

    # 7. Why AI Cares uses conservative language
    def test_07_why_ai_cares_conservative_language(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        why = enriched["evidence_details"]["why_it_matters"]
        self.assertTrue(
            any(phrase in why.lower() for phrase in [
                "may", "can reduce", "harder for", "difficult", "limiting"
            ])
        )

    # 8. No search-engine ranking guarantees exist
    def test_08_no_search_engine_ranking_guarantees(self):
        all_tags = [
            "crawlability", "robots-txt", "noindex", "redirect", "http-error",
            "canonical", "js-render", "thin-content", "schema-org", "json-ld",
            "heading-structure", "entity-identity", "freshness", "stale-date"
        ]
        prohibited = ["rank lower", "rank higher", "rank #1", "penalized by google", "seo penalty", "ranking guarantee"]
        for tag in all_tags:
            f = dict(self.sample_finding)
            f["tags"] = [tag]
            enriched = enrich_finding(f)
            text_to_check = (
                enriched["evidence"] + " " +
                enriched["evidence_details"]["why_it_matters"] + " " +
                str(enriched["suggested_action"])
            ).lower()
            for p in prohibited:
                self.assertNotIn(p, text_to_check, f"Prohibited ranking claim '{p}' found for tag '{tag}'")

    # 9. No model-specific citation guarantees exist
    def test_09_no_model_specific_citation_guarantees(self):
        prohibited = ["chatgpt will ignore", "claude will not cite", "guarantees ai citation", "google will never"]
        for tag in ["schema-org", "crawlability", "freshness"]:
            f = dict(self.sample_finding)
            f["tags"] = [tag]
            enriched = enrich_finding(f)
            text_to_check = (
                enriched["evidence"] + " " +
                enriched["evidence_details"]["why_it_matters"] + " " +
                str(enriched["suggested_action"])
            ).lower()
            for p in prohibited:
                self.assertNotIn(p, text_to_check, f"Prohibited citation claim '{p}' found")

    # 10. Recommendation contains an actionable mechanism
    def test_10_recommendation_contains_actionable_mechanism(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        mechanism = enriched["suggested_action"].get("mechanism")
        self.assertIsNotNone(mechanism)
        self.assertTrue(len(mechanism) > 15)

    # 11. Recommendation is tied to the finding
    def test_11_recommendation_tied_to_finding(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        action = enriched["suggested_action"]
        self.assertIn("h1", action["problem"].lower())
        self.assertIn("heading", action["mechanism"].lower())

    # 12. Expected benefit is meaningful and non-guaranteed
    def test_12_expected_benefit_meaningful_and_non_guaranteed(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        benefit = enriched["suggested_action"].get("expected_benefit")
        self.assertIsNotNone(benefit)
        self.assertTrue(len(benefit) > 15)
        self.assertNotIn("guarantee", benefit.lower())

    # 13. Priority remains deterministic
    def test_13_priority_remains_deterministic(self):
        findings = [
            {
                "id": "F-001",
                "title": "Low priority",
                "severity": "low",
                "confidence": "high",
                "affected_urls": ["https://example.com/p1"],
                "suggested_action": {"summary": "Fix low"}
            },
            {
                "id": "F-002",
                "title": "Critical priority",
                "severity": "critical",
                "confidence": "high",
                "affected_urls": ["https://example.com/p2"],
                "suggested_action": {"summary": "Fix crit"}
            }
        ]
        p1 = compute_top_priorities(findings)
        p2 = compute_top_priorities(findings)
        self.assertEqual(p1[0]["id"], "F-002")
        self.assertEqual(p1[1]["id"], "F-001")
        self.assertEqual(p1, p2)

    # 14. Effort is one of low/medium/high
    def test_14_effort_is_valid_enum(self):
        f_meta = dict(self.sample_finding)
        f_meta["tags"] = ["page-title"]
        self.assertEqual(estimate_effort(f_meta), "low")

        f_template = dict(self.sample_finding)
        f_template["tags"] = ["internal-linking"]
        self.assertEqual(estimate_effort(f_template), "medium")

        f_arch = dict(self.sample_finding)
        f_arch["tags"] = ["js-render"]
        self.assertEqual(estimate_effort(f_arch), "high")

    # 15. No recommendation-confidence field exists
    def test_15_no_recommendation_confidence_field(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        self.assertNotIn("recommendation_confidence", enriched)
        self.assertNotIn("recommendation_confidence", enriched["suggested_action"])

        priorities = compute_top_priorities([enriched])
        self.assertNotIn("recommendation_confidence", priorities[0])

    # 16. Findings and proactive opportunities remain distinct
    def test_16_findings_and_proactive_opportunities_distinct(self):
        raw_output = [
            {
                "skill": "structured-data-content-audit",
                "findings": [dict(self.sample_finding, check_id="SDC-005")],
                "strengths": [{"title": "Clean robots.txt", "category": "discoverability"}]
            }
        ]
        norm_findings, strengths = normalize_all(raw_output)
        deduped = deduplicate(norm_findings)

        self.assertTrue(all(f["id"].startswith("F-") for f in deduped))
        proactive_rec = {"id": "P-001", "title": "Add FAQ schema", "category": "discoverability"}
        self.assertTrue(proactive_rec["id"].startswith("P-"))
        self.assertNotEqual(deduped[0]["id"][:2], proactive_rec["id"][:2])

    # 17. Existing deduplication still works
    def test_17_existing_deduplication_still_works(self):
        f1 = {
            "id": "F-001",
            "check_id": "SDC-101",
            "title": "Missing title on About page",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["page-title", "about-page"],
            "affected_urls": ["https://example.com/about"],
            "evidence": "No title found on https://example.com/about.",
            "suggested_action": {"summary": "Add title"}
        }
        f2 = {
            "id": "F-002",
            "check_id": "ENT-101",
            "title": "Missing title on About page for identity",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "entity-identity-audit",
            "tags": ["page-title", "about-page"],
            "affected_urls": ["https://example.com/about"],
            "evidence": "About page has no title tag.",
            "suggested_action": {"summary": "Add title"}
        }
        norm = [enrich_finding(f1), enrich_finding(f2)]
        deduped = deduplicate(norm)
        self.assertEqual(len(deduped), 1)
        self.assertIn("F-001", deduped[0]["id"])

    # 18. Coverage information appears in the final report
    def test_18_coverage_information_in_final_report(self):
        pages = [
            make_page(url="https://example.com/", page_type="Homepage", outlinks=["https://example.com/pricing"]),
            make_page(url="https://example.com/about", page_type="About")
        ]
        snap = make_snapshot(pages)
        snap["crawl_meta"]["pages_crawled"] = 2
        snap["crawl_meta"]["pages_discovered"] = 10
        snap["crawl_meta"]["pages_skipped"] = 8

        report_data = {
            "site": "example.com",
            "audited_at": "2026-09-09T20:00:00Z",
            "run_info": {
                "max_pages": 25,
                "crawl_coverage": {
                    "pages_discovered": 10,
                    "pages_crawled": 2,
                    "pages_skipped": 8,
                    "failed_pages": [],
                    "crawl_duration_seconds": 1.5,
                    "max_page_budget": 25,
                    "coverage_level": "partial",
                    "sampled_page_types": ["About", "Homepage"],
                    "unsampled_page_types": ["Pricing"],
                    "coverage_notes": ["Partial crawl sample."]
                }
            },
            "summary": {"ai_readiness_score": 90, "total_findings": 0, "critical": 0, "high": 0, "medium": 0, "low": 0, "by_category": {}},
            "agent_journey_scores": {"overall_journey_score": 90},
            "agent_answerability": [],
            "top_priorities": [],
            "findings": [],
            "proactive_recommendations": [],
            "strengths": [],
            "methodology_and_limitations": build_mod.METHODOLOGY_AND_LIMITATIONS
        }

        cov = report_data["run_info"]["crawl_coverage"]
        for required_k in ["pages_discovered", "pages_crawled", "pages_skipped", "failed_pages", "crawl_duration_seconds", "coverage_level"]:
            self.assertIn(required_k, cov)

        md = build_mod.generate_markdown_report(report_data)
        self.assertIn("## Crawl Coverage Summary", md)
        self.assertIn("Partial", md)
        self.assertIn("Pricing", md)

    # 19. Uncrawled pages are not treated as verified clean
    def test_19_uncrawled_pages_not_treated_as_clean(self):
        limits = build_mod.METHODOLOGY_AND_LIMITATIONS.get("limitations", [])
        self.assertTrue(
            any("uncrawled pages" in l.lower() or "absence of defect evidence" in l.lower() for l in limits)
        )

    # 20. Phase 10B answerability remains coverage-aware
    def test_20_adaptive_answerability_coverage_aware(self):
        snap = make_snapshot([
            make_page(url="https://partial-brand.com/", page_type="Homepage", title="Brand Home")
        ])
        snap["crawl_meta"]["pages_crawled"] = 1
        snap["crawl_meta"]["pages_discovered"] = 15
        snap["crawl_meta"]["pages_skipped"] = 14

        ans = evaluate_agent_answerability(snap)
        q_cost = next((q for q in ans if q["question"] == "What does the product cost?"), None)
        self.assertIsNotNone(q_cost)
        self.assertEqual(q_cost["status"], "Not found")
        self.assertIn("unobserved pages may contain additional information", q_cost["evidence"])

    # 21. Existing finding schema remains valid
    def test_21_existing_finding_schema_remains_valid(self):
        finding = dict(self.sample_finding)
        enriched = enrich_finding(finding)
        errors = validate_finding(enriched)
        self.assertEqual(errors, [], f"Enriched finding failed validation: {errors}")

    # 22. Existing evidence strings remain backward compatible
    def test_22_existing_evidence_strings_backward_compatible(self):
        keywords = ["knowledge-hub", "missing 'name'", "HTTP 404", "Acme Cyber Cloud"]
        for kw in keywords:
            f = {
                "id": "F-010",
                "check_id": "TEST-010",
                "title": f"Finding containing {kw}",
                "category": "discoverability",
                "severity": "medium",
                "confidence": "high",
                "source_skill": "test-skill",
                "tags": ["crawlability"],
                "affected_urls": ["https://example.com/test"],
                "evidence": f"Specific problem with {kw} detected on page.",
                "suggested_action": {"summary": "Fix issue"}
            }
            enriched = enrich_finding(f)
            self.assertIn(kw, enriched["evidence"], f"Keyword '{kw}' missing from enriched evidence string!")

    # 23. Recommendations are strictly advisory and recommendation-only
    def test_23_recommendations_are_strictly_advisory(self):
        imperatives = [
            ("Add unique title tags", "Consider adding"),
            ("Standardise organisation name", "Recommend standardising"),
            ("Maintain logical heading hierarchy", "Recommend maintaining"),
            ("Populate essential schema properties", "Consider providing"),
            ("Fix this by configuring robots.txt", "Consider addressing this by"),
            ("We fixed the heading issue", "Consider reviewing and improving"),
        ]
        for input_text, expected_prefix in imperatives:
            finding = dict(self.sample_finding)
            finding["suggested_action"] = {"summary": input_text}
            enriched = enrich_finding(finding)
            action = enriched["suggested_action"]
            self.assertTrue(
                action["summary"].startswith(expected_prefix) or action["summary"].startswith("Consider") or action["summary"].startswith("Recommend"),
                f"Expected advisory prefix for '{input_text}', got '{action['summary']}'"
            )
            self.assertNotIn("we fixed", action["summary"].lower())
            self.assertNotIn("issue has been fixed", action["summary"].lower())

    # 24. Schema recommendations are isolated to detected properties
    def test_24_schema_recommendations_isolated_to_detected_properties(self):
        finding = {
            "id": "F-004",
            "check_id": "SDC-208",
            "title": "Incomplete Schema.org entity declarations on 1 page(s)",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "structured-data-content-audit",
            "tags": ["json-ld", "schema-org", "structured-data"],
            "affected_urls": ["https://synthetic-domain.org/"],
            "evidence": "1 page(s) define Schema.org objects missing required properties: https://synthetic-domain.org/ (Organization missing 'name').",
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

    # 25. Tag priority isolates mechanisms from generic categories
    def test_25_tag_priority_isolates_mechanisms_from_generic_categories(self):
        f = {
            "id": "F-002",
            "check_id": "CRA-011",
            "title": "Missing title or meta description on 7/20 pages",
            "category": "discoverability",
            "severity": "medium",
            "confidence": "high",
            "source_skill": "crawlability-render-audit",
            "tags": ["page-title", "meta-description", "crawlability"],
            "affected_urls": ["https://example.com/p1"],
            "evidence": "7 of 20 pages lack title tags.",
            "suggested_action": {"summary": "Add unique title tags"}
        }
        enriched = enrich_finding(f)
        action = enriched["suggested_action"]
        # Mechanism should concern page-title/categorization, NOT HTTP blocking/crawler exclusions
        self.assertIn("title", action["mechanism"].lower())
        self.assertNotIn("http-level blocking", action["mechanism"].lower())
        self.assertNotIn("crawler exclusions", action["mechanism"].lower())

    # 26. Why AI Cares is strictly conservative across all tags
    def test_26_why_ai_cares_strictly_conservative(self):
        from evidence_enricher import WHY_AI_CARES_MAP
        prohibited_phrases = [
            "will be ignored", "will never", "guarantees", "rank #1", "definitely will",
            "penalized by google", "invisible to search engines"
        ]
        for tag, text in WHY_AI_CARES_MAP.items():
            for p in prohibited_phrases:
                self.assertNotIn(p, text.lower(), f"Prohibited phrase '{p}' found in Why AI Cares for '{tag}'")


if __name__ == "__main__":
    unittest.main()
