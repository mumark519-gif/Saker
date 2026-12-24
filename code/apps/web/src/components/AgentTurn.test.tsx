import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", () => ({
  api: {
    agentEventsStreamUrl: (id: string) => `/stream/${id}`,
    approveTask: vi.fn(async () => ({})),
    agentTask: vi.fn(async () => ({ id: "t1", status: "awaiting_approval", goal: "Track the login bug", result: {} })),
  },
}));

import { api } from "../lib/api";
import AgentTurn from "./AgentTurn";

// A stand-in for the browser's event stream, so the test can play the agent's events.
class FakeStream {
  static last: FakeStream | null = null;
  onmessage: ((msg: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor() { FakeStream.last = this; }
  close() { /* nothing to close */ }
  emit(kind: string, payload: Record<string, unknown>) {
    act(() => { this.onmessage?.({ data: JSON.stringify({ type: "event", kind, payload }) }); });
  }
}

beforeEach(() => { vi.stubGlobal("EventSource", FakeStream); localStorage.clear(); });
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

describe("AgentTurn approvals", () => {
  it("shows an app action as the app and what it would send, and approves exactly that", async () => {
    render(<AgentTurn taskId="t1" />);
    FakeStream.last!.emit("awaiting_approval", {
      command: "linear: create issue", kind: "app", server: "linear", tool: "create_issue",
      args: { title: "Login fails on Safari", team_id: "ENG", labels: ["bug", "p1"] },
    });
    const card = screen.getByRole("group", { name: "Saker wants to use Linear" });
    expect(card.textContent).toContain("Saker wants to use Linear: create issue");
    expect(card.textContent).toContain("Login fails on Safari");
    expect(card.textContent).toContain("bug, p1");
    expect(card.textContent).toContain("Team id");
    expect(card.textContent).toContain("This can change things in Linear");
    expect(screen.queryByText("Always run")).toBeNull(); // no blanket auto-run from an app card
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Do it" })); });
    expect(api.approveTask).toHaveBeenCalledWith("t1", true);
    expect(screen.queryByRole("group", { name: "Saker wants to use Linear" })).toBeNull();
  });

  it("still shows a terminal command as a command", () => {
    render(<AgentTurn taskId="t2" />);
    FakeStream.last!.emit("awaiting_approval", { command: "rm -rf build" });
    expect(screen.getByRole("group", { name: "Saker wants to run a command" }).textContent).toContain("rm -rf build");
    expect(screen.getByRole("button", { name: "Run" })).toBeTruthy();
  });
});
