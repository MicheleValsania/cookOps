import { useEffect, useState, type ReactNode } from "react";

// A page section that can be folded away or opened on the whole screen.
// - Folded sections are remembered per browser (by `id`), so each person keeps the page as they like it.
// - "Full page" shows the section alone over the page, for wide tables and documents; Esc closes it.

type Translate = (key: string, vars?: Record<string, string | number>) => string;

const STORAGE_KEY = "cookops_panels_folded_v1";

function readFolded(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function writeFolded(id: string, folded: boolean) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readFolded(), [id]: folded }));
  } catch {
    // Private browsing: the choice is simply not remembered.
  }
}

export function Panel({
  id,
  t,
  title,
  subtitle,
  actions,
  defaultFolded = false,
  canFold = true,
  canExpand = true,
  level = 2,
  className,
  children,
}: {
  id: string;
  t: Translate;
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode; // buttons of the section (print, export…), shown in its header
  defaultFolded?: boolean;
  canFold?: boolean;
  canExpand?: boolean;
  level?: 2 | 3;
  className?: string;
  children: ReactNode;
}) {
  const [folded, setFolded] = useState(() => {
    const stored = readFolded()[id];
    return canFold && (typeof stored === "boolean" ? stored : defaultFolded);
  });
  const [fullPage, setFullPage] = useState(false);

  useEffect(() => {
    if (!fullPage) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setFullPage(false);
    };
    document.addEventListener("keydown", onKey);
    document.body.classList.add("has-full-page-panel");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("has-full-page-panel");
    };
  }, [fullPage]);

  function toggleFolded() {
    const next = !folded;
    setFolded(next);
    writeFolded(id, next);
  }

  function openFullPage() {
    if (folded) setFolded(false);
    setFullPage(true);
  }

  const Heading = level === 3 ? "h3" : "h2";
  const showBody = fullPage || !folded;

  return (
    <section
      className={["panel", "ui-panel", folded && !fullPage ? "ui-panel--folded" : "", fullPage ? "ui-panel--full" : "", className ?? ""]
        .filter(Boolean)
        .join(" ")}
      role={fullPage ? "dialog" : undefined}
      aria-modal={fullPage ? true : undefined}
    >
      <div className="ui-panel__head">
        <div className="ui-panel__title">
          {canFold && !fullPage ? (
            <button
              type="button"
              className="ui-panel__fold"
              aria-expanded={!folded}
              title={t(folded ? "panel.unfold" : "panel.fold")}
              onClick={toggleFolded}
            >
              <span aria-hidden="true">{folded ? "▸" : "▾"}</span>
              <Heading>{title}</Heading>
            </button>
          ) : (
            <Heading>{title}</Heading>
          )}
          {subtitle && showBody ? <p className="muted ui-panel__subtitle">{subtitle}</p> : null}
        </div>
        <div className="ui-panel__actions no-print">
          {showBody ? actions : null}
          {canExpand ? (
            fullPage ? (
              <button type="button" className="ui-panel__expand" onClick={() => setFullPage(false)}>
                {t("panel.closeFullPage")}
              </button>
            ) : (
              <button type="button" className="ui-panel__expand" onClick={openFullPage} title={t("panel.fullPageHint")}>
                {t("panel.fullPage")}
              </button>
            )
          ) : null}
        </div>
      </div>
      {showBody ? <div className="ui-panel__body">{children}</div> : null}
    </section>
  );
}
