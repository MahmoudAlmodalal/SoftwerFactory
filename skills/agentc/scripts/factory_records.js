"use strict";

const $ = (selector) => document.querySelector(selector);
const names = { admin: "مدير", editor: "محرّر", viewer: "مشاهد" };
let role,
  schema,
  section,
  rows = [],
  editing;
const references = new Map();
let busy = false;

function el(tag, text) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  return item;
}
function button(text, action) {
  const item = el("button", text);
  item.type = "button";
  item.addEventListener("click", action);
  return item;
}
function signedOut() {
  role = null;
  schema = null;
  editing = null;
  section = null;
  rows = [];
  references.clear();
  $("#dialog").close();
  $("#login").reset();
  $("#app").hidden = true;
  $("#signin").hidden = false;
  document.title = "إدارة السجلات";
  for (const id of [
    "#title",
    "#fields",
    "#sections",
    "thead",
    "tbody",
    "#summaries",
    "#pending ul",
    "#notice",
    "#error",
    "#login-error",
    "#role",
    "#heading",
  ])
    $(id).replaceChildren();
  $("#search").value = "";
  $("#token").focus();
}
async function api(path, method = "GET", data = {}) {
  const options = { method, cache: "no-store", redirect: "error" };
  if (method !== "GET") {
    options.headers = { "X-Factory": "1", "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) signedOut();
    throw new Error(result.error || "تعذّر تنفيذ الطلب");
  }
  return result;
}
async function perform(action) {
  if (busy) return;
  busy = true;
  const controls = Array.from(document.querySelectorAll("button:enabled"));
  controls.forEach((b) => (b.disabled = true));
  for (const id of ["#notice", "#error", "#login-error", "#edit-error"])
    $(id).textContent = "";
  try {
    await action();
  } catch (error) {
    const target = !role
      ? "#login-error"
      : $("#dialog").open
        ? "#edit-error"
        : "#error";
    $(target).textContent =
      error instanceof TypeError
        ? "تعذّر الاتصال. تأكد من تشغيل الخادم ثم حدّث البيانات."
        : error.message;
  } finally {
    busy = false;
    controls.forEach((b) => (b.disabled = false));
  }
}
const entity = (id) => schema.entities.find((e) => e.id === id);
const writable = () => role === "admin" || role === "editor";
function referenceTitle(model, row) {
  const display = model.fields
    .filter((f) => f.type === "text")
    .map((f) => row[f.name])
    .filter(Boolean)
    .slice(0, 2);
  return [...display, "#" + row.id].join(" · ");
}
function valueFor(field, row) {
  const value = row[field.name];
  if (value == null) return "—";
  if (field.type === "reference")
    return references.get(field.ref)?.get(value) ?? "#" + value;
  return String(value);
}
function drawRows() {
  const query = $("#search").value.trim().toLowerCase();
  const table = $("tbody");
  const filtered = rows.filter(
    (row) =>
      !query ||
      section.fields.some((f) =>
        valueFor(f, row).toLowerCase().includes(query),
      ),
  );
  table.replaceChildren();
  $("#count").textContent = query
    ? filtered.length + " من " + rows.length
    : rows.length;
  $("#records").hidden = filtered.length === 0;
  $("#empty").hidden = filtered.length > 0;
  $("#empty p").textContent = query
    ? "لا توجد نتائج مطابقة. جرّب كلمة أخرى."
    : writable()
      ? "لا توجد سجلات بعد. ابدأ بإضافة سجل."
      : "لا توجد سجلات بعد.";
  for (const row of filtered) {
    const tr = el("tr");
    for (const field of section.fields) {
      const cell = el("td");
      cell.dataset.label = field.label;
      cell.append(el("bdi", valueFor(field, row)));
      tr.append(cell);
    }
    if (writable()) {
      const controls = el("td");
      controls.className = "controls";
      controls.append(button("تعديل", () => openEditor("PUT", row)));
      if (role === "admin")
        controls.append(button("حذف", () => openEditor("DELETE", row)));
      tr.append(controls);
    }
    table.append(tr);
  }
}
function drawReports(reports) {
  const panel = $("#summaries");
  panel.replaceChildren();
  panel.hidden = false;
  for (const report of reports) {
    const card = button(report.title, () =>
      perform(() => load(entity(report.entity))),
    );
    card.append(el("b", report.count), el("small", "عدد السجلات"));
    for (const metric of report.metrics ?? []) {
      const summary = el("span");
      summary.className = "metric";
      summary.append(
        el("strong", metric.label),
        el("small", "عدد القيم " + metric.count),
      );
      for (const [label, value] of [
        ["المتوسط", metric.average],
        ["المجموع", metric.total],
      ]) {
        const item = el("span", label + " ");
        item.append(el("bdi", Number.isFinite(value) ? String(value) : "—"));
        summary.append(item);
      }
      card.append(summary);
    }
    card.append(el("small", "عرض السجلات ←"));
    panel.append(card);
  }
}
async function load(next, keepFilter = false) {
  // Commit navigation only after the records and their lookup tables have loaded.
  const lookups = new Map();
  let result;
  if (next) {
    const ids = new Set(
      next.fields.filter((f) => f.type === "reference").map((f) => f.ref),
    );
    result = await api("records/" + next.id);
    for (const id of ids) {
      const parent = entity(id);
      const linked = (await api("records/" + id)).rows;
      lookups.set(
        id,
        new Map(linked.map((row) => [row.id, referenceTitle(parent, row)])),
      );
    }
  } else result = await api("reports");
  section = next;
  references.clear();
  lookups.forEach((map, id) => references.set(id, map));
  rows = next ? result.rows : [];
  document.querySelectorAll("nav button").forEach((b) => {
    if (next ? b.dataset.entity === next.id : b.id === "reports-link")
      b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("#heading").textContent = next ? next.title : "التقارير";
  $("#count").hidden = $("#searchbox").hidden = !next;
  $("#create").hidden = !next || !writable();
  for (const id of ["#empty", "#records", "#summaries"]) $(id).hidden = true;
  if (!keepFilter) $("#search").value = "";
  if (!next) {
    drawReports(result.reports);
    return;
  }
  const header = el("tr");
  for (const field of next.fields) header.append(el("th", field.label));
  if (writable()) header.append(el("th", "الإجراءات"));
  $("thead").replaceChildren(header);
  drawRows();
}
function openEditor(method, row) {
  if (busy || !section || !writable()) return;
  const deleting = method === "DELETE";
  $("#edit-error").textContent = "";
  $("#edit-title").textContent =
    { POST: "إضافة سجل", PUT: "تعديل السجل", DELETE: "حذف السجل" }[method] +
    " · " +
    section.title;
  const fields = $("#fields");
  fields.replaceChildren();
  $("#save").textContent = deleting ? "تأكيد الحذف" : "حفظ";
  $("#save").className = deleting ? "delete" : "primary";
  editing = { method, row, controls: [] };
  if (deleting)
    fields.append(
      el(
        "p",
        "سيُحذف السجل «" +
          referenceTitle(section, row) +
          "» نهائياً. لا يمكن التراجع عن الحذف.",
      ),
    );
  else
    for (const field of section.fields) {
      const label = el("label", field.label);
      const input = el(field.type === "reference" ? "select" : "input");
      if (field.type === "reference") {
        const options = references.get(field.ref);
        input.add(new Option("اختر سجلاً", ""));
        options.forEach((title, id) =>
          input.add(new Option(title, String(id))),
        );
        if (!options.size)
          label.append(
            el(
              "small",
              "أضف سجلاً في قسم «" + entity(field.ref).title + "» أولاً.",
            ),
          );
      } else {
        input.type = field.type;
        if (field.type === "number") {
          input.step = "any";
          input.min = "-1000000000000";
          input.max = "1000000000000";
        }
        if (field.type === "text") {
          input.maxLength = 512;
          input.dir = "auto";
        }
      }
      input.setAttribute("aria-label", field.label);
      input.required = field.required;
      input.value = row?.[field.name] ?? "";
      if (!field.required) label.append(el("small", "اختياري"));
      label.append(input);
      editing.controls.push({ field, input });
      fields.append(label);
    }
  $("#dialog").showModal();
  (deleting ? $("#cancel") : editing.controls[0]?.input)?.focus();
}
$("#dialog").addEventListener("cancel", (e) => {
  if (busy) e.preventDefault();
});
$("#cancel").onclick = () => $("#dialog").close();
$("#editor").onsubmit = (e) => {
  e.preventDefault();
  perform(async () => {
    const { row, method, controls } = editing;
    const data = Object.create(null);
    for (const { field, input } of controls) {
      const value = input.value.trim();
      data[field.name] = !value
        ? null
        : ["number", "reference"].includes(field.type)
          ? Number(value)
          : value;
    }
    await api(
      "records/" + section.id + (row ? "/" + row.id : ""),
      method,
      data,
    );
    $("#dialog").close();
    editing = null;
    $("#notice").textContent =
      method === "DELETE" ? "حُذف السجل." : "حُفظ السجل.";
    await load(section);
  });
};
async function enter(session) {
  if (!session.role) {
    signedOut();
    return;
  }
  schema = await api("schema");
  role = session.role;
  $("#login").reset();
  $("#role").textContent = names[role];
  document.title = $("#title").textContent = schema.title;
  $("#sections").replaceChildren();
  for (const item of schema.entities) {
    const nav = button(item.title, () => perform(() => load(item)));
    nav.dataset.entity = item.id;
    $("#sections").append(nav);
  }
  $("#pending").hidden = !schema.pending?.length;
  $("#pending ul").replaceChildren(
    ...(schema.pending || []).map((t) => el("li", t)),
  );
  $("#reports-link").hidden = !schema.reports.length;
  $("#signin").hidden = true;
  $("#app").hidden = false;
  $("#create").hidden = true;
  section = schema.entities[0];
  await load(section);
}
$("#login").onsubmit = (e) => {
  e.preventDefault();
  perform(async () => {
    const token = $("#token").value.trim();
    $("#token").value = "";
    await enter(await api("login", "POST", { token }));
  });
};
$("#logout").onclick = () =>
  perform(async () => {
    await api("logout", "POST");
    signedOut();
  });
$("#search").oninput = () => {
  if (section) drawRows();
};
$("#refresh").onclick = () => perform(() => load(section, true));
$("#reports-link").onclick = () => perform(() => load(null));
$("#create").onclick = () => openEditor("POST");
perform(async () => enter(await api("session")));
