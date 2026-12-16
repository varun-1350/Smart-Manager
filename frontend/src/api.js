let token = null;
let activeId = null;

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function setToken(value) {
  token = value;
}

// Inside the desktop window the shell hands us the token. In a normal browser (development)
// there is no shell, so we return null and the page asks you to paste it.
export async function getToken(attempts = 40) {
  for (let i = 0; i < attempts; i++) {
    const bridge = window.pywebview && window.pywebview.api;
    if (bridge && typeof bridge.get_token === "function") return bridge.get_token();
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  return null;
}

function explain(status, data) {
  if (status === 401) return "The session token is missing or wrong.";
  if (status === 409) return data?.detail || "Another request is still running. Please wait a moment.";
  if (status === 422) return "That request wasn't accepted (it may be too long).";
  if (data && typeof data.detail === "string") return data.detail;
  return `The request failed (${status}).`;
}

async function call(path, method = "GET", body, signal) {
  const isCommand = ["/message", "/approve", "/choose", "/clash"].includes(path);
  if (isCommand) activeId = crypto.randomUUID();
  const requestId = isCommand || path === "/cancel" ? activeId : null;
  if (path === "/cancel" && !requestId) throw new ApiError(409, "No active command.");
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method, signal,
      headers: { ...(requestId ? { "X-Request-ID": requestId } : {}), "Content-Type": "application/json", "X-Session-Token": token || "" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "I can't reach the local server. Is it still running?");
  } finally {
    if (isCommand && requestId === activeId) activeId = null;
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* no body */
  }
  if (!res.ok) throw new ApiError(res.status, explain(res.status, data));
  return data;
}

export const sendMessage = (text, deep = false) =>
  call("/message", "POST", deep ? { text, deep_search: true } : { text });
export const reveal = (path) => call("/reveal", "POST", { path });
export async function approve(turn_id, digest) {
  try {
    const data = await call("/approve", "POST", { turn_id, digest });
    if (data) return data;
  } catch (e) {
    if (e.status && e.status < 500) throw e;
  }
  // A dropped response may have followed a successful change. Never replay it.
  try {
    const result = await call("/approval/" + encodeURIComponent(turn_id));
    if (!result) throw new Error("No result");
    return result;
  } catch {
    return { kind: "error", message: "Outcome unknown. Check history and recovery before retrying." };
  }
}
export const reject = (turn_id) => call("/reject", "POST", { turn_id });
export const cancel = () => call("/cancel", "POST", {});
export const getUndoPreview = () => call("/undo");
export const resetContext = () => call("/context/reset", "POST", {});
export const undo = (run_id, revision) => call("/undo", "POST", { run_id, revision, confirm: true });
export const dismissUndo = (run_id) => call("/undo/dismiss", "POST", { run_id });
export const getInterrupted = () => call("/interrupted");
export const dismissRun = (run_id) => call("/interrupted/dismiss", "POST", { run_id });
export const undoRun = (run_id, revision) =>
  call("/interrupted/undo", "POST", { run_id, revision, confirm: true });
export const getProgress = (signal) => call("/progress", "GET", undefined, signal);
export const getHistory = (before) =>
  call(`/history?limit=50${before ? `&before_id=${before}` : ""}`);
export const getHistoryItem = (id) => call(`/history/${id}`);
export const clearHistory = () => call("/history/clear", "POST", { confirm: true });
export const getSettings = () => call("/settings");
export const setSetting = (key, value) => call("/settings", "POST", { key, value });
export const getInfo = () => call("/info");
export const chooseFolder = (turn_id, index) => call("/choose", "POST", { turn_id, index });
export const resolveClash = (turn_id, mode, items) =>
  call("/clash", "POST", items ? { turn_id, mode, items } : { turn_id, mode });
export const getWorkspace = () => call("/workspace");
export const setWorkspace = (path) => call("/workspace", "POST", { path });
export const forgetFolders = () => call("/folders/forget", "POST", { confirm: true });
export const getFeedbackInfo = () => call("/feedback");
export const sendFeedback = (text, intent) => call("/feedback", "POST", { text, intent });
export const clearFeedback = () => call("/feedback/clear", "POST", { confirm: true });
export const getMaintenance = (days) => call(`/maintenance?days=${days}`);
export const runCleanup = (days, revision) => call("/maintenance/run", "POST", { days, revision, confirm: true });
