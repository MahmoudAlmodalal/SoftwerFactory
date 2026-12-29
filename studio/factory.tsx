import { useEffect, useState } from "react";
import { Boxes, CheckCircle2, Download, Play, RotateCcw } from "lucide-react";
import { api, Doc, useStudio } from "./shared";

function download(name: string, blob: Blob) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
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
              onClick={() =>
                download(
                  "app.zip",
                  new Blob(
                    [
                      Uint8Array.from(atob(result.bundle), (c) =>
                        c.charCodeAt(0),
                      ),
                    ],
                    { type: "application/zip" },
                  ),
                )
              }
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

export function Factory({
  goal,
  disabled,
}: {
  goal: string;
  disabled: boolean;
}) {
  const { t, state } = useStudio();
  const [plan, preview] = useState<Doc>();
  const [run, update] = useState<Doc>({ status: "new" });
  const [result, finish] = useState<Doc>();
  const [agents, route] = useState<Doc>();
  const [busy, wait] = useState("");
  const [error, warn] = useState("");
  const [mode, select] = useState("balanced");
  const key = "factory-preview:" + state.workspace;
  const locked = !!busy || disabled || run.status === "running";

  async function request(action: string) {
    wait(action);
    warn("");
    if (action === "build") update({ status: "running", events: [] });
    try {
      const response = await api("factory." + action, {
        goal,
        id: plan?.id,
        etag: state.etag,
        mode,
      });
      if (action === "plan") {
        preview(response);
        sessionStorage.setItem(key, goal);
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
    if (goal && sessionStorage.getItem(key) === goal) void request("plan");
  }, [key, goal]);
  const building = busy === "build";
  useEffect(() => {
    if (!plan?.board.features.length || result) return;
    let cancelled = false;
    let timer: number;
    async function poll() {
      try {
        const next = await api("factory.status", { goal, id: plan!.id });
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
      {!plan && (
        <div className="line">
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
        </div>
      )}
      {busy && !building && (
        <p role="status">{t("جارٍ إعداد الخطة…", "Preparing your plan…")}</p>
      )}
      {error && (
        <p role="alert" className="note err">
          {error}
        </p>
      )}
      {plan && (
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
          {!!plan.board.features.length && (
            <LocalPlan
              plan={plan}
              result={result}
              run={run}
              onBuild={() => request("build")}
              locked={locked}
            />
          )}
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
                  <option value="quality">{t("جودة عالية", "Quality")}</option>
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
        </>
      )}
    </div>
  );
}
