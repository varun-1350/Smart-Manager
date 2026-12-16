import { useState, useRef, useEffect } from "react";
import { copyText } from "./clipboard.js";
import {
  describeOp,
  looksLikeFile,
  pathParts,
  shortPath,
  shortScope,
  summarizeReport,
} from "./format.js";
import { Icon } from "./icons.jsx";
import { RevealButton } from "./RevealButton.jsx";

// Everything here renders server text as TEXT. File names are untrusted input, so there is
// no dangerouslySetInnerHTML anywhere in this app.

export function CopyButton({ text, label = "Copy", compact = false }) {
  const [state, setState] = useState("idle");
  const click = async () => {
    const ok = await copyText(text);
    setState(ok ? "done" : "failed");
    setTimeout(() => setState("idle"), 1800);
  };
  const shown =
    state === "done" ? "Copied" : state === "failed" ? "Select it and press Ctrl+C" : label;
  return (
    <button
      type="button"
      className="icon-btn small"
      onClick={click}
      title={shown}
      aria-label={compact ? label : undefined}
    >
      <Icon name={state === "done" ? "check" : "copy"} size={15} />
      {!compact && <span>{shown}</span>}
    </button>
  );
}

export function Pre({ text }) {
  return (
    <div className="prewrap">
      <pre className="pre">{text}</pre>
      <CopyButton text={text} compact label="Copy" />
    </div>
  );
}

const TEXT_ICON = {
  error: "alert",
  blocked: "alert",
  name_clash: "alert",
  unsupported: "info",
  clarify: "info",
  rejected: "x",
  choose_folder: "folder",
};

export function AssistantText({ kind, text, title }) {
  const icon = TEXT_ICON[kind];
  return (
    <div className={`assistant-text ${kind || ""}`} title={title}>
      {icon && <Icon name={icon} size={16} className="at-icon" />}
      <span>{text}</span>
    </div>
  );
}

function PathChip({ path }) {
  const { folder, name } = pathParts(path);
  return (
    <span className="chip-path" title={path}>
      <Icon name={looksLikeFile(path) ? "file" : "folder"} size={13} />
      {folder && (
        <>
          <span className="chip-folder">{folder}</span>
          <span className="chip-sep">/</span>
        </>
      )}
      <span className="chip-name">{name}</span>
    </span>
  );
}

const RISK_LABEL = { low: "Low", medium: "Medium", high: "High", destructive: "Delete" };

function OperationRow({ op }) {
  const d = describeOp(op);
  return (
    <li className={`op-row ${op.risk}`}>
      <span className={`op-icon ${op.risk}`}>
        <Icon name={d.icon} size={16} />
      </span>
      <div className="op-main">
        <div className="op-line">
          <span className="op-label">{d.label}</span>
          {d.from && <PathChip path={d.from} />}
          {d.to && (
            <>
              <Icon name="arrow-right" size={14} className="op-arrow" />
              <PathChip path={d.to} />
            </>
          )}
          {d.at && <PathChip path={d.at} />}
        </div>
        {d.note && <div className="op-note">{d.note}</div>}
        {(op.warnings || []).map((w, i) => (
          <div key={i} className="note">
            {w}
          </div>
        ))}
      </div>
      {op.risk !== "low" && (
        <span className={`risk-tag ${op.risk}`}>{RISK_LABEL[op.risk] || op.risk}</span>
      )}
    </li>
  );
}

const SHOW_FIRST = 30;
const STATE_LINE = {
  approved: "Approved",
  rejected: "Rejected · Nothing was changed",
  stopped: "Not run",
};
const STATE_ICON = { approved: "check", rejected: "x", stopped: "alert" };

export function ApprovalCard({ item, busy, onApprove, onReject }) {
  const { turn, state } = item; // waiting | working | approved | rejected | stopped
  const preview = turn.preview;
  const ops = preview ? preview.operations : [];
  const reads = preview ? preview.reads : [];
  const count = ops.length;
  const active = state === "waiting" || state === "working";
  const [showAll, setShowAll] = useState(false);
  const [details, setDetails] = useState(false);
  const [open, setOpen] = useState(false);

  const stateText =
    state === "approved" && count
      ? `Approved ${count} change${count === 1 ? "" : "s"}`
      : STATE_LINE[state];

  if (!active && !open) {
    return (
      <div className="card approval collapsed">
        <button className="collapse-head" onClick={() => setOpen(true)} aria-expanded="false">
          <Icon name={STATE_ICON[state] || "info"} size={15} />
          <span>{stateText}</span>
          <Icon name="chevron-right" size={15} />
        </button>
      </div>
    );
  }

  const shown = showAll ? ops : ops.slice(0, SHOW_FIRST);
  const hasDelete = ops.some((o) => o.risk === "destructive");
  return (
    <div className="card approval">
      {active ? (
        <div className="card-head">
          <span className="card-icon">
            <Icon name="shield" size={18} />
          </span>
          <div>
            <div className="card-title">
              {count ? `Review ${count} change${count === 1 ? "" : "s"}` : "Review"}
            </div>
            <div className="card-sub">Nothing changes until you approve</div>
          </div>
        </div>
      ) : (
        <button className="collapse-head" onClick={() => setOpen(false)} aria-expanded="true">
          <Icon name={STATE_ICON[state] || "info"} size={15} />
          <span>{stateText}</span>
          <Icon name="chevron-down" size={15} />
        </button>
      )}

      {!preview && <Pre text={turn.message} />}
      {reads.map((r) => (
        <div key={r.task_id} className="read-line" title={r.scope}>
          <Icon name="search" size={14} />
          <span>{`Found ${r.count} item${r.count === 1 ? "" : "s"} in ${shortScope(r.scope)}`}</span>
          {r.selection && <span className="muted small-text">{r.selection}</span>}
          {r.truncated && <span className="badge warn">partial</span>}
        </div>
      ))}
      {preview && (
        <ul className="ops">
          {shown.map((op, i) => (
            <OperationRow key={i} op={op} />
          ))}
        </ul>
      )}
      {count > SHOW_FIRST && !showAll && (
        <button className="linkbtn" onClick={() => setShowAll(true)}>
          Show all {count}
        </button>
      )}
      {hasDelete && (
        <div className="hint">
          <Icon name="info" size={14} />
          <span>Deleted items go to the Recycle Bin.</span>
        </div>
      )}
      {preview && (
        <button className="linkbtn" onClick={() => setDetails(!details)} aria-expanded={details}>
          <Icon name={details ? "chevron-down" : "chevron-right"} size={14} />
          Details
        </button>
      )}
      {preview && details && <Pre text={turn.message} />}

      {state === "waiting" && (
        <div className="actions">
          <button
            className="btn primary"
            disabled={busy}
            onClick={() => onApprove(item)}
            title={count ? `Approve ${count} change${count === 1 ? "" : "s"}` : "Approve"}
          >
            <Icon name="check" size={16} />
            Approve
          </button>
          <button className="btn subtle" disabled={busy} onClick={() => onReject(item)}>
            <Icon name="x" size={16} />
            Reject
          </button>
          <CopyButton text={turn.message} compact label="Copy details" />
        </div>
      )}
      {state === "working" && (
        <div className="working">
          <Icon name="loader" size={16} className="spin" />
          <span>Working…</span>
        </div>
      )}
    </div>
  );
}

const STATUS_TEXT = {
  pending: "waiting",
  running: "working…",
  success: "done",
  failed: "failed",
  cancelled: "skipped",
};
const STEP_ICON = {
  pending: "clock",
  running: "loader",
  success: "check",
  failed: "x",
  cancelled: "x",
};

export function ProgressCard({ progress }) {
  return (
    <div className="card progress" role="status">
      <div className="card-head">
        <Icon name="loader" size={16} className="spin" />
        <div className="card-title">Working…</div>
      </div>
      <ul className="steps">
        {progress.tasks.map((t) => (
          <li key={t.task_id} className={`step ${t.status}`}>
            <Icon
              name={STEP_ICON[t.status] || "clock"}
              size={14}
              className={t.status === "running" ? "spin" : ""}
            />
            <span>{t.label}</span>
            <span className="muted">{STATUS_TEXT[t.status] || t.status}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- results
const TONE_ICON = { ok: "check", warn: "alert", bad: "x" };

function StatusPill({ text, tone, message }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`status ${tone}`}>
      <button className="status-pill" onClick={() => setOpen(!open)} aria-expanded={open}>
        <Icon name={TONE_ICON[tone] || "check"} size={15} />
        <span className="status-text">{text}</span>
        <Icon name={open ? "chevron-down" : "chevron-right"} size={15} />
      </button>
      {open && <Pre text={message} />}
    </div>
  );
}

function ResultLine({ line, entry }) {
  const first = entry?.path ?? String(line).split("   ")[0];
  const rest = String(line).slice(first.length).split("   ").filter(Boolean);
  if (/^[A-Za-z]:[\\/]/.test(first)) {
    return (
      <li className="result-line" title={first}>
        <RevealButton path={first} folder={entry?.is_dir} />
        <span className="rl-name">{shortPath(first)}</span>
        {rest.map((r, i) => (
          <span key={i} className="badge">
            {r}
          </span>
        ))}
      </li>
    );
  }
  return <li className="result-line plain">{line}</li>;
}

const READ_FIRST = 8;

function ReadBlock({ output }) {
  const [all, setAll] = useState(false);
  const count = output.count || 0;
  const title =
    output.headline || `Found ${count} item${count === 1 ? "" : "s"} in ${shortScope(output.scope)}`;
  const lines = output.lines || [];
  const priv = output.private || [];
  const sample = output.headline ? [] : output.sample || [];
  const shown = all ? sample : sample.slice(0, READ_FIRST);
  const beyond = count - sample.length;
  return (
    <div className="read">
      <div className="read-head" title={output.scope}>
        <Icon name={output.headline ? "info" : "search"} size={15} />
        <span>{title}</span>
        {output.truncated && <span className="badge warn">partial</span>}
      </div>
      {priv.length > 0 && <Pre text={priv.join("\n")} />}
      {lines.length > 0 && (
        <ul className="read-lines">
          {lines.map((l, i) => (
            <ResultLine key={i} line={l} entry={output.entries?.[i]} />
          ))}
        </ul>
      )}
      {shown.length > 0 && (
        <ul className="read-lines">
          {shown.map((p, i) => (
            <li key={p} className="result-line" title={p}>
              <RevealButton path={p} folder={output.entries?.[i]?.is_dir} />
              <span className="rl-name">{shortPath(p)}</span>
            </li>
          ))}
        </ul>
      )}
      {sample.length > READ_FIRST && !all && (
        <button className="linkbtn" onClick={() => setAll(true)}>
          Show all {sample.length}
        </button>
      )}
      {beyond > 0 && sample.length > 0 && (
        <div className="muted small-text">and {beyond} more not shown</div>
      )}
    </div>
  );
}

export function ResultView({ turn }) {
  const r = turn.report || {};
  const reads = (r.results || []).filter((x) => x.output && x.output.count !== undefined);
  const hasOutcomes = (r.outcomes || []).length > 0;
  const { text, tone } = summarizeReport(r);
  const showPill = hasOutcomes || !r.succeeded || reads.length === 0;
  return (
    <div className="result">
      {!hasOutcomes && reads.map((x) => <ReadBlock key={x.task_id} output={x.output} />)}
      {showPill && <StatusPill text={text} tone={tone} message={turn.message} />}
      {(r.warnings || []).map((w, i) => (
        <div key={i} className="note">
          {w}
        </div>
      ))}
    </div>
  );
}

export function UndoResult({ outcomes }) {
  return (
    <div className="read">
      <div className="read-head">
        <Icon name="undo" size={15} />
        <span>Undo</span>
      </div>
      <ul className="read-lines">
        {outcomes.map((o, i) => (
          <li key={i} className="result-line">
            <span className={`badge ${o.status}`}>{o.status}</span>
            <span>{o.message}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function UndoDialog({ title, steps, later = [], busy, onConfirm, onCancel, onSkip }) {
  const close = useRef(null);
  useEffect(() => { close.current?.focus(); }, []);
  return (
    <div className="card undo" role="dialog" aria-label={title}
      onKeyDown={event => { if (!busy && event.key === "Escape") onCancel(); }}>
      <div className="card-head">
        <span className="card-icon">
          <Icon name="undo" size={18} />
        </span>
        <div className="card-title">{title}</div>
      </div>
      {steps.length === 0 ? (
        <div className="muted">Nothing to undo.</div>
      ) : (
        <ul>
          {steps.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      )}
      {later.length > 0 && (
        <div className="muted">
          After this, you can also undo {later.length} earlier change{later.length === 1 ? "" : "s"},
          newest first:
          <ul>
            {later.map((e) => (
              <li key={e.run_id}>{e.title}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="actions">
        {steps.length > 0 && (
          <button className="btn primary" disabled={busy} onClick={onConfirm}>
            <Icon name="undo" size={16} />
            Yes, undo these
          </button>
        )}
        {onSkip && (
          <button
            className="btn subtle"
            disabled={busy}
            onClick={onSkip}
            title="Stop offering to undo this change. Your files are not touched."
          >
            Forget this change
          </button>
        )}
        <button ref={close} className="btn subtle" disabled={busy} onClick={onCancel}>
          Close
        </button>
      </div>
    </div>
  );
}

export function RecoveryPanel({ reports, errors, busy, onUndo, onDismiss }) {
  if (!reports.length && !errors.length) return null;
  return (
    <div className="banner warn">
      <strong>
        <Icon name="alert" size={15} /> An earlier run didn't finish.
      </strong>
      {errors.map((e, i) => (
        <div key={i} className="note">
          Couldn't read a journal file: {e}
        </div>
      ))}
      {reports.map((r) => (
        <div key={r.run_id} className="run">
          {r.damaged && (
            <div className="note">This record is partly damaged, so it may be incomplete.</div>
          )}
          <ul>
            {r.unknown.map((s) => (
              <li key={s.index}>
                {s.description}{" "}
                <span className="muted">
                  ({s.state.replace("_", " ")}) {s.note}
                </span>
              </li>
            ))}
          </ul>
          <div className="row">
            {r.undo_preview.length > 0 && (
              <button disabled={busy} onClick={() => onUndo(r)}>
                Undo what was done…
              </button>
            )}
            <button disabled={busy} onClick={() => onDismiss(r)}>
              I've checked, dismiss
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
