import { useState } from "react";
import { Boxes, Download, Play } from "lucide-react";
import { api, Doc, useStudio } from "./shared";

function download(name: string, blob: Blob) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

export function Factory({
  goal,
  disabled,
}: {
  goal: string;
  disabled: boolean;
}) {
  const { t, state, doc, replace, go } = useStudio();
  const [plan, preview] = useState<Doc>();
  const [result, finish] = useState<Doc>();
  const [agents, route] = useState<Doc>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  async function request(action: string) {
    wait(true);
    warn("");
    try {
      const response = await api("factory." + action, {
        goal,
        id: plan?.id,
        etag: state.etag,
      });
      if (action === "plan") preview(response);
      if (action === "build") finish(response);
      if (action === "agents") route(response);
    } catch (e: any) {
      warn(e.message);
    } finally {
      wait(false);
    }
  }
  const locked = busy || disabled;
  return (
    <div className="factory">
      {!plan && (
        <button
          type="button"
          disabled={locked || !goal}
          onClick={() => request("plan")}
        >
          <Boxes />
          {t("خطّط لبناء تطبيق", "Plan an app")}
        </button>
      )}
      <small>
        {t(
          "جرّب «نظام حجوزات عيادة» أو «متجر مع سلة ودفع».",
          "Try “clinic bookings” or “online store with checkout”.",
        )}
      </small>
      {busy && <p role="status">{t("جارٍ العمل…", "Working…")}</p>}
      {error && <p role="alert">{error}</p>}
      {plan && (
        <div aria-live="polite">
          <h3>
            {plan.board.features.length
              ? t("ما يمكن بناؤه محلياً", "Available offline")
              : t(
                  "يحتاج طلبك إلى وكيل برمجة",
                  "This request needs a coding agent",
                )}
          </h3>
          {plan.board.features.length > 0 && (
            <>
              <p>{plan.limits}</p>
              <ol>
                {plan.board.features.map((f: Doc) => (
                  <li key={f.id}>
                    <b>{f.title}</b> · {f.acceptance}
                  </li>
                ))}
              </ol>
              <details>
                <summary>
                  {plan.board.tasks.length}{" "}
                  {t("مهمة · تفاصيل الأدوات", "tasks · tool details")}
                </summary>
                {plan.board.tasks.map((task: Doc) => (
                  <div key={task.id}>
                    {task.objective} {task.skills.join(", ")}
                  </div>
                ))}
                MCP · {plan.mcp.join(", ")}
              </details>
            </>
          )}
          {plan.pending.length > 0 && (
            <p>
              {t("خارج النسخة المحلية", "Outside the prototype")} ·{" "}
              {plan.pending.join("، ")}
            </p>
          )}
          <div className="line">
            {!!plan.board.features.length && !result && (
              <button
                type="button"
                className="primary"
                disabled={locked}
                onClick={() => request("build")}
              >
                <Play />
                {t("ابدأ البناء والاختبار", "Build and test")}
              </button>
            )}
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
          {result && (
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
          {agents && (
            <>
              <h3>
                {t(
                  "مسودة تحتاج مراجعة قبل التنفيذ",
                  "Review this draft before execution",
                )}
              </h3>
              <ol>
                {agents.doc.features.map((f: Doc) => (
                  <li key={f.id}>{f.title}</li>
                ))}
              </ol>
              {Object.values(agents.questions).map((q: any, i) => (
                <p key={i}>{String(q)}</p>
              ))}
              <details>
                <summary>
                  {t("المهارات والاتصالات", "Skills and connections")}
                </summary>
                {[...agents.skills, ...agents.mcp].map((s: Doc) => (
                  <div key={s.id}>
                    {s.id} · {s.status}
                  </div>
                ))}
              </details>
              {!doc.features && !doc.goal && !doc.studio?.workflow && (
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => {
                    replace({
                      ...agents.doc,
                      ...doc,
                      goal,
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
                {t("تنزيل الخطة", "Download workflow")}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
