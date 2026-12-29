import React, { useEffect, useState } from "react";
import { Plug, RefreshCw } from "lucide-react";
import { api, Doc, Field, useStudio } from "./shared";

const blank = {
  name: "",
  kind: "cli",
  command: "",
  args: "",
  server: "",
  tool: "",
  method: "GET",
  url: "",
};

export function Connectors() {
  const { t } = useStudio();
  const [library, setLibrary] = useState<{
    servers: string[];
    connectors: Doc[];
  }>({ servers: [], connectors: [] });
  const [draft, setDraft] = useState(blank),
    [op, setOp] = useState("create");
  const [review, setReview] = useState<Doc>(),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  function start(operation = "create", item?: Doc) {
    setOp(operation);
    setDraft({ ...blank, name: item?.name || "", kind: item?.kind || "cli" });
    setReview(undefined);
    setError("");
  }
  function update(field: keyof typeof blank) {
    return (value: string) => {
      setDraft({ ...draft, [field]: value });
      setReview(undefined);
      setError("");
    };
  }
  const { name, kind, command, args, server, tool, method, url } = draft;
  const entry =
    kind === "cli"
      ? { kind, argv: [command, ...(args ? args.split("\n") : [])] }
      : kind === "mcp"
        ? { kind, server, tool }
        : { kind, method, url };
  const proposal = op === "delete" ? { op, name } : { op, name, entry };
  async function run(action: string) {
    setBusy(true);
    setError("");
    try {
      const result = await api(
        "connectors." + action,
        action === "list" ? {} : { ...proposal, digest: review?.digest },
      );
      if (action === "preview") setReview(result);
      else {
        setLibrary(result);
        start();
      }
    } catch (e) {
      setReview(undefined);
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void run("list");
  }, []);
  const title =
    op === "create"
      ? t("تسجيل موصّل", "Register connector")
      : op === "edit"
        ? t("تعديل الموصّل", "Edit connector")
        : t("حذف الموصّل", "Delete connector");
  return (
    <>
      <section>
        <div className="line">
          <Plug />
          <h3 className="grow">{t("مكتبة الموصّلات", "Connector library")}</h3>
          <button disabled={busy} onClick={() => run("list")}>
            <RefreshCw />
            {t("تحديث", "Refresh")}
          </button>
        </div>
        <p>
          {t(
            "يُحفظ السجل في حساب المشغّل لجميع المشاريع. يحتاج التنفيذ إلى إذن مستقل.",
            "This registry belongs to the operator and applies across projects. Execution requires separate permission.",
          )}
        </p>
        {!busy && !library.connectors.length && !error && (
          <p>{t("لم تُسجّل موصّلات بعد.", "No connectors registered yet.")}</p>
        )}
        {library.connectors.map((item) => (
          <div className="row" key={item.name}>
            <div className="grow">
              <strong dir="ltr">{item.name}</strong>{" "}
              <span className="pill">{item.kind.toUpperCase()}</span>
              <div>
                <code dir="ltr" title={item.pin}>
                  {item.pin?.slice(0, 16) ||
                    t("راجع إعدادات الخادم", "Check server settings")}
                </code>
              </div>
            </div>
            <button disabled={busy} onClick={() => start("edit", item)}>
              {t("تعديل", "Edit")}
            </button>
            <button
              disabled={busy}
              className="danger"
              onClick={() => start("delete", item)}
            >
              {t("حذف", "Delete")}
            </button>
          </div>
        ))}
      </section>
      <section>
        <h3>
          {title} <bdi>{op !== "create" && name}</bdi>
        </h3>
        <fieldset
          disabled={busy}
          style={{ border: 0, padding: 0, minWidth: 0 }}
        >
          {op !== "delete" && (
            <>
              <p>
                {t(
                  "لا تُدخل أسراراً. عند التعديل، أدخل الإعدادات البديلة كاملة.",
                  "Leave out credentials. To edit a connector, enter its complete replacement settings.",
                )}
              </p>
              <div className="grid">
                {op === "create" && (
                  <Field
                    ltr
                    label={t("معرّف الموصّل", "Connector ID")}
                    value={name}
                    hint="lint"
                    on={update("name")}
                  />
                )}
                <Field
                  label={t("النوع", "Type")}
                  options={[
                    ["cli", t("أمر معزول", "Isolated CLI")],
                    ["mcp", t("أداة MCP", "MCP tool")],
                    ["api", "HTTPS"],
                  ]}
                  value={kind}
                  on={update("kind")}
                />
              </div>
              {kind === "cli" && (
                <>
                  <Field
                    ltr
                    label={t("مسار البرنامج", "Executable path")}
                    hint="/usr/bin/wc"
                    value={command}
                    on={update("command")}
                  />
                  <Field
                    ltr
                    multi
                    label={t(
                      "وسائط ثابتة، كل وسيط في سطر",
                      "Fixed arguments, one per line",
                    )}
                    hint={"-c\ninput.json"}
                    value={args}
                    on={update("args")}
                  />
                </>
              )}
              {kind === "api" && (
                <>
                  <Field
                    label={t("طريقة الطلب", "Method")}
                    options={["GET", "POST"]}
                    value={method}
                    on={update("method")}
                  />
                  <Field
                    ltr
                    label={t(
                      "رابط HTTPS ثابت دون معاملات استعلام",
                      "Fixed HTTPS URL without query parameters",
                    )}
                    hint="https://example.org/events"
                    value={url}
                    on={update("url")}
                  />
                </>
              )}
              {kind === "mcp" && (
                <>
                  {!library.servers.length && (
                    <p>
                      {t(
                        "أضف خادم stdio في إعدادات المشغّل ثم حدّث المكتبة.",
                        "Configure a stdio server in operator settings, then refresh the library.",
                      )}
                    </p>
                  )}
                  <Field
                    label={t("الخادم المسجّل", "Configured server")}
                    options={library.servers}
                    value={server}
                    on={update("server")}
                  />
                  <Field
                    ltr
                    label={t("اسم الأداة", "Tool name")}
                    value={tool}
                    on={update("tool")}
                  />
                </>
              )}
            </>
          )}
          {error && (
            <p className="err" role="alert">
              {error}
            </p>
          )}
          {review && (
            <div role="status">
              <p>
                {t(
                  "راجع هذا التغيير قبل تأكيده في سجل المشغّل.",
                  "Review this change before confirming it in the operator registry.",
                )}
              </p>
              <pre dir="ltr">
                {JSON.stringify({ ...proposal, ...review }, null, 2)}
              </pre>
            </div>
          )}
          <div className="line">
            {review ? (
              <button
                className={op === "delete" ? "danger" : "primary"}
                onClick={() => run("confirm")}
              >
                {t("تأكيد", "Confirm")} · {title}
              </button>
            ) : (
              <button
                className="primary"
                disabled={!name || !kind}
                onClick={() => run("preview")}
              >
                {t("معاينة التغيير", "Preview change")}
              </button>
            )}
            <button onClick={() => start()}>{t("إلغاء", "Cancel")}</button>
          </div>
        </fieldset>
      </section>
    </>
  );
}
