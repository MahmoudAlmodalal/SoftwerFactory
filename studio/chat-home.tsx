import { Factory } from "./factory";
import { useRef, useState } from "react";
import {
  Check,
  CheckCircle2,
  ClipboardCopy,
  Columns3,
  FileText,
  MessageSquare,
  Play,
  ChevronDown,
  ChevronUp,
  ArrowUpLeft,
  ArrowUpRight,
} from "lucide-react";
import { Doc, useStudio } from "./shared";
import { uid, useProjectBoard, inProgressColumn } from "./board-data";
import "./chat-home.css";

type HomeProps = { direct: boolean; change: (value: boolean) => void };
export function HomeBar({ direct, change }: HomeProps) {
  const { t, state, go } = useStudio();
  return (
    <div className="line home-bar">
      <div
        className="home-modes"
        role="group"
        aria-label={t("طريقة العمل", "Work mode")}
      >
        <button aria-pressed={!direct} onClick={() => change(false)}>
          <MessageSquare />
          {t("مع الوكيل", "Agent chat")}
        </button>
        <button aria-pressed={direct} onClick={() => change(true)}>
          <Play />
          {t("تشغيل مباشر", "Direct run")}
        </button>
      </div>
      <button className="bare" onClick={() => go(state.draft ? 11 : 1)}>
        <FileText />
        {state.draft
          ? t("مراجعة المسودة", "Review draft")
          : t("بيانات المشروع", "Project details")}
      </button>
    </div>
  );
}

// Hand off only a reference. The chat agent reads the current card from the
// shared document and can check it has not changed since the user copied it.
function chatRequest(state: Doc, id: string, ar: boolean) {
  const project = JSON.stringify(state.path || state.project);
  const ref = id + " · " + state.etag.slice(0, 12);
  return ar
    ? "نفّذ آخر بطاقة نقلتها في مشروع " +
        project +
        " من مسودة AgentC (مرجع البطاقة والنسخة " +
        ref +
        "). راجع المتطلبات ونطاق الملفات واختبر النتيجة. تأكد من تطابق المرجع قبل العمل."
    : "Implement the last card I moved in project " +
        project +
        " from the AgentC draft (card ID and etag prefix " +
        ref +
        "). Verify this reference first, check the requirements and file scope, then test the result.";
}

export function ChatHome({ ready }: { ready: boolean }) {
  const { t, doc, state, plan, openPage, send } = useStudio();
  const board = useProjectBoard();
  const textKey = "studio-request:" + state.workspace;
  const [text, setText] = useState(() => sessionStorage.getItem(textKey) || "");
  function write(value: string) {
    setText(value);
    if (value) sessionStorage.setItem(textKey, value);
    else sessionStorage.removeItem(textKey);
  }
  const receipt = useRef<HTMLElement>(null);
  const [expanded, expand] = useState(false);
  const [copyState, announce] = useState<{ etag: string; status: string }>();
  const [error, warn] = useState("");
  const [pending, wait] = useState(false);
  const ar = t("ar", "en") === "ar";
  const Arrow = ar ? ArrowUpLeft : ArrowUpRight;
  const doing = board.columns.find(inProgressColumn);
  const current = board.cards.find(
    (c) => c.id === board.lastMoved && c.column === doing?.id,
  );
  const stored = state.doc.studio?.board;
  const active =
    current &&
    stored?.lastMoved === current.id &&
    JSON.stringify(stored) === JSON.stringify(board)
      ? current
      : undefined;
  const copied =
    active && copyState?.etag === state.etag ? copyState?.status : "";
  const taskText = text.trim();
  const disabled = !ready || pending;
  const tasks = new Map<string, Doc>(
    plan.phase2.backlog.tasks.map((task: Doc) => [task.id, task]),
  );
  const features = new Map<string, Doc>(
    plan.phase2.backlog.features.map((feature: Doc) => [feature.id, feature]),
  );
  const parents = new Set(board.cards.map((c) => c.parent));
  const choices = board.cards.filter((c) => {
    if (
      c.id === active?.id ||
      parents.has(c.id) ||
      !["task", "subtask"].includes(c.level)
    )
      return false;
    const column = board.columns.find((col) => col.id === c.column);
    if (
      !column ||
      column.id === "done" ||
      column.status === "Done" ||
      c.state === "closed"
    )
      return false;
    return (
      !c.tasks?.length ||
      (c.tasks.length === 1 && tasks.get(c.tasks[0])?.role === "Developer")
    );
  });
  async function copy(card: Doc, snapshot: Doc = state) {
    try {
      await navigator.clipboard.writeText(chatRequest(snapshot, card.id, ar));
      announce({ etag: snapshot.etag, status: "copied" });
    } catch {
      announce({ etag: snapshot.etag, status: "manual" });
    }
    requestAnimationFrame(() =>
      receipt.current?.scrollIntoView({ block: "nearest" }),
    );
  }
  async function prepare(card?: Doc) {
    if (disabled || !doing || doing.local || (!card && !taskText)) return;
    if (
      JSON.stringify(doc) !== JSON.stringify(state.doc) &&
      !confirm(
        t(
          "حفظ تعديلات المشروع الحالية مع المهمة كمسودة مشتركة؟",
          "Save current edits with the task in the shared draft?",
        ),
      )
    )
      return;
    wait(true);
    warn("");
    announce(undefined);
    try {
      const title = taskText.split("\n")[0].slice(0, 100);
      const next = card ||
        board.cards.find(
          (c) =>
            c.level === "task" &&
            !c.tasks?.length &&
            !parents.has(c.id) &&
            c.column === doing.id &&
            (c.description || c.title) === taskText,
        ) || {
          id: uid(),
          title,
          ...(taskText !== title ? { description: taskText } : {}),
          level: "task",
          tasks: [],
          parent: "",
        };
      const item: Doc = { ...next, column: doing.id };
      const cards = board.cards.some((c) => c.id === item.id)
        ? board.cards.map((c) => (c.id === item.id ? item : c))
        : [...board.cards, item];
      const nextBoard = { ...board, cards, lastMoved: item.id };
      const candidate = { ...doc, studio: { ...doc.studio, board: nextBoard } };
      const result = await send("draft", { doc: candidate }, true);
      if (
        !result ||
        !result.draft ||
        result.stale ||
        JSON.stringify(result.doc.studio?.board) !== JSON.stringify(nextBoard)
      ) {
        warn(
          t(
            "تعذّر تأكيد حفظ المهمة. راجع التعديلات قبل المحاولة مجددًا.",
            "Could not confirm the task was saved. Review changes before retrying.",
          ),
        );
        return;
      }
      if (!card) write("");
      await copy(item, result);
    } finally {
      wait(false);
    }
  }
  const manual = !!doing && !doing.local;
  const action = t("حفظ ونسخ الطلب", "Save and copy request");
  return (
    <div className="chat-home">
      {active && (
        <section className="handoff-ready" role="status" ref={receipt}>
          <CheckCircle2 />
          <div className="grow">
            <b>
              {copied === "copied"
                ? t(
                    "تم نسخ الطلب. الصقه في محادثة الوكيل.",
                    "Request copied. Paste it into agent chat.",
                  )
                : t("المهمة جاهزة للمحادثة", "Ready for agent chat")}
            </b>
            <div dir="auto">{active.title}</div>
            {copied === "manual" ? (
              <>
                <small>
                  {t(
                    "تعذّر النسخ التلقائي. حدّد النص وانسخه يدويًا.",
                    "Automatic copy failed. Select the text and copy it manually.",
                  )}
                </small>
                <textarea
                  readOnly
                  dir="auto"
                  aria-label={t("نص الطلب", "Request text")}
                  onFocus={(e) => e.target.select()}
                  value={chatRequest(state, active.id, ar)}
                />
              </>
            ) : (
              <small>
                {t(
                  "أو اكتب في محادثة المشروع «نفّذ آخر بطاقة نقلتها».",
                  "Or say “Implement the last card I moved” in the project chat.",
                )}
              </small>
            )}
          </div>
          <button onClick={() => copy(active)}>
            {copied === "copied" ? <Check /> : <ClipboardCopy />}
            {t("نسخ الطلب", "Copy request")}
          </button>
        </section>
      )}
      {manual ? (
        <section className="chat-compose">
          <h2>{t("شو بدك الوكيل ينجز؟", "What should the agent do?")}</h2>
          <p>
            {t(
              "اكتب طلبك أو اختر مهمة من القائمة. بنجهّز البطاقة ونحفظها في مسودة المشروع.",
              "Describe the change or pick a task below. Studio prepares the card in your project draft.",
            )}
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void prepare();
            }}
          >
            <textarea
              dir={text ? "auto" : t("rtl", "ltr")}
              aria-label={t("طلب جديد", "New request")}
              placeholder={t(
                "مثلاً، حسّن البحث وأضف اختبارًا للنتائج الفارغة",
                "For example, improve search and test empty results",
              )}
              rows={3}
              value={text}
              disabled={pending}
              maxLength={4000}
              onChange={(e) => write(e.target.value)}
              onKeyDown={(e) => {
                if (
                  (e.ctrlKey || e.metaKey) &&
                  e.key === "Enter" &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  void prepare();
                }
              }}
            />
            <div className="line">
              <small className="grow">
                {t(
                  "الصق الطلب في المحادثة لبدء العمل.",
                  "Paste the request in chat to start work.",
                )}
              </small>
              <button className="primary" disabled={disabled || !taskText}>
                {pending ? t("جاري الحفظ…", "Saving…") : action}
                <Arrow />
              </button>
            </div>
          </form>
          <Factory
            key={state.workspace + taskText}
            goal={taskText}
            disabled={disabled}
          />
        </section>
      ) : (
        <section>
          <h3>{t("استخدم لوحة المهام", "Use your board")}</h3>
          <p>
            {t(
              "اللوحة تستخدم أعمدة مخصّصة أو أتمتة للنقل. افتحها لمراجعة قواعدها قبل نقل البطاقات.",
              "This board uses custom columns or transition rules. Open it to review the rules before moving cards.",
            )}
          </p>
          <button onClick={() => openPage("board")}>
            <Columns3 />
            {t("فتح اللوحة", "Open board")}
          </button>
        </section>
      )}
      {error && (
        <p role="alert" className="note err">
          {error}
        </p>
      )}
      {manual && choices.length > 0 && (
        <section className="chat-choices">
          <div className="line">
            <h3 className="grow">
              {t("مهام المشروع", "Project tasks")}{" "}
              <span className="pill">{choices.length}</span>
            </h3>
            <button className="bare" onClick={() => openPage("board")}>
              <Columns3 />
              {t("فتح اللوحة", "Open board")}
            </button>
          </div>
          {choices.slice(0, expanded ? undefined : 3).map((c) => {
            const task = tasks.get(c.tasks?.[0]);
            const feature = task && features.get(task.feature);
            const name =
              feature && c.title === task?.objective ? feature.title : c.title;
            return (
              <div className="quick-task" key={c.id}>
                <div className="grow">
                  <b dir="auto">{name}</b>
                  {(task?.acceptance || c.description) && (
                    <small dir="auto">
                      {task?.acceptance || c.description}
                    </small>
                  )}
                </div>
                <button
                  onClick={() => prepare(c)}
                  disabled={disabled}
                  title={action}
                  aria-label={action + " · " + name}
                >
                  <ClipboardCopy />
                  {t("تجهيز ونسخ", "Prepare and copy")}
                </button>
              </div>
            );
          })}
          {choices.length > 3 && (
            <button
              className="bare expand-tasks"
              aria-expanded={expanded}
              onClick={() => expand(!expanded)}
            >
              {expanded ? <ChevronUp /> : <ChevronDown />}
              {expanded
                ? t("عرض أقل", "Show fewer")
                : t("عرض كل المهام", "Show all tasks")}
            </button>
          )}
        </section>
      )}
    </div>
  );
}
