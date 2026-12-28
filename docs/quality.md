# بوابات الجودة الخمس · AC-09

يشغّل `quality.py` قرار الدمج على بيانات اختبار مسجّلة. يضع `mode=fixture` على كل نتيجة. لا يصلح التقرير لمنح دمج فعلي. لا يشغّل السكربت كود المشروع ولا المتصفح ولا المراجعين، ولا يرفع نتائج إلى GitHub.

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
