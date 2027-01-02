import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  Clock3,
  FileCheck2,
  Play,
  RefreshCw,
  Save,
  ShieldCheck,
} from "lucide-react";
import { api, Doc, Lang, useStudio } from "./shared";
import { Composer, initialSelection } from "./composer";
import { ChatHome, HomeBar } from "./chat-home";

export function explain(reason: string, t: Lang) {
  const messages: Record<string, string> = {
    host_disabled: t(
      "هذا الوكيل متوقف. شغّله من صفحة الوكلاء، أو اختر وكيلًا غيره.",
      "This agent is turned off. Turn it on under Agents, or pick another one.",
    ),
    host_missing: t(
      "هذا الوكيل غير مثبّت على جهازك. ثبّته ثم شغّله من صفحة الوكلاء، أو اختر وكيلًا غيره.",
      "This agent isn't installed on this computer. Install it and turn it on under Agents, or pick another one.",
    ),
    model_missing: t(
      "اختر النموذج الذي سيعمل به هذا الوكيل.",
      "Choose the model this agent should use.",
    ),
    model_unlisted: t(
      "النموذج المختار لم يعد في القائمة. اضغط تحديث ثم اختر نموذجًا متاحًا.",
      "The chosen model is no longer listed. Refresh the list and pick an available one.",
    ),
    login_unverified: t(
      "لم نتأكد بعد من تسجيل دخولك في هذا الوكيل. يتحقق AgentC منه قبل إرسال المهمة.",
      "Your sign-in to this agent isn't confirmed yet. AgentC checks it before sending the task.",
    ),
    files_missing: t(
      "اختر ملفًا واحدًا على الأقل ليعمل عليه الوكيل.",
      "Select at least one file for the agent to work on.",
    ),
    files_invalid: t(
      "بعض الملفات المختارة غير موجودة أو غير مسموح بها. أزلها واختر من جديد.",
      "Some selected files are missing or not allowed. Remove them and select again.",
    ),
    budget_missing: t(
      "اكتب حد التوكنز كرقم صحيح أكبر من صفر، مثل 20000.",
      "Enter the token limit as a whole number above zero, such as 20000.",
    ),
    budget_exceeded: t(
      "هذا الحد أكبر مما تبقى في ميزانية المشروع. خفّضه ليتناسب معها.",
      "This limit is more than the project budget has left. Lower it to fit.",
    ),
    git_required: t(
      "يحتاج AgentC مجلد مشروع فيه Git ونسخة محفوظة واحدة على الأقل. من الطرفية داخل المجلد: git init ثم git add . ثم git commit -m \"start\"",
      "AgentC needs a project folder with Git and at least one commit. In a terminal inside the folder: git init, then git add ., then git commit -m \"start\"",
    ),
    coordinator_missing: t(
      "المنسّق الذي يرسل المهام بأمان غير مُعدّ على هذا الجهاز. شغّل ./agentc doctor لترى الخطوة التالية.",
      "The coordinator that sends tasks safely isn't set up on this computer. Run ./agentc doctor to see the next step.",
    ),
    host_unconfigured: t(
      "هذا الوكيل غير مربوط بالمنسّق بعد. شغّل ./agentc doctor لترى ما ينقص، أو اختر وكيلًا آخر.",
      "This agent isn't connected to the coordinator yet. Run ./agentc doctor to see what's missing, or pick another agent.",
    ),
    guard_invalid: t(
      "إعداد العزل الذي يحمي جهازك أثناء التشغيل غير سليم. شغّل ./agentc doctor لترى السبب والخطوة التالية.",
      "The isolation that protects your computer during a run isn't set up correctly. Run ./agentc doctor to see why and what to do next.",
    ),
    ambiguous_billing: t(
      "في بيئتك مفتاح API، فقد تُحسب التكلفة عليه بدل اشتراكك. أغلق Studio، وأزل المفتاح من البيئة، ثم شغّله من جديد.",
      "An API key is set in your environment, so the cost could go to it instead of your subscription. Close Studio, remove the key from the environment, then start it again.",
    ),
    approval_required: t(
      "يُنشأ الطلب بعد حفظ المسار وتأكيد التشغيل. كل موافقة مطلوبة منفصلة.",
      "Created after saving and requesting a run. Required approvals are separate.",
    ),
    workflow_invalid: t(
      "أكمل وصف المهمة وإعداداتها ثم أعد الفحص.",
      "Complete the task and settings, then recheck.",
    ),
  };
  return messages[reason] || t("تم الفحص", "Checked");
}

function LoginCheck({ host }: { host: string }) {
  const { t } = useStudio();
  const [status, setStatus] = useState("");
  if (!["codex", "claude"].includes(host)) return null;
  return (
    <div>
      <button
        disabled={status === "busy"}
        onClick={async () => {
          setStatus("busy");
          try {
            const result = await api("settings.hosts");
            setStatus(result[host] === "verified" ? "verified" : "unknown");
          } catch {
            setStatus("unknown");
          }
        }}
      >
        {status === "busy"
          ? t("جاري الفحص…", "Checking…")
          : t("فحص الحسابات المحلية", "Check local logins")}
      </button>
      {status === "verified" && (
        <small role="status">
          {t(
            "تم التحقق من الحساب المحلي فقط. حساب التشغيل المعزول يُفحص لاحقًا.",
            "Local login verified. The isolated execution profile is checked separately.",
          )}
        </small>
      )}
      {status === "unknown" && (
        <small role="status">
          {t(
            "تعذّر التحقق. راجع تسجيل الدخول في الأداة وأعد الفحص.",
            "Unverified. Sign in through the host and recheck.",
          )}
        </small>
      )}
    </div>
  );
}

function Recent() {
  const { t, openPage } = useStudio();
  const [recent, show] = useState<Doc[]>([]);
  const [error, fail] = useState(false);
  useEffect(() => {
    let active = true;
    api("run.list")
      .then((rows) => {
        if (active) show(rows.slice(0, 4));
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, []);
  const labels: Doc = {
    waiting: t("بانتظار قرار", "Waiting"),
    success: t("نجحت", "Succeeded"),
    failure: t("تعثّرت", "Failed"),
    running: t("قيد التنفيذ", "Running"),
    stopped: t("متوقفة", "Stopped"),
    paused: t("متوقفة مؤقتًا", "Paused"),
  };
  return (
    <section className="recent-tasks">
      <div className="line">
        <Clock3 />
        <h3 className="grow">{t("آخر المهام", "Recent tasks")}</h3>
        <button className="bare" onClick={() => openPage("monitor")}>
          {t("عرض الكل", "View all")}
        </button>
      </div>
      {!recent.length && (
        <p>
          {error
            ? t(
                "تعذّر تحميل السجل. افتح المهام لإعادة المحاولة.",
                "History unavailable. Open Tasks to retry.",
              )
            : t(
                "بعد أول تشغيل بتلاقي النتيجة هون.",
                "Your first run will appear here.",
              )}
        </p>
      )}
      {recent.map((row) => (
        <button
          className="recent-row"
          key={row.id}
          onClick={() => {
            sessionStorage.setItem("studio-inspect", row.id);
            openPage("monitor");
          }}
        >
          <bdi className="grow">{row.title || row.id}</bdi>
          <span>{labels[row.status] || t("تحتاج مراجعة", "Needs review")}</span>
        </button>
      ))}
    </section>
  );
}

export function GuidedHome({
  blocked,
  ready,
}: {
  blocked: boolean;
  ready: boolean;
}) {
  const { state } = useStudio();
  const modeKey = "studio-direct:" + state.workspace;
  const [direct, setDirect] = useState(
    () => sessionStorage.getItem(modeKey) === "1",
  );
  return (
    <div className="guided-home">
      <HomeBar
        direct={direct}
        change={(v) => {
          sessionStorage.setItem(modeKey, v ? "1" : "0");
          setDirect(v);
        }}
      />
      {direct ? <DirectRun blocked={blocked} /> : <ChatHome ready={ready} />}
    </div>
  );
}

function DirectRun({ blocked }: { blocked: boolean }) {
  const { doc, state, meta, plan, edit, send, t, openPage } = useStudio();
  const [defaults] = useState(() => initialSelection(meta, plan));
  const task = doc.studio?.guidedTask || defaults;
  const node = {
    id: "guided-task",
    kind: "agent",
    prompt: typeof task.prompt === "string" ? task.prompt : "",
    host: task.host,
    model: task.model,
    paths: Array.isArray(task.paths)
      ? task.paths.filter((p: unknown) => typeof p === "string")
      : [],
    tokens: task.tokens,
  };
  const workflow = { nodes: [node], edges: [], budget: node.tokens };
  const candidate = {
    ...doc,
    studio: { ...doc.studio, workflow, guidedTask: task },
  };
  const signature = JSON.stringify([workflow, doc, meta.modelCatalog]);
  const [result, show] = useState<Doc>();
  const [review, confirm] = useState(false);
  const [pending, wait] = useState(false);
  const [error, fail] = useState("");
  const [replace, allow] = useState(false);
  const report = result?.signature === signature ? result : undefined;
  const existing = doc.studio?.workflow;
  const same = JSON.stringify(existing) === JSON.stringify(workflow);
  const saved =
    same && !state.draft && JSON.stringify(doc) === JSON.stringify(state.saved);
  const needsConsent = !!existing && !same;
  const reviewing = !!report?.ready && review;
  const stage = reviewing ? 4 : report ? 3 : node.prompt.trim() ? 2 : 1;
  const progressKey = "guided-stage:" + (state.workspace || state.project);
  // Restore navigation only, then refresh all readiness checks against the current checkout.
  useEffect(() => {
    if (
      !doc.studio?.guidedTask ||
      JSON.stringify(doc) !== JSON.stringify(state.doc)
    )
      return;
    const entry = sessionStorage.getItem(progressKey);
    if (entry === state.etag + ":3" || entry === state.etag + ":4")
      void check(entry.endsWith(":4"));
  }, []);
  useEffect(() => {
    if (report && JSON.stringify(doc) === JSON.stringify(state.doc))
      sessionStorage.setItem(progressKey, state.etag + ":" + stage);
  }, [report, stage, state.etag, doc]);
  const Arrow = t("ar", "en") === "ar" ? ArrowLeft : ArrowRight;
  const labels: Doc = {
    host: t("الوكيل", "Host"),
    model: t("النموذج", "Model"),
    login: t("تسجيل الدخول", "Login"),
    files: t("الملفات", "Files"),
    budget: t("الميزانية", "Budget"),
    workflow: t("محاكاة المسار", "Workflow simulation"),
    environment: t("بيئة التنفيذ", "Execution environment"),
    authorization: t("التفويض", "Authorization"),
  };
  function focus(key: string) {
    document
      .getElementById("guided-" + (key === "workflow" ? "prompt" : key))
      ?.focus();
  }
  async function check(restoreReview = false) {
    wait(true);
    fail("");
    confirm(false);
    allow(false);
    show(undefined);
    try {
      const data = await api("guided.check", {
        doc: candidate,
        etag: state.etag,
      });
      show({ ...data, signature });
      if (restoreReview && data.ready) confirm(true);
      requestAnimationFrame(() => document.getElementById("checks")?.focus());
    } catch {
      fail(
        t(
          "تعذّر الفحص. راجع اتصال Studio وأي تغييرات متزامنة ثم أعد المحاولة.",
          "Check failed. Review connectivity and concurrent changes, then retry.",
        ),
      );
    } finally {
      wait(false);
    }
  }
  async function start() {
    if (!saved || !report?.ready || blocked) return;
    wait(true);
    fail("");
    try {
      await api("guided.start", {
        etag: state.etag,
        simulation: report.simulation,
      });
      openPage("monitor");
    } catch (e: any) {
      show(undefined);
      confirm(false);
      fail(
        e.message?.includes("Finish or stop")
          ? t(
              "في مهمة غير منتهية. افتح المهام لمتابعتها.",
              "Finish the active run in Tasks first.",
            )
          : t(
              "تعذّر تأكيد التشغيل. راجع المهام أولًا لتجنّب التكرار، ثم أعد الفحص.",
              "Run could not be confirmed. Check Tasks before retrying to avoid a duplicate.",
            ),
      );
    } finally {
      wait(false);
    }
  }
  const changed = JSON.stringify(doc) !== JSON.stringify(state.doc);
  return (
    <>
      <ol
        className="guide-progress"
        aria-label={t("تقدّم المهمة", "Task progress")}
      >
        {[
          t("المهمة", "Task"),
          t("النطاق", "Scope"),
          t("الجاهزية", "Readiness"),
          t("طلب التشغيل", "Run request"),
        ].map((title, i) => (
          <li
            key={title}
            className={i < stage ? "active" : ""}
            aria-current={i + 1 === stage ? "step" : undefined}
          >
            <span>{i + 1 < stage ? <CheckCircle2 /> : i + 1}</span>
            {title}
          </li>
        ))}
      </ol>
      <fieldset disabled={pending}>
        {!reviewing && (
          <Composer
            node={node}
            onChange={(patch) => {
              edit((d) => {
                d.studio ??= {};
                d.studio.guidedTask = { ...task, ...patch };
              });
              show(undefined);
              allow(false);
              confirm(false);
              fail("");
            }}
          />
        )}
        {!reviewing && (
          <div className="guide-actions">
            <small className="grow">
              {changed
                ? t("تعديلات غير محفوظة", "Unsaved changes")
                : state.draft
                  ? t("المسودة محفوظة", "Draft saved")
                  : t(
                      "الفحص لا يشغّل الوكيل.",
                      "Checking does not run the agent.",
                    )}
            </small>
            {changed && (
              <button disabled={blocked} onClick={() => send("draft")}>
                <Save />
                {t("حفظ كمسودة", "Save draft")}
              </button>
            )}
            <button
              className="primary"
              disabled={blocked}
              onClick={() => check()}
            >
              {pending
                ? t("جاري الفحص…", "Checking…")
                : report
                  ? t("إعادة الفحص", "Recheck")
                  : t("فحص الجاهزية", "Check readiness")}
              {report ? <RefreshCw /> : <Arrow />}
            </button>
          </div>
        )}
        {error && (
          <div className="note err" role="alert">
            <span className="grow">{error}</span>
            <button onClick={() => openPage("monitor")}>
              {t("عرض المهام", "View tasks")}
            </button>
          </div>
        )}
        {report && !reviewing && (
          <section id="checks" tabIndex={-1}>
            <div className="line">
              <ShieldCheck />
              <h3>{t("نتيجة الفحص", "Readiness report")}</h3>
            </div>
            {report.checks.map((row: Doc) => (
              <div className={"guide-check " + row.status} key={row.key}>
                {row.status === "ok" ? (
                  <CheckCircle2 />
                ) : row.status === "blocked" ? (
                  <CircleAlert />
                ) : (
                  <Clock3 />
                )}
                <b>{labels[row.key]}</b>
                <small>{explain(row.reason, t)}</small>
                {row.key === "login" && <LoginCheck host={node.host} />}
                {row.status === "blocked" && row.key !== "environment" && (
                  <button onClick={() => focus(row.key)}>
                    {t("تعديل", "Edit")} · {labels[row.key]}
                  </button>
                )}
                {row.key === "environment" && row.status === "blocked" && (
                  <details>
                    <summary>{t("خطوات الإعداد", "Setup steps")}</summary>
                    <ol>
                      <li>
                        {t(
                          "تأكّد من فتح مجلد المشروع الصحيح وإيداع التغييرات المراد العمل عليها في Git.",
                          "Open the correct project and commit the intended baseline in Git.",
                        )}
                      </li>
                      <li>
                        {t(
                          "اطلب من مسؤول المنسّق تسجيل الوكيل وملف حسابه المعزول وإعداد الحارس في hosts.json الخاص بالمشروع خارج المستودع.",
                          "Have the coordinator operator register the host, isolated profile and guard in the private project hosts.json outside the repository.",
                        )}
                      </li>
                      <li>
                        {t(
                          "شغّل فحص الحارس المحلي من مجلد AgentC ثم أعد الفحص هنا.",
                          "Rehearse the guard from the AgentC directory, then recheck here.",
                        )}{" "}
                        <code>./agentc guard rehearse</code>
                      </li>
                    </ol>
                  </details>
                )}
              </div>
            ))}
            {report.ready ? (
              <button
                className="primary"
                onClick={() => {
                  confirm(true);
                  window.scrollTo(0, 0);
                }}
              >
                {t("مراجعة الطلب", "Review request")}
                <Arrow />
              </button>
            ) : (
              <p>
                {t(
                  "عالج البنود الحمراء ثم أعد الفحص.",
                  "Resolve the red items and recheck.",
                )}
              </p>
            )}
          </section>
        )}
        {reviewing && (
          <section className="guide-review">
            <div className="line">
              <FileCheck2 />
              <h3>{t("مراجعة طلب التشغيل", "Review run request")}</h3>
            </div>
            <p dir="auto">{node.prompt}</p>
            <div className="line">
              {node.paths.map((path: string) => (
                <code key={path}>{path}</code>
              ))}
            </div>
            <p>
              <bdi>
                {node.host} ·{" "}
                {node.model || t("افتراضي الأداة", "Tool default")}
              </bdi>{" "}
              · {node.tokens} {t("توكن", "tokens")}
            </p>
            <small>
              {t("إصدار المشروع", "Project revision")} <bdi>{report.head}</bdi>
            </small>
            <p>
              {t(
                "حفظ المسار يثبّت كل تغييرات المسودة. طلب التشغيل يتبع أذونات المشروع ويحتاج تفويض المنسّق ومراجعة مستقلة قبل عرض التعديل. لن تُعدّل ملفاتك تلقائيًا.",
                "Saving includes all project draft changes. The request follows project permissions, coordinator authorization and independent review. No changes are applied automatically.",
              )}
            </p>
            {needsConsent && (
              <label className="check row">
                <input
                  type="checkbox"
                  checked={replace}
                  onChange={(e) => allow(e.target.checked)}
                />
                {t(
                  "أوافق على استبدال سير العمل الحالي بهذه المهمة عند الحفظ",
                  "Replace the existing workflow with this task on save",
                )}
              </label>
            )}
            <div className="guide-actions">
              <button onClick={() => confirm(false)}>
                {t("تعديل المهمة", "Edit task")}
              </button>
              {saved ? (
                <button className="primary" disabled={blocked} onClick={start}>
                  <Play />
                  {t("طلب التشغيل", "Request run")}
                </button>
              ) : (
                <button
                  className="primary"
                  disabled={blocked || (needsConsent && !replace)}
                  onClick={async () => {
                    await send("save", { doc: candidate });
                    show({
                      ...report,
                      signature: JSON.stringify([
                        workflow,
                        candidate,
                        meta.modelCatalog,
                      ]),
                    });
                  }}
                >
                  <Save />
                  {t("حفظ المسار", "Save workflow")}
                </button>
              )}
            </div>
          </section>
        )}
      </fieldset>
      <Recent />
    </>
  );
}
