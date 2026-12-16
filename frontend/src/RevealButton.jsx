import { useState } from "react";
import { reveal } from "./api.js";
import { Icon } from "./icons.jsx";
import { looksLikeFile } from "./format.js";

export function RevealButton({ path, folder = !looksLikeFile(path), busy = false }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function show() {
    setPending(true);
    setError("");
    try {
      await reveal(path);
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }
  return <>
    <button type="button" className="icon-btn small reveal" onClick={show}
      disabled={busy || pending} title="Show in File Explorer"
      aria-label={`Show ${path} in File Explorer`}>
      <Icon name={pending ? "loader" : folder ? "folder" : "file"} size={17} />
    </button>
    {error && <span role="alert" className="reveal-error">{error}</span>}
  </>;
}
