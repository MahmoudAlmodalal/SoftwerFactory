# مراجعة معمارية AgentC

افتح [المعرض](index.html) محلياً. اختر مجموعة أو عدّل الاختيار يدوياً، ثم اضغط «عرض اختياري». يعيد زر «اختيار المخططات» فتح القائمة. يحوي ملف ZIP المصدر والرسم لكل عنصر محدد فقط. سجّل ملاحظاتك ثم صدّر ملف JSON للمشاركة. يخزن المتصفح المسودة محلياً إذا سمحت إعداداته، ولا يرسلها إلى أي خدمة.

المثال يعرض التصميم المستهدف. لا تعمل الملاحظات كتوقيع اعتماد. فحص المخاطر هنا مراجعة تصميم أولية، أما الاختبارات المقترحة لكل مخاطرة فتحتاج إلى تنفيذ النواة.

## الملفات

- سياق النظام — [Mermaid](diagrams/context.mmd) · [SVG](diagrams/context.svg)
- وحدات التشغيل — [Mermaid](diagrams/containers.mmd) · [SVG](diagrams/containers.svg)
- مكوّنات المنسّق — [Mermaid](diagrams/components.mmd) · [SVG](diagrams/components.svg)
- مراجعة المعمارية — [Mermaid](diagrams/review.mmd) · [SVG](diagrams/review.svg)
- تسلسل تنفيذ ميزة — [Mermaid](diagrams/sequence.mmd) · [SVG](diagrams/sequence.svg)
- حالات المهمة — [Mermaid](diagrams/state.mmd) · [SVG](diagrams/state.svg)
- نموذج البيانات — [Mermaid](diagrams/data.mmd) · [SVG](diagrams/data.svg)
- تدفّق البيانات وحدود الثقة — [Mermaid](diagrams/trust.mmd) · [SVG](diagrams/trust.svg)
- اختيار المهارات — [Mermaid](diagrams/skills.mmd) · [SVG](diagrams/skills.svg)
- التكاملات الخارجية — [Mermaid](diagrams/integrations.mmd) · [SVG](diagrams/integrations.svg)
- بيئات التشغيل والنشر — [Mermaid](diagrams/deployment.mmd) · [SVG](diagrams/deployment.svg)
- الفروع والإصدارات — [Mermaid](diagrams/git.mmd) · [SVG](diagrams/git.svg)
- التعافي والاستئناف — [Mermaid](diagrams/recovery.mmd) · [SVG](diagrams/recovery.svg)
- رحلة صاحب المشروع — [Mermaid](diagrams/journey.mmd) · [SVG](diagrams/journey.svg)

## إعادة البناء

حرّر مصادر Mermaid وبيانات المراجعة في [views.json](views.json). في بيئة أدوات مستقلة تحتوي Node.js 22 وMermaid 11 وplaywright-core مع Chromium، شغّل `node render.cjs /path/to/chromium` من هذا المجلد لتحديث SVG والمعرض. لا يتطلب فتح المعرض أي تثبيت. تتغير بصمة الحزمة عند تعديل المصادر أو بيانات المراجعة. صدّر الملاحظات القديمة قبل إعادة البناء.
