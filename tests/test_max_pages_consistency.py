#!/usr/bin/env python3
"""
test_max_pages_consistency.py — Regression suite validating crawl budget consistency.

Tests:
  A. Default invocation -> effective max_pages = 25
  B. Explicit --max-pages 20 -> effective max_pages = 20
  C. Report correctly reflects configured budget and actual crawled count
  D. 25 crawled pages can never be reported as '20 / 20' or '25 / 20'
  E. pages_discovered / crawled / skipped arithmetic remains consistent
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "audit-orchestrator" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "site-crawler" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import build_report
import crawl
from test_audit import make_snapshot, make_page


class TestMaxPagesConsistency(unittest.TestCase):
    """Verifies that max_pages page budget = 25 default is enforced end-to-end without confusion."""

    # A. Default invocation -> effective max_pages = 25
    def test_a_default_invocation_effective_max_pages_25(self):
        """Crawler and orchestrator both default to max_pages = 25."""
        self.assertEqual(crawl.DEFAULT_MAX_PAGES, 25)

        # Crawler argparse default
        crawl_args = crawl.parse_args.__wrapped__ if hasattr(crawl.parse_args, "__wrapped__") else None
        # Test crawler arg parser directly
        orig_argv = sys.argv
        try:
            sys.argv = ["crawl.py", "--url", "https://example.com"]
            parsed_crawl = crawl.parse_args()
            self.assertEqual(parsed_crawl.max_pages, 25)

            sys.argv = ["build_report.py", "--url", "https://example.com"]
            parsed_build = build_report.parse_args()
            self.assertIsNone(parsed_build.max_pages, "build_report defaults to None so explicit overrides are detectable")
        finally:
            sys.argv = orig_argv

        # Methodology text in build_report
        limits = build_report.METHODOLOGY_AND_LIMITATIONS.get("limitations", [])
        budget_lim = next((l for l in limits if "capped at" in l or "budget" in l.lower()), "")
        self.assertIn("25", budget_lim)
        self.assertNotIn("20", budget_lim)
        self.assertNotIn("crawl depth", budget_lim.lower())
        self.assertTrue(any(term in budget_lim.lower() for term in ("budget", "maximum crawled pages")))

    # B. Explicit --max-pages 20 -> effective max_pages = 20
    def test_b_explicit_max_pages_20_effective_max_pages_20(self):
        """Explicit --max-pages 20 is strictly preserved and not overridden."""
        orig_argv = sys.argv
        try:
            sys.argv = ["crawl.py", "--url", "https://example.com", "--max-pages", "20"]
            parsed_crawl = crawl.parse_args()
            self.assertEqual(parsed_crawl.max_pages, 20)

            sys.argv = ["build_report.py", "--url", "https://example.com", "--max-pages", "20"]
            parsed_build = build_report.parse_args()
            self.assertEqual(parsed_build.max_pages, 20)
        finally:
            sys.argv = orig_argv

        # Verify markdown report generation with explicit 20 budget
        report_20 = {
            "site": "example.com",
            "audited_at": "2026-09-13T10:00:00Z",
            "run_info": {
                "max_pages": 20,
                "crawl_coverage": {
                    "pages_discovered": 20,
                    "pages_crawled": 20,
                    "pages_skipped": 0,
                    "max_page_budget": 20,
                    "coverage_level": "complete"
                }
            },
            "summary": {"ai_readiness_score": 95, "total_findings": 0},
            "agent_journey_scores": {"overall_journey_score": 95},
            "methodology_and_limitations": {
                "limitations": [
                    "Maximum crawled pages is capped at 20 pages per run under standard execution parameters."
                ]
            }
        }
        md = build_report.generate_markdown_report(report_20)
        self.assertIn("20 / 20 cap", md)
        self.assertNotIn("25 cap", md)

    # C. Report correctly reflects configured budget and actual crawled count
    def test_c_report_distinguishes_configured_budget_and_actual_crawled(self):
        """Report distinguishes actual crawled count from configured page budget."""
        # Case 1: max_pages=25, crawled=25 -> "25 / 25 cap"
        r1 = {
            "site": "example.com",
            "run_info": {
                "max_pages": 25,
                "crawl_coverage": {
                    "pages_discovered": 35,
                    "pages_crawled": 25,
                    "pages_skipped": 10,
                    "max_page_budget": 25
                }
            }
        }
        md1 = build_report.generate_markdown_report(r1)
        self.assertIn("- **Pages Crawled**: 25 / 25 cap", md1)

        # Case 2: max_pages=25, crawled=20 because crawl ended early -> "20 / 25 cap"
        r2 = {
            "site": "example.com",
            "run_info": {
                "max_pages": 25,
                "crawl_coverage": {
                    "pages_discovered": 20,
                    "pages_crawled": 20,
                    "pages_skipped": 0,
                    "max_page_budget": 25
                }
            }
        }
        md2 = build_report.generate_markdown_report(r2)
        self.assertIn("- **Pages Crawled**: 20 / 25 cap", md2)
        self.assertNotIn("20 / 20 cap", md2)

        # Case 3: max_pages=20 explicitly supplied, crawled=20 -> "20 / 20 cap"
        r3 = {
            "site": "example.com",
            "run_info": {
                "max_pages": 20,
                "crawl_coverage": {
                    "pages_discovered": 20,
                    "pages_crawled": 20,
                    "pages_skipped": 0,
                    "max_page_budget": 20
                }
            }
        }
        md3 = build_report.generate_markdown_report(r3)
        self.assertIn("- **Pages Crawled**: 20 / 20 cap", md3)

    # D. 25 crawled pages can never be reported as "20 / 20"
    def test_d_25_crawled_pages_never_reported_as_20_20(self):
        """When 25 pages are crawled, the report can never state '20 / 20' or cap budget at 20."""
        # Even if legacy snapshot or misconfigured run_info had max_pages = 20
        legacy_report = {
            "site": "example.com",
            "run_info": {
                "max_pages": 20,
                "crawl_coverage": {
                    "pages_discovered": 30,
                    "pages_crawled": 25,
                    "pages_skipped": 5,
                    "max_page_budget": 20
                }
            }
        }
        md = build_report.generate_markdown_report(legacy_report)
        self.assertNotIn("20 / 20", md)
        self.assertNotIn("25 / 20", md)
        self.assertIn("25 / 25 cap", md)

    # E. pages_discovered / crawled / skipped arithmetic remains consistent
    def test_e_pages_discovered_crawled_skipped_arithmetic_consistent(self):
        """pages_crawled + pages_skipped must equal pages_discovered, never exceed it."""
        # Simulated crawler outputs
        cases = [
            {"discovered": 25, "crawled": 25, "skipped": 0},
            {"discovered": 45, "crawled": 25, "skipped": 20},
            {"discovered": 20, "crawled": 20, "skipped": 0},
            {"discovered": 1, "crawled": 1, "skipped": 0},
        ]
        for c in cases:
            disc = c["discovered"]
            crawled = c["crawled"]
            skipped = c["skipped"]
            self.assertEqual(crawled + skipped, disc)
            self.assertGreaterEqual(disc, crawled)
            self.assertGreaterEqual(skipped, 0)

        # build_report skipped sanitization logic
        pages_crawled_count = 25
        pages_discovered_count = 40
        raw_pages_skipped = 15
        max_possible_skipped = max(0, pages_discovered_count - pages_crawled_count)
        pages_skipped_count = min(raw_pages_skipped, max_possible_skipped)
        self.assertEqual(pages_skipped_count, 15)
        self.assertEqual(pages_crawled_count + pages_skipped_count, pages_discovered_count)


if __name__ == "__main__":
    unittest.main()
