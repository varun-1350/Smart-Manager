import { useEffect } from "react";

const items = (c) =>
  c.items === null || c.items === undefined
    ? "Contents unknown"
    : `${c.items}${c.items_capped ? "+" : ""} item${c.items === 1 ? "" : "s"}`;

// A side panel, not a modal: the chat stays visible and usable behind it.
// Every value is rendered as text, never as HTML.
export function FolderPicker({ choice, busy, onChoose, onCancel }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onCancel();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onCancel]);

  const uncertain = choice.kind === "uncertain";
  return (
    <aside className="picker" role="complementary" aria-label="Choose a folder">
      <div className="picker-head">
        <strong>Which folder is “{choice.name}”?</strong>
        <button onClick={onCancel} disabled={busy} aria-label="Close">
          ✕
        </button>
      </div>
      <p className="muted">
        {uncertain
          ? "I'm not sure which folder you mean. Nothing is chosen until you pick one."
          : "More than one folder has this name."}
      </p>
      <ul className="picker-list">
        {choice.candidates.map((c) => (
          <li key={c.path} className="picker-item">
            <div className="picker-name">{c.name}</div>
            <div className="picker-path">{c.path}</div>
            <div className="picker-meta">
              <div>Inside: {c.parent}</div>
              <div>
                {items(c)} · modified {c.modified_text}
              </div>
              <div>
                {c.match === "close"
                  ? `Similar name (${Math.round(c.score * 100)}% match)`
                  : `Found ${c.found_in}`}
              </div>
            </div>
            <button className="primary" disabled={busy} onClick={() => onChoose(c.index)}>
              Use this folder
            </button>
          </li>
        ))}
      </ul>
      <button onClick={onCancel} disabled={busy}>
        Cancel
      </button>
    </aside>
  );
}