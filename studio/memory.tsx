import { useState } from "react";
import { BookOpen, Plus } from "lucide-react";
import { Doc, Field, useStudio } from "./shared";

export function Memory({ run }: { run: Doc }) {
  const { doc, t, edit } = useStudio();
  const memory = doc.studio?.memory ?? {};
  const [origin, select] = useState(""),
    [text, write] = useState(""),
    [targets, choose] = useState<string[]>([]);
  const nodes: Doc[] = run.graph?.nodes ?? doc.studio?.workflow?.nodes ?? [];
  const agents = Array.from(
    new Set<string>([
      ...Object.keys(doc.studio?.agents ?? {}),
      ...nodes.filter((n) => n.kind === "agent").map((n) => n.agent || n.id),
    ]),
  );
  const messages: Doc[] = run.messages ?? [];
  const patch = (values: Doc) =>
    edit((d) => {
      d.studio ??= {};
      d.studio.memory = { ...memory, ...values };
    });
  const decisions: Doc[] = memory.decisions || [];
  const sources = nodes.filter(
    (n) => run.states?.[n.id]?.status === "success" && n.kind === "agent",
  );
  const prepare = (v: string) => {
    select(v);
    choose([]);
    write("");
    if (v.startsWith("message:")) {
      const m = messages[Number(v.split(":")[1])];
      write(m.text);
      choose(m.targets.filter((id: string) => agents.includes(id)));
    } else if (v) {
      const related = new Set([v]);
      for (const id of related)
        for (const edge of run.graph.edges)
          if (edge.source === id && !edge.repair) related.add(edge.target);
      const source = nodes.find((n) => n.id === v)!;
      const result = run.states[v].output;
      write(
        [source.title || v, result?.sha256, result?.reason]
          .filter(Boolean)
          .join(" · "),
      );
      choose(
        agents.filter((a) =>
          nodes.some(
            (n) => n.id !== v && related.has(n.id) && (n.agent || n.id) === a,
          ),
        ),
      );
    }
  };
  function save() {
    patch({
      decisions: [
        ...decisions,
        {
          id: "D-" + crypto.randomUUID().slice(0, 12),
          targets,
          text: text.trim(),
        },
      ],
    });
    prepare("");
  }
  return (
    <details className="box">
      <summary>
        <BookOpen />{" "}
        {t("ذاكرة المشروع والقرارات", "Project memory and decisions")} ·{" "}
        {decisions.length}
      </summary>
      <Field
        label={t("ملخّص خاص بالمشروع", "Private project summary")}
        multi
        value={memory.summary}
        on={(summary) => patch({ summary })}
      />
      <p>
        {t(
          "الملخّص للمشغّل. راجع نص القرار ومستلميه قبل إضافته إلى تعليمات المسودة. ما بتتغيّر النسخة الشغّالة إلا بعد اعتماد التغيير.",
          "The summary stays local. Review the decision and recipients before adding it to draft instructions. Running work keeps its approved version.",
        )}
      </p>
      <Field
        label={t(
          "اقتراح من رسالة أو نتيجة وكيل",
          "Suggest from message or agent result",
        )}
        value={origin}
        options={[
          ...messages.map((m, i) => [
            "message:" + i,
            "#" + (i + 1) + " · @" + m.targets.join(", @"),
          ]),
          ...sources.map((n) => [n.id, n.title || n.id]),
        ]}
        on={prepare}
      />
      <Field
        label={t("القرار للمشاركة", "Decision to share")}
        multi
        value={text}
        on={write}
      />
      <div className="line body">
        {agents.map((a) => (
          <label className="check" key={a}>
            <input
              type="checkbox"
              aria-label={t("مشاركة القرار مع ", "Share decision with ") + a}
              checked={targets.includes(a)}
              onChange={() =>
                choose(
                  targets.includes(a)
                    ? targets.filter((v) => v !== a)
                    : targets.concat(a),
                )
              }
            />
            @{a}
          </label>
        ))}
      </div>
      <button
        className="body"
        onClick={save}
        disabled={!text.trim() || text.length > 4096 || !targets.length}
      >
        <Plus />
        {t("إضافة القرار للمسودة", "Add decision to draft")}
      </button>
      {decisions.map((d) => (
        <div className="row" key={d.id}>
          <small>@{d.targets.join(", @")}</small>
          <p dir="auto">{d.text}</p>
          <button
            onClick={() =>
              patch({ decisions: decisions.filter((x) => x.id !== d.id) })
            }
          >
            {t("إزالة من المسودة", "Remove from draft")}
          </button>
        </div>
      ))}
    </details>
  );
}
