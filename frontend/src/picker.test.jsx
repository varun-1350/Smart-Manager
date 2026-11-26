import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FolderPicker } from "./picker.jsx";
import App from "./App.jsx";

const TOKEN = "t".repeat(32);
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

beforeEach(() => {
  window.pywebview = { api: { get_token: () => Promise.resolve(TOKEN) } };
});

afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.restoreAllMocks();
});

const cand = (i, path, extra = {}) => ({
  index: i,
  name: "Archive",
  path,
  parent: path.slice(0, path.lastIndexOf("\\")),
  found_in: "in Documents",
  match: "exact",
  score: 1,
  modified_text: "2026-10-05 12:30",
  items: 12,
  items_capped: false,
  ...extra,
});

const choice = (extra = {}) => ({
  name: "Archive",
  kind: "conflict",
  message: "More than one folder is called 'Archive'.",
  candidates: [cand(0, "D:\\Work\\Archive"), cand(1, "C:\\Users\\me\\Downloads\\Archive")],
  ...extra,
});

describe("FolderPicker", () => {
  it("lists every candidate with its full path and details", () => {
    render(<FolderPicker choice={choice()} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByRole("complementary")).toBeTruthy();
    expect(screen.getByText("D:\\Work\\Archive")).toBeTruthy();
    expect(screen.getByText("C:\\Users\\me\\Downloads\\Archive")).toBeTruthy();
    expect(screen.getByText("Inside: D:\\Work")).toBeTruthy();
    expect(screen.getAllByText(/12 items · modified 2026-10-05 12:30/).length).toBe(2);
    expect(screen.getAllByText("Found in Documents").length).toBe(2);
  });

  it("reports which candidate was chosen, by its position in the server's list", () => {
    const onChoose = vi.fn();
    render(<FolderPicker choice={choice()} busy={false} onChoose={onChoose} onCancel={vi.fn()} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Use this folder" })[1]);
    expect(onChoose).toHaveBeenCalledWith(1);
  });

  it("explains close matches and never presents them as certain", () => {
    const c = choice({
      kind: "uncertain",
      candidates: [cand(0, "D:\\Work\\Archive", { match: "close", score: 0.923 })],
    });
    render(<FolderPicker choice={c} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText(/Nothing is chosen until you pick one/)).toBeTruthy();
    expect(screen.getByText("Similar name (92% match)")).toBeTruthy();
  });

  it("says so when the contents are unknown or the count was capped", () => {
    const c = choice({
      candidates: [
        cand(0, "D:\\A\\X", { items: null }),
        cand(1, "D:\\B\\X", { items: 500, items_capped: true }),
      ],
    });
    render(<FolderPicker choice={c} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText(/Contents unknown/)).toBeTruthy();
    expect(screen.getByText(/500\+ items/)).toBeTruthy();
  });

  it("disables everything while a request is running", () => {
    render(<FolderPicker choice={choice()} busy onChoose={vi.fn()} onCancel={vi.fn()} />);
    screen
      .getAllByRole("button", { name: "Use this folder" })
      .forEach((b) => expect(b.disabled).toBe(true));
    expect(screen.getByRole("button", { name: "Cancel" }).disabled).toBe(true);
  });

  it("closes with the Escape key", () => {
    const onCancel = vi.fn();
    render(<FolderPicker choice={choice()} busy={false} onChoose={vi.fn()} onCancel={onCancel} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCancel).toHaveBeenCalled();
  });

  it("shows paths as text and never as HTML", () => {
    const evil = '<img src=x onerror="alert(1)">';
    const c = choice({ candidates: [cand(0, `D:\\Work\\${evil}`)] });
    render(<FolderPicker choice={c} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText(new RegExp("onerror"))).toBeTruthy();
  });
});

describe("App with the folder panel", () => {
  const quiet = {
    "GET /api/interrupted": () => fake(200, { reports: [], errors: [] }),
    "GET /api/undo": () => fake(200, { steps: [] }),
  };
  const question = {
    turn_id: "turn-1",
    kind: "choose_folder",
    message: "More than one folder is called 'Archive'.",
    digest: "",
    report: null,
    preview: null,
    choice: choice(),
  };
  const executed = {
    turn_id: "turn-2",
    kind: "executed",
    message: "Result: completed\n  t1: found 1 item(s) in C:\\Users\\me\\Downloads\\Archive",
    digest: "",
    preview: null,
    choice: null,
    report: { succeeded: true, status: "completed", partial: false, warnings: [] },
  };

  async function typeAndSend(text) {
    const input = await screen.findByPlaceholderText(/type a request/i);
    fireEvent.change(input, { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
  }

  it("keeps the chat visible, then sends the chosen position with the token", async () => {
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () => fake(200, question),
      "POST /api/choose": () => fake(200, executed),
    });
    render(<App />);
    await typeAndSend("list files in Archive");
    await screen.findByRole("complementary");
    expect(screen.getByText("list files in Archive")).toBeTruthy(); // the chat stays visible
    fireEvent.click(screen.getAllByRole("button", { name: "Use this folder" })[1]);
    await screen.findByText(/Result: completed/);
    const sent = calls.find((c) => c.url === "/api/choose");
    expect(sent.body).toEqual({ turn_id: "turn-1", index: 1 });
    expect(sent.headers["X-Session-Token"]).toBe(TOKEN);
    await waitFor(() => expect(screen.queryByRole("complementary")).toBeNull());
  });

  it("rejects the question when it is cancelled", async () => {
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () => fake(200, question),
      "POST /api/reject": () => fake(200, { ok: true }),
    });
    render(<App />);
    await typeAndSend("list files in Archive");
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    await screen.findByText(/nothing was changed/i);
    expect(calls.find((c) => c.url === "/api/reject").body).toEqual({ turn_id: "turn-1" });
    expect(calls.some((c) => c.url === "/api/choose")).toBe(false);
  });

  it("replaces an unanswered question when you type a new request", async () => {
    let n = 0;
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () => {
        n += 1;
        return fake(
          200,
          n === 1
            ? question
            : {
                turn_id: "turn-3",
                kind: "clarify",
                message: "Please rephrase.",
                digest: "",
                report: null,
                preview: null,
                choice: null,
              }
        );
      },
      "POST /api/reject": () => fake(200, { ok: true }),
    });
    render(<App />);
    await typeAndSend("list files in Archive");
    await screen.findByRole("complementary");
    await typeAndSend("something else");
    await screen.findByText("Please rephrase.");
    expect(calls.find((c) => c.url === "/api/reject").body).toEqual({ turn_id: "turn-1" });
    expect(screen.queryByRole("complementary")).toBeNull();
  });
});