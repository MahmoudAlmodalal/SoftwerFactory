# مراجعة الحزمة والتبعيات | Distribution review

قرار المراجعة المحلية هو التعليق. تتضمن الحزمة ترخيص Apache-2.0 للمصنع وحزم المجالات العشر. يصف الكتالوج أدوات خارجية يتطلب إدراج أي منها مراجعة ترخيص مستقلة. احتفظ بالحزمة السابقة وبصمتها ونسخة من بيانات المنسّق للرجوع. راجع [التأهيل](qualification.md) قبل أي قرار نشر.

## Candidate scope

T91 stays on hold pending independent verification for the exact ZIP and commit. The core includes [Apache-2.0](../LICENSE). Each of the ten pack manifests declares Apache-2.0, version 1.0.0 and a local source. Reviewers should retain applicable copyright, patent, attribution and NOTICE text, mark modified files, and verify origin and redistribution rights for contributions, templates and generated diagrams. No separate NOTICE file is supplied. See the [change history](../CHANGELOG.md) and [contribution rules](../CONTRIBUTING.md).

The 39 catalog records describe potential integrations. Only two declare per-item licenses. The other 37 have no per-item declaration. Repository labels alone cannot establish rights for those items. The ZIP ships catalog metadata and the AgentC skill. Recheck licenses and permissions before separately obtaining, installing or redistributing any catalog item, fonts, customer artifacts or subscription software.

## External components

The local Linux review compared the ZIP inventory with Python distribution metadata, npm package manifests and Debian copyright files. The versions below describe one test environment. Retain the exact environment manifests with each review.

| Use | Observed version | License or terms to verify |
|---|---|---|
| Interview and setup | Python 3.12.14, PyYAML 6.0.3 | PSF-2.0 and bundled notices, MIT |
| Evidence verification | cryptography 50.0.0 | Apache-2.0 OR BSD-3-Clause and native library notices |
| Optional gallery | Node 24.22.3, Chromium 156.0.8078.79 | MIT and BSD-3-Clause respectively, both with additional notices |
| Gallery renderer | mermaid 11.17.2, playwright-core 1.61.1 | MIT, Apache-2.0 |
| Coordinator | Git 2.56.1 | GPL-2.0-only and component notices |
| Linux isolation | libseccomp 2.6.0, bubblewrap 0.12.0 | LGPL-2.1-only, LGPL-2.1-or-later |
| Subscription sessions | Codex CLI present, Claude Code absent | Separate provider terms, access, billing and isolation controls |

The temporary npm install from the [README](../README.md) resolved 114 package entries excluding the root. Manifest labels counted 70 MIT, 33 ISC, six BSD-3-Clause, two Apache-2.0, one MPL-2.0 OR Apache-2.0 and one Unlicense. The remaining entry, khroma 2.1.0, includes MIT text in its lowercase `license` file. These packages run outside the ZIP. A fresh resolution may differ. Inspect actual package contents, embedded assets and all transitive notices before distributing any prepared environment.

## Support, rollback and acceptance

1. Follow [setup](setup.md) on Linux with Python 3.10+, PyYAML 6.x and symlinks. Offline interviews and editable Mermaid files work without gallery dependencies. Live hosts and production deployments need separate verification. The local release rehearsal covers a static site and SQLite recovery.
2. Use a clean reviewed commit. Run `python3 -B -m unittest discover -s tests -p test_evidence.py` and compare `inventory.json` to every payload file. Review its component list, untracked additions, generated content and applicable notices. Rebuilding should yield the same SHA-256 in the same toolchain. An extracted ZIP lacks Git provenance and must stay on hold.
3. Before switching releases, preserve the approved ZIP, SHA-256, source commit and a consistent operator backup. After an interrupted upgrade run `doctor`, then use the previous trusted checkout's upgrade preview and apply commands. Save local edits before restoring tracked files. Recheck both host aliases and saved answers. Follow [recovery](recovery.md) separately for application data and coordinator state.
4. Retain redacted evidence outside the checkout. Record the original T91 review and the supported scope against the final artifact. Use the [independent review process](qualification.md). Local checks cannot authorize publication.
