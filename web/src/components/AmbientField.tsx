import { useState } from "react";
import { useLocation } from "react-router-dom";
import { BackgroundGradientAnimation } from "@/components/ui/background-gradient-animation";
import { DitherField } from "@/components/ui/dither-field";
import { useTheme } from "@/lib/theme";

type Five = [string, string, string, string, string];
type Field = { ground: string; end: string; colors: Five; pointer: string; amount: number; grain: number; grainBlend: string };

/**
 * Brand-coloured bubbles (sage, moss, pale moss, sand, mist) on the page ground, drawn as a printed
 * dither with grain. Both themes carry the same dot weight: light prints sage dots on pale ground, dark lifts moss dots off forest.
 */
const FIELDS: Record<"light" | "dark", Field> = {
  light: {
    ground: "238, 240, 237",
    end: "226, 232, 222",
    colors: ["92, 138, 100", "140, 176, 132", "66, 124, 96", "190, 166, 116", "104, 146, 168"],
    pointer: "78, 128, 96",
    amount: 0.62,
    grain: 0.3,
    grainBlend: "multiply",
  },
  dark: {
    ground: "11, 14, 12",
    end: "14, 31, 23",
    colors: ["46, 94, 69", "34, 72, 52", "90, 130, 100", "58, 78, 66", "36, 62, 70"],
    pointer: "70, 120, 90",
    amount: 0.5,
    grain: 0.22,
    grainBlend: "overlay",
  },
};

/** The living ground behind every page. Falls back to the CSS gradient bubbles without WebGL. */
export function AmbientField() {
  const f = FIELDS[useTheme()];
  const { pathname } = useLocation();
  const [webgl, setWebgl] = useState(() => typeof window !== "undefined" && "WebGLRenderingContext" in window);
  // The workspace sits on a plain ground: nothing moves behind figures people have to read.
  if (pathname.startsWith("/app")) return null;
  if (!webgl)
    return (
      <BackgroundGradientAnimation
        className="ambient-field"
        start={`rgb(${f.ground})`}
        end={`rgb(${f.end})`}
        colors={f.colors}
        pointer={f.pointer}
        blend="normal"
        grain={f.grain}
        grainBlend={f.grainBlend}
      />
    );
  return (
    <DitherField
      className="ambient-field"
      ground={f.ground}
      colors={f.colors}
      pointer={f.pointer}
      amount={f.amount}
      grain={f.grain}
      grainBlend={f.grainBlend}
      speed={pathname.startsWith("/app") ? 0.6 : 1}
      onUnsupported={() => setWebgl(false)}
    />
  );
}
