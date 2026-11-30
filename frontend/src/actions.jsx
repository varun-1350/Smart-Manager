import { useState } from "react";
import { CopyButton } from "./components.jsx";
import { FeedbackForm } from "./feedback.jsx";
import { Icon } from "./icons.jsx";

// Small icons under an assistant message, shown on hover or keyboard focus.
export function MessageActions({ text, request, canUndo = false, onUndo }) {
  const [feedback, setFeedback] = useState(false);
  return (
    <div className="msg-actions-wrap">
      <div className={`msg-actions${feedback ? " open" : ""}`}>
        {text && <CopyButton text={text} compact label="Copy" />}
        {canUndo && (
          <button
            type="button"
            className="icon-btn small"
            onClick={onUndo}
            title="Undo this change"
            aria-label="Undo this change"
          >
            <Icon name="undo" size={15} />
          </button>
        )}
        {request && (
          <button
            type="button"
            className="icon-btn small"
            onClick={() => setFeedback((v) => !v)}
            title="Not what I meant"
            aria-label="Not what I meant"
            aria-expanded={feedback}
          >
            <Icon name="flag" size={15} />
          </button>
        )}
      </div>
      {feedback && <FeedbackForm request={request} onClose={() => setFeedback(false)} />}
    </div>
  );
}