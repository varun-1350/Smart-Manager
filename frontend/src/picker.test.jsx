import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ClashPanel } from "./clash.jsx";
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
  it("lists every candidate with a large icon, its place and short badges", () => {
    render(<FolderPicker choice={choice()} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByRole("complementary")).toBeTruthy();
    expect(screen.getByText("D:\\Work")).toBeTruthy();
    expect(screen.getByText("C:\\Users\\me\\Downloads")).toBeTruthy();
    expect(screen.getAllByText("12 items").length).toBe(2);
    expect(screen.getAllByText("2026-10-05 12:30").length).toBe(2);
    expect(screen.getAllByText("in Documents").length).toBe(2);
    expect(screen.getByTitle("D:\\Work\\Archive")).toBeTruthy(); // the full path is on hover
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
    expect(screen.getByText(/No exact match/)).toBeTruthy();
    expect(screen.getByText("92% match")).toBeTruthy();
  });

  it("says so when the contents are unknown or the count was capped", () => {
    const c = choice({
      candidates: [cand(0, "D:\\A\\X", { items: null }), cand(1, "D:\\B\\X", { items: 500, items_capped: true })],
    });
    render(<FolderPicker choice={c} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText("Contents unknown")).toBeTruthy();
    expect(screen.getByText("500+ items")).toBeTruthy();
  });

  it("disables everything while a request is running", () => {
    render(<FolderPicker choice={choice()} busy onChoose={vi.fn()} onCancel={vi.fn()} />);
    screen.getAllByRole("button", { name: "Use this folder" }).forEach((b) => expect(b.disabled).toBe(true));
    expect(screen.getByRole("button", { name: "Cancel" }).disabled).toBe(true);
  });

  it("closes with the Escape key", () => {
    const onCancel = vi.fn();
    render(<FolderPicker choice={choice()} busy={false} onChoose={vi.fn()} onCancel={onCancel} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCancel).toHaveBeenCalled();
  });

  it("shows names as text and never as HTML", () => {
    const evil = '<img src=x onerror="alert(1)">';
    const c = choice({ candidates: [cand(0, "D:\\Work\\x", { name: evil })] });
    render(<FolderPicker choice={c} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText(evil)).toBeTruthy();
  });
});

describe("ClashPanel", () => {
  const item = (extra = {}) => ({
    source: "D:\\In\\a.pdf",
    existing: "D:\\Out\\a.pdf",
    existing_is_dir: false,
    existing_size: 5,
    existing_modified: "2026-10-05 12:30",
    source_size: 2048,
    source_modified: "2026-10-06 09:00",
    suggested_name: "a (2).pdf",
    ...extra,
  });
  const clash = (extra = {}) => ({ count: 1, shown: 1, message: "m", items: [item()], ...extra });

  it("compares the old and new file with short badges", () => {
    render(<ClashPanel clash={clash()} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText("Name already in use")).toBeTruthy();
    expect(screen.getByText("a.pdf")).toBeTruthy();
    expect(screen.getByText("5 B")).toBeTruthy();
    expect(screen.getByText("2 KB")).toBeTruthy();
    expect(screen.getByText("Yours is saved as a (2).pdf")).toBeTruthy();
  });

  it("sends the chosen mode", () => {
    const onChoose = vi.fn();
    const onCancel = vi.fn();
    render(<ClashPanel clash={clash()} busy={false} onChoose={onChoose} onCancel={onCancel} />);
    fireEvent.click(screen.getByRole("button", { name: "Replace it" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep both" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onChoose.mock.calls).toEqual([["replace"], ["keep_both"]]);
    expect(onCancel).toHaveBeenCalled();
  });

  it("never offers to replace a folder or files that can't all be seen", () => {
    const { rerender } = render(
      <ClashPanel clash={clash({ items: [item({ existing_is_dir: true })] })} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />
    );
    expect(screen.getByRole("button", { name: "Replace it" }).disabled).toBe(true);
    rerender(<ClashPanel clash={clash({ count: 12, shown: 8 })} busy={false} onChoose={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText("12 names already in use")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Replace all" }).disabled).toBe(true);
    expect(screen.getByRole("button", { name: "Keep both" }).disabled).toBe(false);
  });
    it("lets you choose per file and sends the list in order", () => {
    const onChoose = vi.fn();
    const two = clash({
      count: 2,
      shown: 2,
      items: [item(), item({ existing: "D:\\Out\\b.pdf", source: "D:\\In\\b.pdf" })],
    });
    render(<ClashPanel clash={two} busy={false} onChoose={onChoose} onCancel={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Continue with my choices" }).disabled).toBe(true);
    const groups = screen.getAllByRole("group");
    fireEvent.click(groups[0].querySelector("button:nth-child(1)")); // Replace for a.pdf
    fireEvent.click(groups[1].querySelector("button:nth-child(3)")); // Skip for b.pdf
    fireEvent.click(screen.getByRole("button", { name: "Continue with my choices" }));
    expect(onChoose).toHaveBeenCalledWith("keep_both", ["replace", "skip"]);
  });

  it("offers Skip for all at once", () => {
    const onChoose = vi.fn();
    render(<ClashPanel clash={clash()} busy={false} onChoose={onChoose} onCancel={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Skip it" }));
    expect(onChoose).toHaveBeenCalledWith("skip");
  });
});

describe("App with the drawers", () => {
  const quiet = {
    "GET /api/interrupted": () => fake(200, { reports: [], errors: [] }),
    "GET /api/undo": () => fake(200, { steps: [], entries: [] }),
  };
  const question = {
    turn_id: "turn-1",
    kind: "choose_folder",
    message: "More than one folder is called 'Archive'.",
    digest: "",
    report: null,
    preview: null,
    clash: null,
    choice: { turn_id: "ignored", ...choice() },
  };
  const executed = {
    turn_id: "turn-2",
    kind: "executed",
    message: "Result: completed",
    digest: "",
    preview: null,
    choice: null,
    clash: null,
    report: {
      succeeded: true, status: "completed", partial: false, warnings: [], outcomes: [],
      results: [{ task_id: "t1", status: "success", output: {
        count: 1, scope: "C:\\Users\\me\\Downloads\\Archive", truncated: false,
        sample: ["C:\\Users\\me\\Downloads\\Archive\\x.pdf"], headline: "", lines: [], private: [] } }],
    },
  };

  async function typeAndSend(text) {
    const input = await screen.findByPlaceholderText(/message smart manager/i);
    await waitFor(() => expect(input.disabled).toBe(false));
    fireEvent.change(input, { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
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
    await screen.findByText("Found 1 item in Archive");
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
    await screen.findByText("Okay, nothing was changed.");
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
            : { turn_id: "turn-3", kind: "clarify", message: "Please rephrase.", digest: "", report: null, preview: null, choice: null, clash: null }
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

  it("opens the name-clash drawer and sends the chosen mode", async () => {
    const clashTurn = {
      turn_id: "turn-9", kind: "name_clash", message: "m", digest: "", report: null, preview: null, choice: null,
      clash: { count: 1, shown: 1, message: "m", items: [{
        source: "D:\\In\\a.pdf", existing: "D:\\Out\\a.pdf", existing_is_dir: false, existing_size: 5,
        existing_modified: "2026-10-05 12:30", source_size: 6, source_modified: "2026-10-06 09:00", suggested_name: "a (2).pdf" }] },
    };
    const calls = installFetch({
      ...quiet,
      "POST /api/message": () => fake(200, clashTurn),
      "POST /api/clash": () => fake(200, executed),
    });
    render(<App />);
    await typeAndSend("move all PDFs in In to Out");
    fireEvent.click(await screen.findByRole("button", { name: "Keep both" }));
    await screen.findByText("Found 1 item in Archive");
    expect(calls.find((c) => c.url === "/api/clash").body).toEqual({ turn_id: "turn-9", mode: "keep_both" });
  });
});