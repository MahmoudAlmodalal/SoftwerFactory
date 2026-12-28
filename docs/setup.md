# AgentC · التثبيت المحلي والتشغيل | Local setup and review

## العربية

يعمل المثبّت على Linux مع Python 3.10 أو أحدث وPyYAML ودعم الروابط الرمزية. استخدم نسخة موثوقة من المصنع ومجلداً مستقلاً لكل عميل. أغلق جلسات التحرير أثناء التثبيت. افتح الطرفية في جذر المصنع، واستبدل المسار بمجلد موجود، فارغ للمشروع الجديد أو نسخة عمل للمشروع القائم. تجنّب المجلد المنزلي وجذر المصنع نفسه.

```bash
P="/path/to/client"
python3 setup_agentc.py --project "$P"
python3 setup_agentc.py --project "$P" --apply
python3 setup_agentc.py doctor --project "$P"
```

1. توقّف بعد أول أمر معاينة وراجع `changes` لمعرفة الملفات والروابط التي ستُنشأ أو تُزال. إذا كان القسم فارغاً، راجع `required` للتمييز بين تعذّر التغيير وعدم الحاجة إليه. إن غابت PyYAML جهّز بيئة Python معزولة بعد الموافقة، وثبّت الحزمة فيها عبر `python3 -m pip install 'PyYAML>=6,<7'`. لا ينزّل المثبّت شيئاً. اختر مضيفاً واحداً بإضافة `--host codex` أو `--host claude` لكل أمر، وإلا سيُنشئ الرابطين معاً.
2. نفّذ الأمر مع `--apply` عند الموافقة فقط. تنسخ العملية المهارة والكتالوج والحزم وأدوات العرض إلى `.agentc/setup-…`، وتربط المضيفين بالنسخة نفسها عبر `.agentc/current`. لا تعدّل الإعدادات العامة. استبعد بيانات العميل في `.agentc/` من النشر.
3. راجع تقرير `doctor`. تعني `installed: true` سلامة ملفات النسخة والروابط، وتشير `hosts` إلى توفر أوامر المضيفين فقط. راجع `required` عند الفشل. إذا كانت أدوات `optional` ناقصة فستبقى ملفات Mermaid قابلة للتعديل ويمكنك متابعة المقابلة. راجع [أدوات الرسم](../README.md) إذا رغبت في إنشاء المعرض.
4. افتح مجلد العميل في جلسة جديدة في Codex واكتب `$agentc أريد نظام مواعيد، اسألني ثم أرني مخطط السياق`. في Claude Code ابدأ بـ `/agentc`. حدّد المستخدمين وماذا يحدث عند تعارض حجزين. لمشروع قائم، اطلب «استلم المشروع القائم واستعرض التقنيات والتعارضات قبل التعديل». راجع الأدلة وصحّح الاستنتاجات. لا تشارك أسراراً.
5. اطلب حفظ الإجابات ثم اكتب «استكمل» بعد إعادة الفتح. اختر الرسومات وراجع الحقائق قبل التوليد. افتح `brief.md` و`index.html` من أحدث مراجعة في `.agentc/discovery/revision-*/`. أضف ملاحظة واضغط **تصدير الملاحظات**، ثم أرسل الملف للوكيل لمراجعة المقترحات قبل اعتماد أي تعديل. عند غياب المعرض راجع `diagrams/*.mmd`. الموافقة على الرسم لا تسمح بتشغيل أدوات خارجية أو نشر المشروع.
6. للترقية استخدم نسخة المصنع الجديدة مع أوامر الصيانة أدناه. احتفظ بالنسخة السابقة للرجوع إليها بالأمر نفسه. عند وجود تغييرات محلية انسخها خارج مجلد النسخة أولاً. ترفض الترقية استبدال الملفات المعدّلة. الإزالة تُبقي هذه الملفات والإجابات وإعداداتك. راجع المعاينة قبل إضافة `--apply` لكل عملية.

## English

Use a trusted checkout on Linux with Python 3.10+, PyYAML and symlink support. Close active sessions during changes. In the checkout root, run the three commands above one at a time. Set `P` to a separate existing project directory, empty for a new idea or a working copy for adoption. Avoid your home and the factory checkout. If PyYAML is missing, approve and run `python3 -m pip install 'PyYAML>=6,<7'` in your chosen virtual environment. Setup downloads nothing.

1. **Preview.** Check `required`, the snapshot path and the proposed host links. The `changes` object lists paths relative to each snapshot, host links relative to the project and the operation on the current pointer. It stays empty for diagnostics, blocked actions and unchanged installations. If `directories` is false, inspect parent paths for ordinary files blocking setup. For a single host, append `--host codex` or `--host claude` to every command. The default selects both.
2. **Install.** Only add `--apply` after reviewing the preview. A single local snapshot contains the shared skill, scripts, catalog, packs and renderer. Both links use `.agentc/current`. Global settings stay untouched. Keep `.agentc/` and private answers out of published files.
3. **Check.** Run `doctor` without `--apply`. It returns success for intact installed files and links with required prerequisites. `matches_source` compares the snapshot with this checkout. Host and optional tool checks report local presence only. They do not launch hosts or validate login, tool versions or rendering. For an optional gallery, use Node 22 with zlib.crc32, Chromium and the [pinned rendering dependencies](../README.md). Missing tools leave editable Mermaid sources.
4. **Start or adopt.** Open the client folder in a fresh session. In Codex type `$agentc Interview me about a booking app and propose a context diagram`. For Claude Code start with `/agentc`. Explain who books and how simultaneous bookings should work. For an existing project ask “Adopt this existing project and show me technology evidence and conflicts before changes.” Correct assumptions and ask to save. Keep credentials out of answers.
5. **Resume and review.** Reopen the folder, invoke the skill and say “Resume”. Confirm the diagram choices and facts, then request generation. Open the latest `.agentc/discovery/revision-*/brief.md` and `index.html`, or review `diagrams/*.mmd` if rendering failed. Add a comment and click **تصدير الملاحظات** to download feedback. Ask the host to check the revision and propose edits before applying them. Diagram approval grants no permission to install other tools, execute code or deploy.

## تجربة عبر الطرفية | CLI walkthrough

Run from the checkout after setup. For Claude-only installs substitute `.claude` for `.agents`. Choose one start command. The interactive interview is in Arabic. The clinic example is for a disposable project only.

```bash
A="$P/.agents/skills/agentc/scripts/agentc.py"
python3 -B "$A" --project "$P" --interview
python3 -B "$A" --project "$P" --request "adopt existing" --save
python3 -B "$A" --project "$P" --request resume
```

لتجربة المعرض في مجلد تجريبي فارغ فقط، استخدم مثال العيادة. لا تستبدل إجابات مشروع حقيقي بالمثال.

```bash
python3 -B "$A" --project "$P" --input examples/clinic.json --diagrams context --generate
```

## الصيانة | Maintenance

```bash
python3 setup_agentc.py upgrade --project "$P"
python3 setup_agentc.py upgrade --project "$P" --apply
python3 setup_agentc.py doctor --project "$P"
```

Run upgrade from the new checkout. Keep the earlier checkout to roll back with the same commands. The switch is atomic. If interrupted, check `doctor` for the active version. A forced stop may leave inactive files. Review those manually. Upgrades refuse modified tracked files. Save edits separately before restoring originals. To remove the installation, preview and then apply the commands below. Replaced host links, edited files, extra files, project answers and settings stay in place. Empty parent directories can remain.

```bash
python3 setup_agentc.py uninstall --project "$P"
python3 setup_agentc.py uninstall --project "$P" --apply
```

## اختبار التثبيت | Setup checks

شغّل الاختبارات في نسخة المصدر الكاملة. تحقّق من نجاح حالات تصدير المعرض فعلياً، فقد يتخطّاها المشغّل عند غياب أدوات الرسم. تستخدم التجارب مساري المهارة المحليين دون استدعاء اشتراكات المضيفين. راجع [حدود الدعم والتراخيص](license-review.md).

```bash
python3 -B -m unittest discover -s tests -p test_setup.py -v
python3 -B -m unittest discover -s tests -p test_views.py -v
./agentc hosts status --json
```

In a full checkout, run the two suites with the [rendering tools](../README.md) available. Check for skipped browser tests. The installed alias test saves a synthetic brief in a fresh process, resumes via the other alias and exports feedback in an offline browser for new and existing projects. It verifies the exported revision and the retained discovery files after uninstall. Setup tests also exercise missing dependencies, a blocked directory, interrupted upgrade and preservation of modified files. Run the separate live-host review with approved host access and [subscription controls](subscriptions.md). Retain redacted results against the exact archive as described in [qualification](qualification.md).

## تأهيل الحزمة | Package qualification

استخدم `python3 qualify.py --output /path/to/new-directory` من جذر المصدر لإنشاء أرشيف واختبار تثبيت نظيف في مشروعين. لا تنشر الحزمة بهذا الأمر. تتطلب المراجعة إيصالات مستقلة مرتبطة ببصمة الأرشيف. يرفض الفحص ملفات التشغيل الإضافية بما فيها نسخ Python المخبأة. استخدم الخيار `-B` عند استدعاء Python داخل النسخة المثبتة.

Run the command above from the source checkout to produce a repeatable ZIP and a list of missing evidence. Use [the signed ledger](qualification.md) with `./agentc qualify` for a release review. The legacy lookup callback can further restrict eligible receipts. It cannot replace registry signatures. Verify host sessions, both end-to-end journeys, licenses, support scope, measured pilot and a protected skill change independently. Keep the previous archive and hash for rollback. The decision only indicates readiness for human review. Additional runtime files including bytecode block upgrade. Use Python's -B option in installed snapshots.

## Reviewing changes to AgentC itself

Run `qualify.self_update(repository, branch, revision, author=developer_id, owner=owner_id, evaluate=evaluate, review=review)` from a trusted base installation outside a disposable Git clone. Supply externally authenticated identities, branch name and the frozen head/base/candidate, policy and acceptance pins. Update the branch to include staging before starting review. Use the head as a local candidate, or a verified two-parent candidate with the same tree.

The coordinator calls `evaluate(revision)` for an independent verified five-gate report and `review(revision, changed_paths, sensitive)` for a record with reviewer, revision and verdict. Skill and pack updates need a separate owner approval. Docs need an independent review. Policy, evaluator, executable, deletion and link changes require a separate process and cannot be approved along this path. Keep both callbacks and approval records outside the candidate's write scope. The returned record is tied to the reviewed commits. Revalidate pins in the tracker at merge time. No merge or release is performed here.
