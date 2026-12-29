import React, { useEffect, useState } from "react";
import { RefreshCw, ShieldCheck } from "lucide-react";
import { api, Doc, Field, fmt, Lang, set, useStudio } from "./shared";
import "./permissions.css";

export function NodePermissions({
  node,
  change,
}: {
  node: Doc;
  change: (patch: Doc) => void;
}) {
  const { t } = useStudio();
  const [scope, select] = useState("permissions");
  return (
    <details className="permission-inspector">
      <summary>{t("أذونات التنفيذ", "Execution permissions")}</summary>
      <p>
        {t(
          "تُطبّق القاعدة الأكثر تقييداً. تعني الشرطة وراثة الإعداد.",
          "The strictest rule wins. A dash inherits the default.",
        )}
      </p>
      <label className="field">
        <span>{t("النطاق", "Scope")}</span>
        <select value={scope} onChange={(e) => select(e.target.value)}>
          <option value="permissions">{t("المرحلة", "Stage")}</option>
          <option value="agentPermissions">{t("الوكيل", "Agent")}</option>
          <option value="elementPermissions">{t("العنصر", "Element")}</option>
        </select>
      </label>
      <PermissionFields
        value={node[scope]}
        onChange={(rules) => change({ [scope]: rules })}
      />
    </details>
  );
}

export function PermissionFields({
  value = {},
  onChange,
}: {
  value?: Doc;
  onChange: (rules: Doc) => void;
}) {
  const { t } = useStudio();
  const operations: Doc = {
    "*": t("كل الإجراءات", "All operations"),
    run: t("بدء التشغيل", "Start run"),
    agent: t("استدعاء وكيل", "Invoke agent"),
    review: t("المراجعة", "Review"),
    code: t("كتابة الكود", "Write code"),
    cli: t("سطر الأوامر", "CLI"),
    mcp: "MCP",
    api: "API",
    github: "GitHub",
    "github.push": t("دفع التغييرات", "GitHub push"),
    "github.pr": t("فتح طلب دمج", "Open pull request"),
    "github.merge": t("دمج الطلب", "Merge pull request"),
    check: t("الفحوصات", "Checks"),
  };
  const modes = [
    ["deny", t("منع", "Deny")],
    ["each", t("اسأل كل مرة", "Ask every time")],
    ["first", t("اسأل أول مرة", "Ask first")],
    ["auto", t("تلقائي", "Automatic")],
  ];
  return (
    <div className="grid">
      {[...new Set([...Object.keys(operations), ...Object.keys(value)])].map(
        (op) => (
          <Field
            key={op}
            label={operations[op] || op}
            value={value[op]}
            options={modes}
            on={(v) => {
              const next = { ...value };
              set(next, op, v);
              onChange(next);
            }}
          />
        ),
      )}
    </div>
  );
}

type Send = (action: string, data?: Doc) => Promise<void>;
const date = (time: number) => new Date(time * 1000).toLocaleString();

const grantDurations = (t: Lang): Doc => ({
  once: t("مرة واحدة", "Once"),
  run: t("هذا التشغيل", "This run"),
  ttl: t("مدة مخصصة", "Custom duration"),
  persistent: t("دائم لهذا المشروع", "Persistent for this project"),
});

function Approval({
  item,
  send,
  busy,
}: {
  item: Doc;
  send: Send;
  busy: boolean;
}) {
  const { t } = useStudio();
  const [duration, choose] = useState("once");
  const [minutes, change] = useState("15");
  const { id, operation, target, run, revision, effects, mode, state } = item;
  const durations = grantDurations(t);
  return (
    <div className="row">
      <div className="line">
        <strong>{operation}</strong>
        <bdi>{target}</bdi>
        <small>{id.slice(0, 10)}</small>
        {state !== "pending" && (
          <span className="pill">
            {state === "denied"
              ? t("مرفوض", "Denied")
              : durations[item.duration]}
          </span>
        )}
      </div>
      <p>
        {t("التشغيل", "Run")} <bdi>{run}</bdi> · {t("الإصدار", "Revision")}{" "}
        <bdi>{revision}</bdi>
      </p>
      {effects.length > 0 && (
        <>
          <strong>{t("الإجراءات التابعة", "Nested effects")}</strong>
          <pre dir="ltr">{fmt(effects)}</pre>
        </>
      )}
      {item.expires && (
        <small>
          {t("ينتهي في", "Expires")} {date(item.expires)}
        </small>
      )}
      {state === "pending" ? (
        <div className="line">
          <select
            aria-label={t("مدة الإذن", "Grant duration")}
            value={duration}
            onChange={(e) => choose(e.target.value)}
          >
            {Object.keys(durations)
              .filter((k) => mode !== "each" || k === "once")
              .map((k) => (
                <option value={k} key={k}>
                  {durations[k]}
                </option>
              ))}
          </select>
          {duration === "ttl" && (
            <Field
              type="number"
              label={t("دقائق", "Minutes")}
              value={minutes}
              on={change}
            />
          )}
          <button
            className="primary"
            disabled={busy}
            onClick={() =>
              send("approve", { id, duration, seconds: Number(minutes) * 60 })
            }
          >
            {t("موافقة", "Approve")}
          </button>
          <button
            className="danger"
            disabled={busy}
            onClick={() => send("deny", { id })}
          >
            {t("رفض", "Deny")}
          </button>
        </div>
      ) : (
        <button disabled={busy} onClick={() => send("revoke", { id })}>
          {t("إلغاء القرار", "Revoke")}
        </button>
      )}
    </div>
  );
}

export function Permissions() {
  const { doc, edit, t, guided, openPage } = useStudio();
  const [data, update] = useState<Doc>();
  const [rules, change] = useState<Doc>();
  const [error, warn] = useState("");
  const [busy, wait] = useState(false);
  const send: Send = async (action, payload = {}) => {
    wait(true);
    try {
      update(await api("permission." + action, payload));
      if (action === "policy") change(undefined);
      warn("");
    } catch (e: any) {
      warn(e.message);
    } finally {
      wait(false);
    }
  };
  useEffect(() => {
    send("status");
  }, []);
  const events: Doc = {
    requested: "طلب",
    blocked: "حظر",
    approved: "موافقة",
    denied: "رفض",
    revoked: "إلغاء",
    used: "استخدام",
    consumed: "استهلاك",
    automatic: "تلقائي",
    expired: "انتهاء",
    policy: "تغيير السياسة",
  };
  return (
    <div className="permission-center">
      {guided && (
        <button onClick={() => openPage("monitor")}>
          {t("العودة للمهام", "Back to tasks")}
        </button>
      )}
      <section>
        <div className="line">
          <ShieldCheck />
          <h3>{t("مركز الموافقات", "Approval Center")}</h3>
          <button disabled={busy} onClick={() => send("status")}>
            <RefreshCw />
            {t("تحديث", "Refresh")}
          </button>
        </div>
        {error && (
          <p role="alert" className="err">
            {error}
          </p>
        )}
        {data && (
          <>
            <p>
              {data.pending.length
                ? t(
                    "راجع الهدف والآثار قبل الموافقة.",
                    "Review the target and effects before approving.",
                  )
                : t("لا توجد طلبات معلقة.", "No pending requests.")}
            </p>
            {data.pending.map((item: Doc) => (
              <Approval key={item.id} {...{ item, send, busy }} />
            ))}
          </>
        )}
      </section>
      {data && (
        <details className="box">
          <summary>
            {t("قرارات المشروع", "Project decisions")} · {data.active.length}
          </summary>
          {data.active.map((item: Doc) => (
            <Approval key={item.id} {...{ item, send, busy }} />
          ))}
        </details>
      )}
      <details className="box">
        <summary>
          {t("أذونات تنفيذ المشروع", "Project execution permissions")}
        </summary>
        <p>
          {t(
            "تسري القاعدة الأكثر تقييداً بين الإعداد العام والمشروع والوكيل والمرحلة والعنصر. تعني الشرطة وراثة الإعداد. تبقى قيود أمان التنفيذ سارية.",
            "The strictest rule across global, project, agent, stage and element applies. A dash inherits the default. Runtime safeguards always apply.",
          )}
        </p>
        <PermissionFields
          value={doc.studio?.permissions}
          onChange={(value) =>
            edit((d) => {
              (d.studio ??= {}).permissions = value;
            })
          }
        />
      </details>
      {data && (
        <>
          <details className="box">
            <summary>
              {t(
                "سياسة المشغّل لكل المشاريع",
                "Operator policy for all projects",
              )}
            </summary>
            <p>
              {t(
                "الإعداد الافتراضي هو السؤال أول مرة. التلقائي يتجاوز طلب الإذن. تغيير السياسة يلغي قرارات وطلبات كل المشاريع.",
                "The default is Ask first. Automatic skips consent. Changing the policy clears decisions and requests across all projects.",
              )}
            </p>
            <PermissionFields value={rules ?? data.rules} onChange={change} />
            <div className="row">
              <button
                disabled={busy || !rules}
                onClick={() => {
                  if (
                    confirm(
                      t(
                        "تطبيق السياسة وإلغاء كل الأذونات؟",
                        "Apply this policy and clear all grants?",
                      ),
                    )
                  )
                    send("policy", { rules });
                }}
              >
                {t("تطبيق لكل المشاريع", "Apply to all projects")}
              </button>
            </div>
          </details>
          <details className="box">
            <summary>{t("سجل الأذونات", "Permission history")}</summary>
            {data.audit.map((row: Doc, i: number) => (
              <div key={i} className="line row">
                <small>{date(row.at)}</small>
                <strong>{t(events[row.event] || row.event, row.event)}</strong>
                <code>{row.operation}</code>
                {row.duration && (
                  <small>{grantDurations(t)[row.duration]}</small>
                )}
                <small>{row.id.slice(0, 10)}</small>
              </div>
            ))}
          </details>
        </>
      )}
    </div>
  );
}
