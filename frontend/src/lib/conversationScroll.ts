type ScrollElement = Pick<HTMLElement, "scrollTop" | "scrollHeight" | "clientHeight" | "scrollTo">;

export function nearConversationBottom(element: Pick<ScrollElement, "scrollTop" | "scrollHeight" | "clientHeight">) {
  return [element.scrollTop, element.scrollHeight, element.clientHeight].every(Number.isFinite)
    && element.scrollHeight - element.clientHeight - element.scrollTop <= 80;
}

/** In-memory reader intent only; never persisted as conversation or model memory. */
export function createConversationScroll() {
  let following = true;
  let previousTop: number | null = null;
  let previousExtent: number | null = null;
  const follow = (element: ScrollElement) => {
    if (!following) return false;
    // Smooth animation lags repeated stream frames and can override a reader.
    element.scrollTo({ top: element.scrollHeight, behavior: "auto" });
    previousTop = element.scrollTop;
    previousExtent = element.scrollHeight - element.clientHeight;
    return true;
  };
  return {
    reset() { following = true; previousTop = null; previousExtent = null; },
    observe(element: ScrollElement) {
      const extent = element.scrollHeight - element.clientHeight;
      const layoutChanged = previousExtent !== null && extent !== previousExtent;
      const movedUp = !layoutChanged && previousTop !== null && element.scrollTop < previousTop - 1;
      // Browser anchoring/clamping after layout changes is not reader intent.
      if (layoutChanged) { previousTop = element.scrollTop; previousExtent = extent; return following; }
      following = !movedUp && nearConversationBottom(element);
      previousTop = element.scrollTop;
      previousExtent = extent;
      return following;
    },
    follow,
    resume(element: ScrollElement) { following = true; return follow(element); },
  };
}
