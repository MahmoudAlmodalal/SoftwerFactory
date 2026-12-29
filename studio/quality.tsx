import { useEffect, useState } from "react";
import { Actions, api, Doc, entries, Field, move, useStudio } from "./shared";

export function Quality() {
  const { doc, edit, t } = useStudio();
  const checks: Doc[] = doc.studio?.checks || [];
  const [inventory, setInventory] = useState<Doc>({});
  const [response, setResponse] = useState<Doc>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const impact: Doc = {
    "python-syntax": "كشف أخطاء صياغة بايثون قبل التشغيل",
    "json-syntax": "كشف ملفات JSON غير الصالحة",
    conflicts: "كشف علامات تعارض الدمج في ملفات المصدر",
  };
  const labels: Doc = {
    passed: t("نجح", "Passed"),
    failed: t("فشل", "Failed"),
    unavailable: t("لم يُتحقق منه", "Not verified"),
    pending: t("بانتظار إذن التنفيذ", "Awaiting approval"),
    denied: t("رُفض الإذن", "Permission denied"),
    prepared: t(
      "نجحت التجربة المحلية وأُنشئ الملف",
      "Local trial passed and file created",
    ),
  };
  const pre = t("قبل الدمج", "Pre-merge"),
    post = t("بعد الدمج", "Post-merge");
  function update(next: Doc[]) {
    setResponse({});
    edit((draft) => {
      (draft.studio ??= {}).checks = next;
    });
  }
  function add(id: string, runner = "github") {
    const stage = checks.some((row) => row.id === id && row.stage === "pre")
      ? "post"
      : "pre";
    update([...checks, { id, stage, runner, required: true }]);
  }
  function canAdd(id: string) {
    return (
      /^[A-Za-z0-9][a-zA-Z0-9 _./:()-]{0,99}$/.test(id) &&
      checks.filter((row) => row.id === id).length < 2
    );
  }
  async function invoke(action: string, payload: Doc = {}, approval?: string) {
    setBusy(true);
    setError("");
    setResponse({});
    try {
      if (approval)
        await api("permission.approve", { id: approval, duration: "once" });
      const result = await api("quality." + action, payload);
      if (action === "discover") setInventory(result);
      else {
        setResponse({ ...result, action, payload });
        if (result.status === "prepared")
          setInventory(await api("quality.discover"));
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void invoke("discover");
  }, []);
  return (
    <>
      <section>
        <div className="line">
          <h3 className="grow">{t("فحوصات المشروع", "Project checks")}</h3>
          <button disabled={busy} onClick={() => invoke("discover")}>
            {t("إعادة الفحص", "Rescan")}
          </button>
        </div>
        <p>
          {t(
            "قراءة ملفات المشروع فقط. لا تُشغّل أوامر المشروع تلقائياً.",
            "Static inspection only. Project scripts never run automatically.",
          )}
        </p>
        {entries(inventory.found).map(([id, source]) => (
          <div className="row line" key={id}>
            <b className="grow" dir="ltr">
              {id}
            </b>
            <code dir="ltr">{source}</code>
          </div>
        ))}
        {inventory.found && !entries(inventory.found).length && (
          <p>
            {t("لم نعثر على فحوصات معروفة.", "No recognized checks found.")}
          </p>
        )}
        {inventory.jobs?.map((id: string) => (
          <div className="row line" key={id}>
            <span className="grow" dir="ltr">
              {id}
            </span>
            <button disabled={busy || !canAdd(id)} onClick={() => add(id)}>
              {t("إضافة فحص GitHub", "Add GitHub check")}
            </button>
          </div>
        ))}
        <h3>{t("فحوصات مقترحة", "Suggested checks")}</h3>
        {entries(inventory.suggestions).map(([id, item]) => (
          <div className="row line" key={id}>
            <div className="grow">
              <b dir="ltr">{id}</b>
              <p>{t(impact[id], item.impact)}</p>
              <small>
                {t("حتى ١٠ ثوانٍ محلياً أو مهمة Actions واحدة", item.cost)}
              </small>
            </div>
            <button
              disabled={!canAdd(id) || busy}
              onClick={() => add(id, "local")}
            >
              {t("إضافة", "Add")}
            </button>
          </div>
        ))}
      </section>
      <section>
        <h3>{t("ترتيب بوابة الجودة", "Quality gate order")}</h3>
        <p>
          {t(
            "تعمل الأدوات المحلية في بيئة معزولة. للدمج عبر GitHub، اربط كل فحص مطلوب قبل الدمج بتطبيق موثوق يتحقق من نسخة الدمج نفسها.",
            "Local tools run in isolation. For GitHub merges, pin every required pre-merge check to a trusted app that verifies the exact candidate.",
          )}
        </p>
        {checks.map((row, i) => {
          const change = (patch: Doc) =>
            update(checks.map((r, j) => (i === j ? { ...r, ...patch } : r)));
          return (
            <div className="row" key={row.id + row.stage}>
              <div className="line">
                <b className="grow" dir="ltr">
                  {i + 1}. {row.id}
                </b>
                <Actions
                  up={i ? () => update(move(checks, i, i - 1)) : undefined}
                  down={
                    i + 1 < checks.length
                      ? () => update(move(checks, i, i + 1))
                      : undefined
                  }
                  remove={() => update(checks.filter((_, j) => j !== i))}
                />
              </div>
              <div className="line">
                <Field
                  label={t("التوقيت", "Stage")}
                  value={row.stage}
                  options={[
                    ["pre", pre],
                    ["post", post],
                  ]}
                  on={(stage) => {
                    if (
                      stage &&
                      !checks.some((r) => r.id === row.id && r.stage === stage)
                    )
                      change({ stage });
                  }}
                />
                <Field
                  label={t("مكان التنفيذ", "Runner")}
                  value={row.runner}
                  options={[
                    ...(Object.hasOwn(impact, row.id)
                      ? [["local", t("محلي", "Local")]]
                      : []),
                    ["github", "GitHub Actions"],
                  ]}
                  on={(runner) => {
                    if (runner) change({ runner });
                  }}
                />
                <label className="check">
                  <input
                    type="checkbox"
                    checked={row.required}
                    onChange={() => change({ required: !row.required })}
                  />
                  {t("مطلوب", "Required")}
                </label>
                {Object.hasOwn(impact, row.id) && (
                  <button
                    disabled={busy}
                    onClick={() => invoke("prepare", { check: row })}
                  >
                    {row.runner === "github"
                      ? t("تجهيز ملف Actions", "Prepare Actions workflow")
                      : t("تجهيز أداة محلية", "Prepare local tool")}
                  </button>
                )}
              </div>
            </div>
          );
        })}
        <div className="line row">
          <Field
            label={t("اسم فحص GitHub", "GitHub check name")}
            value={name}
            on={setName}
            ltr
          />
          <button
            disabled={busy || !canAdd(name)}
            onClick={() => {
              add(name);
              setName("");
            }}
          >
            {t("إضافة فحص", "Add check")}
          </button>
        </div>
        <p>
          {t(
            "لا تمنح التجربة المحلية إذن الدمج. يلزم إذن مستقل لإصلاح فشل بعد الدمج أو التراجع عنه.",
            "Local trials cannot authorize a merge. Repair or revert after a failed merge check requires separate approval.",
          )}
        </p>
        <button
          className="primary"
          disabled={
            busy ||
            !checks.some((r) => r.stage === "pre" && r.runner === "local")
          }
          onClick={() => invoke("run", { checks })}
        >
          {t("تجربة محلية قبل الدمج", "Run local pre-merge trial")}
        </button>
        <div role="status">
          {busy && <p>{t("جارٍ الفحص…", "Checking…")}</p>}
          {error && <p className="err">{error}</p>}
          {response.status && (
            <h4>
              {labels[response.status]} <code dir="ltr">{response.path}</code>
            </h4>
          )}
          {response.results?.map((r: Doc) => (
            <div className="line row" key={r.id}>
              <b dir="ltr" className="grow">
                {r.id}
              </b>
              {labels[r.status]}
            </div>
          ))}
          {response.status === "pending" && (
            <>
              {response.preview && (
                <>
                  <p>
                    {t(
                      "سيُنشأ الملف بعد نجاح التجربة المعزولة فقط. لن يُرفع إلى GitHub.",
                      "The file is created only after the isolated trial passes. Nothing is pushed to GitHub.",
                    )}
                  </p>
                  <pre dir="ltr">{response.preview}</pre>
                </>
              )}
              <button
                disabled={busy}
                onClick={() =>
                  invoke(
                    response.action,
                    response.payload,
                    response.permission.id,
                  )
                }
              >
                {t("السماح مرة واحدة والتنفيذ", "Approve once and run")}
              </button>
            </>
          )}
        </div>
      </section>
    </>
  );
}
