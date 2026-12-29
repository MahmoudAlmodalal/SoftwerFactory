# بوابات الجودة الخمس · AC-09

عند تشغيله من الطرفية، يشغّل `quality.py` قرار الدمج على بيانات اختبار مسجّلة. يضع `mode=fixture` على كل نتيجة. لا يصلح التقرير لمنح دمج فعلي. لا يشغّل السكربت كود المشروع ولا المتصفح ولا المراجعين، ولا يرفع نتائج إلى GitHub.

## قبل التطوير

ضع ملفي العقد والدليل في مجلد خاص بالمقيّم خارج مساحة كتابة المطوّر. يرفض السكربت المسارات التي تشير إلى داخل المشروع. يتولى المشغّل عزل الصلاحيات وتوثيق الهويات وتثبيت بصمة العقد في سجل موثوق قبل العمل. يكشف للمطوّر فقط `requirements`. هذا مثال عقد لحجز متزامن.

```json
{
  "developer":"worker", "evaluator":"tester", "workflow":"pilot",
  "platform":"web", "risks":[], "exemptions":{}, "preview":false,
  "requirements":{"R1":"ينجح حجز واحد عند التزامن"},
  "cases":[{"requirement":"R1","data":"synthetic-room","before":[201,201],
            "reference":[201,409],"expected":[201,409]}]
}
```

```bash
python3 skills/agentc/scripts/quality.py --project "$PROJECT" --contract "$PRIVATE/contract.json" freeze
```

يتطلب كل شرط حالة على الأقل. يجب أن تختلف النتيجة السابقة عن المتوقع وتطابقه نتيجة الحل المرجعي. احتفظ بقيمة `acceptance` في `PIN`. تشمل البصمة الحالات والأدوار والإعفاءات. لا يثبت السكربت ترتيب التنفيذ الزمني.

## تقييم نسخة الدمج المرشحة

يملأ المقيّم قيم `revision` الفعلية في الدليل، ويتحقق المشغّل منها بشكل مستقل بتمرير القيم الحالية في سطر الأوامر. تمثل `candidate` بصمة نسخة الدمج المرشحة. تحمل الحزمة بأكملها مراجعة واحدة تشمل جميع الفحوص والمراجعين.

```json
{
  "revision":{"head":"HEAD_SHA","base":"BASE_SHA","candidate":"MERGE_SHA","policy":"v1","acceptance":"PIN"},
  "evaluator":"tester", "outcomes":[[201,409]], "page_errors":[],
  "checks":{
    "format":"passed","lint":"passed","types":"passed","build":"passed",
    "unit":"passed","integration":"passed","regression":"passed",
    "secrets":"passed","dependencies":"passed","journey":"passed",
    "browser":"passed","accessibility":"passed","performance":"passed"
  },
  "reviews":{"combined":{"session":"reader","verdict":"approved","findings":[]}}
}
```

```bash
python3 skills/agentc/scripts/quality.py --project "$PROJECT" --contract "$PRIVATE/contract.json" evaluate \
  --evidence "$PRIVATE/evidence.json" --head "$HEAD_SHA" --base "$BASE_SHA" \
  --candidate "$MERGE_SHA" --policy v1 --acceptance "$PIN" --attempt 1
```

- اقرأ `merge_allowed` من JSON. نجاح أمر القراءة وحده لا يعني نجاح الفحوص. يُحظر الدمج عند اختلاف النسخة أو غياب دليل إلزامي. تعيد البوابات `code` و`tests` و`security` و`acceptance` و`product` النتائج في `gates` وأسماء الفحوص المتعثرة في `failed`.
- يمرّر المنسق رقم المحاولة من عداد المهمة المشترك بما فيه المحاولة الأولى. الفشل يعيد `repair` ثم `escalate` في الثالثة. لا يحفظ السكربت العداد ولا يطلق إصلاحات.
- يقارن المقيّم `outcomes` بترتيب الحالات. يختبر `scan` الاختياري علامة وهمية `AGENTC_TEST_SECRET=` دون نشر قيمتها. يلزم أيضاً دليل فحص الأسرار والتبعيات.
- يُسمح بسبب علني غير فارغ في `exemptions` لكل فحص غير منطبق من `types, build, integration, accessibility, performance, dependencies`. تتطلب المنصات `web, cli, mobile, desktop, api` على الترتيب فحص `browser, command, device, desktop, request`. يلزم سجل `page_errors` فارغ للويب.
- عند `preview=true` يجب أن يسجل دليل `preview` القيم `isolated, available, redacted, removed` جميعها صحيحة وبصمة `screenshot_sha256` من ٦٤ خانة سداسية صغيرة. يتحقق السكربت من الإقرار وصيغة البصمة فقط. إنشاء المعاينة وتنقيح الصورة وإزالتها مسؤولية المزوّد الخارجي.
- تبدأ المراجعات بعد الفحوص الآلية. يتطلب `full` جلستي `spec` و`code`، ويتطلب `pilot` جلسة `combined`. يضيف `auth` أو `access` في `risks` مراجع `security` ويضيف `ui` مراجع `ux`. حدّد المخاطر من التغيير قبل تثبيت العقد. يجب تمييز الجلسات عن بعضها وعن المطوّر والمقيّم.
- تتضمن كل ملاحظة `requirement` و`kind`. لا يمنع `advice` النجاح. يحتاج `blocker` إلى `evidence` و`reproduce`، وإلا تُرفض المراجعة الناقصة. يظهر في التقرير الدور ومعرّف الشرط فقط.

لإعادة تجربة الحالات الاصطناعية شغّل `python3 -m unittest discover -s tests -p test_quality.py`.

## Operator execution API

The CLI above only reads fixtures. Use an authenticated evaluator outside
the checkout for actual checks.

1. Call `quality.seal(policy, contract, before, reference, provider)` before
   dispatch. Use distinct immutable source IDs. The operator's provider runs
   each hidden scenario on both versions. Store the returned acceptance digest
   in the approved task. Expose only the requirements to the worker.
2. Call `quality.verify(policy, revision, attempt, provider)` with the current
   five revision fields and the coordinator's attempt counter. This runs
   applicable checks, verifies outcomes and collects independent reviews
   only after automated success. Pass the returned report directly to the
   trusted publisher. On any provider exception withhold approval and
   reconcile usage before retrying.
3. The operator supplies a service with authenticated `identity`,
   `current()` returning the trusted five revision fields,
   `scenario(source, requirement_id, data)` returning observed outcomes,
   `check(candidate, name)` returning literal True on success, and
   `review(candidate, role, requirements)` returning an independent review
   as in the example. For web supply `page_errors(candidate)`. When required,
   `preview(candidate)` is a context manager with an `isolated` flag,
   `redacted_screenshot()` returning image bytes and a `removed` flag
   after cleanup. Never load the service from project code.
4. For single-process checks, `quality.isolated_check(files, command, timeout)`
   runs a command against a disposable copy of exact file bytes. The provider
   is responsible for obtaining the candidate by SHA, keeping hidden inputs
   outside the worker, enforcing cost reservations, and using suitable
   isolated browser, device or build services for multi-process checks.

The test provider simulates reviews and browser evidence. Live GitHub
publication, independent model sessions and production browser services
require separately authorized integrations.

### Offline Chromium smoke

`web_preview.SyntheticBrowser(provider, "working")` wraps a synthetic
provider for the named built-in reservation page. The candidate ID is
`synthetic-working`. Use `"broken"` and `synthetic-broken` to exercise the
runtime exception and console error. No user URLs or HTML are accepted.
Chromium's sandbox stays enabled, the context is offline, and the screenshot
masks the guest's name. The provider discards the image on preview exit.
Its report stays in fixture mode and cannot authorize GitHub publication.

With Chromium, Node and the README's playwright-core installed, run

```sh
AGENTC_BROWSER_TEST=1 python3 -B -m unittest discover -s tests -p test_web_preview.py
```

### Local Git evaluator

Use `quality_provider.LocalProvider` for regular-file CLI or API candidates
that fit the Linux single-process jail. Give the evaluator a private, trusted
Git mirror containing the baseline, known-good reference, and proposed merge.
Use full commit IDs. The provider reads raw Git blobs, ignores dirty worktree
files and rejects links, submodules, trees over 4096 files or 32 MiB, and
merge commits whose ordered parents differ from the current base and head.
Each command receives a fresh copy with executable bits preserved.

```python
from quality_provider import LocalProvider
import quality

# These inputs and callbacks are supplied by the authenticated evaluator.
provider = LocalProvider(mirror, evaluator_id, current_revision, commands,
                         scenario, lookup_review, timeout=10)
public = quality.seal(policy, contract, baseline_sha, reference_sha, provider)
# Store public["acceptance"] in the plan and trusted revision source before work.
# Once the merge commit is present in the mirror, evaluate one approved attempt.
report = quality.verify(policy, current_revision(), attempt, provider)
```

- Instantiate a provider per evaluation. `current_revision()` reads the five
  trusted revision fields independently at the start and end of verification.
  Do not derive approval pins, tools or commands from the candidate.
- `commands` maps applicable check names to operator-approved argument lists
  with absolute executable paths, for example
  `{"command": ["/usr/bin/python3", "-I", "-S", "app.py"]}`. Missing checks
  fail. A CLI exit code alone does not supply the required journey,
  code, test, security and independent acceptance evidence. Set the operator's
  policy revision to bind the check definitions and evaluator configuration.
- `scenario(files, requirement, data)` receives a copy of the exact path-to-bytes
  mapping. Use trusted data readers or an independent isolated evaluator.
  Never import or execute candidate modules in the coordinator. Do not send
  private expected results or case data to the candidate process.
- `lookup_review(revision, role, requirements)` retrieves a prior independent
  decision from a trusted source. Return the review fields above with the
  exact `revision` and `role`. A missing reviewer, stale decision, mismatched
  role or reused session blocks acceptance. The callback authenticates the
  reviewer. This provider does not start review sessions.
- Browser diagnostics and preview lifecycle evidence require a separate
  provider. Missing evidence blocks approval. Use `fixture_only=True` for
  synthetic exercises so the report cannot be published as verified.
  A missing object, unsafe tree or evaluator error aborts verification. Do
  not publish a successful check after an exception.

Run `python3 -B -m unittest discover -s tests -p test_quality_integration.py`
for disposable Git merge tests with isolated commands and synthetic reviews.

## فحص مرشّح Git من الطرفية

```sh
./agentc quality verify --project "$PROJECT" --store "$STORE" --actor "$ACTOR" --task T51 --json
```

ينفّذ هذا الفحص أوامر حقيقية في عزل Linux على نسخة منفصلة من ملفات مرشّح الدمج لكل
فحص. تُقرأ الخطة وفحوص القبول والمراجعات من مخزن المنسق الخاص. التقييم المحلي
لا ينشر إلى GitHub ولا يمنح إذن الدمج. يعيد الأمر الرمز صفر عند نجاح الفحوص،
و١ عند فشل بوابة أو تغيّر نسخة، و٢ عند تعذّر التنفيذ. احذف `--json` للتقرير العربي.
استخدم `Handoff.verify` عند الحاجة إلى نسخة GitHub الحالية وأدلة المراجعة الحية.

The coordinator authenticates the actor, fixes the project and store, and owns
a private (0700) Git mirror outside the project. Before dispatch, use
`quality.seal` with `LocalProvider(..., scenario=quality_cli.file_scenario)`.
This reader supports a UTF-8 file case with data `{"path":"message.txt"}`
or a top-level JSON value with `{"path":"settings.json","key":"capacity"}`.
A file or key can be absent from the baseline. The reference and candidate
must contain it, even when its expected JSON value is `null`. Reports include
public exemption reasons and review roles with requirement IDs. Private
observations and reproduction steps stay in the coordinator store.
For behavioral acceptance, device or browser evidence use a dedicated provider.
The CLI cannot substitute a check command for a browser's page error log or preview.

After fetching and independently checking the mirror, the trusted coordinator
writes one plan to its vault. Use the actual task counter, current policy,
sealed acceptance pin and authenticated independent review rows described above.
Never import arbitrary commands, attempts, review rows or identities from the worker.

```python
import json
from quality_cli import verify_scope

task = "T51"
plan = dict(
    mirror=str(mirror), evaluator=evaluator_id, attempt=attempt,
    revision=revision, checks=commands, reviews=reviews_by_role, timeout=10,
    refs=dict(base="refs/heads/staging", head="refs/heads/feat/T51",
              candidate=f"refs/pull/{pr_number}/merge"),
)
path = policy.vault / f"quality-{task}.json"
with path.open("x", encoding="utf-8") as stream:
    json.dump(plan, stream)
# After independent owner approval of this exact plan
policy.approve(actor, *verify_scope(task, plan))
```

Use a single coordinator writer and archive the prior plan before replacing it.
Each change to the plan requires a matching approval. The CLI reads the named
refs, rechecks policy, approval and plan before and after evaluation, and
requires ordered parents of the pinned candidate. It only runs local checks.
It does not start a repair, allocate another attempt or change subscription budgets.

### معاينة موقع التسليم الثابت

لعقد ويب مع `preview=true` وموارد Chromium وPlaywright المذكورة أعلاه،
أضف هذا الحقل إلى الخطة **قبل** اعتماد بصمتها.

```python
plan["static_preview"] = dict(index_sha256=approved_page_sha256, version=2)
```

يقرأ `StaticBrowser` ملف `handover/index.html` من كائن Git المثبّت للمرشّح.
يجب أن يطابق بصمة الصفحة المعتمدة، وألا يتجاوز ٢٥٦ كيبيبايت وأن يلتزم
ببنية HTML النصية في [دليل التشغيل](operations.md). يعمل Chromium في سياق
مؤقت مع عزل المتصفح ومنع الشبكة وJavaScript الخاص بالصفحة. يفحص ظهور
عنوان الإصدار وأخطاء الصفحة وسجل المتصفح، ويخفي النصوص قبل التقاط الصورة.
يُحتفظ ببصمة الصورة وحدها بعد إغلاق المعاينة. لا تُعفي هذه المعاينة من
فحوص الرحلة وإمكانية الوصول والأداء. تحتاج التطبيقات التفاعلية إلى مزوّد
مستقل. لا تُقبل روابط عامة أو صفحة تُقرأ من نسخة العمل القابلة للتعديل.
