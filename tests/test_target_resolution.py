#!/usr/bin/env python3
"""
test_target_resolution.py — Focused regression tests for Phase 9.1 Target Resolution.

Tests the 15 required target-resolution behaviors:
1. Explicit URL is extracted and audited without confirmation.
2. Explicit domain-only input resolves deterministically.
3. Single discovered candidate requires confirmation.
4. Multiple discovered candidates require selection.
5. Multiple brands resolved independently.
6. Third-party results are not selected as official targets.
7. No-target input asks for URL or domain.
8. Ambiguous brand names do not guess.
9. Multiple explicit URLs are preserved without silent discarding.
10. URL normalization preserves paths, strips fragments and tracking noise.
11. Explicit URL bypasses confirmation.
12. Explicit domain bypasses brand discovery.
13. Production resolver contains NO hardcoded brand->domain mapping.
14. Candidate ordering is deterministic.
15. User selection resolves to the chosen candidate.
"""

import inspect
import unittest
from pathlib import Path

# Add orchestrator scripts to path
REPO_ROOT = Path(__file__).parent.parent
import sys
sys.path.insert(0, str(REPO_ROOT / "skills" / "audit-orchestrator" / "scripts"))

import target_resolver
from target_resolver import (
    TargetResolver,
    TargetResolutionStatus,
    TargetResolutionResult,
    resolve_target,
    normalize_target_url,
    is_third_party_domain,
    extract_explicit_urls,
    extract_explicit_domain,
    extract_brand_names,
    evaluate_official_confidence,
)


class TestTargetResolution(unittest.TestCase):
    """Phase 9.1 Target Resolution & UX regression test suite."""

    # 1. Explicit URL is extracted and audited without confirmation
    def test_explicit_url_extract_and_audit(self):
        query = "Audit https://example.com for AI discoverability"
        res = resolve_target(query)
        self.assertEqual(res.status, TargetResolutionStatus.RESOLVED)
        self.assertTrue(res.is_ready_to_audit)
        self.assertEqual(res.selected_url, "https://example.com/")
        self.assertIn("Auditing https://example.com/ for AI discoverability.", res.message)

    # 2. Explicit domain-only input resolves deterministically
    def test_explicit_domain_resolves_deterministically(self):
        cases = [
            ("Audit example.com", "https://example.com/"),
            ("example.org", "https://example.org/"),
            ("Check store.example.co.uk", "https://store.example.co.uk/"),
        ]
        for query, expected in cases:
            res = resolve_target(query)
            self.assertEqual(res.status, TargetResolutionStatus.RESOLVED, f"Failed for {query}")
            self.assertTrue(res.is_ready_to_audit, f"Should be ready for {query}")
            self.assertEqual(res.selected_url, expected, f"Failed URL for {query}")

    # 3. Single discovered candidate requires confirmation
    def test_single_discovered_candidate_requires_confirmation(self):
        def single_discoverer(brand):
            return ["https://example-company.com/"]

        resolver = TargetResolver(candidate_discoverer=single_discoverer)
        res = resolver.resolve("Audit Example Company")
        self.assertEqual(res.status, TargetResolutionStatus.NEEDS_CONFIRMATION)
        self.assertFalse(res.is_ready_to_audit)
        self.assertEqual(res.selected_url, "https://example-company.com/")
        self.assertIn("I found a possible official website:", res.message)
        self.assertIn("https://example-company.com/", res.message)
        self.assertIn("Would you like me to audit this website?", res.message)

    # 4. Multiple discovered candidates require selection
    def test_multiple_discovered_candidates_requires_selection(self):
        def multi_discoverer(brand):
            return [
                "https://www.example.com/",
                "https://www.example.org/",
            ]

        resolver = TargetResolver(candidate_discoverer=multi_discoverer)
        res = resolver.resolve("Audit Example")
        self.assertEqual(res.status, TargetResolutionStatus.MULTIPLE_CANDIDATES)
        self.assertFalse(res.is_ready_to_audit)
        self.assertEqual(len(res.candidates), 2)
        self.assertIn("I found multiple possible websites:", res.message)
        self.assertIn("1. https://www.example.com/", res.message)
        self.assertIn("2. https://www.example.org/", res.message)
        self.assertIn("Which one would you like me to audit?", res.message)

    # 5. Multiple brands resolved independently
    def test_multiple_brands_resolved_independently(self):
        def multi_brand_discoverer(brand):
            if "Alpha" in brand:
                return ["https://www.brandalpha.com/"]
            if "Beta" in brand:
                return ["https://www.brandbeta.com/"]
            return []

        resolver = TargetResolver(candidate_discoverer=multi_brand_discoverer)
        res = resolver.resolve("Audit BrandAlpha and BrandBeta")
        self.assertEqual(res.status, TargetResolutionStatus.MULTIPLE_TARGETS)
        self.assertFalse(res.is_ready_to_audit)
        self.assertIn("BrandAlpha", res.target_candidates)
        self.assertIn("BrandBeta", res.target_candidates)
        self.assertIn("BrandAlpha\n1. https://www.brandalpha.com/", res.message)
        self.assertIn("BrandBeta\n1. https://www.brandbeta.com/", res.message)
        self.assertIn("Please select the exact website(s) you want audited.", res.message)

    # 6. Third-party results are not selected as official targets
    def test_third_party_results_not_selected_as_official(self):
        def third_party_discoverer(brand):
            return [
                "https://www.facebook.com/mybrand",
                "https://en.wikipedia.org/wiki/Mybrand",
                "https://www.yelp.com/biz/mybrand",
            ]

        resolver = TargetResolver(candidate_discoverer=third_party_discoverer)
        res = resolver.resolve("Audit MyBrand")
        self.assertEqual(res.status, TargetResolutionStatus.THIRD_PARTY_ONLY)
        self.assertFalse(res.is_ready_to_audit)
        self.assertIn("I couldn't identify a reliable official website for this target.", res.message)
        self.assertIn("Please provide the exact website URL or domain.", res.message)

    # 7. No-target input asks for URL or domain
    def test_no_target_asks_for_url_or_domain(self):
        empty_queries = ["", "   ", "Audit", "Please run an audit", "Inspect the website"]
        for q in empty_queries:
            res = resolve_target(q)
            self.assertEqual(res.status, TargetResolutionStatus.NO_TARGET, f"Failed for '{q}'")
            self.assertFalse(res.is_ready_to_audit)
            self.assertEqual(res.message, "Please provide the website URL or domain you want me to audit.")

    # 8. Ambiguous brand names do not guess
    def test_ambiguous_brand_names_do_not_guess(self):
        def empty_discoverer(brand):
            return []

        resolver = TargetResolver(candidate_discoverer=empty_discoverer)
        res = resolver.resolve("Audit NonExistentBrandXYZ123")
        self.assertEqual(res.status, TargetResolutionStatus.AMBIGUOUS_BRAND)
        self.assertFalse(res.is_ready_to_audit)
        self.assertIn("I couldn't identify the intended website.", res.message)
        self.assertIn("Please provide the exact URL or domain.", res.message)

    # 9. Multiple explicit URLs are preserved without silent discarding
    def test_multiple_explicit_urls_preserved(self):
        query = "Audit https://example.com and https://example.org"
        res = resolve_target(query)
        self.assertEqual(res.status, TargetResolutionStatus.MULTIPLE_URLS)
        self.assertFalse(res.is_ready_to_audit)
        self.assertEqual(res.candidates, ["https://example.com/", "https://example.org/"])
        self.assertIn("I found multiple explicit audit targets:", res.message)
        self.assertIn("1. https://example.com/", res.message)
        self.assertIn("2. https://example.org/", res.message)
        self.assertIn("Which one would you like me to audit?", res.message)

    # 10. URL normalization preserves paths, strips fragments and tracking noise
    def test_url_normalization_behavior(self):
        url = "https://example.com/products/software?utm_source=google&utm_medium=cpc&plan=enterprise#features"
        norm = normalize_target_url(url)
        # Preserves path
        self.assertIn("/products/software", norm)
        # Strips fragment
        self.assertNotIn("#features", norm)
        # Strips tracking
        self.assertNotIn("utm_source", norm)
        self.assertNotIn("utm_medium", norm)
        # Keeps functional param
        self.assertIn("plan=enterprise", norm)

        # Naked domain gets / path
        self.assertEqual(normalize_target_url("example.com"), "https://example.com/")

    # 11. Explicit URL bypasses confirmation
    def test_explicit_url_bypasses_confirmation(self):
        url = "https://unverified-sample-brand.io/subpage"
        res = resolve_target(f"Inspect {url}")
        self.assertEqual(res.status, TargetResolutionStatus.RESOLVED)
        self.assertTrue(res.is_ready_to_audit)
        self.assertNotIn("Would you like me to audit", res.message)

    # 12. Explicit domain bypasses brand discovery
    def test_explicit_domain_bypasses_brand_discovery(self):
        called = False
        def spy_discoverer(brand):
            nonlocal called
            called = True
            return ["https://unexpected.com/"]

        resolver = TargetResolver(candidate_discoverer=spy_discoverer)
        res = resolver.resolve("Audit target-site.org")
        self.assertFalse(called, "Brand discovery must not be triggered for explicit domains")
        self.assertEqual(res.status, TargetResolutionStatus.RESOLVED)
        self.assertEqual(res.selected_url, "https://target-site.org/")

    # 13. Production resolver contains NO hardcoded brand->domain mapping
    def test_production_resolver_contains_no_hardcoded_brand_database(self):
        source = inspect.getsource(target_resolver)
        # Verify that specific known brand domains are NOT hardcoded in production source
        forbidden_patterns = [
            '"apple.com"',
            "'apple.com'",
            '"nike.com"',
            "'nike.com'",
            '"adidas.com"',
            "'adidas.com'",
            '"microsoft.com"',
            "'microsoft.com'",
            '"google.com"',
            "'google.com'",
            '"adobe.com"',
            "'adobe.com'",
        ]
        for pattern in forbidden_patterns:
            self.assertNotIn(
                pattern,
                source.lower(),
                f"Production target_resolver.py must not contain hardcoded brand mapping: {pattern}"
            )

    # 14. Candidate ordering is deterministic
    def test_candidate_ordering_is_deterministic(self):
        def candidate_provider(brand):
            # Return in arbitrary reverse order
            return [
                "https://www.random-other.com/",
                "https://www.examplebrand.com/deep/path",
                "https://www.examplebrand.com/",
            ]

        resolver = TargetResolver(candidate_discoverer=candidate_provider)
        res1 = resolver.resolve("Audit ExampleBrand")
        res2 = resolver.resolve("Audit ExampleBrand")
        self.assertEqual(res1.candidates, res2.candidates)
        # Highest confidence (root exact match) must be #1
        self.assertEqual(res1.candidates[0], "https://www.examplebrand.com/")

    # 15. User selection resolves to the selected candidate
    def test_user_selection_resolves_to_selected_candidate(self):
        def candidate_provider(brand):
            return [
                "https://www.example.com/",
                "https://www.example.org/",
            ]

        resolver = TargetResolver(candidate_discoverer=candidate_provider)
        res = resolver.resolve("Audit Example")
        self.assertEqual(res.status, TargetResolutionStatus.MULTIPLE_CANDIDATES)

        # Simulate user selecting choice 2
        user_choice_idx = 2 - 1
        selected_url = res.candidates[user_choice_idx]
        self.assertEqual(selected_url, "https://www.example.org/")

        # Resolving the chosen candidate URL explicitly resolves immediately
        confirm_res = resolver.resolve(selected_url)
        self.assertEqual(confirm_res.status, TargetResolutionStatus.RESOLVED)
        self.assertTrue(confirm_res.is_ready_to_audit)
        self.assertEqual(confirm_res.selected_url, "https://www.example.org/")

    # 16. Completely nonexistent brand name never invents/selects a domain
    def test_nonexistent_brand_never_invents_domain(self):
        # Without any mock/discoverer, live generation rejects NXDOMAIN
        res = resolve_target("Audit completelynonexistentbrand1234567890xyz")
        self.assertEqual(res.status, TargetResolutionStatus.AMBIGUOUS_BRAND)
        self.assertFalse(res.is_ready_to_audit)
        self.assertEqual(res.candidates, [])
        self.assertIn("I couldn't identify the intended website.", res.message)
        self.assertIn("Please provide the exact URL or domain.", res.message)

    # 17. Common ambiguous brand name presents multiple candidates and requires selection
    def test_common_ambiguous_brand_name_requires_selection(self):
        def ambiguous_discoverer(brand):
            # E.g. Delta (Air Lines vs Faucets vs Dental)
            return [
                "https://www.delta.com/",
                "https://www.deltafaucet.com/",
                "https://www.deltadental.com/",
            ]

        resolver = TargetResolver(candidate_discoverer=ambiguous_discoverer)
        res = resolver.resolve("Audit Delta")
        self.assertEqual(res.status, TargetResolutionStatus.MULTIPLE_CANDIDATES)
        self.assertFalse(res.is_ready_to_audit)
        self.assertIn("I found multiple possible websites:", res.message)
        self.assertIn("1. https://www.delta.com/", res.message)
        self.assertIn("https://www.deltafaucet.com/", res.message)
        self.assertIn("https://www.deltadental.com/", res.message)
        self.assertIn("Which one would you like me to audit?", res.message)

    # 18. DNS/domain existence is evidence only, NOT proof of official ownership
    def test_dns_existence_is_only_evidence_not_proof(self):
        def existing_domain_discoverer(brand):
            return ["https://www.unseencompany.com/"]

        resolver = TargetResolver(candidate_discoverer=existing_domain_discoverer)
        res = resolver.resolve("Audit UnseenCompany")
        # Existence does NOT grant automatic audit permission
        self.assertEqual(res.status, TargetResolutionStatus.NEEDS_CONFIRMATION)
        self.assertFalse(res.is_ready_to_audit, "Inferred domain existence must not automatically audit without confirmation")
        self.assertIn("Would you like me to audit this website?", res.message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
