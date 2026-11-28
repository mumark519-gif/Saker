import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import Landing from "./Landing";

describe("Landing", () => {
  it("shows Kernel brand and dual experiences", () => {
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>
    );
    expect(screen.getAllByText(/Kernel/i).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Web Agents. Desktop IDE." })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Web — Agents" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Desktop — IDE" })).toBeTruthy();
  });
});
