import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App.jsx";

const TOKEN = "t".repeat(32);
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
  });

  it("offers the undo button when there is something to undo", async () => {
    installFetch({
      ...quiet,
      "GET /api/undo": () => fake(200, { steps: ["Move a.pdf back"], entries: [{ run_id: "1.jsonl", title: "t", steps: 1, partial: false }] }),
    });
    render(<App />);
    await screen.findByRole("button", { name: "Undo last change" });
  });

  it("opens History from the sidebar", async () => {
    installFetch({ ...quiet, "GET /api/history?limit=50": () => fake(200, { items: [], next_before: null }) });
    render(<App />);
    const button = await screen.findByRole("button", { name: "History" });
    fireEvent.click(button);
    await screen.findByText("Nothing here yet.");
  });
});