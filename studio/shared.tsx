import React, { createContext, useContext, useState, useEffect } from "react";
import { ChevronDown, ChevronUp, Trash2 } from "lucide-react";
export type Doc = Record<string, any>;
export type Lang = (ar: string, en: string) => string;
export type Edit = (change: (doc: Doc) => void) => void;
export type PlanState = {
  guided: boolean;
  doc: Doc;
  meta: Doc;
  refreshModels: () => Promise<void>;
  plan: Doc;
  state: Doc;
  t: Lang;
  edit: Edit;
  go: (n: number) => void;
  openPage: (key: string) => void;
  send: (
    action: string,
    data?: Doc,
    quiet?: boolean,
  ) => Promise<Doc | undefined>;
  replace: (d: Doc) => void;
};
export const Context = createContext<PlanState>(null!);
export const useStudio = () => useContext(Context);
export const entries = (d: Doc): [string, any][] => Object.entries(d || {});
export const list = (s: string) =>
  s
    .split(/[,،]/)
    .map((x) => x.trim())
    .filter(Boolean);
export const fmt = (v: any) =>
  typeof v === "string" ? v : JSON.stringify(v, null, 2);
export function config(doc: Doc) {
  const local = doc.studio || {},
    base = local.template?.settings || {};
  const section = (k: string) => ({ ...base[k], ...local[k] });
  return {
    questions: section("questions"),
    rules: section("rules"),
    signals: section("signals"),
    preferred: local.preferred ?? base.preferred ?? [],
    routing: {
      ...section("routing"),
      ...doc.routing,
      models: {
        ...base.routing?.models,
        ...local.routing?.models,
        ...doc.routing?.models,
      },
      assign: {
        ...base.routing?.assign,
        ...local.routing?.assign,
        ...doc.routing?.assign,
      },
    },
  };
}
const fragment = location.hash.slice(1);
if (fragment) {
  if (fragment !== sessionStorage.getItem("studio")) {
    sessionStorage.removeItem("workspace");
    sessionStorage.removeItem("interview");
  }
  sessionStorage.setItem("studio", fragment);
  history.replaceState(null, "", "/");
}
// A document is bound to a single workspace. Old callbacks cannot target the
// next project, even while the browser is navigating to it.
let workspace = sessionStorage.getItem("workspace") || "";
const requests = new AbortController();
export function bindWorkspace(id: string) {
  workspace = id;
  sessionStorage.setItem("workspace", id);
}
export function switchWorkspace(result: Doc) {
  sessionStorage.setItem("workspace", result.workspace);
  sessionStorage.setItem(
    "interview",
    result.existing ? "existing" : result.interview ? "new" : "",
  );
  requests.abort();
  location.reload();
}
export function switching() {
  return requests.signal.aborted;
}
export async function api(action: string, data: Doc = {}) {
  const r = await fetch("/api", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Studio": sessionStorage.getItem("studio") || "",
    },
    signal: requests.signal,
    body: JSON.stringify({
      ...data,
      action,
      workspace: workspace || undefined,
    }),
  });
  const body = await r.json();
  requests.signal.throwIfAborted();
  if (!r.ok) throw Object.assign(new Error(body.error), { status: r.status });
  return body;
}
export function Field({
  label,
  value,
  on,
  options,
  multi = false,
  hint,
  type = "text",
  ltr = false,
}: {
  label: string;
  value: any;
  on: (x: string) => void;
  options?: any[];
  multi?: boolean;
  hint?: string;
  type?: string;
  ltr?: boolean;
}) {
  const props = {
    "aria-label": label,
    value: value ?? "",
    dir: ltr ? "ltr" : "auto",
    placeholder: hint,
    onChange: (
      e: React.ChangeEvent<
        HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement
      >,
    ) => on(e.target.value),
  };
  return (
    <label className="field">
      <span>{label}</span>
      {options ? (
        <select {...props}>
          <option value="">—</option>
          {options.map((x) =>
            Array.isArray(x) ? (
              <option key={x[0]} value={x[0]}>
                {x[1]}
              </option>
            ) : (
              <option key={x}>{x}</option>
            ),
          )}
        </select>
      ) : multi ? (
        <textarea {...props} />
      ) : (
        <input {...props} type={type} />
      )}
    </label>
  );
}
export function JsonField({
  value,
  label,
  on,
}: {
  value: any;
  label: string;
  on: (v: any) => void;
}) {
  const initial = JSON.stringify(value, null, 2) || "";
  const [s, set] = useState(initial),
    [error, warn] = useState("");
  useEffect(() => {
    set(initial);
    warn("");
  }, [initial]);
  return (
    <label className="field">
      <span>{label}</span>
      <textarea
        aria-label={label}
        dir="ltr"
        value={s}
        onChange={(e) => {
          const v = e.target.value;
          set(v);
          try {
            on(v ? JSON.parse(v) : undefined);
            warn("");
          } catch {
            warn("Invalid JSON");
          }
        }}
      />
      {error && <small className="err">{error}</small>}
    </label>
  );
}
export function Tags({
  label,
  value,
  on,
}: {
  label: string;
  value: string[];
  on: (v: string[]) => void;
}) {
  const { t } = useStudio();
  const [s, set] = useState(value.join(", "));
  useEffect(() => {
    if (JSON.stringify(list(s)) !== JSON.stringify(value))
      set(value.join(", "));
  }, [JSON.stringify(value)]);
  return (
    <Field
      ltr
      label={label}
      hint={t("افصل بفاصلة", "Comma separated")}
      value={s}
      on={(v) => {
        set(v);
        on(list(v));
      }}
    />
  );
}
export function Actions({
  up,
  down,
  remove,
}: {
  up?: () => void;
  down?: () => void;
  remove?: () => void;
}) {
  const { t } = useStudio();
  return (
    <div className="actions">
      {up && (
        <button title={t("لأعلى", "Up")} onClick={up}>
          <ChevronUp />
        </button>
      )}
      {down && (
        <button title={t("لأسفل", "Down")} onClick={down}>
          <ChevronDown />
        </button>
      )}
      {remove && (
        <button
          className="danger"
          title={t("إزالة", "Remove")}
          onClick={remove}
        >
          <Trash2 />
        </button>
      )}
    </div>
  );
}
export function differences(a: Doc, b: Doc, prefix = ""): any[] {
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((k) => {
    const x = a[k],
      y = b[k],
      path = prefix + k;
    if (JSON.stringify(x) === JSON.stringify(y)) return [];
    if ([x, y].every((v) => v && typeof v === "object" && !Array.isArray(v)))
      return differences(x, y, path + ".");
    return [{ path, x, y }];
  });
}
export function Diff({ a, b }: { a: Doc; b: Doc }) {
  const { t } = useStudio(),
    rows = differences(a, b);
  return (
    <div>
      {rows.length === 0 && <p>{t("ما في فروقات", "No changes")}</p>}
      {rows.map(({ path, x, y }) => (
        <div key={path} className="diff">
          <code>{path}</code>
          <div className="grid">
            <pre>{fmt(x) ?? "—"}</pre>
            <pre>{fmt(y) ?? "—"}</pre>
          </div>
        </div>
      ))}
    </div>
  );
}
export function move<T>(items: T[], i: number, j: number) {
  const arr = [...items];
  arr.splice(j, 0, ...arr.splice(i, 1));
  return arr;
}
export function set(obj: Doc, k: string, v: any) {
  if (v === undefined || v === "" || v === null) delete obj[k];
  else obj[k] = v;
}
export function answer(key: string, v: any, d: Doc) {
  set(d, key, v);
  if (d.deferred) d.deferred = d.deferred.filter((x: string) => x !== key);
}
