# تشغيل AgentC Studio

تعمل اللوحة على جهاز المشغّل. شغّل `./agentc studio --project .` من جذر المصنع أو `python3 <skill-dir>/scripts/agentc.py studio --project <target>` بعد التثبيت. افتح الرابط الكامل على جهازك ولا تشاركه. يستطيع حامل الرابط من حساب الجهاز إدارة الأذونات. أوقف الخادم بعد إنهاء المحاولات. إعادة تشغيله تعيد فتح سجل العمل.

## أول مهمة من الرئيسية

1. اكتب المطلوب في **المهمة**. اختر الوكيل والنموذج وحدّ التوكنز، ثم افتح **اختيار الملفات** وحدّد الملفات المسموح بتعديلها. يقتصر الاختيار على الملفات الموجودة داخل المشروع ويستبعد الروابط ومجلدات البناء والأسماء الحسّاسة.
2. استخدم **حفظ كمسودة** لحفظ التقدّم قبل المغادرة. تحفظ المسودة بيانات المهمة في `studio.guidedTask` بشكل منفصل عن سير العمل. يُعاد فحص الجاهزية عند استعادة خطوة المراجعة.
3. اختر **فحص الجاهزية**. افحص الحسابات المحلية عند الحاجة. تجهيز المنسّق والعزل يتم بواسطة المشغّل الموثوق خارج المشروع. فحص الحساب المحلي لا يثبت صلاحية حساب التشغيل المعزول.
4. اختر **مراجعة الطلب** ثم **حفظ المسار** بعد مراجعة الملفات والإصدار والميزانية. تحتاج إلى تأكيد منفصل لاستبدال مسار موجود. اختر **طلب التشغيل** ثم تابع **المهام**. راجع كل إذن مطلوب وارجع للمهام للاستئناف. سلّم طلب التفويض للمشغّل الموثوق عند الحاجة وأعد فحصه. يظهر التعديل المقترح بعد اجتياز الفحوص والمراجعة المستقلة دون تطبيقه تلقائيًا.

## من البطاقة إلى المحادثة

في **لوحة المهام**، النقل اليدوي إلى **قيد التنفيذ** يجهّز ملخّصًا ويشارك اللوحة كمسودة مع الوكيل. إذا كانت هناك تعديلات محلية أخرى راجعها واختر **مشاركة التعديلات كمسودة**. بعد ظهور تأكيد الحفظ، اكتب في محادثة المشروع «نفّذ آخر بطاقة نقلتها». يبقى التشغيل المباشر من Studio خاضعًا لأذونات المشروع والمنسّق. الانتقال بحد ذاته لا يأذن بالتنفيذ. الأعمدة المربوطة بتشغيل تلقائي تتبع قواعدها المحفوظة.

## التخطيط والتشغيل في الوضع المتقدم

1. **المشروع والخطة.** أدخل الهدف والميزات وشروط القبول والملفات المسموحة وحدّد سقف التوكنز. راجع الفريق والمخططات. معاينة التخطيط تعرض النواقص.
2. **لوحة المهام.** أنشئ مجموعات وميزات ومهام واربط مهام الخطة بالبطاقات الفرعية. معاينة البطاقة الرئيسية تجمع العمل واعتمادياته مرة واحدة. أرسل الاقتراح لمسودة المسار وراجعه. يمكن لكل عمود تحديد سلوك منفصل للحركة المحلية أو القادمة من GitHub. التشغيل التلقائي يحتاج ربط بطاقة فرعية بالمسار المحفوظ وتفويضًا ساريًا. يعالج المنسّق انتقال البطاقة مرة واحدة لنفس إصدار المسار مهما كان مصدره.
3. **مكتبة الوكلاء.** أنشئ تعليمات تتضمن متغيرات مثل `{{feature}}`، ثم جهّز الوكيل والفريق. قارن الإصدارات وثبّت النسخ المختارة في المشروع. راجع تبعيات القالب عند التثبيت. تخصيص المرحلة يسبق تخصيص المشروع، مع بقاء القيود الأشد سارية. تصدير التعريفات لا ينقل الموافقات.
4. **سير العمل.** اسحب العناصر واربطها بالمنافذ أو بقائمة التوصيل. استخدم فروع النجاح والفشل والشروط، وادمج الفروع المطلوبة قبل الخطوة التالية. يمكن حفظ مجموعة وإعادة استخدامها. تتطلب الحلقة رابط إصلاح محدودًا نحو مرحلة سابقة. الحد ٣ محاولات لكل خطوة، و٨ أعمال متوازية، و٢٥٦ خطوة بعد توسيع المجموعات.
5. **غرفة التحكم.** راجع المدخلات والتكلفة والتعارضات والتوصيلات قبل التشغيل. التقدير يجمع حدود الخطوات وقد يشمل فروعًا لن تعمل. تعني العتبات ٧٠٪ و٩٠٪ و١٠٠٪ نسب الاستهلاك المؤكد. يُحجز سقف المحاولة قبل إرسالها. لا تبدأ محاولة تتجاوز الرصيد. اختر المستلمين عند كتابة التوجيه، وتابع حالة الإرسال لكل مستلم. الوكلاء الحاليون يستلمون التوجيهات مع محاولة جديدة. يمكن اقتراح قرار من نتيجة وكيل أو من رسالة ثم مراجعة نصه ومستلميه في ذاكرة المشروع.
6. **التغييرات الجارية.** تحفظ التعديلات للتشغيل القادم. لتطبيقها الآن اطلب الإيقاف المؤقت، وانتظر نتيجة الأعمال الجارية وراجع الأثر. تُحفظ النتائج غير المتأثرة والاستهلاك السابق. إعادة فحص العمل المتأثر تتطلب اعتمادًا جديدًا. لا يعيد النظام تلقائيًا تنفيذ أثر خارجي أو عملية ضاع ردها. يمكن مراجعة فشل معروف وإعادة محاولة مسموحة، أو استئناف بقية المسار وفق سياسة الفشل.
7. **الدمج.** بعد المراجعة المستقلة، راجع التعديل وأنشئ نسخة Git محلية منفصلة. انسخ معرّفها إلى شاشة GitHub للرفع ثم فتح طلب الدمج. افحص المرشّح وراجع الموافقات والفحوص وجولة التحقق بعد الدمج. إذا لم تصل نتيجة، تحقّق من الحالة قبل تكرار أي إجراء. الفشل يترك المهمة مفتوحة ويعرض اقتراح إصلاح أو تراجع لقرارك.

## Authoring from Codex and Claude

Both installed skill aliases share the [Studio draft protocol](studio.md). Use `config state` for the current etag and `doc`. Prepare a JSON merge patch like this in conversation. Arrays replace the entire previous array, so keep any existing work unless the operator wants it replaced.

```json
{
  "studio": {
    "workflow": {
      "parallel": 2,
      "nodes": [
        {"id":"calc","kind":"code","language":"python","input":{"n":4},"code":"output = {'double': data['n'] * 2}"},
        {"id":"route","kind":"condition","when":{"field":"calc.double","op":"gt","value":0}},
        {"id":"accept","kind":"approval","title":"Accept output"}
      ],
      "edges": [{"source":"calc","target":"route"},{"source":"route","target":"accept","on":"yes"}]
    }
  }
}
```

Use `./agentc config simulate --project . --input -` to preview without writing. Use `config draft --etag VALUE --input -` for requested changes. Confirming the saved graph in Monitor starts the separate execution approval process. Keep messages and decisions free of secrets. Remember that other users with read access to project answers can see project memory.

## Local execution and permission boundaries

- The server accepts authenticated loopback requests for its own project. Keep operator settings outside the checkout. Grant only the reviewed operation, destination and revision. A stricter project, agent, stage or element rule wins. Global policy edits clear existing Studio approvals. Revoke a grant to prevent its future use. Actions already submitted can still complete.
- Code steps receive `data` from the node and `inputs` keyed by direct predecessor IDs. Python assigns `output`. JavaScript returns a JSON value from a function body. Outputs are limited to 64 KiB. The Linux worker requires the project isolation dependencies and a five-second transform deadline. The Python interpreter is /usr/bin/python3. For JavaScript use a matching Python ABI and the optional package installed with `/usr/bin/python3 -m pip install --only-binary=:all: --no-deps --target "$HOME/.cache/agentc-tools/quickjs-1.19.4" quickjs==1.19.4`.
- Connectors use a separate operator registry at `~/.config/agentc/connectors.json`. Register an isolated fixed system command, a query-free HTTPS JSON endpoint or a named tool on an existing approved stdio MCP server. Review registration changes separately from execution. An MCP server runs as an external tool and needs its own trust review. Never put tokens in connector arguments, prompts, inputs or templates.
- Profiles and grants live under `~/.agentc-profiles` and `~/.agentc-permissions`. Run history lives in the project vault under `~/.config/agentc/coordinator`. Protect this directory like project source. Monitoring exposes state, reservations, results and available reviewed diffs. It does not expose token-by-token model streams or provide arbitrary shell access.
- A review node requires an independent reviewer. The trusted host records the evidence with `DecisionStore.review` using the ID and revision shown for that gate and authenticates the reviewer independently. It records the owner's approval with `DecisionStore.decide` for actor `studio`. Studio verifies both before advancing. An ordinary approval node only requires the current operator's decision.
- Guarded agent execution requires the separately configured broker, approved host, active skills, design and acceptance evidence. A missing authorization leaves the step waiting and displays the task scope. Provision the corresponding private single-task manifest `studio-<node-id>.json` under the operator vault. Bind its plan ID, objective including guidance, file paths, approved skills, worker, model and costs to the displayed scope. The worker submits a patch for independent review. An owner click cannot fabricate the verdict. Handoff accepts a current reviewed UTF-8 patch up to 64 KiB on a standalone SHA-1 checkout, for regular file additions and edits. The resulting detached commit does not move HEAD or modify the working tree.
- GitHub integration is optional. The board syncs linked issue title, state, optional description and mapped Project V2 status, and displays linked PR state. Review conflicts before applying changes. Using standalone branches and PRs does not require a Projects board. A staged task uses squash and a release preserves both parents. A direct route can use merge or squash. Protected merges require independent review and trusted GitHub App checks. Local checks are separate and can fetch the exact revision into a disposable bare mirror with permission. The bundled local checks cover Python syntax, JSON parsing and merge markers. Discovered scripts are suggestions, never implicit commands. Missing, pending or unverifiable results stay open.
- Smoke tests use temporary projects. Run `python3 -B -m unittest discover -s tests` with the renderer configured. With NODE_PATH pointing to playwright-core and AGENTC_CHROMIUM set, run each browser script under studio, including `test.cjs`, `workflow.test.cjs`, `journey.test.cjs`, `monitor.test.cjs`, `run.test.cjs` and `installed.test.cjs`. The last journey uses the installed aliases, browser and Git against synthetic hosts, guard and reviewer. It neither validates external subscriptions nor publishes a branch.
