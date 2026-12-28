# مواعيد

## ملخص المشروع

- **نوع العمل** — new
- **الاسم** — مواعيد
- **الهدف** — حجز موعد عيادة
- **المستخدمون** — ["المريض", "موظف الاستقبال"]
- **المنصات** — ويب
- **التقنيات** — Django, React, PostgreSQL
- **اللغات** — العربية
- **القيود** — بيانات تجريبية فقط
- **معايير القبول** — طلبان متزامنان ينتجان حجزاً واحداً فقط
- **التعارض** — أول طلب ناجح
- **privacy** — كل مريض يرى حجوزاته فقط
- **data** — المواعيد والحجوزات
- **components** — ["React", "Django", "PostgreSQL"]
- **التكاملات** — ["رسائل التذكير"]
- **الرحلة** — ["اختيار الطبيب", "تحديد الموعد", "تأكيد الحجز"]
- **states** — ["متاح", "محجوز", "مكتمل"]
- **relations** — [["Patient", "||--o{", "Booking", "books"], ["Slot", "||--o|", "Booking", "assigned"]]
- **messages** — [["المريض", "طلب حجز", "الموقع"], ["الموقع", "حفظ الحجز", "الخدمة"], ["الخدمة", "تأكيد", "المريض"]]
- **flows** — [["المريض", "رقم الموعد", "الخدمة"], ["الخدمة", "سجل الحجز", "قاعدة البيانات"]]
- **hosts** — [["Browser", "HTTPS", "Web"], ["Web", "SQL", "Database"]]
- **actions** — [["المريض", "يطلب", "حجز موعد"]]
- **links** — [["Web", "HTTPS", "API"]]
- **pipeline** — ["Test", "Staging", "Approval", "Release"]
- **المخططات** — recommended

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
