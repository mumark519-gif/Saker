import { useEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";

// Keeps a conversation scrolled to the newest message while you're at the bottom, and offers a
// "jump to latest" button when you've scrolled up. Same component in Saker and Saker Code.
// `scroller` is the scrolling element; leave it out when the whole page scrolls.
// `pin` changes whenever the person sends a message: the view then follows the new answer, like Claude.
export default function FollowLatest({ scroller, content, pin }: { scroller?: HTMLElement | null; content: HTMLElement | null; pin?: number }) {
  const [away, setAway] = useState(false);
  const atBottom = useRef(true);

  useEffect(() => {
    const target: HTMLElement | Window = scroller ?? window;
    const measure = () => {
      const el = scroller ?? document.scrollingElement ?? document.documentElement;
      const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
      atBottom.current = gap < 140;
      setAway(gap > 400);
    };
    target.addEventListener("scroll", measure, { passive: true });
    measure();
    return () => target.removeEventListener("scroll", measure);
  }, [scroller]);

  useEffect(() => {
    if (!content || typeof ResizeObserver === "undefined") return;
    const follow = new ResizeObserver(() => { if (atBottom.current) jump("auto"); });
    follow.observe(content);
    return () => follow.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [content, scroller]);

  useEffect(() => {
    if (!pin) return;
    atBottom.current = true;
    const frame = requestAnimationFrame(() => jump("auto"));
    return () => cancelAnimationFrame(frame);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pin]);

  function jump(behavior: ScrollBehavior = "smooth") {
    const el = scroller ?? document.scrollingElement ?? document.documentElement;
    el.scrollTo({ top: el.scrollHeight, behavior });
  }

  if (!away) return null;
  return (
    <button type="button" className="sk-follow" aria-label="Jump to the latest message" title="Jump to latest"
            onClick={() => { atBottom.current = true; jump(); }}>
      <ArrowDown size={16} />
    </button>
  );
}
