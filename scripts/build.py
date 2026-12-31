#!/usr/bin/env python3
"""Build Mihomo domestic DNS fallback rules from pinned-format upstream sources."""

import ast
import json
from bisect import bisect_left
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "cn_domain_other.txt"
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
    try:
        data = json.loads(fetch(url))
        return data[0]["sha"] if data else "unavailable"
    except Exception:
        return "unavailable"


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


def parse_vendor_patterns(source):
    marker = source.find("export const DOMESTICS")
    if marker < 0:
        raise ValueError("DOMESTICS declaration not found")
    object_start = source.find("{", marker)
    object_end = matching_brace(source, object_start, "{", "}")
    body = source[object_start + 1:object_end]
    entries = list(re.finditer(r"(?m)^  ([A-Z][A-Z0-9_]+):\s*\{", body))
    patterns = set()
    mapping_names = set()

    for entry in entries:
        mapping_names.add(entry.group(1))
        brace_start = body.find("{", entry.start())
        brace_end = matching_brace(body, brace_start, "{", "}")
        mapping = body[brace_start + 1:brace_end]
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
        raise ValueError("No vendor DNS domains parsed")
    return sorted(patterns), sorted(mapping_names)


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


def main():
    print("Fetching dnsmasq-china-list...")
    dnsmasq_text = fetch(DNSMASQ_URL)
    print("Fetching Sukka DOMESTICS mappings...")
    sukka_text = fetch(SUKKA_URL)

    domestic = parse_dnsmasq(dnsmasq_text)
    vendor, vendor_names = parse_vendor_patterns(sukka_text)
    result = subtract_domains(domestic, vendor)
    if not result:
        raise ValueError("Resulting fallback domain set is empty")

    OUT.write_text(
        "# Generated automatically; do not edit manually.\n"
        + "\n".join(result) + "\n",
        encoding="utf-8",
    )
    metadata = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": {
            "dnsmasq_china_list": {
                "url": DNSMASQ_URL,
                "commit": get_revision(DNSMASQ_API),
                "parsed_domains": len(domestic),
            },
            "sukka_surge_domestics": {
                "url": SUKKA_URL,
                "commit": get_revision(SUKKA_API),
                "vendor_mappings": vendor_names,
                "parsed_vendor_patterns": len(vendor),
            },
        },
        "result": {
            "domain_patterns": len(result),
            "subtraction": "conservative; overlapping suffix trees are narrowed to exact source apexes",
        },
    }
    META.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "input_domains": len(domestic),
        "vendor_mappings": len(vendor_names),
        "vendor_patterns": len(vendor),
        "output_patterns": len(result),
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("ERROR:", error, file=sys.stderr)
        raise
