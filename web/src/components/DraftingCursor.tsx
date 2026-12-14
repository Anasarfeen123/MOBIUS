import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { Icon } from "./Icon";

/*
  The drafting cursor: instruments laid over the page, on the public site and in the app.

  - Guides: two hairlines cross at the pointer, where a T-square and set square would meet. On the
    public site they run the full sheet; in the app, where people read tables and charts, they are
    short arms around the pointer so they never cross what is being read.
  - Tag: beside the crossing, what is under the pointer. "Open" on a link, "Open source ↗" on an
    outside link, "Select" on a control, "Drag to turn" on the 3D car, a vehicle's name on a plate
    or card, a [data-cursor] hint where a page sets one; elsewhere on the site, the grid reference
    of the cell (A1, B2… on the 120 px major grid). In the app the tag shows explicit hints and
    vehicle names. The overlay stays clear of controls with tooltips ([data-tip], [title]).
  - Snap: over a card, plate, photo, stage tile or table row, four marigold corner brackets lock
    onto its edges, the way drafting software snaps to an object.
  - Target: over anything clickable, a ring trails the pointer and the hairlines step back. A click
    leaves a marigold prick that fades.
  - Scale (site only): a ruler down the right edge whose marker shows how far down the page you are.

  The system cursor always stays. Over a text field, the instruments step aside so the caret is
  clear; while the keyboard moves focus they hide, so the focus ring is the only mark. They show
  only for a mouse on a wide screen, are aria-hidden, take no input and are left out of print.
  Under prefers-reduced-motion the guides still follow the pointer exactly (they are feedback), but
  nothing trails, eases or fades. CursorToggle turns them off; the choice is remembered.
*/

export type CursorVariant = "site" | "app";

const KEY = "mobius.cursor";
const EVENT = "mobius:cursor";
const MAJOR = 120;

const SNAP: Record<CursorVariant, string> = {
  site: [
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
  ].join(", "),
  app: [
    ".vcard",
    ".seg-row",
    ".step-tab",
    ".choice-card",
    ".pill-option",
    ".nav-link",
    "table tbody tr.clickable",
  ].join(", "),
};
const CLICKABLE =
  "a[href], button, [role='radio'], [role='tab'], [role='button'], [role='switch'], select, summary, label[for], input[type='checkbox'], input[type='radio'], input[type='range'], tr.clickable";
const QUIET =
  "input:not([type='checkbox']):not([type='radio']):not([type='range']):not([type='button']), textarea, [contenteditable]:not([contenteditable='false']), :disabled, [aria-disabled='true'], [data-tip], [title], [role='tooltip']";

function cursorMode(element: Element | null, variant: CursorVariant) {
  if (element?.closest(QUIET)) return "quiet";
  if (element?.closest(CLICKABLE) || element?.closest("canvas")) return "target";
  return variant === "site" || element?.closest("[data-cursor]") ? "free" : "quiet";
}
export function readCursorOn(): boolean {
  try {
    return window.localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}

function setCursorOn(on: boolean) {
  try {
    window.localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    /* storage unavailable: the choice lasts this visit */
  }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: on }));
}

function useCursorOn(): boolean {
  const [on, setOn] = useState(readCursorOn);
  useEffect(() => {
    const sync = (e: Event) => setOn((e as CustomEvent<boolean>).detail);
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return on;
}

const column = (x: number) => {
  let n = Math.floor(x / MAJOR);
  let s = "";
  do {
    s = String.fromCharCode(65 + (n % 26)) + s;
    n = Math.floor(n / 26) - 1;
  } while (n >= 0);
  return s;
};

/** What the tag says for the element under the pointer; empty hides it. */
function describe(
  t: Element | null,
  x: number,
  y: number,
  variant: CursorVariant,
): { text: string; kind: string } {
  const ref =
    variant === "site"
      ? `${column(x)}${Math.floor((y + window.scrollY) / MAJOR) + 1}`
      : "";
  const none = { text: ref, kind: "ref" };
  if (!t) return none;
  const own = t.closest<HTMLElement>("[data-cursor]")?.dataset.cursor;
  if (own) return { text: own, kind: "hint" };
  if (t.closest("canvas")) return { text: "Drag to turn", kind: "hint" };
  const plate = t.closest(".fleet-plate, .pv-vehicle, .vcard");
  const name = plate?.querySelector("strong, .vcard-name")?.textContent?.trim();
  if (name) return { text: name, kind: "name" };
  // In the workspace the controls already carry visible labels.
  if (variant === "app") return none;
  const link = t.closest("a[href]");
  if (link) {
    const href = link.getAttribute("href") ?? "";
    const external = /^https?:/.test(href) && !href.includes(location.host);
    return { text: external ? "Open source ↗" : "Open", kind: "hint" };
  }
  if (
    t.closest(
      "button, [role='radio'], [role='tab'], [role='button'], summary, select, label[for]",
    )
  )
    return { text: "Select", kind: "hint" };
  return none;
}

export function DraftingCursor({ variant }: { variant: CursorVariant }) {
  const on = useCursorOn();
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
    if (!on || !g || !label || !target || !frameEl) return;
    const fine = window.matchMedia?.("(pointer: fine) and (min-width: 761px)").matches;
    if (!fine) return;
    const still =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const snapSel = SNAP[variant];

    let raf = 0;
    let x = -100;
    let y = -100;
    let rx = -100;
    let ry = -100;
    let over: Element | null = null;
    let snapped: HTMLElement | null = null;
    let lastText = "";

    const placeSnap = () => {
      if (!snapped || !snapped.isConnected || g.dataset.mode === "quiet" || g.dataset.on !== "true") {
        frameEl.dataset.on = "false";
        return;
      }
      // Clip to what can be seen: a wide table row runs on past its scroll area.
      const r = snapped.getBoundingClientRect();
      let [l, t, rt, b] = [r.left, r.top, r.right, r.bottom];
      for (
        let a = snapped.parentElement;
        a && a !== document.body;
        a = a.parentElement
      ) {
        const cs = getComputedStyle(a);
        if (cs.overflowX === "visible" && cs.overflowY === "visible") continue;
        const c = a.getBoundingClientRect();
        [l, t, rt, b] = [
          Math.max(l, c.left),
          Math.max(t, c.top),
          Math.min(rt, c.right),
          Math.min(b, c.bottom),
        ];
      }
      if (rt - l < 8 || b - t < 8) {
        frameEl.dataset.on = "false";
        return;
      }
      frameEl.style.setProperty("--sx", `${l}px`);
      frameEl.style.setProperty("--sy", `${t}px`);
      frameEl.style.setProperty("--sw", `${rt - l}px`);
      frameEl.style.setProperty("--sh", `${b - t}px`);
      frameEl.dataset.on = "true";
    };

    const tick = () => {
      raf = 0;
      g.style.setProperty("--gx", `${x}px`);
      g.style.setProperty("--gy", `${y}px`);
      // The ring trails the pointer and settles within a few frames.
      const k = still ? 1 : 0.3;
      rx += (x - rx) * k;
      ry += (y - ry) * k;
      target.style.translate = `${rx}px ${ry}px`;
      const d = describe(over, x, y, variant);
      if (d.text !== lastText) {
        label.textContent = d.text;
        lastText = d.text;
      }
      label.dataset.kind = d.text ? d.kind : "none";
      g.dataset.mode = cursorMode(over, variant);
      placeSnap();
      if (Math.abs(x - rx) > 0.3 || Math.abs(y - ry) > 0.3)
        raf = requestAnimationFrame(tick);
    };
    const queue = () => {
      if (!raf) raf = requestAnimationFrame(tick);
    };

    const show = (yes: boolean) => {
      g.dataset.on = String(yes);
      if (!yes) frameEl.dataset.on = "false";
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") {
        show(false);
        return;
      }
      x = e.clientX;
      y = e.clientY;
      if (g.dataset.on !== "true") {
        rx = x;
        ry = y;
      }
      over = e.target instanceof Element ? e.target : null;
      snapped = over?.closest<HTMLElement>(snapSel) ?? null;
      show(true);
      queue();
    };
    const leave = () => show(false);
    const keys = (e: KeyboardEvent) => {
      if (e.key === "Tab" || e.key.startsWith("Arrow")) show(false);
    };
    const scroll = () => {
      // The page moves under a still pointer: re-read what is beneath it.
      if (g.dataset.on !== "true") return;
      over = document.elementFromPoint(x, y);
      snapped = over?.closest<HTMLElement>(snapSel) ?? null;
      queue();
    };
    const prick = (e: PointerEvent) => {
      if (
        still ||
        e.pointerType !== "mouse" ||
        e.button !== 0 ||
        cursorMode(e.target instanceof Element ? e.target : null, variant) === "quiet"
      )
        return;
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
    window.addEventListener("keydown", keys);
    // Capture, so a scrolling panel inside the app counts as well as the page.
    window.addEventListener("scroll", scroll, { passive: true, capture: true });
    document.documentElement.addEventListener("pointerleave", leave);
    window.addEventListener("blur", leave);
    return () => {
      cancelAnimationFrame(raf);
      show(false);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerdown", prick);
      window.removeEventListener("keydown", keys);
      window.removeEventListener("scroll", scroll, { capture: true });
      document.documentElement.removeEventListener("pointerleave", leave);
      window.removeEventListener("blur", leave);
    };
  }, [on, variant]);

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
    <div
      className="drafting-table"
      data-variant={variant}
      data-enabled={on}
      aria-hidden="true"
    >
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
      {variant === "site" && (
        <div className="drafting-scale">
          <div ref={marker} className="drafting-scale-marker" />
        </div>
      )}
    </div>
  );
}

/** Turns the drafting cursor on or off; the choice is remembered on this device. */
export function CursorToggle({
  className = "pill-icon",
}: {
  className?: string;
}) {
  const on = useCursorOn();
  const label = on
    ? "Turn off the drafting cursor"
    : "Turn on the drafting cursor";
  return (
    <button
      type="button"
      className={`${className} cursor-toggle`}
      aria-pressed={on}
      onClick={() => setCursorOn(!on)}
      aria-label={label}
      title={label}
      data-tip={label}
    >
      <Icon name="target" />
    </button>
  );
}
