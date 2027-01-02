# AgentC · المقابلة والتخطيط والتنفيذ المحلي

**جديد على AgentC؟ ابدأ من [دليل البداية السهل](docs/start-here.md).** New here? Read [Start here](docs/start-here.md).

[فهرس المواصفات وقضايا GitHub وترتيب التنفيذ](docs/specs/README.md)

افتح هذا المجلد في جلسة جديدة. [المهارة](skills/agentc/SKILL.md) مشتركة عبر رابطين محليين في `.agents/skills` و`.claude/skills`. احتفظ ببنية المشروع لأن المهارة تقرأ الكتالوج وقالب المعرض من المستودع. لم تُثبّت على مستوى الجهاز.

في Codex اكتب `$agentc بدي نظام حجوزات، اسألني عن المتطلبات وخليني أختار المخططات`. في Claude Code استخدم `/agentc` مع طلبك. حدّد مجلد المشروع الهدف إن اختلف عن المجلد المفتوح. يحوّل وكيل المحادثة النص إلى [حقول المقابلة](skills/agentc/references/interview.md). يعرض البرنامج ترشيحات من [الكتالوج](catalog.html) بناء على مؤشرات نصية. صحّح الاستنتاجات قبل التوليد.

## AgentC Studio

من جذر المصنع شغّل الأمر التالي، ثم افتح الرابط المحلي المطبوع بالكامل في المتصفح.

```bash
./agentc studio
```

يفتح Studio المشروع الافتراضي ثم آخر مشروع متاح، أو يعرض شاشة اختيار المجلد. لفتح مجلد محدّد مباشرةً استخدم `./agentc studio --project .` من جذر المصنع أو استبدل النقطة بمسار المشروع.

اضغط على اسم المشروع أعلى الشريط الجانبي أو افتح **الإعدادات ← المشاريع**. اختر **فتح مشروع موجود** وحدّد المجلد عبر Zenity أو أدخل مساره الكامل. لإنشاء مشروع اختر المجلد الأب واسمًا جديدًا. عند التبديل يمكنك حفظ التعديلات كمسودة أو تجاهل التعديلات المحلية أو إلغاء الانتقال. يبقى كل تبويب مرتبطًا بمشروعه ويستمر التشغيل في المشروع الأصلي.

تتيح **الإعدادات** تثبيت المشاريع، وتغيير المسار بعد نقل المجلد، وتحديد المشروع الافتراضي واللغة والمظهر والقالب والفريق للمشاريع الجديدة. تحفظ اللوحة التفضيلات وقائمة المشاريع محليًا في `~/.config/agentc/studio.json`. إزالة مشروع من القائمة تُبقي ملفاته سليمة. تبقى أذونات التنفيذ خاصة بكل مشروع.

تحتاج Python 3.10+ وPyYAML على Linux. ملفات الواجهة والخطوط مرفقة. لا تحتاج لتشغيل npm لاستخدام اللوحة.
الرابط خاص بالجلسة، أوقف الخادم عبر Ctrl+C. للتجربة افتح **القوالب** وقارن قالب
`python-project` ثم طبّقه على المسودة. اختر `feature` ضمن **المشروع** وأجب
عن سؤال تغيير أوامر الطرفية. افتح **معاينة** لمراجعة الأثر على الخطة والفريق والميزانية.

### تعبئة المسودة من المحادثة

من **الرئيسية ← مع الوكيل** اكتب طلبك واضغط **حفظ ونسخ الطلب**، أو اختر **تجهيز ونسخ** بجانب مهمة من الخطة. الصق النص في محادثة الوكيل ليقرأ البطاقة من المسودة المشتركة. النسخ ينقل مرجع المشروع والبطاقة والنسخة إلى الحافظة فقط. لا يُرسل طلب تشغيل إلى خدمة خارجية. تبقى إعدادات التشغيل من داخل اللوحة في **تشغيل مباشر**.

افتح مجلد المشروع نفسه في Studio وفي محادثة Codex أو Claude. إذا عدّلت شيئًا في المتصفح اضغط **حفظ كمسودة** أولًا. اكتب للوكيل مثلًا «عبّي مسودة المشروع من ملفاته. هدفي تسهيل إدارة الحجوزات. اترك قرارات النشر والميزانية إليّ». إذا اختلف المجلد المفتوح في المحادثة، أرفق مسار المشروع من الإعدادات.

تظهر **مراجعة المسودة** في الصفحة الرئيسية بعد المزامنة. راجع البيانات والميزات والفريق، واطلب من الوكيل أي تعديل بنفس المحادثة. عند وجود تعديل محلي متزامن تظهر مقارنة قبل الاستبدال.
يثبّت **حفظ التعديلات** الإعدادات ويحتفظ بالنسخة السابقة. لتوليد خطة، حدّد اسم المشروع
واختر المخططات أو «بدون مخططات» ضمن **المعمارية**. توليد الخطة لا يبدأ التنفيذ.

لتجربة تشغيل محلي، افتح **غرفة التحكم** في مشروع بدون مسار وحدّد **إضافة مثال للمسودة**.
احفظ التغييرات وراجع الخطوات ثم اضغط **اعتماد المسار وطلب التشغيل**. راجع كل طلب في
**الموافقات** وارجع لغرفة التحكم للاستئناف. المثال يجمع رقمين في عملية Python معزولة،
ويطلب قرارك حسب النتيجة. لا يحتاج إلى حساب GitHub أو اشتراك.

راجع [دليل المسارات والتشغيل والصلاحيات](skills/agentc/references/workflows.md)
و[دليل الإعدادات والقوالب وأوامر المحادثة](skills/agentc/references/studio.md).

## الطرفية

تحتاج Python 3.10 أو أحدث وPyYAML. شغّل من جذر AgentC واستبدل النقطة بمسار مجلد مشروعك الموجود إذا أردت تخزين الإجابات هناك.

```bash
python3 skills/agentc/scripts/agentc.py --project . --interview
```

اكتب رقم الخيار أو إجابة حرّة. اترك السؤال فارغاً لتأجيله، أو اكتب `:q` لحفظ التقدم والخروج. كرّر الأمر لاستئناف الأسئلة الناقصة. اختر أرقام الرسومات بفواصل أو `recommended` أو `all` أو `none`. بعض الرسومات تتطلب علاقات منظّمة وتعرض الطرفية مثالاً.

## التشغيل وتأهيل النسخة المرشحة

تدعم الأوامر التالية مخرجات عربية افتراضياً وخيار `--json`. تعمل من جذر نسخة المصنع الكاملة. لا تُصدر أوامر الفحص موافقات ولا تُطلق اشتراكات تلقائياً.

| الأمر | الاستخدام |
|---|---|
| `./agentc doctor` | فحص المتطلبات والأدوات وحالة أدلة التأهيل |
| `./agentc hosts status` | [حالة المضيفين وضمانات التنفيذ](docs/subscriptions.md) |
| `./agentc guard rehearse` | اختبار محلي للحارس وعزل العامل ومنع تكرار التنفيذ دون استخدام اشتراك |
| `./agentc --clean-billing hosts status` | فحص من عملية جديدة بدون توريث مفاتيح API أو عناوين المزوّدين |
| `./agentc hosts probe` | تجربة خارجية اختيارية ببيانات وهمية على Antigravity أو OpenCode |
| `./agentc hosts select` | اختيار وكيل وموديل لمهمة وكتابة خطة جديدة للمراجعة |
| `./agentc run` و`./agentc resume` | [خطة معتمدة ونقطة استئناف](docs/subscriptions.md) |
| `./agentc github status` | [سجل المهام المحلية أو قراءة حيّة مأذونة](docs/tracker.md) |
| `./agentc quality verify` | [فحص مرشّح محلي دون ترخيص الدمج](docs/quality.md) |
| `./agentc benchmark run` و`./agentc benchmark report` | [تجميد التجربة وإرسالها للمنسّق وقراءة النتائج](docs/benchmark.md) |
| `./agentc qualify` و`./agentc release status` | [فحص الحزمة والأدلة الموقّعة](docs/qualification.md) |

استخدم `--help` بعد الأمر لمراجعة خياراته. راجع [النموذجين التجريبيين](examples/pilots/README.md) و[سجل قبول المهام](docs/coverage.md). يشمل الدعم الحالي نشر المواقع الثابتة في بيئة الاختبار. تحتاج خدمات الخادم والتطبيقات الأصلية إلى موصلات نشر منفصلة.

## اختيار الوكلاء

شغّل `./agentc hosts configure --project .` لاختيار الوكلاء والموديلات وترتيبهم
من قائمة عربية. راجع [تجربة المشروعين والإشراف على الاستهلاك](docs/pilots.md)
لتشغيل العيادة والامتحان على جهازك وتجهيز طلبات التجربة ومراجعتها.

استخدم `--agent` مرة أو أكثر حسب الأولوية. يحفظ المثال التالي تفضيلات التخطيط
للمشروع الحالي فقط، ولا يرسل أي مهام. استبدل `--save` بالخيار `--preview-plan`
لمعاينة توزيع الأدوار قبل الحفظ.

```sh
./agentc --project . --agent agy:gemini-4-neon-low --agent codex --agent opencode:opencode/mimo-v2.6-flash-free --save
```

يمكن اختيار `claude` صراحة عند توفر اشتراكه. راجع [تجربة الاتصال وتغيير وكيل مهمة](docs/subscriptions.md#اختيار-الوكيل-والموديل)
قبل أي تشغيل حي. يتطلب إرسال مهام المشروع موافقات منفصلة وضوابط تنفيذ فعالة.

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

## دورة العمل المحلية

استخدم [دليل التثبيت بالعربية والإنجليزية](docs/setup.md) للمشروع الجديد أو القائم.
جرّب [التخطيط](docs/phase2.md) و[الإضافات](packs/README.md). يستعرض الخيار
`--preview-plan` المهام وأثر التغيير دون حفظ. يولّد `--plan` نسخة للمراجعة.

يتولى المنسّق الموثوق [التنفيذ المعزول](docs/runtime.md) بعد اعتماد النطاق
والتصميم والميزانية. تربط [بوابات الجودة](docs/quality.md) القبول بإصدار
العمل. يشرح [دليل GitHub](docs/tracker.md) متطلبات المزامنة، ويشرح
[دليل التسليم](docs/delivery.md) استعادة الحزمة التجريبية. لا تمنح المقابلة
أو نتائج المحاكاة إذن تشغيل الاشتراكات أو الدمج أو النشر.

## وسيط الاشتراكات المحلي

راجع [دليل الوسيط](docs/subscriptions.md) لربط صلاحيات الخطة وحجوزات المهام بمخزن المشروع. يعرض الأمر `./agentc broker doctor` الأدوات الموجودة دون تشغيل الاشتراكات. استخدم `./agentc broker budget --project "$PROJECT" --store "$STORE" --json` لقراءة الميزانية من نفس مخزن المنسّق.

## تسليم المهمة إلى GitHub

يوضح [دليل تسليم التعديل](docs/handoff.md) ربط [ضوابط التشغيل](docs/guard.md) ومراجعة التعديل بطلب الدمج وفحوص نسخة Git المرشحة. اختبر هذا المسار محلياً دون اتصال بالحسابات عبر `python3 -B -m unittest discover -s tests -p test_handoff.py`.

## النشر التجريبي والاستعادة

جرّب `./agentc release rehearse` على Linux لاختبار تثبيت إصدارين واستعادة SQLite واستئناف عملية انقطع ردّها والتراجع بعد عطل. تُستخدم بيانات مؤقتة فقط. يشرح [دليل التشغيل](docs/operations.md) فحص الحزمة وتجهيز مرشح الإصدار ومراقبة الهدف المحلي.

## Local verification and release review

Start with [setup and recovery](docs/setup.md). The Linux tests require the
system interpreter, Git, PyYAML, libseccomp and either Landlock ABI 3+ or
bubblewrap with usable namespaces. Configure the optional renderer above for
the full gallery and browser checks.

```sh
export NODE_PATH="$HOME/.cache/agentc-tools/node_modules"
AGENTC_BROWSER_TEST=1 python3 -B -m unittest discover -s tests
./agentc qualify --output "$(mktemp -d)" --json
```

A successful rehearsal produces a reproducible ZIP and a readiness decision.
`HOLD` exits with status 1 and lists missing evidence. Review [issue coverage](docs/coverage.md),
[subscription controls](docs/subscriptions.md), [benchmark conditions](docs/benchmark.md),
[contributing](CONTRIBUTING.md) and [changes](CHANGELOG.md) before rollout.
The example deployment target supports a self-contained static site and a
synthetic SQLite migration. Cross-host tests use local skill links. Real
subscription sessions, provider checks and disposable GitHub validation
are separate operator activities.
