import React, { useState } from "react";
import { GitPullRequest, ShieldCheck } from "lucide-react";
import { api, Doc, Field, JsonField, Tags, fmt, useStudio } from "./shared";

export function GitHub() {
  const { doc, edit, t } = useStudio();
  const settings: Doc = doc.studio?.github || {};
  const [form, setForm] = useState<Doc>({ operation: "discover" });
  const [review, setReview] = useState<Doc>();
  const [permission, setPermission] = useState<Doc>();
  const [result, setResult] = useState<Doc>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const change = (patch: Doc, project = false) => {
    setReview(undefined);
    setPermission(undefined);
    setResult(undefined);
    setError("");
    if (project)
      edit((d) => {
        d.studio ??= {};
        d.studio.github = { ...settings, ...patch };
        if (d.studio.github.strategy === "staging")
          d.studio.github.method = "squash";
      });
    else setForm({ ...form, ...patch });
  };
  const op = form.operation;
  const candidate = ["merge", "verify"].includes(op);
  const actions = [
    [
      "discover",
      t("استكشاف الفروع والحماية", "Discover branches and protection"),
    ],
    ["push", t("دفع نسخة إلى فرع جديد", "Push a commit to a new branch")],
    ["pr", t("فتح طلب دمج", "Open pull request")],
    ["inspect", t("فحص طلب دمج", "Inspect pull request")],
    ["merge", t("دمج والتحقق من النتيجة", "Merge and verify")],
    ["verify", t("إعادة فحص النسخة المدمجة", "Recheck merged revision")],
  ];
  async function perform(phase: "prepare" | "execute" | "approve") {
    setBusy(true);
    setError("");
    try {
      if (phase === "prepare") {
        setResult(undefined);
        setPermission(undefined);
        setReview(await api("github.prepare", { ...form, settings }));
      } else {
        if (phase === "approve")
          await api("permission.approve", {
            id: permission?.id,
            duration: "once",
          });
        const out = await api("github.execute", {
          ...form,
          settings,
          digest: review?.digest,
        });
        setPermission(out.permission);
        if (out.result) {
          setReview(undefined);
          setResult(out.result);
        }
      }
    } catch (e) {
      setError(String(e));
      setReview(undefined);
      setPermission(undefined);
    } finally {
      setBusy(false);
    }
  }
  const input = (
    k: string,
    label: string,
    project = false,
    options?: any[],
    fallback = "",
  ) => (
    <Field
      label={label}
      ltr
      value={(project ? settings : form)[k] ?? fallback}
      options={options}
      on={(v) => change({ [k]: k === "number" ? Number(v) : v }, project)}
    />
  );
  return (
    <section>
      <h2>
        <GitPullRequest /> GitHub
      </h2>
      <p>
        {t(
          "احفظ إعدادات المشروع قبل الاتصال. يستخدم الاستوديو حساب gh المحلي. تتطلب كل عملية إذناً منفصلاً.",
          "Save project settings before connecting. Studio uses your local gh account. Each action requires separate approval.",
        )}
      </p>
      <fieldset disabled={busy}>
        <label className="line">
          <input
            type="checkbox"
            checked={settings.enabled === true}
            onChange={(e) => change({ enabled: e.target.checked }, true)}
          />
          {t("تفعيل GitHub لهذا المشروع", "Enable GitHub for this project")}
        </label>
        {settings.enabled === true && (
          <>
            <div className="grid">
              {input(
                "repo",
                t("المستودع (owner/repo)", "Repository (owner/repo)"),
                true,
              )}
              {input(
                "strategy",
                t("استراتيجية الفروع", "Branch strategy"),
                true,
                [
                  ["direct", t("طلب مباشر إلى الفرع الرئيسي", "PR to primary")],
                  ["staging", t("تجربة ثم إصدار", "Staging then release")],
                ],
                "direct",
              )}
              {input(
                "primary",
                t("الفرع الرئيسي", "Primary branch"),
                true,
                undefined,
                "main",
              )}
              {input(
                "staging",
                t("فرع التجربة", "Staging branch"),
                true,
                undefined,
                "staging",
              )}
              {input(
                "method",
                t("طريقة دمج المهمة", "Task merge method"),
                true,
                settings.strategy === "staging"
                  ? ["squash"]
                  : ["squash", "merge"],
                "squash",
              )}
              <Tags
                label={t(
                  "حسابات المراجعين الموثوقين",
                  "Trusted reviewer logins",
                )}
                value={settings.owners || []}
                on={(owners) => change({ owners }, true)}
              />
            </div>
            <JsonField
              value={settings.checks || {}}
              label={t(
                'الفحوصات ومعرفات تطبيقاتها الموثوقة مثل {"ci":123}',
                'Required checks and trusted App IDs, e.g. {"ci":123}',
              )}
              on={(checks) => change({ checks }, true)}
            />
            <p>
              {t(
                "يتطلب الدمج حماية صارمة ومراجعة مستقلة. يحتفظ الإصدار بسجل الفرعين.",
                "Merge requires strict branch protection and independent review. Releases preserve both histories.",
              )}
            </p>
            <p>
              {t(
                "حدّد معرّف التطبيق لكل فحص GitHub إلزامي، مع فحص موثوق واحد على الأقل قبل الدمج وبعده. تُفحص النسخة المحددة محلياً في مستودع مؤقت إذا لزم جلبها.",
                "Pin GitHub App IDs for required GitHub checks, at least one before and after merge. Local checks can fetch the exact revision into a temporary mirror.",
              )}
            </p>
            <h3>{t("عملية واحدة", "One action")}</h3>
            <Field
              label={t("الإجراء", "Action")}
              value={op}
              options={actions}
              on={(v) => change({ operation: v, release: false })}
            />
            <div className="grid">
              {(candidate || op === "inspect") &&
                input("number", t("رقم طلب الدمج", "PR number"))}
              {op !== "discover" && op !== "inspect" && (
                <>
                  {input("branch", t("فرع المصدر", "Source branch"))}
                  {input("head", t("معرّف نسخة المصدر", "Head SHA"))}
                  {(candidate || op === "pr") &&
                    settings.strategy === "staging" && (
                      <label className="line">
                        <input
                          type="checkbox"
                          checked={!!form.release}
                          onChange={(e) =>
                            change({ release: e.target.checked })
                          }
                        />
                        {t(
                          "إصدار من التجربة إلى الرئيسي",
                          "Release staging to primary",
                        )}
                      </label>
                    )}
                  {candidate && (
                    <>
                      {input(
                        "base_sha",
                        t("نسخة الهدف قبل الدمج", "Base SHA before merge"),
                      )}
                      {input(
                        "candidate",
                        t("نسخة الدمج التجريبية", "Test merge SHA"),
                      )}
                    </>
                  )}
                  {op === "pr" && (
                    <>
                      {input("title", t("عنوان الطلب", "PR title"))}
                      <Field
                        label={t(
                          "الوصف والأدلة والمخاطر",
                          "Description, evidence and risks",
                        )}
                        value={form.body}
                        multi
                        on={(body) => change({ body })}
                      />
                    </>
                  )}
                </>
              )}
            </div>
            {candidate && (
              <p>
                {t(
                  "افحص الطلب أولاً للحصول على معرّفات النسخ. احتفظ بها لإعادة التحقق.",
                  "Inspect the PR first for revision IDs. Keep these IDs for verification.",
                )}
              </p>
            )}
            {!review && (
              <button onClick={() => perform("prepare")} disabled={!op}>
                {t("مراجعة محلية", "Review offline")}
              </button>
            )}
            {review && (
              <>
                <pre dir="ltr">{fmt(review.plan)}</pre>
                {permission?.reason === "denied" ? (
                  <p className="err">
                    {t(
                      "السياسة تمنع هذه العملية",
                      "Operation denied by policy",
                    )}
                  </p>
                ) : (
                  <button
                    onClick={() => perform(permission ? "approve" : "execute")}
                  >
                    <ShieldCheck />
                    {permission
                      ? t(
                          "أوافق على التنفيذ مرة واحدة",
                          "Approve once and execute",
                        )
                      : t("طلب إذن التنفيذ", "Request approval")}
                  </button>
                )}
              </>
            )}
            {error && (
              <p className="err" role="alert">
                {error}
              </p>
            )}
            {result && (
              <div className="row" role="status">
                {result.proposal && (
                  <button onClick={() => change(result.proposal, true)}>
                    {t("تطبيق الاقتراح على المسودة", "Apply proposal to draft")}
                  </button>
                )}
                {result.candidate && (
                  <button
                    onClick={() =>
                      change({
                        ...result,
                        operation: "merge",
                        release: result.branch === settings.staging,
                      })
                    }
                  >
                    {t("مراجعة نسخة الدمج", "Review merge candidate")}
                  </button>
                )}
                {result.status === "open" && (
                  <p>
                    {t(
                      "المهمة مفتوحة. افحص النتائج قبل اتخاذ القرار. لم يتم التراجع تلقائياً.",
                      "Task remains open. Review results before deciding. No automatic revert was attempted.",
                    )}
                  </p>
                )}
                {op === "merge" && result.sha && (
                  <button onClick={() => change({ operation: "verify" })}>
                    {t("التحقق مجدداً", "Verify again")}
                  </button>
                )}
                <pre dir="ltr">{fmt(result)}</pre>
              </div>
            )}
          </>
        )}
      </fieldset>
    </section>
  );
}
