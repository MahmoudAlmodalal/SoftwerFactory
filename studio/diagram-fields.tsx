import { Actions, Field, JsonField, move, useStudio } from "./shared";

export function DiagramField({
  name,
  label,
  value,
  on,
}: {
  name: string;
  label: string;
  value: unknown;
  on: (next: unknown) => void;
}) {
  const { t } = useStudio();
  const types: Record<string, string[]> = {
    messages: [
      t("إضافة رسالة", "Add message"),
      t("المرسل", "Sender"),
      t("الرسالة", "Message"),
      t("المستلم", "Recipient"),
    ],
    actions: [
      t("إضافة إجراء", "Add action"),
      t("الدور", "Role"),
      t("الإجراء", "Action"),
      t("الهدف", "Target"),
    ],
    links: [
      t("إضافة اتصال", "Add link"),
      t("المصدر", "Source"),
      t("الاتصال", "Link"),
      t("الوجهة", "Destination"),
    ],
    flows: [
      t("إضافة تدفّق", "Add flow"),
      t("من", "From"),
      t("البيانات", "Data"),
      t("إلى", "To"),
    ],
    hosts: [
      t("إضافة خدمة", "Add service"),
      t("الخدمة", "Service"),
      t("طريقة النشر", "Deployment method"),
      t("المضيف", "Host"),
    ],
    relations: [
      t("إضافة علاقة", "Add relation"),
      t("الكيان الأول", "First entity"),
      t("التعدّدية", "Cardinality"),
      t("الكيان الثاني", "Second entity"),
      t("العلاقة", "Relationship"),
    ],
  };
  const relational = name === "relations";
  const [add, ...columns] = types[name] || [];
  if (!add && (value === undefined || typeof value === "string"))
    return (
      <Field
        label={label}
        value={value}
        hint={t("افصل بفاصلة", "Comma separated")}
        on={on}
      />
    );

  const raw = <JsonField label={name} value={value} on={on} />;
  // Preserve any unsupported documents exactly until the operator explicitly edits them.
  const rows = value === undefined ? [] : value;
  if (
    !add ||
    !Array.isArray(rows) ||
    !rows.every(
      (row) =>
        Array.isArray(row) &&
        row.length === columns.length &&
        row.every((cell) => typeof cell === "string"),
    )
  )
    return (
      <details className="box">
        <summary>{label} · JSON</summary>
        {raw}
      </details>
    );

  const counts = [
    t("واحد", "One"),
    t("صفر أو واحد", "Zero or one"),
    t("صفر أو أكثر", "Zero or more"),
    t("واحد أو أكثر", "One or more"),
  ];
  const cards = ["||", "|o", "}o", "}|"].flatMap((left, i) =>
    ["||", "o|", "o{", "|{"].map((right, j) => [
      left + "--" + right,
      counts[i] + " / " + counts[j],
    ]),
  );
  return (
    <div className="box">
      <h4>{label}</h4>
      {relational && (
        <small>
          {t(
            "استخدم أسماء كيانات بحروف إنجليزية، مثل Customer وOrder.",
            "Use entity names starting with an English letter, such as Customer and Order.",
          )}
        </small>
      )}
      {rows.map((row: string[], i: number) => (
        <div className="row" key={i}>
          <div className="grid">
            {columns.map((column, j) => (
              <Field
                key={j}
                label={column + " " + (i + 1)}
                value={row[j]}
                options={relational && j === 1 ? cards : undefined}
                on={(v) =>
                  on(
                    rows.map((cells: string[], k) =>
                      k === i
                        ? cells.map((cell, index) => (index === j ? v : cell))
                        : cells,
                    ),
                  )
                }
              />
            ))}
          </div>
          <Actions
            up={i ? () => on(move(rows, i, i - 1)) : undefined}
            down={
              i + 1 < rows.length ? () => on(move(rows, i, i + 1)) : undefined
            }
            remove={() =>
              on(
                rows.length === 1
                  ? undefined
                  : rows.filter((_, index) => index !== i),
              )
            }
          />
        </div>
      ))}
      <button
        type="button"
        onClick={() =>
          on([...rows, relational ? ["", "||--o{", "", ""] : ["", "", ""]])
        }
      >
        {add}
      </button>
      <details>
        <summary>{t("تحرير متقدم", "Advanced editor")} · JSON</summary>
        {raw}
      </details>
    </div>
  );
}
