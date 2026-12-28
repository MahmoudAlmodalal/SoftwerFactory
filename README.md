# AgentC · نسخة المقابلة والتخطيط

[فهرس المواصفات وقضايا GitHub وترتيب التنفيذ](docs/specs/README.md)

افتح هذا المجلد في جلسة جديدة. [المهارة](skills/agentc/SKILL.md) مشتركة عبر رابطين محليين في `.agents/skills` و`.claude/skills`. احتفظ ببنية المشروع لأن المهارة تقرأ الكتالوج وقالب المعرض من المستودع. لم تُثبّت على مستوى الجهاز.

في Codex اكتب `$agentc بدي نظام حجوزات، اسألني عن المتطلبات وخليني أختار المخططات`. في Claude Code استخدم `/agentc` مع طلبك. حدّد مجلد المشروع الهدف إن اختلف عن المجلد المفتوح. يحوّل وكيل المحادثة النص إلى [حقول المقابلة](skills/agentc/references/interview.md). يعرض البرنامج ترشيحات من [الكتالوج](catalog.html) بناء على مؤشرات نصية. صحّح الاستنتاجات قبل التوليد.

## الطرفية

تحتاج Python 3.10 أو أحدث وPyYAML. شغّل من جذر AgentC واستبدل النقطة بمسار مجلد مشروعك الموجود إذا أردت تخزين الإجابات هناك.

```bash
python3 skills/agentc/scripts/agentc.py --project . --interview
```

اكتب رقم الخيار أو إجابة حرّة. اترك السؤال فارغاً لتأجيله، أو اكتب `:q` لحفظ التقدم والخروج. كرّر الأمر لاستئناف الأسئلة الناقصة. اختر أرقام الرسومات بفواصل أو `recommended` أو `all` أو `none`. بعض الرسومات تتطلب علاقات منظّمة وتعرض الطرفية مثالاً.

## تجربة العيادة

```bash
python3 skills/agentc/scripts/agentc.py --project examples --input examples/clinic.json --diagrams context,journey,sequence,data --generate
```

لتعديل الإجابات مرّر ملف JSON جزئياً عبر `--input` وأضف `--save` للحفظ أو `--generate` لإنشاء مراجعة جديدة. دون هذين الخيارين يعرض البرنامج معاينة فقط. يعرض `diagrams.missing` الحقائق الناقصة والأنواع غير المدعومة.

- `.agentc/discovery/answers.json` إجابات المقابلة.
- `.agentc/discovery/latest.json` الأسئلة والترشيحات وأسبابها والفجوات والرسومات المختارة.
- `.agentc/discovery/revision-*/` نسخة منفصلة لكل توليد تضم `brief.md` و`plan.json` ومخرجات الرسم. لا تضع أسراراً أو بيانات حساسة في الإجابات. استبعد مجلد المقابلة من Git في المشاريع المستهدفة.
- [المعرض الأصلي للمصنع](docs/architecture/index.html) مستقل عن معارض المشاريع.

## أدوات الرسم والاختبار

تعمل المقابلة ومصادر Mermaid دون Node. للعرض المحلي على Linux استخدم Node.js 22 حديثاً يدعم zlib.crc32 وChromium. عند الحاجة جهّز أدوات الرسم في بيئة منفصلة.

```bash
npm install --prefix "$HOME/.cache/agentc-tools" --ignore-scripts mermaid@11.17.2 playwright-core@1.61.1
export AGENTC_CHROMIUM=/path/to/chromium
```

يكتشف البرنامج chromium من PATH أو متصفح Playwright المحلي على Linux. اختبر عبر `python3 -m unittest discover -s tests`.

## المرحلة الثانية

جرّب [دليل التخطيط والتقييم](docs/phase2.md). تولّد النسخة الحالية وثائق المشروع والفريق والمراجعة وتتيح تثبيت المهارات المحلية المعتمدة بطلب صريح. لا تشغّل وكلاء تطوير ولا تنفّذ عمليات Git أو نشر.

# SoftwerFactory
