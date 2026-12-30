# ابدأ هنا · AgentC للمبتدئين

هذا الدليل لمن يريد تجربة AgentC أول مرة دون خبرة سابقة. يأخذ حوالي عشر دقائق. لن يُرسل شيء لأي وكيل أو حساب قبل أن توافق بنفسك.

## ما هو AgentC؟

AgentC مساعد يحوّل فكرة برنامج إلى خطة واضحة، ثم يوزّع العمل على وكلاء ذكاء اصطناعي مثل Claude Code وCodex. تكتب فكرتك بالعربي، فيسألك عن التفاصيل، ثم يقترح المزايا والمخططات والفريق والميزانية. أنت تراجع وتقرر قبل أي تنفيذ.

## ماذا تحتاج؟

- جهاز Linux.
- Python 3.10 أو أحدث، ومكتبة PyYAML.
- Git.
- لاحقاً، عند التنفيذ الفعلي: اشتراك في وكيل واحد على الأقل، مثل Claude Code أو Codex.

للتأكد من Python وPyYAML اكتب في الطرفية:

```bash
python3 -c "import yaml; print('جاهز')"
```

إذا ظهرت كلمة «جاهز» فأنت مستعد. إذا ظهر خطأ، ثبّت PyYAML عبر مدير الحزم في نظامك، مثل `sudo apt install python3-yaml` على Ubuntu.

## ثلاث خطوات للبدء

1. **نزّل المصنع وافتح اللوحة.** من مجلد المصنع اكتب:

   ```bash
   ./agentc studio
   ```

   انسخ الرابط الذي يظهر كاملاً وافتحه في المتصفح. يفتح Studio بالوضع المبسّط تلقائياً.

2. **اكتب فكرتك.** من **الرئيسية** اختر **مع الوكيل**، واكتب في خانة «شو بدك الوكيل ينجز؟» جملة بسيطة، مثل «بدي نظام حجوزات لعيادة أسنان». اضغط **حفظ ونسخ الطلب**، ثم الصق النص في محادثة Claude Code أو Codex المفتوحة على المجلد نفسه.

3. **راجع وقرّر.** بعد أن يملأ الوكيل المسودة تظهر **مراجعة المسودة** في الرئيسية. راجع المزايا والفريق، واطلب أي تعديل في المحادثة نفسها. لا يبدأ أي تنفيذ قبل أن تضغط زر الاعتماد وتوافق على كل طلب في **الموافقات**.

## تجربة سريعة بدون اشتراك

لترى كيف يبدو التنفيذ دون أي حساب: افتح **الوضع المتقدم** من أسفل القائمة، ثم **غرفة التحكم**، واختر **إضافة مثال للمسودة**. المثال يجمع رقمين داخل عملية معزولة على جهازك، ويطلب قرارك في النهاية.

## كلمات ستراها

| الكلمة | معناها ببساطة |
|---|---|
| المقابلة | أسئلة يطرحها AgentC ليفهم مشروعك |
| المسودة | ملخص المشروع قبل اعتماده، يمكنك تعديله بحرية |
| الخطة | المزايا والمهام وترتيبها |
| الوكيل | أداة ذكاء اصطناعي تنفّذ مهمة، مثل Claude Code |
| الموافقات | الطلبات التي تنتظر قرارك قبل التنفيذ |
| الميزانية | الحد الأقصى للتوكنز التي يُسمح للوكلاء باستهلاكها |
| فحوص الجودة | اختبارات تتأكد أن التعديل صحيح قبل قبوله |

## إذا واجهت مشكلة

شغّل الفحص التالي من مجلد المصنع:

```bash
./agentc doctor
```

يعرض ما هو مثبّت وما ينقص. كلمة `HOLD` في أول سطر تخص تأهيل الإصدار الرسمي فقط، ولا تمنعك من التجربة.

للتفاصيل الكاملة راجع [دليل التثبيت](setup.md) و[README](../README.md).

## Start here (English)

AgentC turns a software idea into a reviewed plan, then hands each task to AI agents such as Claude Code or Codex. Nothing is sent to an agent or account until you approve it.

1. Check `python3 -c "import yaml"` works on Linux, then run `./agentc studio` from the factory folder and open the printed link.
2. On **Home**, choose **Agent chat**, describe your idea in one sentence, press **Save and copy request**, and paste it into a Claude Code or Codex chat opened on the same folder.
3. Review the draft when it appears. Approve the plan and each request under **Approvals** before anything runs.

Run `./agentc doctor` if something is missing. `HOLD` only refers to the official release qualification.
