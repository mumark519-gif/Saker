/** Scrolls a sideways strip so the chosen item is fully in view, without moving the page. */
export function showChosen(strip: HTMLElement | null, selector: string) {
  const item = strip?.querySelector<HTMLElement>(selector);
  if (!strip || !item || strip.scrollWidth <= strip.clientWidth) return;
  const s = strip.getBoundingClientRect(), i = item.getBoundingClientRect();
  strip.scrollLeft += i.left - s.left - (s.width - i.width) / 2;
}
