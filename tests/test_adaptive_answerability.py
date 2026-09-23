#!/usr/bin/env python3
"""
test_adaptive_answerability.py — Test Suite for Phase 10B Better AI Answerability.

Validates:
1. Baseline identity questions remain available.
2. Product capability activates only when product evidence exists.
3. Service capability activates only when service evidence exists.
4. Pricing capability activates only when pricing evidence exists.
5. University/course capability activates for educational sites.
6. Restaurant/menu capability activates for restaurant evidence.
7. Healthcare capability activates for healthcare evidence.
8. Event capability activates for event evidence.
9. Careers capability activates for career evidence.
10. Documentation capability activates for documentation evidence.
11. Blog/product keyword does not incorrectly activate Product capability.
12. A pricing navigation link alone does not prove pricing availability.
13. Questions remain deterministic across repeated evaluations.
14. Answerability classifications strictly adhere to Supported/Weakly supported/Conflicting/Not found.
15. Evidence URLs correspond exclusively to pages in the existing snapshot.
16. Limited crawl coverage does not become a false "not found" conclusion.
17. Existing Phase 10A page importance data is reused to prioritize sources.
18. Answerability result schema and backward compatibility remain intact.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "audit-orchestrator" / "scripts"))

from adaptive_answerability import (
    detect_site_capabilities,
    evaluate_adaptive_answerability,
    PRICE_REGEX,
)
from score import evaluate_agent_answerability


def make_snap(pages: list, start_url: str = "https://example.com/", pages_crawled: int | None = None) -> dict:
    crawled = pages_crawled if pages_crawled is not None else len(pages)
    return {
        "crawl_meta": {
            "start_url": start_url,
            "pages_crawled": crawled,
            "max_pages": 25,
            "robots_txt_status": 200,
            "crawl_timeout_hit": False
        },
        "pages": pages
    }


def make_p(url: str = "https://example.com/", **overrides) -> dict:
    defaults = {
        "url": url,
        "final_url": url,
        "page_type": "Other/unknown",
        "importance_score": 50,
        "title": "Example Page",
        "meta_description": "",
        "h1": ["Example Page"],
        "headings": [{"level": 1, "text": "Example Page"}],
        "json_ld": [],
        "links": [],
        "visible_text_length": 400,
        "visible_text_sample": "Welcome to our website."
    }
    defaults.update(overrides)
    return defaults


class TestAdaptiveAnswerability(unittest.TestCase):
    """Phase 10B Adaptive AI Answerability tests."""

    def test_01_baseline_identity_questions_remain_available(self):
        """1. Baseline identity question ('What does this company do?') is always available."""
        snap = make_snap([
            make_p(
                url="https://company.com/",
                page_type="Homepage",
                title="Apex Industrial Logistics",
                meta_description="Global supply chain optimization and multimodal freight shipping."
            )
        ], start_url="https://company.com/")

        ans = evaluate_agent_answerability(snap)
        q1 = next(q for q in ans if q["question"] == "What does this company do?")
        self.assertEqual(q1["status"], "Supported")
        self.assertEqual(q1["confidence"], "high")
        self.assertIn("freight shipping", q1["evidence"])
        self.assertEqual(q1["category"], "identity")

    def test_02_product_capability_activates_only_with_evidence(self):
        """2. Product capability activates only when explicit product evidence exists."""
        # Site with Product schema
        snap_prod = make_snap([
            make_p(
                url="https://shop.com/sensor",
                page_type="Product",
                title="Industrial Sensor X",
                json_ld=[{"@type": "Product", "name": "Sensor X"}]
            )
        ])
        caps_prod = detect_site_capabilities(snap_prod)
        self.assertIn("products", caps_prod)

        # Site without products (pure consulting blog)
        snap_no_prod = make_snap([
            make_p(
                url="https://thoughtleadership.org/",
                page_type="Homepage",
                title="Economic Thought Forum",
                visible_text_sample="We share weekly essays on macroeconomic trends."
            )
        ])
        caps_no_prod = detect_site_capabilities(snap_no_prod)
        self.assertNotIn("products", caps_no_prod)

    def test_03_service_capability_activates_only_with_evidence(self):
        """3. Service capability activates only when service evidence exists."""
        snap_serv = make_snap([
            make_p(
                url="https://law.example.com/corporate-law",
                page_type="Service",
                title="Corporate Legal Services",
                json_ld=[{"@type": "ProfessionalService", "name": "Apex Legal Advisory"}]
            )
        ])
        caps = detect_site_capabilities(snap_serv)
        self.assertIn("services", caps)

    def test_04_pricing_capability_activates_only_with_evidence(self):
        """4. Pricing capability activates only when pricing evidence exists."""
        snap_price = make_snap([
            make_p(
                url="https://saas.io/pricing",
                page_type="Pricing",
                headings=[{"level": 1, "text": "Choose Your Plan"}],
                json_ld=[{"@type": "Offer", "price": "49", "priceCurrency": "USD"}]
            )
        ])
        caps = detect_site_capabilities(snap_price)
        self.assertIn("pricing", caps)

        # Site with no pricing data
        snap_no_price = make_snap([
            make_p(
                url="https://community.org/",
                page_type="Homepage",
                title="Open Knowledge Foundation"
            )
        ])
        caps_no_price = detect_site_capabilities(snap_no_price)
        self.assertNotIn("pricing", caps_no_price)

    def test_05_education_capability_activates_for_educational_sites(self):
        """5. University/course capability activates for educational sites and asks academic questions."""
        snap_edu = make_snap([
            make_p(
                url="https://stanford.edu/",
                page_type="Homepage",
                title="Stanford University",
                json_ld=[{"@type": "CollegeOrUniversity", "name": "Stanford University"}],
                headings=[{"level": 1, "text": "Undergraduate Admissions & Degree Programs"}]
            ),
            make_p(
                url="https://stanford.edu/cs106a",
                page_type="Other/unknown",
                title="CS106A: Programming Methodology",
                json_ld=[{"@type": "Course", "name": "Programming Methodology"}]
            )
        ], start_url="https://stanford.edu/")

        caps = detect_site_capabilities(snap_edu)
        self.assertIn("education", caps)

        ans = evaluate_agent_answerability(snap_edu)
        q_edu = next((q for q in ans if q["category"] == "education"), None)
        self.assertIsNotNone(q_edu)
        self.assertIn("academic programs", q_edu["question"])
        self.assertEqual(q_edu["status"], "Supported")
        self.assertIn("Programming Methodology", q_edu["evidence"])

    def test_06_restaurant_hospitality_capability_activates_for_dining_evidence(self):
        """6. Restaurant/hospitality capability activates for restaurant evidence and evaluates dining."""
        snap_dining = make_snap([
            make_p(
                url="https://trattoria.example.com/",
                page_type="Homepage",
                title="Luigi's Trattoria",
                json_ld=[{
                    "@type": "Restaurant",
                    "name": "Luigi's Trattoria",
                    "priceRange": "$$$",
                    "hasMenu": "https://trattoria.example.com/menu"
                }]
            ),
            make_p(
                url="https://trattoria.example.com/menu",
                page_type="Other/unknown",
                title="Dinner Menu",
                json_ld=[{"@type": "MenuItem", "name": "Truffle Tagliolini"}]
            )
        ], start_url="https://trattoria.example.com/")

        caps = detect_site_capabilities(snap_dining)
        self.assertIn("hospitality", caps)

        ans = evaluate_agent_answerability(snap_dining)
        q_hosp = next((q for q in ans if q["category"] == "hospitality"), None)
        self.assertIsNotNone(q_hosp)
        self.assertEqual(q_hosp["status"], "Supported")
        self.assertIn("Truffle Tagliolini", q_hosp["evidence"])

    def test_07_healthcare_capability_activates_for_healthcare_evidence(self):
        """7. Healthcare capability activates for hospital/clinic evidence and evaluates specialties."""
        snap_health = make_snap([
            make_p(
                url="https://health.example.org/",
                page_type="Homepage",
                title="Metro Health Hospital",
                json_ld=[{
                    "@type": "Hospital",
                    "name": "Metro Health Hospital",
                    "medicalSpecialty": "Cardiology"
                }]
            ),
            make_p(
                url="https://health.example.org/neurology",
                page_type="Other/unknown",
                title="Neurology Department",
                json_ld=[{"@type": "MedicalSpecialty", "name": "Neurology"}]
            )
        ], start_url="https://health.example.org/")

        caps = detect_site_capabilities(snap_health)
        self.assertIn("healthcare", caps)

        ans = evaluate_agent_answerability(snap_health)
        q_health = next((q for q in ans if q["category"] == "healthcare"), None)
        self.assertIsNotNone(q_health)
        self.assertEqual(q_health["status"], "Supported")
        self.assertIn("Cardiology", q_health["evidence"])

    def test_08_event_capability_activates_for_event_evidence(self):
        """8. Event capability activates for event evidence and evaluates schedules."""
        snap_event = make_snap([
            make_p(
                url="https://conf.tech/summit-2026",
                page_type="Event",
                title="Global AI Summit 2026",
                json_ld=[{
                    "@type": "ConferenceEvent",
                    "name": "Global AI Summit 2026",
                    "startDate": "2026-10-15"
                }],
                headings=[{"level": 1, "text": "Keynote Speakers & Event Agenda"}]
            )
        ], start_url="https://conf.tech/summit-2026")

        caps = detect_site_capabilities(snap_event)
        self.assertIn("events", caps)

        ans = evaluate_agent_answerability(snap_event)
        q_ev = next((q for q in ans if q["category"] == "events"), None)
        self.assertIsNotNone(q_ev)
        self.assertEqual(q_ev["status"], "Supported")
        self.assertIn("Global AI Summit 2026", q_ev["evidence"])

    def test_09_careers_capability_activates_for_career_evidence(self):
        """9. Careers capability activates for job/career evidence and evaluates openings."""
        snap_career = make_snap([
            make_p(
                url="https://corp.com/careers",
                page_type="Careers",
                title="Careers at Corp",
                headings=[{"level": 1, "text": "Open Positions at Corp"}],
                json_ld=[{
                    "@type": "JobPosting",
                    "title": "Principal Systems Engineer"
                }]
            )
        ])
        caps = detect_site_capabilities(snap_career)
        self.assertIn("careers", caps)

        ans = evaluate_agent_answerability(snap_career)
        q_car = next((q for q in ans if q["category"] == "careers"), None)
        self.assertIsNotNone(q_car)
        self.assertEqual(q_car["status"], "Supported")
        self.assertIn("Principal Systems Engineer", q_car["evidence"])

    def test_10_documentation_capability_activates_for_docs_evidence(self):
        """10. Documentation capability activates for developer docs and evaluates technical content."""
        snap_docs = make_snap([
            make_p(
                url="https://docs.api.io/reference",
                page_type="Documentation",
                title="REST API Reference",
                headings=[
                    {"level": 1, "text": "Authentication & Endpoints"},
                    {"level": 2, "text": "Webhooks Reference"}
                ],
                json_ld=[{"@type": "APIReference", "name": "v2 Core API"}]
            )
        ])
        caps = detect_site_capabilities(snap_docs)
        self.assertIn("documentation", caps)

        ans = evaluate_agent_answerability(snap_docs)
        q_doc = next((q for q in ans if q["category"] == "documentation"), None)
        self.assertIsNotNone(q_doc)
        self.assertEqual(q_doc["status"], "Supported")
        self.assertIn("Authentication & Endpoints", q_doc["evidence"])

    def test_11_blog_product_keyword_does_not_activate_product_capability(self):
        """11. /blog/product-launch does NOT activate the Product capability without product schema or offerings."""
        snap_blog = make_snap([
            make_p(
                url="https://corp.com/blog/product-launch-announcement",
                page_type="Blog/article",
                title="Exciting Product Launch Coming Soon",
                headings=[{"level": 1, "text": "Our Journey to Next-Gen Software"}],
                json_ld=[{"@type": "BlogPosting", "headline": "Product Launch Announcement"}]
            )
        ])
        caps = detect_site_capabilities(snap_blog)
        self.assertNotIn("products", caps, "Blog post mentioning product must not activate products capability")

    def test_12_pricing_nav_link_alone_does_not_prove_pricing(self):
        """12. A pricing navigation link alone does not produce a Supported pricing answer."""
        snap_nav_only = make_snap([
            make_p(
                url="https://corp.com/",
                page_type="Homepage",
                title="Corp Homepage",
                links=[{"href": "https://corp.com/pricing", "text": "Pricing"}],
                visible_text_sample="Welcome to Corp. Contact sales for custom enterprise agreements."
            )
        ])
        ans = evaluate_agent_answerability(snap_nav_only)
        cost_q = next(q for q in ans if q["question"] == "What does the product cost?")
        # Without actual pricing page or prices crawled, status is Not found or Weakly supported, NOT Supported
        self.assertNotEqual(cost_q["status"], "Supported")
        self.assertNotEqual(cost_q["confidence"], "high")

    def test_13_questions_remain_deterministic(self):
        """13. Answerability questions and evaluations are strictly deterministic across runs."""
        snap = make_snap([
            make_p(
                url="https://example.com/",
                meta_description="Fast cloud databases for global developers.",
                page_type="Homepage",
                importance_score=90
            ),
            make_p(
                url="https://example.com/docs",
                page_type="Documentation",
                title="Quickstart Guide",
                importance_score=80,
                headings=[{"level": 1, "text": "Quickstart Guide"}]
            )
        ])

        run1 = evaluate_agent_answerability(snap)
        for _ in range(25):
            runN = evaluate_agent_answerability(snap)
            self.assertEqual(len(runN), len(run1))
            for qA, qB in zip(run1, runN):
                self.assertEqual(qA["question"], qB["question"])
                self.assertEqual(qA["status"], qB["status"])
                self.assertEqual(qA["confidence"], qB["confidence"])
                self.assertEqual(qA["sources"], qB["sources"])

    def test_14_classifications_strictly_valid(self):
        """14. Status values are strictly Supported, Weakly supported, Conflicting, or Not found."""
        valid_statuses = {"Supported", "Weakly supported", "Conflicting", "Not found"}
        snap = make_snap([
            make_p(url="https://example.com/1", page_type="Homepage", title="Test"),
            make_p(url="https://example.com/2", page_type="Other/unknown", title="Blank")
        ])
        ans = evaluate_agent_answerability(snap)
        for item in ans:
            self.assertIn(item["status"], valid_statuses)

    def test_15_evidence_urls_correspond_to_snapshot(self):
        """15. All cited source URLs correspond to pages present in the crawled snapshot."""
        p_urls = {"https://example.com/", "https://example.com/about", "https://example.com/contact"}
        snap = make_snap([
            make_p(url="https://example.com/", meta_description="Enterprise software company.", page_type="Homepage"),
            make_p(url="https://example.com/about", page_type="About", visible_text_sample="Founded in 2020 in San Francisco."),
            make_p(url="https://example.com/contact", page_type="Contact", visible_text_sample="Email: contact@example.com")
        ])
        ans = evaluate_agent_answerability(snap)
        for item in ans:
            for src in item.get("sources", []):
                self.assertIn(src, p_urls)

    def test_16_limited_crawl_does_not_falsely_deny_brand(self):
        """16. Limited crawl coverage notes unobserved pages rather than dogmatically denying brand info."""
        snap_single = make_snap([
            make_p(url="https://partial.com/", title="Partial Portal", page_type="Homepage")
        ], start_url="https://partial.com/", pages_crawled=1)

        ans = evaluate_agent_answerability(snap_single)
        cost_q = next(q for q in ans if q["question"] == "What does the product cost?")
        self.assertEqual(cost_q["status"], "Not found")
        self.assertIn("crawl coverage was limited to 1 page(s)", cost_q["evidence"])

    def test_17_phase10a_page_importance_prioritizes_evidence_sources(self):
        """17. Higher Phase 10A importance_score pages are prioritized as primary evidence sources."""
        # Two pages declaring company description, page A has importance 95, page B has importance 40
        page_high = make_p(
            url="https://example.com/official-about",
            page_type="About",
            importance_score=95,
            visible_text_sample="Official corporate mission: We develop high-speed quantum processors."
        )
        page_low = make_p(
            url="https://example.com/sub/deep/misc",
            page_type="Other/unknown",
            importance_score=40,
            visible_text_sample="Secondary snippet: We develop high-speed quantum processors."
        )
        snap = make_snap([page_low, page_high], start_url="https://example.com/")

        ans = evaluate_agent_answerability(snap)
        q1 = next(q for q in ans if q["question"] == "What does this company do?")
        self.assertEqual(q1["status"], "Supported")
        # High importance page should be cited as primary source
        self.assertEqual(q1["sources"][0], "https://example.com/official-about")

    def test_18_report_schema_and_backward_compatibility(self):
        """18. Answerability result schema contains all required legacy keys and adaptive category."""
        snap = make_snap([make_p(url="https://example.com/")])
        ans = evaluate_agent_answerability(snap)
        for item in ans:
            self.assertIn("question", item)
            self.assertIn("status", item)
            self.assertIn("confidence", item)
            self.assertIn("evidence", item)
            self.assertIn("sources", item)
            self.assertIn("category", item)
            self.assertIn("evidence_details", item)


if __name__ == "__main__":
    unittest.main()
