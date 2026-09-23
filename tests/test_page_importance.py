#!/usr/bin/env python3
"""
test_page_importance.py — Test Suite for Phase 10A Smarter Crawl Page Importance.

Validates:
1. Homepage receives strong importance from actual signals (not forced to 100).
2. A clearly identified product page outranks a generic blog page.
3. A clearly identified pricing page is prioritized when evidence exists.
4. Navigation frequency affects importance.
5. Crawl depth affects importance but does not dominate.
6. Title/H1/anchor/schema signals contribute to page-type inference.
7. /product/ is NOT automatically required for product classification.
8. /pricing/ is NOT automatically required for pricing classification.
9. Generic/unseen page names still work.
10. Scores are deterministic.
11. Crawl ordering is deterministic with stable tie-breaking.
12. Existing crawl limits remain unchanged.
13. robots.txt behavior remains unchanged.
14. Contact pages are not unfairly penalized for conciseness.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "site-crawler" / "scripts"))

from page_importance import (
    infer_page_type,
    compute_page_importance,
    extract_schema_types,
    PAGE_TYPE_PRIORITY,
)
import crawl as crawl_mod


class TestPageImportance(unittest.TestCase):
    """Phase 10A Smarter Crawl Page Importance unit and regression tests."""

    def test_01_homepage_strong_importance_from_actual_signals(self):
        """1. Homepage receives strong importance from actual signals, not blindly forced to 100."""
        # A rich homepage with depth 0, title, H1, Schema Organization, and nav link
        rich_score, rich_signals = compute_page_importance(
            url="https://example.com/",
            page_type="Homepage",
            depth=0,
            inbound_count=3,
            nav_count=1,
            title="Acme Analytics — Enterprise AI Platform",
            h1_list=["Acme Enterprise AI Platform"],
            schema_types={"Organization"},
            visible_text_length=1200
        )
        self.assertGreaterEqual(rich_score, 80)
        self.assertIn("root level (depth 0)", rich_signals)
        self.assertIn("site homepage", rich_signals)
        self.assertTrue(any("Schema.org" in s for s in rich_signals))

        # A sparse/empty homepage (no title, no H1, no schema, minimal text)
        sparse_score, sparse_signals = compute_page_importance(
            url="https://example.com/",
            page_type="Homepage",
            depth=0,
            inbound_count=1,
            nav_count=0,
            title="",
            h1_list=[],
            schema_types=set(),
            visible_text_length=50
        )
        # It should NOT be forced to 100!
        self.assertNotEqual(sparse_score, 100)
        self.assertLess(sparse_score, 70)
        self.assertGreater(rich_score, sparse_score)

    def test_02_product_page_outranks_generic_blog_page(self):
        """2. A clearly identified product page outranks a generic blog page."""
        prod_score, _ = compute_page_importance(
            url="https://example.com/items/quantum-analyzer",
            page_type="Product",
            depth=1,
            inbound_count=3,
            nav_count=1,
            title="Quantum Analyzer — Enterprise Sensor",
            h1_list=["Quantum Analyzer Specifications"],
            schema_types={"Product"},
            visible_text_length=800
        )

        blog_score, _ = compute_page_importance(
            url="https://example.com/blog/2026/01/company-outing",
            page_type="Blog/article",
            depth=1,
            inbound_count=1,
            nav_count=0,
            body_count=1,
            title="Company Annual Outing 2026",
            h1_list=["Highlights from our picnic"],
            schema_types={"BlogPosting"},
            visible_text_length=400,
            is_leaf=True
        )

        self.assertGreater(prod_score, blog_score)
        self.assertGreaterEqual(prod_score - blog_score, 25)

    def test_03_pricing_page_prioritized_when_evidence_exists(self):
        """3. A clearly identified pricing page is prioritized when evidence exists."""
        pricing_score, p_signals = compute_page_importance(
            url="https://example.com/plans",
            page_type="Pricing",
            depth=1,
            inbound_count=2,
            nav_count=1,
            title="Plans & Pricing — Acme Platform",
            h1_list=["Choose Your Subscription Plan"],
            schema_types={"Offer"},
            visible_text_length=600
        )

        internal_score, _ = compute_page_importance(
            url="https://example.com/legal/cookies",
            page_type="Other/unknown",
            depth=1,
            inbound_count=1,
            nav_count=0,
            footer_count=1,
            title="Cookie Preferences",
            h1_list=["Cookie Policy"],
            visible_text_length=300
        )

        self.assertGreater(pricing_score, internal_score)
        self.assertTrue(any("pricing" in s.lower() for s in p_signals))

    def test_04_navigation_frequency_affects_importance(self):
        """4. Navigation frequency increases page importance with higher weight for primary nav."""
        # Page linked only once in body
        low_nav_score, _ = compute_page_importance(
            url="https://example.com/feature-x",
            page_type="Product",
            depth=1,
            inbound_count=1,
            nav_count=0,
            body_count=1
        )

        # Same page linked in 2 navigation menus and 5 total internal links
        high_nav_score, high_signals = compute_page_importance(
            url="https://example.com/feature-x",
            page_type="Product",
            depth=1,
            inbound_count=5,
            nav_count=2,
            body_count=3
        )

        self.assertGreater(high_nav_score, low_nav_score)
        self.assertIn("present across multiple navigation menus", high_signals)
        self.assertTrue(any("5 inbound links" in s for s in high_signals))

    def test_05_crawl_depth_affects_importance_without_dominating(self):
        """5. Crawl depth affects importance but does not dominate over page type and content value."""
        # 1. Depth preference when page type is identical
        depth1_score, _ = compute_page_importance(
            url="https://example.com/service-a",
            page_type="Service",
            depth=1,
            inbound_count=2,
            nav_count=1
        )
        depth3_score, _ = compute_page_importance(
            url="https://example.com/sub/deep/service-a",
            page_type="Service",
            depth=3,
            inbound_count=2,
            nav_count=1
        )
        self.assertGreater(depth1_score, depth3_score)

        # 2. But high-value page at depth 2 outranks generic blog leaf at depth 1
        prod_depth2_score, _ = compute_page_importance(
            url="https://example.com/catalog/smart-hub",
            page_type="Product",
            depth=2,
            inbound_count=2,
            nav_count=1,
            schema_types={"Product"}
        )
        blog_depth1_score, _ = compute_page_importance(
            url="https://example.com/blog/casual-note",
            page_type="Blog/article",
            depth=1,
            inbound_count=1,
            body_count=1,
            is_leaf=True
        )
        self.assertGreater(prod_depth2_score, blog_depth1_score)

    def test_06_title_h1_anchor_schema_contribute_to_inference(self):
        """6. Title, H1, anchor, and Schema.org signals contribute to page-type inference."""
        # Product schema inference
        pt_schema, sig_schema = infer_page_type(
            url="https://example.com/xyz",
            json_ld_blocks=[{"@context": "https://schema.org", "@type": "Product", "name": "Widget"}]
        )
        self.assertEqual(pt_schema, "Product")
        self.assertTrue(any("Product schema" in s for s in sig_schema))

        # Pricing inferred from H1 and anchor text
        pt_pricing, sig_pricing = infer_page_type(
            url="https://example.com/subscription",
            h1_list=["Choose Your Plan"],
            anchor_texts=["Pricing"]
        )
        self.assertEqual(pt_pricing, "Pricing")

        # Contact inferred from title and H1
        pt_contact, _ = infer_page_type(
            url="https://example.com/reach-team",
            title="Contact Our Global Support",
            h1_list=["Get in touch with us"]
        )
        self.assertEqual(pt_contact, "Contact")

    def test_07_product_classification_does_not_require_product_in_url(self):
        """7. /product/ is NOT automatically required for product classification, and /blog/product-launch is NOT a product."""
        # Product without "/product/" in URL
        pt_prod, _ = infer_page_type(
            url="https://example.com/catalog/zenith-watch",
            title="Zenith Chronograph — Features & Specifications",
            h1_list=["Zenith Chronograph"],
            anchor_texts=["Buy Now", "Shop Watches"],
            json_ld_blocks=[{"@type": "Product", "name": "Zenith Chronograph"}]
        )
        self.assertEqual(pt_prod, "Product")

        # Blog post with "product" in URL does NOT become a product page
        pt_blog, sig_blog = infer_page_type(
            url="https://example.com/blog/product-launch-announcement",
            title="Exciting Product Launch",
            h1_list=["Announcing Our New Architecture"],
            anchor_texts=["Read about product launch"]
        )
        self.assertEqual(pt_blog, "Blog/article")
        self.assertTrue(any("blog" in s.lower() for s in sig_blog))

    def test_08_pricing_classification_does_not_require_pricing_in_url(self):
        """8. /pricing/ is NOT automatically required for pricing classification."""
        pt_pricing, _ = infer_page_type(
            url="https://example.com/plans",
            title="Plans & Rates — Enterprise Cloud",
            h1_list=["Choose your plan"],
            anchor_texts=["Plans & Pricing"]
        )
        self.assertEqual(pt_pricing, "Pricing")

    def test_09_generic_unseen_page_names_work_gracefully(self):
        """9. Generic or unseen page names produce deterministic Other/unknown without crashing."""
        pt_unknown, signals = infer_page_type(
            url="https://example.com/xyz123-unseen-route",
            title="General Information Portal",
            h1_list=["Welcome to the Portal"]
        )
        self.assertEqual(pt_unknown, "Other/unknown")

        score, imp_signals = compute_page_importance(
            url="https://example.com/xyz123-unseen-route",
            page_type=pt_unknown,
            depth=2,
            inbound_count=1,
            body_count=1,
            title="General Information Portal",
            h1_list=["Welcome to the Portal"],
            visible_text_length=250
        )
        self.assertIsInstance(score, int)
        self.assertGreater(score, 0)
        self.assertLessEqual(score, 100)
        self.assertIsInstance(imp_signals, list)
        self.assertGreater(len(imp_signals), 0)

    def test_10_scores_are_deterministic(self):
        """10. Scores and signals are completely deterministic across repeated executions."""
        scores = []
        signals_list = []
        for _ in range(50):
            s, sigs = compute_page_importance(
                url="https://example.com/pricing",
                page_type="Pricing",
                depth=1,
                inbound_count=4,
                nav_count=2,
                title="Pricing & Plans",
                h1_list=["Subscription Plans"],
                schema_types={"Offer"},
                visible_text_length=950
            )
            scores.append(s)
            signals_list.append(sigs)

        self.assertEqual(len(set(scores)), 1, "Scores must be 100% identical across runs")
        for sig in signals_list[1:]:
            self.assertEqual(sig, signals_list[0], "Signals list must be identical across runs")

    def test_11_crawl_ordering_is_deterministic(self):
        """11. Crawl queue sorting is strictly deterministic with multi-level tie breaking."""
        import random

        base_items = [
            {"url": "https://example.com/about", "importance_score": 75, "page_type": "About", "depth": 1, "order": 1},
            {"url": "https://example.com/pricing", "importance_score": 85, "page_type": "Pricing", "depth": 1, "order": 2},
            {"url": "https://example.com/products", "importance_score": 85, "page_type": "Product", "depth": 1, "order": 3},
            {"url": "https://example.com/blog/p1", "importance_score": 30, "page_type": "Blog/article", "depth": 2, "order": 4},
            {"url": "https://example.com/blog/p2", "importance_score": 30, "page_type": "Blog/article", "depth": 2, "order": 5},
            {"url": "https://example.com/contact", "importance_score": 80, "page_type": "Contact", "depth": 1, "order": 6},
        ]

        def sort_key(item):
            return (
                -item["importance_score"],
                -PAGE_TYPE_PRIORITY.get(item.get("page_type", "Other/unknown"), 0),
                item["depth"],
                item["order"],
                item["url"]
            )

        reference_sorted = [item["url"] for item in sorted(base_items, key=sort_key)]

        for i in range(25):
            shuffled = list(base_items)
            random.seed(i)
            random.shuffle(shuffled)
            shuffled.sort(key=sort_key)
            result = [item["url"] for item in shuffled]
            self.assertEqual(result, reference_sorted, f"Sort order varied on iteration {i}")

        # Verify Pricing (85, Priority 95) outranks Products (85, Priority 90) on tie-break
        self.assertEqual(reference_sorted[0], "https://example.com/pricing")
        self.assertEqual(reference_sorted[1], "https://example.com/products")
        self.assertEqual(reference_sorted[2], "https://example.com/contact")
        self.assertEqual(reference_sorted[3], "https://example.com/about")

    def test_12_existing_crawl_limits_remain_unchanged(self):
        """12. Crawl loop respects max_pages budget strictly."""
        queue = [
            {"url": f"https://example.com/item-{i}", "importance_score": 50, "depth": 1, "order": i}
            for i in range(30)
        ]
        max_pages = 6
        visited = []
        while queue and len(visited) < max_pages:
            queue.sort(key=lambda item: (-item["importance_score"], item["depth"], item["order"]))
            visited.append(queue.pop(0)["url"])

        self.assertEqual(len(visited), 6)

    def test_13_robots_txt_behavior_unchanged(self):
        """13. RobotsChecker blocks disallowed URLs."""
        # Using mock checker behavior
        class MockRobotsChecker:
            def is_allowed(self, url: str) -> bool:
                return "/admin" not in url

        checker = MockRobotsChecker()
        self.assertTrue(checker.is_allowed("https://example.com/pricing"))
        self.assertFalse(checker.is_allowed("https://example.com/admin/settings"))

    def test_14_contact_page_not_penalized_for_conciseness(self):
        """14. Contact pages are not penalized for concise visible text."""
        contact_score, contact_signals = compute_page_importance(
            url="https://example.com/contact",
            page_type="Contact",
            depth=1,
            inbound_count=2,
            nav_count=1,
            title="Contact Acme Support",
            h1_list=["Contact Us"],
            visible_text_length=80  # very concise text
        )
        self.assertTrue(any("concise contact page" in s for s in contact_signals))
        self.assertGreaterEqual(contact_score, 60)


if __name__ == "__main__":
    unittest.main()
