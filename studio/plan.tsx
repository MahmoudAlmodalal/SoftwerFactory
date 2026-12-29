import { useEffect, useRef, useState } from "react";
import { Plus, Save, CheckCircle2, ArrowRightLeft } from "lucide-react";
import {
  Actions,
  Field,
  Tags,
  JsonField,
  config,
  entries,
  move,
  answer,
  set,
  useStudio,
  Doc,
  Diff,
  api,
} from "./shared";
import { ModelField, RefreshModels, modelList } from "./models";

export function Team() {
  const { doc, meta, t, edit, plan } = useStudio();
  const team = plan.phase2.team,
    prefs = config(doc).routing;
  const allowed: string[] = prefs.allowed ?? meta.hosts;
  const hosts = Array.from(new Set<string>([...allowed, ...meta.hosts]));
  const update = (k: string, v: any) =>
    edit((d) => {
      d.studio ??= {};
      set((d.routing ??= {}), k, v);
    });
  const models = prefs.models;
  const inherited = config({ studio: doc.studio }).routing.models;
  // Older servers reject inactive_models. Keep those choices in the open panel.
  const legacyModels = useRef<Record<string, string>>({});
  function exclusion(h: string) {
    if (!allowed.includes(h)) return t("معطّل", "Disabled");
    if (!team.detected.includes(h))
      return t("لم يتم العثور على الأداة", "Tool not detected");
    if (prefs.unavailable?.includes(h))
      return t("غير متاح حسب الإعدادات", "Unavailable in settings");
    const catalog = modelList(meta, h);
    if (catalog?.required && !models[h])
      return t("اختر موديلًا", "Select a model");
    if (catalog && models[h] && !catalog.models.includes(models[h])) {
      return t("الموديل غير موجود في القائمة", "Model missing from catalog");
    }
    if (!team.ranked.includes(h))
      return t("خارج ترتيب المعاينة", "Outside preview ranking");
    return "";
  }
  const reasons = Object.fromEntries(hosts.map((h) => [h, exclusion(h)]));
  const eligible = hosts.filter((h) => !reasons[h]);
  function select(h: string) {
    const enabled = allowed.includes(h);
    if (enabled && !meta.modelCatalog)
      legacyModels.current[h] = doc.routing?.models?.[h] || "";
    const previous = meta.modelCatalog
      ? doc.routing?.inactive_models?.[h]
      : legacyModels.current[h];
    edit((d) => {
      d.studio ??= {};
      d.routing ??= {};
      d.routing.allowed = enabled
        ? allowed.filter((x) => x !== h)
        : allowed.concat(h);
      if (enabled && d.routing.models?.[h]) {
        if (meta.modelCatalog)
          (d.routing.inactive_models ??= {})[h] = d.routing.models[h];
        delete d.routing.models?.[h];
      } else if (!enabled && previous) {
        (d.routing.models ??= {})[h] = previous;
        delete d.routing.inactive_models?.[h];
      }
    });
  }
  return (
    <>
      <section>
        <h3>{t("ترتيب الوكلاء والموديلات", "Agent order and models")}</h3>
        <RefreshModels />
        {hosts.map((h, i) => (
          <div className="line row agent-choice" key={h}>
            <label className="check grow">
              <input
                type="checkbox"
                checked={allowed.includes(h)}
                onChange={() => select(h)}
              />
              <b>{h}</b>
            </label>
            <small>
              {!allowed.includes(h)
                ? reasons[h]
                : reasons[h]
                  ? t("مستبعد من التوزيع · ", "Excluded · ") + reasons[h]
                  : t("متاح لتوزيع الأدوار", "Eligible for assignment")}
            </small>
            {allowed.includes(h) && (
              <>
                {modelList(meta, h) && (
                  <ModelField
                    showHost
                    host={h}
                    value={doc.routing?.models?.[h]}
                    inherited={inherited[h]}
                    on={(v) =>
                      update("models", {
                        ...doc.routing?.models,
                        [h]: v || undefined,
                      })
                    }
                  />
                )}
                <Actions
                  up={
                    i
                      ? () => update("allowed", move(allowed, i, i - 1))
                      : undefined
                  }
                  down={
                    i < allowed.length - 1
                      ? () => update("allowed", move(allowed, i, i + 1))
                      : undefined
                  }
                />
              </>
            )}
          </div>
        ))}
        <p>
          {t(
            "التوزيع للتخطيط فقط. لم يتم التحقق من الاشتراك أو الاتصال أو إذن التشغيل.",
            "Assignments are for planning only. Subscription, connectivity and permission to run are unverified.",
          )}
        </p>
      </section>
      <section>
        <h3>{t("توزيع الأدوار", "Role assignments")}</h3>
        <div className="grid">
          {team.roles.map((r: Doc) => {
            const requested = prefs.assign?.[r.role];
            const label =
              r.role + " → " + (eligible.includes(r.tool) ? r.tool : "—");
            return (
              <label className="field" key={r.role}>
                <span>{label}</span>
                <select
                  aria-label={label}
                  value={requested || ""}
                  onChange={(e) =>
                    update("assign", {
                      ...doc.routing?.assign,
                      [r.role]: e.target.value || undefined,
                    })
                  }
                >
                  <option value="">{t("تلقائي", "Automatic")}</option>
                  {requested && !eligible.includes(requested) && (
                    <option value={requested} disabled>
                      {requested} · {t("غير متاح", "Unavailable")}
                    </option>
                  )}
                  {eligible.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </label>
            );
          })}
        </div>
        {plan.studio?.fallbacks.map((f: Doc) => (
          <p key={f.role}>
            {f.role} · {f.requested}{" "}
            {t("غير متاح. البديل المقترح", "unavailable. Suggested fallback")} ·{" "}
            {f.suggested || t("بلا بديل", "No fallback")}
          </p>
        ))}
      </section>
    </>
  );
}

export function Skills() {
  const { doc, meta, t, edit, plan } = useStudio(),
    [search, filter] = useState("");
  const preferred: string[] = config(doc).preferred;
  return (
    <section>
      <Field
        label={t("البحث بالمهارات", "Find a skill")}
        value={search}
        on={filter}
      />
      <p>
        {t(
          "حدّد المهارات المفضلة للترشيح. المهارات المطلوبة لكل ميزة تُحدّد في الخطة.",
          "Choose preferred skills here. Set required skills per feature in Plan.",
        )}
      </p>
      {meta.skills
        .filter((s: Doc) =>
          JSON.stringify(s).toLowerCase().includes(search.toLowerCase()),
        )
        .map((s: Doc) => {
          const match = plan.phase2.skills.matches.find(
            (m: Doc) => m.id === s.id,
          );
          return (
            <label className="line row" key={s.id}>
              <input
                type="checkbox"
                checked={preferred.includes(s.id)}
                onChange={() =>
                  edit((d) => {
                    d.studio ??= {};
                    d.studio.preferred = preferred.includes(s.id)
                      ? preferred.filter((x) => x !== s.id)
                      : preferred.concat(s.id);
                  })
                }
              />
              <span className="grow">
                <b>{s.id}</b>
                <small>
                  {s.responsibility} · {s.role}
                </small>
              </span>
              <span className={match ? "pill" : ""}>
                {match?.status || s.status}
              </span>
            </label>
          );
        })}
    </section>
  );
}

export function Features() {
  const { doc, t, edit, plan } = useStudio(),
    board = plan.phase2.backlog;
  const raw = doc.features || [],
    generated: string[] = plan.studio?.generated || [];
  const items: Doc[] = (Array.isArray(raw) ? raw : [raw]).map((item) =>
    typeof item === "string" ? { title: item } : item,
  );
  const update = (a: Doc[]) => edit((d) => (d.features = a));
  function override(f: Doc) {
    const clean = {
      id: f.id,
      title: f.title,
      acceptance: f.acceptance,
      depends: f.depends,
      allowed_paths: f.allowed_paths,
      skills: f.skills,
      epic: f.epic,
    };
    const initial = items.length
      ? items
      : doc.goal && generated.includes(f.id)
        ? [{ title: doc.goal }]
        : [];
    update([...initial, clean]);
  }
  return (
    <>
      <section>
        <div className="line">
          <h3 className="grow">{t("ميزات المشروع", "Features")}</h3>
          <button
            className="primary"
            onClick={() =>
              update([
                ...items,
                {
                  id: "F-" + crypto.randomUUID().slice(0, 8),
                  title: t("ميزة جديدة", "New feature"),
                },
              ])
            }
          >
            <Plus />
            {t("ميزة", "Feature")}
          </button>
        </div>
        {items.map((f, i) => {
          const patch = (x: Doc) =>
            update(items.map((old, j) => (j === i ? { ...old, ...x } : old)));
          return (
            <div key={i} className="row">
              <div className="line">
                <b className="grow">{f.title}</b>
                <Actions
                  up={i ? () => update(move(items, i, i - 1)) : undefined}
                  down={
                    i < items.length - 1
                      ? () => update(move(items, i, i + 1))
                      : undefined
                  }
                  remove={() => update(items.filter((_, j) => j !== i))}
                />
              </div>
              <div className="grid">
                {entries({
                  id: "ID",
                  title: t("العنوان", "Title"),
                  epic: t("المجموعة", "Epic"),
                  acceptance: t("شرط القبول", "Acceptance"),
                }).map(([k, v]) => (
                  <Field
                    key={k}
                    label={v}
                    value={f[k]}
                    on={(s) => patch({ [k]: s || undefined })}
                  />
                ))}
                {entries({
                  depends: t("معرّفات الاعتماديات", "Dependency IDs"),
                  skills: t("المهارات المطلوبة", "Required skill IDs"),
                  allowed_paths: t("الملفات المسموحة", "Allowed paths"),
                }).map(([k, v]) => (
                  <Tags
                    key={k}
                    label={v}
                    value={f[k] || []}
                    on={(s) => patch({ [k]: s })}
                  />
                ))}
              </div>
            </div>
          );
        })}
        {!items.length && (
          <p>
            {t(
              "يُستخدم هدف المشروع كميزة أولى عند عدم تحديد ميزات يدوية.",
              "The project goal is used when no manual features are set.",
            )}
          </p>
        )}
        {board.features
          .filter((f: Doc) => generated.includes(f.id) || !items.length)
          .map((f: Doc) => (
            <div className="line row" key={f.id}>
              <span className="grow">
                {f.title}
                <small>{f.id}</small>
              </span>
              <button onClick={() => override(f)}>
                {t("تخصيص والاحتفاظ", "Customize and keep")}
              </button>
              {generated.includes(f.id) && (
                <button
                  onClick={() =>
                    edit((d) => {
                      d.studio ??= {};
                      (d.studio.exclude ??= []).push(f.id);
                    })
                  }
                >
                  {t("استبعاد", "Exclude")}
                </button>
              )}
            </div>
          ))}
        {doc.studio?.exclude?.map((x: string) => (
          <button
            key={x}
            onClick={() =>
              edit(
                (d) =>
                  (d.studio.exclude = d.studio.exclude.filter(
                    (v: string) => v !== x,
                  )),
              )
            }
          >
            {t("استرجاع", "Restore")} {x}
          </button>
        ))}
      </section>
      <section>
        <h3>{t("ترتيب التنفيذ المقترح", "Proposed delivery order")}</h3>
        {board.features.map((f: Doc) => (
          <div key={f.id} className="row">
            <b>
              <span className="pill">{f.wave}</span> {f.title}
            </b>
            {board.tasks
              .filter((a: Doc) => a.feature === f.id)
              .map((a: Doc) => (
                <div className="line" key={a.id}>
                  <span className="grow">
                    {a.role} · {a.tool || "—"}
                  </span>
                  <small>{a.blockers.join(", ") || a.status}</small>
                </div>
              ))}
          </div>
        ))}
      </section>
    </>
  );
}

export function Architecture() {
  const { doc, t, edit, meta, plan } = useStudio();
  const selected: string[] = Array.isArray(doc.diagrams)
    ? doc.diagrams
    : doc.diagrams === "all"
      ? Object.keys(meta.views)
      : doc.diagrams === "recommended"
        ? plan.diagrams.recommended
        : (doc.diagrams || "")
            .split(/[,،]/)
            .map((s: string) => s.trim())
            .filter((k: string) => Object.hasOwn(meta.views, k));
  const fields = [...new Set<string>(selected.map((k) => meta.views[k][3]))];
  const change = (k: string, v: any) => edit((d) => answer(k, v, d));
  return (
    <>
      <section>
        <div className="line">
          {["recommended", "all", "none"].map((k, i) => (
            <button
              key={k}
              className={doc.diagrams === k ? "primary" : ""}
              onClick={() => change("diagrams", k)}
            >
              {
                [
                  t("المقترحة", "Recommended"),
                  t("الكل", "All"),
                  t("بدون مخططات", "None"),
                ][i]
              }
            </button>
          ))}
        </div>
        <div className="grid">
          {entries(meta.views).map(([k, v]) => (
            <label className="row check" key={k}>
              <input
                type="checkbox"
                checked={selected.includes(k)}
                onChange={() =>
                  change(
                    "diagrams",
                    (selected.includes(k)
                      ? selected.filter((x) => x !== k)
                      : selected.concat(k)
                    ).join(",") || "none",
                  )
                }
              />
              {t(v[0], v[1])}
              {plan.diagrams.recommended.includes(k) && " ✦"}
            </label>
          ))}
        </div>
      </section>
      {fields.length > 0 && (
        <section>
          <h3>{t("بيانات المخططات", "Diagram inputs")}</h3>
          {fields.map((k) =>
            [
              "messages",
              "actions",
              "links",
              "flows",
              "relations",
              "hosts",
            ].includes(k) || Array.isArray(doc[k]) ? (
              <JsonField
                key={k}
                value={doc[k]}
                label={
                  k +
                  (k === "relations"
                    ? ' · [["A","||--o{","B","owns"]]'
                    : ' · [["A","action","B"]]')
                }
                on={(v) => change(k, v)}
              />
            ) : (
              <Field
                key={k}
                label={k}
                value={doc[k]}
                hint={t("افصل بفاصلة", "Comma separated")}
                on={(v) => change(k, v)}
              />
            ),
          )}
          {entries(plan.diagrams.missing).map(([k, v]) => (
            <p key={k} className="err">
              {k} · {v}
            </p>
          ))}
          {entries(plan.diagrams.sources).map(([k, source]) => (
            <details key={k} className="row">
              <summary>
                {t(meta.views[k][0], meta.views[k][1])} · Mermaid
              </summary>
              <pre dir="ltr">{source}</pre>
              <div className="grid">
                {entries({
                  risk: t("المخاطر", "Risk"),
                  improve: t("التحسين المقترح", "Improvement"),
                }).map(([field, label]) => (
                  <Field
                    key={field}
                    label={label}
                    value={doc.reviews?.[k]?.[field]}
                    on={(v) =>
                      edit((d) => {
                        d.reviews ??= {};
                        set((d.reviews[k] ??= {}), field, v);
                      })
                    }
                  />
                ))}
              </div>
            </details>
          ))}
        </section>
      )}
    </>
  );
}

export function Budget() {
  const { doc, t, edit, plan } = useStudio(),
    board = plan.phase2.backlog;
  return (
    <section>
      <Field
        label={t("سقف التوكنز للخطة كاملة", "Total token ceiling")}
        value={config(doc).routing.tokens}
        type="number"
        on={(v) =>
          edit((d) =>
            set((d.routing ??= {}), "tokens", v ? Number(v) : undefined),
          )
        }
      />
      <p>
        {t(
          "يشمل السقف احتياطي إصلاح يعادل ٢٠٪ من حصة التنفيذ.",
          "The total includes a 20% repair reserve within each build task.",
        )}
      </p>
      {entries(board.budget).map(([k, v]) => (
        <div className="row line" key={k}>
          <b className="grow">{k}</b>
          <progress max={plan.phase2.team.token_limit || 1} value={v} />
          <code>{v}</code>
        </div>
      ))}
      {board.tasks.map((x: Doc) => (
        <div className="row line" key={x.id}>
          <b className="grow">{x.id}</b>
          <code>{x.token_ceiling ?? "—"}</code>
        </div>
      ))}
    </section>
  );
}

export function Library({ history = false }: { history?: boolean }) {
  const { doc, state, t, replace, send } = useStudio();
  const [name, rename] = useState(""),
    [candidate, compare] = useState<Doc>(),
    [error, warn] = useState("");
  const ref = doc.studio?.template;
  useEffect(() => compare(undefined), [doc]);
  async function review(x: Doc) {
    try {
      if (history) compare(await api("snapshot", x));
      else
        compare({
          ...doc,
          studio: { ...doc.studio, template: await api("template", x) },
        });
      warn("");
    } catch (e: any) {
      warn(e.message);
    }
  }
  return (
    <>
      {!history && (
        <section>
          <div className="line">
            <Field
              label={t("اسم القالب بالإنجليزية", "Template ID")}
              value={name}
              hint="my-project"
              on={rename}
            />
            <button
              className="primary"
              disabled={!name}
              onClick={() => send("publish", { name })}
            >
              <Save />
              {t("حفظ إصدار جديد", "Publish version")}
            </button>
          </div>
          <p>
            {t(
              "يشمل القالب الأسئلة والقواعد وتفضيلات الفريق والمهارات، وتبقى إجابات المشروع خاصة فيه.",
              "Templates include questions, rules and team and skill preferences. Project answers stay local.",
            )}
          </p>
          {ref && (
            <button
              onClick={() =>
                compare({
                  ...doc,
                  studio: { ...doc.studio, template: undefined },
                })
              }
            >
              {t("فصل القالب", "Detach template")} · {ref.name}
            </button>
          )}
        </section>
      )}
      <section>
        <h3>
          {history
            ? t("النسخ السابقة", "Previous versions")
            : t("مكتبة القوالب", "Template library")}
        </h3>
        {history && !state.history.length && (
          <p>
            {t(
              "تظهر النسخة السابقة هنا بعد حفظ التعديلات.",
              "Save a change to keep the previous version here.",
            )}
          </p>
        )}
        {(history
          ? state.history.map((id: string) => ({ id }))
          : state.templates
        ).map((x: Doc) => (
          <div className="line row" key={x.id || x.name + x.version}>
            <b className="grow">
              {history
                ? new Date(Number(x.id) / 1e6).toLocaleString()
                : x.name + " · v" + x.version}
            </b>
            {!history && x.name === ref?.name && x.version === ref?.version && (
              <CheckCircle2 />
            )}
            <button onClick={() => review(x)}>
              <ArrowRightLeft />
              {t("مقارنة", "Compare")}
            </button>
          </div>
        ))}
        {error && <p className="err">{error}</p>}
      </section>
      {candidate && (
        <section>
          <h3>{t("الحالي ← المقترح", "Current → proposed")}</h3>
          <Diff a={doc} b={candidate} />
          <button
            className="primary"
            onClick={() => {
              replace(candidate);
              compare(undefined);
            }}
          >
            {t("تطبيق على المسودة", "Apply to draft")}
          </button>
        </section>
      )}
    </>
  );
}
