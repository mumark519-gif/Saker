import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import Landing from "./Landing";

describe("Landing", () => {
  it("leads with the promise and shows what Saker does today", () => {
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>
    );
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("AI that gets it done.");
    for (const mode of ["Research", "On the web", "Care", "Code"]) expect(screen.getByRole("tab", { name: mode })).toBeTruthy();
    expect(screen.queryByText(/Cowork/)).toBeNull();
    expect(screen.getByText("How Saker Care works")).toBeTruthy();
    expect(screen.getByText("Explore Saker Work")).toBeTruthy();
    expect(screen.getByText("Explore Saker Code")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: /start free/i }).length).toBeGreaterThan(0);
  });
});
