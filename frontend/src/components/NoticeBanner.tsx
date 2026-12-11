import { useEffect } from "react";

import type { Notice } from "../notice";

const OK_TIMEOUT_MS = 6000;

// One message at a time, fixed at the bottom of the screen so it is seen wherever the page is scrolled.
// Confirmations disappear by themselves; warnings and errors stay until they are closed or replaced.
export function NoticeBanner({
  notice,
  onClose,
  closeLabel,
}: {
  notice: (Notice & { id: number }) | null;
  onClose: () => void;
  closeLabel: string;
}) {
  useEffect(() => {
    if (!notice || notice.tone !== "ok") return undefined;
    const timer = window.setTimeout(onClose, OK_TIMEOUT_MS);
    return () => window.clearTimeout(timer);
  }, [notice, onClose]);

  if (!notice) return null;
  return (
    <div
      key={notice.id}
      className={`notice-banner is-${notice.tone}`}
      role={notice.tone === "error" ? "alert" : "status"}
      aria-live={notice.tone === "error" ? "assertive" : "polite"}
    >
      <span className="notice-banner-text">{notice.text}</span>
      <button type="button" className="notice-banner-close" onClick={onClose} aria-label={closeLabel}>
        ×
      </button>
    </div>
  );
}
