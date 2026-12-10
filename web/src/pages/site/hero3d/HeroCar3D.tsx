// Lazy-loaded wrapper around the three.js scene. onFail runs when WebGL or the model is unavailable.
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
      onAnchors: (a) => { if (!disposed) cb.current.onAnchors(a); },
      onFirstFrame: () => { if (!disposed) cb.current.onReady(); },
      onFailure: () => { if (!disposed) cb.current.onFail(); },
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
