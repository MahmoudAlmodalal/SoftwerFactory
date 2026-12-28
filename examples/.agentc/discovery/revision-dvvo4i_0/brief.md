# مواعيد

## ملخص المشروع

- **نوع العمل** — new
- **الاسم** — مواعيد
- **الهدف** — حجز موعد عيادة
- **المستخدمون** — المريض، موظف الاستقبال
- **المنصات** — ويب
- **التقنيات** — Django, React, PostgreSQL
- **اللغات** — العربية
- **القيود** — بيانات تجريبية فقط
- **معايير القبول** — طلبان متزامنان ينتجان حجزاً واحداً فقط
- **التعارض** — أول طلب ناجح
- **الخصوصية** — كل مريض يرى حجوزاته فقط
- **البيانات** — المواعيد والحجوزات
- **المكونات** — React، Django، PostgreSQL
- **التكاملات** — رسائل التذكير
- **الرحلة** — اختيار الطبيب، تحديد الموعد، تأكيد الحجز
- **الحالات** — متاح، محجوز، مكتمل
- **العلاقات** — Patient → ||--o{ → Booking → books، Slot → ||--o| → Booking → assigned
- **تسلسل الرسائل** — المريض → طلب حجز → الموقع، الموقع → حفظ الحجز → الخدمة، الخدمة → تأكيد → المريض
- **تدفق البيانات** — المريض → رقم الموعد → الخدمة، الخدمة → سجل الحجز → قاعدة البيانات
- **النشر** — Browser → HTTPS → Web، Web → SQL → Database
- **حالات الاستخدام** — المريض → يطلب → حجز موعد
- **الشبكة** — Web → HTTPS → API
- **مسار التسليم** — Test، Staging، Approval، Release
- **المخططات** — context,state,sequence,integrations,deployment,data
- **features** — عرض المواعيد المتاحة، حجز موعد، إعادة محاولة إرسال التذكير عند فشل الخدمة، إلغاء الحجز
- **failure** — إعادة محاولة محدودة مع معرف فريد للرسالة
- **rollback** — استعادة الإصدار المختبر والتحقق من اتساق المواعيد
- **transitions** — متاح → حجز → محجوز، محجوز → تأكيد الحضور → مكتمل، محجوز → إلغاء → متاح
- **routing** — {"tokens": 30000}

## مهارات وأدوات مرشحة دون تفعيل

- grilling — مقابلة المتطلبات (discovery)
- to-spec — صياغة المواصفات (product)
- codebase-design — تصميم حدود الوحدات (architecture)
- ui-ux-pro-max — تصميم الواجهات (design)
- react-best-practices — تطوير React (react)
- django-package-per-layer — تنظيم وحدات Django (django)
- supabase-postgres-best-practices — تحسين PostgreSQL (postgresql)
- tdd — تطوير بالاختبارات (testing)
- security-audit-skill — المراجعة الأمنية الدفاعية (security)
- domain-modeling — توثيق مصطلحات المجال (documentation)
- web-design-guidelines — مراجعة الوصول للويب (accessibility)
- playwright-mcp — استكشاف واجهة الويب (testing)

## أسئلة مفتوحة


## تخصصات تحتاج تغطية

—

[مراجعة المعمارية](index.html)

[المتطلبات](PRD.md) · [الخطة](roadmap.md) · [الفريق](team.md) · [المراجعة](architecture-review.md)
