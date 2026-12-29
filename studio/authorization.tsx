import { useState } from "react";
import { Copy, Play, RefreshCw } from "lucide-react";
import { api, Doc, Lang, useStudio } from "./shared";

function guidance(code: string, t: Lang) {
  const reasons: Record<string, string> = {
    missing_manifest: t(
      "سلّم الطلب للمشغّل الموثوق لتجهيز ملف التفويض الخاص بهذه المهمة.",
      "Give the request to the trusted operator to prepare the task manifest.",
    ),
    invalid_manifest: t(
      "اطلب من المشغّل تصحيح صيغة ملف التفويض وأذونات قراءته.",
      "Ask the operator to check manifest format and access permissions.",
    ),
    scope_mismatch: t(
      "ملف التفويض لا يطابق المهمة. أرسل الطلب الحالي للمشغّل.",
      "The manifest does not match this task. Give the current request to the operator.",
    ),
    checkout_changed: t(
      "تغيّر إصدار المشروع. أوقف المهمة وراجع الملفات من الرئيسية قبل بدء طلب جديد.",
      "Project revision changed. Stop this task and review files from Home before a new request.",
    ),
    missing_run_approval: t(
      "اطلب من المشغّل اعتماد التشغيل لهذا الإصدار.",
      "Ask the operator to authorize this revision for execution.",
    ),
    missing_coordinator: t(
      "اطلب من المشغّل إعداد المنسّق الموثوق وعزل الوكيل ثم أعد الفحص.",
      "Ask the operator to configure the trusted coordinator and agent isolation, then recheck.",
    ),
    missing_broker_approval: t(
      "اطلب من المشغّل مراجعة تفويض الوكيل وحدود هذه المهمة لدى المنسّق.",
      "Ask the operator to review this task’s scope and agent authorization with the coordinator.",
    ),
    scope_changed: t(
      "تغيّر نطاق الطلب. استأنف لإعادة تقييم المهمة وفق النطاق الحالي.",
      "The request changed. Resume to re-evaluate the current scope.",
    ),
    ready: t(
      "تم التحقق من التفويض. استأنف للمتابعة.",
      "Authorization verified. Resume to continue.",
    ),
  };
  return (
    reasons[code] ||
    t(
      "تحقّق من حالة التفويض لدى المنسّق.",
      "Check authorization with the coordinator.",
    )
  );
}

export function Authorization({
  run,
  node,
  resume,
}: {
  run: Doc;
  node: Doc;
  resume: () => void;
}) {
  const { t } = useStudio();
  const [check, setCheck] = useState<Doc>();
  const [busy, wait] = useState(false);
  const [error, fail] = useState(false);
  const [copy, setCopy] = useState("");
  const output = run.states[node.id].output;
  const code = check?.code || output.code;
  // Never copy the API envelope, session headers, raw outputs or credentials.
  const {
    task,
    objective,
    paths,
    host,
    model,
    tokens,
    skills,
    actor,
    manifest,
    plan,
    head,
    contextRevision,
  } = check?.scope || output;
  const request = JSON.stringify(
    {
      task,
      objective,
      paths,
      host,
      model,
      tokens,
      skills,
      actor,
      manifest,
      plan,
      head,
      contextRevision,
    },
    null,
    2,
  );
  async function recheck() {
    wait(true);
    fail(false);
    setCopy("");
    setCheck(undefined);
    try {
      setCheck(
        await api("run.authorization", {
          id: run.id,
          revision: run.revision,
          node: node.id,
        }),
      );
    } catch {
      fail(true);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="task-authorization">
      <h4>{t("طلب تفويض المهمة", "Task authorization request")}</h4>
      <p role="status">{guidance(code, t)}</p>
      <dl>
        <dt>{t("الهدف", "Objective")}</dt>
        <dd dir="auto">{objective}</dd>
        <dt>{t("الوكيل والموديل", "Agent and model")}</dt>
        <dd>
          <bdi>
            {host} · {model || t("افتراضي الأداة", "Tool default")}
          </bdi>
        </dd>
        <dt>{t("الملفات", "Files")}</dt>
        <dd>{paths?.map((p: string) => <code key={p}>{p}</code>)}</dd>
        <dt>{t("سقف الرموز", "Token limit")}</dt>
        <dd>{tokens}</dd>
        <dt>{t("إصدار المشروع", "Project revision")}</dt>
        <dd>
          <bdi>{head || "—"}</bdi>
        </dd>
        <dt>{t("ملف التفويض", "Manifest")}</dt>
        <dd>
          <bdi>{manifest}</bdi>
        </dd>
      </dl>
      <small>
        {t(
          "الطلب يتضمن نص المهمة ومساراتها. شاركه فقط مع المشغّل الموثوق. النسخ لا يمنح صلاحيات.",
          "The request contains task text and paths. Share only with the trusted operator. Copying grants no permissions.",
        )}
      </small>
      <div className="line">
        {code !== "scope_changed" && code !== "checkout_changed" && (
          <button
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(request);
                setCopy("done");
              } catch {
                setCopy("manual");
              }
            }}
          >
            <Copy />
            {t("نسخ طلب التفويض", "Copy authorization request")}
          </button>
        )}
        <button disabled={busy} onClick={recheck}>
          <RefreshCw />
          {busy
            ? t("جارٍ الفحص…", "Checking…")
            : t("إعادة فحص التفويض", "Recheck authorization")}
        </button>
        {!busy && !error && (check?.ready || code === "scope_changed") && (
          <button className="primary" onClick={resume}>
            <Play />
            {t("استئناف", "Resume")}
          </button>
        )}
      </div>
      {copy === "done" && (
        <small role="status">{t("نُسخ الطلب", "Request copied")}</small>
      )}
      {copy === "manual" && (
        <label className="field">
          {t(
            "حدّد الطلب وانسخه يدويًا",
            "Select the request and copy manually",
          )}
          <textarea
            readOnly
            dir="ltr"
            value={request}
            onFocus={(e) => e.target.select()}
          />
        </label>
      )}
      {error && (
        <p role="alert" className="err">
          {t(
            "تعذّر التحقق. راجع حالة المهمة وأعد الفحص.",
            "Verification failed. Check task status and retry.",
          )}
        </p>
      )}
    </div>
  );
}
