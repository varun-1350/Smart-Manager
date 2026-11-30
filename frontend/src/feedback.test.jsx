import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MessageActions } from "./actions.jsx";
import { FeedbackForm } from "./feedback.jsx";

const fake = (status, data) => ({ ok: status < 400, status, json: async () => data });
const INFO = {
  pending: 0,
  intents: [
    { key: "MOVE", label: "Move files" },
    { key: "DELETE", label: "Delete (to the Recycle Bin)" },
  ],
};

function installFetch(postResult) {
  const calls = [];
  globalThis.fetch = vi.fn((url, init = {}) => {
    const call = { url, method: init.method || "GET", body: init.body ? JSON.parse(init.body) : undefined };
    calls.push(call);
    return Promise.resolve(call.method === "GET" ? fake(200, INFO) : postResult(call));
  });
  return calls;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("FeedbackForm", () => {
  it("saves what the user meant, and sends nothing before they choose", async () => {
    const calls = installFetch(() => fake(200, { saved: true, pending: 1 }));
    render(<FeedbackForm request="put a.pdf in archive" onClose={() => {}} />);
    const select = await screen.findByRole("combobox");
    await screen.findByRole("option", { name: "Move files" });
    expect(screen.getByRole("button", { name: "Save" }).disabled).toBe(true);
    fireEvent.change(select, { target: { value: "MOVE" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(/Saved on this computer/);
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({ text: "put a.pdf in archive", intent: "MOVE" });
  });

  it("can be cancelled without saving anything", async () => {
    const calls = installFetch(() => fake(200, {}));
    const onClose = vi.fn();
    render(<FeedbackForm request="x" onClose={onClose} />);
    await screen.findByRole("option", { name: "Move files" });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalled();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("shows the server's message when saving fails, and lets the user try again", async () => {
    installFetch(() => fake(400, { detail: "That isn't one of the choices." }));
    render(<FeedbackForm request="x" onClose={() => {}} />);
    const select = await screen.findByRole("combobox");
    await screen.findByRole("option", { name: "Move files" });
    fireEvent.change(select, { target: { value: "MOVE" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("That isn't one of the choices.");
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
  });
});

describe("MessageActions", () => {
  it("offers copy and feedback icons with tooltips, and opens the form", async () => {
    installFetch(() => fake(200, {}));
    render(<MessageActions text="hello" request="x" />);
    expect(screen.getByRole("button", { name: "Copy" }).title).toBe("Copy");
    expect(screen.getByRole("button", { name: "Not what I meant" }).title).toBe("Not what I meant");
    expect(screen.queryByRole("button", { name: "Undo this change" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Not what I meant" }));
    await screen.findByRole("combobox");
  });

  it("offers undo only when allowed", () => {
    const onUndo = vi.fn();
    render(<MessageActions text="hello" request="x" canUndo onUndo={onUndo} />);
    fireEvent.click(screen.getByRole("button", { name: "Undo this change" }));
    expect(onUndo).toHaveBeenCalled();
  });
});