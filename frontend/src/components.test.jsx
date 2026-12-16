import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ApprovalCard, ProgressCard, ResultView } from "./components.jsx";

afterEach(cleanup);

const move = (i, risk = "high", extra = {}) => ({
  task_id: "t1",
  action: "move_file",
  description: `Move D:\\Work\\Inbox\\file${i}.pdf -> D:\\Work\\Archive\\file${i}.pdf`,
  source: `D:\\Work\\Inbox\\file${i}.pdf`,
  destination: `D:\\Work\\Archive\\file${i}.pdf`,
  risk,
  warnings: [],
  ...extra,
});

const trash = (i) => ({
  task_id: "t2",
  action: "move_to_recycle_bin",
  description: `Move D:\\Work\\Inbox\\old${i}.pdf to the Recycle Bin`,
  source: `D:\\Work\\Inbox\\old${i}.pdf`,
  destination: null,
  risk: "destructive",
  warnings: [],
});

const item = (ops, state = "waiting", preview = true) => ({
  id: 1,
  state,
  turn: {
    turn_id: "x",
    digest: "d".repeat(64),
    message: "RAW DETAILS TEXT",
    preview: preview
      ? {
          reads: [{ task_id: "t0", count: 3, scope: "D:\\Work\\Inbox (top level only)", truncated: false, sample: [] }],
          operations: ops,
          needs_approval: true,
          notes: [],
        }
      : null,
  },
});

const noop = () => {};

describe("ApprovalCard", () => {
  it("shows each change as a compact row with short paths and the full path on hover", () => {
    render(<ApprovalCard item={item([move(1), trash(1)])} busy={false} onApprove={noop} onReject={noop} />);
    expect(screen.getByText("Review 2 changes")).toBeTruthy();
    expect(screen.getAllByText("file1.pdf").length).toBe(2); // before and after
    expect(screen.getByText("old1.pdf")).toBeTruthy();
    expect(screen.getAllByText("Inbox").length).toBeGreaterThan(0);
    expect(screen.getByTitle("D:\\Work\\Archive\\file1.pdf")).toBeTruthy();
    expect(screen.getAllByText(/Recycle Bin/).length).toBeGreaterThan(0);
    expect(screen.getByText("Found 3 items in Inbox (top level)")).toBeTruthy();
  });

  it("collapses long lists until asked", () => {
    const many = Array.from({ length: 35 }, (_, i) => move(i));
    render(<ApprovalCard item={item(many)} busy={false} onApprove={noop} onReject={noop} />);
    expect(document.querySelectorAll(".op-row").length).toBe(30);
    fireEvent.click(screen.getByRole("button", { name: "Show all 35" }));
    expect(document.querySelectorAll(".op-row").length).toBe(35);
  });

  it("shows paths as text and never as HTML", () => {
    const evil = 'D:\\Work\\<img src=x onerror="alert(1)">.pdf';
    render(
      <ApprovalCard
        item={item([move(1, "high", { source: evil, destination: "D:\\Work\\Archive\\x.pdf" })])}
        busy={false}
        onApprove={noop}
        onReject={noop}
      />
    );
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getAllByText(/onerror/).length).toBeGreaterThan(0);
  });

  it("falls back to the plain text when there is no structured preview", () => {
    render(<ApprovalCard item={item([], "waiting", false)} busy={false} onApprove={noop} onReject={noop} />);
    expect(screen.getByText("RAW DETAILS TEXT")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
  });

  it("keeps the raw text behind Details", () => {
    render(<ApprovalCard item={item([move(1)])} busy={false} onApprove={noop} onReject={noop} />);
    expect(screen.queryByText("RAW DETAILS TEXT")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Details" }));
    expect(screen.getByText("RAW DETAILS TEXT")).toBeTruthy();
  });

  it("approves and rejects the item it was given, and locks while busy", () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    const it1 = item([move(1)]);
    const { rerender } = render(<ApprovalCard item={it1} busy={false} onApprove={onApprove} onReject={onReject} />);
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    fireEvent.click(screen.getByRole("button", { name: /reject/i }));
    expect(onApprove).toHaveBeenCalledWith(it1);
    expect(onReject).toHaveBeenCalledWith(it1);
    rerender(<ApprovalCard item={it1} busy onApprove={onApprove} onReject={onReject} />);
    expect(screen.getByRole("button", { name: /approve/i }).disabled).toBe(true);
  });

  it("collapses to one line once decided, and can be expanded", () => {
    render(<ApprovalCard item={item([move(1)], "approved")} busy={false} onApprove={noop} onReject={noop} />);
    expect(screen.getByText("Approved 1 change")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(document.querySelectorAll(".op-row").length).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: /Approved 1 change/ }));
    expect(document.querySelectorAll(".op-row").length).toBe(1);
  });

  it("says when a request was rejected", () => {
    render(<ApprovalCard item={item([move(1)], "rejected")} busy={false} onApprove={noop} onReject={noop} />);
    expect(screen.getByText(/Rejected/)).toBeTruthy();
  });
});

describe("ProgressCard", () => {
  it("shows each step and where it is", () => {
    render(
      <ProgressCard
        progress={{
          running: true,
          tasks: [
            { task_id: "t1", label: "Search", status: "success" },
            { task_id: "t2", label: "Move (3 items)", status: "running" },
            { task_id: "t3", label: "Open", status: "pending" },
          ],
        }}
      />
    );
    expect(screen.getByText("Search")).toBeTruthy();
    expect(screen.getByText("done")).toBeTruthy();
    expect(screen.getByText("Move (3 items)")).toBeTruthy();
    expect(screen.getByText("working…")).toBeTruthy();
    expect(screen.getByText("waiting")).toBeTruthy();
  });
});

describe("ResultView", () => {
  const base = { succeeded: true, status: "completed", partial: false, warnings: [], results: [], outcomes: [] };
  const turn = (report) => ({ message: "FULL TECHNICAL TEXT", report });

  it("summarises a finished change in one line and hides the details until asked", () => {
    const report = {
      ...base,
      outcomes: [{ index: 0, task_id: "t1", action: "move_file", description: "Move", status: "done", message: "ok",
        output: { source: "D:\\Work\\Inbox\\a.pdf", destination: "D:\\Work\\Archive\\a.pdf" } }],
    };
    render(<ResultView turn={turn(report)} />);
    expect(screen.getByText("Moved a.pdf to Archive")).toBeTruthy();
    expect(screen.queryByText("FULL TECHNICAL TEXT")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Moved a.pdf to Archive/ }));
    expect(screen.getByText("FULL TECHNICAL TEXT")).toBeTruthy();
  });

  it("reports a failure on the pill", () => {
    const report = {
      ...base,
      succeeded: false,
      status: "failed",
      outcomes: [{ index: 0, task_id: "t1", action: "move_file", description: "Move", status: "failed", message: "disk exploded", output: {} }],
    };
    render(<ResultView turn={turn(report)} />);
    expect(screen.getByText(/Didn't finish: disk exploded/)).toBeTruthy();
  });

  it("shows a listing as short rows, with no technical pill", () => {
    const report = {
      ...base,
      results: [{ task_id: "t1", status: "success", output: {
        count: 2, scope: "D:\\Work\\Inbox", truncated: false,
        sample: ["D:\\Work\\Inbox\\a.pdf", "D:\\Work\\Inbox\\sub"], headline: "", lines: [], private: [] } }],
    };
    render(<ResultView turn={turn(report)} />);
    expect(screen.getByText("Found 2 items in Inbox")).toBeTruthy();
    expect(screen.getByText("Inbox / a.pdf")).toBeTruthy();
    expect(screen.getByText("Inbox / sub")).toBeTruthy();
    expect(screen.getAllByRole("button")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /in File Explorer/ })).toHaveLength(2);
  });

  it("shows an answer with the path shortened and the details as badges", () => {
    const report = {
      ...base,
      results: [{ task_id: "t1", status: "success", output: {
        count: 1, scope: "D:\\Work\\Archive", truncated: false, sample: ["D:\\Work\\Archive\\b.pdf"],
        headline: "Largest file in D:\\Work\\Archive:",
        lines: ["D:\\Work\\Archive\\b.pdf   100 B   modified 2026-10-10 12:00"], private: [] } }],
    };
    render(<ResultView turn={turn(report)} />);
    expect(screen.getByText("Largest file in D:\\Work\\Archive:")).toBeTruthy();
    expect(screen.getByText("Archive / b.pdf")).toBeTruthy();
    expect(screen.getByRole("button", { name: /b.pdf in File Explorer/ })).toBeTruthy();
    expect(screen.getByText("100 B")).toBeTruthy();
    expect(screen.getByText("modified 2026-10-10 12:00")).toBeTruthy();
  });

  it("shows file contents in a copyable block", () => {
    const report = {
      ...base,
      results: [{ task_id: "t1", status: "success", output: {
        count: 1, scope: "D:\\Work", truncated: false, sample: ["D:\\Work\\n.txt"],
        headline: "Contents of D:\\Work\\n.txt (12 B, UTF-8)", lines: [], private: ["hello world"] } }],
    };
    render(<ResultView turn={turn(report)} />);
    expect(screen.getByText("hello world")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy();
  });

  it("lists warnings", () => {
    render(<ResultView turn={turn({ ...base, warnings: ["The journal couldn't record step 1"] })} />);
    expect(screen.getByText(/journal couldn't record step 1/)).toBeTruthy();
  });
});
