"use strict";
function add(model, rows, values) {
  const data = values.map((v) => v.trim());
  if (
    data.length !== model.fields.length ||
    data.some((v, i) => {
      if (!v) return true;
      if (model.fields[i].type !== "number") return false;
      return !/^\d{1,10}(\.\d{1,2})?$/.test(v);
    })
  )
    return "أدخل القيم المطلوبة ومبالغ موجبة أو صفراً بمنزلتين عشريتين كحد أقصى.";
  if (
    model.unique &&
    rows.some((r) =>
      model.unique.every(
        (i) => r.data[i].toLowerCase() === data[i].toLowerCase(),
      ),
    )
  )
    return "هذا السجل محجوز أو موجود مسبقاً.";
  rows.push({ data, done: false });
  return "";
}
function total(rows, column = 1) {
  return (
    rows.reduce((n, r) => n + Math.round(Number(r.data[column]) * 100), 0) / 100
  ).toFixed(2);
}
function checkout(db) {
  if (!db.cart.length) return false;
  db.checkout.push({ data: ["طلب تجريبي", total(db.cart)] });
  db.cart = [];
  return true;
}
function summary(models, db) {
  return models
    .filter((m) => m.operation !== "summary")
    .map((m) => [m.title, db[m.id].length]);
}
function toggle(row) {
  row.done = !row.done;
}
