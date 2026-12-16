import { useEffect, useState } from "react";
import { baseName, humanSize, pathParts } from "./format.js";
import { Icon } from "./icons.jsx";

function Side({ label, size, date, folder }) {
  return (
    <div className="cmp-col">
      <span className="cmp-label">{label}</span>
      <span className="badge">{folder ? "Folder" : humanSize(size)}</span>
      <span className="badge">
        <Icon name="clock" size={12} />
        {date}
      </span>
    </div>
  );
}

const MODES = [
  { key: "replace", label: "Replace", icon: "replace" },
  { key: "keep_both", label: "Keep both", icon: "copy" },
  { key: "skip", label: "Skip", icon: "arrow-right" },
];

// Same drawer pattern as the folder picker. Every value is rendered as text.
export function ClashPanel({ clash, busy, onChoose, onCancel }) {
  // One choice per shown file. Empty means "not chosen yet". Files beyond the shown ones
  // can only follow the all-at-once buttons.
  const [picks, setPicks] = useState(() => clash.items.map(() => ""));

  useEffect(() => {
    const onKey = (e) => {
      if (!busy && e.key === "Escape") onCancel();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onCancel, busy]);

  const tooMany = clash.count > clash.shown;
  const many = clash.count > 1;
  const setPick = (i, key) => setPicks((p) => p.map((v, j) => (j === i ? key : v)));
  const allPicked = picks.every(Boolean);

  const canReplace = (item) => !item.existing_is_dir && !tooMany;
  const applyAll = (mode) => onChoose(mode);
  const applyPicks = () => onChoose("keep_both", picks); // files beyond the shown ones keep both

  return (
    <aside className="drawer" role="complementary" aria-label="Name clash">
      <div className="drawer-head">
        <span className="drawer-icon warn">
          <Icon name="alert" size={18} />
        </span>
        <strong>{many ? `${clash.count} names already in use` : "Name already in use"}</strong>
        <button className="icon-btn" onClick={onCancel} disabled={busy} aria-label="Close">
          <Icon name="x" size={16} />
        </button>
      </div>
      <p className="helper">Nothing has changed yet. You'll review the plan next.</p>
      <ul className="cards">
        {clash.items.map((i, idx) => (
          <li key={i.existing} className="clash-card">
            <div className="fc-top">
              <span className="big-icon">
                <Icon name={i.existing_is_dir ? "folder" : "file"} size={30} />
              </span>
              <div className="fc-text">
                <div className="fc-name">{baseName(i.existing)}</div>
                <div className="fc-path" title={i.existing}>
                  {pathParts(i.existing).folder}
                </div>
              </div>
            </div>
            <div className="compare">
              <Side label="Already there" size={i.existing_size} date={i.existing_modified} folder={i.existing_is_dir} />
              <Icon name="arrow-right" size={14} className="op-arrow" />
              <Side label="Yours" size={i.source_size} date={i.source_modified} />
            </div>
            {many && (
              <div className="seg" role="group" aria-label={`What to do with ${baseName(i.existing)}`}>
                {MODES.map((m) => {
                  const disabled = busy || (m.key === "replace" && !canReplace(i));
                  return (
                    <button
                      key={m.key}
                      type="button"
                      className={`seg-btn${picks[idx] === m.key ? " on" : ""}`}
                      disabled={disabled}
                      aria-pressed={picks[idx] === m.key}
                      title={m.key === "skip" ? "Leave your file where it is" : undefined}
                      onClick={() => setPick(idx, m.key)}
                    >
                      <Icon name={m.icon} size={14} />
                      {m.label}
                    </button>
                  );
                })}
              </div>
            )}
          </li>
        ))}
      </ul>
      {tooMany && (
        <p className="helper">
          +{clash.count - clash.shown} more not shown. "Replace" is turned off, because I won't replace files you
          can't see.
        </p>
      )}
      {many && !tooMany && (
        <button className="btn primary full" disabled={busy || !allPicked} onClick={applyPicks}>
          <Icon name="check" size={16} />
          Continue with my choices
        </button>
      )}
      <div className="options">
        {!(many && !tooMany) && (
          <button
            className="option danger"
            disabled={busy || clash.items.some((i) => i.existing_is_dir) || tooMany}
            aria-label={many ? "Replace all" : "Replace it"}
            title={tooMany ? "Too many to review. I won't replace files you can't see." : "The existing file goes to the Recycle Bin"}
            onClick={() => applyAll("replace")}
          >
            <Icon name="replace" size={20} />
            <span>
              <span className="opt-title">{many ? "Replace all" : "Replace it"}</span>
              <span className="opt-sub">Old file goes to the Recycle Bin</span>
            </span>
          </button>
        )}
        <button className="option" disabled={busy} aria-label={many ? "Keep both for all" : "Keep both"} onClick={() => applyAll("keep_both")}>
          <Icon name="copy" size={20} />
          <span>
            <span className="opt-title">{many ? "Keep both for all" : "Keep both"}</span>
            <span className="opt-sub">
              {!many && clash.items[0] && clash.items[0].suggested_name
                ? `Yours is saved as ${clash.items[0].suggested_name}`
                : "Yours are saved with new names"}
            </span>
          </span>
        </button>
        <button className="option" disabled={busy} aria-label={many ? "Skip all" : "Skip it"} onClick={() => applyAll("skip")}>
          <Icon name="arrow-right" size={20} />
          <span>
            <span className="opt-title">{many ? "Skip all" : "Skip it"}</span>
            <span className="opt-sub">Your file stays where it is</span>
          </span>
        </button>
        <button className="option" disabled={busy} aria-label="Cancel" onClick={() => onCancel()}>
          <Icon name="x" size={20} />
          <span>
            <span className="opt-title">Cancel</span>
            <span className="opt-sub">Nothing changes</span>
          </span>
        </button>
      </div>
    </aside>
  );
}