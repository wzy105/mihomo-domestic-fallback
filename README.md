# Mihomo Domestic DNS Fallback

Automatically generated Mihomo domain ruleset for domestic DNS fallback.

## Output

- `cn_domain_other.mrs`: Mihomo binary domain ruleset.
- `cn_domain_other.txt`: readable source list used to compile the MRS file.
- `sources.json`: upstream commit revisions and generation statistics.

Raw URL:

`https://raw.githubusercontent.com/wzy105/mihomo-domestic-fallback/main/cn_domain_other.mrs`

## Data sources

- [felixonmars/dnsmasq-china-list](https://github.com/felixonmars/dnsmasq-china-list), using `accelerated-domains.china.conf`.
- [SukkaW/Surge](https://github.com/SukkaW/Surge), using `Source/non_ip/domestic.ts` and `DOMESTICS` mappings, including CDN download domain arrays.

The project records upstream commit revisions in `sources.json`. The upstream repositories declare these licenses:
- [dnsmasq-china-list: WTFPL v2](https://github.com/felixonmars/dnsmasq-china-list/blob/master/LICENSE)
- [SukkaW/Surge: GNU AGPL v3](https://github.com/SukkaW/Surge/blob/master/LICENSE)

This project consumes the upstream domain and mapping data as inputs; it does not copy the original TypeScript source file. Review the upstream license files when redistributing or modifying generated data.

## Matching and subtraction

The domestic input is the domain list sent to mainland DNS by dnsmasq-china-list. Sukka vendor DNS mappings are removed before producing the fallback set.

Sukka mapping notation is respected:
- `$domain`: exact domain only.
- `+domain`: subdomains only.
- unprefixed `domain`: domain and its subdomains.

The generator also includes `cdn_download_domains` and `cdn_download_domains_global`. It does not mix in `DOH_BOOTSTRAP`, `DIRECTS`, or `LAN`.

Subtraction is conservative: if any vendor rule intersects a dnsmasq suffix tree, a broad fallback suffix is not emitted. The source apex is retained as an exact rule only when that apex itself is not vendor-mapped. Nested source entries are evaluated independently. This may omit some domestic subdomains, but avoids knowingly overlapping vendor DNS mappings.

## Complete-coverage alternative

The generator also publishes:

- `cn_domain_full.mrs`: a minimal suffix cover of **all** domains in dnsmasq-china-list, with no static subtraction of Sukka vendor mappings.
- `cn_domain_full.txt`: its readable source list.

This is the recommended approach when complete domestic coverage is more important than making the fallback provider itself a disjoint set. It intentionally overlaps vendor rules inside the provider. The overlap is resolved at runtime by ordered `dns.nameserver-policy`: vendor-specific DNS entries must appear before `rule-set:cn_domain_full`, so the first matching vendor policy wins; the full domestic provider catches the remaining domestic names.

Mihomo v1.19.36 preserves the YAML `nameserver-policy` key order and checks the parsed policies in sequence. The repository's workflow runs a live DNS test with two local mock resolvers: an overlapping vendor domain must reach the vendor resolver, while an unclassified domestic sibling must reach the fallback resolver.

The original `cn_domain_other.mrs` remains available as a conservative, statically non-overlapping alternative. It can omit unlisted siblings beneath a domain tree that intersects a vendor rule.

## Use in Mihomo

Add this under the top-level `rule-providers` section:

```yaml
rule-providers:
  cn_domain_full:
    type: http
    behavior: domain
    format: mrs
    url: https://raw.githubusercontent.com/wzy105/mihomo-domestic-fallback/main/cn_domain_full.mrs
    interval: 86400
```

Then add this under `dns.nameserver-policy` **after all vendor-specific policies and before broader China policies**:

```yaml
nameserver-policy:
  # Keep existing Sukka vendor DNS policies above this entry.
  'rule-set:cn_domain_full':
    - 119.29.29.29
    - 223.5.5.5
    - 'system://'
  # Keep any broader cn policy below this entry.
```

The older `cn_domain_other` provider is still available for a static non-overlapping set, but may omit siblings as described above.


See the [Mihomo DNS documentation](https://wiki.metacubex.one/en/config/dns/) and [rule-provider documentation](https://wiki.metacubex.one/en/config/rule-providers/).

## Automation

GitHub Actions checks upstream sources daily and on manual dispatch. It runs parser tests, generates the domain list, compiles it with the official Mihomo CLI, converts the MRS back to text for a round-trip validation, and commits only when generated files change.
