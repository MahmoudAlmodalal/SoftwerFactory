import { useEffect, useState } from "react";
import {
  Play,
  GitBranch,
  ListRestart,
  Waypoints,
  AlertTriangle,
} from "lucide-react";
import { Doc, api, Diff, fmt, useStudio } from "./shared";

type Impact = { affected: string[]; blocked: string[] };
export function Simulation({
  run,
  onUpdate,
}: {
  run: Doc;
  onUpdate: (next: Doc) => void;
}) {
  const { doc, state, edit, t, openPage } = useStudio();
  const [preview, show] = useState<Doc>();
  const [error, warn] = useState("");
  const [busy, lock] = useState(false);
  const [impact, review] = useState<Impact>();
  const graph = doc.studio?.workflow;
  const saved =
    !state.draft && JSON.stringify(doc) === JSON.stringify(state.saved);
  const paused = run.status === "paused";
  const canStart =
    !run.id || ["success", "failure", "stopped"].includes(run.status);
  useEffect(() => {
    let active = true;
    show(undefined);
    warn("");
    review(undefined);
    if (graph?.nodes?.length)
      api("simulate", { doc })
        .then((v) => {
          if (active) show(v);
        })
        .catch((e) => {
          if (active) warn(e.message);
        });
    return () => {
      active = false;
    };
  }, [doc, state.etag]);
  useEffect(() => review(undefined), [run.revision]);
  async function submit(action: string) {
    lock(true);
    warn("");
    try {
      const data = { simulation: preview?.simulation, etag: state.etag };
      const change = { ...data, id: run.id, revision: run.revision };
      if (action === "impact") review(await api("run.impact", change));
      else
        onUpdate(
          await api(
            "run." + action,
            action === "change"
              ? { ...change, recheck: impact?.affected }
              : data,
          ),
        );
    } catch (e: any) {
      warn(e.message);
    } finally {
      lock(false);
    }
  }
  function sample() {
    edit((d) => {
      d.studio ??= {};
      d.studio.workflow = {
        parallel: 2,
        nodes: [
          {
            kind: "code",
            id: "summary",
            title: t("حساب الإجمالي", "Calculate total"),
            language: "python",
            code: "output = {'total': sum(data['values'])}",
            input: { values: [2, 3] },
            x: 32,
            y: 100,
          },
          {
            kind: "condition",
            id: "positive",
            title: t("المجموع موجب؟", "Positive total?"),
            when: { field: "summary.total", op: "gt", value: 0 },
            x: 292,
            y: 100,
          },
          {
            kind: "approval",
            id: "accept",
            title: t("اعتماد النتيجة", "Accept result"),
            x: 552,
            y: 64,
          },
          {
            kind: "review",
            id: "inspect",
            title: t("مراجعة المدخلات", "Review inputs"),
            x: 552,
            y: 216,
          },
        ],
        edges: [
          { source: "summary", target: "positive" },
          { source: "positive", target: "accept", on: "yes" },
          { source: "positive", target: "inspect", on: "no" },
        ],
      };
    });
  }
  const disabled = !saved || busy || !!preview?.blockers.length;
  return (
    <section className="simulation">
      <div className="line">
        <Waypoints />
        <h3 className="grow">{t("معاينة التشغيل", "Run preview")}</h3>
        <button onClick={() => openPage("workflow")}>
          {t("تعديل المسار", "Edit workflow")}
        </button>
      </div>
      {!graph?.nodes?.length && (
        <>
          <p>
            {t(
              "جرّب مسارًا محليًا يحسب مجموع رقمين، ويفتح مرحلة الموافقة حسب النتيجة.",
              "Try a local calculation that routes its result to an approval gate.",
            )}
          </p>
          <button onClick={sample}>
            <GitBranch />
            {t("إضافة مثال للمسودة", "Add sample to draft")}
          </button>
        </>
      )}
      {error && (
        <p role="alert" className="err">
          {error}
        </p>
      )}
      {preview && (
        <>
          <p>
            {t(
              "الحدود المخطّطة للتوكنز، قبل احتساب الفروع غير النشطة",
              "Planned token ceilings before skipping inactive branches",
            )}{" "}
            ·{" "}
            <b>
              {preview.estimate} / {preview.budget}
            </b>{" "}
            · {t("مع كل المحاولات", "Including retries")} {preview.withRetries}
          </p>
          {preview.waves.map((wave: string[], i: number) => (
            <div className="line row" key={i}>
              <code>{i + 1}</code>
              {wave.map((key) => {
                const n = preview.graph.nodes.find((n: Doc) => n.id === key);
                return (
                  <span className="pill" key={key}>
                    {n.title || key} · {n.host || n.kind} {n.tokens || ""}
                  </span>
                );
              })}
            </div>
          ))}
          {preview.conflicts.map((c: Doc) => (
            <div className="note err" key={c.source + ":" + c.target}>
              <AlertTriangle />
              <span className="grow">
                {c.source} + {c.target} · {c.paths.join(", ")}
                <br />
                {t(
                  "رتّب التعديلات أو افصل نطاقات الكتابة.",
                  "Sequence the edits or split their write paths.",
                )}
              </span>
              {[c.source, c.target].every((id) =>
                graph.nodes.some((n: Doc) => n.id === id),
              ) && (
                <button
                  onClick={() =>
                    edit((d) => {
                      (d.studio.workflow.edges ??= []).push({
                        source: c.source,
                        target: c.target,
                      });
                    })
                  }
                >
                  {t("رتّب بالمسودة", "Sequence in draft")}
                </button>
              )}
            </div>
          ))}
          {preview.blockers.map((v: string) => (
            <p key={v} className="err">
              {v}
            </p>
          ))}
          <details className="row">
            <summary>
              {t(
                "الخطوات والصلاحيات والمدخلات",
                "Steps, permissions and inputs",
              )}
            </summary>
            <pre>{fmt(preview.graph)}</pre>
          </details>
          {!saved && (
            <p>
              {t(
                "احفظ التعديلات قبل التشغيل. التشغيل الجاري يظل على نسخته لحد اعتماد التغيير.",
                "Save changes to run. Current runs keep their version until you apply changes.",
              )}
            </p>
          )}
          {canStart && (
            <button
              className="primary"
              disabled={disabled}
              onClick={() => submit("start")}
            >
              <Play />
              {t("اعتماد المسار وطلب التشغيل", "Confirm and start")}
            </button>
          )}
          {run.id && !canStart && preview.simulation !== run.simulation && (
            <>
              <details>
                <summary>
                  {t(
                    "المسار الجاري وتغييرات التشغيل القادم",
                    "Current and next run changes",
                  )}
                </summary>
                <Diff a={run.graph} b={preview.graph} />
              </details>
              {!paused ? (
                <p>
                  {t(
                    "لتطبيق التعديل على العمل المتبقي أوقف التشغيل مؤقتًا وراجع الأثر.",
                    "Pause the run to review changes for remaining work.",
                  )}
                </p>
              ) : (
                <button disabled={disabled} onClick={() => submit("impact")}>
                  <ListRestart />
                  {t("مراجعة أثر التغيير", "Review impact")}
                </button>
              )}
              {impact && (
                <>
                  <p>
                    {t("مهام تحتاج إعادة فحص", "Recheck")} ·{" "}
                    {impact.affected.join(", ") || "—"}
                  </p>
                  <p>
                    {t("التوكنز المصروفة", "Tokens spent")} · {run.used} ·{" "}
                    {t("المتبقي بعد التغيير", "Remaining after change")}{" "}
                    {preview.budget - run.used}
                  </p>
                  {impact.blocked.length ? (
                    <p className="err">
                      {t(
                        "أثر خارجي يحتاج تسوية مستقلة",
                        "External effects need reconciliation",
                      )}{" "}
                      · {impact.blocked.join(", ")}
                    </p>
                  ) : (
                    <button
                      disabled={disabled}
                      onClick={() => submit("change")}
                    >
                      {t(
                        "اعتماد وإعادة فحص المتأثر",
                        "Apply and recheck affected work",
                      )}
                    </button>
                  )}
                </>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
