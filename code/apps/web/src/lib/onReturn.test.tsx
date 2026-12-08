import { act, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { useOnReturn } from "./onReturn";

function UpgradeButton() {
  const [busy, setBusy] = useState(true); // as if "Get Pro" was clicked and the page left for checkout
  useOnReturn(() => setBusy(false));
  return <button type="button">{busy ? "Opening checkout…" : "Get Pro"}</button>;
}

function pageshow(persisted: boolean) {
  const event = new Event("pageshow");
  Object.defineProperty(event, "persisted", { value: persisted });
  act(() => { window.dispatchEvent(event); });
}

describe("useOnReturn", () => {
  it("resets a busy button when Back restores the page from the browser cache", () => {
    render(<UpgradeButton />);
    expect(screen.getByRole("button").textContent).toBe("Opening checkout…");
    pageshow(false); // an ordinary first load changes nothing
    expect(screen.getByRole("button").textContent).toBe("Opening checkout…");
    pageshow(true);
    expect(screen.getByRole("button").textContent).toBe("Get Pro");
  });
});
