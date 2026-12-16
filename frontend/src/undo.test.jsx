import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { UndoDialog } from "./components.jsx";

afterEach(cleanup);

describe("UndoDialog", () => {
  it("shows the earlier changes it would reach next, and can forget a stuck one", () => {
    const onSkip = vi.fn();
    render(
      <UndoDialog
        title="Undo the last change?"
        steps={["Move a.pdf back"]}
        later={[{ run_id: "1.jsonl", title: "Create folder X" }]}
        busy={false}
        onConfirm={vi.fn()}
        onCancel={vi.fn()}
        onSkip={onSkip}
      />
    );
    expect(screen.getByText("Create folder X")).toBeTruthy();
    expect(screen.getByText(/1 earlier change,/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Forget this change" }));
    expect(onSkip).toHaveBeenCalled();
  });

  it("focuses Close and allows Escape to dismiss the preview", () => {
    const cancel = vi.fn();
    render(<UndoDialog title="Review" steps={["step"]} busy={false} onConfirm={vi.fn()} onCancel={cancel} />);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close" }));
    fireEvent.keyDown(document.activeElement, { key: "Escape" });
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("works without the new options (an interrupted run)", () => {
    render(<UndoDialog title="t" steps={["x"]} busy={false} onConfirm={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Forget this change" })).toBeNull();
    expect(screen.getByRole("button", { name: "Yes, undo these" })).toBeTruthy();
  });
});