import React, { useState, useRef } from "react";
import {
  Bot,
  ShieldCheck,
  ZoomIn,
  ZoomOut,
  Unlink,
  Trash2,
  GitBranch,
  Link2,
} from "lucide-react";
import {
  Layers,
  Code2,
  BookmarkPlus,
  Library,
  Terminal,
  Globe,
  Plug,
  Github,
  ClipboardCheck,
  ScanEye,
  Maximize,
  Workflow as FlowIcon,
} from "lucide-react";
import { Doc, Field, JsonField, Tags, entries, useStudio } from "./shared";
import { NodePermissions } from "./permissions";
import { ModelField, RefreshModels, resolveSelection } from "./models";
import "./workflow.css";

const kinds = {
  agent: [Bot, "وكيل", "Agent"],
  approval: [ShieldCheck, "موافقة", "Approval"],
  condition: [GitBranch, "شرط", "Condition"],
  group: [Layers, "مجموعة", "Group"],
  code: [Code2, "كود", "Code"],
  review: [ScanEye, "مراجعة", "Review"],
  check: [ClipboardCheck, "فحص", "Check"],
  cli: [Terminal, "CLI", "CLI"],
  api: [Globe, "API", "API"],
  mcp: [Plug, "MCP", "MCP"],
  github: [Github, "GitHub", "GitHub"],
} as const;
type Kind = keyof typeof kinds;
type Step = Doc & { id: string; kind: Kind; x: number; y: number };
type Edge = { source: string; target: string; on?: string; repair?: number };
type Graph = {
  nodes: Step[];
  edges: Edge[];
  parallel?: number;
  failure?: string;
  budget?: number;
  facts?: Doc;
};

const width = 184,
  height = 80;
function position(n: Doc & { id: string; kind: Kind }, i: number): Step {
  return {
    ...n,
    x: n.x ?? 32 + (i % 3) * 256,
    y: n.y ?? 64 + Math.floor(i / 3) * 144,
  };
}

function wire(a: Step, b: { x: number; y: number }) {
  const x = a.x + width,
    y = a.y + height / 2,
    right = b.x,
    bottom = b.y + height / 2;
  if (right - x > 32) {
    const mid = (x + right) / 2;
    return {
      d:
        "M" +
        x +
        " " +
        y +
        " C" +
        mid +
        " " +
        y +
        " " +
        mid +
        " " +
        bottom +
        " " +
        right +
        " " +
        bottom,
      lx: mid,
      ly: (y + bottom) / 2,
    };
  }
  const base = Math.max(y, bottom) + height / 2 + 30;
  return {
    d:
      "M" +
      x +
      " " +
      y +
      " q30 0 30 24 V" +
      (base - 12) +
      " q0 12 -12 12 H" +
      (right - 18) +
      " q-12 0 -12 -12 V" +
      (bottom + 24) +
      " q0 -24 30 -24",
    lx: (x + right) / 2,
    ly: base,
  };
}

function reaches(graph: Graph, from: string, to: string) {
  const seen = new Set([from]);
  for (const id of seen)
    for (const e of graph.edges)
      if (e.source === id && !e.repair) seen.add(e.target);
  return seen.has(to);
}

export function NodeFields({
  node,
  change,
}: {
  node: Doc;
  change: (patch: Doc) => void;
}) {
  const { t, doc, meta } = useStudio();
  const agent = resolveSelection(
    doc.studio?.agents?.[node.agent],
    doc.studio?.agentOverrides?.[node.agent],
  );
  const { host: modelHost, inherited } = resolveSelection(agent, node);
  const { kind, when = {}, github = {} } = node;
  const condition = (p: Doc) => change({ when: { ...when, ...p } });
  const git = (p: Doc) => change({ github: { ...github, ...p } });
  const agents = Object.keys(doc.studio?.agents || {});
  const operation = github.operation || "discover";
  const connectors = ["api", "mcp", "cli"];
  return (
    <>
      <Field
        label={t("اسم الخطوة", "Node title")}
        value={node.title}
        on={(title) => change({ title })}
      />
      {["agent", "approval", "review"].includes(kind) && (
        <>
          {!node.promptId && (
            <Field
              label={t("التعليمات", "Prompt")}
              multi
              value={node.prompt}
              on={(prompt) => change({ prompt: prompt || undefined })}
            />
          )}
          <Field
            label={t("الوكيل المكلّف", "Assigned agent")}
            options={agents}
            value={node.agent}
            on={(agent) =>
              change({
                agent: agent || undefined,
                ...(!node.host && kind === "agent" ? { model: undefined } : {}),
              })
            }
          />
          {kind !== "approval" && (
            <>
              <Field
                label={t("قالب التعليمات", "Prompt template")}
                options={entries(doc.studio?.prompts).map(([id, p]) => [
                  id,
                  p.title || id,
                ])}
                value={node.promptId}
                on={(promptId) => change({ promptId: promptId || undefined })}
              />
              {(node.promptId || node.agent || node.prompt?.includes("{{")) && (
                <JsonField
                  label={t("المتغيرات", "Variables")}
                  value={node.variables}
                  on={(variables) => change({ variables })}
                />
              )}
            </>
          )}
        </>
      )}
      {kind === "agent" && (
        <>
          <Field
            label={t("المشغّل", "Host")}
            ltr
            options={meta.modelHosts}
            value={node.host}
            on={(host) => change({ host: host || undefined, model: undefined })}
          />
          {modelHost && (
            <>
              <ModelField
                host={modelHost}
                value={node.model}
                inherited={inherited}
                on={(model) => change({ model: model || undefined })}
              />
              <RefreshModels />
            </>
          )}
          <Tags
            label={t("مسارات الملفات", "Paths")}
            value={node.paths || []}
            on={(paths) => change({ paths })}
          />
          <Field
            label={t("التوكنز", "Tokens")}
            type="number"
            value={node.tokens}
            on={(v) => change({ tokens: v ? +v : undefined })}
          />
          <Tags
            label={t("الوكلاء البدلاء", "Fallback agents")}
            value={node.fallback || []}
            on={(fallback) => change({ fallback })}
          />
        </>
      )}
      {kind === "condition" && (
        <>
          <Field
            label={t("الحقل", "Fact")}
            ltr
            hint="qa.complete"
            value={when.field}
            on={(field) => condition({ field })}
          />
          <Field
            label={t("المقارنة", "Operator")}
            value={when.op || "eq"}
            options={[
              "eq",
              "ne",
              "gt",
              "gte",
              "lt",
              "lte",
              "contains",
              "exists",
            ]}
            on={(op) => condition({ op: op || "eq" })}
          />
          {when.op !== "exists" && (
            <JsonField
              label={t("القيمة (JSON)", "Value (JSON)")}
              value={when.value}
              on={(value) => condition({ value })}
            />
          )}
        </>
      )}
      {kind === "check" && (
        <>
          <Field
            label={t("المرحلة", "Phase")}
            value={node.phase || "pre"}
            options={["pre", "post"]}
            on={(phase) => change({ phase: phase || "pre", check: undefined })}
          />
          <Field
            label={t("فحص محدد", "Check ID")}
            value={node.check}
            options={(doc.studio?.checks || [])
              .filter((c: Doc) => c.stage === (node.phase || "pre"))
              .map((c: Doc) => c.id)}
            on={(check) => change({ check: check || undefined })}
          />
        </>
      )}
      {kind === "github" && (
        <>
          <Field
            label={t("العملية", "Operation")}
            value={operation}
            options={["discover", "push", "pr", "merge", "verify"]}
            on={(operation) => git({ operation: operation || "discover" })}
          />
          {operation !== "discover" && (
            <>
              <Field
                label={t("الفرع", "Branch")}
                ltr
                value={github.branch}
                on={(branch) => git({ branch })}
              />
              <Field
                label="Head SHA"
                ltr
                value={github.head}
                on={(head) => git({ head })}
              />
            </>
          )}
          {operation === "pr" && (
            <>
              <Field
                label={t("عنوان الطلب", "PR title")}
                value={github.title}
                on={(title) => git({ title })}
              />
              <Field
                label={t("الوصف", "Description")}
                multi
                value={github.body}
                on={(body) => git({ body })}
              />
            </>
          )}
          {["merge", "verify"].includes(operation) && (
            <>
              <Field
                label={t("رقم الطلب", "PR number")}
                type="number"
                value={github.number}
                on={(v) => git({ number: +v })}
              />
              <Field
                label="Base SHA"
                ltr
                value={github.base_sha}
                on={(base_sha) => git({ base_sha })}
              />
              <Field
                label="Candidate SHA"
                ltr
                value={github.candidate}
                on={(candidate) => git({ candidate })}
              />
            </>
          )}
          {["pr", "merge", "verify"].includes(operation) && (
            <label className="check">
              <input
                type="checkbox"
                checked={!!github.release}
                onChange={(e) => git({ release: e.target.checked })}
              />
              {t("إصدار للفرع الرئيسي", "Release to primary")}
            </label>
          )}
        </>
      )}
      {connectors.includes(kind) && (
        <Field
          ltr
          label={t("معرّف الموصل", "Connector ID")}
          value={node.connector}
          on={(connector) => change({ connector })}
        />
      )}
      {kind === "code" && (
        <>
          <Field
            label={t("اللغة", "Language")}
            value={node.language || "python"}
            options={["python", "javascript"]}
            on={(language) => change({ language: language || "python" })}
          />
          <Field
            label={t("الكود", "Code")}
            multi
            ltr
            value={node.code}
            hint={
              node.language === "javascript"
                ? "return {total:data.x}"
                : "output = {'total': data['x']}"
            }
            on={(code) => change({ code })}
          />
          <small>
            {t(
              "المدخل المحلي data ونتائج الخطوات السابقة inputs.",
              "Read local input from data and previous results from inputs.",
            )}
          </small>
        </>
      )}
      {(kind === "code" || connectors.includes(kind)) && (
        <JsonField
          label={t("المدخلات", "Input")}
          value={node.input}
          on={(input) => change({ input })}
        />
      )}
      {kind !== "group" && (
        <>
          <Field
            label={t("المحاولات", "Attempts")}
            hint="1–3"
            type="number"
            value={node.attempts}
            on={(v) => change({ attempts: v ? +v : undefined })}
          />
          <Field
            label={t("عند الفشل", "On failure")}
            options={["manual", "retry"]}
            value={node.failure}
            on={(failure) => change({ failure: failure || undefined })}
          />
          <NodePermissions node={node} change={change} />
        </>
      )}
    </>
  );
}

export function Workflow() {
  const { doc, t, edit, plan } = useStudio();
  const [selected, select] = useState("");
  const [zoom, setZoom] = useState(1);
  const [drag, move] = useState<Step>();
  const [output, connectFrom] = useState("");
  const [cursor, point] = useState<{ x: number; y: number }>();
  const [target, aim] = useState("");
  const [route, via] = useState("success");
  const [limit, bound] = useState("1");
  const view = useRef<HTMLDivElement>(null);
  const [path, navigate] = useState<string[]>([]);
  const trail: Step[] = [];
  let raw = doc.studio?.workflow;
  for (const id of path) {
    const group =
      Array.isArray(raw?.nodes) &&
      raw.nodes.find((n: Step) => n?.id === id && n.kind === "group");
    if (!group) break;
    trail.push(group);
    raw = group.graph;
  }
  function enter(next: string[]) {
    navigate(next);
    select("");
    aim("");
    connectFrom("");
    view.current?.scrollTo(0, 0);
  }
  if (
    !Array.isArray(raw?.nodes ?? []) ||
    !Array.isArray(raw?.edges ?? []) ||
    raw?.nodes?.some((n: Step) => !n?.id || !Object.hasOwn(kinds, n.kind)) ||
    raw?.edges?.some((e: Edge) => !e?.source || !e.target)
  ) {
    return (
      <section role="alert">
        {t(
          "تعذّر قراءة المخطط. راجع تعريف الخطوات والتوصيلات.",
          "Cannot read workflow. Check the node and edge definitions.",
        )}
        {trail.length > 0 && (
          <button onClick={() => enter([])}>
            {t("سير العمل الرئيسي", "Root workflow")}
          </button>
        )}
      </section>
    );
  }
  const graph: Graph = {
    ...raw,
    nodes: (raw?.nodes || []).map(position),
    edges: raw?.edges || [],
  };
  const nodes = graph.nodes.map((n) => (n.id === drag?.id ? drag : n));
  const get = (id: string) => nodes.find((n) => n.id === id);
  const node = graph.nodes.find((n) => n.id === selected);
  const routes: Record<string, string> = {
    success: t("نجاح", "Success"),
    failure: t("فشل", "Failure"),
    always: t("دائماً", "Always"),
    yes: t("نعم", "Yes"),
    no: t("لا", "No"),
  };
  const reverse = target && reaches(graph, target, selected);
  const size = {
    width: Math.max(440, ...nodes.map((n) => n.x + width + 96)),
    height: Math.max(300, ...nodes.map((n) => n.y + height + 108)),
  };
  function fit() {
    const frame = view.current!;
    setZoom(
      Math.min(
        1,
        frame.clientWidth / size.width,
        frame.clientHeight / size.height,
      ),
    );
    frame.scrollTo(0, 0);
  }
  function choose(n: Step) {
    if (n.id !== selected) {
      via(n.kind === "condition" ? "yes" : "success");
      aim("");
      bound("1");
    }
    select(n.id);
    connectFrom("");
  }
  function link(source: string, target: string) {
    if (!source || !target || source === target) return;
    const back = reaches(graph, target, source);
    const on = back
      ? get(source)?.kind === "condition"
        ? "no"
        : "failure"
      : route;
    if (!graph.edges.some((e) => e.source === source && e.target === target)) {
      update({
        ...graph,
        edges: [
          ...graph.edges,
          {
            source,
            target,
            on,
            ...(back
              ? { repair: Number.isInteger(+limit) && +limit > 0 ? +limit : 1 }
              : {}),
          },
        ],
      });
    }
    connectFrom("");
    aim("");
  }
  function start(e: React.PointerEvent<HTMLButtonElement>, n: Step) {
    if (e.button !== 0) return;
    choose(n);
    const originX = e.clientX,
      originY = e.clientY;
    const card = e.currentTarget;
    card.setPointerCapture(e.pointerId);
    function locate(p: PointerEvent) {
      const snap = (x: number) => Math.max(32, Math.round(x / 8) * 8);
      return {
        ...n,
        x: snap(n.x + (p.clientX - originX) / zoom),
        y: snap(n.y + (p.clientY - originY) / zoom),
      };
    }
    card.onpointermove = (p) => move(locate(p));
    card.onlostpointercapture = () => {
      move(undefined);
      card.onpointermove = card.onpointerup = null;
    };
    card.onpointerup = (p) => {
      if (Math.hypot(p.clientX - originX, p.clientY - originY) > 3)
        patch(n.id, locate(p));
    };
  }
  function update(next: Graph) {
    edit((d) => {
      d.studio ??= {};
      if (!trail.length) {
        d.studio.workflow = next;
        return;
      }
      let parent = d.studio.workflow;
      for (const group of trail) {
        const current = parent.nodes.find((n: Step) => n.id === group.id);
        if (group === trail.at(-1)) current.graph = next;
        else parent = current.graph;
      }
    });
  }
  function remove(next: Graph) {
    // Repairs must still lead to an ancestor after a path is removed.
    update({
      ...next,
      edges: next.edges.filter(
        (e) => !e.repair || reaches(next, e.target, e.source),
      ),
    });
  }
  function add(kind: Kind, template?: Doc) {
    const [, ar, en] = kinds[kind];
    let i = 1;
    while (graph.nodes.some((n) => n.id === kind + "-" + i)) i++;
    const defaults =
      kind === "group"
        ? { graph: { nodes: [], edges: [] } }
        : kind === "code"
          ? { language: "python" }
          : {};
    const initial = {
      title: t(ar, en),
      ...defaults,
      ...structuredClone(template),
      id: kind + "-" + i,
      kind,
      x: undefined,
      y: undefined,
    };
    let slot = 0,
      item = position(initial, slot);
    while (
      nodes.some(
        (n) =>
          Math.abs(n.x - item.x) < width + 32 &&
          Math.abs(n.y - item.y) < height + 32,
      )
    )
      item = position(initial, ++slot);
    update({ ...graph, nodes: [...graph.nodes, item] });
    choose(item);
    requestAnimationFrame(() =>
      view.current?.scrollTo({
        left: item.x * zoom - 32,
        top: item.y * zoom - 64,
      }),
    );
  }
  function patch(id: string, values: Doc) {
    update({
      ...graph,
      nodes: graph.nodes.map((n) => (n.id === id ? { ...n, ...values } : n)),
    });
  }
  function save(template: Doc) {
    edit((d) => {
      const elements = (d.studio.elements ??= {});
      let id = template.id,
        index = 1;
      while (Object.hasOwn(elements, id)) id = template.id + "-" + ++index;
      const { x, y, ...element } = template;
      elements[id] = { ...structuredClone(element), id };
    });
  }
  return (
    <section className="wf">
      {!trail.length && raw?.factoryVersion === 1 && plan?.factoryWorkflow && (
        <div className="note">
          <p>
            {t(
              "بعد تعديل المتطلبات، أعد توليد الخطوات وراجعها. سيستبدل هذا تعديلات الخطوات اليدوية في المسودة.",
              "After editing requirements, regenerate and review the steps. This replaces manual step changes in this draft.",
            )}
          </p>
          <button
            type="button"
            onClick={() => {
              update({
                ...graph,
                nodes: plan.factoryWorkflow.nodes,
                edges: plan.factoryWorkflow.edges,
                budget: plan.factoryWorkflow.budget,
              });
              enter([]);
            }}
          >
            {t("تحديث الخطوات من المتطلبات", "Refresh steps from requirements")}
          </button>
        </div>
      )}
      {!trail.length && (
        <details className="wf-settings">
          <summary>{t("إعدادات سير العمل", "Workflow settings")}</summary>
          <div className="grid">
            <Field
              label={t("حد التوازي", "Parallel limit")}
              hint="1–8"
              type="number"
              value={graph.parallel}
              on={(v) => update({ ...graph, parallel: v ? +v : undefined })}
            />
            <Field
              label={t("سقف التوكنز", "Token budget")}
              type="number"
              value={graph.budget}
              on={(v) => update({ ...graph, budget: v ? +v : undefined })}
            />
            <Field
              label={t("سياسة الفشل", "Failure policy")}
              options={["stop", "continue"]}
              value={graph.failure || "stop"}
              on={(v) => update({ ...graph, failure: v || "stop" })}
            />
            <JsonField
              label={t("الحقائق", "Facts")}
              value={graph.facts}
              on={(facts) => update({ ...graph, facts })}
            />
          </div>
          <button
            disabled={!graph.nodes.length}
            onClick={() =>
              save({
                id: "workflow",
                kind: "group",
                title: t("سير العمل", "Workflow"),
                graph,
              })
            }
          >
            <Library />
            {t("حفظ سير العمل كعنصر", "Save workflow as element")}
          </button>
        </details>
      )}
      {trail.length > 0 && (
        <div className="line wf-tools">
          <button className="bare" onClick={() => enter([])}>
            {t("سير العمل الرئيسي", "Root workflow")}
          </button>
          {trail.map((g, i) => (
            <button
              key={i}
              disabled={i === trail.length - 1}
              onClick={() => enter(path.slice(0, i + 1))}
            >
              {g.title || g.id}
            </button>
          ))}
        </div>
      )}
      <div className="line wf-tools wf-palette">
        {(Object.keys(kinds) as Kind[]).map((kind) => {
          const [Icon, ar, en] = kinds[kind];
          return (
            <button
              key={kind}
              data-kind={kind}
              aria-label={t("إضافة " + ar, "Add " + en.toLowerCase())}
              onClick={() => add(kind)}
            >
              <Icon />
              {t(ar, en)}
            </button>
          );
        })}
      </div>
      {entries(doc.studio?.elements).length > 0 && (
        <div className="line wf-tools">
          <Library />
          {entries(doc.studio.elements).map(
            ([id, n]) =>
              n &&
              Object.hasOwn(kinds, n.kind) && (
                <button key={id} onClick={() => add(n.kind, n)}>
                  {t("إدراج ", "Insert ")}
                  {n.title || id}
                </button>
              ),
          )}
        </div>
      )}
      <div className="wf-layout">
        <div>
          <div
            dir="ltr"
            className="wf-view"
            ref={view}
            onKeyDown={(e) => {
              if (e.key === "Escape") connectFrom("");
            }}
          >
            {!nodes.length && (
              <div className="wf-blank" dir={t("rtl", "ltr")}>
                <FlowIcon />
                <h3>{t("ابدأ بخطوة", "Add your first node")}</h3>
                <p>
                  {t(
                    "اختر نوع الخطوة من الشريط أعلاه.",
                    "Pick a node type from the toolbar above.",
                  )}
                </p>
              </div>
            )}
            <div
              style={{
                width: size.width * zoom,
                height: size.height * zoom,
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  ...size,
                  transform: "scale(" + zoom + ")",
                  transformOrigin: "0 0",
                  position: "relative",
                }}
              >
                <svg className="wf-wires" aria-hidden="true">
                  {graph.edges.map((e, i) => {
                    const a = get(e.source),
                      b = get(e.target);
                    if (!a || !b) return null;
                    const { d, lx, ly } = wire(a, b);
                    const color = ["failure", "no"].includes(e.on || "")
                      ? "#b64e37"
                      : "#157861";
                    return (
                      <g key={i}>
                        <path
                          d={d}
                          fill="none"
                          stroke={color}
                          strokeWidth={2}
                          strokeDasharray={e.repair ? "5 3" : ""}
                        />
                        <text x={lx} y={ly + 4} fill={color}>
                          {routes[e.on || "success"]}
                          {e.repair ? " ×" + e.repair : ""}
                        </text>
                      </g>
                    );
                  })}
                  {cursor && get(output) && (
                    <path
                      d={wire(get(output)!, cursor).d}
                      stroke="#3577bb"
                      fill="none"
                      strokeDasharray="4 3"
                    />
                  )}
                </svg>
                {nodes.map((n) => {
                  const [Icon, ar, en] = kinds[n.kind];
                  const title = n.title || n.id;
                  return (
                    <div
                      key={n.id}
                      className="wf-node"
                      data-node={n.id}
                      data-kind={n.kind}
                      style={{ left: n.x, top: n.y, width, height }}
                    >
                      <button
                        className="wf-card"
                        aria-label={title}
                        aria-pressed={selected === n.id}
                        onPointerDown={(e) => start(e, n)}
                        onClick={() => choose(n)}
                        onKeyDown={(e) => {
                          if (!e.key.startsWith("Arrow")) return;
                          e.preventDefault();
                          patch(n.id, {
                            x: Math.max(
                              32,
                              n.x +
                                (e.key === "ArrowRight"
                                  ? 16
                                  : e.key === "ArrowLeft"
                                    ? -16
                                    : 0),
                            ),
                            y: Math.max(
                              32,
                              n.y +
                                (e.key === "ArrowDown"
                                  ? 16
                                  : e.key === "ArrowUp"
                                    ? -16
                                    : 0),
                            ),
                          });
                        }}
                      >
                        <span className="icon">
                          <Icon />
                        </span>
                        <span className="grow">
                          <small>
                            {n.title === t(ar, en) ? n.id : t(ar, en)}
                          </small>
                          <strong dir="auto">{title}</strong>
                        </span>
                      </button>
                      <button
                        className="wf-port wf-in"
                        disabled={!output || output === n.id}
                        aria-label={t("مدخل ", "Input of ") + title}
                        onClick={() => link(output, n.id)}
                      />
                      <button
                        className="wf-port wf-out"
                        aria-pressed={output === n.id}
                        aria-label={t("مخرج ", "Output of ") + title}
                        onClick={(e) => {
                          if (!e.detail) {
                            choose(n);
                            connectFrom(output === n.id ? "" : n.id);
                          }
                        }}
                        onPointerDown={(e) => {
                          choose(n);
                          connectFrom(output === n.id ? "" : n.id);
                          e.currentTarget.setPointerCapture(e.pointerId);
                        }}
                        onPointerMove={(e) => {
                          if (!e.currentTarget.hasPointerCapture(e.pointerId))
                            return;
                          const bounds =
                            e.currentTarget.getBoundingClientRect();
                          point({
                            x:
                              n.x +
                              width +
                              (e.clientX - bounds.left - bounds.width / 2) /
                                zoom,
                            y:
                              n.y +
                              (e.clientY - bounds.top - bounds.height / 2) /
                                zoom,
                          });
                        }}
                        onPointerUp={(e) => {
                          const id = document
                            .elementFromPoint(e.clientX, e.clientY)
                            ?.closest<HTMLElement>("[data-node]")?.dataset.node;
                          if (id) link(n.id, id);
                          point(undefined);
                        }}
                        onPointerCancel={() => {
                          point(undefined);
                          connectFrom("");
                        }}
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
          <div className="line wf-tools">
            <button
              aria-label={t("تصغير", "Zoom out")}
              disabled={zoom <= 0.5}
              onClick={() => setZoom(zoom - 0.125)}
            >
              <ZoomOut />
            </button>
            <button onClick={() => setZoom(1)}>
              {Math.round(zoom * 100)}%
            </button>
            <button
              aria-label={t("تكبير", "Zoom in")}
              disabled={zoom >= 2}
              onClick={() => setZoom(zoom + 0.125)}
            >
              <ZoomIn />
            </button>
            <button aria-label={t("احتواء الكل", "Fit to view")} onClick={fit}>
              <Maximize />
            </button>
            <small className="grow" role="status">
              {output
                ? t("اختر مدخل الخطوة التالية", "Choose a target input")
                : t(
                    "اسحب الخطوة أو حرّكها بالأسهم",
                    "Drag a node or use the arrow keys",
                  )}
            </small>
          </div>
        </div>
        <div key={selected} className="wf-panel">
          {node ? (
            <>
              <div className="line">
                <code className="grow">{node.id}</code>
                <button
                  className="danger"
                  aria-label={t("حذف الخطوة", "Delete node")}
                  onClick={() => {
                    remove({
                      ...graph,
                      nodes: graph.nodes.filter((n) => n.id !== selected),
                      edges: graph.edges.filter(
                        (e) => e.source !== selected && e.target !== selected,
                      ),
                    });
                    select("");
                    connectFrom("");
                  }}
                >
                  <Trash2 />
                </button>
              </div>
              {node.kind === "group" && (
                <button
                  className="primary"
                  onClick={() => enter([...trail.map((g) => g.id), node.id])}
                >
                  <Layers />
                  {t("فتح المجموعة", "Open group")}
                </button>
              )}
              <NodeFields
                key={node.id}
                node={node}
                change={(p) => patch(node.id, p)}
              />
              <button onClick={() => save(node)}>
                <BookmarkPlus />
                {t("حفظ كعنصر", "Save as element")}
              </button>
              <h3>{t("التوصيلات", "Connections")}</h3>
              {graph.edges.map(
                (e, i) =>
                  e.source === selected && (
                    <div key={i} className="line">
                      <span className="grow">
                        {routes[e.on || "success"]} ·{" "}
                        {get(e.target)?.title || e.target}
                        {e.repair ? " ×" + e.repair : ""}
                      </span>
                      <button
                        aria-label={
                          t("قطع الاتصال مع ", "Disconnect ") + e.target
                        }
                        onClick={() =>
                          remove({
                            ...graph,
                            edges: graph.edges.filter((x) => x !== e),
                          })
                        }
                      >
                        <Unlink />
                      </button>
                    </div>
                  ),
              )}
              <Field
                label={t("المسار", "Route")}
                options={Object.entries(routes)}
                value={route}
                on={(x) => via(x || "success")}
              />
              <Field
                label={t("توصيل إلى", "Connect to")}
                options={nodes
                  .filter(
                    (n) =>
                      n.id !== selected &&
                      !graph.edges.some(
                        (e) => e.source === selected && e.target === n.id,
                      ),
                  )
                  .map((n) => [n.id, (n.title || n.id) + " · " + n.id])}
                value={target}
                on={aim}
              />
              {reverse && (
                <Field
                  label={t("حد الإصلاح", "Repair limit")}
                  value={limit}
                  on={bound}
                  type="number"
                />
              )}
              <button
                disabled={
                  !target ||
                  !!(reverse && (!Number.isInteger(+limit) || +limit < 1))
                }
                onClick={() => link(selected, target)}
              >
                <Link2 />
                {t("توصيل", "Connect")}
              </button>
              <small>
                {t(
                  "للتوازي أو الدمج، وصّل أكثر من خطوة بنفس المخرج أو المدخل.",
                  "Connect several nodes to one output to run in parallel, or to one input to join.",
                )}
              </small>
            </>
          ) : (
            <>
              <h3>{t("خصائص الخطوة", "Node settings")}</h3>
              <p>
                {t(
                  "اختر خطوة لتعديلها. اسحب من المخرج إلى مدخل خطوة أخرى أو حدّد وجهة من قسم التوصيلات.",
                  "Select a node to edit it. Drag from its output to another input or choose a destination under Connections.",
                )}
              </p>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
