import { describe, expect, it } from "vitest";
import { friendlyErrorWith } from "./friendlyError";

describe("friendlyErrorWith", () => {
  it("joins the reason and the note as two sentences", () => {
    expect(friendlyErrorWith(new Error("Service temporarily unavailable"), "Your message is back in the box."))
      .toBe("Service temporarily unavailable. Your message is back in the box.");
    expect(friendlyErrorWith(new Error("Failed to fetch"), "Your note is back in the box."))
      .toBe("Lost connection to Saker. Check your internet and try again. Your note is back in the box.");
  });
});
