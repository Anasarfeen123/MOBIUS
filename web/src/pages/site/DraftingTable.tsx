import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

/*
  The drafting table: instruments laid over the public site's paper.

  - Guides: two hairlines cross at the pointer, where a T-square and set square would meet on the
    sheet. A tag beside the crossing says what is under the pointer: the grid reference of the cell
    (columns A, B, C… across the 120 px major grid, rows 1, 2, 3… down the page), "Open" on a link,
    "Drag to turn" on the 3D car, a plate's model name on the fleet wall.
  - Snap: over a card, plate, photo or stage tile, four marigold corner brackets lock onto its
    edges, the way drafting software snaps to an object.
  - Target: over anything clickable, a ring trails the pointer and the hairlines step back, so the
    guides never hide what can be clicked. A click leaves a marigold prick that fades.
  - Scale: a ruler down the right edge, ticked every grid line, whose marker shows how far down the
    drawing set you are.

  The real cursor always stays. Pointer instruments appear only for a mouse on a wide screen; all
  are aria-hidden, take no input and are left out of print. Under prefers-reduced-motion the
  guides still follow the pointer exactly (they are feedback), but nothing trails, eases or fades.
  They live on the public site only: inside the app (/app) the screens are work surfaces and keep
  a plain cursor.
*/

const MAJOR = 120;
const SNAP = [
  ".story-card",
  ".bento-card",
  ".next-page-link",
  ".fleet-plate",
  ".photo-tile",
  ".stage-figure",
  ".stage-pick",
  ".deck-card",
  ".pv-vehicle",
  ".methods-card",
  ".run-step-panel",
  ".site-footer-card",
].join(", ");
const CLICKABLE =
  "a, button, [role='radio'], [role='tab'], input, select, summary, label[for]";

const column = (x: number) => {
  let n = Math.floor(x / MAJOR);
  let s = "";
  do {
    s = String.fromCharCode(65 + (n % 26)) + s;
    n = Math.floor(n / 26) - 1;
  } while (n >= 0);
  return s;
};

/** What the tag says for the element under the pointer. */
function describe(
  t: Element | null,
  x: number,
  y: number,
): { text: string; kind: string } {
  const ref = `${column(x)}${Math.floor((y + window.scrollY) / MAJOR) + 1}`;
  if (!t) return { text: ref, kind: "ref" };
  if (t.closest("canvas")) return { text: "Drag to turn", kind: "hint" };
  const plate = t.closest(".fleet-plate");
  if (plate) {
    const name = plate.querySelector("strong")?.textContent?.trim();
    if (name) return { text: name, kind: "name" };
  }
  const own = t.closest<HTMLElement>("[data-cursor]")?.dataset.cursor;
  if (own) return { text: own, kind: "hint" };
  const link = t.closest("a[href]");
  if (link) {
    const href = link.getAttribute("href") ?? "";
    const external = /^https?:/.test(href) && !href.includes(location.host);
    return { text: external ? "Open source ↗" : "Open", kind: "hint" };
  }
  if (t.closest("button, [role='radio'], [role='tab'], summary"))
    return { text: "Select", kind: "hint" };
  return { text: ref, kind: "ref" };
}

export function DraftingTable() {
  const guides = useRef<HTMLDivElement>(null);
  const tag = useRef<HTMLSpanElement>(null);
  const ring = useRef<HTMLElement>(null);
  const snap = useRef<HTMLDivElement>(null);
  const marker = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();

  useEffect(() => {
    const g = guides.current;
    const label = tag.current;
    const target = ring.current;
    const frameEl = snap.current;
    if (!g || !label || !target || !frameEl) return;
    const fine = window.matchMedia?.("(pointer: fine)").matches;
    if (!fine) return;
    const still =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

    let raf = 0;
    let x = -100;
    let y = -100;
    let rx = -100;
    let ry = -100;
    let over: Element | null = null;
    let snapped: HTMLElement | null = null;
    let lastText = "";

    const placeSnap = () => {
      if (!snapped || !snapped.isConnected) {
        frameEl.dataset.on = "false";
        snapped = null;
        return;
      }
      const r = snapped.getBoundingClientRect();
      frameEl.style.setProperty("--sx", `${r.left}px`);
      frameEl.style.setProperty("--sy", `${r.top}px`);
      frameEl.style.setProperty("--sw", `${r.width}px`);
      frameEl.style.setProperty("--sh", `${r.height}px`);
      frameEl.dataset.on = "true";
    };

    const tick = () => {
      raf = 0;
      g.style.setProperty("--gx", `${x}px`);
      g.style.setProperty("--gy", `${y}px`);
      // The ring trails the pointer and settles within a few frames.
      const k = still ? 1 : 0.32;
      rx += (x - rx) * k;
      ry += (y - ry) * k;
      target.style.translate = `${rx}px ${ry}px`;
      const d = describe(over, x, y);
      if (d.text !== lastText) {
        label.textContent = d.text;
        lastText = d.text;
      }
      label.dataset.kind = d.kind;
      g.dataset.target =
        over?.closest(CLICKABLE) || over?.closest("canvas") ? "true" : "false";
      placeSnap();
      if (Math.abs(x - rx) > 0.3 || Math.abs(y - ry) > 0.3)
        raf = requestAnimationFrame(tick);
    };
    const queue = () => {
      if (!raf) raf = requestAnimationFrame(tick);
    };

    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      x = e.clientX;
      y = e.clientY;
      if (g.dataset.on !== "true") {
        rx = x;
        ry = y;
      }
      over = e.target instanceof Element ? e.target : null;
      snapped = over?.closest<HTMLElement>(SNAP) ?? null;
      g.dataset.on = "true";
      queue();
    };
    const leave = () => {
      g.dataset.on = "false";
      frameEl.dataset.on = "false";
    };
    const scroll = () => {
      // The page moves under a still pointer: re-read what is beneath it.
      if (g.dataset.on !== "true") return;
      over = document.elementFromPoint(x, y);
      snapped = over?.closest<HTMLElement>(SNAP) ?? null;
      queue();
    };
    const prick = (e: PointerEvent) => {
      if (still || e.pointerType !== "mouse" || e.button !== 0) return;
      const mark = document.createElement("i");
      mark.className = "drafting-prick";
      mark.style.translate = `${e.clientX}px ${e.clientY}px`;
      mark.addEventListener("animationend", () => mark.remove(), {
        once: true,
      });
      g.appendChild(mark);
      window.setTimeout(() => mark.remove(), 2000);
    };

    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("pointerdown", prick, { passive: true });
    window.addEventListener("scroll", scroll, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    window.addEventListener("blur", leave);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerdown", prick);
      window.removeEventListener("scroll", scroll);
      document.documentElement.removeEventListener("pointerleave", leave);
      window.removeEventListener("blur", leave);
    };
  }, []);

  // A new page: drop the old snap so it does not hang over the next page's layout.
  useEffect(() => {
    if (snap.current) snap.current.dataset.on = "false";
  }, [pathname]);

  useEffect(() => {
    const m = marker.current;
    if (!m) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      const max = document.documentElement.scrollHeight - window.innerHeight;
      m.style.setProperty(
        "--p",
        String(max > 0 ? Math.min(1, window.scrollY / max) : 0),
      );
    };
    const queue = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", queue, { passive: true });
    window.addEventListener("resize", queue);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", queue);
      window.removeEventListener("resize", queue);
    };
  }, [pathname]);

  return (
    <div className="drafting-table" aria-hidden="true">
      <div ref={snap} className="drafting-snap" data-on="false">
        <i />
        <i />
        <i />
        <i />
      </div>
      <div ref={guides} className="drafting-guides" data-on="false">
        <i className="drafting-guide-x" />
        <i className="drafting-guide-y" />
        <i ref={ring} className="drafting-target" />
        <span ref={tag} className="drafting-ref" />
      </div>
      <div className="drafting-scale">
        <div ref={marker} className="drafting-scale-marker" />
      </div>
    </div>
  );
}
