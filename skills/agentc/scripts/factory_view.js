const el = (tag, text) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
};
function button(title, action) {
  const b = el("button", title);
  b.type = "button";
  b.onclick = () => {
    action();
    save();
  };
  return b;
}
const main = document.querySelector("main");
const warning = document.querySelector("#warning");
let db = Object.fromEntries(models.map((m) => [m.id, []]));
try {
  const previous = JSON.parse(localStorage.getItem(storageKey));
  if (
    previous &&
    models.every(
      (m) =>
        Array.isArray(previous[m.id]) &&
        previous[m.id].every(
          (r) =>
            r &&
            Array.isArray(r.data) &&
            r.data.every((x) => typeof x === "string"),
        ),
    )
  )
    db = previous;
} catch {
  warning.textContent = "التخزين المحلي غير متاح. البيانات مؤقتة.";
}
function save() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(db));
  } catch {
    warning.textContent = "تعذّر الحفظ. البيانات مؤقتة.";
  }
  render();
}
function editor(m) {
  const form = el("form");
  const error = el("strong");
  error.setAttribute("role", "alert");
  const inputs = m.fields.map((field) => {
    const label = el("label", field.label);
    const input = el("input");
    input.type = field.type;
    input.required = true;
    input.maxLength = 160;
    if (input.type === "number") {
      input.min = "0";
      input.step = "0.01";
    }
    label.append(input);
    form.append(label);
    return input;
  });
  form.append(el("button", "إضافة"), error);
  form.onsubmit = (e) => {
    e.preventDefault();
    error.textContent = add(
      m,
      db[m.id],
      inputs.map((i) => i.value),
    );
    if (!error.textContent) save();
  };
  return form;
}
function render() {
  main.replaceChildren();
  for (const m of models) {
    const section = el("section");
    const rows = db[m.id];
    section.append(el("h2", m.title));
    if (m.fields) section.append(editor(m));
    if (m.operation === "summary") {
      for (const [title, count] of summary(models, db))
        section.append(el("p", title + " · " + count));
    } else if (!rows.length) section.append(el("p", "لا توجد سجلات بعد"));
    rows.forEach((row, i) => {
      const line = el("article");
      line.append(el(row.done ? "s" : "span", row.data.join(" • ")));
      if (m.id === "catalog" && db.cart)
        line.append(button("أضف للسلة", () => db.cart.push(row)));
      if (m.toggle)
        line.append(button(row.done ? "تراجع" : "إنجاز", () => toggle(row)));
      line.append(button(m.action || "حذف", () => rows.splice(i, 1)));
      section.append(line);
    });
    if (m.sum !== undefined || m.operation === "cart")
      section.append(el("b", "المجموع · " + total(rows, m.sum)));
    if (m.operation === "checkout") {
      const confirm = button("تأكيد تجريبي بدون دفع", () => checkout(db));
      confirm.disabled = !db.cart.length;
      section.append(confirm);
    }
    main.append(section);
  }
}
render();
