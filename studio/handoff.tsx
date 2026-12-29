import { useState } from "react";
import { GitCommitHorizontal } from "lucide-react";
import { api, Doc, useStudio } from "./shared";

export function Handoff({ run }: { run: Doc }) {
  if (run.status !== "success") return null;
  return (
    <>
      {run.graph.nodes.map((node: Doc) => {
        const step = run.states[node.id];
        if (
          node.kind !== "agent" ||
          step.status !== "success" ||
          step.output?.reason !== "passed"
        )
          return null;
        return (
          <Candidate key={run.revision + node.id} id={run.id} node={node.id} />
        );
      })}
    </>
  );
}

function Candidate({ id, node }: { id: string; node: string }) {
  const { t, openPage } = useStudio();
  const [preview, setPreview] = useState<Doc>();
  const [permission, setPermission] = useState<Doc>();
  const [sha, setSha] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit() {
    setBusy(true);
    setError("");
    try {
      if (!preview) {
        setPreview(await api("handoff.preview", { id, node }));
        return;
      }
      if (permission) {
        await api("permission.approve", {
          id: permission.id,
          duration: "once",
        });
      }
      const result = await api("handoff.commit", {
        id,
        node,
        revision: preview.revision,
        confirm: true,
      });
      setPermission(result.permission);
      setSha(result.sha || "");
    } catch (e) {
      setError((e as Error).message);
      setPermission(undefined);
      setPreview(undefined);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section style={{ minWidth: 0, overflowWrap: "anywhere" }}>
      <h3 className="line">
        <GitCommitHorizontal />
        {t("تسجيل محلي", "Local commit")} · <bdi>{node}</bdi>
      </h3>
      {sha ? (
        <>
          <p>
            {t(
              "انسخ المعرّف لاستخدامه في خطوة الرفع المنفصلة على GitHub.",
              "Copy this SHA for the separate GitHub push step.",
            )}
          </p>
          <input
            aria-label="Commit SHA"
            dir="ltr"
            readOnly
            value={sha}
            onFocus={(e) => e.target.select()}
          />
          <button onClick={() => openPage("github")}>
            {t("فتح GitHub", "Open GitHub")}
          </button>
        </>
      ) : (
        <>
          {preview && (
            <>
              <p>
                {t(
                  "سيُحفظ التغيير محليًا دون تعديل الفرع أو ملفات العمل أو الرفع إلى GitHub.",
                  "This creates a detached local commit. Your branch and files stay unchanged. Nothing is pushed.",
                )}
              </p>
              <p>
                {t("الأساس", "Parent")} <bdi>{preview.head}</bdi>
                <br />
                {t("الشجرة", "Tree")} <bdi>{preview.tree}</bdi>
              </p>
              <pre dir="ltr" className="run-scroll">
                {preview.patch}
              </pre>
            </>
          )}
          {error && (
            <p className="err" role="alert">
              {error}
            </p>
          )}
          {permission?.reason === "denied" ? (
            <p role="alert">{t("الإذن مرفوض", "Permission denied")}</p>
          ) : (
            <button disabled={busy} onClick={submit}>
              {!preview
                ? t("معاينة التغيير", "Preview change")
                : permission
                  ? t(
                      "السماح مرة واحدة وإنشاء التسجيل",
                      "Approve once and create commit",
                    )
                  : t(
                      "تأكيد المراجعة وطلب الإذن",
                      "Confirm review and request permission",
                    )}
            </button>
          )}
          {preview && (
            <button
              disabled={busy}
              onClick={() => {
                setPreview(undefined);
                setPermission(undefined);
              }}
            >
              {t("إغلاق المعاينة", "Close preview")}
            </button>
          )}
        </>
      )}
    </section>
  );
}
