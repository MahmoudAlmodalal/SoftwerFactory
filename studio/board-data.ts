import { Doc, Lang, useStudio } from "./shared";
export type BoardData = {
  columns: Doc[];
  cards: Doc[];
  levels?: string[];
  lastMoved?: string;
};
export const uid = () => "c" + crypto.randomUUID().replaceAll("-", "");
function seed(plan: Doc, name: string, t: Lang): BoardData {
  const { features, tasks } = plan.phase2.backlog;
  const cards: Doc[] = [];
  function add(
    level: string,
    title: string,
    parent = "",
    links: string[] = [],
  ) {
    const id = "c" + cards.length;
    cards.push({ id, level, title, parent, column: "todo", tasks: links });
    return id;
  }
  const project = add("project", name);
  const epics = new Map<string, string>();
  for (const feature of features) {
    if (!epics.has(feature.epic))
      epics.set(feature.epic, add("epic", feature.epic, project));
    const parent = add("feature", feature.title, epics.get(feature.epic));
    for (const task of tasks.filter((n: Doc) => n.feature === feature.id))
      add("task", task.objective, parent, [task.id]);
  }
  return {
    cards,
    columns: [
      { id: "todo", title: t("مطلوب", "To do"), status: "Todo" },
      {
        id: "doing",
        title: t("قيد التنفيذ", "In progress"),
        status: "In Progress",
      },
      { id: "done", title: t("منجز", "Done"), status: "Done" },
    ],
  };
}

export function useProjectBoard(): BoardData {
  const { doc, state, plan, t } = useStudio();
  return doc.studio?.board ?? seed(plan, doc.name || state.project, t);
}
export function inProgressColumn(c: Doc) {
  return c.id === "doing" || c.status === "In Progress";
}
