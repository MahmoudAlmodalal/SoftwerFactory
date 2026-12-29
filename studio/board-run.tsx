import { useEffect, useState } from "react";
import { Play, Bot, UserCheck } from "lucide-react";
import { api, Doc, Field, useStudio } from "./shared";
import { FilePicker } from "./composer";
import { explain } from "./guided";

export type RunControls = {
  ready: boolean;
  startRun: (
    candidate: Doc,
    simulation: string,
    single: boolean,
  ) => Promise<void>;
};

// Proposals stay separate from the project document until explicit confirmation.
export function BoardRun({
  preview,
  ready,
  startRun,
}: RunControls & { preview: Doc }) {
  const { t, doc, state, plan, go, openPage, guided } = useStudio();
  const [nodes, setNodes] = useState<Doc[]>(preview.workflow.nodes);
  const [result, show] = useState<Doc>();
  const [retry, recheck] = useState(0);
  const [replace, allow] = useState(false);
  const agents = nodes.filter((n) => n.kind === "agent");
  const single = nodes.length === 1 && agents.length === 1;
  const unavailable = [
    ...new Set<string>(Object.values(preview.environment || {})),
  ].filter((reason) => reason !== "ok");
  const budget = nodes.reduce((total, n) => total + (n.tokens || 0), 0);
  const workflow = { ...preview.workflow, nodes, budget };
  const candidate = { ...doc, studio: { ...doc.studio, workflow } };
  const existing =
    !!doc.studio?.workflow?.nodes?.length &&
    JSON.stringify(workflow) !== JSON.stringify(doc.studio.workflow);
  const missingFiles = agents.some((n) => !n.paths?.length);
  const missingTokens = agents.some(
    (n) => !Number.isSafeInteger(n.tokens) || n.tokens < 1,
  );
  const missingAgent = agents.some(
    (n) => !plan.phase2.team.ranked.includes(n.host),
  );
  const overLimit =
    plan.phase2.team.token_limit != null &&
    budget > plan.phase2.team.token_limit;
  const incomplete = missingFiles || missingTokens || missingAgent || overLimit;
  const signature = JSON.stringify([state.etag, candidate, retry]);
  const report = result?.signature === signature ? result : undefined;
  useEffect(() => {
    if (incomplete) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const checked = await api(single ? "guided.check" : "simulate", {
          doc: candidate,
          etag: state.etag,
        });
        if (active) show({ ...checked, signature });
      } catch (e: any) {
        if (active) show({ signature, error: e.message });
      }
    }, 150);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [signature, incomplete, single]);
  const issues =
    report?.checks
      ?.filter((row: Doc) => row.status === "blocked")
      .map((row: Doc) => explain(row.reason, t)) ||
    report?.blockers ||
    [];
  const canStart =
    ready &&
    !incomplete &&
    !!report?.simulation &&
    !issues.length &&
    (!existing || replace);
  function patch(id: string, value: Doc) {
    setNodes((all) => all.map((n) => (n.id === id ? { ...n, ...value } : n)));
  }
  return (
    <div className="run-setup">
      {unavailable.length > 0 && (
        <p role="status">
          {t(
            "التنفيذ المباشر للوكيل غير جاهز.",
            "Direct agent execution is unavailable.",
          )}{" "}
          {unavailable.map((reason) => explain(reason, t)).join(" ")}
        </p>
      )}
      <details open={!guided || !unavailable.length}>
        <summary>
          {t("ملخص التشغيل", "Run summary")} ·{" "}
          <span>
            {nodes.length} {t("خطوات", "steps")} · {budget}{" "}
            {t("توكن كحد أقصى", "tokens maximum")}
          </span>
        </summary>
        {!agents.length && (
          <p className="note">
            {t(
              "هذه خطوة اعتماد فقط. لتعديل ملفات اختر بطاقة «تنفيذ بالوكيل».",
              "This is a decision step. Choose an agent task for file changes.",
            )}
          </p>
        )}
        {nodes.map((node, i) => {
          const agent = node.kind === "agent";
          return (
            <div className="run-step-row" key={node.id}>
              <div className="line">
                {agent ? <Bot /> : <UserCheck />}
                <strong className="grow">
                  {i + 1}. {node.title}
                </strong>
                {preview.dependencies.includes(node.id) && (
                  <span className="pill">{t("متطلب سابق", "Dependency")}</span>
                )}
                {!agent && (
                  <small>
                    {node.kind === "review"
                      ? t("مراجعة بشرية", "Human review")
                      : t(
                          "بانتظار موافقتك عند الوصول لهذه الخطوة",
                          "Requires approval at this step",
                        )}
                  </small>
                )}
              </div>
              {agent && (
                <>
                  <div className="line">
                    <bdi>
                      {[node.host, node.model].filter(Boolean).join(" · ")}
                    </bdi>
                    <small>
                      {node.tokens || 0} {t("توكن", "tokens")}
                    </small>
                  </div>
                  <div className="line">
                    {node.paths.map((p: string) => (
                      <code key={p} dir="ltr">
                        {p}
                      </code>
                    ))}
                  </div>
                  <details open={!node.paths.length || !node.tokens}>
                    <summary>
                      {node.paths.length
                        ? t("تعديل الملفات والحدّ", "Edit files and limit")
                        : t("حدّد الملفات المطلوبة", "Select required files")}
                    </summary>
                    <Field
                      label={t("حدّ التوكنز", "Token ceiling")}
                      type="number"
                      value={node.tokens || ""}
                      on={(value) => patch(node.id, { tokens: Number(value) })}
                    />
                    <FilePicker
                      paths={node.paths}
                      toggle={(path) =>
                        patch(node.id, {
                          paths: node.paths.includes(path)
                            ? node.paths.filter((v: string) => v !== path)
                            : [...node.paths, path],
                        })
                      }
                    />
                  </details>
                </>
              )}
            </div>
          );
        })}
        {missingAgent && (
          <button onClick={() => go(4)}>
            {t("اختيار وكيل متاح", "Select an available agent")}
          </button>
        )}
        {missingTokens && (
          <p>
            {t("أدخل حدًّا موجبًا للتوكنز.", "Enter a positive token limit.")}
          </p>
        )}
        {missingFiles && (
          <p>
            {t(
              "لم تتحدد الملفات من الخطة. اخترها أعلاه أو اطلب من الوكيل إضافتها للمسودة.",
              "No files specified. Select them above or ask the agent to update the draft.",
            )}
          </p>
        )}
        {overLimit && (
          <p role="alert">
            {t(
              "المجموع يتجاوز ميزانية المشروع.",
              "Total exceeds the project budget.",
            )}
          </p>
        )}
        {!incomplete && !report && (
          <p role="status">{t("جاري فحص المسار…", "Checking workflow…")}</p>
        )}
        {report?.error && (
          <p className="err" role="alert">
            {report.error}
          </p>
        )}
        {issues.map((message: string, index: number) => (
          <p key={index} className="err" role="alert">
            {message}
          </p>
        ))}
        {!!(issues.length || report?.error) && (
          <button onClick={() => recheck(retry + 1)}>
            {t("إعادة الفحص", "Recheck")}
          </button>
        )}
        {existing && (
          <label className="check row">
            <input
              type="checkbox"
              checked={replace}
              onChange={(e) => allow(e.target.checked)}
            />
            {t(
              "استبدال سير العمل الحالي بهذه الخطوات",
              "Replace the current workflow with these steps",
            )}
          </label>
        )}
        <p>
          {t(
            "سيُحفظ كل ما في المسودة مع هذا المسار. قد يتوقّف التشغيل بانتظار إذن أو تفويض الوكيل.",
            "This saves all draft changes with this workflow. Execution may wait for approval or agent authorization.",
          )}
        </p>
        <div className="line">
          <button
            className="primary"
            disabled={!canStart}
            onClick={() => startRun(candidate, report!.simulation, single)}
          >
            <Play />
            {unavailable.length && !single
              ? t(
                  "حفظ وطلب التشغيل بانتظار التفويض",
                  "Save and queue for authorization",
                )
              : t("حفظ وطلب التشغيل", "Save and request run")}
          </button>
          <button className="bare" onClick={() => openPage("monitor")}>
            {t("سجل التشغيل", "Run history")}
          </button>
        </div>
      </details>
    </div>
  );
}
