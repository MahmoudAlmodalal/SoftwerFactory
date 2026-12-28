# مواصفات AgentC

تغطي هذه المواصفات تطوير النسخة الحالية حتى تأهيل الإصدار. [قضايا GitHub](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues?q=is%3Aissue+label%3Aready-for-agent) هي المرجع عند تحديث الحالة. الملفات هنا لقطة من المواصفات وقت النشر.

ابدأ بمقابلة المشروع AC-01 وتجهيز حالات المقارنة AC-13 بالتوازي. يتطلب تشغيل ذراع AgentC في المقارنة إنجاز AC-07 وAC-09. يشير الوسم إلى جاهزية المواصفة للعمل عند اكتمال متطلباتها، ولا يمنح إذن التنفيذ أو النشر.

| المواصفة المحلية | GitHub | تعتمد على |
|---|---|---|
| [AC-01 · مقابلة المشروع واستلام الأنظمة القائمة](AC-01.md) | [#1](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/1) | — |
| [AC-02 · مراجعة المعمارية والمخططات](AC-02.md) | [#2](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/2) | AC-01 |
| [AC-03 · خطة التسليم والمهام](AC-03.md) | [#3](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/3) | AC-01, AC-02 |
| [AC-04 · اختيار المهارات واعتمادها وتحديثها](AC-04.md) | [#4](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/4) | AC-01 |
| [AC-05 · توزيع الفريق وتكاملات MCP وCLI وAPI](AC-05.md) | [#5](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/5) | AC-01 |
| [AC-06 · فرض الموافقات وعزل العملاء وحماية الأدلة](AC-06.md) | [#6](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/6) | AC-03 |
| [AC-07 · التنفيذ المتوازي والاستئناف والميزانية](AC-07.md) | [#7](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/7) | AC-03, AC-04, AC-05, AC-06 |
| [AC-08 · مزامنة GitHub والفروع وطلبات الدمج](AC-08.md) | [#8](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/8) | AC-03, AC-06 |
| [AC-09 · بوابات الجودة الخمس والقبول المستقل](AC-09.md) | [#9](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/9) | AC-07, AC-08 |
| [AC-10 · الإصدارات والاستعادة وتسليم المنتج](AC-10.md) | [#10](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/10) | AC-08, AC-09 |
| [AC-11 · المراقبة والصيانة والتحسين](AC-11.md) | [#11](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/11) | AC-10 |
| [AC-12 · التخصصات والإضافات وحزم المجالات](AC-12.md) | [#12](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/12) | AC-04, AC-05 |
| [AC-13 · قياس الأداء أمام Claude Code](AC-13.md) | [#13](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/13) | — |
| [AC-14 · التثبيت والتحديث والتأهيل للإطلاق](AC-14.md) | [#14](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/14) | AC-10, AC-11, AC-12, AC-13 |

## حدود التحقق

نبدأ من واجهة AgentC والمخرجات التي يراها المشغّل. نستخدم مستودعاً مؤقتاً وبيئة نشر اختبارية للتحقق من الآثار الخارجية عند الحاجة فقط. الاختبارات الحالية تغطي أجزاء من الاستكشاف والتخطيط، ولا تثبت جاهزية التنفيذ أو النشر.

راجع [المصطلحات](../../GLOSSARY.md) و[القرارات المعمارية](../adr/) و[التصميم](../../AgentC-v2.md) عند استلام أي مواصفة.
