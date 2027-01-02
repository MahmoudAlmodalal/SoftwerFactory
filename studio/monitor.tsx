import { useEffect, useRef, useState } from "react";
import {
  Activity,
  Bot,
  CircleDot,
  Gauge,
  ListChecks,
  Pause,
  Play,
  Square,
  ShieldCheck,
  Send,
  MessagesSquare,
} from "lucide-react";
import { api, Doc, Field, fmt, Lang, useStudio } from "./shared";
import { Simulation } from "./simulation";
import { Memory } from "./memory";
import { Handoff } from "./handoff";
import { Authorization } from "./authorization";
import "./monitor.css";

function label(status: string, t: Lang) {
  const names: Record<string, string> = {
    pending: t("في الطابور", "Queued"),
    running: t("قيد التنفيذ", "Running"),
    waiting: t("بانتظار إجراء", "Waiting"),
    paused: t("متوقف مؤقتًا", "Paused"),
    stopped: t("متوقف", "Stopped"),
    unknown: t("نتيجة غير معروفة", "Unknown"),
    success: t("نجح", "Succeeded"),
    failure: t("فشل", "Failed"),
    skipped: t("تم تخطّيه", "Skipped"),
    start: t("بدأ التنفيذ", "Started"),
    approved: t("تمت الموافقة", "Approved"),
    approve: t("موافقة", "Approved"),
    reject: t("رفض", "Rejected"),
    message: t("رسالة", "Message"),
    budget: t("حد الميزانية", "Budget limit"),
    interrupted: t("انقطع التنفيذ", "Interrupted"),
    change: t("تعديل الخطة", "Plan changed"),
    repair: t("إعادة المحاولة", "Retry"),
  };
  return names[status] || status;
}

// Fixed codes from the runtime. They never carry the agent's own words.
function rejection(code: string | undefined, t: Lang) {
  const names: Record<string, string> = {
    not_json: t(
      "رد الوكيل ليس JSON صالحًا",
      "The agent's reply was not valid JSON",
    ),
    wrong_shape: t(
      "رد الوكيل لا يطابق الشكل المطلوب",
      "The agent's reply had the wrong shape",
    ),
    unknown_path: t(
      "الوكيل عدّل ملفًا خارج المسموح",
      "The agent changed a file it was not given",
    ),
    no_change: t("الوكيل لم يغيّر شيئًا", "The agent changed nothing"),
    edit_not_found: t(
      "النص المطلوب تعديله غير موجود في الملف",
      "The text to edit was not in the file",
    ),
    edit_not_unique: t(
      "النص المطلوب تعديله يتكرر في الملف",
      "The text to edit appears more than once",
    ),
    edit_on_new_file: t(
      "طلب الوكيل تعديل ملف جديد بدل كتابته كاملًا",
      "The agent tried to edit a file that does not exist yet",
    ),
  };
  return code ? names[code] : undefined;
}

function Badge({ status }: { status: string }) {
  const { t } = useStudio();
  return (
    <span className="run-badge" data-status={status}>
      <i />
      {label(status, t)}
    </span>
  );
}

function Budget({ run }: { run: Doc }) {
  const { t } = useStudio();
  const { used, reserved, budget } = run;
  const share = (amount: number) => (budget ? (100 * amount) / budget : 0);
  const percent = Math.floor(share(used));
  const threshold = [100, 90, 70].find((n) => percent >= n);
  return (
    <div className="run-budget" data-threshold={threshold}>
      <div className="line">
        <Gauge />
        <b className="grow">{t("ميزانية الرموز", "Token budget")}</b>
        <strong>{t("الاستهلاك " + percent + "%", percent + "% used")}</strong>
      </div>
      <div className="run-meter" aria-hidden="true">
        <i style={{ width: share(used) + "%" }} />
        <i style={{ width: share(reserved) + "%" }} />
        {[70, 90].map((n) => (
          <span key={n} style={{ insetInlineStart: n + "%" }} />
        ))}
      </div>
      <div className="line">
        <span>
          {used} / {budget} {t("مستهلك", "used")}
        </span>
        <span>
          {reserved} {t("محجوز", "reserved")}
        </span>
        <span>
          {budget - used - reserved} {t("متاح", "available")}
        </span>
      </div>
      {threshold && (
        <small role="status">
          {threshold === 100
            ? t(
                "نفدت الميزانية. أوقف التنفيذ مؤقتًا لمراجعة الحد.",
                "Budget exhausted. Pause to review the limit.",
              )
            : threshold === 90
              ? t(
                  "بلغ الاستهلاك 90% على الأقل. راجع التكلفة قبل المتابعة.",
                  "Usage reached 90%. Review costs before continuing.",
                )
              : t(
                  "بلغ الاستهلاك 70%. راقب تكلفة المحاولات الإضافية.",
                  "Usage reached 70%. Check the cost of retries.",
                )}
        </small>
      )}
    </div>
  );
}

function Steps({ run, guided = false }: { run: Doc; guided?: boolean }) {
  const { t } = useStudio();
  const [selection, select] = useState("");
  const nodes: Doc[] = run.graph.nodes;
  const node =
    nodes.find((n) => n.id === selection) ||
    nodes.find((n) =>
      ["running", "unknown", "waiting"].includes(run.states[n.id].status),
    ) ||
    nodes[0];
  if (!node) return null;
  const row = run.states[node.id];
  const route = row.host ? row : node;
  const { patch, truncated, ...receipt } =
    node.kind === "agent" ? row.output || {} : {};
  if (guided && nodes.length === 1 && node.kind === "agent") {
    const reviewed =
      run.status === "success" &&
      row.status === "success" &&
      receipt.reason === "passed" &&
      typeof patch === "string";
    return (
      <section>
        <h3>
          {reviewed
            ? t("التغييرات المقترحة", "Proposed patch")
            : t("تفاصيل المهمة", "Task details")}
        </h3>
        <p dir="auto">{node.prompt}</p>
        <div className="line">
          <bdi>
            {route.host} · {route.model || t("افتراضي الأداة", "Tool default")}
          </bdi>
          {node.paths.map((p: string) => (
            <code key={p}>{p}</code>
          ))}
        </div>
        {reviewed && (
          <>
            <p>
              {t(
                "اجتاز التعديل الفحوص والمراجعة المستقلة. ملفات المشروع لم تتغيّر.",
                "Checks and independent review passed. Your project files are unchanged.",
              )}
            </p>
            {truncated && (
              <small>{t("المعاينة مختصرة", "Preview truncated")}</small>
            )}
            <pre className="reviewed-diff" dir="ltr">
              {patch.split("\n").map((line: string, i: number) => (
                <span key={i} data-mark={line[0]}>
                  {line + "\n"}
                </span>
              ))}
            </pre>
          </>
        )}
        {row.status === "failure" && (
          <p role="alert" className="err">
            {t(
              "لم تنجح المهمة. راجع سجل الأحداث قبل إعداد محاولة جديدة.",
              "Task failed. Review the event history before starting another attempt.",
            )}
            {row.reason && <bdi> · {row.reason}</bdi>}
            {rejection(row.output?.rejected, t) && (
              <bdi> · {rejection(row.output?.rejected, t)}</bdi>
            )}
          </p>
        )}
      </section>
    );
  }
  return (
    <section>
      <h3>{t("الوكلاء والخطوات", "Agents and steps")}</h3>
      <div className="grid">
        <div className="run-scroll">
          {nodes.map((n) => (
            <button
              key={n.id}
              className="run-step"
              aria-pressed={n === node}
              aria-label={t("تفاصيل ", "Inspect ") + (n.title || n.id)}
              onClick={() => select(n.id)}
            >
              {n.kind === "agent" ? <Bot /> : <CircleDot />}
              <span className="grow">
                <bdi>{n.title || n.id}</bdi>
                <small>
                  <bdi>{n.agent || n.id}</bdi>
                </small>
              </span>
              <Badge status={run.states[n.id].status} />
            </button>
          ))}
        </div>
        <div className="run-detail">
          <div className="line">
            <b className="grow">
              <bdi>{node.title || node.id}</bdi>
            </b>
            <Badge status={row.status} />
          </div>
          <p dir="auto">
            {[
              node.id,
              node.kind,
              route.agent,
              node.role,
              route.host,
              route.model,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <div className="line">
            <b>
              {t(
                "محاولة " + row.attempt + " من " + node.attempts,
                "Attempt " + row.attempt + " of " + node.attempts,
              )}
            </b>
            <span>
              {row.used || 0} {t("مستهلك", "used")}
            </span>
            <span>
              {row.reserved || 0} {t("محجوز", "reserved")}
            </span>
            <span>
              {node.tokens} {t("لكل محاولة", "per attempt")}
            </span>
          </div>
          {node.paths.length > 0 && (
            <>
              <p>{t("مسارات الكتابة المسموحة", "Allowed write paths")}</p>
              <div className="line">
                {node.paths.map((p: string) => (
                  <code key={p}>{p}</code>
                ))}
              </div>
            </>
          )}
          {node.prompt && (
            <details>
              <summary>{t("تعليمات المهمة", "Task prompt")}</summary>
              <pre>{node.prompt}</pre>
            </details>
          )}
          {row.reason && <p dir="auto">{row.reason}</p>}
          {patch !== undefined &&
            (!guided ||
              (run.status === "success" &&
                row.status === "success" &&
                receipt.reason === "passed")) && (
              <details>
                <summary>{t("التغييرات المقترحة", "Proposed patch")}</summary>
                {truncated && (
                  <small>{t("المعاينة مختصرة", "Preview truncated")}</small>
                )}
                <pre>{patch}</pre>
              </details>
            )}
          {row.output !== undefined && (!guided || node.kind !== "agent") && (
            <>
              <p>{t("النتيجة", "Result")}</p>
              <pre>{fmt(patch !== undefined ? receipt : row.output)}</pre>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function stamp(time: number, t: Lang) {
  return new Date(time * 1000).toLocaleString(t("ar", "en"), {
    dateStyle: "short",
    timeStyle: "medium",
  });
}

function Events({ run }: { run: Doc }) {
  const { t } = useStudio();
  return (
    <section>
      <h3 className="line">
        <ListChecks />
        {t("سجل الأحداث", "Event history")} <small>{run.events.length}</small>
      </h3>
      <div className="run-scroll">
        {[...run.events].reverse().map((e, i) => (
          <div key={run.events.length - i} className="run-event">
            <div className="line">
              <b>{label(e.type, t)}</b>
              <bdi className="grow">{e.node}</bdi>
              <small>{stamp(e.time, t)}</small>
            </div>
            {e.detail && <small dir="auto">{fmt(e.detail)}</small>}
          </div>
        ))}
      </div>
    </section>
  );
}

type RunProps = {
  run: Doc;
  act: (action: string, data?: Doc) => Promise<boolean>;
};
function Messages({ run, act }: RunProps) {
  const { t } = useStudio();
  const agents = [
    ...new Set<string>(
      run.graph.nodes
        .filter((n: Doc) => n.kind === "agent" || n.agent)
        .map((n: Doc) => n.agent || n.id),
    ),
  ];
  const [targets, choose] = useState<string[]>([]);
  const [text, write] = useState("");
  const missing = [
    ...text.matchAll(/(?<![\p{L}\p{N}_])@([\p{L}\p{N}_-]+)/gu),
  ].filter((m) => !targets.includes(m[1]));
  const scope = (count: number) =>
    count === 1 ? t("خاص", "Private") : t("مجموعة", "Group");
  async function send() {
    if (await act("message", { targets, text: text.trim() })) write("");
  }
  return (
    <section>
      <h3 className="line">
        <MessagesSquare />
        {t("توجيهات المشغّل", "Operator guidance")}
      </h3>
      {["running", "waiting", "paused"].includes(run.status) &&
        agents.length > 0 && (
          <>
            <small>
              {t(
                "اختر وكيلاً أو أكثر. تصل الرسائل إلى المحاولات الجديدة ضمن هذه المحاكاة فقط، وتبقى في سجل التنفيذ.",
                "Choose one or more agents. Guidance applies to new attempts in this simulation and stays in the run history.",
              )}
            </small>
            <div className="line body">
              {agents.map((id) => (
                <label className="check" key={id}>
                  <input
                    type="checkbox"
                    checked={targets.includes(id)}
                    onChange={(e) =>
                      choose(
                        e.target.checked
                          ? [...targets, id]
                          : targets.filter((key) => key !== id),
                      )
                    }
                  />
                  <bdi dir="ltr">@{id}</bdi>
                </label>
              ))}
            </div>
            <div className="body">
              <Field
                label={t("التوجيه", "Guidance")}
                multi
                value={text}
                on={write}
                hint={t(
                  "أشر إلى المستلمين بعلامة @",
                  "Mention selected recipients with @",
                )}
              />
            </div>
            {!!missing.length && (
              <small className="err">
                {t("اختر كل من أشرت إليه", "Select every mentioned recipient")}{" "}
                <bdi>{missing.map((m) => m[0]).join(", ")}</bdi>
              </small>
            )}
            <div className="line body">
              <button
                className="primary"
                disabled={
                  !targets.length ||
                  !text.trim() ||
                  text.length > 4096 ||
                  !!missing.length
                }
                onClick={send}
              >
                <Send />
                {t("إرسال التوجيه", "Send guidance")}
              </button>
              {targets.length > 0 && (
                <span className="pill">{scope(targets.length)}</span>
              )}
              <small dir="ltr">{text.length} / 4096</small>
            </div>
          </>
        )}
      {!run.messages.length ? (
        <p>{t("لم تُرسل توجيهات بعد.", "No guidance sent yet.")}</p>
      ) : (
        <div className="run-scroll body">
          {[...run.messages].reverse().map((m, i) => (
            <div className="row" key={run.messages.length - i}>
              <div className="line">
                <b>{scope(m.targets.length)}</b>
                <bdi className="grow" dir="ltr">
                  @{m.targets.join(", @")}
                </bdi>
                <small>{stamp(m.time, t)}</small>
              </div>
              {m.simulation !== run.simulation && (
                <small>{t("محاكاة سابقة", "Earlier simulation")}</small>
              )}
              <p dir="auto">{m.text}</p>
              {m.targets.map((name: string) => (
                <small key={name}>
                  <bdi>@{name}</bdi> ·{" "}
                  {m.delivery?.[name] === "submitted"
                    ? t("أُرسل مع المحاولة", "Submitted with attempt")
                    : m.delivery?.[name] === "prepared"
                      ? t(
                          "مجهّز ولم يتأكد الإرسال",
                          "Prepared, delivery unconfirmed",
                        )
                      : t("بانتظار محاولة جديدة", "Pending a new attempt")}
                </small>
              ))}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function Controls({ run, act, guided }: RunProps & { guided: boolean }) {
  const { t, openPage } = useStudio();
  const [stopping, confirm] = useState(false);
  const nodes: Doc[] = run.graph.nodes;
  const running = nodes.some((n) => run.states[n.id].status === "running");
  const pending = nodes.filter((n) =>
    ["waiting", "unknown"].includes(run.states[n.id].status),
  );
  const active = ["running", "paused", "waiting"].includes(run.status);
  const waitingFor = (n: Doc, reason: string) => {
    const row = run.states[n.id];
    return (
      guided &&
      n.kind === "agent" &&
      row.status === "waiting" &&
      !row.approval &&
      row.output?.reason === reason
    );
  };
  const needsAuthorization = pending.some((n) =>
    waitingFor(n, "host approval required"),
  );
  const reviewing = pending.some((n) => waitingFor(n, "review"));
  const resume = () => act("resume", { revision: run.revision });
  const approvals = [
    run.approval,
    ...pending.map((n) => run.states[n.id].approval),
  ].filter(Boolean);
  return (
    <>
      {active && (
        <div className="line body">
          {run.status !== "paused" && (
            <button onClick={() => act("pause")}>
              <Pause />
              {t("إيقاف مؤقت", "Pause")}
            </button>
          )}
          {run.status !== "running" && !needsAuthorization && (
            <button className="primary" disabled={running} onClick={resume}>
              <Play />
              {reviewing
                ? t("فحص المراجعة", "Check review")
                : t("استئناف", "Resume")}
            </button>
          )}
          {run.status === "paused" &&
            nodes
              .filter(
                (n) =>
                  n.failure === "manual" &&
                  ["code", "check", "agent"].includes(n.kind) &&
                  run.states[n.id].status === "failure" &&
                  run.states[n.id].attempt < n.attempts &&
                  !run.states[n.id].reconciled,
              )
              .map((n) => (
                <button
                  key={n.id}
                  disabled={running}
                  onClick={() =>
                    act("retry", { node: n.id, revision: run.revision })
                  }
                >
                  {t("إعادة محاولة", "Retry")} · {n.title || n.id}
                </button>
              ))}
          {stopping ? (
            <>
              <button onClick={() => confirm(false)}>
                {t("إلغاء", "Cancel")}
              </button>
              <button className="danger" onClick={() => act("stop")}>
                <Square />
                {t("تأكيد الإيقاف", "Confirm stop")}
              </button>
            </>
          ) : (
            <button className="danger" onClick={() => confirm(true)}>
              <Square />
              {t("إيقاف", "Stop")}
            </button>
          )}
        </div>
      )}
      {running && (
        <p>
          {t(
            "الإيقاف يمنع بدء خطوات جديدة. تستمر الخطوات الجارية حتى تنتهي.",
            "Pausing or stopping prevents new steps. In-flight work continues until it finishes.",
          )}
        </p>
      )}
      {active && approvals.length > 0 && (
        <div className="conditions">
          <div className="line">
            <ShieldCheck />
            {approvals.map((id) => (
              <code key={id}>{id}</code>
            ))}
          </div>
          <p>
            {t(
              "راجع أذونات التنفيذ ثم عد إلى هنا للاستئناف.",
              "Review execution permissions, then return here to resume.",
            )}{" "}
            {run.reason}
          </p>
          <button onClick={() => openPage("permissions")}>
            {t("مراجعة الأذونات", "Review permissions")}
          </button>
        </div>
      )}
      {pending.map((n) => {
        const row = run.states[n.id];
        const title = n.title || n.id;
        const unknown = row.status === "unknown";
        const decide = (decision: string) =>
          act("decide", { node: n.id, revision: run.revision, decision });
        if ((!active && !unknown) || row.approval) return null;
        if (waitingFor(n, "host approval required")) {
          return (
            <Authorization
              key={run.revision + n.id}
              run={run}
              node={n}
              resume={resume}
            />
          );
        }
        if (waitingFor(n, "review")) {
          return (
            <p role="status" key={n.id}>
              {t(
                "بانتظار المراجعة المستقلة. بعد قرار المراجع، اضغط «فحص المراجعة» لعرض التعديل إذا اجتاز الفحص.",
                "Waiting for independent review. After the reviewer decides, select Check review to see a verified patch.",
              )}
            </p>
          );
        }
        return (
          <div className="conditions" key={n.id}>
            <b>
              <bdi>{title}</bdi>
            </b>
            {unknown ? (
              <>
                <p>
                  {t(
                    "تحقّق من النتيجة بمصدر مستقل. سيُحتسب كامل الحجز عند حسم النتيجة.",
                    "Verify the outcome independently. Resolving it charges the full reservation.",
                  )}
                </p>
                {["unknown", "waiting"].includes(run.status) && (
                  <div className="line">
                    {!["agent", "check", "github"].includes(n.kind) && (
                      <button onClick={() => decide("success")}>
                        {t("تسجيل نجاح", "Record success")}
                      </button>
                    )}
                    <button
                      className="danger"
                      onClick={() => decide("failure")}
                    >
                      {t("تسجيل فشل", "Record failure")}
                    </button>
                  </div>
                )}
              </>
            ) : row.gate ? (
              <>
                {n.kind === "review" && row.review && (
                  <details>
                    <summary>
                      {t(
                        "المراجعة المستقلة مطلوبة لهذه النسخة",
                        "Independent review required for this revision",
                      )}
                    </summary>
                    <pre>{fmt(row.review)}</pre>
                  </details>
                )}
                <p>
                  {n.prompt ||
                    t(
                      "راجع النتائج قبل اتخاذ القرار.",
                      "Review results before deciding.",
                    )}
                </p>
                {run.status === "waiting" && (
                  <div className="line">
                    <button
                      className="primary"
                      onClick={() => decide("approve")}
                    >
                      {t("الموافقة على ", "Approve ")}
                      <bdi>{title}</bdi>
                    </button>
                    <button className="danger" onClick={() => decide("reject")}>
                      {t("رفض ", "Reject ")}
                      <bdi>{title}</bdi>
                    </button>
                  </div>
                )}
              </>
            ) : (
              <p>
                {row.reason === "budget"
                  ? t(
                      "لا تكفي الميزانية للمحاولة التالية.",
                      "Not enough budget for the next attempt.",
                    )
                  : rejection(row.output?.rejected, t) ||
                    row.reason ||
                    row.output?.reason ||
                    t(
                      "راجع النتيجة قبل الاستئناف.",
                      "Check the result before resuming.",
                    )}
              </p>
            )}
          </div>
        );
      })}
    </>
  );
}

export function Monitor({ guided = false }: { guided?: boolean } = {}) {
  const { t, openPage } = useStudio();
  const [latest, setRun] = useState<Doc>({});
  const [history, list] = useState<Doc[]>([]);
  const [archive, show] = useState<Doc>();
  const run = archive || latest;
  const [offline, warn] = useState("");
  const [busy, lock] = useState(false);
  const [error, fail] = useState("");
  const generation = useRef(0);
  useEffect(() => {
    if (!guided || !latest.id) return;
    const id = sessionStorage.getItem("studio-inspect");
    if (id) {
      sessionStorage.removeItem("studio-inspect");
      if (id !== latest.id) void inspect(id);
    }
  }, [guided, latest.id]);
  function update(next: Doc) {
    generation.current++;
    setRun(next);
    show(undefined);
    warn("");
    fail("");
  }
  useEffect(() => {
    if (!latest.id) return;
    let closed = false;
    api("run.list")
      .then((rows) => {
        if (!closed) list(rows);
      })
      .catch((error) => {
        if (!closed) fail(error.message);
      });
    return () => {
      closed = true;
    };
  }, [latest.id]);
  async function inspect(id: string) {
    lock(true);
    fail("");
    try {
      show(id === latest.id ? undefined : await api("run.status", { id }));
    } catch (error: any) {
      fail(error.message);
    } finally {
      lock(false);
    }
  }
  async function act(action: string, data: Doc = {}) {
    lock(true);
    try {
      update(await api("run." + action, { id: run.id, ...data }));
      return true;
    } catch (error: any) {
      fail(error.message);
      return false;
    } finally {
      lock(false);
    }
  }
  useEffect(() => {
    let timer: number;
    let closed = false;
    async function poll() {
      const version = generation.current;
      try {
        const next = await api("run.status");
        if (!closed && version === generation.current) {
          setRun((prev) =>
            prev.revision === next.revision && prev.status === next.status
              ? prev
              : next,
          );
          warn("");
        }
      } catch (error: any) {
        if (!closed && version === generation.current) warn(error.message);
      }
      if (!closed) timer = window.setTimeout(poll, 2000);
    }
    poll();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, []);
  return (
    <fieldset disabled={busy}>
      {!guided && (
        <>
          <Simulation run={latest} onUpdate={update} />
          <Memory key={run.id} run={run} />
        </>
      )}
      <div className="monitor">
        {offline && (
          <p className="err" role="alert">
            {t(
              "تعذّر تحديث الحالة، سنعيد المحاولة.",
              "Status unavailable. Retrying.",
            )}{" "}
            {offline}
          </p>
        )}
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        {history.length > 1 && (
          <label className="field run-picker">
            {t("سجل التنفيذ", "Run history")}
            <select
              dir="ltr"
              aria-label={t("سجل التنفيذ", "Run history")}
              value={run.id}
              onChange={(e) => inspect(e.target.value)}
            >
              <option value={latest.id}>
                {t("الأحدث", "Latest")} · {latest.id}
              </option>
              {history
                .filter((h) => h.id !== latest.id)
                .map((h) => (
                  <option key={h.id} value={h.id}>
                    {label(h.status, t)} · {h.id}
                  </option>
                ))}
            </select>
          </label>
        )}
        {run.id ? (
          <div key={run.id}>
            <section>
              <div className="line">
                <Activity />
                <h3>
                  {guided
                    ? t("متابعة المهمة", "Task progress")
                    : t("غرفة التحكم", "Control room")}
                </h3>
                <Badge status={run.status} />
                <code>{run.id}</code>
              </div>
              {!archive && <Controls run={run} act={act} guided={guided} />}
              <Budget run={run} />
            </section>
            <Steps run={run} guided={guided} />
            {!guided && <Handoff run={run} />}
            {guided ? (
              <details className="box">
                <summary>{t("سجل الأحداث", "Event history")}</summary>
                <Events run={run} />
              </details>
            ) : (
              <div className="grid">
                <Events run={run} />
                <Messages key={run.simulation} run={run} act={act} />
              </div>
            )}
          </div>
        ) : (
          <p>
            {t(
              "ستظهر هنا الخطوات والنتائج عند بدء التنفيذ.",
              "Steps and results appear here when a run starts.",
            )}
          </p>
        )}
        {guided && (
          <button onClick={() => openPage("home")}>
            {t("العودة للرئيسية", "Back to home")}
          </button>
        )}
      </div>
    </fieldset>
  );
}
