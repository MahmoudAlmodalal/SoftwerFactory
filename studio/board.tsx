import { useRef, useState } from "react";
import {
  Plus,
  Play,
  GripVertical,
  Columns3,
  GitBranch,
  Info,
  X,
} from "lucide-react";
import { useStudio, api, Field, Actions, move, Doc } from "./shared";
import { BoardRun, RunControls } from "./board-run";
import {
  BoardData,
  uid,
  useProjectBoard,
  inProgressColumn,
} from "./board-data";
import "./board.css";

const levels = ["project", "epic", "feature", "task", "subtask"];
function withoutBoard(doc: Doc) {
  return JSON.stringify({
    ...doc,
    studio: { ...doc.studio, board: undefined },
  });
}
const toggle = (values: string[], id: string) =>
  values.includes(id) ? values.filter((v) => v !== id) : [...values, id];

export function Board(controls: RunControls) {
  const { plan, doc, state, t, edit, openPage, guided, send } = useStudio();
  const board = useProjectBoard();
  const { columns, cards, levels: syncLevels = [] } = board;
  const labels = [
    t("مشروع", "Project"),
    t("ملحمة", "Epic"),
    t("ميزة", "Feature"),
    t("مهمة", "Task"),
    t("مهمة فرعية", "Subtask"),
  ];
  const label = (level: string) => labels[levels.indexOf(level)];
  const [id, choose] = useState(""),
    [filter, focus] = useState(""),
    [level, levelFilter] = useState("");
  const [error, warn] = useState(""),
    [busy, lock] = useState(false);
  const [notice, tell] = useState("");
  const [reason, explain] = useState("");
  const [query, search] = useState("");
  const feedback = useRef<HTMLDivElement>(null);
  const [proposal, show] = useState<Doc>(),
    [review, compare] = useState<Doc>(),
    [choices, resolve] = useState<Doc>({});
  const [pending, wait] = useState<Doc>(),
    [parts, split] = useState(""),
    [other, merge] = useState("");
  const get = (id: string) => cards.find((c) => c.id === id);
  const selected = get(id);
  const preview =
    proposal?.source === JSON.stringify(doc) ? proposal : undefined;
  const shared =
    !!selected &&
    state.draft &&
    state.doc.studio?.board?.lastMoved === id &&
    JSON.stringify(state.doc.studio.board) === JSON.stringify(board);
  const parents = new Set(cards.map((c) => c.parent));
  const tasks = new Map<string, Doc>(
    plan.phase2.backlog.tasks.map((task: Doc) => [task.id, task]),
  );
  const roleLabel: Record<string, string> = {
    Planner: t("اعتماد", "Approval"),
    Developer: t("تنفيذ بالوكيل", "Agent task"),
    Reviewer: t("مراجعة", "Review"),
  };
  function cardLabel(card: Doc) {
    const role = card.tasks?.length === 1 && tasks.get(card.tasks[0])?.role;
    return roleLabel[role] || label(card.level);
  }
  const standalone = selected && !parents.has(id) && !selected.tasks?.length;
  const activeColumn = columns.find((c) => c.id === selected?.column);
  const inProgress = activeColumn && inProgressColumn(activeColumn);
  const reasons: Record<string, string> = {
    manual: t(
      "جهّزنا طلب التشغيل للمراجعة. لم يبدأ التنفيذ بعد.",
      "Prepared a run for review. Execution has not started.",
    ),
    preview: t(
      "هذا العمود يعرض معاينة فقط.",
      "This column only previews tasks.",
    ),
    parent: t(
      "هذه بطاقة تجمع مهام فرعية. راجع المهام قبل التشغيل.",
      "This card groups other tasks. Review them before starting.",
    ),
    no_workflow: t(
      "ما في سير عمل محفوظ لهذه البطاقة.",
      "No workflow has been saved for this card.",
    ),
    unsaved_board: t(
      "تغيّرت اللوحة منذ الحفظ. احفظ التعديلات وراجع الربط قبل التشغيل التلقائي.",
      "The board changed. Save changes and review the link before automatic execution.",
    ),
    not_linked: t(
      "البطاقة غير مرتبطة بالنسخة المحفوظة من سير العمل.",
      "This card is not linked to the saved workflow revision.",
    ),
    blocked: t(
      "التشغيل التلقائي متوقف. افتح غرفة التحكم لمراجعة العوائق.",
      "Automatic start is blocked. Review the blockers in Monitor.",
    ),
  };
  const siblings = selected
    ? cards.filter(
        (c) =>
          c.parent === selected.parent &&
          c.level === selected.level &&
          c.id !== id &&
          !parents.has(c.id) &&
          !c.issue &&
          !c.pr,
      )
    : [];
  const columnName = (id: string) =>
    columns.find((c) => c.id === id)?.title || id;
  const clear = () => {
    explain("");
    warn("");
    tell("");
    show(undefined);
    compare(undefined);
    resolve({});
    wait(undefined);
  };
  function select(key: string) {
    clear();
    choose(key);
    split("");
    merge("");
  }
  function save(next: BoardData) {
    if (next.lastMoved && !next.cards.some((c) => c.id === next.lastMoved)) {
      next = { ...next, lastMoved: undefined };
    }
    clear();
    edit((d) => {
      d.studio ??= {};
      d.studio.board = next;
    });
  }
  function update(patch: Doc) {
    const next = { ...selected, ...patch };
    for (const key of Object.keys(next))
      if (next[key] === undefined) delete next[key];
    save({ ...board, cards: cards.map((c) => (c.id === id ? next : c)) });
  }
  function column(index: number, patch: Doc) {
    save({
      ...board,
      columns: columns.map((c, i) => (i === index ? { ...c, ...patch } : c)),
    });
  }
  function add(row: Doc, kind = "task", parent = "") {
    search("");
    const card = {
      id: uid(),
      level: kind,
      column: row.id,
      title: t("بطاقة جديدة", "New card"),
      parent,
      tasks: get(parent)?.tasks || [],
    };
    save({
      ...board,
      cards: [
        ...cards.map((c) => (c.id === parent ? { ...c, tasks: [] } : c)),
        card,
      ],
    });
    focus("");
    levelFilter("");
    select(card.id);
  }
  async function request(
    action: string,
    params: Doc = {},
    key = id,
    approval = "",
  ) {
    lock(true);
    tell("");
    explain("");
    warn("");
    wait(undefined);
    try {
      if (approval)
        await api("permission.approve", { id: approval, duration: "once" });
      const result = await api("board." + action, {
        board,
        id: key,
        etag: state.etag,
        ...(action === "prepare" ? { doc } : {}),
        ...params,
      });
      if (result.approval) {
        if (result.approval.reason !== "pending")
          throw Error(t("رفض الإذن", "Permission denied"));
        wait({ action, params, id: result.approval.id });
        return;
      }
      const moved = result.board?.cards.find((c: Doc) => c.id === key);
      const manualMove =
        action === "move" &&
        moved &&
        moved.column !== get(key)?.column &&
        !result.trigger &&
        !result.run &&
        !result.duplicate;
      const doing =
        moved &&
        columns.some((c) => c.id === moved.column && inProgressColumn(c));
      const shareMove = manualMove && (doing || board.lastMoved === key);
      if (shareMove) {
        if (doing) result.board.lastMoved = key;
        else delete result.board.lastMoved;
      }
      if (result.board) {
        save(result.board);
        select(key);
      }
      if (result.pinned !== undefined)
        tell(
          result.pinned
            ? t("تم ربط النسخة المحفوظة", "Saved workflow linked")
            : t("تم فك الربط", "Link removed"),
        );
      if (result.run)
        tell(
          result.run.status === "waiting"
            ? t(
                "طلب التشغيل بانتظار قرار. افتح غرفة التحكم.",
                "Run requested. Open Monitor to review the pending decision.",
              )
            : t("تم طلب التشغيل", "Run requested") + " · " + result.run.status,
        );
      if (result.duplicate)
        tell(
          t(
            "سبق طلب تشغيل هذا الانتقال للبطاقة. راجع المراقبة.",
            "This card transition already requested a run. Check Monitor.",
          ),
        );
      if (result.review) {
        compare(result.review);
        resolve({});
      }
      if (result.workflow) show({ ...result, source: JSON.stringify(doc) });
      const proposed = {
        ...doc,
        studio: { ...doc.studio, board: result.board },
      };
      const autosave =
        shareMove &&
        !state.stale &&
        withoutBoard(doc) === withoutBoard(state.doc);
      if (autosave && !doing) await send("draft", { doc: proposed });
      if (
        moved &&
        !result.run &&
        !result.duplicate &&
        (result.trigger || (action === "move" && doing))
      ) {
        explain(
          result.reason ||
            (result.trigger === "preview" ? "preview" : "manual"),
        );
        if (result.reason === "blocked") return;
        const prepared = await api("board.prepare", {
          board: result.board,
          id: key,
          etag: state.etag,
          doc: proposed,
        });
        if (autosave) await send("draft", { doc: proposed });
        show({ ...prepared, source: JSON.stringify(proposed) });
      }
    } catch (e: any) {
      warn(
        e.message === "Link the leaf cards to planned tasks first"
          ? t(
              "اختر بطاقة مهمة فرعية أو اربطها بمهمة من الخطة.",
              "Select a child task or link it to a planned task.",
            )
          : e.message === "Task reference missing from current plan"
            ? t(
                "تغيّرت الخطة. راجع المهام المرتبطة بهذه البطاقة.",
                "The plan changed. Review this card’s linked tasks.",
              )
            : e.message,
      );
    } finally {
      lock(false);
      if (["move", "prepare", "apply", "sync"].includes(action))
        requestAnimationFrame(() =>
          feedback.current?.scrollIntoView({
            block: action === "prepare" ? "start" : "nearest",
          }),
        );
    }
  }
  const visible = cards.filter(
    (c) =>
      (!filter || filter === c.parent) &&
      (!level || level === c.level) &&
      c.title.toLowerCase().includes(query.trim().toLowerCase()),
  );
  const transition = [
    ["preview", t("معاينة المهام", "Preview tasks")],
    ["auto", t("تشغيل حسب الأذونات", "Start under policy")],
  ];
  return (
    <fieldset className="board" disabled={busy}>
      <details className="box board-rules">
        <summary>
          <Columns3 />{" "}
          {t("الأعمدة وأتمتة الانتقال", "Columns and transition rules")}
        </summary>
        <p>
          {t(
            "الخيار الفارغ يعطّل الأتمتة. يتطلب التشغيل التلقائي ربط البطاقة بسير العمل المحفوظ. تعرض البطاقة الأم معاينة دائماً.",
            "A blank rule disables automation. Automatic starts require a saved workflow linked to the card. Parent cards always preview.",
          )}
        </p>
        {columns.map((c, i) => (
          <div className="line row" key={c.id}>
            <Field
              label={t("العمود", "Column")}
              value={c.title}
              on={(title) => column(i, { title })}
            />
            <Field
              label={t("نقل محلي", "Local move")}
              value={c.local}
              options={transition}
              on={(local) => column(i, { local })}
            />
            <Field
              label={t("نقل من GitHub", "GitHub move")}
              value={c.github}
              options={transition}
              on={(github) => column(i, { github })}
            />
            <Field
              label="GitHub Status"
              value={c.status}
              on={(status) => column(i, { status })}
            />
            <Actions
              up={
                i
                  ? () => save({ ...board, columns: move(columns, i, i - 1) })
                  : undefined
              }
              down={
                i < columns.length - 1
                  ? () => save({ ...board, columns: move(columns, i, i + 1) })
                  : undefined
              }
              remove={
                columns.length > 1 && !cards.some((x) => x.column === c.id)
                  ? () =>
                      save({
                        ...board,
                        columns: columns.filter((x) => x !== c),
                      })
                  : undefined
              }
            />
          </div>
        ))}
        <button
          onClick={() =>
            save({
              ...board,
              columns: [
                ...columns,
                { id: uid(), title: t("عمود جديد", "New column") },
              ],
            })
          }
        >
          <Plus />
          {t("إضافة عمود", "Add column")}
        </button>
        <p>
          {t(
            "المستويات المسموح بمزامنتها مع GitHub",
            "Levels eligible for GitHub sync",
          )}
        </p>
        <div className="line">
          {levels.map((k) => (
            <label className="check" key={k}>
              <input
                type="checkbox"
                checked={syncLevels.includes(k)}
                onChange={() =>
                  save({ ...board, levels: toggle(syncLevels, k) })
                }
              />
              {label(k)}
            </label>
          ))}
        </div>
      </details>
      <div className="line board-tools">
        <Field
          label={t("بحث في البطاقات", "Search cards")}
          type="search"
          value={query}
          on={search}
        />
        {!guided && (
          <Field
            label={t("المستوى", "Level")}
            options={levels.map((k) => [k, label(k)])}
            value={level}
            on={levelFilter}
          />
        )}
        {!guided && (
          <Field
            label={t("بطاقات ضمن", "Children of")}
            options={cards
              .filter((c) => parents.has(c.id))
              .map((c) => [c.id, c.title])}
            value={filter}
            on={focus}
          />
        )}
        <button
          className="primary"
          onClick={() => add(columns[0], level || "task")}
        >
          <Plus />
          {t("بطاقة جديدة", "New card")}
        </button>
        {!guided && !doc.studio?.board && (
          <button onClick={() => save(board)}>
            {t("اعتمد لوحة الخطة", "Use plan board")}
          </button>
        )}
      </div>
      <p>
        {t(
          "انقل البطاقة إلى «قيد التنفيذ» لتجهيز الطلب ومشاركة اللوحة كمسودة مع الوكيل.",
          "Move a card to In progress to prepare the request and share the board as a draft.",
        )}
      </p>
      <div className="board-lanes">
        {columns.map((c) => {
          const rows = visible.filter((x) => x.column === c.id);
          return (
            <div
              className="board-lane"
              key={c.id}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                const key = e.dataTransfer.getData("application/x-agentc-card");
                if (!busy && get(key)) request("move", { column: c.id }, key);
              }}
            >
              <div className="line">
                <strong className="grow">{c.title || c.id}</strong>
                <span className="pill">{rows.length}</span>
                <button
                  className="bare"
                  title={t("إضافة", "Add")}
                  onClick={() => add(c, level || "task")}
                >
                  <Plus />
                </button>
              </div>
              {!rows.length && (
                <p className="empty-lane">
                  {t("اسحب بطاقة إلى هنا", "Drop a card here")}
                </p>
              )}
              {rows.map((x) => (
                <button
                  key={x.id}
                  className="board-card"
                  draggable
                  aria-pressed={x.id === id}
                  onDragStart={(e) =>
                    e.dataTransfer.setData("application/x-agentc-card", x.id)
                  }
                  onClick={() => {
                    select(x.id);
                    requestAnimationFrame(() =>
                      feedback.current?.scrollIntoView({ block: "start" }),
                    );
                  }}
                >
                  <small className="line">
                    <GripVertical />
                    {cardLabel(x)} {x.issue && "#" + x.issue}
                  </small>
                  <strong dir="auto">{x.title}</strong>
                  {x.parent && <small>{get(x.parent)?.title}</small>}
                  {parents.has(x.id) && (
                    <small className="line">
                      <GitBranch />
                      {cards.filter((y) => y.parent === x.id).length}
                    </small>
                  )}
                </button>
              ))}
            </div>
          );
        })}
      </div>
      <div ref={feedback} className="board-feedback">
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <div className="note" role="status">
            <span className="grow">{notice}</span>
            <button onClick={() => openPage("monitor")}>
              {t("متابعة التشغيل", "View run")}
            </button>
          </div>
        )}
        {busy && <p role="status">{t("جارٍ التحضير…", "Preparing…")}</p>}
        {selected && !busy && !notice && (reason || inProgress || preview) && (
          <section className="board-next">
            <div className="line">
              <Info />
              <div className="grow">
                <strong dir="auto">{selected.title}</strong>
                <small role="status">
                  {reasons[reason] ||
                    t(
                      "مكان البطاقة لا يثبت أن الوكيل يعمل. راجع سجل التشغيل أو جهّز المهمة.",
                      "Card position does not confirm execution. Check run history or prepare this task.",
                    )}
                </small>
              </div>
              {reason === "blocked" ? (
                <button onClick={() => openPage("reviewWorkflow")}>
                  {t("عرض العوائق", "Show blockers")}
                </button>
              ) : (
                !preview && (
                  <button
                    className="primary"
                    onClick={() => request("prepare")}
                  >
                    <Play />
                    {standalone
                      ? t("تجهيز المهمة للتشغيل", "Prepare task to run")
                      : t("تجهيز التشغيل", "Prepare run")}
                  </button>
                )
              )}
              {!preview && (
                <button className="bare" onClick={() => openPage("monitor")}>
                  {t("سجل التشغيل", "Run history")}
                </button>
              )}
            </div>
            {shared && (
              <p className="chat-handoff">
                {t(
                  "البطاقة محفوظة في المسودة المشتركة. اكتب للوكيل في محادثة هذا المشروع",
                  "Card saved in the shared draft. In this project’s chat, say",
                )}{" "}
                <b>
                  {t(
                    "«نفّذ آخر بطاقة نقلتها»",
                    "“Implement the last card I moved.”",
                  )}
                </b>
              </p>
            )}
            {!shared && board.lastMoved === id && (
              <button disabled={!controls.ready} onClick={() => send("draft")}>
                {t("مشاركة التعديلات كمسودة", "Share changes as draft")}
              </button>
            )}
            {preview && <BoardRun key={id} preview={preview} {...controls} />}
          </section>
        )}
      </div>

      {selected && (
        <section key={id}>
          <div className="line">
            <span className="pill">{cardLabel(selected)}</span>
            <strong className="grow">{selected.title}</strong>
            {!preview && !notice && !reason && !inProgress && (
              <button className="primary" onClick={() => request("prepare")}>
                <Play />
                {standalone
                  ? t("تجهيز المهمة للتشغيل", "Prepare task to run")
                  : t("تجهيز التشغيل", "Prepare run")}
              </button>
            )}
            <button
              className="bare"
              title={t("إغلاق", "Close")}
              onClick={() => select("")}
            >
              <X />
            </button>
          </div>
          <div className="grid body">
            <Field
              label={t("العنوان", "Title")}
              value={selected.title}
              on={(title) => update({ title })}
            />
            <Field
              label={t("نقل إلى", "Move to")}
              value={selected.column}
              options={columns.map((c) => [c.id, c.title || c.id])}
              on={(column) => column && request("move", { column })}
            />
            {!guided && (
              <Field
                label={t("المستوى", "Level")}
                value={selected.level}
                options={levels
                  .filter(
                    (_, i) =>
                      i > levels.indexOf(get(selected.parent)?.level) &&
                      cards.every(
                        (c) => c.parent !== id || levels.indexOf(c.level) > i,
                      ),
                  )
                  .map((k) => [k, label(k)])}
                on={(value) => value && update({ level: value })}
              />
            )}
            {!guided && (
              <Field
                label={t("البطاقة الأم", "Parent card")}
                value={selected.parent}
                options={cards
                  .filter(
                    (c) =>
                      !c.tasks?.length &&
                      levels.indexOf(c.level) < levels.indexOf(selected.level),
                  )
                  .map((c) => [c.id, c.title])}
                on={(parent) => update({ parent })}
              />
            )}
          </div>
          <details open={!guided} className="board-more">
            <summary>
              {t("خيارات البطاقة المتقدمة", "Advanced card options")}
            </summary>
            <div className="line body">
              {selected.level !== "subtask" && (
                <button
                  onClick={() =>
                    add(
                      { id: selected.column },
                      levels[levels.indexOf(selected.level) + 1],
                      id,
                    )
                  }
                >
                  <Plus />
                  {t("بطاقة فرعية", "Add child")}
                </button>
              )}
              {parents.has(id) ? (
                <button
                  onClick={() => {
                    focus(id);
                    search("");
                    levelFilter("");
                  }}
                >
                  {t("اعرض البطاقات الفرعية", "Show children")}
                </button>
              ) : (
                <button
                  className="danger"
                  onClick={() => {
                    save({ ...board, cards: cards.filter((c) => c.id !== id) });
                    select("");
                    focus("");
                  }}
                >
                  {t("حذف محلي", "Remove locally")}
                </button>
              )}
            </div>
            {!parents.has(id) && (
              <details className="conditions">
                <summary>
                  {t("ربط سير العمل المحفوظ", "Link saved workflow")}
                </summary>
                <p>
                  {t(
                    "لكل انتقال على البطاقة طلب تشغيل واحد لنفس النسخة عبر المصدرين. احفظ اللوحة وسير العمل أولاً.",
                    "Each transition can request this workflow revision once per card across both sources. Save the board and workflow first.",
                  )}
                </p>
                <div className="line">
                  <button onClick={() => openPage("workflow")}>
                    {t("مراجعة سير العمل", "Review workflow")}
                  </button>
                  {doc.studio?.workflow && (
                    <>
                      <button
                        onClick={() =>
                          request("pin", { workflow: doc.studio.workflow })
                        }
                      >
                        {t("ربط هذه النسخة", "Link this revision")}
                      </button>
                      <button
                        onClick={() =>
                          request("unpin", { workflow: doc.studio.workflow })
                        }
                      >
                        {t("فك الربط", "Unlink")}
                      </button>
                    </>
                  )}
                </div>
              </details>
            )}
            {!parents.has(id) && (
              <details className="conditions">
                <summary>
                  {t(
                    "مهام الخطة والتقسيم والدمج",
                    "Plan tasks, split and merge",
                  )}{" "}
                  · {selected.tasks?.length || 0}
                </summary>
                {plan.phase2.backlog.tasks.map((n: Doc) => (
                  <label key={n.id} className="check row">
                    <input
                      type="checkbox"
                      checked={selected.tasks?.includes(n.id) || false}
                      onChange={() =>
                        update({ tasks: toggle(selected.tasks || [], n.id) })
                      }
                    />
                    <code>{n.id}</code>
                    {n.objective}
                  </label>
                ))}
                {selected.level !== "subtask" && (
                  <div className="line">
                    <Field
                      multi
                      label={t(
                        "عنوان لكل سطر، توزّع المهام بالترتيب",
                        "One title per line, distribute tasks in order",
                      )}
                      value={parts}
                      on={split}
                    />
                    <button
                      onClick={() =>
                        request("split", {
                          titles: parts
                            .split("\n")
                            .map((x) => x.trim())
                            .filter(Boolean),
                        })
                      }
                    >
                      {t("تقسيم", "Split")}
                    </button>
                  </div>
                )}
                {!!siblings.length && (
                  <div className="line">
                    <Field
                      label={t(
                        "دمج مع بطاقة شقيقة",
                        "Merge sibling into this card",
                      )}
                      value={other}
                      options={siblings.map((c) => [c.id, c.title])}
                      on={merge}
                    />
                    <button
                      disabled={!other}
                      onClick={() => request("merge", { other })}
                    >
                      {t("دمج", "Merge")}
                    </button>
                  </div>
                )}
              </details>
            )}
            <details className="conditions">
              <summary>
                GitHub ·{" "}
                {doc.studio?.github?.repo || t("غير مرتبط", "Not connected")}
              </summary>
              <p>
                {t(
                  "فعّل GitHub وحدد مستويات المزامنة، ثم احفظ اللوحة قبل المزامنة. تُقرأ حالة طلب الدمج فقط.",
                  "Enable GitHub, select sync levels and save the board before syncing. Pull request status is read-only.",
                )}
              </p>
              <div className="grid">
                {["issue", "pr"].map((k) => (
                  <Field
                    key={k}
                    label={
                      k === "issue"
                        ? t("رقم التذكرة", "Issue number")
                        : t("رقم طلب الدمج", "PR number")
                    }
                    type="number"
                    value={selected[k]}
                    on={(v) =>
                      update({
                        [k]: v ? Number(v) : undefined,
                        base: undefined,
                      })
                    }
                  />
                ))}
                <Field
                  label="Project V2 item ID"
                  value={selected.item}
                  on={(item) => update({ item, base: undefined })}
                />
                <Field
                  label={t("حالة التذكرة", "Issue state")}
                  options={["open", "closed"]}
                  value={selected.state || "open"}
                  on={(value) => update({ state: value || "open" })}
                />
              </div>
              <label className="check body">
                <input
                  type="checkbox"
                  checked={selected.description !== undefined}
                  onChange={(e) =>
                    update({
                      description: e.target.checked
                        ? (selected.base?.values?.description ?? "")
                        : undefined,
                    })
                  }
                />
                {t("مزامنة وصف التذكرة", "Sync issue description")}
              </label>
              {selected.description !== undefined && (
                <Field
                  multi
                  label={t("وصف التذكرة", "Issue description")}
                  value={selected.description}
                  on={(description) => update({ description })}
                />
              )}
              <button
                className="body"
                disabled={
                  !selected.issue || !syncLevels.includes(selected.level)
                }
                onClick={() => request("sync")}
              >
                {t("مراجعة المزامنة", "Review sync")}
              </button>
              {review && (
                <>
                  {review.pr && (
                    <p>
                      PR #{selected.pr} · {review.pr}
                    </p>
                  )}
                  {Object.keys(review.local).map((k) => {
                    const value = (v: string) =>
                      k === "column" ? (
                        columnName(v)
                      ) : k === "description" ? (
                        <pre dir="auto">{v}</pre>
                      ) : (
                        v
                      );
                    return (
                      <div className="line row" key={k}>
                        <code>{k}</code>
                        <div className="grow">
                          {t("محلي", "Local")} · {value(review.local[k])}
                        </div>
                        <div className="grow">
                          GitHub · {value(review.remote[k])}
                        </div>
                        {review.conflicts.includes(k) ? (
                          <Field
                            label={t("حل التعارض", "Resolve conflict")}
                            options={[
                              ["local", t("المحلي", "Local")],
                              ["remote", "GitHub"],
                            ]}
                            value={choices[k]}
                            on={(v) => {
                              wait(undefined);
                              resolve({ ...choices, [k]: v });
                            }}
                          />
                        ) : (
                          <span className="pill">
                            {review.local[k] === review.remote[k]
                              ? "="
                              : review.local[k] === review.previous[k]
                                ? t("استيراد", "Pull")
                                : t("إرسال", "Push")}
                          </span>
                        )}
                      </div>
                    );
                  })}
                  <button
                    disabled={review.conflicts.some((k: string) => !choices[k])}
                    onClick={() => request("apply", { review, choices })}
                  >
                    {t("تطبيق المزامنة", "Apply sync")}
                  </button>
                </>
              )}
              {pending && (
                <button
                  className="primary body"
                  onClick={() =>
                    request(pending.action, pending.params, id, pending.id)
                  }
                >
                  {pending.action === "sync"
                    ? t("السماح بالقراءة مرة", "Allow read once")
                    : t("السماح بالمزامنة مرة", "Allow sync once")}{" "}
                  · {doc.studio?.github?.repo} #{selected.issue}
                </button>
              )}
            </details>
          </details>
        </section>
      )}
    </fieldset>
  );
}
