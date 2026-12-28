# حزم المقابلة والإضافات المحلية

أضف `"domain": "education"` إلى إجابات المقابلة لاختيار حزمة. أسماء المجلدات هنا هي القيم المقبولة. اختر `"conversation_language": "en"` للإنجليزية. تُعرض المصطلحات وأسئلة المجال وسيناريوهات القبول ضمن `domain_pack`. تتشارك منصتا التعليم شرط القبول وتختلف خطوات الاختبار والمهارات المقترحة. يجب التحقق من مطابقة التقنية قبل اختيار المهارة. تتطلب الحالات التي تحمل `expert_review: true` مراجعة مختص. لا تثبت هذه الأمثلة جاهزية التنفيذ أو الامتثال.

## Local extension contract

From the repository root, inspect a local package before approving it.

```sh
tool=skills/agentc/scripts/plugins.py
python3 "$tool" domain education --language en
python3 "$tool" inspect packs/education
python3 "$tool" --root /path/to/project install packs/education --approve-sha256 REVIEWED_DIGEST
```

Review the source, license, risks, tests and full file list independently. Replace REVIEWED_DIGEST with the approved SHA-256 of the sorted JSON file-to-hash mapping. The digest detects changes after review. The operator remains responsible for authenticating the source.

A package contains a UTF-8 `manifest.yaml`. The first five fields below are mandatory. Use lowercase slugs for IDs, exact three-part versions, and a source identifier that can be independently checked.

```yaml
api: 1
id: teaching-tools
version: 1.0.0
license: Apache-2.0
source: local/teaching-tools
requires:
  education: 1.0.0
template_dependencies:
  classroom: [vue]
```

Include applicable `skills/<name>/`, `agents/`, `workflows/`, `templates/<component>/`, `tests/` and `README.md` files. Packages may contain up to 200 files and 4 MB in total. Symlinks are rejected. Install requirements separately first. Each skill, agent or workflow name has one active provider in the registry.

The project stores local snapshots in `.agentc/plugins/<id>/<digest>/`. The last entry for each ID in `.agentc/plugins.lock` is active. Installation archives data only. It never runs tests, launches agents, registers skills with a host or installs dependencies. The built-in interview reads the repository's bundled domain definitions. Third-party plugins cannot override them.

Use `update PATH --approve-sha256 REVIEWED_DIGEST` for a higher version. Use `rollback ID` to switch between the last two versions. Use `remove ID` to unregister all versions and delete only unchanged package files. Run one registry operation at a time.

## Template preview

```sh
python3 "$tool" --root /path/to/project preview
python3 "$tool" --root /path/to/project preview first/templates/classroom second/templates/reports
```

The first command previews a blank start. The second lists proposed paths, conflicts with other components or existing files, and declared dependencies awaiting approval. Both commands are read-only. Review template contents separately for undeclared dependencies.

## Planning and composing from installed plugins

Run `active` to inspect the validated active versions and their component groups.
Use `contract education --language en` after installing the bundled pack to obtain
the common acceptance scenario and separate mobile and web checks. Support
remains at the planning level until device or browser evidence is collected.

```sh
python3 "$tool" --root /path/to/project compose teaching-tools/classroom reporting/charts
python3 "$tool" --root /path/to/project compose teaching-tools/classroom reporting/charts --approve-sha256 PREVIEW_DIGEST --dependency vue
```

The first command previews the selected components. Omit components for a
blank start. Inspect the proposed contents and any undeclared dependencies
before applying. Use one `--dependency` per declared dependency. Apply copies
new files exclusively. Existing paths, hidden settings, symlinked destinations,
stale pins and changed snapshots stop the operation. No package manager runs.
Run once at a time in an idle project. Copied files belong to the project and
survive plugin removal.

لتركيب القوالب استخدم `compose` مع أسماء المكوّنات المثبتة. راجع البصمة
والملفات والتبعيات قبل الموافقة. يتوقف التركيب عند تعارض المسارات أو تغيّر
الحزمة. تبقى ملفات العميل عند إزالة الإضافة، ولا تُثبّت تبعيات تلقائياً.
