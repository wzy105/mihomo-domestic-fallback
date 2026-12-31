import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import (
    normalize_domain,
    parse_dnsmasq,
    parse_vendor_patterns,
    subtract_domains,
    vendor_matches,
)


class BuildRulesetTests(unittest.TestCase):
    def test_normalize_domain_and_idn(self):
        self.assertEqual(normalize_domain("WWW.Example.COM."), "www.example.com")
        self.assertEqual(normalize_domain("例子.测试"), "xn--fsqu00a.xn--0zwm56d")

    def test_parse_dnsmasq(self):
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

    def test_subtraction_does_not_flatten_exact_vendor_rule_to_parent(self):
        patterns = [
            ("exact", "www.example.com"),
            ("subonly", "only-sub.example.net"),
            ("suffix", "vendor.example.org"),
        ]
        result = subtract_domains(
            {
                "example.com",
                "www.example.com",
                "mail.example.com",
                "only-sub.example.net",
                "vendor.example.org",
                "child.vendor.example.org",
                "clean.example.io",
            },
            patterns,
        )
        self.assertIn("example.com", result)
        self.assertIn("+.mail.example.com", result)
        self.assertIn("only-sub.example.net", result)
        self.assertIn("+.clean.example.io", result)
        self.assertNotIn("+.example.com", result)
        self.assertNotIn("www.example.com", result)
        self.assertNotIn("vendor.example.org", result)
        self.assertNotIn("child.vendor.example.org", result)

    def test_vendor_matcher_respects_suffix_boundaries(self):
        patterns = [("suffix", "example.com"), ("exact", "exact.test")]
        self.assertTrue(vendor_matches("a.example.com", patterns))
        self.assertFalse(vendor_matches("notexample.com", patterns))
        self.assertTrue(vendor_matches("exact.test", patterns))
        self.assertFalse(vendor_matches("sub.exact.test", patterns))


if __name__ == "__main__":
    unittest.main()
