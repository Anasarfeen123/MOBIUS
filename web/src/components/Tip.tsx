import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { GLOSSARY, type TermKey } from "../lib/glossary";
import { Icon } from "./Icon";

/*
  Plain-language explanations on demand. A tip opens on hover, on keyboard focus and on tap, closes
  on Escape, blur or pointer leave, and is always readable by screen readers through a visually
  hidden description, so nothing depends on the floating card being seen.
*/

const GAP = 8;
const MARGIN = 12;

function useTip() {
  const [open, setOpen] = useState(false);
  const closeTimer = useRef<number | undefined>(undefined);
  const show = useCallback(() => {
    window.clearTimeout(closeTimer.current);
    setOpen(true);
  }, []);
  const hide = useCallback((delay = 120) => {
    window.clearTimeout(closeTimer.current);
    closeTimer.current = window.setTimeout(() => setOpen(false), delay);
  }, []);
  useEffect(() => () => window.clearTimeout(closeTimer.current), []);
  return { open, setOpen, show, hide };
}

function Bubble({ anchor, onEnter, onLeave, children }: { anchor: HTMLElement; onEnter: () => void; onLeave: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ top: number; left: number; below: boolean; arrow: number } | null>(null);
  useLayoutEffect(() => {
    const place = () => {
      const a = anchor.getBoundingClientRect();
      const el = ref.current;
      if (!el) return;
      const w = el.offsetWidth;
      const h = el.offsetHeight;
      const below = a.top - h - GAP < MARGIN;
      const top = below ? a.bottom + GAP : a.top - h - GAP;
      const centre = a.left + a.width / 2;
      const left = Math.min(Math.max(centre - w / 2, MARGIN), window.innerWidth - w - MARGIN);
      setPos({ top, left, below, arrow: Math.min(Math.max(centre - left, 14), w - 14) });
    };
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [anchor]);
  return createPortal(
    <div
      ref={ref}
      className="tip-bubble"
      data-below={pos?.below || undefined}
      aria-hidden="true"
      style={{ top: pos?.top ?? -9999, left: pos?.left ?? -9999, ["--arrow" as string]: `${pos?.arrow ?? 0}px`, opacity: pos ? 1 : 0 }}
      onPointerEnter={onEnter}
      onPointerLeave={onLeave}
    >
      {children}
    </div>,
    document.body,
  );
}

/** A trigger with an explanation. `content` is shown in the card and read as the trigger's description. */
export function Tip({ content, children, className = "", label }: { content: ReactNode; children: ReactNode; className?: string; label?: string }) {
  const { open, setOpen, show, hide } = useTip();
  const ref = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node) && !(e.target as HTMLElement).closest?.(".tip-bubble")) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onDown);
    };
  }, [open, setOpen]);
  return (
    <>
      <button
        ref={ref}
        type="button"
        className={`tip-trigger ${className}`}
        aria-label={label}
        aria-describedby={id}
        aria-expanded={open}
        onPointerEnter={(e) => e.pointerType === "mouse" && show()}
        onPointerLeave={(e) => e.pointerType === "mouse" && hide()}
        onFocus={show}
        onBlur={() => hide(0)}
        onClick={(e) => {
          // A tip never triggers the control it sits in (a card, a row, a label).
          e.preventDefault();
          e.stopPropagation();
          setOpen((o) => !o);
        }}
      >
        {children}
      </button>
      <span id={id} className="sr-only">
        {content}
      </span>
      {open && ref.current && (
        <Bubble anchor={ref.current} onEnter={show} onLeave={() => hide()}>
          {content}
        </Bubble>
      )}
    </>
  );
}

/** A keyword with its plain-language meaning from the glossary. */
export function Term({ k, children }: { k: TermKey; children?: ReactNode }) {
  const g = GLOSSARY[k];
  return (
    <Tip
      className="term"
      content={
        <>
          <strong className="tip-title">{g.term}</strong>
          <span className="tip-text">{g.text}</span>
        </>
      }
    >
      {children ?? g.term}
    </Tip>
  );
}

/** A small "i" that explains the thing next to it, for detail that would otherwise be a paragraph. */
export function InfoTip({ title, children, label }: { title?: ReactNode; children: ReactNode; label: string }) {
  return (
    <Tip
      className="info-tip"
      label={label}
      content={
        <>
          {title && <strong className="tip-title">{title}</strong>}
          <span className="tip-text">{children}</span>
        </>
      }
    >
      <Icon name="info" />
    </Tip>
  );
}
