import { useEffect, useState } from "react";
import * as api from "./api.js";
import { Icon } from "./icons.jsx";

// "Not what I meant": the user says what they meant, and it is saved on this computer.
// Nothing changes until the model is retrained, and the text says so.
export function FeedbackForm({ request, onClose }) {
  const [intents, setIntents] = useState([]);
  const [pick, setPick] = useState("");
  const [state, setState] = useState("idle"); // idle | saving | saved
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api
      .getFeedbackInfo()
      .then((d) => {
        if (alive) setIntents(d.intents);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, []);

  const save = async () => {
    setState("saving");
    setError("");
    try {
      await api.sendFeedback(request, pick);
      setState("saved");
    } catch (e) {
      setError(e.message);
      setState("idle");
    }
  };

  if (state === "saved") {
    return (
      <div className="feedback saved">
        <Icon name="check" size={14} />
        <span>Saved on this computer. It helps the next time the model is retrained.</span>
        <button className="linkbtn" onClick={onClose}>
          Close
        </button>
      </div>
    );
  }
  return (
    <div className="feedback">
      <div className="muted">What did you mean?</div>
      <div className="row">
        <select aria-label="What did you mean?" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">Choose…</option>
          {intents.map((i) => (
            <option key={i.key} value={i.key}>
              {i.label}
            </option>
          ))}
        </select>
        <button className="primary" disabled={!pick || state === "saving"} onClick={save}>
          Save
        </button>
        <button onClick={onClose}>Cancel</button>
      </div>
      {error && <div className="note">{error}</div>}
    </div>
  );
}