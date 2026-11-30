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
];
const MAX_RECALL = 50;
const NO_ACTIONS = ["info", "undo", "choose_folder", "name_clash"];

export default function App() {
  const [phase, setPhase] = useState("starting"); // starting | needs-token | ready
  const [tokenInput, setTokenInput] = useState("");
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false); // a request is running (progress is polled)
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
  const recallRef = useRef({ list: [], pos: -1 });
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
    async (fn) => {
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
    } catch {
      /* undo is a convenience; failing to check isn't worth an error message */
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
    endRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [items, dialog, progress]);

  // Put the cursor back in the box whenever a request finishes.
  useEffect(() => {
    if (phase === "ready" && !busy && !booting && !panel) inputRef.current?.focus?.();
  }, [phase, busy, booting, panel]);

  // While a request runs, ask the server what it is doing. This endpoint is never blocked.
  useEffect(() => {
    if (!busy) {
      setProgress(null);
      return undefined;
    }
    const timer = setInterval(async () => {
      try {
        const p = await api.getProgress();
        setProgress(p.running && p.tasks.length ? p : null);
      } catch {
        /* progress is only a nicety */
      }
    }, 500);
    return () => clearInterval(timer);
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
        setChoice({ ...turn.choice, turn_id: turn.turn_id });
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
        add({ role: "assistant", kind: turn.kind, text: turn.message });
      }
    },
    [add]
  );

  const submit = async (e) => {
    e.preventDefault();
    const value = text.trim();
    if (!value || busy || booting) return;
    setText("");
    lastRequestRef.current = value;
    const recall = recallRef.current;
    if (recall.list[recall.list.length - 1] !== value) {
      recall.list.push(value);
      if (recall.list.length > MAX_RECALL) recall.list.shift();
    }
    recall.pos = -1;
    add({ role: "user", text: value });
    const open = choice || clash;
    if (open) {
      // a new request replaces an unanswered question
      setChoice(null);
      setClash(null);
      await run(() => api.reject(open.turn_id));
    }
    const turn = await run(() => api.sendMessage(value));
    if (turn) {
      showTurn(turn);
      if (turn.kind === "executed") await refreshUndo();
    }
  };

  // Up/Down walk through earlier requests, like a terminal.
  const onKeyDown = (e) => {
    const recall = recallRef.current;
    if (e.key === "ArrowUp" && recall.list.length) {
      e.preventDefault();
      recall.pos = recall.pos < 0 ? recall.list.length - 1 : Math.max(0, recall.pos - 1);
      setText(recall.list[recall.pos]);
    } else if (e.key === "ArrowDown" && recall.pos >= 0) {
      e.preventDefault();
      recall.pos += 1;
      if (recall.pos >= recall.list.length) {
        recall.pos = -1;
        setText("");
      } else {
        setText(recall.list[recall.pos]);
      }
    }
  };

  const answerClash = async (mode, items) => {
    const current = clash;
    setClash(null);
    const turn = await run(() => api.resolveClash(current.turn_id, mode, items));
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
    const turn = await run(() => api.chooseFolder(current.turn_id, index));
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
    if (turn.kind === "executed") await refreshUndo();
  };

  const dismissChoice = async () => {
    const current = choice;
    setChoice(null);
    await run(() => api.reject(current.turn_id));
    add({ role: "assistant", kind: "info", text: "Okay, nothing was changed." });
  };

  const approve = async (item) => {
    patch(item.id, { state: "working" });
    // The digest sent back is the one the server gave us for THIS preview.
    const turn = await run(() => api.approve(item.turn.turn_id, item.turn.digest));
    if (!turn) {
      patch(item.id, { state: "waiting" }); // the call failed; the preview is still valid
      return;
    }
    patch(item.id, { state: turn.kind === "executed" ? "approved" : "stopped" });
    showTurn(turn);
    if (turn.kind === "executed") await refreshUndo();
  };

  const reject = async (item) => {
    patch(item.id, { state: "rejected" });
    await run(() => api.reject(item.turn.turn_id));
  };

  const stop = () => {
    api.cancel().catch(() => {});
  };

  const openUndo = async () => {
    const data = await run(() => api.getUndoPreview());
    if (data)
      setDialog({
        kind: "last",
        title: "Undo the last change?",
        steps: data.steps,
        entry: (data.entries || [])[0] || null,
        later: (data.entries || []).slice(1),
      });
  };

  const confirmUndo = async () => {
    const d = dialog;
    const data = await run(() => (d.kind === "last" ? api.undo() : api.undoRun(d.runId)));
    setDialog(null);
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
    const ok = await copyText(buildTranscript(items));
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
  const newChat = () => {
    setItems([]);
    setPanel(null);
    setDialog(null);
    lastRequestRef.current = "";
  };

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

        <div className="scroll">
          <div className="column">
            <RecoveryPanel
              reports={recovery.reports}
              errors={recovery.errors}
              busy={locked}
              onUndo={(r) =>
                setDialog({
                  kind: "run",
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
                    Everything runs on this computer. Anything risky waits for your approval.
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
              {progress && <ProgressCard progress={progress} />}
              <div ref={endRef} />
            </section>
          </div>
        </div>

        <div className={panel ? "composer-wrap hidden" : "composer-wrap"}>
          <div className="column">
            <form className="composer" onSubmit={submit}>
              <div className="pill-input">
                <input
                  ref={inputRef}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={onKeyDown}
                  placeholder="Message Smart Manager…"
                  maxLength={1000}
                  disabled={locked}
                  autoFocus
                />
                {busy ? (
                  <button
                    type="button"
                    className="send stop"
                    onClick={stop}
                    aria-label="Stop"
                    title="Stops between steps, never in the middle of one"
                  >
                    <Icon name="square" size={14} />
                  </button>
                ) : (
                  <button
                    type="submit"
                    className="send"
                    disabled={!text.trim() || booting}
                    aria-label="Send"
                    title="Send"
                  >
                    <Icon name="arrow-up" size={18} />
                  </button>
                )}
              </div>
              {undoAvailable && !locked && (
                <button
                  type="button"
                  className="undo-btn"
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
        <FolderPicker choice={choice} busy={locked} onChoose={chooseFolder} onCancel={dismissChoice} />
      )}
    </div>
  );
}