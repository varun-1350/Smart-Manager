import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api.js";

const DAYS = [30, 90, 365];

const size = (n) =>
  n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

// Shows how much space the app's own files use, and cleans up old ones after a confirmation.
export function StoragePanel() {
  const [days, setDays] = useState(90);
  const [info, setInfo] = useState(null);
  const [asking, setAsking] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const version = useRef(0);
  const load = useCallback(async (d) => {
    const id = ++version.current;
    try {
      const result = await api.getMaintenance(d);
      if (version.current !== id) return;
      setInfo(result);
      setError("");
    } catch (e) {
      if (version.current === id) setError(e.message);
    }
  }, []);

  useEffect(() => {
    load(days);
  }, [days, load]);

  const clean = async () => {
    setAsking(false);
    setMessage("");
    try {
      const out = await api.runCleanup(days, info.revision);
      setMessage(
        `Deleted ${out.deleted} file${out.deleted === 1 ? "" : "s"}, freed ${size(out.freed_bytes)}.` +
          (out.skipped ? ` ${out.skipped} changed in the meantime and were left alone.` : "") +
          (out.failed.length ? ` ${out.failed.length} couldn't be deleted.` : "")
      );
      await load(days);
    } catch (e) {
      await load(days);
      setError(e.message);
    }
  };

  if (!info) return error ? <div className="note">{error}</div> : null;
  const u = info.usage;
  const c = info.cleanup;
  const count = c.journals + c.backups;
  return (
    <div className="setting">
      <strong>Storage</strong>
      <div className="muted">
        Safety journals: {u.journals} ({size(u.journal_bytes)}) · edit backups: {u.backups} (
        {size(u.backup_bytes)}) · history database: {size(u.database_bytes)}
      </div>
      <div className="row">
        <label>
          Older than{" "}
          <select
            aria-label="Older than"
            value={days}
            onChange={(e) => {
              setInfo(null);
              setDays(Number(e.target.value));
              setAsking(false);
              setMessage("");
            }}
          >
            {DAYS.map((d) => (
              <option key={d} value={d}>
                {d} days
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="muted">
        {count === 0
          ? "Nothing to clean up."
          : `Would delete ${c.journals} journal${c.journals === 1 ? "" : "s"} and ${c.backups} backup${c.backups === 1 ? "" : "s"} (${size(c.bytes)}).`}
        {c.kept_needed > 0 && ` ${c.kept_needed} old one${c.kept_needed === 1 ? " is" : "s are"} kept because an undo or recovery may still need ${c.kept_needed === 1 ? "it" : "them"}.`}
        {c.unreadable > 0 && ` ${c.unreadable} journal${c.unreadable === 1 ? "" : "s"} couldn't be read and ${c.unreadable === 1 ? "was" : "were"} left alone.`}
      </div>
      {count > 0 && !asking && (
        <div className="row">
          <button onClick={() => setAsking(true)}>Clean up…</button>
        </div>
      )}
      {asking && (
        <div className="note">
          Delete these {count} file{count === 1 ? "" : "s"}? Only Smart Manager's own records are
          affected, never your files.
          <div className="row">
            <button className="primary" onClick={clean}>
              Yes, delete
            </button>
            <button onClick={() => setAsking(false)}>No</button>
          </div>
        </div>
      )}
      {message && <div className="muted">{message}</div>}
      {error && <div className="note">{error}</div>}
    </div>
  );
}