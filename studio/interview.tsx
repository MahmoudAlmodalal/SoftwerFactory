import { useEffect, useState } from "react";
import { Plus, Lightbulb } from "lucide-react";
import {
  Actions,
  Field,
  Tags,
  JsonField,
  config,
  entries,
  move,
  answer,
  set,
  useStudio,
  Doc,
  api,
} from "./shared";

function DocumentEditor() {
  const { doc, t, replace } = useStudio();
  const initial = JSON.stringify(doc, null, 2);
  const [text, write] = useState(initial);
  const [error, report] = useState("");
  useEffect(() => {
    write(initial);
    report("");
  }, [initial]);
  async function apply() {
    try {
      const next = JSON.parse(text);
      await api("preview", { doc: next });
      report("");
      replace(next);
    } catch (e: any) {
      report(e.message);
    }
  }
  return (
    <>
      <label className="field">
        <span>JSON</span>
        <textarea
          dir="ltr"
          aria-label="JSON"
          value={text}
          onChange={(e) => write(e.target.value)}
        />
      </label>
      {error && <p className="err">{error}</p>}
      <button disabled={text === initial} onClick={apply}>
        {t("تحقق وطبّق على المسودة", "Validate and apply to draft")}
      </button>
    </>
  );
}

export function Project() {
  const { t, doc, edit, state, meta, plan, guided } = useStudio();
  const q = config(doc).questions;
  const fields: Record<string, string> = {
    name: t("اسم المشروع", "Project name"),
    mode: t("نوع العمل", "Mode"),
    goal: t("الهدف", "Goal"),
    users: t("المستخدمون", "Users"),
    platforms: t("المنصات", "Platforms"),
    stack: t("التقنيات", "Stack"),
    languages: t("لغات الواجهة", "Languages"),
    constraints: t("القيود", "Constraints"),
    acceptance: t("شروط القبول", "Acceptance"),
    preserve: t("السلوك المطلوب الحفاظ عليه", "Preserve"),
    domain: t("المجال", "Domain"),
    conversation_language: t("لغة المقابلة", "Interview language"),
    experience: t("مستوى الشرح", "Experience"),
    services: t("التكاملات", "Services"),
    deployment: t("النشر", "Deployment"),
    rollback: t("خطة الاستعادة", "Rollback"),
  };
  const domains: Record<string,string> = {
    commerce:"التجارة", education:"التعليم", entertainment:"الترفيه",
    finance:"الخدمات المالية", healthcare:"الرعاية الصحية", hospitality:"الضيافة",
    hr:"الموارد البشرية", logistics:"الخدمات اللوجستية", manufacturing:"التصنيع",
    "real-estate":"العقارات",
  };
  const choices: Doc = {
    mode: [
      ["new",t("مشروع جديد","New project")],
      ["existing",t("مشروع قائم","Existing project")],
      ["feature",t("إضافة ميزة","Add a feature")],
      ["repair",t("إصلاح مشكلة","Fix a problem")],
      ["review",t("مراجعة المشروع","Review project")],
      ["migrate",t("ترحيل المشروع","Migrate project")],
    ],
    domain: meta.domains.map((key: string) => [key,t(domains[key] || key,key)]),
    conversation_language: [["ar","العربية"],["en","English"]],
    experience: [["technical",t("تقني","Technical")],["nontechnical",t("مبسّط","Plain language")]],
    budget: [["low",t("منخفضة","Low")],["standard",t("عادية","Standard")]],
    autonomy: [["delegate",t("تفويض","Delegate")],["manual",t("يدوي","Manual")]],
  };
  const render = (k: string, label: string) => {
    const opts = q[k]?.type === "choice" ? q[k].options : choices[k];
    const change = (v: any) => edit((d) => answer(k, v, d));
    if (k.startsWith("conflict-"))
      return (
        <Field
          key={k}
          label={label}
          value={doc.decisions?.[k]}
          options={[["preserve", t("احتفظ بالسلوك الحالي","Preserve")], ["migrate",t("ترحيل","Migrate")]]}
          on={(v) => edit((d) => set((d.decisions ??= {}), k, v))}
        />
      );
    if (Array.isArray(doc[k]) && doc[k].every((s: any) => typeof s === "string" && !/[,،]/.test(s)))
      return <Tags key={k} label={label} value={doc[k]} on={change} />;
    if (guided && typeof doc[k] === "object")
      return <p key={k}>{label} · {t("عدّل البيانات المركّبة في الوضع المتقدم","Edit structured data in advanced mode")}</p>;
    if (typeof doc[k] === "object")
      return <JsonField key={k} label={label} value={doc[k]} on={change} />;
    return (
      <Field
        key={k}
        label={label}
        value={doc[k]}
        hint={k === "name" ? state.project : undefined}
        multi={["goal", "acceptance", "preserve", "constraints"].includes(k)}
        options={opts}
        type={q[k]?.type === "number" ? "number" : "text"}
        on={change}
      />
    );
  };
  const more = { ...plan.questions };
  for (const [k, r] of entries(q))
    if (k.startsWith("x_") && plan.studio?.visible[k])
      more[k] = t(r.ar, r.en) || r.ar || r.en;
  for (const [k, r] of entries(meta.questions))
    if (doc[k] || more[k]) more[k] = t(q[k]?.ar || r.ar, q[k]?.en || r.en);
  for (const [k, label] of entries(plan.domain_pack?.questions))
    more[k] = label;
  for (const item of plan.observed?.conflicts || [])
    more[item.id] = item.reason;
  const extras = entries(more).filter(([k]) => !fields[k]);
  const primary = ["name", "mode", "goal", "acceptance"];
  const projectFields = entries(fields).map(([k,v]) => [k, t(q[k]?.ar,q[k]?.en) || v] as const);
  return (
    <>
      <section>
        <h3>{t("معلومات المشروع", "Project details")}</h3>
        <div className="grid">
          {projectFields.filter(([k])=>!guided || primary.includes(k)).map(([k,v])=>render(k,v))}
        </div>
        {guided && <details className="box">
          <summary>{t("تفاصيل المشروع الإضافية","Additional project details")}</summary>
          <div className="grid">{projectFields.filter(([k])=>!primary.includes(k)).map(([k,v])=>render(k,v))}</div>
        </details>}
      </section>
      {extras.length > 0 && (
        <details className="box" open={!guided}>
          <summary>{t("أسئلة المتابعة", "Follow-up questions")}</summary>
          <div className="grid">{extras.map(([k, v]) => render(k, v))}</div>
        </details>
      )}
      {!guided && <details className="box">
        <summary>
          {t("جميع إعدادات المشروع · JSON", "All project settings · JSON")}
        </summary>
        <DocumentEditor />
      </details>}
    </>
  );
}

function Conditions({ row, patch }: { row: Doc; patch: (p: Doc) => void }) {
  const { t, doc, meta } = useStudio(),
    terms: Doc[] = row.when || [];
  const fields = [
    ...new Set([...meta.fields, ...Object.keys(config(doc).questions)]),
  ].sort();
  return (
    <div className="conditions">
      <div className="line">
        <b>{t("إذا تحقّقت كل الشروط", "When all conditions match")}</b>
        <button
          onClick={() =>
            patch({
              when: [...terms, { field: "mode", op: "eq", value: "feature" }],
            })
          }
        >
          <Plus />
          {t("شرط", "Condition")}
        </button>
      </div>
      {terms.map((c, i) => {
        const change = (p: Doc) =>
          patch({
            when: terms.map((old, j) => (i === j ? { ...old, ...p } : old)),
          });
        return (
          <div className="line" key={i}>
            <Field
              label={t("الحقل", "Field")}
              value={c.field}
              options={fields}
              on={(field) => change({ field })}
            />
            <Field
              label={t("المقارنة", "Comparison")}
              value={c.op}
              options={[
                ["eq", t("يساوي", "Equals")],
                ["neq", t("لا يساوي", "Not equal")],
                ["contains", t("يحتوي", "Contains")],
                ["set", t("تمت الإجابة", "Answered")],
              ]}
              on={(op) => change({ op })}
            />
            {c.op !== "set" && (
              <Field
                label={t("القيمة", "Value")}
                value={c.value}
                on={(value) => change({ value })}
              />
            )}
            <Actions
              remove={() => patch({ when: terms.filter((_, j) => i !== j) })}
            />
          </div>
        );
      })}
    </div>
  );
}

export function Definitions({ rules = false }: { rules?: boolean }) {
  const { t, meta, doc, plan, edit, go } = useStudio(),
    section = rules ? "rules" : "questions";
  const local = doc.studio?.[section] || {},
    inherited = doc.studio?.template?.settings?.[section] || {};
  const defaults = rules ? {} : meta.questions;
  const rows: Doc = { ...defaults, ...config(doc)[section] };
  const sorted = Object.keys(rows).sort(
    (a, b) =>
      (rows[a].priority ?? 100) - (rows[b].priority ?? 100) ||
      (rules ? (a < b ? -1 : a > b ? 1 : 0) : 0),
  );
  const [id, setId] = useState(""),
    [opened, open] = useState("");
  const next = rules ? id : "x_" + id;
  function change(k: string, v: Doc | undefined) {
    edit((d) => {
      d.studio ??= {};
      set((d.studio[section] ??= {}), k, v);
    });
  }
  function reorder(i: number, j: number) {
    edit((d) => {
      d.studio ??= {};
      const dest = (d.studio[section] ??= {});
      move(sorted, i, j).forEach(
        (k, n) => (dest[k] = { ...rows[k], priority: n }),
      );
    });
  }
  return (
    <>
      <section>
        <div className="line">
          <Field
            ltr
            label={
              rules
                ? t("معرّف القاعدة", "Rule ID")
                : t("معرّف السؤال", "Question ID")
            }
            value={id}
            hint={rules ? "cli-tests" : "cli"}
            on={setId}
          />
          <button
            className="primary"
            disabled={!/^[a-zA-Z][\w-]{0,45}$/.test(id) || next in rows}
            onClick={() => {
              change(
                next,
                rules
                  ? { when: [], skill: "tdd" }
                  : { ar: id, en: id, type: "text" },
              );
              open(next);
              setId("");
            }}
          >
            <Plus />
            {rules
              ? t("إضافة قاعدة", "Add rule")
              : t("إضافة سؤال", "Add question")}
          </button>
        </div>
        <p>
          {rules
            ? t(
                "القواعد الأعلى تُطبّق أولاً. تعديلاتك اليدوية لها الأولوية.",
                "Top rules win. Manual changes take precedence.",
              )
            : t(
                "أجب عن الأسئلة من صفحة المشروع. إيقاف سؤال يخفيه عن المقابلة.",
                "Answer prompts in Project. Disable a question to hide it.",
              )}
        </p>
      </section>
      {!sorted.length && (
        <section className="empty">
          <Lightbulb />
          <h3>
            {t("جرّب قالب تطوير Python", "Try the Python project template")}
          </h3>
          <button onClick={() => go(9)}>
            {t("استعراض القوالب", "Explore templates")}
          </button>
        </section>
      )}
      {sorted.map((k, i) => {
        const row = rows[k],
          patch = (p: Doc) => change(k, { ...row, ...p });
        const matched = plan.studio?.matches.some((r: Doc) => r.id === k);
        const enabled = row.enabled !== false;
        return (
          <section className="definition" key={k}>
            <div className="line">
              <input
                type="checkbox"
                aria-label={k}
                checked={enabled}
                onChange={() => patch({ enabled: !enabled })}
              />
              <button
                className="bare grow"
                onClick={() => open(opened === k ? "" : k)}
              >
                {rules ? k : t(row.ar, row.en) || row.ar || row.en}
                {!rules && <code>{k}</code>}
              </button>
              {rules && matched && (
                <span className="pill">{t("مطبّقة", "Matched")}</span>
              )}
              <Actions
                up={i ? () => reorder(i, i - 1) : undefined}
                down={
                  i < sorted.length - 1 ? () => reorder(i, i + 1) : undefined
                }
                remove={local[k] ? () => change(k, undefined) : undefined}
              />
            </div>
            {opened === k && (
              <div className="body">
                <small>
                  {inherited[k]
                    ? t("من القالب", "Template")
                    : defaults[k]
                      ? t("افتراضي", "Default")
                      : t("مخصّص", "Custom")}{" "}
                  · {k}
                </small>
                {!rules && (
                  <div className="grid">
                    <Field
                      label="العربية"
                      value={row.ar}
                      on={(ar) => patch({ ar })}
                    />
                    <Field
                      label="English"
                      value={row.en}
                      on={(en) => patch({ en })}
                    />
                    {k.startsWith("x_") && (
                      <>
                        <Field
                          label={t("نوع الإجابة", "Answer type")}
                          value={row.type || "text"}
                          options={["text", "number", "choice"]}
                          on={(type) => patch({ type })}
                        />
                        {row.type === "choice" && (
                          <Tags
                            label={t("الخيارات", "Choices")}
                            value={row.options || []}
                            on={(options) => patch({ options })}
                          />
                        )}
                      </>
                    )}
                  </div>
                )}
                <Conditions row={row} patch={patch} />
                {rules && (
                  <>
                    <h4>{t("النتيجة", "Actions")}</h4>
                    <div className="grid">
                      <Field
                        label={t("ترشيح مهارة", "Suggest skill")}
                        value={row.skill}
                        options={meta.skills.map((e: Doc) => e.id)}
                        on={(v) => patch({ skill: v || undefined })}
                      />
                      <Field
                        label={t("إضافة تخصص", "Add category")}
                        value={row.category}
                        options={meta.categories}
                        on={(v) => patch({ category: v || undefined })}
                      />
                      {meta.roles.map((role: string) => (
                        <Field
                          key={role}
                          label={role}
                          value={row.assign?.[role]}
                          options={meta.hosts}
                          on={(v) =>
                            patch({
                              assign: { ...row.assign, [role]: v || undefined },
                            })
                          }
                        />
                      ))}
                    </div>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={!!row.feature}
                        onChange={(e) =>
                          patch({
                            feature: e.target.checked
                              ? { id: k, title: k }
                              : undefined,
                          })
                        }
                      />
                      {t("أضف ميزة للخطة", "Add a feature")}
                    </label>
                    {row.feature && (
                      <div className="grid">
                        {["id", "title", "acceptance"].map((x) => (
                          <Field
                            key={x}
                            label={x}
                            value={row.feature[x]}
                            on={(v) =>
                              patch({ feature: { ...row.feature, [x]: v } })
                            }
                          />
                        ))}
                        <Tags
                          label={t("الاعتماديات", "Dependencies")}
                          value={row.feature.depends || []}
                          on={(depends) =>
                            patch({ feature: { ...row.feature, depends } })
                          }
                        />
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </section>
        );
      })}
      {rules && (
        <details className="box">
          <summary>
            {t(
              "كلمات التعرّف على التقنيات والمجالات",
              "Technology and domain keywords",
            )}
          </summary>
          <div className="grid">
            {entries({ ...meta.signals, ...config(doc).signals }).map(
              ([k, v]) => (
                <Field
                  key={k}
                  label={k + " · |"}
                  value={v}
                  on={(x) =>
                    edit((d) => {
                      d.studio ??= {};
                      set((d.studio.signals ??= {}), k, x);
                    })
                  }
                />
              ),
            )}
          </div>
        </details>
      )}
    </>
  );
}
