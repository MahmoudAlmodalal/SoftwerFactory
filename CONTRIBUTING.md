# Contributing to AgentC

Read the issue, its acceptance criteria and dependencies under
[specifications](docs/specs/README.md). Use synthetic records and temporary
projects. Keep credentials, private acceptance cases, approvals, transcripts,
customer code and raw evaluator output out of the repository.

1. Create a task branch off the approved base. Use Conventional Commits and
   reference existing issues. Include regression coverage through the public
   interface and exercise both success and denial.
2. Run `python3 -B -m unittest discover -s tests` from the root. The full Linux
   suite needs Git, Python 3.10+, PyYAML, system Python, libseccomp and
   Landlock ABI 3 or bubblewrap with namespace support. See the README for
   rendering dependencies. Set `AGENTC_BROWSER_TEST=1` for the additional
   synthetic browser journeys. Report missing facilities explicitly.
3. Explain the scope, evidence, migration and rollback in the PR. Require
   independent review and repeat checks when the candidate changes. Keep
   policy, evaluator and approval changes under separate owner review.
4. Use the [extension guide](packs/README.md) for new specialties. Record
   provenance, licensing, permissions, supported versions and reproduction
   steps. Verify any redistribution conditions before adding third-party
   content. Core contributions are under Apache-2.0.

## المساهمة

اربط التغيير بالقضية الحالية، وأضف اختبار نجاح واختبار رفض ببيانات اصطناعية.
اعرض أدلة الاختبار وحدود الدعم وخطة الرجوع في طلب الدمج. يلزم مراجع مستقل
للتغيير، ومراجعة منفصلة للسياسات وأدوات التقييم. لا تنشر أسراراً أو سجلات عملاء.
