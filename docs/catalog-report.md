# مصفوفة الدعم وتقرير الفجوات

2026-12-28 · [السجل](../catalog.yaml) · [واجهة البحث](../catalog.html) · [منهج التقييم والبدائل](catalog.md)

الأقسام 27 · المدخلات 39 · تخطيط فقط 37 · تنفيذ مثبت 0 · فجوة 2

كل نطاق دون دليل تنفيذ يحتاج إلى تحقق. الشرطة تعني أن القيمة غير محددة. الاختبارات مقترحة.

| القسم | المسؤولية | المكوّن | الحالة | المنصة | اللغة | الإطار | الإصدار | البيئة | الدعم | الدليل | الاختبار المقترح |
|---|---|---|---|---|---|---|---|---|---|---|---|
| discovery | مقابلة المتطلبات | grilling | candidate | — | — | — | — | — | تخطيط فقط | — | تحديد شروط قبول حجز دون تكرار أسئلة أجابها العميل |
| product | صياغة المواصفات | to-spec | candidate | — | — | — | — | — | تخطيط فقط | — | تحويل مقابلة إلى شروط قبول تشمل الإلغاء دون نشر خارجي |
| research | بحث البدائل | research | candidate | — | — | — | — | — | تخطيط فقط | — | مقارنة خيارين بمصادر أولية دون بيانات عميل |
| architecture | تصميم حدود الوحدات | codebase-design | candidate | — | — | — | — | — | تخطيط فقط | — | فصل منطق الطلبات عن التخزين مع ثبات السلوك |
| design | تصميم الواجهات | ui-ux-pro-max | candidate | — | — | — | — | — | تخطيط فقط | — | تصميم نموذج بالعربية والإنجليزية يشمل أخطاء الإدخال |
| frontend | تطوير React | react-best-practices | candidate | web | JavaScript | React | 19 | Chromium | تخطيط فقط | — | تحديث قائمة دون فقدان اختيار المستخدم |
| backend | تنظيم وحدات Django | django-package-per-layer | candidate | server | Python | Django | 5.2 | Linux | تخطيط فقط | — | تقسيم وحدة مع اجتياز اختبارات السلوك الحالية |
| mobile | واجهة Expo | expo-native-ui | candidate | mobile | TypeScript | Expo | 52 | simulator | تخطيط فقط | — | عرض شاشة على نظامين مع تكبير الخط |
| desktop | تطوير Tauri | tauri-skills | discovered | desktop | Rust | Tauri | 2 | Linux | تخطيط فقط | — | تحديد مهارة فرعية ثم اختبار تثبيت وتشغيل نظيف |
| database | تحسين PostgreSQL | supabase-postgres-best-practices | candidate | PostgreSQL | SQL | — | 16 | local | تخطيط فقط | — | قياس استعلام قبل التحسين وبعده مع تطابق النتائج |
| ai-ml | إدارة موارد نماذج Hugging Face | hf-cli | candidate | — | — | — | — | — | تخطيط فقط | — | قراءة بيانات نموذج عام وتحديد إصداره دون كتابة |
| data-engineering | اختبار نماذج dbt | adding-dbt-unit-test | candidate | — | — | — | — | — | تخطيط فقط | — | كشف صف مكرر في بيانات اصطناعية |
| gaming | تطوير Godot | agent-skill-godot | discovered | desktop | GDScript | Godot | 4 | Linux | تخطيط فقط | — | التحقق من حركة جسم وتصادمه في مشهد بسيط |
| embedded | برمجيات ESP32 | esp32-firmware-engineer-skill | discovered | ESP32 | — | — | — | hardware | تخطيط فقط | — | بناء مثال قراءة حساس والتحقق على لوحة اختبار |
| blockchain | تطوير Solidity | agentic-solidity-foundry-skill | discovered | EVM | Solidity | Foundry | — | local | تخطيط فقط | — | اختبار انتقالات حالة عداد محلي دون معاملات حقيقية |
| automation | جدولة مهام Codex | automate | candidate | — | — | — | — | — | تخطيط فقط | — | تحضير جدول لمهمة واحدة دون تفعيلها مرتين |
| testing | تطوير بالاختبارات | tdd | candidate | — | — | — | — | — | تخطيط فقط | — | إثبات فشل الاختبار قبل إصلاح عيب ونجاحه بعده |
| security | المراجعة الأمنية الدفاعية | security-audit-skill | candidate | — | — | — | — | — | تخطيط فقط | — | مراجعة سياسة صلاحيات تجريبية وتوثيق المخالفات |
| devops | نشر معاينة Vercel | deploy-with-vercel | candidate | Vercel | — | — | — | preview | تخطيط فقط | — | التحقق من خطة معاينة دون لمس الإنتاج |
| cloud | تنظيم Terraform | terraform-style-guide | candidate | — | — | — | — | — | تخطيط فقط | — | تنسيق إعداد تجريبي دون تغيير الموارد |
| git | كتابة طلب الدمج | pr | candidate | — | — | — | — | — | تخطيط فقط | — | ربط الفرق بالتذكرة وإظهار الفحوص غير المنفذة |
| documentation | توثيق مصطلحات المجال | domain-modeling | candidate | — | — | — | — | — | تخطيط فقط | — | فصل المصطلحات عن القرارات التقنية |
| debugging | تشخيص العيوب | diagnosing-bugs | candidate | — | — | — | — | — | تخطيط فقط | — | عزل سبب فشل صفحة رغم نجاح البناء |
| performance | قياس أداء المتصفح | chrome-devtools-mcp | candidate | web | — | — | — | Chromium | تخطيط فقط | — | قياس تحميل صفحة محلية ثلاث مرات |
| accessibility | مراجعة الوصول للويب | web-design-guidelines | candidate | web | — | — | — | — | تخطيط فقط | — | مراجعة ترتيب التنقل بلوحة المفاتيح وتسميات الحقول |
| maintenance | فرز البلاغات | triage | candidate | — | — | — | — | — | تخطيط فقط | — | تمييز بلاغين مكررين دون تغيير تذاكر فعلية |
| orchestration | تفويض مهمة إلى Codex | codex-delegate | candidate | Codex | — | — | — | — | تخطيط فقط | — | استلام فرق ملفات وحالة خروج من مهمة معزولة |
| orchestration | تفويض مهمة إلى Claude Code | claude-delegate | candidate | Claude Code | — | — | — | — | تخطيط فقط | — | فحص الاستئناف في جلسة منفصلة ضمن ميزانية واحدة |
| git | قراءة حالة التذاكر | github-mcp-server | candidate | GitHub | — | — | — | — | تخطيط فقط | — | قراءة تذكرة من مستودع اختبار بصلاحية قراءة |
| testing | استكشاف واجهة الويب | playwright-mcp | candidate | web | — | Playwright | — | Chromium | تخطيط فقط | — | اكتشاف انهيار الصفحة بعد نجاح البناء |
| database | قراءة مخطط Supabase | supabase-mcp | candidate | Supabase | — | — | — | — | تخطيط فقط | — | عرض مخطط قاعدة تجريبية دون تعديل |
| research | استرجاع توثيق مكتبة | context7 | candidate | — | — | — | — | — | تخطيط فقط | — | فصل توثيق إصدارين مختلفين |
| design | تصميم الواجهات | design | alternative | — | — | — | — | — | تخطيط فقط | — | مقارنة نموذج ثنائي اللغة بنفس شروط التصميم |
| security | المراجعة الأمنية الدفاعية | review-security | alternative | — | — | — | — | — | تخطيط فقط | — | مقارنة النتائج على نفس سياسة الصلاحيات |
| discovery | مقابلة المتطلبات | grill-me | alternative | — | — | — | — | — | تخطيط فقط | — | فحص تداخل المقابلة مع grilling |
| performance | تحليل قياسات الأداء | agentc-performance | missing | — | — | — | — | — | فجوة | — | تفسير قياسات متكررة والتمييز بين التحسن والضوضاء |
| orchestration | اختيار مهارة لكل مسؤولية | agentc-resolver | candidate | — | — | — | — | — | تخطيط فقط | — | منع اختيار مهارتين لنفس المسؤولية |
| orchestration | استئناف عابر للأدوات | agentc-resume | missing | — | — | — | — | — | فجوة | — | تبديل الوكيل دون تكرار أثر عملية سابقة |
| orchestration | توجيه الطلبات | agentc | candidate | — | — | — | — | — | تخطيط فقط | — | عرض قائمة عند غياب الطلب وفهم طلب حر عند وجوده |
