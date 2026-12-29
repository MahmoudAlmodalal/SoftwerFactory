# AgentC Studio

## الاستخدام من المحادثة

اطلب مثلًا «طبّق قالب تطوير Python على مسودة المشروع، وأضف سؤالًا عن التوافق مع الإصدارات السابقة. ورّيني الفرق قبل الحفظ». المهارة تستخدم الأوامر أدناه في المجلد الذي تختاره. تبقى التعديلات غير المحفوظة داخل التبويب حتى تختار **حفظ كمسودة** أو **حفظ التعديلات**. تراجع اللوحة رقم النسخة كل ثلاث ثوانٍ. عند تعارض نسختين قارن بينهما ثم اختر نسخة وراجعها قبل الحفظ.

## Shared state

Use `./agentc` from the factory root or `python3 <skill-dir>/scripts/agentc.py` from either installed host. Add `--project <directory>` to each command. No live model, installation or network search is needed. Do not share the Studio URL or store credentials in a project or template.

- `config state` shows the saved answers, current document (`doc`), draft status, available template versions, metadata and history. `config status` returns only the current `etag`.
- `config preview --input -` evaluates a JSON merge patch against the draft, or against saved answers when no draft exists. Nested objects merge, arrays replace lists and null removes a key. Preview without an input for the current draft. Compare `studio.matches`, `questions`, `phase2.team`, `phase2.backlog` and `impact`. The latter compares to the last generated revision when available.
- `config draft --etag VALUE --input -` writes the reviewed patch as a shared draft. `config save --etag VALUE` saves the current draft and archives the prior answers. `config discard --etag VALUE` drops the shared draft. Every write requires the current etag returned by the prior read or write. Read state again on a conflict. If a legacy command edited saved answers underneath the draft, compare `saved` and `doc` and merge deliberately before using `--resolve`.
- `config generate --etag VALUE` creates a planning revision from saved answers. Complete diagram facts first or explicitly select `none` for text only. Follow the existing interview and architecture review process. Read the resulting `revision` path for PRD.md, roadmap.md, team.md and architecture-review.md. Generation is separate from approval.
- `config snapshot --id ID` reads a historical document. `config restore --id ID --etag VALUE` brings that version back into the draft. Use the IDs returned by `config state`. Restoration changes planning inputs only.
- `templates list` lists versions. Inspect `templates template --name python-project --version 1` before using `templates apply --name python-project --version 1 --etag VALUE`. Applying a template updates the draft. Omit the version to explicitly pick the newest. Save the current customizations as a new personal version with `templates publish --name my-python --etag VALUE`. This command writes a local file only.

## Example patch for an existing AgentC project

Pass this JSON to preview. Preserve any existing features and decisions when preparing a real patch.

```json
{
  "mode": "feature",
  "name": "AgentC",
  "goal": "Compare two saved plans",
  "routing": {"tokens": 9000},
  "studio": {
    "questions": {
      "x_cli": {
        "ar": "هل يتغيّر أمر في الطرفية؟",
        "en": "Does the CLI change?",
        "type": "choice",
        "options": ["yes", "no"],
        "when": [{"field": "mode", "op": "eq", "value": "feature"}]
      }
    },
    "rules": {
      "compat": {
        "priority": 10,
        "when": [{"field": "x_cli", "op": "eq", "value": "yes"}],
        "skill": "tdd",
        "assign": {"Reviewer": "claude"},
        "feature": {"id": "cli-tests", "title": "Test CLI compatibility", "allowed_paths": ["tests"]}
      }
    }
  }
}
```

Add `{"x_cli":"yes"}` to the draft to see the feature, then try `no`. To retain a suggested feature, select **Customize and keep** in Plan or add a manual feature with the same ID. Untouched suggestions disappear when their rule stops matching. An invalid dependency blocks saving until fixed.

Question and rule maps use stable ASCII IDs. Custom question IDs start with `x_`. Use `text`, `number` or `choice` and provide at least one localized label. Store answers as strings. Conditions are conjunctive and support `set`, `eq`, `neq` and `contains`. Hidden custom replies remain in the source document but cannot trigger rules or appear in the generated brief. Rules run once, ordered by ascending priority then ID. Set `enabled` to false to disable an inherited definition. Available actions are `feature`, `category`, `skill` and `assign`. Manual feature and role overrides win. The existing resolver still checks eligibility. Configure ordered agents, models and tokens via the interview's routing settings.

## Storage and maintenance

Factory defaults are bundled with the skill. The project pins a template snapshot in `studio.template`. Project overrides apply on top of that snapshot. The personal library at `~/.config/agentc/templates/` stores definitions, rule actions and routing preferences. Review their contents before reuse. Project answers, local exclusions, approval records and generated plans are excluded. Keep `.agentc/discovery/` and `.agentc/studio/` out of Git. Legacy commands use the saved answers, while Studio commands can inspect a pending draft. Sessions have a 1 MiB document limit.

The dashboard uses local React, TypeScript and bundled fonts. From the repository root, rebuild with `npm --prefix studio ci --ignore-scripts` and `npm --prefix studio run build`. Ship the generated assets and NOTICE.txt with the Python package. Run `python3 -B -m unittest discover -s tests -p test_studio.py` and, with playwright-core on NODE_PATH and AGENTC_CHROMIUM pointing to a Chromium executable, `node studio/test.cjs`. The browser check uses a temporary project and personal library.
