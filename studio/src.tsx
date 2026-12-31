import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import {
  LayoutDashboard,
  FolderOpen,
  MessagesSquare,
  Workflow,
  Bot,
  Blocks,
  ListChecks,
  Network,
  Coins,
  Layers3,
  History,
  PanelLeft,
  Save,
  FilePlus2,
  ArrowUpRight,
  ArrowLeft,
  ArrowRight,
  Check,
  FileText,
  GitBranch,
  Command,
  Globe2,
  Activity,
  ChevronRight,
  Settings,
  Braces,
  ScanEye,
  Waypoints,
  Columns3,
  KeyRound,
  GitPullRequest,
  ShieldCheck,
  UsersRound,
  Radio,
  Plug,
  Undo2,
  X,
} from "lucide-react";
import {
  Doc,
  Context,
  api,
  useStudio,
  entries,
  Diff,
  Edit,
  switching,
} from "./shared";
import {
  Studio,
  useRegistry,
  Switcher,
  SettingsPage,
  Projects,
} from "./settings";
import { Project, Definitions } from "./interview";
import { Team, Skills, Features, Architecture, Budget, Library } from "./plan";
import { Workflow as FlowEditor } from "./workflow";
import { Board } from "./board";
import { Permissions } from "./permissions";
import { GitHub } from "./github";
import { Quality } from "./quality";
import { Profiles } from "./profiles";
import { Monitor } from "./monitor";
import { Connectors } from "./connectors";
import "@fontsource-variable/vazirmatn";
import "./style.css";
import { GuidedHome } from "./guided";
import "./guided.css";
import "./settings.css";

function Diagram() {
  return (
    <svg className="diagram" viewBox="0 0 330 180" aria-hidden="true">
      <defs>
        <pattern id="dots" width="13" height="13" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="1" fill="#8996c2" opacity=".28" />
        </pattern>
      </defs>
      <rect width="330" height="180" fill="url(#dots)" />
      <g fill="none" stroke="#7d8aaa" strokeWidth="1.4">
        <path d="M36 88H80Q90 88 90 78V49Q90 39 100 39H152Q166 39 166 53V134Q166 143 176 143H230Q240 143 240 133V98Q240 88 250 88H296" />
        <path
          d="M36 88H80Q90 88 90 98V133Q90 143 100 143H152Q166 143 166 129M166 88H240M166 39H230Q240 39 240 49V88"
          strokeDasharray="4 5"
        />
      </g>
      {[
        [36, 88],
        [113, 39],
        [113, 143],
        [240, 88],
        [296, 88],
      ].map(([x, y], i) => (
        <g key={i}>
          <rect
            x={x - 15}
            y={y - 15}
            width="30"
            height="30"
            rx="9"
            fill="#263653"
            stroke="#657696"
          />
          {[GitBranch, FileText, Braces, Bot, Check].map((Icon, j) =>
            i === j ? (
              <Icon
                key={j}
                x={x - 8}
                y={y - 8}
                width="16"
                height="16"
                color={i % 2 ? "#dce6ff" : "#65e1be"}
              />
            ) : null,
          )}
        </g>
      ))}
      <circle cx="166" cy="88" r="36" fill="#55d9b2" opacity=".12" />
      <rect x="141" y="63" width="50" height="50" rx="15" fill="#69e1bf" />
      <Layers3 x="152" y="74" width="28" height="28" color="#102037" />
    </svg>
  );
}

function Dashboard() {
  const { doc, state, plan, t, go } = useStudio(),
    { backlog, team } = plan.phase2;
  const Arrow = t("ar", "en") === "ar" ? ArrowLeft : ArrowRight;
  const pending = entries(plan.questions);
  const members = team.roles.filter((r: Doc) =>
    state.meta.roles.includes(r.role),
  );
  return (
    <>
      <div className="hero">
        <div>
          <span className="tag">
            <GitBranch />
            {doc.mode || t("إعداد المشروع", "Project setup")}
          </span>
          <h1 dir="auto">{doc.name || state.project}</h1>
          <p>
            {doc.goal ||
              t(
                "ابدأ بتحديد هدف المشروع واختَر طريقة عمل فريقك.",
                "Define your project goal and select how your team will work.",
              )}
          </p>
          <button onClick={() => go(1)}>
            {doc.goal
              ? t("تعديل المشروع", "Edit project")
              : t("إعداد المشروع", "Set up project")}
            <Arrow />
          </button>
        </div>
        <Diagram />
      </div>
      <div className="metrics">
        {[
          [
            MessagesSquare,
            t("أسئلة مفتوحة", "Open questions"),
            pending.length,
            1,
          ],
          [ListChecks, t("مهام الخطة", "Plan tasks"), backlog.tasks.length, 6],
          [
            Blocks,
            t("مهارات مرشّحة", "Suggested skills"),
            plan.phase2.skills.matches.length,
            5,
          ],
          [
            Coins,
            t("سقف التوكنز", "Token ceiling"),
            team.token_limit?.toLocaleString() || "—",
            8,
          ],
        ].map(([Icon, label, n, page]: any) => (
          <button key={page} onClick={() => go(page)}>
            <span className="icon">
              <Icon />
            </span>
            <span>
              <small>{label}</small>
              <strong>{n}</strong>
            </span>
          </button>
        ))}
      </div>
      <div className="cols">
        <section>
          <div className="line">
            <h3 className="grow">
              {t("قرارات بانتظارك", "Decisions for you")}
            </h3>
            <button className="bare" onClick={() => go(1)}>
              {t("عرض الكل", "See all")}
              <Arrow />
            </button>
          </div>
          {pending.slice(0, 4).map(([k, label], i) => (
            <button className="bare row full" key={k} onClick={() => go(1)}>
              <code>0{i + 1}</code>
              <span className="grow" dir="auto">
                {doc.studio?.questions?.[k]?.[t("ar", "en")] ||
                  doc.studio?.template?.settings?.questions?.[k]?.[
                    t("ar", "en")
                  ] ||
                  state.meta.questions[k]?.[t("ar", "en")] ||
                  label}
              </span>
              <ArrowUpRight />
            </button>
          ))}
          {!pending.length && (
            <p>
              {t("أجبت عن الأسئلة المفتوحة.", "All open questions answered.")}
            </p>
          )}
          <div className="note">
            <Activity />
            {state.revision ||
              t("لم يتم توليد خطة بعد", "No plan generated yet")}
          </div>
        </section>
        <section>
          <div className="line">
            <h3 className="grow">{t("فريق المشروع", "Project team")}</h3>
            <button className="bare" onClick={() => go(4)}>
              {t("تعديل", "Edit")}
              <Arrow />
            </button>
          </div>
          {members.map((r: Doc, i: number) => (
            <div className="row line" key={r.role}>
              <span className="icon">
                {i === 0 ? <Braces /> : i === 1 ? <Command /> : <ScanEye />}
              </span>
              <b className="grow">
                {
                  (
                    {
                      Developer: t("المطوّر", "Developer"),
                      Planner: t("المخطط", "Planner"),
                      Reviewer: t("المراجع", "Reviewer"),
                    } as Doc
                  )[r.role]
                }
              </b>
              <code>{r.tool || "—"}</code>
            </div>
          ))}
          <button className="wide" onClick={() => go(9)}>
            <Layers3 />
            {doc.studio?.template?.name || t("اختيار قالب", "Choose template")}
          </button>
        </section>
      </div>
    </>
  );
}

function Impact() {
  const { state, plan, doc, t, go, guided } = useStudio();
  const [old, baseline] = useState<Doc>();
  useEffect(() => {
    api("preview", { doc: state.saved })
      .then(baseline)
      .catch(() => baseline(undefined));
  }, [state.etag]);
  const summary = (p: Doc) => ({
    questions: p.questions,
    skills: p.proposals.map((x: Doc) => x.id),
    team: p.phase2.team.roles.map((r: Doc) => [r.role, r.tool]),
    features: p.phase2.backlog.features,
    budget: p.phase2.backlog.budget,
    diagrams: p.diagrams.sources,
    models: p.phase2.team.models,
    tasks: p.phase2.backlog.tasks.map((x: Doc) => [
      x.id,
      x.tool,
      x.token_ceiling,
      x.blockers,
    ]),
  });
  return (
    <>
      {state.draft && (
        <section>
          <h3>{doc.name || state.project}</h3>
          <p dir="auto">{doc.goal}</p>
          {[
            "users",
            "platforms",
            "stack",
            "languages",
            "constraints",
            "acceptance",
            "preserve",
            "data",
            "privacy",
            "services",
            "failure",
            "deployment",
            "rollback",
            "evaluation",
          ].map(
            (key) =>
              typeof doc[key] === "string" &&
              doc[key] && (
                <div className="row" key={key}>
                  <b>
                    {state.meta.questions[key]?.[t("ar", "en")] ||
                      (
                        {
                          services: t("التكاملات", "Services"),
                          deployment: t("النشر", "Deployment"),
                          rollback: t("الاستعادة", "Rollback"),
                        } as Doc
                      )[key] ||
                      key}
                  </b>
                  <p dir="auto">{doc[key]}</p>
                </div>
              ),
          )}
          <div className="row">
            <h3>{t("الميزات المقترحة", "Proposed features")}</h3>
            {plan.phase2.backlog.features.map((feature: Doc) => (
              <details key={feature.id}>
                <summary>{feature.title}</summary>
                <p dir="auto">{feature.acceptance}</p>
              </details>
            ))}
            <p>
              {plan.phase2.team.roles
                .filter((r: Doc) => state.meta.roles.includes(r.role))
                .map((r: Doc) => r.role + " → " + (r.tool || "—"))
                .join(" · ")}
            </p>
            {entries(plan.questions).map(([key, question]) => (
              <p key={key}>{question}</p>
            ))}
          </div>
          <div className="line">
            <button onClick={() => go(1)}>
              {t("تعديل بيانات المشروع", "Edit project details")}
            </button>
            <button onClick={() => go(6)}>
              {t("مراجعة الميزات", "Review features")} ·{" "}
              {plan.phase2.backlog.features.length}
            </button>
            <button onClick={() => go(4)}>
              {t("مراجعة الفريق", "Review team")}
            </button>
          </div>
        </section>
      )}
      <details open={!guided} className="box">
        <summary>{t("تفاصيل المقارنة", "Comparison details")}</summary>
        <section>
          <h3>{t("القواعد المطبّقة", "Matched rules")}</h3>
          {plan.studio?.matches.map((x: Doc) => (
            <div className="row" key={x.id}>
              <b>{x.id}</b>
              <p dir="ltr">
                {x.when
                  .map((r: Doc) => [r.field, r.op, r.value].join(" "))
                  .join(" + ")}{" "}
                → {x.actions.feature?.title} {x.actions.category}{" "}
                {x.actions.skill}{" "}
                {x.actions.assign && JSON.stringify(x.actions.assign)}
              </p>
            </div>
          ))}
          {!plan.studio?.matches.length && (
            <p>{t("لا توجد قواعد مطبّقة", "No matching rules")}</p>
          )}
          {plan.studio?.manual.length > 0 && (
            <p>
              {t("الأولوية لتعديلاتك", "Manual overrides")} ·{" "}
              {plan.studio.manual.join(", ")}
            </p>
          )}
        </section>
        {old && (
          <section>
            <h3>{t("أثر التغيير على الخطة", "Plan impact")}</h3>
            <Diff a={summary(old)} b={summary(plan)} />
          </section>
        )}
        <section>
          <h3>{t("المحفوظ ← المسودة", "Saved → draft")}</h3>
          <Diff a={state.saved} b={doc} />
        </section>
      </details>
    </>
  );
}

function App() {
  const { t, save, data } = useRegistry();
  const en = data.settings.language === "en";
  const [guided, setGuided] = useState(
    localStorage.getItem("studio-mode") !== "advanced",
  );
  const pageKey = "studio-page:" + sessionStorage.getItem("workspace");
  const [page, navigate] = useState(
      sessionStorage.getItem("interview")
        ? 1
        : guided && sessionStorage.getItem(pageKey) === "18"
          ? 18
          : 0,
    ),
    [menu, toggle] = useState(false);
  const [doc, replace] = useState<Doc>({}),
    [state, store] = useState<Doc>(),
    [plan, view] = useState<Doc>(),
    [remote, conflict] = useState<Doc>();
  const [error, warn] = useState(""),
    [notice, notify] = useState(""),
    [busy, lock] = useState(false),
    [pending, wait] = useState(true);
  const [preset, setPreset] = useState<Doc>();
  const changed = JSON.stringify(doc) !== JSON.stringify(state?.doc);
  const draft = state?.draft || changed;
  const edit: Edit = (fn) => {
    replace((d) => {
      const x = structuredClone(d);
      fn(x);
      return x;
    });
    notify("");
  };
  function go(n: number) {
    if (guided && ![0, 1, 4, 11, 13, 14, 18, 20].includes(n)) {
      localStorage.setItem("studio-mode", "advanced");
      setGuided(false);
    }
    sessionStorage.setItem(pageKey, String(n));
    navigate(n);
    toggle(false);
    window.scrollTo(0, 0);
  }
  function mode(simple: boolean) {
    localStorage.setItem("studio-mode", simple ? "guided" : "advanced");
    setGuided(simple);
    go(0);
  }
  const sync = (s: Doc) => {
    store(s);
    replace(s.doc);
    conflict(s.stale ? { ...s, doc: s.saved } : undefined);
  };
  useEffect(() => {
    api("state")
      .then((s) => {
        sync(s);
        if (
          sessionStorage.getItem("interview") === "existing" &&
          !Object.keys(s.doc).length
        ) {
          const initial = { mode: "existing" };
          setPreset(initial);
          replace(initial);
        }
        sessionStorage.removeItem("interview");
      })
      .catch((e) => warn(e.message));
  }, []);
  useEffect(() => {
    if (!state) return;
    let active = true;
    wait(true);
    const timer = setTimeout(
      () =>
        api("preview", { doc })
          .then((v) => {
            if (active) {
              view(v);
              warn("");
            }
          })
          .catch((e) => {
            if (active) warn(e.message);
          })
          .finally(() => {
            if (active) wait(false);
          }),
      200,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [doc, state]);
  useEffect(() => {
    if (!state || busy || remote) return;
    let active = true;
    const timer = setInterval(async () => {
      try {
        const s = await api("status");
        if (s.etag !== state.etag) {
          const next = await api("state");
          if (active) {
            if (changed && doc !== preset) conflict(next);
            else sync(next);
          }
        }
      } catch {}
    }, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [state, busy, changed, remote, doc, preset]);
  useEffect(() => {
    const unload = (e: BeforeUnloadEvent) => {
      if (changed && !switching()) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", unload);
    return () => window.removeEventListener("beforeunload", unload);
  }, [changed]);
  async function send(
    action: string,
    data: Doc = {},
    quiet = false,
  ): Promise<Doc | undefined> {
    lock(true);
    notify("");
    try {
      const result = await api(action, {
        doc,
        etag: state?.etag,
        resolve: !!state?.stale,
        ...data,
      });
      const next = await api("state");
      if (action === "publish") {
        store(next);
        notify(result.name + " · v" + result.version);
      } else {
        sync(next);
        if (!quiet)
          notify(
            action === "generate"
              ? result.revision +
                  (result.render_error ? " · " + result.render_error : "")
              : t("تم تحديث المشروع", "Project updated"),
          );
      }
      warn("");
      return next;
    } catch (e: any) {
      if (e.status === 409) conflict(await api("state"));
      else notify(e.message);
    } finally {
      lock(false);
    }
  }
  const nav = [
    guided ? t("الرئيسية", "Home") : t("نظرة عامة", "Overview"),
    t("المشروع", "Project"),
    t("المقابلة", "Interview"),
    t("القواعد", "Rules"),
    t("الوكلاء", "Agents"),
    t("المهارات", "Skills"),
    t("الخطة", "Plan"),
    t("المعمارية", "Architecture"),
    t("الميزانية", "Budget"),
    t("القوالب", "Templates"),
    t("سجل التغييرات", "History"),
    guided
      ? t("مراجعة المسودة", "Review draft")
      : t("معاينة الأثر", "Review changes"),
    t("سير العمل", "Workflow"),
    t("لوحة المهام", "Board"),
    t("الموافقات", "Approvals"),
    t("فحوص الجودة", "Quality"),
    "GitHub",
    t("مكتبة الوكلاء", "Profiles"),
    guided ? t("متابعة التنفيذ", "Runs") : t("غرفة التحكم", "Monitor"),
    t("الموصلات", "Connectors"),
    t("الإعدادات", "Settings"),
  ];
  // Advanced menu follows a project's life: start, plan, team, run, review.
  const stages = [
    { title: t("البداية", "Start"), pages: [0, 1, 2] },
    { title: t("التخطيط", "Planning"), pages: [6, 7, 8] },
    { title: t("الفريق والأدوات", "Team and tools"), pages: [4, 17, 5, 19, 3] },
    { title: t("التنفيذ", "Run"), pages: [12, 13, 18, 14] },
    { title: t("المراجعة والتسليم", "Review and ship"), pages: [15, 16] },
    { title: t("المكتبة", "Library"), pages: [9, 10] },
  ];
  const icons = [
    LayoutDashboard,
    FolderOpen,
    MessagesSquare,
    Workflow,
    Bot,
    Blocks,
    ListChecks,
    Network,
    Coins,
    Layers3,
    History,
    ScanEye,
    Waypoints,
    Columns3,
    KeyRound,
    ShieldCheck,
    GitPullRequest,
    UsersRound,
    Radio,
    Plug,
    Settings,
  ];
  if (!state || !plan)
    return (
      <div className="loading">
        {error || "AgentC Studio …"}
        {error && <Projects />}
        {error && state && (
          <button onClick={() => send("discard")}>
            {t("تجاهل المسودة", "Discard draft")}
          </button>
        )}
      </div>
    );
  const ready = !pending && !busy && !error && !remote;
  const guard = {
    path: state.path,
    changed,
    busy,
    saveDraft: async () => {
      if (remote)
        throw new Error(
          t("راجع تعارض النسخ قبل الحفظ", "Review conflicting changes first"),
        );
      await api("draft", { doc, etag: state.etag, resolve: !!state.stale });
      sync(await api("state"));
    },
  };
  const generate =
    !!doc.name && !!doc.diagrams && !entries(plan.diagrams.missing).length;
  async function startBoardRun(
    candidate: Doc,
    simulation: string,
    single: boolean,
  ) {
    if (!ready) return;
    lock(true);
    notify("");
    let saved = false;
    try {
      const runs = await api("run.list");
      if (
        runs.length &&
        !["success", "failure", "stopped"].includes(runs[0].status)
      ) {
        go(18);
        notify(
          t(
            "في طلب تشغيل سابق لم ينتهِ. راجعه قبل بدء طلب جديد.",
            "Finish the previous run before requesting another.",
          ),
        );
        return;
      }
      const result = await api("save", {
        doc: candidate,
        etag: state!.etag,
        resolve: !!state!.stale,
      });
      saved = true;
      sync({ ...state, ...result });
      await api(single ? "guided.start" : "run.start", {
        simulation,
        etag: result.etag,
      });
      go(18);
    } catch (e: any) {
      if (e.status === 409) conflict(await api("state"));
      if (saved) {
        go(18);
        notify(
          t(
            "حُفظ المسار. تعذّر تأكيد بدء التشغيل، راجع السجل قبل تكرار الطلب.",
            "Workflow saved. Start unconfirmed. Check run history before retrying.",
          ) +
            " " +
            e.message,
        );
      } else notify(e.message);
    } finally {
      lock(false);
    }
  }
  const panels = [
    guided ? (
      <GuidedHome blocked={!!remote || !!error} ready={ready} />
    ) : (
      <Dashboard />
    ),
    <Project />,
    <Definitions key="q" />,
    <Definitions key="r" rules />,
    <Team />,
    <Skills />,
    <Features />,
    <Architecture />,
    <Budget />,
    <Library key="l" />,
    <Library key="h" history />,
    <Impact />,
    <FlowEditor />,
    <Board startRun={startBoardRun} ready={ready} />,
    <Permissions />,
    <Quality />,
    <GitHub />,
    <Profiles />,
    <Monitor guided={guided} />,
    <Connectors />,
    <>
      <section className="line">
        <button onClick={() => go(1)}>
          <FolderOpen />
          {t("إعدادات المشروع", "Project settings")}
        </button>
        <button onClick={() => mode(!guided)}>
          <Settings />
          {guided
            ? t("الإعدادات المتقدمة", "Advanced settings")
            : t("الوضع المبسّط", "Guided mode")}
        </button>
      </section>
      <SettingsPage {...guard} />
    </>,
  ];
  const openPage = (key: string) => {
    if (key === "reviewWorkflow") {
      setGuided(false);
      return go(18);
    }
    if (key === "home") return go(0);
    const i = [
      "workflow",
      "board",
      "permissions",
      "quality",
      "github",
      "profiles",
      "monitor",
      "connectors",
    ].indexOf(key);
    if (i >= 0) go(i + 12);
  };
  return (
    <Context.Provider
      value={{
        guided,
        doc,
        state,
        plan,
        meta: state.meta,
        refreshModels: async () => {
          const modelCatalog = await api("models.refresh");
          store((s) => s && { ...s, meta: { ...s.meta, modelCatalog } });
        },
        t,
        edit,
        go,
        openPage,
        send,
        replace,
      }}
    >
      {menu && (
        <button
          className="veil"
          onClick={() => toggle(false)}
          aria-label="Close"
        />
      )}
      <aside className={menu ? "open" : ""}>
        <div className="logo" dir="ltr">
          <span>
            <Layers3 />
          </span>
          AgentC <i>Studio</i>
        </div>
        <Switcher {...guard} />
        <nav
          className={guided ? "guided-nav" : undefined}
          aria-label={t("صفحات المشروع", "Project pages")}
        >
          {(guided
            ? [0, 13, 18, 4, 14, 20]
            : stages.flatMap((s) => s.pages)
          ).map((i) => {
            const title = nav[i];
            const Icon = icons[i];
            const stage = guided
              ? i === 0 && { title: t("مساحة العمل", "Workspace") }
              : stages.find((s) => s.pages[0] === i);
            return (
              <div key={i}>
                {stage && <small>{stage.title}</small>}
                <button
                  className={page === i ? "active" : ""}
                  aria-current={page === i ? "page" : undefined}
                  onClick={() => go(i)}
                >
                  <Icon />
                  {title}
                </button>
              </div>
            );
          })}
        </nav>
        <button className="mode-switch" onClick={() => mode(!guided)}>
          <Layers3 />
          {guided
            ? t("الوضع المتقدم", "Advanced mode")
            : t("الوضع المبسّط", "Guided mode")}
        </button>
        {!guided && (
          <button
            className={"local" + (page === 20 ? " active" : "")}
            aria-current={page === 20 ? "page" : undefined}
            onClick={() => go(20)}
          >
            <Settings />
            {nav[20]}
          </button>
        )}
      </aside>
      <main className={guided ? "guided" : ""}>
        <header>
          <button
            className="mobile"
            aria-label={t("القائمة", "Menu")}
            onClick={() => toggle(!menu)}
          >
            <PanelLeft />
          </button>
          <span className="crumb">
            {state.project}
            <ChevronRight />
          </span>
          <b>{nav[page]}</b>
          <div className="grow" />
          <button
            className="bare"
            onClick={() =>
              save({ language: en ? "ar" : "en" }).catch((e) =>
                notify(e.message),
              )
            }
          >
            <Globe2 />
            {t("EN", "عربي")}
          </button>
          {!guided && (
            <button className="bare" disabled={busy} onClick={() => go(11)}>
              <ScanEye />
              {t("معاينة", "Review")}
              {draft && <span className="dot" />}
            </button>
          )}
          {guided ? (
            draft &&
            page !== 0 && (
              <button
                className="primary"
                disabled={!ready}
                onClick={() => send("save")}
              >
                <Save />
                {t("حفظ التعديلات", "Save changes")}
              </button>
            )
          ) : (
            <button
              className="primary"
              disabled={!ready || (!draft && !generate && page === 7)}
              onClick={() =>
                draft
                  ? send("save")
                  : generate
                    ? send("generate")
                    : go(!doc.name ? 1 : 7)
              }
            >
              {draft ? <Save /> : <FilePlus2 />}
              {draft
                ? t("حفظ التعديلات", "Save changes")
                : generate
                  ? t("توليد خطة", "Generate plan")
                  : t("تجهيز الخطة", "Set up plan")}
            </button>
          )}
        </header>
        <article>
          {state.draft &&
            !!(state.doc.goal || state.doc.features?.length) &&
            !remote &&
            (!guided || page !== 0) &&
            [0, 1, 20].includes(page) && (
              <div className="note line" role="status">
                <FileText />
                <div className="grow">
                  <b>
                    {t("مسودة المشروع المشتركة", "Shared project draft")} ·{" "}
                    {state.doc.name || state.project}
                  </b>
                  <small>
                    {t(
                      "راجعها قبل حفظ التعديلات. الحفظ لا يبدأ التنفيذ.",
                      "Review before saving. Saving does not start a run.",
                    )}
                  </small>
                </div>
                <button disabled={busy} onClick={() => go(11)}>
                  <ScanEye />
                  {t("مراجعة المسودة", "Review draft")}
                </button>
              </div>
            )}
          {(!guided || page !== 0) && (
            <div className="line title">
              <h2 className="grow">{nav[page]}</h2>
              {draft && (
                <>
                  <button
                    className="bare"
                    disabled={busy || !!remote}
                    onClick={() =>
                      changed ? replace(state.doc) : send("discard")
                    }
                  >
                    <Undo2 />
                    {changed
                      ? t("تراجع", "Reset")
                      : t("تجاهل المسودة", "Discard draft")}
                  </button>
                  <button
                    disabled={!changed || !ready}
                    onClick={() => send("draft")}
                  >
                    <Save />
                    {t("حفظ كمسودة", "Save draft")}
                  </button>
                </>
              )}
              <span className="status">
                <span className="dot" />
                {pending
                  ? t("تحديث", "Updating")
                  : error
                    ? t("راجع المدخلات", "Invalid inputs")
                    : draft
                      ? t("مسودة", "Draft")
                      : t("متزامن", "Synced")}
              </span>
            </div>
          )}
          {remote && (
            <section>
              <h3>{t("تغيّر المشروع أثناء التعديل", "Concurrent changes")}</h3>
              <Diff a={doc} b={remote.doc} />
              <div className="line">
                <button
                  onClick={() => {
                    store(remote);
                    conflict(undefined);
                  }}
                >
                  {t("الاحتفاظ بتعديلي للمراجعة", "Keep my changes for review")}
                </button>
                <button
                  onClick={() =>
                    remote.stale
                      ? send("discard", { etag: remote.etag })
                      : sync(remote)
                  }
                >
                  {t("استخدام النسخة الأحدث", "Load latest version")}
                </button>
              </div>
            </section>
          )}
          {notice && (
            <div className="note">
              <span className="grow">{notice}</span>
              <button className="bare" onClick={() => notify("")}>
                <X />
              </button>
            </div>
          )}
          {error && <div className="note err">{error}</div>}
          <fieldset disabled={busy}>{panels[page]}</fieldset>
        </article>
      </main>
    </Context.Provider>
  );
}
createRoot(document.getElementById("root")!).render(
  <Studio>
    <App />
  </Studio>,
);
