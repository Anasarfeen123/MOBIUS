/*
  Motion primitives in the manner of Animate UI (animate-ui.com/docs/primitives), written against
  `motion/react` and plain CSS so they fit this project (no Tailwind, no shadcn registry).

  - Reveal: fade, slide and de-blur into view once (Animate UI "Fade" / "Slide" / "Blur" effects).
  - Stagger: children Reveal one after another.
  - CountingNumber: springs to its value when first seen (Animate UI "Counting Number").
  - Highlight / HighlightItem: one shared pill that glides to the active item (Animate UI "Highlight").
  - AutoHeight: animates a box's height as its content changes (Animate UI "Auto Height").
  - SwapPanel: cross-slides between keyed panels, direction-aware; the new panel mounts at once (popLayout).

  Every primitive respects reduced motion: transforms and blurs drop out, values land at once.
*/
import {
  AnimatePresence,
  type MotionStyle,
  motion,
  MotionConfig,
  useInView,
  useIsPresent,
  useReducedMotion,
  useSpring,
  type HTMLMotionProps,
  type Transition,
} from "motion/react";
import {
  createContext,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ElementType,
  type ReactNode,
} from "react";
import { cn } from "@/lib/utils";

export const EASE_OUT: [number, number, number, number] = [0.22, 1, 0.36, 1];
export const SPRING: Transition = { type: "spring", stiffness: 260, damping: 30, mass: 0.9 };

/** Wrap the app once so motion's own reduced-motion handling follows the OS setting. */
export function MotionRoot({ children }: { children: ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

/* ------------------------------------------------------------ Reveal / Stagger */

type RevealProps = Omit<HTMLMotionProps<"div">, "initial" | "animate" | "whileInView"> & {
  delay?: number;
  /** Slide distance in px (positive = from below). */
  y?: number;
  x?: number;
  blur?: number;
  duration?: number;
  /** Animate on mount instead of when scrolled into view. */
  onMount?: boolean;
  as?: "div" | "section" | "li" | "ul" | "header" | "span" | "p" | "article";
};

const StaggerCtx = createContext<{ step: number; base: number } | null>(null);
const IndexCtx = createContext<number>(0);

export function Reveal({ delay = 0, y = 14, x = 0, blur = 6, duration = 0.6, onMount, as = "div", children, ...rest }: RevealProps) {
  const reduce = useReducedMotion();
  const stagger = useContext(StaggerCtx);
  const i = useContext(IndexCtx);
  const d = delay + (stagger ? stagger.base + i * stagger.step : 0);
  const hidden = reduce ? { opacity: 0 } : { opacity: 0, y, x, filter: `blur(${blur}px)` };
  const shown = reduce ? { opacity: 1 } : { opacity: 1, y: 0, x: 0, filter: "blur(0px)" };
  const M = motion[as] as typeof motion.div;
  const trigger = onMount ? { animate: shown } : { whileInView: shown, viewport: { once: true, margin: "0px 0px -8% 0px" } };
  return (
    <M initial={hidden} {...trigger} transition={{ duration: reduce ? 0.2 : duration, delay: d, ease: EASE_OUT }} {...rest}>
      {children}
    </M>
  );
}

/** Gives each direct child an index so nested Reveals cascade. */
export function Stagger({ step = 0.07, base = 0, children }: { step?: number; base?: number; children: ReactNode[] | ReactNode }) {
  const list = Array.isArray(children) ? children : [children];
  return (
    <StaggerCtx.Provider value={{ step, base }}>
      {list.map((c, i) => (
        <IndexCtx.Provider key={i} value={i}>
          {c}
        </IndexCtx.Provider>
      ))}
    </StaggerCtx.Provider>
  );
}

/* ------------------------------------------------------------ CountingNumber */

export function CountingNumber({
  value,
  decimals = 0,
  format,
  className,
  stiffness = 90,
  damping = 22,
}: {
  value: number;
  decimals?: number;
  format?: (n: number) => string;
  className?: string;
  stiffness?: number;
  damping?: number;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  // Start a little before the number scrolls in, so one peeking at the fold never sits at 0.
  const seen = useInView(ref, { once: true, margin: "0px 0px 160px 0px" });
  const reduce = useReducedMotion();
  const spring = useSpring(0, { stiffness, damping });
  const fmt = (n: number) => (format ? format(n) : n.toLocaleString("en-GB", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }));
  useEffect(() => {
    if (!seen) return;
    if (reduce) spring.jump(value);
    else spring.set(value);
  }, [seen, value, reduce, spring]);
  useEffect(
    () =>
      spring.on("change", (n) => {
        if (ref.current) ref.current.textContent = fmt(n);
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [spring, decimals, format],
  );
  // Screen readers and tests read the final value, not the tween.
  return (
    <span className={cn("num", className)}>
      <span ref={ref} aria-hidden="true">
        {fmt(reduce ? value : 0)}
      </span>
      <span className="sr-only">{fmt(value)}</span>
    </span>
  );
}

/* ------------------------------------------------------------ Highlight */

const HighlightCtx = createContext<{ id: string; active: string | null; hover: string | null; setHover: (v: string | null) => void; hoverMode: boolean } | null>(null);

/**
 * A group in which one soft pill marks the active item (and, with `hover`, follows the pointer).
 * Put <HighlightItem value=…> around each tab/button; style the pill with `.hl-pill` or `pillClassName`.
 */
export function Highlight({ value, hover = false, className, children, as: Tag = "div", style }: { value: string | null; hover?: boolean; className?: string; children: ReactNode; as?: ElementType; style?: CSSProperties }) {
  const id = useId();
  const [h, setHover] = useState<string | null>(null);
  return (
    <HighlightCtx.Provider value={{ id, active: value, hover: h, setHover, hoverMode: hover }}>
      <Tag className={className} style={style} onPointerLeave={() => setHover(null)}>
        {children}
      </Tag>
    </HighlightCtx.Provider>
  );
}

export function HighlightItem({ value, children, className, pillClassName }: { value: string; children: ReactNode; className?: string; pillClassName?: string }) {
  const ctx = useContext(HighlightCtx);
  if (!ctx) return <>{children}</>;
  const on = (ctx.hoverMode && ctx.hover ? ctx.hover : ctx.active) === value;
  return (
    <span className={cn("hl-item", className)} onPointerEnter={ctx.hoverMode ? () => ctx.setHover(value) : undefined}>
      {on && <motion.span layoutId={`hl-${ctx.id}`} className={cn("hl-pill", pillClassName)} transition={SPRING} aria-hidden="true" />}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------ AutoHeight */

export function AutoHeight({ children, className }: { children: ReactNode; className?: string }) {
  const inner = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  const [h, setH] = useState<number | "auto">("auto");
  useLayoutEffect(() => {
    const el = inner.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setH(el.offsetHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // `clip` with a margin keeps focus rings and card shadows visible while the height eases.
  return (
    <motion.div
      className={className}
      style={{ position: "relative", overflow: "clip", overflowClipMargin: 12 } as MotionStyle}
      initial={false}
      animate={{ height: h }}
      transition={{ duration: reduce ? 0 : 0.38, ease: EASE_OUT }}
    >
      <div ref={inner}>{children}</div>
    </motion.div>
  );
}

/* ------------------------------------------------------------ SwapPanel */

/** Cross-slides between panels keyed by `id`. `dir` 1 moves forward (content enters from the right). */
function PresentPanel({ children }: { children: ReactNode }) {
  const present = useIsPresent();
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (ref.current) ref.current.inert = !present;
  }, [present]);
  return <div ref={ref} aria-hidden={!present || undefined}>{children}</div>;
}

export function SwapPanel({ id, dir = 1, children, className }: { id: string; dir?: 1 | -1; children: ReactNode; className?: string }) {
  const reduce = useReducedMotion();
  const dist = reduce ? 0 : 28;
  return (
    <AnimatePresence mode="popLayout" initial={false} custom={dir}>
      <motion.div
        key={id}
        className={className}
        data-panel={id}
        custom={dir}
        variants={{
          enter: (d: number) => ({ opacity: 0, x: d * dist, filter: reduce ? "none" : "blur(4px)" }),
          center: { opacity: 1, x: 0, filter: "blur(0px)" },
          exit: (d: number) => ({ opacity: 0, x: -d * dist * 0.6, filter: reduce ? "none" : "blur(4px)" }),
        }}
        initial="enter"
        animate="center"
        exit="exit"
        transition={{ duration: reduce ? 0.12 : 0.32, ease: EASE_OUT }}
      >
        <PresentPanel>{children}</PresentPanel>
      </motion.div>
    </AnimatePresence>
  );
}

export { AnimatePresence, motion };
