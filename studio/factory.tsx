import { useEffect, useState } from "react";
import {
  Boxes,
  CheckCircle2,
  Database,
  Download,
  Play,
  RotateCcw,
} from "lucide-react";
import { api, Doc, useStudio } from "./shared";

function download(name: string, blob: Blob) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

function downloadZip(name: string, bundle: string) {
  const bytes = Uint8Array.from(atob(bundle), (c) => c.charCodeAt(0));
  download(name, new Blob([bytes], { type: "application/zip" }));
}

const localEnglish: Record<string, [string, string]> = {
  booking: [
    "Bookings",
    "Reject duplicate slots and allow rebooking after cancellation.",
  ],
  catalog: ["Products", "Reject duplicate names and negative prices."],
  cart: ["Shopping cart", "Recalculate the total after an item is removed."],
  checkout: [
    "Demo checkout",
    "Reject empty orders and record totals without billing.",
  ],
  tasks: ["Tasks", "Save tasks, mark them done and undo completion."],
  expenses: ["Expenses", "Reject negative amounts and sum expenses."],
  contacts: ["Contacts", "Prevent duplicate phone numbers and allow removal."],
  dashboard: [
    "Dashboard",
    "Update record counts after additions and removals.",
  ],
};

const pendingEnglish: Record<string, string> = {
  "الحسابات والصلاحيات": "Accounts and permissions",
  الإشعارات: "Notifications",
  "الدفع الحقيقي": "Payment processing",
  النشر: "Deployment",
  "تحصيل المدفوعات": "Payment processing",
  "الإشعارات الخارجية": "External notifications",
  "النشر الخارجي": "External deployment",
  "مزامنة البيانات": "Data sync",
};

function LocalPlan({
  plan,
  run,
  result,
  onBuild,
  locked,
}: {
  plan: Doc;
  run: Doc;
  result?: Doc;
  onBuild: () => void;
  locked: boolean;
}) {
  const { t } = useStudio();
  const tasks: Doc[] = plan.board.tasks;
  const done = new Set(
    (run.events || [])
      .filter((e: Doc) =>
        ["installed", "built", "resumed", "repaired", "passed"].includes(
          e?.status,
        ),
      )
      .map((e: Doc) => e.task),
  );
  const completed = tasks.filter((task) => done.has(task.id)).length;
  const roles: Record<string, string> = {
    Planner: t("تجهيز المهارة", "Prepare skill"),
    Developer: t("البناء", "Build"),
    Reviewer: t("الاختبار", "Test"),
  };
  const title = (f: Doc) => t(f.title, localEnglish[f.id]?.[0] || f.title);
  return (
    <div className="factory-panel">
      <h3>{t("نسخة محلية", "Offline prototype")}</h3>
      <p>
        {t(
          plan.limits,
          "An Arabic app for sample data in one browser. Accounts, payments, messages and deployment are excluded.",
        )}
      </p>
      <ol>
        {plan.board.features.map((f: Doc) => (
          <li key={f.id}>
            <b>{title(f)}</b> ·{" "}
            {t(f.acceptance, localEnglish[f.id]?.[1] || f.acceptance)}
          </li>
        ))}
      </ol>
      <details>
        <summary>
          {tasks.length} {t("مهمة · تفاصيل الأدوات", "tasks · tool details")}
        </summary>
        {plan.board.features.map((f: Doc) => (
          <div key={f.id} className="factory-step">
            <b>{title(f)}</b>
            {tasks
              .filter((task) => task.feature === f.id)
              .map((task: Doc) => (
                <div className="line" key={task.id}>
                  {done.has(task.id) && (
                    <CheckCircle2 aria-label={t("اكتمل", "Done")} />
                  )}
                  {roles[task.role] || task.objective}
                  <bdi>{task.skills.join(", ")}</bdi>
                </div>
              ))}
          </div>
        ))}
        {plan.mcp.length > 0 && <bdi>MCP · {plan.mcp.join(", ")}</bdi>}
      </details>
      {run.status !== "new" && (
        <div className="factory-progress" role="status">
          <div className="line">
            <b className="grow">
              {run.status === "failed"
                ? t(
                    "توقّف البناء. أعد المحاولة لاستكمال الخطوات المتبقية.",
                    "Build stopped. Retry to resume the remaining steps.",
                  )
                : run.status === "complete"
                  ? t("اكتمل البناء والاختبار", "Build and tests complete")
                  : completed === tasks.length
                    ? t("جارٍ فحص الحزمة", "Checking the package")
                    : t("جارٍ البناء والاختبار", "Building and testing")}
            </b>
            <bdi>
              {completed} / {tasks.length}
            </bdi>
          </div>
          <progress
            aria-label={t("المهام المكتملة", "Completed tasks")}
            value={completed}
            max={tasks.length}
          />
          {typeof run.error === "string" && <small>{run.error}</small>}
        </div>
      )}
      {!result ? (
        <button
          type="button"
          className="primary"
          disabled={locked}
          onClick={onBuild}
        >
          {run.status === "new" ? <Play /> : <RotateCcw />}
          {run.status === "complete"
            ? t("إعادة التحقق وتجهيز التنزيل", "Verify again for download")
            : run.status === "failed"
              ? t("استئناف البناء", "Resume build")
              : run.status === "running"
                ? t("جارٍ العمل…", "Working…")
                : t("ابدأ البناء والاختبار", "Build and test")}
        </button>
      ) : (
        <>
          <h3>
            {t(
              "نجحت اختبارات المنطق · افتح ملف التطبيق في المتصفح",
              "Logic checks passed · open the app file in your browser",
            )}
          </h3>
          <div className="line">
            <button
              type="button"
              className="primary"
              onClick={() =>
                download(
                  "index.html",
                  new Blob([result.page], { type: "text/html" }),
                )
              }
            >
              <Download />
              {t("ملف التطبيق", "App file")}
            </button>
            <button
              type="button"
              onClick={() => downloadZip("app.zip", result.bundle)}
            >
              <Download />
              {t("المشروع والاختبارات", "Project and tests")} · ZIP
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function Handoff({ agents, locked }: { agents: Doc; locked: boolean }) {
  const { t, doc, state, replace, go } = useStudio();
  const { assignments, team, budget } = agents.capabilities || {};
  const questions = Object.values(agents.questions || {});
  const routingChanged =
    JSON.stringify(doc.routing) !== JSON.stringify(state.saved?.routing);
  const empty =
    !doc.features?.length &&
    !doc.goal &&
    !doc.studio?.workflow &&
    !routingChanged;
  return (
    <>
      <h3>
        {t(
          "مسودة تحتاج مراجعة قبل التنفيذ",
          "Review this draft before execution",
        )}
      </h3>
      {budget && (
        <small>
          {t("سقف الاستهلاك المقترح", "Proposed token limit")} ·{" "}
          {budget.limit.toLocaleString()} {t("رمز", "tokens")} ·{" "}
          {t("المخصّص للمهام", "Allocated to tasks")} ·{" "}
          {budget.allocated.toLocaleString()}
        </small>
      )}
      {team?.blocked && (
        <p className="note err">
          {t(
            "جهّز مضيفاً للبرمجة قبل تشغيل الوكلاء.",
            "Configure a coding host before running agents.",
          )}
        </p>
      )}
      <ol>
        {agents.doc.features.map((f: Doc) => {
          const assignment = assignments?.[f.id];
          return (
            <li key={f.id}>
              <bdi>{f.title}</bdi>
              {!!assignment?.skills?.length && (
                <small>
                  {t("مهارات", "Skills")} ·{" "}
                  <bdi>{assignment.skills.join(", ")}</bdi>
                </small>
              )}
              {!!assignment?.mcp?.length && (
                <small>
                  {t("اتصالات مقترحة", "Suggested MCP servers")} ·{" "}
                  <bdi>{assignment.mcp.join(", ")}</bdi>
                </small>
              )}
            </li>
          );
        })}
      </ol>
      {!!questions.length && (
        <>
          <b>
            {t(
              "أكمل هذه التفاصيل في المسودة",
              "Complete these details in the draft",
            )}
          </b>
          <ul>
            {questions.map((q, i) => (
              <li key={i} dir="auto">
                {String(q)}
              </li>
            ))}
          </ul>
        </>
      )}
      <details>
        <summary>
          {t("الفريق والمهارات والاتصالات", "Team, skills and connections")}
        </summary>
        {Object.entries(team?.assign || {}).map(([role, host]) => (
          <div key={role} dir="auto">
            {[role, host, team.models?.[String(host)]]
              .filter(Boolean)
              .join(" · ")}
          </div>
        ))}
        {[...agents.skills, ...agents.mcp].map((s: Doc) => (
          <div key={s.id} dir="auto">
            {s.id} · {s.status}
          </div>
        ))}
      </details>
      {agents.brief && (
        <details>
          <summary>
            {t(
              "متطلبات المشروع وترتيب التنفيذ",
              "Requirements and execution order",
            )}
          </summary>
          {agents.brief.architecture.components.map((item: Doc) => {
            const req = agents.brief.prd.requirements.find(
              (r: Doc) => r.id === item.id,
            );
            return (
              <div className="factory-step" key={item.id}>
                <b>
                  {t("المرحلة", "Stage")} {item.wave} ·{" "}
                  <bdi>{req?.title || item.id}</bdi>
                </b>
                <p dir="auto">{req?.acceptance}</p>
                <small dir="ltr">{item.allowed_paths.join(", ")}</small>
              </div>
            );
          })}
          <button
            type="button"
            onClick={() =>
              download(
                "project-brief.json",
                new Blob([JSON.stringify(agents.brief, null, 2)], {
                  type: "application/json",
                }),
              )
            }
          >
            <Download />
            {t(
              "تنزيل المتطلبات والمعمارية",
              "Download requirements and architecture",
            )}
          </button>
        </details>
      )}
      <p>
        {empty
          ? t(
              "راجع بيانات المشروع واحفظ الخطة، ثم افتح غرفة التحكم لمحاكاة التنفيذ ومراجعة الصلاحيات.",
              "Check project details and save the plan. Open the control room to simulate the run and review permissions.",
            )
          : t(
              "لهذا المشروع خطة سابقة أو إعدادات توجيه غير محفوظة. نزّل المسودة الجديدة لمراجعتها دون تغيير المشروع.",
              "This project has a plan or unsaved routing changes. Download the new draft to review it separately.",
            )}
      </p>
      <div className="line">
        {empty && (
          <button
            type="button"
            className="primary"
            disabled={locked}
            onClick={() => {
              replace({
                ...agents.doc,
                ...doc,
                goal: agents.doc.goal,
                routing: agents.doc.routing,
                features: agents.doc.features,
                studio: { ...doc.studio, ...agents.doc.studio },
              });
              go(1);
            }}
          >
            {t("تحرير الخطة في الاستوديو", "Edit in Studio")}
          </button>
        )}
        <button
          type="button"
          onClick={() =>
            download(
              "workflow.json",
              new Blob([JSON.stringify(agents.doc, null, 2)], {
                type: "application/json",
              }),
            )
          }
        >
          <Download />
          {t("تنزيل الخطة", "Download workflow")}
        </button>
      </div>
    </>
  );
}

type Definition = {
  title: string;
  fields: [string, string][];
  unique?: number[];
  sum?: number;
};
type FormPlan = { forms: [Definition] };
type Field = { label: string; type: string; unique: boolean; total: boolean };
const blankField = (): Field => ({
  label: "",
  type: "text",
  unique: false,
  total: false,
});

function FormDesigner({
  initial,
  locked,
  submit,
  cancel,
}: {
  initial?: Definition;
  locked: boolean;
  submit: (forms: FormPlan) => void;
  cancel?: () => void;
}) {
  const { t } = useStudio();
  const [title, setTitle] = useState(initial?.title || "");
  const [fields, setFields] = useState<Field[]>(
    () =>
      initial?.fields.map(([label, type], i) => ({
        label,
        type,
        unique: initial.unique?.includes(i) || false,
        total: initial.sum === i,
      })) || [blankField()],
  );
  const [error, warn] = useState("");
  function change(i: number, patch: Partial<Field>) {
    warn("");
    setFields(
      fields.map((row, index) =>
        index === i
          ? { ...row, ...patch }
          : patch.total
            ? { ...row, total: false }
            : row,
      ),
    );
  }
  function preview() {
    const clean = (s: string) => s.trim().normalize("NFC").replace(/ +/g, " ");
    const names = fields.map((f) => clean(f.label));
    if (
      [clean(title), ...names].some(
        (n) =>
          !/^\p{L}[\p{L}\p{Nd} \u064b-\u065f\u0670]*$/u.test(n) ||
          /^(true|false|yes|no|on|off|null)$/i.test(n),
      )
    ) {
      warn(
        t(
          "ابدأ كل اسم بحرف واستخدم حروفاً وأرقاماً ومسافات فقط. اختر اسماً وصفياً.",
          "Use descriptive names beginning with a letter. Only letters, numbers and spaces are allowed.",
        ),
      );
      return;
    }
    if (new Set(names.map((n) => n.toLowerCase())).size !== names.length) {
      warn(
        t(
          "اختر اسماً مختلفاً لكل حقل.",
          "Use a different name for each field.",
        ),
      );
      return;
    }
    const unique = fields.flatMap((f, i) => (f.unique ? [i] : []));
    const sum = fields.findIndex((f) => f.total);
    submit({
      forms: [
        {
          title: clean(title),
          fields: fields.map((f, i) => [names[i], f.type]),
          ...(unique.length ? { unique } : {}),
          ...(sum >= 0 ? { sum } : {}),
        },
      ],
    });
  }
  return (
    <form
      className="factory-panel factory-designer"
      onSubmit={(e) => {
        e.preventDefault();
        preview();
      }}
    >
      <h3>{t("صمّم نموذجاً محلياً", "Design an offline form")}</h3>
      <p>
        {t(
          "حدّد الحقول المطلوبة لسجل واحد. يمكنك إضافة سجلات وحذفها وحفظها في هذا المتصفح.",
          "Define the required fields for a record. Add, delete and save records in this browser.",
        )}
      </p>
      <label>
        {t("اسم النموذج", "Form name")}
        <input
          required
          disabled={locked}
          dir="auto"
          maxLength={72}
          value={title}
          placeholder={t("مثلاً، سجل التوريدات", "For example, Supply log")}
          onChange={(e) => {
            setTitle(e.target.value);
            warn("");
          }}
        />
      </label>
      {fields.map((f, i) => (
        <div key={i} className="factory-field">
          <label>
            {t("اسم الحقل", "Field name")} {i + 1}
            <input
              required
              dir="auto"
              maxLength={48}
              disabled={locked}
              placeholder={t("مثلاً، الصنف", "For example, Item")}
              value={f.label}
              onChange={(e) => change(i, { label: e.target.value })}
            />
          </label>
          <label>
            {t("نوع الحقل", "Field type")} {i + 1}
            <select
              disabled={locked}
              value={f.type}
              onChange={(e) =>
                change(i, { type: e.target.value, total: false })
              }
            >
              <option value="text">{t("نص", "Text")}</option>
              <option value="number">
                {t("رقم غير سالب", "Nonnegative number")}
              </option>
              <option value="tel">{t("هاتف", "Phone")}</option>
              <option value="datetime-local">
                {t("تاريخ ووقت", "Date and time")}
              </option>
            </select>
          </label>
          <div className="line">
            <label className="check">
              <input
                type="checkbox"
                aria-label={
                  t("منع التكرار للحقل", "Unique field") + " " + (i + 1)
                }
                checked={f.unique}
                disabled={locked}
                onChange={(e) => change(i, { unique: e.target.checked })}
              />
              {t("منع التكرار", "Prevent duplicates")}
            </label>
            {f.type === "number" && (
              <label className="check">
                <input
                  type="checkbox"
                  aria-label={t("جمع الحقل", "Sum field") + " " + (i + 1)}
                  checked={f.total}
                  disabled={locked}
                  onChange={(e) => change(i, { total: e.target.checked })}
                />
                {t("عرض المجموع", "Show total")}
              </label>
            )}
            {fields.length > 1 && (
              <button
                type="button"
                className="bare"
                disabled={locked}
                onClick={() => {
                  warn("");
                  setFields(fields.filter((_, j) => i !== j));
                }}
              >
                {t("حذف الحقل", "Remove field")} {i + 1}
              </button>
            )}
          </div>
        </div>
      ))}
      <small>
        {t(
          "عند اختيار عدة حقول لمنع التكرار، يشترط تطابقها معاً لرفض السجل. يمكنك جمع حقل رقمي واحد.",
          "Selecting several unique fields blocks only an exact combination. One numeric field can be totaled.",
        )}
      </small>
      {error && (
        <p className="note err" role="alert">
          {error}
        </p>
      )}
      <div className="line">
        <button
          type="button"
          disabled={locked || fields.length >= 12}
          onClick={() => setFields([...fields, blankField()])}
        >
          {t("إضافة حقل", "Add field")}
        </button>
        <button type="submit" disabled={locked} className="primary">
          {t("مراجعة النموذج", "Review form")}
        </button>
        {cancel && (
          <button type="button" disabled={locked} onClick={cancel}>
            {t("إلغاء", "Cancel")}
          </button>
        )}
      </div>
    </form>
  );
}

function RecordsPlan({
  plan,
  archive,
  locked,
  build,
  close,
}: {
  plan: Doc;
  archive?: Doc;
  locked: boolean;
  build: () => void;
  close: () => void;
}) {
  const { t } = useStudio();
  const { entities, reports, roles, pending } = plan.schema;
  const titles = new Map<string, string>(
    entities.map((e: Doc) => [e.id, e.title]),
  );
  const access: Record<string, string> = {
    admin: t("مدير بما في ذلك الحذف", "Admin including deletion"),
    editor: t("إضافة وتعديل", "Add and edit"),
    viewer: t("قراءة فقط", "Read only"),
  };
  const types: Record<string, string> = {
    text: t("نص", "Text"),
    number: t("رقم", "Number"),
    date: t("تاريخ", "Date"),
    reference: t("مرتبط بـ", "Linked to"),
  };
  return (
    <div className="factory-panel factory-records">
      <div className="line">
        <h3 className="grow">
          <bdi>{plan.schema.title}</bdi>
        </h3>
        <button
          type="button"
          className="bare"
          onClick={close}
          disabled={locked}
        >
          {t("رجوع", "Back")}
        </button>
      </div>
      <p>
        {t(
          "تطبيق محلي بقاعدة بيانات على جهازك. استخدم بيانات تجريبية فقط.",
          "A local database app on your computer. Use sample data only.",
        )}
      </p>
      <small>
        <bdi>Python + SQLite</bdi> · {plan.board.tasks.length}{" "}
        {t("مهمة", "tasks")} · {entities.length} {t("جداول", "tables")}
      </small>
      <div className="factory-tables">
        {entities.map((entity: Doc) => (
          <details key={entity.id}>
            <summary>
              <bdi>{entity.title}</bdi>
              <small>
                {entity.fields.length} {t("حقول", "fields")}
              </small>
            </summary>
            {entity.fields.map((f: Doc) => (
              <div key={f.name}>
                <bdi>{f.label}</bdi> · {types[f.type]}{" "}
                {f.ref && <bdi>{titles.get(f.ref)}</bdi>}
                {!f.required && t(" · اختياري", " · Optional")}
              </div>
            ))}
            {entity.unique.map((names: string[]) => (
              <small key={names.join(",")}>
                {t("منع التكرار", "Unique")} ·{" "}
                <bdi>
                  {names
                    .map(
                      (key) =>
                        entity.fields.find((f: Doc) => f.name === key)?.label,
                    )
                    .join(" + ")}
                </bdi>
              </small>
            ))}
          </details>
        ))}
      </div>
      {reports.length > 0 && (
        <small>
          {t("تقارير عدد السجلات", "Record counts")} ·{" "}
          {reports.map((r: Doc) => titles.get(r.entity)).join(t("، ", ", "))}
        </small>
      )}
      <small>
        {t("الصلاحيات", "Access")} ·{" "}
        {roles.map((r: string) => access[r]).join(t("، ", ", "))}
      </small>
      {!!pending.length && (
        <p className="note">
          {t("خارج نطاق التطبيق", "Outside this build")} ·{" "}
          {pending
            .map((s: string) => t(s, pendingEnglish[s] || s))
            .join(t("، ", ", "))}
        </p>
      )}
      {archive ? (
        <>
          <button
            className="primary"
            type="button"
            onClick={() => downloadZip("records.zip", archive.bundle)}
          >
            <Download />
            {t("تنزيل تطبيق قاعدة البيانات", "Download database app")} · ZIP
          </button>
          <h4>{t("كيف تشغّله على جهازك؟", "How to run it locally")}</h4>
          <ol>
            <li>
              {t(
                "فكّ ضغط الملف وافتح الطرفية داخل المجلد الذي يحتوي على server.py.",
                "Extract the ZIP and open a terminal in the folder containing server.py.",
              )}
            </li>
            <li>
              {t(
                "باستخدام بايثون 3.11 أو أحدث، شغّل الاختبارات ثم الخادم.",
                "With Python 3.11 or later, run the tests then the server.",
              )}
              <code dir="ltr">python3 -I check.py</code>
              <code dir="ltr">python3 -I server.py</code>
            </li>
            <li>
              {t(
                "افتح الرابط المحلي الظاهر في الطرفية. أدخل رمز الدور المناسب واحتفظ بالرموز سراً.",
                "Open the local URL printed in the terminal. Enter the token for your role and keep the tokens private.",
              )}
            </li>
          </ol>
          <details>
            <summary>{t("بصمة حزمة التنزيل", "Download checksum")}</summary>
            <code dir="ltr">SHA-256 · {archive.sha256}</code>
          </details>
        </>
      ) : (
        <button
          type="button"
          className="primary"
          disabled={locked}
          onClick={build}
        >
          <Play />
          {t("ابنِ تطبيق قاعدة البيانات", "Build database app")}
        </button>
      )}
    </div>
  );
}

export function Factory({
  goal,
  disabled,
}: {
  goal: string;
  disabled: boolean;
}) {
  const { t, state } = useStudio();
  const [plan, preview] = useState<Doc>();
  const [records, setRecords] = useState<Doc>();
  const [archive, setArchive] = useState<Doc>();
  const [run, update] = useState<Doc>({ status: "new" });
  const [result, finish] = useState<Doc>();
  const [agents, route] = useState<Doc>();
  const [busy, wait] = useState("");
  const [error, warn] = useState("");
  const [mode, select] = useState("balanced");
  const [editing, edit] = useState(false);
  const key = "factory-preview:" + state.workspace;
  const locked = !!busy || disabled || run.status === "running";

  async function request(action: string, forms?: FormPlan) {
    wait(action);
    warn("");
    if (action === "build") update({ status: "running", events: [] });
    try {
      if (action === "records.plan") {
        setRecords(
          await api("factory.records.plan", { goal, etag: state.etag }),
        );
        setArchive(undefined);
        return;
      }
      if (action === "records.build") {
        const output = await api("factory.records.build", {
          goal,
          id: records!.id,
          etag: state.etag,
        });
        if (output.status !== "complete" || !output.bundle) {
          throw new Error(
            t("تعذّر تجهيز الحزمة.", "The build did not produce a package."),
          );
        }
        setArchive(output);
        return;
      }
      const response = await api("factory." + action, {
        goal,
        id: action === "plan" ? undefined : plan?.id,
        forms: action === "build" ? plan?.customInput : forms,
        etag: state.etag,
        mode,
      });
      if (action === "plan") {
        preview({ ...response, customInput: forms });
        update({ status: "new" });
        finish(undefined);
        route(undefined);
        edit(false);
        sessionStorage.setItem(key, goal);
        if (forms) sessionStorage.setItem(key + ":form", JSON.stringify(forms));
        else sessionStorage.removeItem(key + ":form");
      }
      if (action === "build") {
        finish(response);
        update({ status: "complete", events: response.events });
      }
      if (action === "agents") route(response);
    } catch (e: any) {
      warn(e.message);
      if (action === "build")
        update((current) => ({ ...current, status: "failed" }));
    } finally {
      wait("");
    }
  }

  // Remounting for an edited goal only restores the last read-only preview.
  useEffect(() => {
    if (goal && sessionStorage.getItem(key) === goal) {
      const saved = sessionStorage.getItem(key + ":form");
      try {
        void request("plan", saved ? JSON.parse(saved) : undefined);
      } catch {
        sessionStorage.removeItem(key + ":form");
      }
    }
  }, [key, goal]);
  const building = busy === "build";
  useEffect(() => {
    if (!plan?.board.features.length || result) return;
    let cancelled = false;
    let timer: number;
    async function poll() {
      try {
        const next = await api("factory.status", {
          goal,
          id: plan!.id,
          forms: plan!.customInput,
        });
        if (cancelled) return;
        if (!building || next.status === "running") update(next);
        if (!building && next.status !== "running") return;
      } catch {
        if (cancelled) return;
        if (!building) {
          update((current) =>
            current.status === "running"
              ? { ...current, status: "failed" }
              : current,
          );
          return;
        }
      }
      timer = window.setTimeout(poll, 450);
    }
    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [plan, goal, building, result]);
  return (
    <div className="factory">
      {!records && !editing && (
        <div className="line">
          {!plan && (
            <>
              <button
                type="button"
                disabled={locked || !goal}
                onClick={() => request("plan")}
              >
                <Boxes />
                {t("خطّط لبناء تطبيق", "Plan an app")}
              </button>
              <small>
                {t(
                  "جرّب «نظام حجوزات عيادة» أو «متجر مع سلة ودفع».",
                  "Try “clinic bookings” or “online store with checkout”.",
                )}
              </small>
            </>
          )}
          <button
            type="button"
            disabled={locked || !goal}
            onClick={() => request("records.plan")}
          >
            <Database />
            {t("خطّط لتطبيق بقاعدة بيانات", "Plan a database app")}
          </button>
          <small>
            {t(
              "مثلاً مدرسة فيها طلاب وحضور وامتحانات وتقارير.",
              "Try a school with students, attendance, exams and reports.",
            )}
          </small>
        </div>
      )}
      {busy && !building && (
        <p role="status">
          {busy === "records.build"
            ? t(
                "جارٍ بناء التطبيق وتجهيز التنزيل…",
                "Building the app and preparing the download…",
              )
            : t("جارٍ إعداد الخطة…", "Preparing your plan…")}
        </p>
      )}
      {error && (
        <p role="alert" className="note err">
          {error}
        </p>
      )}
      {records && (
        <RecordsPlan
          plan={records}
          archive={archive}
          locked={locked}
          build={() => request("records.build")}
          close={() => {
            setRecords(undefined);
            setArchive(undefined);
            warn("");
          }}
        />
      )}
      {!records && plan && (
        <>
          <small>
            {t(
              "وصفك يظهر في ملفات التسليم. لا تكتب أسراراً أو بيانات شخصية.",
              "Your description is included in exports. Omit secrets and personal data.",
            )}
          </small>
          {!!plan.pending.length && (
            <p className="note">
              {t("خارج النسخة المحلية", "Outside the prototype")} ·{" "}
              {plan.pending
                .map((s: string) => t(s, pendingEnglish[s] || s))
                .join(t("، ", ", "))}
            </p>
          )}
          {(!plan.board.features.length || editing) && (
            <FormDesigner
              initial={plan.customInput?.forms[0]}
              locked={locked}
              submit={(forms) => request("plan", forms)}
              cancel={editing ? () => edit(false) : undefined}
            />
          )}
          {!editing && !!plan.board.features.length && (
            <>
              {plan.customInput && (
                <div className="factory-step">
                  <b>{plan.customInput.forms[0].title}</b>
                  {plan.customInput.forms[0].fields.map(
                    ([label, type]: [string, string], i: number) => (
                      <div key={i}>
                        <bdi>{label}</bdi> ·{" "}
                        {
                          {
                            text: t("نص", "Text"),
                            number: t("رقم", "Number"),
                            tel: t("هاتف", "Phone"),
                            "datetime-local": t("تاريخ ووقت", "Date and time"),
                          }[type]
                        }
                        {plan.customInput.forms[0].unique?.includes(i) &&
                          t(" · منع التكرار", " · Unique key")}
                        {plan.customInput.forms[0].sum === i &&
                          t(" · مجموع", " · Total")}
                      </div>
                    ),
                  )}
                </div>
              )}
              <LocalPlan
                plan={plan}
                result={result}
                run={run}
                onBuild={() => request("build")}
                locked={locked}
              />
              <div className="line">
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => edit(true)}
                >
                  {plan.customInput
                    ? t("تعديل النموذج", "Edit form")
                    : t("صمّم نموذجاً بدلاً من القالب", "Design your own form")}
                </button>
                {plan.customInput && (
                  <button
                    type="button"
                    disabled={locked}
                    onClick={() => request("plan")}
                  >
                    {t("العودة إلى اقتراحات الفكرة", "Back to suggestions")}
                  </button>
                )}
              </div>
            </>
          )}
          {!editing && !plan.customInput && (
            <div className="factory-panel">
              <h3>{t("تخطيط مشروع مخصّص", "Plan a custom project")}</h3>
              <p>
                {t(
                  "جهّز خطة لوكلاء البرمجة لمراجعتها قبل أي تشغيل أو إنفاق.",
                  "Prepare an agent workflow for review before any execution or spending.",
                )}
              </p>
              <div className="line">
                <label className="line">
                  {t("وضع التكلفة", "Cost mode")}
                  <select
                    disabled={locked}
                    value={mode}
                    onChange={(e) => {
                      select(e.target.value);
                      route(undefined);
                    }}
                  >
                    <option value="economy">{t("اقتصادي", "Economy")}</option>
                    <option value="balanced">{t("متوازن", "Balanced")}</option>
                    <option value="quality">
                      {t("جودة عالية", "Quality")}
                    </option>
                    <option value="local">{t("محلي", "Local")}</option>
                  </select>
                </label>
                {!agents && (
                  <button
                    type="button"
                    disabled={locked}
                    onClick={() => request("agents")}
                  >
                    {t("تجهيز خطة للوكلاء", "Prepare agent workflow")}
                  </button>
                )}
              </div>
              {agents && <Handoff agents={agents} locked={locked} />}
            </div>
          )}
        </>
      )}
    </div>
  );
}
