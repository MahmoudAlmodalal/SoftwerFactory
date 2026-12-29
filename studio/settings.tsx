import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  ReactNode,
} from "react";
import {
  FolderOpen,
  FolderPlus,
  Search,
  Star,
  FolderInput,
  X,
  Settings,
  ChevronDown,
  Monitor,
  Sun,
  Moon,
  Bot,
  Plug,
  KeyRound,
  Coins,
  Layers3,
  ArrowUpRight,
  Check,
  Globe2,
} from "lucide-react";
import {
  api,
  bindWorkspace,
  switchWorkspace,
  Doc,
  Lang,
  useStudio,
  Field,
} from "./shared";
import { ModelField, RefreshModels } from "./models";

type Registry = {
  data: Doc;
  t: Lang;
  update: (action: string, payload?: Doc) => Promise<void>;
  save: (patch: Doc) => Promise<void>;
  error: string;
};
const RegistryContext = createContext<Registry>(null!);
export const useRegistry = () => useContext(RegistryContext);

export function Studio({ children }: { children: ReactNode }) {
  const [data, setData] = useState<Doc>();
  const [connected, connect] = useState(false);
  const [error, report] = useState("");
  const queue = useRef(Promise.resolve());
  const settings = data?.settings;
  const en = settings?.language === "en";
  const t: Lang = (ar, english) => (en ? english : ar);
  useEffect(() => {
    api("projects.list")
      .then((result) => {
        const key = sessionStorage.getItem("workspace") || result.initial;
        if (key) bindWorkspace(key);
        connect(!!key);
        setData(result);
      })
      .catch((e) =>
        report(
          e.status === 400
            ? "أعد تشغيل خادم Studio مرة واحدة لتفعيل إدارة المشاريع. Restart Studio once to enable project management."
            : e.message,
        ),
      );
  }, []);
  useEffect(() => {
    if (!settings) return;
    const el = document.documentElement;
    el.dir = en ? "ltr" : "rtl";
    el.lang = en ? "en" : "ar";
    const dark = matchMedia("(prefers-color-scheme: dark)");
    const sync = () =>
      (el.dataset.theme =
        settings.theme === "system"
          ? dark.matches
            ? "dark"
            : "light"
          : settings.theme);
    sync();
    dark.addEventListener("change", sync);
    return () => dark.removeEventListener("change", sync);
  }, [en, settings?.theme]);
  function update(action: string, payload: Doc = {}) {
    // Preserve the order of rapid preference changes and list refreshes.
    const next = queue.current.then(async () => {
      const result = await api(action, payload);
      setData(result);
      report("");
    });
    queue.current = next.catch((e) => report(e.message));
    return next;
  }
  const save = (patch: Doc) => update("settings.save", { settings: patch });
  if (!data) return <div className="loading">{error || "AgentC Studio …"}</div>;
  return (
    <RegistryContext.Provider value={{ data, update, save, t, error }}>
      {connected ? (
        children
      ) : (
        <div className="welcome">
          <div className="line">
            <Layers3 /> <strong className="grow">AgentC Studio</strong>
            <button
              onClick={() =>
                save({ language: en ? "ar" : "en" }).catch(() => {})
              }
            >
              <Globe2 />
              {en ? "عربي" : "EN"}
            </button>
          </div>
          <h1>{t("اختر مشروعًا", "Choose a project")}</h1>
          {data.error && <p role="alert">{data.error}</p>}
          <Projects />
        </div>
      )}
    </RegistryContext.Provider>
  );
}

type Guard = {
  path?: string;
  changed?: boolean;
  saveDraft?: () => Promise<void>;
  busy?: boolean;
};
function Modal({
  children,
  cancel,
}: {
  children: ReactNode;
  cancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        cancel();
      }}
    >
      {children}
    </dialog>
  );
}
type Operation = { action: string; payload: Doc };
export function Projects({
  path,
  changed,
  saveDraft,
  busy,
  compact = false,
  manage,
}: Guard & { compact?: boolean; manage?: () => void }) {
  const { data, t, save, update, error } = useRegistry();
  const [search, query] = useState("");
  const [mode, form] = useState("");
  const [folder, choose] = useState("");
  const [name, rename] = useState("");
  const [failure, warn] = useState("");
  const [waiting, wait] = useState(false);
  const [pending, prompt] = useState<Operation>();
  const [opening, setOpening] = useState(false);
  const rows: Doc[] = data.projects.filter((r: Doc) =>
    (r.name + " " + r.path).toLowerCase().includes(search.trim().toLowerCase()),
  );
  const runLabels: Doc = {
    running: t("قيد التشغيل", "Running"),
    paused: t("متوقف مؤقتًا", "Paused"),
    waiting: t("بانتظار قرار", "Waiting"),
    unknown: t("غير معروف", "Unknown"),
    success: t("اكتمل", "Completed"),
    failure: t("فشل", "Failed"),
    stopped: t("متوقف", "Stopped"),
  };
  useEffect(() => {
    const refresh = () => update("projects.list").catch(() => {});
    refresh();
    const timer = setInterval(() => {
      if (!document.hidden) refresh();
    }, 10000);
    return () => clearInterval(timer);
  }, []);
  async function attempt(fn: () => Promise<void>) {
    wait(true);
    warn("");
    try {
      await fn();
    } catch (e: any) {
      const message = String(e.message);
      warn(
        message.includes("No such file or directory")
          ? t(
              "المجلد غير موجود. راجع المسار أو اختر مجلدًا آخر.",
              "Folder not found. Check the path or choose another folder.",
            )
          : message.includes("Folder already exists")
            ? t(
                "المجلد موجود. افتحه كمشروع قائم أو اختر اسمًا جديدًا.",
                "Folder already exists. Open it as an existing project or choose a different name.",
              )
            : message,
      );
    } finally {
      wait(false);
    }
  }
  function start(next: string) {
    form(next);
    warn("");
    choose("");
    rename("");
  }
  function browse() {
    attempt(async () => {
      try {
        const result = await api("projects.pick");
        if (result.path) choose(result.path);
      } catch {
        warn(
          t(
            "تعذّر فتح نافذة المجلدات. أدخل المسار يدويًا.",
            "Folder picker unavailable. Enter the path manually.",
          ),
        );
      }
    });
  }
  function open(op: Operation, decision?: "draft" | "discard") {
    if (changed && !decision) {
      prompt(op);
      return;
    }
    prompt(undefined);
    attempt(async () => {
      setOpening(true);
      try {
        if (decision === "draft") await saveDraft!();
        const result = await api(op.action, op.payload);
        switchWorkspace(result);
      } catch (err) {
        setOpening(false);
        throw err;
      }
    });
  }
  const blocked = !!busy || waiting;
  const create = mode === "create";
  const move = mode !== "" && !create && mode !== "open";
  const openLabel = t("فتح مشروع موجود", "Open existing project");
  const newLabel = t("إنشاء مشروع جديد", "Create new project");
  const cancel = t("إلغاء", "Cancel");
  const actions = (
    <div className="line project-actions">
      <button
        className="primary"
        disabled={blocked}
        onClick={() => {
          start("open");
          browse();
        }}
      >
        <FolderOpen />
        {openLabel}
      </button>
      <button disabled={blocked} onClick={() => start("create")}>
        <FolderPlus />
        {newLabel}
      </button>
    </div>
  );
  return (
    <div className={compact ? "project-popup" : "projects-panel"}>
      {opening && (
        <Modal cancel={() => {}}>
          <p role="status">{t("جاري فتح المشروع…", "Opening project…")}</p>
        </Modal>
      )}
      {compact ? (
        actions
      ) : (
        <div className="line">
          <h3 className="grow">{t("المشاريع", "Projects")}</h3>
          {actions}
        </div>
      )}
      {(failure || error) && !mode && !pending && (
        <p className="note err" role="alert">
          {failure || error}
        </p>
      )}
      {mode && (
        <Modal cancel={() => !blocked && start("")}>
          <h3>
            {create
              ? newLabel
              : move
                ? t("تحديث المسار", "Update path")
                : openLabel}
          </h3>
          {move && <p dir="ltr">{mode}</p>}
          <Field
            label={
              create
                ? t("المجلد الأب", "Parent folder")
                : t("مسار المجلد", "Folder path")
            }
            value={folder}
            on={choose}
            ltr
            hint="/home/…"
          />
          <button disabled={blocked} onClick={browse}>
            <FolderOpen />
            {t("اختيار مجلد", "Browse folders")}
          </button>
          {create && (
            <Field
              label={t("اسم المجلد الجديد", "New folder name")}
              value={name}
              on={rename}
            />
          )}
          {(failure || error) && (
            <p role="alert" className="note err">
              {failure || error}
            </p>
          )}
          <div className="line modal-actions">
            <button
              disabled={blocked || !folder.trim() || (create && !name.trim())}
              className="primary"
              onClick={() => {
                if (move)
                  attempt(async () => {
                    await update("projects.update", {
                      path: mode,
                      newPath: folder,
                    });
                    start("");
                  });
                else
                  open({
                    action: create ? "projects.create" : "projects.open",
                    payload: { path: folder, name: name.trim() },
                  });
              }}
            >
              {create
                ? t("إنشاء وفتح", "Create and open")
                : move
                  ? t("تحديث المسار", "Update path")
                  : t("فتح المشروع", "Open project")}
            </button>
            <button disabled={blocked} onClick={() => start("")}>
              {cancel}
            </button>
          </div>
        </Modal>
      )}
      {pending && (
        <Modal cancel={() => prompt(undefined)}>
          <h3>{t("عندك تعديلات غير محفوظة", "Unsaved changes")}</h3>
          <p>
            {t(
              "كيف بدك تتابع قبل تبديل المشروع؟ المسودة المحفوظة تظل بالمشروع الحالي.",
              "Choose how to continue. Saved drafts stay with the current project.",
            )}
          </p>
          <button className="primary" onClick={() => open(pending, "draft")}>
            {t("حفظ كمسودة والمتابعة", "Save draft and continue")}
          </button>
          <button onClick={() => open(pending, "discard")}>
            {t(
              "تجاهل التعديلات المحلية والمتابعة",
              "Discard local changes and continue",
            )}
          </button>
          <button onClick={() => prompt(undefined)}>{cancel}</button>
        </Modal>
      )}
      <label className="project-search">
        <Search />
        <input
          type="search"
          aria-label={t("بحث في المشاريع", "Search projects")}
          placeholder={t("بحث بالاسم أو المسار", "Search by name or path")}
          value={search}
          onChange={(e) => query(e.target.value)}
        />
      </label>
      <div className="recent-list">
        {rows.map((row) => {
          const current = path === row.path;
          const pin = row.pinned
            ? t("إلغاء التثبيت", "Unpin")
            : t("تثبيت", "Pin");
          return (
            <div className="registry-row" key={row.path}>
              <button
                className="project-link"
                aria-current={current ? "true" : undefined}
                disabled={blocked || current}
                onClick={() =>
                  open({ action: "projects.open", payload: { path: row.path } })
                }
              >
                <span className="folder-icon">
                  {current ? <Check /> : <FolderOpen />}
                </span>
                <span className="path-details">
                  <strong dir="auto">{row.name}</strong>
                  {row.run && (
                    <small className="run-label">{runLabels[row.run]}</small>
                  )}
                  <small dir="ltr" title={row.path}>
                    {row.path}
                  </small>
                  {!row.available && (
                    <small className="err">
                      {t("المجلد غير متاح", "Folder unavailable")} · {row.error}
                    </small>
                  )}
                </span>
              </button>
              <div className="line row-tools">
                <button
                  className="bare"
                  disabled={blocked}
                  aria-label={pin + " " + row.name}
                  title={pin}
                  onClick={() =>
                    attempt(() =>
                      update("projects.update", {
                        path: row.path,
                        pinned: !row.pinned,
                      }),
                    )
                  }
                >
                  <Star fill={row.pinned ? "currentColor" : "none"} />
                </button>
                {!compact && (
                  <>
                    <button
                      className="bare"
                      disabled={blocked}
                      title={t("تحديث المسار", "Update path")}
                      aria-label={
                        t("تحديث المسار", "Update path") + " " + row.name
                      }
                      onClick={() => start(row.path)}
                    >
                      <FolderInput />
                    </button>
                    <button
                      className="bare"
                      disabled={blocked}
                      title={t("إزالة من القائمة", "Remove from list")}
                      aria-label={
                        t("إزالة من القائمة", "Remove from list") +
                        " " +
                        row.name
                      }
                      onClick={() => {
                        if (
                          confirm(
                            t(
                              "إزالة من القائمة فقط؟ ستبقى ملفات المشروع على جهازك.",
                              "Remove from list? All files stay on disk.",
                            ),
                          )
                        )
                          attempt(() =>
                            update("projects.remove", { path: row.path }),
                          );
                      }}
                    >
                      <X />
                    </button>
                  </>
                )}
              </div>
            </div>
          );
        })}
        {!rows.length && (
          <p>
            {search
              ? t("ما في نتائج", "No matches")
              : t("افتح مجلدًا ليظهر هنا.", "Open a folder to see it here.")}
          </p>
        )}
      </div>
      {compact ? (
        <button className="bare" onClick={manage}>
          <Settings />
          {t("إدارة المشاريع", "Manage projects")}
        </button>
      ) : (
        <Field
          label={t("المشروع الافتراضي", "Default project")}
          value={data.settings.default}
          options={data.projects.map((row: Doc) => [row.path, row.path])}
          ltr
          on={(value) => attempt(() => save({ default: value }))}
        />
      )}
    </div>
  );
}

export function Switcher(props: Guard) {
  const { state, t, go } = useStudio();
  const [show, toggle] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function outside(e: Event) {
      if (!ref.current?.contains(e.target as Node)) toggle(false);
    }
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape" && !document.querySelector("dialog[open]"))
        toggle(false);
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, []);
  return (
    <div className="switcher" ref={ref}>
      <button
        className="project"
        title={state.path}
        aria-label={
          t("تبديل المشروع", "Switch project") + " · " + state.project
        }
        aria-expanded={show}
        disabled={props.busy}
        onClick={() => toggle(!show)}
      >
        <FolderOpen />
        <strong>{state.project}</strong>
        <ChevronDown />
      </button>
      {show && (
        <Projects
          {...props}
          compact
          manage={() => {
            toggle(false);
            go(20);
          }}
        />
      )}
    </div>
  );
}

function Appearance() {
  const {
    data: { settings },
    save,
    t,
    update,
  } = useRegistry();
  return (
    <section>
      <h3>{t("الإعدادات العامة", "General settings")}</h3>
      <div className="preferences">
        <div>
          <small>{t("لغة الواجهة", "Interface language")}</small>
          <div className="line">
            {["ar", "en"].map((code) => (
              <button
                key={code}
                aria-pressed={settings.language === code}
                onClick={() => save({ language: code }).catch(() => {})}
              >
                {code === "ar" ? "العربية" : "English"}
              </button>
            ))}
          </div>
        </div>
        <div>
          <small>{t("المظهر", "Appearance")}</small>
          <div className="line">
            {[Sun, Moon, Monitor].map((Icon, i) => {
              const theme = ["light", "dark", "system"][i];
              return (
                <button
                  key={theme}
                  aria-pressed={settings.theme === theme}
                  onClick={() => save({ theme }).catch(() => {})}
                >
                  <Icon />
                  {
                    [
                      t("فاتح", "Light"),
                      t("داكن", "Dark"),
                      t("النظام", "System"),
                    ][i]
                  }
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <button
        className="bare"
        onClick={() => {
          if (
            confirm(
              t(
                "استعادة التفضيلات الأصلية؟ سيبقى سجل المشاريع وملفاتها.",
                "Reset preferences? Project history and files will be kept.",
              ),
            )
          )
            update("settings.reset").catch(() => {});
        }}
      >
        {t("استعادة الإعدادات الافتراضية", "Reset preferences")}
      </button>
    </section>
  );
}

function Defaults() {
  const {
    data: { settings },
    save,
    t,
  } = useRegistry();
  const { meta, state, plan } = useStudio();
  const [routing, set] = useState<Doc>(settings.routing);
  const [template, select] = useState(JSON.stringify(settings.template));
  const [status, note] = useState("");
  const hosts: string[] = plan.phase2.team.detected;
  const savedDefaults = JSON.stringify([settings.routing, settings.template]);
  useEffect(() => {
    set(settings.routing);
    select(JSON.stringify(settings.template));
  }, [savedDefaults]);
  const change = (field: string, key: string, value: string) => {
    const part = { ...routing[field], [key]: value };
    if (!value) delete part[key];
    set({ ...routing, [field]: part });
    note("");
  };
  const assigned: string[] = Array.from(
    new Set<string>(Object.values(routing.assign || {})),
  );
  const roleLabel = (key: string) =>
    (
      ({
        Planner: t("المخطط", "Planner"),
        Developer: t("المطوّر", "Developer"),
        Reviewer: t("المراجع", "Reviewer"),
      }) as Record<string, string>
    )[key] || key;
  return (
    <section>
      <h3>
        {t("الإعدادات الافتراضية للمشاريع الجديدة", "New project defaults")}
      </h3>
      <p>
        {t(
          "تُطبّق عند إنشاء مجلد جديد فقط. الموديل مشترك بين المسؤوليات المسندة لنفس الوكيل.",
          "Applies only when creating a new folder. Roles assigned to the same agent share its model.",
        )}
      </p>
      <Field
        label={t("القالب الافتراضي", "Default template")}
        options={state.templates.map((tpl: Doc) => [
          JSON.stringify(tpl),
          tpl.name + " · v" + tpl.version,
        ])}
        value={template === "null" ? "" : template}
        on={(v) => {
          select(v || "null");
          note("");
        }}
      />
      <div className="grid">
        {meta.roles.map((role: string) => (
          <Field
            key={role}
            label={roleLabel(role)}
            options={hosts}
            value={routing.assign?.[role]}
            on={(v) => change("assign", role, v)}
          />
        ))}
      </div>
      <div className="grid">
        {assigned.map((host) => (
          <ModelField
            showHost
            key={host}
            host={host}
            value={routing.models?.[host]}
            on={(v) => change("models", host, v)}
          />
        ))}
      </div>
      <RefreshModels />
      <Field
        label={t("سقف التوكنز للمشاريع الجديدة", "New project token limit")}
        type="number"
        value={routing.tokens}
        on={(v) => {
          set({ ...routing, tokens: v === "" ? undefined : Number(v) });
          note("");
        }}
      />
      <div className="line">
        <button
          onClick={async () => {
            const models = Object.fromEntries(
              assigned
                .filter((h) => routing.models?.[h])
                .map((h) => [h, routing.models[h]]),
            );
            try {
              await save({
                template: JSON.parse(template),
                routing: { ...routing, assign: routing.assign || {}, models },
              });
              note(t("تم حفظ الإعدادات الافتراضية", "Defaults saved"));
            } catch (e: any) {
              note(e.message);
            }
          }}
        >
          {t("حفظ الإعدادات الافتراضية", "Save defaults")}
        </button>
        <small role="status">{status}</small>
      </div>
    </section>
  );
}

export function SettingsPage(props: Guard) {
  const { t, go, plan, state } = useStudio();
  const [checks, show] = useState<Doc>({});
  const [waiting, wait] = useState(false);
  const links = [
    [4, Bot, t("الوكلاء والموديلات", "Agents and models")],
    [17, Layers3, t("مكتبة الوكلاء", "Agent profiles")],
    [16, Plug, "GitHub"],
    [19, Plug, t("موصلات MCP", "MCP connectors")],
    [14, KeyRound, t("الصلاحيات والموافقات", "Permissions and approvals")],
    [8, Coins, t("الميزانية", "Budget")],
  ] as const;
  return (
    <div className="settings-page">
      <section>
        <Projects {...props} />
      </section>
      <Appearance />
      <section>
        <h3>{t("الحسابات وأدوات التشغيل", "Accounts and tools")}</h3>
        <p>
          {t(
            "الفحص يتحقق من تسجيل الدخول المحلي للأدوات المدعومة. أذونات التنفيذ مستقلة.",
            "Checks local sign-in for supported tools. Execution requires separate permission.",
          )}
        </p>
        <div className="line">
          {Object.entries<Doc>(plan.phase2.team.readiness).map(
            ([host, record]) => (
              <span key={host} className="status" dir="auto">
                {host} ·{" "}
                {checks[host] === "verified"
                  ? t("تم التحقق", "Verified")
                  : checks[host] === "missing" || !record.detected
                    ? t("غير مثبّت", "Not installed")
                    : t("مثبّت، الاتصال غير مؤكد", "Installed, unverified")}
              </span>
            ),
          )}
        </div>
        <button
          disabled={waiting}
          onClick={async () => {
            wait(true);
            try {
              show(await api("settings.hosts"));
            } catch (e: any) {
              show({ error: e.message });
            } finally {
              wait(false);
            }
          }}
        >
          {t("فحص الاتصال", "Check connections")}
        </button>
        {checks.error && <p role="alert">{checks.error}</p>}
      </section>
      <Defaults />
      <section>
        <h3>
          {t("إعدادات المشروع الحالي", "Current project settings")} ·{" "}
          {state.project}
        </h3>
        <p dir="ltr">{state.path}</p>
        <div className="grid">
          {links.map(([id, Icon, label]) => (
            <button className="setting-link" key={id} onClick={() => go(id)}>
              <Icon />
              <span className="grow">{label}</span>
              <ArrowUpRight />
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
