// Lazy-loaded wrapper: three.js and the model load only after the page has painted. Until the first
// 3D frame, and whenever WebGL or the model is unavailable, the 2D sketch underneath stays.
import { useEffect, useRef } from "react";
import { CAR } from "./car";
import { createSketchScene, type AnchorOnScreen } from "./sketchScene";

export default function HeroCar3D({
  reduce,
  onReady,
  onFail,
  onAnchors,
}: {
  reduce: boolean;
  onReady: () => void;
  onFail: () => void;
  onAnchors: (anchors: AnchorOnScreen[]) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const cb = useRef({ onReady, onFail, onAnchors });
  cb.current = { onReady, onFail, onAnchors };

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let disposed = false;
    let dispose: (() => void) | null = null;
    createSketchScene(el, {
      car: CAR,
      reduce,
      onAnchors: (a) => cb.current.onAnchors(a),
      onFirstFrame: () => cb.current.onReady(),
    })
      .then((s) => {
        if (disposed) s.dispose();
        else dispose = s.dispose;
      })
      .catch(() => !disposed && cb.current.onFail());
    return () => {
      disposed = true;
      dispose?.();
    };
  }, [reduce]);

  return <div ref={host} className="hsheet-3d" aria-hidden="true" title="Drag to turn the car" />;
}
