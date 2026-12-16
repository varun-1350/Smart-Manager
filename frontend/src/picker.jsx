import { useEffect } from "react";
import { Icon } from "./icons.jsx";
import { RevealButton } from "./RevealButton.jsx";

const items = (c) =>
  c.items === null || c.items === undefined
    ? "Contents unknown"
    : `${c.items}${c.items_capped ? "+" : ""} item${c.items === 1 ? "" : "s"}`;

// A side drawer, not a modal: the chat stays visible and usable beside it.
// Every value is rendered as text, never as HTML.
export function FolderPicker({ choice, busy, onChoose, onCancel, onDeepSearch }) {
  useEffect(() => {
    const onKey = (e) => {
      if (!busy && e.key === "Escape") onCancel();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onCancel, busy]);

  const uncertain = choice.kind === "uncertain";
  return (
    <aside className="drawer" role="complementary" aria-label="Choose a folder">
      <div className="drawer-head">
        <span className="drawer-icon">
          <Icon name="folder" size={18} />
        </span>
        <strong>Which “{choice.name}”?</strong>
        <button className="icon-btn" onClick={onCancel} disabled={busy} aria-label="Close">
          <Icon name="x" size={16} />
        </button>
      </div>
      <p className="helper">
        {uncertain && choice.candidates.some(c => c.match === "exact")
          ? "The search was limited. Confirm the folder before continuing."
          : uncertain ? "No exact match. Pick one only if it's right." : "Several folders share this name."}
      </p>
      {onDeepSearch && <button className="btn subtle" disabled={busy} onClick={onDeepSearch}>
        <Icon name="search" size={16} /> Search deeper
      </button>}
      <ul className="cards">
        {choice.candidates.map((c) => (
          <li key={c.path} className="folder-card">
            <div className="fc-top">
              <RevealButton path={c.path} folder busy={busy} />
              <div className="fc-text">
                <div className="fc-name">{c.name}</div>
                <div className="fc-path" title={c.path}>
                  {c.parent}
                </div>
              </div>
            </div>
            <div className="badges">
              <span className="badge">{items(c)}</span>
              <span className="badge">
                <Icon name="clock" size={12} />
                {c.modified_text}
              </span>
              <span className={`badge ${c.match === "close" ? "warn" : ""}`}>
                {c.match === "close" ? `${Math.round(c.score * 100)}% match` : c.found_in}
              </span>
            </div>
            <button className="btn primary full" disabled={busy} onClick={() => onChoose(c.index)}>
              <Icon name="check" size={16} />
              Use this folder
            </button>
          </li>
        ))}
      </ul>
      <button className="btn subtle" disabled={busy} onClick={onCancel}>
        Cancel
      </button>
    </aside>
  );
}
