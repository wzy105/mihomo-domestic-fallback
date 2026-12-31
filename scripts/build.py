#!/usr/bin/env python3
"""Build Mihomo domestic DNS fallback rules from pinned-format upstream sources."""

import ast
import json
from bisect import bisect_left
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "cn_domain_other.txt"
OUT_FULL = ROOT / "cn_domain_full.txt"
META = ROOT / "sources.json"

DNSMASQ_URL = "https://raw.githubusercontent.com/felixonmars/dnsmasq-china-list/master/accelerated-domains.china.conf"
SUKKA_URL = "https://raw.githubusercontent.com/SukkaW/Surge/master/Source/non_ip/domestic.ts"
DNSMASQ_API = "https://api.github.com/repos/felixonmars/dnsmasq-china-list/commits?path=accelerated-domains.china.conf&per_page=1"
SUKKA_API = "https://api.github.com/repos/SukkaW/Surge/commits?path=Source/non_ip/domestic.ts&per_page=1"

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
SKIP_ROOTS = {"cn", "localhost", "local", "arpa"}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "mihomo-domestic-fallback/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read().decode("utf-8")


def get_revision(url):
    data = json.loads(fetch(url))
    if not isinstance(data, list) or not data or not data[0].get("sha"):
        raise ValueError("Could not resolve source revision from " + url)
    return data[0]["sha"]


def matching_brace(text, start, opening, closing):
    depth = 0
    quote = None
    escaped = False
    line_comment = False
    block_comment = False
    i = start
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if line_comment:
            if ch == "\n":
                line_comment = False
        elif block_comment:
            if ch == "*" and nxt == "/":
                block_comment = False
                i += 1
        elif quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        elif ch == "/" and nxt == "/":
            line_comment = True
            i += 1
        elif ch == "/" and nxt == "*":
            block_comment = True
            i += 1
        elif ch in ("'", '"', chr(96)):
            quote = ch
        elif ch == opening:
            depth += 1
        elif ch == closing:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("Unclosed source block")


def strip_comments(text):
    output = []
    quote = None
    escaped = False
    line_comment = False
    block_comment = False
    i = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if line_comment:
            if ch == "\n":
                line_comment = False
                output.append(ch)
        elif block_comment:
            if ch == "*" and nxt == "/":
                block_comment = False
                i += 1
        elif quote:
            output.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        elif ch == "/" and nxt == "/":
            line_comment = True
            i += 1
        elif ch == "/" and nxt == "*":
            block_comment = True
            i += 1
        else:
            output.append(ch)
            if ch in ("'", '"', chr(96)):
                quote = ch
        i += 1
    return "".join(output)


def normalize_domain(raw):
    value = raw.strip().strip(".").lower()
    if not value or "*" in value or "?" in value or "/" in value:
        raise ValueError("Unsupported domain pattern: " + repr(raw))
    value = value.encode("idna").decode("ascii")
    if not DOMAIN_RE.fullmatch(value):
        raise ValueError("Invalid domain: " + repr(raw))
    if value in SKIP_ROOTS:
        raise ValueError("Overbroad/special root is not allowed: " + repr(raw))
    return value


def parse_dnsmasq(text):
    domains = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^server=/([^/]+)/[^/]+", line)
        if match:
            raw = match.group(1).strip().strip(".").lower()
            # Top-level entries (for example .cn) are intentionally excluded:
            # they are too broad for this fallback ruleset.
            if "." not in raw or raw in SKIP_ROOTS:
                continue
            try:
                domains.add(normalize_domain(raw))
            except ValueError as exc:
                raise ValueError("Unsupported dnsmasq entry: " + raw) from exc
    if not domains:
        raise ValueError("No domains parsed from dnsmasq source")
    return domains


def parse_js_array_strings(mapping, field):
    match = re.search(
        r"(?m)^\s{4}" + re.escape(field) + r"\s*:\s*\[",
        mapping,
    )
    if not match:
        return []
    start = mapping.index("[", match.start())
    end = matching_brace(mapping, start, "[", "]")
    array_source = strip_comments(mapping[start + 1:end])
    token_pattern = r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*" """
    tokens = re.findall(token_pattern, array_source, flags=re.X)
    values = []
    for token in tokens:
        values.append(ast.literal_eval(token.strip()))
    return values


def parse_vendor_mappings(source):
    """Parse per-vendor DNS endpoints and domain patterns from Sukka DOMESTICS only."""
    marker = source.find("export const DOMESTICS")
    if marker < 0:
        raise ValueError("DOMESTICS declaration not found")
    object_start = source.find("{", marker)
    object_end = matching_brace(source, object_start, "{", "}")
    body = source[object_start + 1:object_end]
    entries = list(re.finditer(r"(?m)^  ([A-Z][A-Z0-9_]+):\\s*\\{", body))
    mappings = []

    for entry in entries:
        name = entry.group(1)
        brace_start = body.find("{", entry.start())
        brace_end = matching_brace(body, brace_start, "{", "}")
        mapping = body[brace_start + 1:brace_end]

        dns_match = re.search(r"""\\bdns\\s*:\\s*(['"])(.*?)\\1""", mapping)
        if not dns_match:
            raise ValueError("DNS endpoint missing from Sukka mapping: " + name)
        dns = dns_match.group(2).strip()

        patterns = set()
        for field in ("domains", "cdn_download_domains", "cdn_download_domains_global"):
            for raw in parse_js_array_strings(mapping, field):
                raw = raw.strip()
                kind = "suffix"
                if raw.startswith("$"):
                    kind, raw = "exact", raw[1:]
                elif raw.startswith("+"):
                    kind, raw = "subonly", raw[1:]
                patterns.add((kind, normalize_domain(raw)))

        if not patterns:
            raise ValueError("No domain patterns parsed for vendor: " + name)
        mappings.append({
            "name": name,
            "dns": dns,
            "patterns": sorted(patterns),
        })

    if not mappings:
        raise ValueError("No Sukka DOMESTICS vendor mappings parsed")
    return mappings


def parse_vendor_patterns(source):
    """Return the union of all vendor patterns for conservative subtraction."""
    mappings = parse_vendor_mappings(source)
    patterns = sorted({
        pattern
        for mapping in mappings
        for pattern in mapping["patterns"]
    })
    return patterns, [mapping["name"] for mapping in mappings]


def split_vendor_pattern_tiers(patterns):
    """Keep exact names separate from suffix trees so exact vendors can win globally."""
    exact = set()
    suffix = set()
    for kind, domain in patterns:
        if kind == "exact":
            exact.add(domain)
        elif kind == "subonly":
            suffix.add("." + domain)  # subdomains only, excluding the apex
        elif kind == "suffix":
            suffix.add("+." + domain)  # apex and all subdomains
        else:
            raise ValueError("Unknown vendor pattern kind: " + kind)
    return sorted(exact), sorted(suffix)


def _pattern_matches(kind, root, domain):
    if kind == "exact":
        return domain == root
    if kind == "suffix":
        return subdomain_or_equal(domain, root)
    if kind == "subonly":
        return domain != root and domain.endswith("." + root)
    raise ValueError("Unknown vendor pattern kind: " + kind)


def _patterns_intersect(left, right):
    left_kind, left_domain = left
    right_kind, right_domain = right
    if left_kind == "exact":
        return _pattern_matches(right_kind, right_domain, left_domain)
    if right_kind == "exact":
        return _pattern_matches(left_kind, left_domain, right_domain)
    # Both patterns describe a domain subtree. Their sets intersect whenever
    # one root is equal to or below the other root.
    return (
        subdomain_or_equal(left_domain, right_domain)
        or subdomain_or_equal(right_domain, left_domain)
    )


def validate_vendor_mapping_overlaps(mappings):
    """Reject ambiguous cross-vendor overlaps; exact rules are allowed to override suffixes."""
    exact_overrides = 0
    for index, left in enumerate(mappings):
        for right in mappings[index + 1:]:
            if left["dns"] == right["dns"]:
                continue
            for left_pattern in left["patterns"]:
                for right_pattern in right["patterns"]:
                    if not _patterns_intersect(left_pattern, right_pattern):
                        continue
                    left_exact = left_pattern[0] == "exact"
                    right_exact = right_pattern[0] == "exact"
                    if left_exact != right_exact:
                        exact_overrides += 1
                    else:
                        raise ValueError(
                            "Ambiguous cross-vendor DNS overlap: "
                            + left["name"] + " " + str(left_pattern)
                            + " vs " + right["name"] + " " + str(right_pattern)
                        )
    return {
        "cross_vendor_exact_overrides": exact_overrides,
        "ambiguous_cross_vendor_overlaps": 0,
    }


def write_vendor_rulesets(mappings, root=ROOT):
    """Write separate exact and suffix-only text providers for each vendor."""
    outputs = []
    root = Path(root)
    for mapping in mappings:
        exact, suffix = split_vendor_pattern_tiers(mapping["patterns"])
        for tier, rules in (("exact", exact), ("suffix", suffix)):
            if not rules:
                continue
            path = root / f"vendor_{mapping['name'].lower()}_{tier}.txt"
            label = "exact domains" if tier == "exact" else "suffix and subdomain-only patterns"
            path.write_text(
                f"# Generated automatically from Sukka DOMESTICS; {label}. Do not edit manually.\\n"
                + "\\n".join(rules) + "\\n",
                encoding="utf-8",
            )
        outputs.append({
            "name": mapping["name"],
            "dns": mapping["dns"],
            "exact_patterns": len(exact),
            "suffix_patterns": len(suffix),
            "exact_file": (
                f"vendor_{mapping['name'].lower()}_exact.mrs" if exact else None
            ),
            "suffix_file": (
                f"vendor_{mapping['name'].lower()}_suffix.mrs" if suffix else None
            ),
        })
    return outputs


def subdomain_or_equal(domain, suffix):
    return domain == suffix or domain.endswith("." + suffix)


def ancestors(domain):
    labels = domain.split(".")
    for index in range(len(labels)):
        yield ".".join(labels[index:])


def reversed_domain(domain):
    return ".".join(reversed(domain.split(".")))


def has_descendant(sorted_reversed_domains, root):
    prefix = reversed_domain(root) + "."
    index = bisect_left(sorted_reversed_domains, prefix)
    return (
        index < len(sorted_reversed_domains)
        and sorted_reversed_domains[index].startswith(prefix)
    )


class VendorMatcher:
    def __init__(self, patterns):
        self.exact = {value for kind, value in patterns if kind == "exact"}
        self.suffix = {value for kind, value in patterns if kind == "suffix"}
        self.subonly = {value for kind, value in patterns if kind == "subonly"}
        self.broad_sorted = sorted(reversed_domain(value) for value in (self.suffix | self.subonly))
        self.exact_sorted = sorted(reversed_domain(value) for value in self.exact)

    def matches(self, domain):
        if domain in self.exact:
            return True
        for parent in ancestors(domain):
            if parent in self.suffix:
                return True
            if parent != domain and parent in self.subonly:
                return True
        return False

    def intersects_suffix(self, root):
        # A suffix/subdomain-only vendor rule above, equal to, or below root
        # intersects this source suffix tree.
        if any(parent in self.suffix or parent in self.subonly for parent in ancestors(root)):
            return True
        if has_descendant(self.broad_sorted, root):
            return True
        # Exact vendor names only intersect when they are root or descendants.
        return has_descendant(self.exact_sorted, root) or root in self.exact


def vendor_matches(domain, patterns):
    return VendorMatcher(patterns).matches(domain)


def vendor_intersects_suffix(root, patterns):
    return VendorMatcher(patterns).intersects_suffix(root)


def subtract_domains(domestic, vendor):
    """Conservative subtraction, using Mihomo domain-text match semantics."""
    matcher = VendorMatcher(vendor)
    output = []
    emitted_suffixes = set()
    for domain in sorted(domestic, key=lambda item: (item.count("."), item)):
        if any(parent in emitted_suffixes for parent in ancestors(domain)):
            continue
        if not matcher.intersects_suffix(domain):
            output.append("+." + domain)
            emitted_suffixes.add(domain)
        elif not matcher.matches(domain):
            # Retain only the exact apex when emitting a broad suffix would overlap
            # a vendor mapping somewhere below it.
            output.append(domain)
    return sorted(set(output))



def validate_result(domestic, vendor, result):
    """Fail the build if generated rules overlap vendor DNS or omit a clean source apex."""
    matcher = VendorMatcher(vendor)
    exact_rules = set()
    suffix_rules = set()

    if result != sorted(set(result)):
        raise ValueError("Output rules are not unique and lexicographically sorted")

    for rule in result:
        if rule.startswith("+."):
            domain = normalize_domain(rule[2:])
            if domain not in domestic:
                raise ValueError("Generated suffix is not present in dnsmasq source: " + rule)
            if matcher.intersects_suffix(domain):
                raise ValueError("Generated suffix overlaps a vendor DNS rule: " + rule)
            suffix_rules.add(domain)
        else:
            if rule.startswith("."):
                raise ValueError("Subdomain-only rules are not emitted by this generator: " + rule)
            domain = normalize_domain(rule)
            if domain not in domestic:
                raise ValueError("Generated exact domain is not present in dnsmasq source: " + rule)
            if matcher.matches(domain):
                raise ValueError("Generated exact domain overlaps a vendor DNS rule: " + rule)
            exact_rules.add(domain)

    for domain in domestic:
        covered = domain in exact_rules or any(
            parent in suffix_rules for parent in ancestors(domain)
        )
        vendor_apex = matcher.matches(domain)
        if vendor_apex and covered:
            raise ValueError("Vendor-classified source apex leaked into fallback: " + domain)
        if not vendor_apex and not covered:
            raise ValueError("Non-vendor source apex is missing from fallback: " + domain)

    return {
        "exact_patterns": len(exact_rules),
        "suffix_patterns": len(suffix_rules),
        "vendor_overlap_patterns": 0,
        "uncovered_non_vendor_source_apexes": 0,
        "invalid_patterns": 0,
        "duplicate_patterns": 0,
    }


def full_domain_patterns(domestic):
    """Create a lossless minimal suffix cover of all dnsmasq source domains."""
    output = []
    emitted_suffixes = set()
    for domain in sorted(domestic, key=lambda item: (item.count("."), item)):
        if any(parent in emitted_suffixes for parent in ancestors(domain)):
            continue
        output.append("+." + domain)
        emitted_suffixes.add(domain)
    return sorted(output)


def validate_full_result(domestic, vendor, result):
    """Validate complete domestic coverage; vendor overlap is handled by policy priority."""
    matcher = VendorMatcher(vendor)
    suffix_rules = set()

    if result != sorted(set(result)):
        raise ValueError("Full output rules are not unique and lexicographically sorted")

    for rule in result:
        if not rule.startswith("+."):
            raise ValueError("Full domestic rules must use +. suffix semantics: " + rule)
        domain = normalize_domain(rule[2:])
        if domain not in domestic:
            raise ValueError("Full rule root is not present in dnsmasq source: " + rule)
        suffix_rules.add(domain)

    uncovered = [
        domain for domain in domestic
        if not any(parent in suffix_rules for parent in ancestors(domain))
    ]
    if uncovered:
        raise ValueError(
            "Full domestic rules do not cover source domains: "
            + ", ".join(uncovered[:10])
        )

    overlapping_suffixes = [
        domain for domain in suffix_rules if matcher.intersects_suffix(domain)
    ]
    vendor_source_apexes = sum(1 for domain in domestic if matcher.matches(domain))

    return {
        "suffix_patterns": len(suffix_rules),
        "covered_source_domains": len(domestic),
        "vendor_source_apexes_relying_on_policy_priority": vendor_source_apexes,
        "suffix_patterns_overlapping_vendor_rules": len(overlapping_suffixes),
        "uncovered_source_domains": 0,
        "invalid_patterns": 0,
        "duplicate_patterns": 0,
        "requires_vendor_policy_before_fallback": True,
    }

def main():
    print("Resolving pinned upstream revisions...")
    dnsmasq_revision = get_revision(DNSMASQ_API)
    sukka_revision = get_revision(SUKKA_API)
    dnsmasq_url = DNSMASQ_URL.replace("/master/", f"/{dnsmasq_revision}/")
    sukka_url = SUKKA_URL.replace("/master/", f"/{sukka_revision}/")

    print("Fetching dnsmasq-china-list at " + dnsmasq_revision)
    dnsmasq_text = fetch(dnsmasq_url)
    print("Fetching Sukka DOMESTICS at " + sukka_revision)
    sukka_text = fetch(sukka_url)

    domestic = parse_dnsmasq(dnsmasq_text)
    vendor_mappings = parse_vendor_mappings(sukka_text)
    vendor = sorted({
        pattern
        for mapping in vendor_mappings
        for pattern in mapping["patterns"]
    })
    vendor_names = [mapping["name"] for mapping in vendor_mappings]
    vendor_overlap_validation = validate_vendor_mapping_overlaps(vendor_mappings)
    vendor_ruleset_outputs = write_vendor_rulesets(vendor_mappings)
    result = subtract_domains(domestic, vendor)
    if not result:
        raise ValueError("Resulting fallback domain set is empty")
    validation = validate_result(domestic, vendor, result)

    full_result = full_domain_patterns(domestic)
    full_validation = validate_full_result(domestic, vendor, full_result)

    OUT.write_text(
        "# Generated automatically; do not edit manually.\n"
        + "\n".join(result) + "\n",
        encoding="utf-8",
    )
    OUT_FULL.write_text(
        "# Full domestic coverage; vendor-specific nameserver policies must be placed first.\n"
        + "\n".join(full_result) + "\n",
        encoding="utf-8",
    )
    metadata = {
        "sources": {
            "dnsmasq_china_list": {
                "url": dnsmasq_url,
                "commit": dnsmasq_revision,
                "parsed_domains": len(domestic),
            },
            "sukka_surge_domestics": {
                "url": sukka_url,
                "commit": sukka_revision,
                "vendor_mappings": vendor_names,
                "parsed_vendor_patterns": len(vendor),
                "vendor_dns_mappings": vendor_ruleset_outputs,
                "vendor_overlap_validation": vendor_overlap_validation,
            },
        },
        "result": {
            "domain_patterns": len(result),
            "validation": validation,
            "subtraction": "conservative static difference; overlapping suffix trees are narrowed to exact source apexes",
            "full_coverage_patterns": len(full_result),
            "full_coverage_validation": full_validation,
            "full_coverage_strategy": "include all domestic suffixes and place vendor nameserver-policy rules before this provider",
        },
    }
    META.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "input_domains": len(domestic),
        "vendor_mappings": len(vendor_names),
        "vendor_patterns": len(vendor),
        "vendor_rulesets": len(vendor_ruleset_outputs),
        "vendor_exact_overrides": vendor_overlap_validation["cross_vendor_exact_overrides"],
        "output_patterns": len(result),
        "full_coverage_patterns": len(full_result),
        "full_coverage_vendor_overlap_patterns": full_validation["suffix_patterns_overlapping_vendor_rules"],
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("ERROR:", error, file=sys.stderr)
        raise
