import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StoragePanel } from "./storage.jsx";

const fake = (status, data) => ({ ok: status < 400, status, json: async () => data });
const info = (cleanup_) => ({
  days: 90, revision: "preview",
  usage: { journals: 5, journal_bytes: 2048, backups: 2, backup_bytes: 4096, database_bytes: 1048576 },
  cleanup: { journals: 3, backups: 1, bytes: 3000, kept_needed: 1, unreadable: 0, ...cleanup_ },
});

function install(routes) {
  const calls = [];
  globalThis.fetch = vi.fn((url, init = {}) => {
    const call = { url, method: init.method || "GET", body: init.body ? JSON.parse(init.body) : undefined };
    calls.push(call);
    const handler = routes[`${call.method} ${url.split("?")[0]}`];
    return Promise.resolve(handler ? handler(call) : fake(404, { detail: "no route" }));
  });
  return calls;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("StoragePanel", () => {
  it("shows usage and what a cleanup would delete, and asks before deleting", async () => {
    const calls = install({
      "GET /api/maintenance": () => fake(200, info()),
      "POST /api/maintenance/run": () => fake(200, { deleted: 4, freed_bytes: 3000, skipped: 0, failed: [] }),
    });
    render(<StoragePanel />);
    await screen.findByText(/Safety journals: 5/);
    expect(screen.getByText(/Would delete 3 journals and 1 backup/)).toBeTruthy();
    expect(screen.getByText(/kept because an undo or recovery may still need it/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clean up…" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);          // nothing is sent yet
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    await screen.findByText(/Deleted 4 files/);
    expect(calls.find((c) => c.method === "POST").body).toEqual({ days: 90, revision: "preview", confirm: true });
  });

  it("offers nothing when nothing is old enough", async () => {
    install({ "GET /api/maintenance": () => fake(200, info({ journals: 0, backups: 0, bytes: 0, kept_needed: 0 })) });
    render(<StoragePanel />);
    await screen.findByText("Nothing to clean up.");
    expect(screen.queryByRole("button", { name: "Clean up…" })).toBeNull();
  });

  it("asks the server again when the age is changed", async () => {
    const calls = install({ "GET /api/maintenance": () => fake(200, info()) });
    render(<StoragePanel />);
    await screen.findByText(/Safety journals/);
    fireEvent.change(screen.getByLabelText("Older than"), { target: { value: "365" } });
    await screen.findByText(/Safety journals/);
    expect(calls.map((c) => c.url)).toContain("/api/maintenance?days=365");
  });
});