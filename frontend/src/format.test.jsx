import { describe, expect, it } from "vitest";
import {
  baseName,
  describeOp,
  humanSize,
  looksLikeFile,
  pathParts,
  shortPath,
  shortScope,
  summarizeReport,
} from "./format.js";

it.each([["create_zip", "Compress ZIP"], ["extract_zip", "Extract ZIP"]])("shows both paths for %s", (action, label) => {
  expect(describeOp({action, source: "input", destination: "output", description: "ZIP (42 bytes)"}))
    .toMatchObject({label, from: "input", to: "output", note: "42 bytes"});
});

describe("paths", () => {
  it("splits a path into folder and name", () => {
    expect(pathParts("D:\\Work\\Inbox\\a.pdf")).toEqual({ folder: "Inbox", name: "a.pdf" });
    expect(pathParts("D:\\a.pdf")).toEqual({ folder: "D:", name: "a.pdf" });
    expect(pathParts("a.pdf")).toEqual({ folder: "", name: "a.pdf" });
    expect(pathParts("")).toEqual({ folder: "", name: "" });
    expect(shortPath("D:\\Work\\Inbox\\a.pdf")).toBe("Inbox / a.pdf");
    expect(baseName("D:\\Work\\Inbox\\")).toBe("Inbox");
    expect(looksLikeFile("a.pdf")).toBe(true);
    expect(looksLikeFile("Archive")).toBe(false);
  });

  it("shortens a scope and keeps the 'top level' hint", () => {
    expect(shortScope("D:\\Work\\Inbox")).toBe("Inbox");
    expect(shortScope("D:\\Work\\Inbox (top level only)")).toBe("Inbox (top level)");
    expect(shortScope("D:\\")).toBe("D:");
  });

  it("formats sizes", () => {
    expect(humanSize(0)).toBe("0 B");
    expect(humanSize(1536)).toBe("1.5 KB");
    expect(humanSize(2048)).toBe("2 KB");
    expect(humanSize(1048576)).toBe("1 MB");
    expect(humanSize(null)).toBe("unknown size");
  });
});

describe("describeOp", () => {
  const base = { warnings: [], risk: "high" };
  it("describes moves, deletes and replacements", () => {
    const move = describeOp({ ...base, action: "move_file", description: "", source: "D:\\a.pdf", destination: "D:\\B\\a.pdf" });
    expect(move).toMatchObject({ icon: "arrow-right", label: "Move", from: "D:\\a.pdf", to: "D:\\B\\a.pdf" });
    const del = describeOp({ ...base, action: "move_to_recycle_bin", description: "Move D:\\a.pdf to the Recycle Bin", source: "D:\\a.pdf" });
    expect(del).toMatchObject({ icon: "trash", label: "Delete" });
    const rep = describeOp({ ...base, action: "move_to_recycle_bin", description: "Replace D:\\a.pdf: move the existing file", source: "D:\\a.pdf" });
    expect(rep).toMatchObject({ icon: "replace", label: "Replace" });
  });

  it("keeps full paths out of the note for edits", () => {
    const d = describeOp({
      ...base,
      action: "edit_text_file",
      source: "D:\\Work\\notes.txt",
      description: "Append 13 characters to D:\\Work\\notes.txt: 'yo i am varun'",
    });
    expect(d.icon).toBe("edit");
    expect(d.note).toBe("Append 13 characters to notes.txt: 'yo i am varun'");
  });

  it("describes creation, opening and copying", () => {
    expect(describeOp({ ...base, action: "create_folder", destination: "D:\\X" })).toMatchObject({ icon: "folder-plus", at: "D:\\X" });
    expect(describeOp({ ...base, action: "create_text_file", destination: "D:\\t.txt" })).toMatchObject({ icon: "file-plus" });
    expect(describeOp({ ...base, action: "open_file", source: "D:\\a.pdf" })).toMatchObject({ icon: "open" });
    expect(describeOp({ ...base, action: "copy_path_to_clipboard", source: "D:\\a.pdf" })).toMatchObject({ icon: "clipboard" });
  });
});

describe("summarizeReport", () => {
  const ok = { succeeded: true, status: "completed", outcomes: [] };
  const o = (action, output, status = "done", message = "ok") => ({ action, status, output, message });

  it("summarises single and bulk changes", () => {
    expect(summarizeReport({ ...ok, outcomes: [o("move_file", { source: "D:\\In\\a.pdf", destination: "D:\\Archive\\a.pdf" })] }).text)
      .toBe("Moved a.pdf to Archive");
    expect(summarizeReport({ ...ok, outcomes: [
      o("move_file", { source: "D:\\In\\a.pdf", destination: "D:\\Archive\\a.pdf" }),
      o("move_file", { source: "D:\\In\\b.pdf", destination: "D:\\Archive\\b.pdf" }),
    ] }).text).toBe("Moved 2 items to Archive");
    expect(summarizeReport({ ...ok, outcomes: [o("move_to_recycle_bin", { path: "D:\\In\\a.pdf" })] }).text)
      .toBe("Moved a.pdf to the Recycle Bin");
    expect(summarizeReport({ ...ok, outcomes: [o("rename_file", { source: "D:\\a.txt", destination: "D:\\b.txt" })] }).text)
      .toBe("Renamed a.txt to b.txt");
    expect(summarizeReport({ ...ok, outcomes: [o("create_text_file", { path: "D:\\t.txt" })] }).text).toBe("Created t.txt");
    expect(summarizeReport({ ...ok, outcomes: [o("edit_text_file", { path: "D:\\n.txt", operation: "append" })] }).text)
      .toBe("Added text to n.txt");
  });

  it("joins several kinds of change", () => {
    const text = summarizeReport({ ...ok, outcomes: [
      o("open_file", { path: "D:\\In\\b.pdf" }),
      o("move_file", { source: "D:\\In\\a.pdf", destination: "D:\\Archive\\a.pdf" }),
    ] }).text;
    expect(text).toBe("Opened b.pdf · Moved a.pdf to Archive");
  });

  it("reports failures, cancellations and no-ops", () => {
    const failed = summarizeReport({ succeeded: false, status: "failed", outcomes: [
      o("move_file", { source: "D:\\a", destination: "D:\\X\\a" }),
      o("move_file", {}, "failed", "disk exploded"),
    ] });
    expect(failed.tone).toBe("bad");
    expect(failed.text).toBe("Didn't finish: disk exploded (done: Moved a to X)");
    expect(summarizeReport({ succeeded: false, status: "cancelled", outcomes: [] })).toEqual({ tone: "warn", text: "Cancelled" });
    expect(summarizeReport({ ...ok, outcomes: [o("move_file", {}, "unchanged")] }).text).toBe("Already in place");
    expect(summarizeReport(ok).text).toBe("Done");
  });
});
