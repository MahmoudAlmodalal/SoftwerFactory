const assert = require("node:assert/strict");
for (const m of models) {
  const rows = [];
  if (m.fields) {
    const values = m.fields.map((f) => f.example);
    assert.ok(
      add(
        m,
        rows,
        values.map(() => " "),
      ),
    );
    assert.equal(add(m, rows, values), "");
    if (m.unique) assert.ok(add(m, rows, values));
    if (m.toggle) {
      toggle(rows[0]);
      assert.ok(rows[0].done);
      toggle(rows[0]);
      assert.ok(!rows[0].done);
    }
    m.fields.forEach((field, column) => {
      if (field.type !== "number") return;
      const invalid = [...values];
      invalid[column] = "-1";
      assert.ok(add(m, rows, invalid));
      assert.equal(total(rows, column), "12.50");
    });
    rows.pop();
    assert.equal(add(m, rows, values), "");
  } else if (m.operation === "cart") {
    rows.push({ data: ["a", "0.10"] }, { data: ["b", "0.20"] });
    assert.equal(total(rows), "0.30");
    rows.pop();
    assert.equal(total(rows), "0.10");
  } else if (m.operation === "checkout") {
    const db = { cart: [], checkout: [] };
    assert.ok(!checkout(db));
    db.cart.push({ data: ["a", "3"] });
    assert.ok(checkout(db));
    assert.equal(db.checkout[0].data[1], "3.00");
    assert.ok(!db.cart.length);
  } else {
    assert.equal(m.operation, "summary");
    const db = { tasks: [{}] };
    const list = [{ id: "tasks", title: "test" }, m];
    assert.deepEqual(summary(list, db), [["test", 1]]);
    db.tasks.pop();
    assert.deepEqual(summary(list, db), [["test", 0]]);
  }
}
