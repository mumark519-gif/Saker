import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../../lib/api";
import PricingPage from "./PricingPage";

const PLANS = { plans: [], matrix: [{ group: "Usage", feature: "5-hour limit", free: "Small", pro: "5x", max: "20x", ultra: "40x", team: "5x", enterprise: "Custom" }], faq: [], notes: [], promises: [] };

describe("pricing page", () => {
  afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

  it("tries again on its own, then offers a clear retry instead of a server error", async () => {
    vi.useFakeTimers();
    const plans = vi.spyOn(api, "plans").mockRejectedValue(new Error("Bad Gateway"));
    render(<MemoryRouter><PricingPage /></MemoryRouter>);
    await act(async () => { await vi.advanceTimersByTimeAsync(1600); });
    expect(plans).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("alert").textContent).toContain("Plans didn't load");
    expect(screen.queryByText("Bad Gateway")).toBeNull();
    expect(screen.queryByText("Compare plans")).toBeNull();

    vi.useRealTimers();
    plans.mockResolvedValue(PLANS as never);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByText("Compare plans")).toBeTruthy());
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
