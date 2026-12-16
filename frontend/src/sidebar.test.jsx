import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Sidebar } from "./sidebar.jsx";

afterEach(cleanup);

const props = (extra = {}) => ({
  collapsed: false,
  onToggle: vi.fn(),
  panel: null,
  canNewChat: true,
  onNewChat: vi.fn(),
  onPanel: vi.fn(),
  ...extra,
});

describe("Sidebar", () => {
  it("offers New chat, History and Settings, and reports clicks", () => {
    const p = props();
    render(<Sidebar {...p} />);
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(p.onNewChat).toHaveBeenCalled();
    expect(p.onPanel.mock.calls).toEqual([["history"], ["settings"]]);
  });

  it("disables New chat when it isn't allowed", () => {
    render(<Sidebar {...props({ canNewChat: false })} />);
    expect(screen.getByRole("button", { name: "New chat" }).disabled).toBe(true);
  });

  it("marks the open panel", () => {
    render(<Sidebar {...props({ panel: "history" })} />);
    expect(screen.getByRole("button", { name: "History" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("button", { name: "Settings" }).getAttribute("aria-current")).toBeNull();
  });

  it("can be collapsed and expanded", () => {
    const p = props();
    const { rerender, container } = render(<Sidebar {...p} />);
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(p.onToggle).toHaveBeenCalled();
    rerender(<Sidebar {...props({ collapsed: true })} />);
    expect(container.querySelector("nav").className).toContain("collapsed");
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
  });
});