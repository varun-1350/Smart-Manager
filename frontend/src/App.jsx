import { useCallback, useEffect, useRef, useState } from "react";
import { MessageActions } from "./actions.jsx";
import * as api from "./api.js";
import { ClashPanel } from "./clash.jsx";
import { copyText } from "./clipboard.js";
import {
  ApprovalCard,
  AssistantText,
  ProgressCard,
  RecoveryPanel,
  ResultView,
  UndoDialog,
  UndoResult,
} from "./components.jsx";
import { shortPath } from "./format.js";
import { Icon } from "./icons.jsx";
import { HistoryPanel, SettingsPanel } from "./panels.jsx";
import { FolderPicker } from "./picker.jsx";
import { Sidebar } from "./sidebar.jsx";
import { buildTranscript } from "./transcript.js";

let nextId = 1;
const newId = () => nextId++;

const EXAMPLES = [
  { icon: "list", text: "list files" },
  { icon: "search", text: "find PDFs" },
  { icon: "folder-plus", text: "create a folder named Test" },
  { icon: "clipboard", text: "copy the path of notes.txt" },
  { icon: "list", text: "tally files in Downloads" },
  { icon: "search", text: "look for duplicate files in Downloads" },
  { icon: "list", text: "show the contents of notes.txt" },
  { icon: "folder-plus", text: "make a copy of notes.txt in Downloads to Archive" },
  { icon: "file", text: "show properties of notes.txt" },
  { icon: "list", text: "list files and folders with sizes" },
  { icon: "file", text: "compress folder Photos into photos.zip" },
  { icon: "folder-plus", text: "unzip photos.zip to Restored" },
];
const MAX_RECALL = 50;
const NO_ACTIONS = ["info", "undo", "choose_folder", "name_clash"];

export default function App() {
  const [phase, setPhase] = useState("starting"); // starting | needs-token | ready
  const [tokenInput, setTokenInput] = useState("");
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false); // a request is running (progress is polled)
  const [canStop, setCanStop] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [undoError, setUndoError] = useState("");
  const follow = useRef(true);
  const trigger = useRef(null);
  const archive = useRef([]);
  const [booting, setBooting] = useState(false); // the start-up checks (no progress polling)
  const [undoAvailable, setUndoAvailable] = useState(false);
  const [dialog, setDialog] = useState(null);
  const [panel, setPanel] = useState(null); // null | "history" | "settings"
  const [collapsed, setCollapsed] = useState(false);
  const [progress, setProgress] = useState(null);
  const [choice, setChoice] = useState(null); // an unanswered "which folder?" question
  const [clash, setClash] = useState(null); // an unanswered "name already used" question
  const [chatCopy, setChatCopy] = useState("");
  const [recovery, setRecovery] = useState({ reports: [], errors: [] });
  const endRef = useRef(null);
  const inputRef = useRef(null);
  const startedRef = useRef(false);
  const recallRef = useRef({ list: [], pos: -1, draft: "" });
  const lastRequestRef = useRef("");

  const add = useCallback((item) => {
    const id = newId();
    const request = lastRequestRef.current;
    setItems((prev) => [...prev, { id, request, ...item }]);
  }, []);
  const patch = useCallback(
    (id, change) =>
      setItems((prev) => prev.map((i) => (i.id === id ? { ...i, ...change } : i))),
    []
  );

  // Runs one API action with the busy flag and error reporting. Returns null on failure.
  const run = useCallback(
    async (fn, cancellable = false) => {
      setCanStop(cancellable);
      setStopping(false);
      setBusy(true);
      try {
        return await fn();
      } catch (e) {
        add({ role: "assistant", kind: "error", text: e.message || "Something went wrong." });
        return null;
      } finally {
        setBusy(false);
      }
    },
    [add]
  );

  const refreshUndo = useCallback(async () => {
    try {
      const data = await api.getUndoPreview();
      setUndoAvailable(data.steps.length > 0);
      setUndoError("");
    } catch {
      setUndoError("Undo history unavailable.");
    }
  }, []);

  const loadRecovery = useCallback(async () => {
    try {
      const data = await api.getInterrupted();
      setRecovery({ reports: data.reports, errors: data.errors });
    } catch (e) {
      add({ role: "assistant", kind: "error", text: e.message });
    }
  }, [add]);

  // 1. get the session token (from the desktop shell, or ask for it in a browser)
  useEffect(() => {
    let alive = true;
    api.getToken().then((t) => {
      if (!alive) return;
      if (t) {
        api.setToken(t);
        setPhase("ready");
      } else {
        setPhase("needs-token");
      }
    }).catch(() => {
      if (alive) setPhase("connection-error");
    });
    return () => {
      alive = false;
    };
  }, []);

  // 2. once connected, check for an interrupted run and for undo (one at a time: the server
  //    answers 409 if two requests overlap). This is "booting", not "busy", so it doesn't poll.
  useEffect(() => {
    if (phase !== "ready" || startedRef.current) return;
    startedRef.current = true;
    (async () => {
      setBooting(true);
      await loadRecovery();
      await refreshUndo();
      setBooting(false);
    })();
  }, [phase, loadRecovery, refreshUndo]);

  useEffect(() => {
    if (follow.current || dialog) {
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      endRef.current?.scrollIntoView?.({ behavior: reduced ? "auto" : "smooth" });
    }
  }, [items, dialog]);

  // Retain plain transcript text separately from mounted result cards.
  useEffect(() => {
    if (items.length <= 100) return;
    const old = items.slice(0, -80).filter(i => i.state !== "waiting" && i.state !== "working");
    if (!old.length) return;
    const retired = new Set(old.map(i => i.id));
    for (const i of old) archive.current.push({ id: i.id, text: buildTranscript([i]) });
    setItems(prev => prev.filter(i => !retired.has(i.id)));
  }, [items]);

  // Put the cursor back in the box whenever a request finishes.
  useEffect(() => {
    if (phase !== "ready" || busy || booting || panel || dialog) return;
    const target = trigger.current;
    trigger.current = null;
    (target?.isConnected ? target : inputRef.current)?.focus?.({ preventScroll: true });
  }, [phase, busy, booting, panel, dialog]);

  // While a request runs, ask the server what it is doing. This endpoint is never blocked.
  useEffect(() => {
    if (!busy) {
      setProgress(null);
      return undefined;
    }
    const controller = new AbortController();
    let timer;
    async function poll() {
      try {
        const p = await api.getProgress(controller.signal);
        if (controller.signal.aborted) return;
        setProgress(p.running && p.tasks.length ? p : null);
      } catch {
        /* progress is only a nicety */
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 500);
    }
    timer = setTimeout(poll, 500);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [busy]);

  const showTurn = useCallback(
    (turn) => {
      if (turn.kind === "name_clash") {
        setClash({ ...turn.clash, turn_id: turn.turn_id });
        add({
          role: "assistant",
          kind: "name_clash",
          text: "Name already in use. Choose what to do on the right.",
        });
      } else if (turn.kind === "choose_folder") {
        setChoice({ ...turn.choice, turn_id: turn.turn_id, retry: turn.can_search_deeper && lastRequestRef.current });
        add({
          role: "assistant",
          kind: "choose_folder",
          text: `Which “${turn.choice.name}”? Choose on the right.`,
        });
      } else if (turn.kind === "needs_approval") {
        add({ role: "assistant", kind: "approval", turn, state: "waiting" });
      } else if (turn.kind === "executed") {
        add({ role: "assistant", kind: "result", turn });
      } else {
        add({ role: "assistant", kind: turn.kind, text: turn.message, deeper: turn.can_search_deeper });
      }
    },
    [add]
  );

  const chooseKeeper = /^(?:(?:could|would|can) you\s+)?(?:please\s+)?(?:delete|remove|get rid of|throw away|throw out|dispose of|discard|trash|recycle|erase)\s+(?:all\s+)?duplicates?\b(?!\.)/i.test(text.trim())
    && !/\bkeep(?:ing)?\s+.+/i.test(text);
  const submit = async (e, retry = null) => {
    e.preventDefault();
    if (!retry && chooseKeeper) return;
    const value = retry || text.trim();
    if (!value || busy || booting || dialog) return;
    follow.current = true;
    const open = choice || clash;
    if (open) {
      if (!(await run(() => api.reject(open.turn_id)))) return;
      setChoice(null);
      setClash(null);
    }
    if (!retry) setText("");
    lastRequestRef.current = value;
    const recall = recallRef.current;
    if (recall.list[recall.list.length - 1] !== value) {
      recall.list.push(value);
      if (recall.list.length > MAX_RECALL) recall.list.shift();
    }
    recall.pos = -1;
    if (retry) add({ role: "assistant", kind: "info", text: "Searching deeper in your workspace and allowed folders…" });
    else add({ role: "user", text: value });
    if (/^undo(?: that| it| last action)?[.!?]*$/i.test(value)) {
      if (undoAvailable) await openUndo();
      else add({ role: "assistant", kind: "info", text: "No reversible changes are available." });
      return;
    }
    const turn = await run(() => api.sendMessage(value, !!retry), true);
    if (turn) {
      showTurn(turn);
      if (turn.report?.undo_available) await refreshUndo();
    }
  };

  // Up/Down walk through earlier requests, like a terminal.
  const onKeyDown = (e) => {
    const recall = recallRef.current;
    if (e.key === "ArrowUp" && recall.list.length) {
      e.preventDefault();
      if (recall.pos < 0) recall.draft = text;
      recall.pos = recall.pos < 0 ? recall.list.length - 1 : Math.max(0, recall.pos - 1);
      setText(recall.list[recall.pos]);
    } else if (e.key === "ArrowDown" && recall.pos >= 0) {
      e.preventDefault();
      recall.pos += 1;
      if (recall.pos >= recall.list.length) {
        recall.pos = -1;
        setText(recall.draft);
      } else {
        setText(recall.list[recall.pos]);
      }
    }
  };

  const answerClash = async (mode, items) => {
    const current = clash;
    setClash(null);
    const turn = await run(() => api.resolveClash(current.turn_id, mode, items), true);
    if (!turn) {
      setClash(current); // the call failed; the question is still open
      return;
    }
    if (mode === "cancel") {
      add({ role: "assistant", kind: "info", text: "Cancelled. Nothing was changed." });
    } else {
      showTurn(turn);
    }
  };

  const chooseFolder = async (index) => {
    const current = choice;
    setChoice(null);
    const turn = await run(() => api.chooseFolder(current.turn_id, index), true);
    if (!turn) {
      setChoice(current); // the call failed; the question is still open
      return;
    }
    const picked = current.candidates[index];
    add({
      role: "assistant",
      kind: "info",
      text: `Using ${shortPath(picked.path)}`,
      title: picked.path,
    });
    showTurn(turn);
    if (turn.report?.undo_available) await refreshUndo();
  };

  const dismissChoice = async () => {
    const current = choice;
    if (!(await run(() => api.reject(current.turn_id)))) return;
    setChoice(null);
    add({ role: "assistant", kind: "info", text: "Okay, nothing was changed." });
  };

  const approve = async (item) => {
    patch(item.id, { state: "working" });
    // The digest sent back is the one the server gave us for THIS preview.
    const turn = await run(() => api.approve(item.turn.turn_id, item.turn.digest), true);
    if (!turn) {
      patch(item.id, { state: "waiting" }); // the call failed; the preview is still valid
      return;
    }
    patch(item.id, { state: turn.kind === "executed" ? "approved" : "stopped" });
    showTurn(turn);
    if (turn.report?.undo_available) await refreshUndo();
  };

  const reject = async (item) => {
    if (await run(() => api.reject(item.turn.turn_id))) {
      patch(item.id, { state: "rejected" });
    }
  };

  const stop = () => {
    setStopping(true);
    api.cancel().catch(() => {
      setStopping(false);
      add({ role: "assistant", kind: "error", text: "Could not send Stop. Check the result." });
    });
  };

  const openUndo = async () => {
    const source = document.activeElement;
    const data = await run(() => api.getUndoPreview());
    if (data) trigger.current = source;
    if (data)
      setDialog({
        kind: "last", revision: data.revision,
        title: "Undo the last change?",
        steps: data.steps,
        entry: (data.entries || [])[0] || null,
        later: (data.entries || []).slice(1),
      });
  };

  const confirmUndo = async () => {
    const d = dialog;
    const data = await run(() => (d.kind === "last" ? api.undo(d.entry?.run_id, d.revision) : api.undoRun(d.runId, d.revision)));
    setDialog(null);
    if (!data) {
      await loadRecovery();
      await refreshUndo();
    }
    if (data) {
      add({ role: "assistant", kind: "undo", outcomes: data.outcomes });
      if (d.kind === "run") await loadRecovery();
      await refreshUndo();
    }
  };

  const skipUndo = async () => {
    const d = dialog;
    setDialog(null);
    await run(() => api.dismissUndo(d.entry.run_id));
    await refreshUndo();
  };

  const dismissRun = async (report) => {
    await run(() => api.dismissRun(report.run_id));
    await loadRecovery();
  };

  const copyChat = async () => {
    const current = items.map(i => ({ id: i.id, text: buildTranscript([i]) }));
    const transcript = [...archive.current, ...current].sort((a, b) => a.id - b.id);
    const ok = await copyText(transcript.map(i => i.text).join("\n\n"));
    setChatCopy(ok ? "Copied" : "Couldn't copy");
    setTimeout(() => setChatCopy(""), 1800);
  };

  const connect = (e) => {
    e.preventDefault();
    if (!tokenInput.trim()) return;
    api.setToken(tokenInput.trim());
    setPhase("ready");
  };

  const waitingForYou = items.some(
    (i) => i.kind === "approval" && (i.state === "waiting" || i.state === "working")
  );
  const canNewChat =
    items.length > 0 && !busy && !booting && !waitingForYou && !choice && !clash;
  const newChat = async () => {
    if (!(await run(api.resetContext))) return;
    recallRef.current = { list: [], pos: -1, draft: "" };
    archive.current = [];
    follow.current = true;
    setText("");
    setItems([]);
    setPanel(null);
    setDialog(null);
    lastRequestRef.current = "";
  };

  if (phase === "connection-error") {
    return <main className="boot"><p role="alert">Local connection failed.</p>
      <button onClick={() => window.location.reload()}>Retry connection</button></main>;
  }

  if (phase === "starting") {
    return (
      <main className="boot">
        <p className="muted">Starting…</p>
      </main>
    );
  }

  if (phase === "needs-token") {
    return (
      <main className="boot">
        <form className="card token" onSubmit={connect}>
          <h1>Smart Manager</h1>
          <p className="muted">Paste the session token printed by the server window.</p>
          <input
            type="password"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder="Session token"
          />
          <button type="submit" className="primary">
            Connect
          </button>
        </form>
      </main>
    );
  }

  // Only the newest change can be undone, so only its message offers the undo icon.
  let latestUndoableId = null;
  for (const i of items) {
    if (i.kind === "result" && i.turn.report && i.turn.report.undo_available) {
      latestUndoableId = i.id;
    }
  }

  const renderItem = (item) => {
    if (item.role === "user") {
      return (
        <div key={item.id} className="msg-user">
          {item.text}
        </div>
      );
    }
    let body;
    let copy = item.text || "";
    if (item.kind === "approval") {
      body = <ApprovalCard item={item} busy={busy} onApprove={approve} onReject={reject} />;
      copy = item.turn.message;
    } else if (item.kind === "result") {
      body = <ResultView turn={item.turn} />;
      copy = item.turn.message;
    } else if (item.kind === "undo") {
      body = <UndoResult outcomes={item.outcomes} />;
    } else {
      body = <AssistantText kind={item.kind} text={item.text} title={item.title} />;
    }
    return (
      <div key={item.id} className="row-assistant">
        <div className="avatar" aria-hidden="true">
          <Icon name="sparkle" size={14} />
        </div>
        <div className="row-body">
          {body}
          {item.deeper && item.request && item === items.at(-1) && (
            <button className="btn subtle" disabled={locked || !!dialog}
              onClick={(e) => submit(e, item.request)}>
              <Icon name="search" size={16} /> Search deeper
            </button>
          )}
          {!NO_ACTIONS.includes(item.kind) && (
            <MessageActions
              text={copy}
              request={item.request}
              canUndo={item.id === latestUndoableId && undoAvailable}
              onUndo={openUndo}
            />
          )}
        </div>
      </div>
    );
  };

  const locked = busy || booting;
  return (
    <div className="app">
      <Sidebar
        collapsed={collapsed}
        onToggle={() => setCollapsed((v) => !v)}
        panel={panel}
        canNewChat={canNewChat}
        onNewChat={newChat}
        onPanel={(p) => setPanel(panel === p ? null : p)}
      />

      <div className="main">
        <header className="topbar">
          <h1 className="title">Smart Manager</h1>
          <span
            className="pill-status"
            title="Smart Manager itself never uses the internet. Everything runs on this computer."
          >
            <span className="dot" />
            Local • Offline
          </span>
          <span className="spacer" />
          <button
            className="icon-btn"
            onClick={copyChat}
            disabled={items.length === 0}
            aria-label="Copy chat"
            title={chatCopy || "Copy chat"}
          >
            <Icon name={chatCopy === "Copied" ? "check" : "copy"} size={18} />
          </button>
        </header>

        <div className="scroll" onScroll={({ currentTarget: el }) => {
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}>
          <div className="column">
            <RecoveryPanel
              reports={recovery.reports}
              errors={recovery.errors}
              busy={locked}
              onUndo={(r) =>
                setDialog({
                  kind: "run", revision: r.revision,
                  runId: r.run_id,
                  title: "Undo what the interrupted run did?",
                  steps: r.undo_preview,
                })
              }
              onDismiss={dismissRun}
            />

            {panel === "history" && (
              <HistoryPanel
                onReuse={(t) => {
                  setText(t);
                  setPanel(null);
                }}
                onClose={() => setPanel(null)}
              />
            )}
            {panel === "settings" && <SettingsPanel onClose={() => setPanel(null)} />}

            <section className={panel ? "chat hidden" : "chat"} aria-live="polite">
              {items.length === 0 && !dialog && (
                <div className="welcome">
                  <div className="welcome-mark">
                    <Icon name="sparkle" size={26} />
                  </div>
                  <h2>How can I help with your files?</h2>
                  <p className="muted">
                    Create, open and copy path run immediately. ZIP operations, copying files, moving, renaming, editing and recycling require approval.
                  </p>
                  <div className="chips">
                    {EXAMPLES.map((ex) => (
                      <button
                        key={ex.text}
                        className="chip"
                        onClick={() => {
                          setText(ex.text);
                          inputRef.current?.focus?.();
                        }}
                      >
                        <Icon name={ex.icon} size={16} />
                        <span>{ex.text}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {undoError && <div role="status">{undoError} <button onClick={refreshUndo}>Retry</button></div>}
              {archive.current.length > 0 && <p className="muted">Older messages are available in Copy chat.</p>}
              {items.map(renderItem)}
              {dialog && (
                <UndoDialog
                  title={dialog.title}
                  steps={dialog.steps}
                  later={dialog.later || []}
                  onSkip={dialog.entry ? skipUndo : undefined}
                  busy={locked}
                  onConfirm={confirmUndo}
                  onCancel={() => setDialog(null)}
                />
              )}
              {busy && stopping && <div role="status">Stopping at the next safe point…</div>}
              {progress && <ProgressCard progress={progress} />}
              <div ref={endRef} />
            </section>
          </div>
        </div>

        <div className={panel ? "composer-wrap hidden" : "composer-wrap"}>
          <div className="column">
            {chooseKeeper && (
              <div className="keeper-options" role="group" aria-label="Which duplicate should be kept?">
                <strong>Keep one copy per group</strong>
                {["oldest", "newest", "first"].map(mode => (
                  <button type="button" key={mode} className="btn subtle" disabled={locked}
                    onClick={() => {
                      setText(text.trim().replace(/[.!?]+$/, "") + " keeping the " + mode);
                      inputRef.current?.focus();
                    }}>
                    {mode === "first" ? "First by path" : mode === "oldest" ? "Oldest modified" : "Newest modified"}
                  </button>
                ))}
                <span>Or type keeping "filename.ext" to keep a specific file.</span>
              </div>
            )}
            <form className="composer" onSubmit={submit}>
              <div className="pill-input">
                <input
                  ref={inputRef}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={onKeyDown}
                  placeholder="Message Smart Manager…"
                  maxLength={1000}
                  disabled={locked || !!dialog}
                  autoFocus
                />
                {busy && !canStop ? <span role="status">Working…</span> : busy ? (
                  <button
                    type="button"
                    className="send stop"
                    onClick={stop}
                    disabled={stopping}
                    aria-label={stopping ? "Stopping" : "Stop"}
                    title="Stops between steps, never in the middle of one"
                  >
                    <Icon name="square" size={14} />
                  </button>
                ) : (
                  <button
                    type="submit"
                    className="send"
                    disabled={!text.trim() || booting || !!dialog || chooseKeeper}
                    aria-label="Send"
                    title="Send"
                  >
                    <Icon name="arrow-up" size={18} />
                  </button>
                )}
              </div>
              {undoAvailable && (
                <button
                  type="button"
                  className="undo-btn"
                  disabled={locked || !!dialog}
                  onClick={openUndo}
                  aria-label="Undo last change"
                  title="Undo last change"
                >
                  <Icon name="undo" size={16} />
                  <span>Undo</span>
                </button>
              )}
            </form>
          </div>
        </div>
      </div>

      {clash && (
        <ClashPanel
          clash={clash}
          busy={locked}
          onChoose={answerClash}
          onCancel={() => answerClash("cancel")}
        />
      )}
      {choice && (
        <FolderPicker choice={choice} busy={locked} onChoose={chooseFolder} onCancel={dismissChoice}
          onDeepSearch={choice.retry ? (e) => submit(e, choice.retry) : null} />
      )}
    </div>
  );
}
