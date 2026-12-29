# تأهيل AgentC | Release qualification

شغّل الأوامر من نسخة المصنع الكاملة على Linux. لا يتصل التأهيل بالمضيفين أو GitHub ولا ينشر الحزمة. يشغّل أمر التأهيل تجربة محلية باستخدام مجلدات مؤقتة، ويُبقي الإصدار معلّقاً إن تعذّر إثبات أي شرط. اختيار مسار خارج المستودع يحافظ على نسخة مصدر نظيفة. احتفظ بالإصدار السابق ومخزن المنسّق المطابق له قبل الترقية. راجع [خطوات الرجوع](setup.md) و[استعادة البيانات](recovery.md).

```sh
./agentc doctor --json
./agentc hosts status
./agentc release status --json
./agentc qualify --output ../candidate --json
```

- `HOLD` يعني بقاء متطلبات. تعرض `pending` أسماء المجموعات الناقصة. يخرج `qualify` بالرمز 1 عند التعليق و2 عند تعذّر الفحص. تبقى الحزمة المحلية متاحة عند التعليق.
- `READY-FOR-REVIEW` يطلب مراجعة بشرية فقط. الأوامر التشخيصية تعرض القرار دون تغيير حالة الإصدار. لا تعتمد على رمز خروجها لإجازة الدمج.
- سجل التأهيل مستقل عن سجل التغطية المحلي. يعرض `verified_tasks` المهام التي تشملها الإيصالات الموثقة لهذه النسخة فقط. لا تُضف نواتج الاختبارات المحلية بصفتها تجارب حيّة.

## Operator procedure

The default profile is `original`. See [supervised pilots](pilots.md) for
the independent `available-hosts` evidence ledger. Neither profile publishes a release.

Use a reviewed checkout with a clean Git worktree and trusted system Git at `/usr/bin/git`. Run as the dedicated coordinator user, with the factory and evidence directory outside all worker write scopes. Use an isolated trusted Python environment. The installed client snapshot supports interviews. Run distribution commands from the full checkout. An unpacked ZIP can rehearse and be installed, but lacks Git provenance. Use `sh agentc` if the unpacker drops executable permissions.

Install the optional Python package `cryptography>=41` in the coordinator environment to verify Ed25519 signatures. Provision a private directory named `.agentc-qualification` in the coordinator's OS account home (mode 0700), with a private `keys.json` (0600). The CLI will not provision trust. The keyring maps `author` and `reviewer` separately to canonical lower-case account IDs and their 32-byte public keys in hex. One example shape is `{"author":{"runner":"<hex>"},"reviewer":{"alice":"<hex>"},"owner":"alice"}`. Bind distinct keys to independently authenticated people or services. Keep signing keys out of the checkout, CLI and worker environment. For protected updates, set `owner` to the designated reviewer's account ID. Without this field, protected update receipts are rejected. Changing the owner invalidates prior protected update receipts from other reviewers. Revoke a key by removing its entry. All signatures are rechecked on read.

1. Freeze a tested clean commit and the exact ZIP SHA-256 from `release status`. The constants `qualify.REQUIREMENTS` and `qualify.TASKS` define checks and ordered tasks for each of the five groups. Run the full regression suite, the approved live sessions, both project journeys and the controlled comparison. Verify that a measured 20-run comparison supports advancement, including measured costs. Check independent owner decisions and the protected update rollback.
2. For each group archive the original, redacted evidence securely. Create a UTF-8 JSON summary with exactly `mode` (live), `commit`, `digest`, `requirement`, `tested_at` (UTC, YYYY-MM-DDTHH:MM:SSZ), `decision` (ADVANCE for subscription-benchmark, PASS otherwise), and `artifacts` mapping every task ID of the group to its evidence SHA-256. The signed summary contains hashes only. The independent reviewers must inspect the original artifacts and provenance. The ledger cannot discover false claims made jointly by both signers.
3. Prepare a result object with the same first five fields, `schema` set to `agentc.evidence.v1`, `author` and `reviewer` IDs, `report_sha256` of the exact summary file bytes, `tasks` from TASKS and `checks` mapping every required check to JSON true. Each party independently signs `evidence.canonical(result)`. Send the coordinator an envelope with the object under `result` and hex signatures under `author` and `reviewer`.
4. Run `./agentc qualify --record envelope.json summary.json --json` for each pair outside the checkout. Check `recorded` and `pending`. Duplicate groups for a revision and archive, reused reports, partial results, stale pins, future dates, fixtures and self-review fail closed. Retain the ledger, original evidence, keyring and the previous unmodified ZIP under operator control. Never restore trust from a worker snapshot. Rebuild and rerun after any input change.

## Distribution review

The archive includes the Apache-2.0 license, documentation, local skill, catalog, pack manifests and renderer source. The inventory lists each payload file hash and external runtime requirements. External runtimes, subscription tools and optional gallery dependencies are installed separately. Preserve copyright notices, applicable NOTICE terms and notices of modifications. Review catalog and template provenance, any redistributed third-party content, fonts and generated output before distribution. Verify actual deployed versions and transitive licenses separately. A candidate name, passing tests or an inventory alone cannot satisfy license review.

### Checking the factory repository

For the factory's own reviewed Git mirror only, the trusted evaluator can pass `factory_aliases=True` to `quality_provider.LocalProvider`. This checks the exact two Git symlink blobs for the host aliases and requires the canonical skill source. The evaluator never follows or materializes links. Commands running inside the isolated snapshot inspect `skills/agentc/SKILL.md` directly. Exercise installed aliases separately through setup. Ordinary project checks still reject every symlink. Review the evaluator change independently before enabling this mode.

Bind the alias setting, mirror and check commands to the approved policy revision. Any change requires resealing before review.

For a local rehearsal with `./agentc quality verify`, add `factory_aliases: true` to the coordinator's JSON plan before computing the approval scope. Use the same setting for sealing the contract. Changing this flag invalidates the prior approval. Keep this option off for ordinary projects. See [quality verification](quality.md) for the plan and role constraints.

### تجربة تحديث المهارة T90

فحصنا التعديل `eee11d5` فوق `a491a6c` في مستودع مؤقت. يضيف التعديل إرشادات استئناف المقابلة دون منح صلاحية استئناف التنفيذ. نجحت البوابات الخمس على مرشح دمج محلي بمراجعات اختبارية. بقي `merge_allowed=false` ورفض فاحص التحديث استخدام التقرير المحلي كتفويض. عند جعل كاتب التعديل مراجعاً للمواصفة رفضت بوابة القبول النتيجة. بعد إعادة الفرع إلى نسخته الأولى عاد محتوى المهارة الأصلي وأصبح التقرير قديماً. يعيد الاختبار التالي تمرين الحالات بمدخلات اصطناعية في نسخة المصدر.

```sh
PYTHONPATH=tests python3 -B -m unittest -v test_quality_cli test_self_update
```

تحتاج الموافقة الحيّة إلى مراجع مخوّل وإثباتات مرتبطة بالنسخة النهائية. راجع [تجربتي التسليم](journey-validation.md) و[مراجعة التراخيص](license-review.md) قبل تجهيز أدلة الإصدار.
