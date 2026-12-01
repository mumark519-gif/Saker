import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import Landing from "./Landing";

describe("Landing", () => {
  it("shows the Falcon Build promise and both surfaces", () => {
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>
    );
    expect(screen.getByRole("heading", { name: "Code changes that come with proof." })).toBeTruthy();
    expect(screen.getAllByText(/Falcon Build/).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Web — Agents" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Desktop — IDE" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Proof of done" })).toBeTruthy();
    expect(screen.getByText("Open Falcon Work")).toBeTruthy();
  });
});
