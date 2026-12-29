import { useState } from "react";
import { useStudio } from "./shared";

export function RefreshModels() {
  const { t, meta, refreshModels } = useStudio();
  const [status, setStatus] = useState("");
  if (!meta.modelCatalog)
    return (
      <p role="alert">
        {t(
          "أعد تشغيل Studio لتحميل قوائم النماذج",
          "Restart Studio to load model lists",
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

export function ModelField({
  host,
  value,
  on,
}: {
  host: string;
  value?: string;
  on: (value: string) => void;
}) {
  const { meta, t } = useStudio();
  const catalog = meta.modelCatalog?.[host];
  if (!catalog) return null;
  const missing = value && !catalog.models.includes(value);
  const label = t("الموديل", "Model");
  return (
    <label className="field">
      <span>
        {label} ·{" "}
        {catalog.source === "local"
          ? t("قائمة محلية", "Local list")
          : t("قائمة احتياطية", "Fallback list")}
      </span>
      <select
        aria-label={label}
        dir="ltr"
        value={value ?? ""}
        aria-invalid={!!missing}
        onChange={(e) => on(e.target.value)}
      >
        <option value="">
          {catalog.required
            ? t("اختر موديلًا (مطلوب)", "Select a model (required)")
            : t("افتراضي الأداة", "Tool default")}
        </option>
        {missing && (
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
