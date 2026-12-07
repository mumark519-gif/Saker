import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import Landing from "./Landing";

describe("Landing", () => {
  it("leads with one promise and a way in, like claude.com", () => {
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>
    );
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Hand it off.Get it done.");
    const google = screen.getByRole("link", { name: /continue with google/i });
    expect(google.getAttribute("href")).toContain("start=google");
    expect(screen.getByRole("button", { name: /continue with email/i })).toBeTruthy();
    for (const role of ["Everyone", "Business", "Marketing", "Engineering"]) expect(screen.getByRole("tab", { name: role })).toBeTruthy();
    const tries = screen.getAllByRole("link", { name: /try it in saker/i });
    expect(tries.length).toBe(3);
    expect(tries[0].getAttribute("href")).toContain("q=");
    expect(screen.queryByText(/proven|7 days free|credits/i)).toBeNull();
  });
});
