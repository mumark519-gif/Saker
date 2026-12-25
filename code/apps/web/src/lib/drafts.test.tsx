import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DRAFT_MAX_AGE_MS, loadDraft, saveDraft, useDraft } from "./drafts";

function Box({ chat, initial }: { chat: string; initial?: string }) {
  const [text, setText] = useDraft(`code-chat:${chat}`, true, initial);
  return <textarea aria-label="Message" value={text} onChange={(e) => setText(e.target.value)} />;
}

const box = () => screen.getByLabelText("Message") as HTMLTextAreaElement;

describe("message drafts in Saker Code", () => {
  beforeEach(() => { localStorage.clear(); vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("keeps what you typed through a reload", () => {
    const first = render(<Box chat="a" />);
    fireEvent.change(box(), { target: { value: "Fix the failing login test" } });
    act(() => { vi.advanceTimersByTime(500); });
    first.unmount();
    render(<Box chat="a" />);
    expect(box().value).toBe("Fix the failing login test");
  });

  it("keeps a draft for each chat and shows the right one when you switch", () => {
    const view = render(<Box chat="a" />);
    fireEvent.change(box(), { target: { value: "For chat A" } });
    view.rerender(<Box chat="b" />); // switching saves A at once, no wait
    expect(box().value).toBe("");
    fireEvent.change(box(), { target: { value: "For chat B" } });
    view.rerender(<Box chat="a" />);
    expect(box().value).toBe("For chat A");
    view.rerender(<Box chat="b" />);
    expect(box().value).toBe("For chat B");
  });

  it("saves at once when the page is hidden (closing the tab or the app)", () => {
    render(<Box chat="a" />);
    fireEvent.change(box(), { target: { value: "Half a thought" } });
    act(() => { window.dispatchEvent(new Event("pagehide")); });
    expect(loadDraft("code-chat:a")).toBe("Half a thought");
  });

  it("forgets the draft once the box is cleared by sending", () => {
    saveDraft("code-chat:a", "Ship it");
    render(<Box chat="a" />);
    expect(box().value).toBe("Ship it");
    fireEvent.change(box(), { target: { value: "" } });
    act(() => { vi.advanceTimersByTime(500); });
    expect(loadDraft("code-chat:a")).toBe("");
  });

  it("text handed in (Quick Entry) wins over an old draft, and old drafts expire", () => {
    saveDraft("code-chat:new", "Old idea");
    const view = render(<Box chat="new" initial="From Quick Entry" />);
    expect(box().value).toBe("From Quick Entry");
    view.unmount();
    saveDraft("code-chat:old", "Stale", Date.now() - DRAFT_MAX_AGE_MS - 1000);
    expect(loadDraft("code-chat:old")).toBe("");
  });
});
