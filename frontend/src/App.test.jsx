import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App.jsx";

const TOKEN = "t".repeat(32);

it.each(["delete", "please recycle", "get rid of"])("asks which duplicate to retain for %s", async (action) => {
  const calls = installFetch({...quiet, "POST /api/message": () => fake(200, turn("blocked"))});
  render(<App />);
  await typeAndSend(action + " duplicate files in Downloads");
  expect(calls.some(c => c.url === "/api/message")).toBe(false);
  fireEvent.click(screen.getByText("Newest modified"));
  fireEvent.click(screen.getByRole("button", {name: "Send"}));
  await waitFor(() => expect(calls.find(c => c.url === "/api/message")?.body.text)
    .toBe(action + " duplicate files in Downloads keeping the newest"));
});

it("retries a limited lookup and reveals the exact result in Explorer", async () => {
  const path = "D:\\Work\\archives\\my   file.pdf";
  const calls = installFetch({
    ...quiet,
    "POST /api/message": ({body}) => fake(200, body.deep_search
      ? turn("executed", { report: { succeeded: true, results: [{ task_id: "t1",
        output: { count: 1, scope: "archives", sample: [path], entries: [{ path, is_dir: false }] } }] } })
      : turn("blocked", { message: "Folder missing", can_search_deeper: true })),
    "POST /api/reveal": () => fake(400, { detail: "File moved" }),
  });
  render(<App />);
  const text = "show all files in archives";
  await typeAndSend(text);
  fireEvent.click(await screen.findByRole("button", { name: "Search deeper" }));
  fireEvent.click(await screen.findByRole("button", { name: /in File Explorer/ }));
  expect(await screen.findByText("File moved")).toBeTruthy();
  expect(calls.filter(c => c.url === "/api/message").map(c => c.body))
    .toEqual([{ text }, { text, deep_search: true }]);
  expect(calls.find(c => c.url === "/api/reveal").body).toEqual({ path });
});
const DIGEST = "d".repeat(64);

const fake = (status, data) => ({ ok: status < 400, status, json: async () => data });

function installFetch(routes) {
  const calls = [];
  globalThis.fetch = vi.fn((url, init = {}) => {
    const call = {
      url,
      method: init.method || "GET",
      body: init.body ? JSON.parse(init.body) : undefined,
      headers: init.headers,
    };
    calls.push(call);
    const handler = routes[`${call.method} ${url}`];
    return Promise.resolve(handler ? handler(call) : fake(404, { detail: "no route" }));
  });
  return calls;
}

const quiet = {
  "POST /api/context/reset": () => fake(200, { ok: true }),
  "GET /api/interrupted": () => fake(200, { reports: [], errors: [] }),
  "GET /api/undo": () => fake(200, { steps: [], entries: [] }),
};

async function typeAndSend(text) {
  const input = await screen.findByPlaceholderText(/message smart manager/i);
  await waitFor(() => expect(input.disabled).toBe(false));
  fireEvent.change(input, { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

const turn = (kind, extra = {}) => ({
  turn_id: "t", kind, message: "", digest: "", report: null, preview: null, choice: null, clash: null, ...extra,
});

beforeEach(() => {
  window.pywebview = { api: { get_token: () => Promise.resolve(TOKEN) } };
});

afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.restoreAllMocks();
});

const MOVE_OP = {
  task_id: "t1", action: "move_file",
  description: "Move D:\\Work\\Inbox\\a.pdf -> D:\\Work\\Archive\\a.pdf",
  source: "D:\\Work\\Inbox\\a.pdf", destination: "D:\\Work\\Archive\\a.pdf", risk: "high", warnings: [],
};

describe("App", () => {
  it("shows the welcome screen and the minimal header", async () => {
    installFetch(quiet);
    render(<App />);
    await screen.findByText("How can I help with your files?");
    expect(screen.getByText("Local • Offline")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy chat" }).disabled).toBe(true);
  });

  it("approves exactly what the server showed, with the session token", async () => {
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () =>
        fake(200, turn("needs_approval", {
          turn_id: "turn-1", message: "RAW PREVIEW", digest: DIGEST,
          preview: { reads: [], notes: [], needs_approval: true, operations: [MOVE_OP] },
        })),
      "POST /api/approve": () =>
        fake(200, turn("executed", {
          turn_id: "turn-2", message: "Result: completed",
          report: { succeeded: true, status: "completed", partial: false, warnings: [], results: [],
            outcomes: [{ index: 0, task_id: "t1", action: "move_file", description: "Move", status: "done", message: "ok",
              output: { source: "D:\\Work\\Inbox\\a.pdf", destination: "D:\\Work\\Archive\\a.pdf" } }] },
        })),
    });
    render(<App />);
    await typeAndSend("move a.pdf to Archive");
    await screen.findByText("Review 1 change");
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    await screen.findByText("Moved a.pdf to Archive");

    const sent = calls.find((c) => c.url === "/api/approve");
    expect(sent.body).toEqual({ turn_id: "turn-1", digest: DIGEST });
    expect(sent.headers["X-Session-Token"]).toBe(TOKEN);
  });

  it("shows file names as text and never as HTML", async () => {
    const evil = '<img src=x onerror="alert(1)">.pdf';
    installFetch({ ...quiet, "POST /api/message": () => fake(200, turn("clarify", { message: evil })) });
    render(<App />);
    await typeAndSend("anything");
    await screen.findByText(evil);
    expect(document.querySelector("img")).toBeNull();
  });

  it("does not run anything when the request is rejected", async () => {
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () =>
        fake(200, turn("needs_approval", {
          turn_id: "turn-1", message: "Planned changes", digest: DIGEST,
          preview: { reads: [], notes: [], needs_approval: true, operations: [MOVE_OP] },
        })),
      "POST /api/reject": () => fake(200, { ok: true }),
    });
    render(<App />);
    await typeAndSend("delete a.pdf");
    fireEvent.click(await screen.findByRole("button", { name: /reject/i }));
    await screen.findByText(/Rejected/);
    expect(calls.some((c) => c.url === "/api/approve")).toBe(false);
  });

  it("keeps the approval available when rejection fails", async () => {
    installFetch({
      ...quiet,
      "POST /api/message": () => fake(200, turn("needs_approval", {
        digest: DIGEST, preview: { reads: [], notes: [], operations: [MOVE_OP] },
      })),
      "POST /api/reject": () => fake(500, { detail: "Could not reject" }),
    });
    render(<App />);
    await typeAndSend("move a.pdf");
    fireEvent.click(await screen.findByRole("button", { name: /reject/i }));
    await screen.findByText("Could not reject");
    expect(screen.getByRole("button", { name: /^reject$/i }).disabled).toBe(false);
  });

  it("restores the draft after browsing earlier requests", async () => {
    installFetch({ ...quiet, "POST /api/message": () => fake(200, turn("clarify", { message: "Try again" })) });
    render(<App />);
    await typeAndSend("first");
    await screen.findByText("Try again");
    const input = screen.getByPlaceholderText(/message smart manager/i);
    fireEvent.change(input, { target: { value: "draft" } });
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(input.value).toBe("first");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(input.value).toBe("draft");
  });

  it("clears the screen with New chat", async () => {
    installFetch({ ...quiet, "POST /api/message": () => fake(200, turn("clarify", { message: "Please rephrase." })) });
    render(<App />);
    await typeAndSend("hmm");
    await screen.findByText("Please rephrase.");
    const button = screen.getByRole("button", { name: "New chat" });
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(screen.queryByText("Please rephrase.")).toBeNull());
    await screen.findByText("How can I help with your files?");
    const input = screen.getByPlaceholderText(/message smart manager/i);
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(input.value).toBe("");
  });

  it("never overlaps polls or revives progress after a command finishes", async () => {
    let finish, reply;
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () => new Promise(resolve => { finish = resolve; }),
      "GET /api/progress": () => new Promise(resolve => { reply = resolve; }),
    });
    render(<App />);
    await typeAndSend("list files");
    await waitFor(() => expect(reply).toBeTypeOf("function"), { timeout: 2500 });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 550)); });
    expect(calls.filter(c => c.url === "/api/progress")).toHaveLength(1);
    await act(async () => finish(fake(200, turn("clarify", { message: "Finished" }))));
    await screen.findByText("Finished");
    await act(async () => reply(fake(200, {
      running: true, tasks: [{ task_id: "t1", label: "Stale operation", status: "running" }],
    })));
    expect(screen.queryByText("Stale operation")).toBeNull();
  });

  it("reports an unavailable desktop bridge", async () => {
    window.pywebview.api.get_token = () => Promise.reject(new Error("offline"));
    render(<App />);
    await screen.findByRole("button", { name: "Retry connection" });
  });

  it("recovers an approval result without submitting twice", async () => {
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () => fake(200, turn("needs_approval", {
        digest: DIGEST, preview: { reads: [], notes: [], operations: [MOVE_OP] },
      })),
      "POST /api/approve": () => Promise.reject(new Error("lost")),
      "GET /api/approval/t": () => fake(200, turn("error", { message: "Recovered result" })),
    });
    render(<App />);
    await typeAndSend("move a.pdf");
    fireEvent.click(await screen.findByRole("button", { name: /^approve$/i }));
    await screen.findByText("Recovered result");
    expect(calls.filter(c => c.url === "/api/approve")).toHaveLength(1);
  });

  it("offers the undo button when there is something to undo", async () => {
    installFetch({
      ...quiet,
      "GET /api/undo": () => fake(200, { steps: ["Move a.pdf back"], entries: [{ run_id: "1.jsonl", title: "t", steps: 1, partial: false }] }),
    });
    render(<App />);
    await screen.findByRole("button", { name: "Undo last change" });
    await typeAndSend("undo that");
    await screen.findByText("Undo the last change?");
  });

  it("opens History from the sidebar", async () => {
    installFetch({ ...quiet, "GET /api/history?limit=50": () => fake(200, { items: [], next_before: null }) });
    render(<App />);
    const button = await screen.findByRole("button", { name: "History" });
    fireEvent.click(button);
    await screen.findByText("Nothing here yet.");
  });
});
