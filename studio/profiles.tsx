import { useEffect, useState } from "react";
import { Save, Pin, Plus, History, Download, Upload } from "lucide-react";
import {
  api,
  Doc,
  Field,
  JsonField,
  Tags,
  Diff,
  entries,
  fmt,
  set,
  useStudio,
} from "./shared";
import { PermissionFields } from "./permissions";
import { ModelField, RefreshModels } from "./models";

function AgentFields({
  value,
  pinned,
  change,
  prompts,
}: {
  value: Doc;
  pinned?: Doc;
  change: (value: Doc) => void;
  prompts: string[];
}) {
  const { t, meta } = useStudio();
  const host = value.host ?? pinned?.host;
  const model =
    value.model ?? (host === pinned?.host ? pinned?.model : undefined);
  const update = (k: string, v: any) => {
    const next = { ...value };
    if (k === "host") delete next.model;
    set(next, k, v);
    change(next);
  };
  return (
    <>
      <div className="grid">
        <Field
          label={t("الدور", "Role")}
          value={value.role}
          on={(v) => update("role", v)}
        />
        <Field
          label={t("الأداة", "Host")}
          value={host}
          options={meta.modelHosts}
          on={(v) => update("host", v)}
        />
        {host && (
          <ModelField
            host={host}
            value={model}
            on={(v) => update("model", v)}
          />
        )}
        <Field
          label={t("ميزانية الرموز", "Token budget")}
          type="number"
          value={value.tokens}
          on={(v) => update("tokens", v === "" ? undefined : Number(v))}
        />
        <Tags
          label={t("المسارات", "Paths")}
          value={value.paths ?? []}
          on={(v) => update("paths", v)}
        />
        <Tags
          label={t("معرّفات المهارات", "Skill IDs")}
          value={value.skills ?? []}
          on={(v) => update("skills", v)}
        />
        <Tags
          label={t("معرّفات البدلاء بالترتيب", "Fallback agent IDs in order")}
          value={value.fallback ?? []}
          on={(v) => update("fallback", v)}
        />
        <Field
          label={t("قالب التعليمات", "Prompt template")}
          options={prompts}
          value={value.promptId}
          on={(v) =>
            change({ ...value, promptId: v || undefined, prompt: undefined })
          }
        />
      </div>
      {value.promptId ? (
        <JsonField
          label={t("قيم المتغيرات", "Variable values")}
          value={value.variables ?? {}}
          on={(v) => update("variables", v)}
        />
      ) : (
        <Field
          multi
          label={t("التعليمات", "Prompt")}
          value={value.prompt}
          on={(v) => update("prompt", v)}
        />
      )}
      <details className="body">
        <summary>{t("أذونات التنفيذ", "Execution permissions")}</summary>
        <PermissionFields
          value={value.permissions}
          onChange={(v) => update("permissions", v)}
        />
      </details>
    </>
  );
}

export function Profiles() {
  const { doc, t, edit } = useStudio();
  const config = doc.studio ?? {};
  const labels: Doc = {
    agents: t("الوكلاء", "Agents"),
    prompts: t("التعليمات", "Prompts"),
    teams: t("الفرق", "Teams"),
    elements: t("العناصر", "Elements"),
  };
  const [kind, select] = useState("agents");
  const [items, index] = useState<Doc[]>([]);
  const [value, change] = useState<Doc>({});
  const [current, open] = useState<Doc>();
  const [compare, against] = useState<Doc>();
  const [preview, review] = useState<Doc>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const [message, report] = useState("");
  const [bundle, write] = useState("");
  const ids = (section: string) => [
    ...new Set<string>(
      items.filter((i) => i.kind === section).map((i) => i.id),
    ),
  ];
  const versions = items.filter((i) => i.kind === kind && i.id === current?.id);
  const refresh = async () => index((await api("profile.list")).items);
  async function run(work: () => Promise<void>) {
    wait(true);
    warn("");
    report("");
    try {
      await work();
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    void run(refresh);
  }, []);
  function load(item?: Doc) {
    open(item);
    change(item?.value ?? {});
    against(undefined);
    review(undefined);
    warn("");
    report("");
  }
  async function save(action: string, payload: Doc) {
    const item = await api("profile." + action, payload);
    load(item);
    report(
      t("حُفظ في المكتبة", "Saved in library") +
        " · " +
        item.id +
        " v" +
        item.version,
    );
    await refresh();
  }
  const ref = { kind, id: current?.id, version: current?.version };
  const prompts = ids("prompts");
  const local = config[kind] ?? {};
  const before: Doc = {};
  for (const [section, rows] of entries(preview ?? {})) {
    before[section] = {};
    for (const key of Object.keys(rows))
      if (config[section]?.[key]) before[section][key] = config[section][key];
  }
  const modified =
    JSON.stringify(value) !== JSON.stringify(current?.value ?? {});
  return (
    <>
      <section>
        <div className="line">
          {entries(labels).map(([key, label]) => (
            <button
              key={key}
              className={kind === key ? "primary" : ""}
              aria-pressed={kind === key}
              disabled={busy}
              onClick={() => {
                select(key);
                load();
                write("");
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <p>
          {t(
            "المكتبة مشتركة بين مشاريعك. احفظ تعريفات عامة دون أسرار أو بيانات عملاء. ثبّت نسخة لاستخدامها في المشروع.",
            "The library is shared across projects. Keep secrets and client data out of reusable definitions. Pin a version to use it here.",
          )}
        </p>
        <div className="line">
          <Field
            label={t("المكتبة", "Library")}
            value={current?.id}
            options={ids(kind).map((id) => [
              id,
              id +
                " · " +
                items.find((i) => i.kind === kind && i.id === id)?.title,
            ])}
            on={(id) =>
              run(async () =>
                load(id ? await api("profile.get", { kind, id }) : undefined),
              )
            }
          />
          {current && (
            <Field
              label={t("الإصدار", "Version")}
              value={current.version}
              options={versions.map((v) => [v.version, "v" + v.version])}
              on={(v) =>
                v &&
                run(async () =>
                  load(
                    await api("profile.get", { ...ref, version: Number(v) }),
                  ),
                )
              }
            />
          )}
          <button disabled={busy} onClick={() => load()}>
            <Plus />
            {t("جديد", "New")}
          </button>
        </div>
        {error && (
          <p role="alert" className="err">
            {error}
          </p>
        )}
        {message && (
          <p role="status" className="note">
            {message}
          </p>
        )}
      </section>
      <section>
        <h3>
          {labels[kind]}{" "}
          {current && (
            <small>
              <bdi>
                {current.id} · v{current.version}
              </bdi>
            </small>
          )}
        </h3>
        <div className="grid">
          <Field
            label={t("المعرّف", "Profile ID")}
            value={value.id}
            ltr
            on={(id) => change({ ...value, id })}
          />
          <Field
            label={t("الاسم", "Title")}
            value={value.title}
            on={(title) => change({ ...value, title })}
          />
        </div>
        <div className="body">
          {kind === "agents" && (
            <>
              <RefreshModels />
              <AgentFields value={value} change={change} prompts={prompts} />
            </>
          )}
          {kind === "prompts" && (
            <Field
              label={t(
                "التعليمات مع متغيرات مثل {{name}}",
                "Prompt with variables like {{name}}",
              )}
              multi
              value={value.prompt}
              on={(prompt) => change({ ...value, prompt })}
            />
          )}
          {kind === "teams" && (
            <>
              <Tags
                label={t("معرّفات الوكلاء", "Agent IDs")}
                value={value.agents ?? []}
                on={(agents) => change({ ...value, agents })}
              />
              <div className="line">
                {ids("agents").map((id) => (
                  <button
                    key={id}
                    disabled={value.agents?.includes(id)}
                    onClick={() =>
                      change({
                        ...value,
                        agents: [...(value.agents ?? []), id],
                      })
                    }
                  >
                    <Plus />
                    {id}
                  </button>
                ))}
              </div>
            </>
          )}
          {kind === "elements" && (
            <>
              <Field
                label={t("نسخ من مرحلة", "Copy from stage")}
                options={(config.workflow?.nodes ?? []).map((n: Doc) => n.id)}
                value=""
                on={(id) => {
                  const n = config.workflow.nodes.find((n: Doc) => n.id === id);
                  if (n) change({ ...n, title: n.title || n.id });
                }}
              />
              <JsonField
                label={t("تعريف العنصر", "Element definition")}
                value={value}
                on={(v) => change(v ?? {})}
              />
            </>
          )}
        </div>
        <div className="line body">
          <button
            className="primary"
            disabled={busy || !value.id || !value.title}
            onClick={() => run(() => save("save", { kind, value }))}
          >
            <Save />
            {t("حفظ إصدار", "Save version")}
          </button>
          {current && (
            <>
              <button
                disabled={busy || modified}
                onClick={() =>
                  run(async () =>
                    review((await api("profile.pin", ref)).profiles),
                  )
                }
              >
                <Pin />
                {t("معاينة التثبيت", "Preview pin")}
              </button>
              <button
                disabled={
                  busy || modified || current.version === versions[0]?.version
                }
                onClick={() => run(() => save("restore", ref))}
              >
                <History />
                {t("استعادة كإصدار جديد", "Restore as new version")}
              </button>
              <button
                disabled={busy || modified}
                onClick={() =>
                  run(async () => write(fmt(await api("profile.export", ref))))
                }
              >
                <Download />
                {t("تصدير", "Export")}
              </button>
            </>
          )}
        </div>
        {current && (
          <>
            <Field
              label={t("مقارنة بإصدار", "Compare with version")}
              options={versions.map((v) => [v.version, "v" + v.version])}
              value={compare?.version}
              on={(v) =>
                run(async () =>
                  against(
                    v
                      ? await api("profile.get", { ...ref, version: Number(v) })
                      : undefined,
                  ),
                )
              }
            />
            {(compare || modified) && (
              <Diff a={compare?.value ?? current.value} b={value} />
            )}
          </>
        )}
        {preview && !modified && (
          <>
            <p>
              {t(
                "ستُنسخ النسخة المحددة وأحدث إصدارات مراجعها إلى مسودة المشروع.",
                "Copy this version and the latest versions of its dependencies to the project draft.",
              )}
            </p>
            <Diff a={before} b={preview} />
            <button
              className="primary"
              onClick={() => {
                edit((d) => {
                  d.studio ??= {};
                  for (const [key, rows] of entries(preview))
                    d.studio[key] = { ...d.studio[key], ...rows };
                });
                review(undefined);
                report(t("ثُبّت في المسودة", "Pinned to draft"));
              }}
            >
              <Pin />
              {t("تثبيت في المشروع", "Pin to project")}
            </button>
          </>
        )}
      </section>
      <section>
        <h3>{t("المثبّت في المشروع", "Pinned in project")}</h3>
        {!Object.keys(local).length && (
          <p>{t("لا توجد نسخ مثبّتة", "No pinned versions")}</p>
        )}
        {entries(local).map(([id, item]) => (
          <details key={id} className="row">
            <summary>
              <bdi>
                {item.title} · {id} · v{item.version ?? "—"}
              </bdi>
            </summary>
            <pre>{fmt(item)}</pre>
            {kind === "agents" && (
              <>
                <h3>{t("تعديلات هذا المشروع", "Project overrides")}</h3>
                <p>
                  {t(
                    "تسود إعدادات المرحلة وتُطبّق الأذونات الأشد تقييداً.",
                    "Stage settings take precedence. The strictest permissions apply.",
                  )}
                </p>
                <AgentFields
                  pinned={item}
                  prompts={Object.keys(config.prompts ?? {})}
                  value={config.agentOverrides?.[id] ?? {}}
                  change={(next) =>
                    edit((d) => {
                      (d.studio.agentOverrides ??= {})[id] = next;
                    })
                  }
                />
                {config.agentOverrides?.[id] && (
                  <button
                    onClick={() =>
                      edit((d) => {
                        delete d.studio.agentOverrides[id];
                      })
                    }
                  >
                    {t(
                      "العودة إلى إعدادات النسخة المثبّتة",
                      "Reset project overrides",
                    )}
                  </button>
                )}
              </>
            )}
            <button
              className="danger"
              onClick={() =>
                edit((d) => {
                  delete d.studio[kind][id];
                  if (kind === "agents") delete d.studio.agentOverrides?.[id];
                })
              }
            >
              {t("إلغاء التثبيت", "Unpin")}
            </button>
          </details>
        ))}
      </section>
      <section>
        <Field
          multi
          label={t("استيراد وتصدير JSON", "Import and export JSON")}
          value={bundle}
          on={write}
          ltr
        />
        <button
          disabled={busy || !bundle}
          onClick={() =>
            run(async () => {
              const parsed = JSON.parse(bundle);
              await save("import", { bundle: parsed });
              select(parsed.kind);
            })
          }
        >
          <Upload />
          {t("استيراد كإصدار جديد", "Import as new version")}
        </button>
      </section>
    </>
  );
}
