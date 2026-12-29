import { useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  Folder,
  FolderOpen,
  X,
} from "lucide-react";
import { api, Doc, useStudio } from "./shared";
import { modelList, ModelField, RefreshModels } from "./models";
import "./composer.css";

function hostsFor(meta: Doc, plan: Doc): string[] {
  const routing = plan.answers?.routing ?? {};
  return meta.modelHosts.filter(
    (host: string) =>
      (!routing.allowed || routing.allowed.includes(host)) &&
      !routing.unavailable?.includes(host),
  );
}

function suggestedModel(meta: Doc, plan: Doc, host: string) {
  const catalog = modelList(meta, host);
  const saved = plan.phase2.team.models?.[host];
  return catalog?.models.includes(saved) ? saved : catalog?.models[0];
}

export function initialSelection(meta: Doc, plan: Doc): Doc {
  const team = plan.phase2.team;
  const developer = team.roles.find((r: Doc) => r.role === "Developer")?.tool;
  const allowed = hostsFor(meta, plan);
  const host =
    [developer, ...team.ranked, ...team.detected].find((h) =>
      allowed.includes(h),
    ) ?? "";
  return {
    host,
    model: suggestedModel(meta, plan, host),
    tokens: Math.min(4000, team.token_limit ?? 4000),
  };
}

type FileEntry = { path: string; directory: boolean };
type Listing = { entries: FileEntry[]; truncated: boolean };
type Selection = { paths: string[]; toggle: (path: string) => void };

function Directory({
  directory,
  paths,
  toggle,
}: Selection & { directory: string }) {
  const { t } = useStudio();
  const [listing, setListing] = useState<Listing>();
  const [failed, setFailed] = useState(false);
  const [open, expand] = useState<string[]>([]);
  useEffect(() => {
    if (failed) return;
    let active = true;
    api("guided.files", { directory })
      .then((result) => {
        if (active) setListing(result);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [directory, failed]);

  if (failed)
    return (
      <div className="line" role="alert">
        {t(
          "تعذّر عرض المجلد. تحقّق من صلاحية الوصول.",
          "Folder unavailable. Check read permissions.",
        )}
        <button type="button" onClick={() => setFailed(false)}>
          {t("إعادة المحاولة", "Retry")}
        </button>
      </div>
    );
  if (!listing)
    return (
      <small role="status">{t("جارٍ تحميل الملفات…", "Loading files…")}</small>
    );
  return (
    <ul className="compose-tree">
      {listing.entries.map(({ path, directory: folder }) => {
        const name = path.split("/").pop();
        const expanded = open.includes(path);
        return (
          <li key={path}>
            {folder ? (
              <>
                <button
                  type="button"
                  className="bare"
                  aria-expanded={expanded}
                  aria-label={path}
                  onClick={() =>
                    expand(
                      expanded
                        ? open.filter((p) => p !== path)
                        : [...open, path],
                    )
                  }
                >
                  {expanded ? (
                    <ChevronDown />
                  ) : (
                    <ChevronRight className="compose-arrow" />
                  )}
                  {expanded ? <FolderOpen /> : <Folder />}
                  <bdi>{name}</bdi>
                </button>
                {expanded && (
                  <Directory directory={path} paths={paths} toggle={toggle} />
                )}
              </>
            ) : (
              <label className="check">
                <input
                  type="checkbox"
                  aria-label={path}
                  checked={paths.includes(path)}
                  onChange={() => toggle(path)}
                />
                <FileText />
                <bdi>{name}</bdi>
              </label>
            )}
          </li>
        );
      })}
      {!listing.entries.length && (
        <li>
          <small>
            {t("لا توجد ملفات متاحة هنا.", "No selectable files here.")}
          </small>
        </li>
      )}
      {listing.truncated && (
        <li>
          <small>
            {t(
              "تظهر بعض محتويات هذا المجلد فقط.",
              "Only part of this folder is shown.",
            )}
          </small>
        </li>
      )}
    </ul>
  );
}

export function FilePicker({
  paths,
  toggle,
  buttonId,
}: Selection & { buttonId?: string }) {
  const { t } = useStudio();
  const [open, show] = useState(false);
  return (
    <div className="compose-files">
      <div className="line">
        <button
          type="button"
          id={buttonId}
          aria-expanded={open}
          onClick={() => show(!open)}
        >
          <FolderOpen />
          {t("اختيار الملفات", "Choose files")}
        </button>
        <small>
          {t(
            "حدّد الملفات المسموح للوكيل تعديلها.",
            "Select the files this agent may edit.",
          )}
        </small>
      </div>
      {!!paths.length && (
        <div className="line compose-tags">
          {paths.map((path) => (
            <button
              type="button"
              key={path}
              onClick={() => toggle(path)}
              aria-label={t("إزالة ", "Remove ") + path}
            >
              <bdi dir="ltr">{path}</bdi>
              <X />
            </button>
          ))}
        </div>
      )}
      {open && (
        <div className="compose-browser">
          <Directory directory="" paths={paths} toggle={toggle} />
        </div>
      )}
    </div>
  );
}

export function Composer({
  node,
  onChange,
}: {
  node: Doc;
  onChange: (patch: Doc) => void;
}) {
  const { t, plan, meta, go } = useStudio();
  const paths: string[] = node.paths ?? [];
  const hosts = hostsFor(meta, plan);
  const detected: string[] = plan.phase2.team.detected;
  const host = node.host ?? "";
  const toggle = (path: string) =>
    onChange({
      paths: paths.includes(path)
        ? paths.filter((p) => p !== path)
        : [...paths, path],
    });
  return (
    <>
      <section className="compose-panel">
        <h3>
          <span>01</span>
          {t("شو بدك نشتغل اليوم؟", "What should we work on today?")}
        </h3>
        <textarea
          id="guided-prompt"
          aria-label={t("المهمة", "Task")}
          dir={node.prompt ? "auto" : t("rtl", "ltr")}
          rows={4}
          placeholder={t(
            "مثلاً، أضف رسالة توضّح سبب فشل تسجيل الدخول.",
            "For example, explain why sign-in failed in the login form.",
          )}
          value={node.prompt ?? ""}
          onChange={(e) => onChange({ prompt: e.target.value })}
        />
      </section>
      <section className="compose-panel">
        <h3>
          <span>02</span>
          {t("الوكيل ونطاق المهمة", "Agent and task scope")}
        </h3>
        <div className="compose-options">
          <label className="field">
            {t("الوكيل", "Host")}
            <select
              aria-label={t("الوكيل", "Host")}
              id="guided-host"
              dir="ltr"
              value={host}
              onChange={(e) =>
                onChange({
                  host: e.target.value,
                  model: suggestedModel(meta, plan, e.target.value),
                })
              }
            >
              <option value="">{t("اختر وكيلاً", "Choose a host")}</option>
              {host && !hosts.includes(host) && (
                <option value={host} disabled>
                  {host} · {t("معطّل", "Disabled")}
                </option>
              )}
              {hosts.map((h) => (
                <option key={h} value={h} disabled={!detected.includes(h)}>
                  {h}
                  {!detected.includes(h) &&
                    t(" · غير مثبّت", " · Not installed")}
                </option>
              ))}
            </select>
          </label>
          <div id="guided-model" tabIndex={-1}>
            {host ? (
              <ModelField
                host={host}
                value={node.model}
                on={(v) => onChange({ model: v || undefined })}
              />
            ) : (
              <small>
                {t(
                  "اختر وكيلاً لعرض النماذج المتوافقة.",
                  "Choose a host to see compatible models.",
                )}
              </small>
            )}
          </div>
          <label className="field">
            {t("حدّ التوكنز", "Token ceiling")}
            <input
              id="guided-budget"
              type="number"
              min={1}
              step={1}
              aria-label={t("حدّ التوكنز", "Token ceiling")}
              value={node.tokens ?? ""}
              onChange={(e) =>
                onChange({
                  tokens: e.target.value ? Number(e.target.value) : undefined,
                })
              }
            />
          </label>
        </div>
        {(!hosts.some((h) => detected.includes(h)) ||
          (host && !hosts.includes(host))) && (
          <div className="note">
            {t(
              "فعّل وكيلاً مثبّتًا يدعم التشغيل.",
              "Enable an installed host that supports execution.",
            )}
            <button type="button" onClick={() => go(4)}>
              {t("إعدادات الوكلاء", "Agent settings")}
            </button>
          </div>
        )}
        <RefreshModels />
        <FilePicker buttonId="guided-files" paths={paths} toggle={toggle} />
      </section>
    </>
  );
}
