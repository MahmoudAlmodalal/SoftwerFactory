import { useState } from "react";
import { Doc, useStudio } from "./shared";
import defaults from "../skills/agentc/scripts/model_defaults.json";

// A running Studio can serve new browser assets before its Python process restarts.
export function modelList(meta: Record<string, any>, host: string) {
  const current = meta.modelCatalog?.[host];
  if (current?.models?.length) return current;
  if (!Object.hasOwn(defaults, host)) return undefined;
  return {
    models: defaults[host as keyof typeof defaults],
    required: host === "agy" || host === "opencode",
    source: "fallback",
  };
}

export function RefreshModels() {
  const { t, meta, refreshModels } = useStudio();
  const [status, setStatus] = useState("");
  if (!meta.modelCatalog)
    return (
      <p role="status">
        {t(
          "القائمة احتياطية. أعد تشغيل Studio لتحديثها والاحتفاظ بنماذج الوكلاء المعطّلين بعد مغادرة الصفحة.",
          "Using fallback lists. Restart Studio to refresh models and retain disabled choices after leaving this page.",
        )}
      </p>
    );
  return (
    <div className="line">
      <button
        type="button"
        disabled={status === "busy"}
        onClick={async () => {
          setStatus("busy");
          try {
            await refreshModels();
            setStatus("ok");
          } catch {
            setStatus("error");
          }
        }}
      >
        {status === "busy"
          ? t("جاري التحديث…", "Refreshing…")
          : t("تحديث النماذج", "Refresh models")}
      </button>
      <small role="status">
        {status === "ok" &&
          t(
            "تم تحديث القوائم. راجع مصدر كل قائمة.",
            "Model lists updated. Check each list’s source.",
          )}
        {status === "error" &&
          t(
            "تعذّر التحديث. بقيت القوائم السابقة.",
            "Refresh failed. Previous lists retained.",
          )}
        {!status &&
          t(
            "يفحص التحديث قوائم الأدوات دون إرسال مهام.",
            "Refresh checks tool catalogs without submitting tasks.",
          )}
      </small>
    </div>
  );
}

export function resolveSelection(base: Doc = {}, selection: Doc = {}) {
  const host = selection.host ?? base.host;
  const inherited = host === base.host ? base.model : undefined;
  return { host, inherited, model: selection.model ?? inherited };
}

export function ModelField({
  host,
  value,
  inherited,
  on,
  showHost = false,
}: {
  host: string;
  value?: string;
  inherited?: string;
  on: (value: string) => void;
  showHost?: boolean;
}) {
  const { meta, t } = useStudio();
  const catalog = modelList(meta, host);
  if (!catalog) return null;
  const effective = value || inherited;
  const missing = effective && !catalog.models.includes(effective);
  const label = t("الموديل", "Model");
  return (
    <label className="field model-choice">
      <span>
        {label} · {host} ·{" "}
        {catalog.source === "local"
          ? t("قائمة محلية", "Local list")
          : catalog.source === "stale"
            ? t(
                "تعذّر التحديث · آخر قائمة محفوظة",
                "Refresh failed · last saved list",
              )
            : t("قائمة احتياطية", "Fallback list")}
      </span>
      <select
        aria-label={showHost ? label + " · " + host : label}
        title={value || label}
        dir="ltr"
        value={value ?? ""}
        aria-invalid={!!missing}
        onChange={(e) => on(e.target.value)}
      >
        <option value="">
          {inherited
            ? t("موروث", "Inherited") + " · " + inherited
            : catalog.required
              ? t("اختر موديلًا (مطلوب)", "Select a model (required)")
              : t("افتراضي الأداة", "Tool default")}
        </option>
        {missing && value && (
          <option value={value} disabled>
            {value} · {t("غير مدرج", "Not listed")}
          </option>
        )}
        {catalog.models.map((id: string) => (
          <option key={id} value={id}>
            {id}
          </option>
        ))}
      </select>
      {missing && (
        <small role="alert">
          {t(
            "حدّث القائمة أو اختر موديلًا مدرجًا قبل الحفظ.",
            "Refresh or choose a listed model before saving.",
          )}
        </small>
      )}
    </label>
  );
}
