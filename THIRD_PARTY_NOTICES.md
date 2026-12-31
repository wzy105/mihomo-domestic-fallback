# Third-party data and license notices

This repository's generated domain rulesets are built from data maintained by the upstream projects listed below. The source data is transformed into Mihomo domain rules; it is not a verbatim copy of either upstream repository.

## 1. dnsmasq-china-list

- Project: https://github.com/felixonmars/dnsmasq-china-list
- Source file: `accelerated-domains.china.conf`
- Pinned source revision used for the recorded build: `cec9ce1eb38bc8feced1282cf494a82e4e8b1e5f`
- Source URL: https://raw.githubusercontent.com/felixonmars/dnsmasq-china-list/cec9ce1eb38bc8feced1282cf494a82e4e8b1e5f/accelerated-domains.china.conf
- Copyright notice reproduced from the upstream LICENSE:

  Copyright © 2013 Felix Yan <felixonmars@archlinux.org>

- Upstream license: [WTFPL Version 2](https://github.com/felixonmars/dnsmasq-china-list/blob/master/LICENSE)
- License text: https://www.wtfpl.net/txt/copying/

The source file is parsed and its domain entries are converted into Mihomo domain rules. The generated files are therefore transformed data derived from this source, not the original dnsmasq configuration.

## 2. SukkaW/Surge

- Project: https://github.com/SukkaW/Surge
- Source file: `Source/non_ip/domestic.ts`
- Source symbol used: `DOMESTICS`
- Pinned source revision used for the recorded build: `f65116241954013f67975cd347f4fd9082cc5317`
- Source URL: https://raw.githubusercontent.com/SukkaW/Surge/f65116241954013f67975cd347f4fd9082cc5317/Source/non_ip/domestic.ts
- Upstream license declared by the project: [GNU Affero General Public License v3.0 (AGPL-3.0)](https://github.com/SukkaW/Surge/blob/master/LICENSE)
- License text: https://www.gnu.org/licenses/agpl-3.0.txt

This repository extracts the domain-pattern data and DNS endpoint mappings from the `DOMESTICS` object, including its `cdn_download_domains` and `cdn_download_domains_global` arrays. It converts the source's exact-domain, subdomain-only, and apex-plus-subdomains notation into Mihomo rules. It does not copy the original TypeScript implementation.

## Modifications and provenance

- The upstream inputs are pinned to the commit IDs recorded in `sources.json`; generated outputs are refreshed by the GitHub Actions workflow.
- Domain patterns are parsed, normalized, classified by vendor, and compiled into Mihomo `.mrs` providers. This is a transformed extraction, not a verbatim mirror.
- The repository's generated outputs should be read together with this notice and the upstream license terms. The source projects retain their respective copyrights and licenses.
- No project-wide license is declared here. The upstream sources have different licenses, and this notice does not relicense upstream material or decide the legal status of every transformed data file.

If you redistribute these generated files, retain this notice and review the linked upstream license texts and their applicable conditions. This notice is informational and is not legal advice.
