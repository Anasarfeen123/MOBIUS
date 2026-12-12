import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/*
  One motion layer for the whole site, mounted once inside the router. It adds no content and changes
  no values: it only marks elements so motion.css can animate them.

  - Reveal: panels and story cards below the fold rise in, in a short stagger, as they scroll into view.
    Anything already on screen is left alone (the route entrance animates it).
  - Spotlight: surfaces under the pointer get a faint light that follows it.
  - Pull: primary actions lean a few pixels toward the pointer.

  All of it is off under prefers-reduced-motion, and printing shows everything.
*/

const REVEAL = [
  ".panel",
  ".story-card",
  ".home-section",
  ".section-head",
  ".next-page",
  ".study-pair > *",
  ".run-steps",
  ".hsheet-band",
].join(",");
const SPOT = ".glass.panel, .story-card, .study-pair > *, .vcard";
const PULL = ".btn-primary, .next-page-link, .pill-cta";
const STAGGER_MS = 70;

const reduced = () =>
  typeof window !== "undefined" &&
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

export function MotionLayer() {
  const { pathname } = useLocation();

  // Reveal on scroll. Re-scans when the route changes and when content loads in later.
  useEffect(() => {
    if (reduced() || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        const entering = entries
          .filter((e) => e.isIntersecting)
          .sort((a, z) => a.boundingClientRect.top - z.boundingClientRect.top);
        entering.forEach((e, i) => {
          const el = e.target as HTMLElement;
          el.style.setProperty(
            "--reveal-delay",
            `${Math.min(i, 6) * STAGGER_MS}ms`,
          );
          el.dataset.reveal = "in";
          io.unobserve(el);
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.08 },
    );
    const scan = () => {
      const fold = window.innerHeight;
      document.querySelectorAll<HTMLElement>(REVEAL).forEach((el) => {
        if (el.dataset.reveal) return;
        // Nested matches (a panel inside a revealed section) ride with their parent.
        if (el.parentElement?.closest("[data-reveal]"))
          return void (el.dataset.reveal = "inherit");
        if (el.getBoundingClientRect().top < fold)
          return void (el.dataset.reveal = "inherit");
        el.dataset.reveal = "pending";
        io.observe(el);
      });
    };
    let frame = 0;
    const queue = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(scan);
    };
    queue();
    const mo = new MutationObserver(queue);
    mo.observe(document.body, { childList: true, subtree: true });
    return () => {
      cancelAnimationFrame(frame);
      mo.disconnect();
      io.disconnect();
      // Nothing stays hidden if the layer unmounts mid-reveal.
      document
        .querySelectorAll<HTMLElement>('[data-reveal="pending"]')
        .forEach((el) => (el.dataset.reveal = "in"));
    };
  }, [pathname]);

  // Spotlight and pull: one passive pointer listener.
  useEffect(() => {
    if (reduced()) return;
    const fine = window.matchMedia?.("(pointer: fine)").matches;
    if (!fine) return;
    let lit: HTMLElement | null = null;
    let pulled: HTMLElement | null = null;
    const release = () => {
      if (pulled) {
        pulled.style.removeProperty("--pull-x");
        pulled.style.removeProperty("--pull-y");
      }
      pulled = null;
    };
    const move = (e: PointerEvent) => {
      const target = e.target instanceof Element ? e.target : null;
      const card = target?.closest<HTMLElement>(SPOT) ?? null;
      if (card !== lit) {
        if (lit) delete lit.dataset.spot;
        lit = card;
      }
      if (card) {
        const r = card.getBoundingClientRect();
        card.dataset.spot = "on";
        card.style.setProperty("--spot-x", `${e.clientX - r.left}px`);
        card.style.setProperty("--spot-y", `${e.clientY - r.top}px`);
      }
      const btn = target?.closest<HTMLElement>(PULL) ?? null;
      if (btn !== pulled) release();
      if (btn && !(btn as HTMLButtonElement).disabled) {
        const r = btn.getBoundingClientRect();
        const dx = (e.clientX - (r.left + r.width / 2)) / (r.width / 2);
        const dy = (e.clientY - (r.top + r.height / 2)) / (r.height / 2);
        btn.style.setProperty("--pull-x", `${(dx * 3).toFixed(2)}px`);
        btn.style.setProperty("--pull-y", `${(dy * 2).toFixed(2)}px`);
        pulled = btn;
      }
    };
    const leave = () => {
      if (lit) delete lit.dataset.spot;
      lit = null;
      release();
    };
    document.addEventListener("pointermove", move, { passive: true });
    document.addEventListener("pointerleave", leave);
    return () => {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerleave", leave);
      leave();
    };
  }, []);

  return null;
}
