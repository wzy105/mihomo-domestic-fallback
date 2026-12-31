import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import (
    normalize_domain,
    parse_dnsmasq,
    parse_vendor_patterns,
    subtract_domains,
    validate_result,
    validate_full_result,
    full_domain_patterns,
    vendor_matches,
)


class BuildRulesetTests(unittest.TestCase):
    def test_normalize_domain_and_idn(self):
        self.assertEqual(normalize_domain("WWW.Example.COM."), "www.example.com")
        self.assertEqual(normalize_domain("例子.测试"), "xn--fsqu00a.xn--0zwm56d")

    def test_parse_dnsmasq_skips_top_level(self):
        self.assertEqual(
            parse_dnsmasq(
                "# comment\n"
                "server=/example.com/114.114.114.114\n"
                "server=/sub.example.net/114.114.114.114\n"
                "server=/cn/114.114.114.114\n"
            ),
            {"example.com", "sub.example.net"},
        )

    def test_parse_sukka_vendor_mapping_semantics(self):
        source = """export const DOMESTICS = {
  EXAMPLE: {
    domains: [
      '$exact.example.com',
      '+children.example.net',
      'suffix.example.org',
    ],
    cdn_download_domains: [
      'cdn.example.io',
    ],
    cdn_download_domains_global: [],
  },
};"""
        patterns, names = parse_vendor_patterns(source)
        self.assertEqual(names, ["EXAMPLE"])
        self.assertIn(("exact", "exact.example.com"), patterns)
        self.assertIn(("subonly", "children.example.net"), patterns)
        self.assertIn(("suffix", "suffix.example.org"), patterns)
        self.assertIn(("suffix", "cdn.example.io"), patterns)

    def test_subtraction_preserves_vendor_semantics(self):
        patterns = [
            ("exact", "www.example.com"),
            ("subonly", "only-sub.example.net"),
            ("suffix", "vendor.example.org"),
        ]
        domestic = {
            "example.com",
            "www.example.com",
            "mail.example.com",
            "only-sub.example.net",
            "vendor.example.org",
            "child.vendor.example.org",
            "clean.example.io",
        }
        result = subtract_domains(domestic, patterns)
        self.assertIn("example.com", result)
        self.assertIn("+.mail.example.com", result)
        self.assertIn("only-sub.example.net", result)
        self.assertIn("+.clean.example.io", result)
        self.assertNotIn("+.example.com", result)
        self.assertNotIn("www.example.com", result)
        self.assertNotIn("vendor.example.org", result)
        self.assertNotIn("child.vendor.example.org", result)

    def test_validator_proves_no_vendor_overlap_or_missing_apex(self):
        patterns = [
            ("exact", "www.example.com"),
            ("subonly", "only-sub.example.net"),
            ("suffix", "vendor.example.org"),
        ]
        domestic = {
            "example.com",
            "www.example.com",
            "mail.example.com",
            "only-sub.example.net",
            "vendor.example.org",
            "child.vendor.example.org",
            "clean.example.io",
        }
        result = subtract_domains(domestic, patterns)
        stats = validate_result(domestic, patterns, result)
        self.assertEqual(stats["vendor_overlap_patterns"], 0)
        self.assertEqual(stats["uncovered_non_vendor_source_apexes"], 0)
        self.assertEqual(stats["duplicate_patterns"], 0)


    def test_full_coverage_preserves_siblings_of_vendor_exact_match(self):
        domestic = {
            "example.com",
            "www.example.com",
            "mail.example.com",
            "qq.com",
            "sohu.com",
        }
        vendor = [
            ("exact", "www.example.com"),
            ("suffix", "qq.com"),
        ]
        result = full_domain_patterns(domestic)
        self.assertIn("+.example.com", result)
        self.assertIn("+.qq.com", result)
        self.assertIn("+.sohu.com", result)
        stats = validate_full_result(domestic, vendor, result)
        self.assertEqual(stats["covered_source_domains"], len(domestic))
        self.assertEqual(stats["uncovered_source_domains"], 0)
        self.assertGreater(stats["suffix_patterns_overlapping_vendor_rules"], 0)

    def test_vendor_matcher_respects_suffix_boundaries(self):
        patterns = [("suffix", "example.com"), ("exact", "exact.test")]
        self.assertTrue(vendor_matches("a.example.com", patterns))
        self.assertFalse(vendor_matches("notexample.com", patterns))
        self.assertTrue(vendor_matches("exact.test", patterns))
        self.assertFalse(vendor_matches("sub.exact.test", patterns))


if __name__ == "__main__":
    unittest.main()
