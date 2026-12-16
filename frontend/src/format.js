export const baseName = (p) => {
  const parts = String(p ?? "").split(/[\\/]/).filter(Boolean);
  return parts.length ? parts[parts.length - 1] : String(p ?? "");
};

// "D:\Work\Inbox\a.pdf" -> { folder: "Inbox", name: "a.pdf" }
export function pathParts(p) {
  const parts = String(p ?? "").split(/[\\/]/).filter(Boolean);
  if (!parts.length) return { folder: "", name: String(p ?? "") };
  return {
    folder: parts.length > 1 ? parts[parts.length - 2] : "",
    name: parts[parts.length - 1],
  };
}

export function shortPath(p) {
  const { folder, name } = pathParts(p);
  return folder ? `${folder} / ${name}` : name;
}

export const looksLikeFile = (p) => /\.[A-Za-z0-9]{1,8}$/.test(String(p ?? ""));

export function shortScope(scope) {
  const text = String(scope ?? "");
  const m = text.match(/^(.*?)(\s+\(top level only\))?$/);
  const base = m ? m[1] : text;
  return `${pathParts(base).name || base}${m && m[2] ? " (top level)" : ""}`;
}

export function humanSize(n) {
  if (n === null || n === undefined) return "unknown size";
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n;
  let i = -1;
  do {
    v /= 1024;
    i += 1;
  } while (v >= 1024 && i < units.length - 1);
  return `${v.toFixed(1).replace(/\.0$/, "")} ${units[i]}`;
}

export function clip(text, n) {
  const flat = String(text ?? "").replace(/\s+/g, " ").trim();
  return flat.length <= n ? flat : `${flat.slice(0, n - 1)}…`;
}

function editNote(op) {
  const text = String(op.description || "");
  return op.source ? text.split(op.source).join(baseName(op.source)) : text;
}

// How one planned operation is drawn: an icon, a short label and the paths to show as chips.
export function describeOp(op) {
  switch (op.action) {
    case "create_zip":
    case "extract_zip":
      return { icon: "file", label: op.action === "create_zip" ? "Compress ZIP" : "Extract ZIP",
        from: op.source, to: op.destination, note: op.description?.match(/\(([^()]+ bytes)\)$/)?.[1] };
    case "copy_file":
      return { icon: "copy", label: "Copy", from: op.source, to: op.destination };
    case "move_file":
      return { icon: "arrow-right", label: "Move", from: op.source, to: op.destination };
    case "rename_file":
      return { icon: "rename", label: "Rename", from: op.source, to: op.destination };
    case "move_to_recycle_bin":
      return String(op.description || "").startsWith("Replace ")
        ? { icon: "replace", label: "Replace", from: op.source,
            note: "The existing file goes to the Recycle Bin" }
        : { icon: "trash", label: "Delete", from: op.source, note: "To the Recycle Bin" };
    case "edit_text_file":
      return { icon: "edit", label: "Edit", from: op.source, note: editNote(op) };
    case "create_folder":
      return { icon: "folder-plus", label: "New folder", at: op.destination };
    case "create_text_file":
      return { icon: "file-plus", label: "New file", at: op.destination };
    case "open_file":
      return { icon: "open", label: "Open", from: op.source };
    case "copy_path_to_clipboard":
      return { icon: "clipboard", label: "Copy path", from: op.source };
    default:
      return { icon: "file", label: op.action, from: op.source, to: op.destination };
  }
}

function describeDone(done) {
  const groups = new Map();
  for (const o of done) {
    if (!groups.has(o.action)) groups.set(o.action, []);
    groups.get(o.action).push(o);
  }
  const out = [];
  for (const [action, list] of groups) {
    const n = list.length;
    const o = list[0].output || {};
    const name = baseName(o.path || o.source || "") || "item";
    switch (action) {
      case "create_zip":
        out.push("Created ZIP " + name);
        break;
      case "extract_zip":
        out.push(n === 1 ? "Extracted " + name : "Extracted " + n + " files");
        break;
      case "copy_file":
        out.push(n === 1 ? `Copied ${name}` : `Copied ${n} files`);
        break;
      case "move_file": {
        const folders = [
          ...new Set(
            list.map((x) => pathParts((x.output || {}).destination).folder).filter(Boolean)
          ),
        ];
        const where = folders.length === 1 ? ` to ${folders[0]}` : "";
        out.push(n === 1 ? `Moved ${name}${where}` : `Moved ${n} items${where}`);
        break;
      }
      case "rename_file":
        out.push(n === 1 ? `Renamed ${name} to ${baseName(o.destination)}` : `Renamed ${n} items`);
        break;
      case "move_to_recycle_bin":
        out.push(n === 1 ? `Moved ${name} to the Recycle Bin` : `Moved ${n} items to the Recycle Bin`);
        break;
      case "create_folder":
        out.push(n === 1 ? `Created folder ${name}` : `Created ${n} folders`);
        break;
      case "create_text_file":
        out.push(n === 1 ? `Created ${name}` : `Created ${n} files`);
        break;
      case "edit_text_file":
        out.push(
          n === 1
            ? o.operation === "append" ? `Added text to ${name}` : `Edited ${name}`
            : `Edited ${n} files`
        );
        break;
      case "open_file":
        out.push(n === 1 ? `Opened ${name}` : `Opened ${n} items`);
        break;
      case "copy_path_to_clipboard":
        out.push(`Copied the path of ${name}`);
        break;
      default:
        out.push(`${n} step${n === 1 ? "" : "s"} done`);
    }
  }
  return out;
}

// One short line about what happened, and how it went.
export function summarizeReport(report) {
  const outcomes = report.outcomes || [];
  const done = outcomes.filter((o) => o.status === "done");
  const unchanged = outcomes.filter((o) => o.status === "unchanged");
  const failed = outcomes.find((o) => o.status === "failed");
  const joined = describeDone(done).join(" · ");
  if (report.status === "cancelled") {
    return { tone: "warn", text: joined ? `${joined} · then cancelled` : "Cancelled" };
  }
  if (!report.succeeded) {
    const why = failed ? `Didn't finish: ${clip(failed.message, 90)}` : "Didn't finish";
    return { tone: "bad", text: joined ? `${why} (done: ${joined})` : why };
  }
  if (joined) return { tone: "ok", text: joined };
  return { tone: "ok", text: unchanged.length ? "Already in place" : "Done" };
}
