# سجل التحقق من قضايا AgentC

يغطي السجل 14 مواصفة و91 مهمة انطلاقاً من `2b28706`. يفتح رقم كل قضية معايير قبولها الأصلية. الحالة تخص الاختبار المحدد في هذا السجل ولا تغيّر حالة GitHub. يعرض الجدول نتيجة أشد الشروط المتبقية لكل مهمة.

- `VERIFIED` يعني أن حالات الاختبار المحلية للنطاق المبيّن نجحت.
- `LIVE_PENDING` يعني أن التجربة المحلية تستخدم بيانات أو موصلات اختبارية وأن الدليل المذكور ما زال مطلوباً.
- `BLOCKED` لعائق يمنع التحقق المحلي، و`FAILED` لاختبار محلي لم ينجح.

شغّل المجموعة من جذر المستودع وفق [دليل الاختبار](../README.md). لعرض كل حالة نجاح أو رفض بالتفصيل أضف `-v` إلى أمر unittest. ملفات الاختبار المرتبطة تحوي بيانات اصطناعية، ولا تشكّل نتائجها إذناً بالإطلاق. تدعم تجربة التسليم صفحة ثابتة واستعادة SQLite. تظل المقارنة الفعلية وقرار النشر معلّقين.

### تحقق النسخة المرشحة

يعرض هذا السجل متطلبات المسار الأصلي. يظل اختبار Claude الحي مؤجلاً.
لمسار Antigravity وCodex المنفصل راجع [التجارب الخاضعة للإشراف](pilots.md).
تغطي [اختبارات التسليم](../tests/test_demo_delivery.py) تشغيل تطبيقين محليين
وإعادة الجدولة والاستعادة ومراقبة الأعطال. لا تُغلق هذه الاختبارات شروط التشغيل الخارجي.

بقيت 40 مهمة بانتظار التحقق الحي، وتغطي الاختبارات المحلية 51 مهمة أخرى. لا يغيّر الاختبار المحلي صفة الدليل المطلوب. راجع [المضيفين](../tests/test_host_cli.py)، [المقابلة](../tests/test_interview_handoff.py)، [فحوص المرشح](../tests/test_quality_cli.py)، [المقارنة](../tests/test_benchmark_cli.py)، [المشروعين](../tests/test_pilots.py) و[سجل الأدلة](../tests/test_evidence.py). يتطلب إغلاق كل مجموعة [إيصالات مستقلة](qualification.md) تخص الحزمة ونسخة المصدر.

## [#1](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/1) AC-01 · Complete the project interview and adopt existing codebases

`LIVE_PENDING` · [خطة القبول](specs/AC-01.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#15](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/15) | T01 · قائمة البداية في المضيفين | [entry](../tests/test_entry.py) · [interview_handoff](../tests/test_interview_handoff.py) | `LIVE_PENDING` | جلسات المضيفين |
| [#16](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/16) | T02 · استلام مشروع قائم للقراءة فقط | [adopt](../tests/test_adopt.py) | `VERIFIED` | — |
| [#17](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/17) | T03 · مقابلة تتكيّف مع الخبرة واللغة | [interview_flow](../tests/test_interview_flow.py) | `VERIFIED` | — |
| [#18](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/18) | T04 · أسئلة المجال وحالات الفشل | [interview_flow](../tests/test_interview_flow.py) | `VERIFIED` | — |
| [#19](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/19) | T05 · حسم تعارض الإجابات مع الواقع | [entry](../tests/test_entry.py) | `VERIFIED` | — |
| [#20](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/20) | T06 · مقارنة التقنيات بالميزانية | [interview_flow](../tests/test_interview_flow.py) · [interview_handoff](../tests/test_interview_handoff.py) | `LIVE_PENDING` | بحث خارجي مأذون |
| [#21](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/21) | T07 · استئناف المقابلة عبر الأدوات | [entry](../tests/test_entry.py) · [interview_handoff](../tests/test_interview_handoff.py) | `LIVE_PENDING` | الانتقال بين جلستين فعليتين |

## [#2](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/2) AC-02 · Review project architecture through selectable diagrams and revision-bound decisions

`LIVE_PENDING` · [خطة القبول](specs/AC-02.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#22](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/22) | T08 · اختيار المخططات وطلب نوع إضافي | [views](../tests/test_views.py) | `VERIFIED` | — |
| [#23](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/23) | T09 · تصدير معرض مختار يعمل دون اتصال | [views](../tests/test_views.py) | `VERIFIED` | — |
| [#24](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/24) | T10 · فصل المعمارية الحالية عن المقترحة | [views](../tests/test_views.py) | `VERIFIED` | — |
| [#25](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/25) | T11 · مراجعة معمارية مستقلة | [design_gate](../tests/test_design_gate.py) | `LIVE_PENDING` | مراجع مستقل مخوّل |
| [#26](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/26) | T12 · مقارنة بصرية للإصدارات | [views](../tests/test_views.py) | `VERIFIED` | — |
| [#27](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/27) | T13 · قرار المالك على نسخة التصميم | [design_gate](../tests/test_design_gate.py) | `LIVE_PENDING` | قرار مالك فعلي |

## [#3](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/3) AC-03 · Turn an approved brief into a versioned delivery plan

`VERIFIED` · [خطة القبول](specs/AC-03.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#28](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/28) | T14 · تحويل المقابلة إلى رؤية ونسخة أولى | [phase2](../tests/test_phase2.py) | `VERIFIED` | — |
| [#29](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/29) | T15 · ثبات معرّفات المزايا وتخطيط المراحل | [scope](../tests/test_scope.py) | `VERIFIED` | — |
| [#30](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/30) | T16 · تسليم مهمة قابلة للتنفيذ | [scope](../tests/test_scope.py) | `VERIFIED` | — |
| [#31](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/31) | T17 · توزيع سقف المشروع على المهام | [scope](../tests/test_scope.py) | `VERIFIED` | — |
| [#32](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/32) | T18 · تحليل أثر تغيير النطاق | [scope](../tests/test_scope.py) | `VERIFIED` | — |

## [#4](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/4) AC-04 · Resolve, evaluate and maintain one active skill per responsibility

`LIVE_PENDING` · [خطة القبول](specs/AC-04.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#33](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/33) | T19 · تفسير اختيار مهارة واحدة | [resolution](../tests/test_resolution.py) | `VERIFIED` | — |
| [#34](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/34) | T20 · تجهيز تخصص مفقود | [resolution](../tests/test_resolution.py) | `LIVE_PENDING` | البحث الخارجي |
| [#35](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/35) | T21 · التحقق من مصدر الحزمة ورخصتها | [resolution](../tests/test_resolution.py) | `VERIFIED` | — |
| [#36](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/36) | T22 · مقارنة المهارة بخط أساس | [resolution](../tests/test_resolution.py) | `LIVE_PENDING` | تشغيل مقارن مأذون |
| [#37](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/37) | T23 · اعتماد مهارة حسب قدراتها | [resolution](../tests/test_resolution.py) | `VERIFIED` | — |
| [#38](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/38) | T24 · تثبيت وتحديث قابلان للتراجع | [resolution](../tests/test_resolution.py) | `LIVE_PENDING` | التحقق داخل المضيفين |
| [#39](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/39) | T25 · تأليف مرشح عند غياب بديل | [resolution](../tests/test_resolution.py) | `VERIFIED` | — |

## [#5](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/5) AC-05 · Route a project team and verify MCP, CLI and API capabilities

`LIVE_PENDING` · [خطة القبول](specs/AC-05.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#40](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/40) | T26 · تقرير جاهزية الأدوات دون تشغيلها | [routing](../tests/test_routing.py) | `VERIFIED` | — |
| [#41](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/41) | T27 · فريق قابل للتعديل مع مراجع مستقل | [routing](../tests/test_routing.py) | `LIVE_PENDING` | جلسة مراجعة مستقلة |
| [#42](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/42) | T28 · فحص اتصال MCP محدود | [routing](../tests/test_routing.py) | `VERIFIED` | — |
| [#43](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/43) | T29 · تجهيز تكامل ناقص بعد الموافقة | [routing](../tests/test_routing.py) | `LIVE_PENDING` | تهيئة تكامل حقيقي |
| [#44](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/44) | T30 · اختيار موصل واحد للعملية | [routing](../tests/test_routing.py) | `VERIFIED` | — |
| [#45](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/45) | T31 · تبديل الوكيل ضمن حدود التكلفة | [routing](../tests/test_routing.py) · [host_cli](../tests/test_host_cli.py) | `LIVE_PENDING` | اشتراكات المضيفين |

## [#6](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/6) AC-06 · Enforce approvals, project isolation and protected evidence

`VERIFIED` · [خطة القبول](specs/AC-06.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#46](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/46) | T32 · فرض سياسة مستقلة عند طلب إجراء | [policy](../tests/test_policy.py) | `VERIFIED` | — |
| [#47](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/47) | T33 · أذونات محددة للتبعيات والحذف والإنتاج | [policy](../tests/test_policy.py) | `VERIFIED` | — |
| [#48](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/48) | T34 · ربط بدء المهمة بالموافقات | [runtime](../tests/test_runtime.py) | `VERIFIED` | — |
| [#49](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/49) | T35 · فصل بيانات وأدلة مشروعين | [policy_isolation](../tests/test_policy_isolation.py) | `VERIFIED` | — |
| [#50](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/50) | T36 · فرض حدود الموارد والشبكة | [policy_isolation](../tests/test_policy_isolation.py) | `VERIFIED` | — |

## [#7](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/7) AC-07 · Execute isolated tasks in parallel with budgets, retry limits and resume

`LIVE_PENDING` · [خطة القبول](specs/AC-07.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#51](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/51) | T37 · تنفيذ مهمة واحدة داخل بيئة معزولة | [runtime](../tests/test_runtime.py) | `VERIFIED` | — |
| [#52](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/52) | T38 · إرسال مهمة معتمدة إلى Codex | [subscription](../tests/test_subscription.py) · [runner](../tests/test_subscription_runner.py) · [guard](../tests/test_guard.py) · [host_cli](../tests/test_host_cli.py) | `LIVE_PENDING` | تشغيل اشتراك Codex |
| [#53](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/53) | T39 · إرسال المهمة نفسها إلى Claude Code | [dispatch](../tests/test_dispatch.py) · [runner](../tests/test_subscription_runner.py) · [guard](../tests/test_guard.py) · [host_cli](../tests/test_host_cli.py) | `LIVE_PENDING` | تشغيل Claude Code وتقييم Delegate Skills |
| [#54](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/54) | T40 · جدولة المهام المستقلة والمتعارضة | [runtime](../tests/test_runtime.py) | `VERIFIED` | — |
| [#55](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/55) | T41 · تقييد المحاولات والتكلفة | [runtime](../tests/test_runtime.py) | `VERIFIED` | — |
| [#56](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/56) | T42 · استئناف بعد انقطاع أو تبديل الوكيل | [runtime](../tests/test_runtime.py) · [host_cli](../tests/test_host_cli.py) | `LIVE_PENDING` | التبديل بين مضيفين حقيقيين |
| [#57](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/57) | T43 · إيقاف آمن وتنظيف بيئة المهمة | [runtime](../tests/test_runtime.py) | `VERIFIED` | — |

## [#8](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/8) AC-08 · Synchronize GitHub work items and enforce branch and pull request rules

`LIVE_PENDING` · [خطة القبول](specs/AC-08.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#58](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/58) | T44 · ربط كل مهمة بتذكرة وعنصر مشروع | [tracker](../tests/test_tracker.py) · [quality_cli](../tests/test_quality_cli.py) | `LIVE_PENDING` | مستودع GitHub وProject V2 مؤقتان |
| [#59](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/59) | T45 · تسوية العمل دون اتصال | [tracker](../tests/test_tracker.py) | `LIVE_PENDING` | مستودع GitHub وProject V2 مؤقتان |
| [#60](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/60) | T46 · فتح طلب دمج مرتبط بالمهمة | [tracker](../tests/test_tracker.py) · [tracker_integration](../tests/test_tracker_integration.py) · [quality_cli](../tests/test_quality_cli.py) | `LIVE_PENDING` | مستودع GitHub وProject V2 مؤقتان |
| [#61](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/61) | T47 · تفعيل حماية الفرعين والتحقق منها | [tracker](../tests/test_tracker.py) | `LIVE_PENDING` | مستودع GitHub وProject V2 مؤقتان |
| [#62](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/62) | T48 · دمج اعتيادي وآخر حساس في staging | [tracker](../tests/test_tracker.py) | `LIVE_PENDING` | مستودع GitHub وProject V2 مؤقتان |
| [#63](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/63) | T49 · إصلاح عاجل وإرجاعه إلى staging | [tracker](../tests/test_tracker.py) | `LIVE_PENDING` | مستودع GitHub وProject V2 مؤقتان |

## [#9](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/9) AC-09 · Verify every change through five quality gates and independent acceptance

`LIVE_PENDING` · [خطة القبول](specs/AC-09.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#64](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/64) | T50 · تثبيت اختبارات قبول مستقلة قبل التطوير | [quality_provider](../tests/test_quality_provider.py) | `VERIFIED` | — |
| [#65](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/65) | T51 · فحص سلامة الكود والاختبارات الآلية | [quality_provider](../tests/test_quality_provider.py) · [quality_integration](../tests/test_quality_integration.py) · [quality_cli](../tests/test_quality_cli.py) | `LIVE_PENDING` | مزوّد فحوص المشروع الفعلي |
| [#66](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/66) | T52 · فحص الأسرار والتبعيات ومخاطر التغيير | [quality](../tests/test_quality.py) | `LIVE_PENDING` | فحوص التبعيات والأسرار الفعلية |
| [#67](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/67) | T53 · مراجعة المتطلبات والكود بالأدلة | [quality](../tests/test_quality.py) · [quality_integration](../tests/test_quality_integration.py) | `LIVE_PENDING` | مراجعة مستقلة |
| [#68](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/68) | T54 · جودة المنتج ورحلات المستخدم | [web_preview](../tests/test_web_preview.py) | `LIVE_PENDING` | المنصة غير الويب |
| [#69](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/69) | T55 · معاينة مؤقتة لطلب الدمج | [web_preview](../tests/test_web_preview.py) | `LIVE_PENDING` | معاينة مرشح حقيقي |
| [#70](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/70) | T56 · ربط البوابات الخمس بالدمج والإصلاح | [tracker](../tests/test_tracker.py) · [handoff](../tests/test_handoff.py) · [quality_cli](../tests/test_quality_cli.py) | `LIVE_PENDING` | نشر الفحوص الموثوقة |

## [#10](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/10) AC-10 · Deliver approved releases, rollback and customer handover

`LIVE_PENDING` · [خطة القبول](specs/AC-10.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#71](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/71) | T57 · تحضير إصدار من staging | [delivery_site](../tests/test_delivery_site.py) · [operations](../tests/test_operations.py) | `LIVE_PENDING` | طلب إصدار فعلي في مستودع مؤقت |
| [#72](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/72) | T58 · اختبار الاستعادة وترحيل البيانات | [policy_recovery](../tests/test_policy_recovery.py) · [recovery_integration](../tests/test_recovery_integration.py) | `VERIFIED` | — |
| [#73](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/73) | T59 · ترقية الحزمة المعتمدة ومراقبة صحتها | [delivery_site](../tests/test_delivery_site.py) · [delivery_integration](../tests/test_delivery_integration.py) | `LIVE_PENDING` | دمج الإصدار إلى الهدف التجريبي |
| [#74](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/74) | T60 · التعافي من انقطاع النشر | [delivery](../tests/test_delivery.py) · [delivery_integration](../tests/test_delivery_integration.py) | `VERIFIED` | — |
| [#75](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/75) | T61 · تسليم منتج قابل لإعادة التشغيل | [lifecycle](../tests/test_lifecycle.py) · [operations](../tests/test_operations.py) | `VERIFIED` | — |

## [#11](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/11) AC-11 · Maintain deployed products and evaluate factory improvements privately

`LIVE_PENDING` · [خطة القبول](specs/AC-11.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#76](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/76) | T62 · مراقبة محدودة بموافقة العميل | [delivery_monitoring](../tests/test_delivery_monitoring.py) · [monitoring_integration](../tests/test_monitoring_integration.py) | `VERIFIED` | — |
| [#77](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/77) | T63 · تحويل الأعطال المتكررة إلى تذكرة واحدة | [delivery_monitoring](../tests/test_delivery_monitoring.py) · [monitoring_integration](../tests/test_monitoring_integration.py) | `LIVE_PENDING` | ربط الحوادث بـ GitHub |
| [#78](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/78) | T64 · إصلاح حادثة والتحقق من زوالها | [delivery_monitoring](../tests/test_delivery_monitoring.py) · [monitoring_integration](../tests/test_monitoring_integration.py) | `LIVE_PENDING` | إصلاح موثّق في بيئة الاختبار |
| [#79](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/79) | T65 · تقرير تكلفة وجودة لكل مشروع | [delivery_monitoring](../tests/test_delivery_monitoring.py) | `VERIFIED` | — |
| [#80](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/80) | T66 · تجربة تحسين مشترك والتراجع عنه | [delivery_monitoring](../tests/test_delivery_monitoring.py) | `VERIFIED` | — |

## [#12](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/12) AC-12 · Expand verified specialties, domain packs, templates and plugins

`LIVE_PENDING` · [خطة القبول](specs/AC-12.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#81](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/81) | T67 · مصفوفة دعم التخصصات الـ27 | [catalog](../tests/test_catalog.py) | `VERIFIED` | — |
| [#82](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/82) | T68 · تثبيت إضافة مستقلة والتحقق من توافقها | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#83](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/83) | T69 · حزمة تعليم للويب والجوال | [plugins](../tests/test_plugins.py) · [pilots](../tests/test_pilots.py) | `LIVE_PENDING` | جهاز جوال ومتصفح |
| [#84](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/84) | T70 · حزمة الصحة للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#85](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/85) | T71 · حزمة المال للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#86](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/86) | T72 · حزمة الموارد البشرية للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#87](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/87) | T73 · حزمة التجارة للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#88](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/88) | T74 · حزمة الشحن للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#89](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/89) | T75 · حزمة الضيافة للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#90](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/90) | T76 · حزمة العقارات للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#91](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/91) | T77 · حزمة التصنيع للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#92](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/92) | T78 · حزمة الترفيه للمقابلة والقبول | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |
| [#93](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/93) | T79 · تركيب قوالب المشروع حسب الاختيار | [plugins](../tests/test_plugins.py) | `VERIFIED` | — |

## [#13](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/13) AC-13 · Establish the Claude Code baseline and measure AgentC on real tasks

`LIVE_PENDING` · [خطة القبول](specs/AC-13.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#94](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/94) | T80 · تجميد عينة القياس قبل التجربة | [benchmark](../tests/test_benchmark.py) · [benchmark_cli](../tests/test_benchmark_cli.py) | `LIVE_PENDING` | إذن عينة القياس |
| [#95](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/95) | T81 · قياس Claude Code منفرداً | [benchmark](../tests/test_benchmark.py) · [benchmark_cli](../tests/test_benchmark_cli.py) | `LIVE_PENDING` | جلسات Claude Code |
| [#96](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/96) | T82 · قياس AgentC على نفس الحالات | [benchmark](../tests/test_benchmark.py) · [benchmark_cli](../tests/test_benchmark_cli.py) | `LIVE_PENDING` | جلسات AgentC |
| [#97](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/97) | T83 · حساب قرار الاستمرار من نتائج مقترنة | [benchmark](../tests/test_benchmark.py) | `VERIFIED` | — |
| [#98](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/98) | T84 · تقرير المقارنة الفعلية وتجارب المهارات | [benchmark](../tests/test_benchmark.py) · [benchmark_cli](../tests/test_benchmark_cli.py) | `LIVE_PENDING` | نتائج مقترنة مقاسة |

## [#14](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/14) AC-14 · Ship a reversible installer and qualify the open-source release

`LIVE_PENDING` · [خطة القبول](specs/AC-14.md)

| القضية | نطاق الاختبار | الدليل المحلي | الحالة | الدليل المتبقي |
|---|---|---|---|---|
| [#99](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/99) | T85 · معاينة التثبيت وفحص المتطلبات | [setup](../tests/test_setup.py) | `VERIFIED` | — |
| [#100](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/100) | T86 · تثبيت بأمر واحد للمضيفين | [setup](../tests/test_setup.py) | `LIVE_PENDING` | استدعاء المضيفين |
| [#101](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/101) | T87 · الترقية والإزالة مع حفظ عمل العميل | [setup](../tests/test_setup.py) | `VERIFIED` | — |
| [#102](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/102) | T88 · دليل عربي وإنجليزي لمشروع جديد وقائم | [qualification](../tests/test_qualification.py) | `LIVE_PENDING` | جهاز نظيف بالمضيفين |
| [#103](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/103) | T89 · اختبار إصدار متكامل على مشروعين | [journeys](../tests/test_journeys.py) · [نتيجة التجربة](journey-validation.md) · [lifecycle](../tests/test_lifecycle.py) · [pilots](../tests/test_pilots.py) | `LIVE_PENDING` | المستودع التجريبي والمضيفان |
| [#104](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/104) | T90 · تطوير المصنع عبر قواعده نفسها | [self_update](../tests/test_self_update.py) · [quality_cli](../tests/test_quality_cli.py) | `LIVE_PENDING` | مراجعة مستقلة على GitHub |
| [#105](https://github.com/MahmoudAlmodalal/SoftwerFactory/issues/105) | T91 · تأهيل الحزمة المفتوحة للإطلاق | [qualification](../tests/test_qualification.py) · [evidence](../tests/test_evidence.py) · [التراخيص](license-review.md) | `LIVE_PENDING` | مراجعة الرخص وأدلة التأهيل |
