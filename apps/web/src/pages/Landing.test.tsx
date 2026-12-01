import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import Landing from "./Landing";

describe("Landing", () => {
  it("presents Saker with Work, Cowork and Code, and both products", () => {
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>
    );
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Hand it to Saker.");
    for (const mode of ["Work", "Cowork", "Code"]) expect(screen.getByText(mode, { selector: "strong" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Saker Work" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Saker Code" })).toBeTruthy();
    expect(screen.getByText("Open Saker Work")).toBeTruthy();
  });
});
