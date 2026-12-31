# Mihomo Domestic DNS Fallback

Automatically generated Mihomo domain ruleset for domestic DNS fallback.

## Output

- `cn_domain_other.mrs`: Mihomo binary domain ruleset.
- `cn_domain_other.txt`: readable source list used to compile the MRS file.

Raw URL:

`https://raw.githubusercontent.com/wzy105/mihomo-domestic-fallback/main/cn_domain_other.mrs`

## Data sources

- [felixonmars/dnsmasq-china-list](https://github.com/felixonmars/dnsmasq-china-list), using `accelerated-domains.china.conf`.
- [SukkaW/Surge](https://github.com/SukkaW/Surge), using `Source/non_ip/domestic.ts` and the `DOMESTICS` mappings (including CDN download domain arrays).

The Sukka source is licensed under AGPL-3.0. See the upstream repository for the license and notices. This project independently parses its public mapping data and records the upstream revision in each generated build.

## What the set means

The source list contains domains that dnsmasq-china-list sends to mainland DNS. Sukka's vendor DNS mappings are excluded before generating this fallback set.

Sukka mapping syntax is respected:
- `$domain`: exact domain only.
- `+domain`: subdomains only.
- unprefixed `domain`: domain and its subdomains.

The subtraction is conservative where a suffix cannot be represented without also matching a vendor-mapped subdomain. Such source suffixes are omitted rather than knowingly overlapping a vendor rule.

`DOH_BOOTSTRAP`, `DIRECTS`, and `LAN` are not treated as vendor DNS mappings.

## Use in Mihomo

Add the following under `dns.nameserver-policy`:

```yaml
  'rule-set:cn_domain_other':
    - 119.29.29.29
    - 223.5.5.5
    - system
```

And define the provider at the top-level `rule-providers` section:

```yaml
rule-providers:
  cn_domain_other:
    type: http
    behavior: domain
    format: mrs
    path: ./ruleset/cn_domain_other.mrs
    url: https://raw.githubusercontent.com/wzy105/mihomo-domestic-fallback/main/cn_domain_other.mrs
    interval: 86400
```

See the [Mihomo DNS documentation](https://wiki.metacubex.one/en/config/dns/) and [rule-provider documentation](https://wiki.metacubex.one/en/config/rule-providers/).

## Automation

GitHub Actions checks upstream sources daily and on manual dispatch. It validates and compiles the domain list with the official Mihomo CLI, and commits only when generated files change.
