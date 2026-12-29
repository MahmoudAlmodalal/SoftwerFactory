# تشغيل التجارب المحلية | Supervised pilots

## تشغيل التطبيقين

استخدم بيانات وهمية فقط. افتح طرفية لكل تطبيق من نسخة موثوقة. يعرض
`plan` قائمة الملفات وبصمتها. راجع الملفات ثم استبدل قيمة `DIGEST` بالبصمة المعروضة.

```sh
./agentc demo plan clinic
./agentc demo serve clinic --digest DIGEST

./agentc demo plan exam
./agentc demo serve exam --digest DIGEST --minutes 60
```

افتح [العيادة](http://127.0.0.1:8765) و[الامتحان](http://127.0.0.1:8766).
جرّب تغيير موعد في نافذتين خاصتين مستقلتين. يبقى الحجز القديم عند تعارض
الموعد الجديد، وتُعاد تهيئة التذكير عند نجاح التغيير. لا يُسمح بالإلغاء أو
التغيير من جلسة أخرى. يدعم الامتحان طالباً تجريبياً واحداً. بعد اكتمال
تسجيل عامل الخدمة أعد تحميل الصفحة وافصل الشبكة واكتب إجابة وسلّمها.
أعد الاتصال بعد انتهاء المهلة للتأكد من الإحالة للمراجعة. ساعة الخادم هي المرجع.
تبدأ المهلة عند إنشاء القاعدة. لا تستخدم ملفات متصفح مشتركة أو بيانات شخصية.

### Health, recovery and monitoring

The server binds only to loopback. Each app has a separate private directory under
`~/.local/state/agentc-demos`. A deployment checks the reviewed source digest,
copies only bundled files, takes a pre-start backup when data exists and verifies
the service PID, app, digest and SQLite read before recording the deployment.
The deployment lock prevents a second launch or restore while active.
Stop the process with Ctrl+C. Preserve the old package and private directory.
Use the matching previous checkout to roll code back. No schema change is required.

```sh
./agentc demo health clinic
./agentc demo snapshot clinic
# Stop the app first. Use the absolute path and digest returned by snapshot.
./agentc demo restore clinic --snapshot "$SNAPSHOT" --digest "$SHA256"
```

Repeat with `exam`. Restore validates the snapshot identity, SQLite integrity
and application table, and backs up current data before switching. On refresh an
old browser receipt missing from the server becomes an editable draft.
Take a single availability sample with `./agentc demo monitor clinic --store "$STORE" --actor "$OWNER" --event "$EVENT"`.
Use the existing operator policy for the app data directory, separately authorized
for `monitor / availability / 3600`. Repeat failures on one release share an
incident. Export to GitHub needs a tracker grant and Project V2. See [monitoring](monitoring.md).

## تجربة بإشراف المالك

يبقى `run` و`resume` لمهام المشاريع تحت الحارس الصارم. أوامر `pilot`
منفصلة، ولا تقبل مسار مشروع أو نصاً حراً. لا تستخدمها مع بيانات العملاء.
تعمل من مجلد مؤقت، وتستخدم ملف حساب الأداة عند الحاجة. قد تحمل الأداة
إعداداتها وتكاملاتها العامة. تحقق من الاشتراك وعدم وجود فوترة إضافية قبل
كل موافقة. تُقاس الرموز بعد الطلب وقد تتجاوز الهدف. لا يفرض هذا المسار سقفاً مسبقاً.

```sh
./agentc hosts configure --project .
./agentc pilot plan --task clinic --agent agy:gemini-4-neon-low --json
# After reviewing this exact plan and obtaining the owner's approval
./agentc pilot run --task clinic --agent agy:gemini-4-neon-low --approve "$APPROVAL"
./agentc pilot report --json
```

تبدأ التجربة بطلب واحد. استخدم `plan` ثم `resume` بموافقة جديدة بعد ذلك.
حدّد حتى خمس مهام مختلفة بتكرار `--task`. حد المحاولة 120 ثانية، والهدف
الافتراضي 50000 رمز لكل تشغيل ويمكن تغييره بـ `--target`. تتوقف الدفعة
عند تجاوز الهدف أو رفض النتيجة أو غموض الاستهلاك. المحاولة الرابعة مرفوضة.
اختيار وكيل آخر يتطلب خطة جديدة. لا يُستدعى Claude في التجربة. مجلد السجل
الخاص هو `~/.local/state/agentc-supervised` ويحتوي على الفروق للمراجعة فقط.
لا تُطبّق الفروق تلقائياً. عند انقطاع التنفيذ حافظ على السجل ولا تكرر الطلب.

### Independent review

An independent reviewer checks the exact patch against the original contract in a
disposable environment. Use Codex to review Antigravity work and vice versa.
The owner must approve sensitive changes. A reviewer with a trusted public key
in the external [qualification keyring](qualification.md) signs compact,
sorted UTF-8 JSON using Ed25519. The envelope has `reviewer`, `signature` (hex)
and `result`. The signed result contains exactly these fields.

```json
{"schema":"agentc.pilot.v1","reviewer":"reviewer-id","task":"clinic","approval":"batch-digest","attempt":1,"suite":"suite-digest","patch":"patch-digest","verdict":"accepted","measurement":15}
```

Copy identities from the saved record. Use `accepted` or `repair` with human
seconds as the measurement. For a lost execution use `reconciled`, a null
patch when absent and independently measured tokens. A reconciliation cannot
approve a proposal. Preserve the external evidence and never store private keys
or raw model responses in the checkout.

```sh
./agentc pilot review --task clinic --approve "$APPROVAL" --receipt "$SIGNED" --verdict accepted --human-seconds 15
./agentc pilot reconcile --task exam --approve "$APPROVAL" --receipt "$FINAL" --tokens "$MEASURED"
```

### Comparison and qualification

Use the full Git checkout for benchmark inputs. Run `./agentc benchmark run --freeze --json`
and verify the five failing baselines and passing references first. The supervised
arms are `baseline`, `agentc`, `without_skill`, `with_skill` in that order.
For each arm select `ARM/routing`, `ARM/packages`, `ARM/conflicts`,
`ARM/architecture` and `ARM/menu`. Direct and planned prompts share the same
snapshot, tasks and Gemini Neon model. The planned arm uses AgentC's build
contract. The final pair isolates one fixed review instruction. Each run
gets a fresh workspace. Results stay exploratory, with unavailable monetary costs
reported as unknown. Never infer a saving or release approval from token counts.

```sh
./agentc release status --profile available-hosts --json
./agentc qualify --profile available-hosts --output ../available-hosts --json
./agentc qualify --profile original --output ../original --json
```

The separate `available-hosts.sqlite` ledger requires the same independent
signatures and owner rules as the original. Add `profile="available-hosts"`,
`hosts=["agy","codex"]` and `mode="supervised"` to both result and summary.
Use the exact groups and tasks from `qualify.profile_requirements("available-hosts")`.
AGY-01 and AGY-BASELINE replace T39 and T81 for this profile alone. The
comparison summary requires MEASURED, other groups PASS. Complete evidence
can yield SUPERVISED-REVIEW only. Original live requirements and receipts
are unchanged. Missing evidence leaves either profile on HOLD.
