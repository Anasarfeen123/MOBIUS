import { useState } from "react";
import { useLocation } from "react-router-dom";
import { BackgroundGradientAnimation } from "@/components/ui/background-gradient-animation";
import { DitherField } from "@/components/ui/dither-field";
import { useTheme } from "@/lib/theme";

type Five = [string, string, string, string, string];
type Field = { ground: string; end: string; colors: Five; pointer: string; amount: number; grain: number; grainBlend: string };

/**
 * Five soft bubbles on the page ground, drawn as a printed dither with grain: Prussian blue, marigold,
 * terracotta, rose and slate on warm stone (light); blue, marigold, teal, indigo and rose on graphite (dark). No green: green is kept for
 * actions inside the app, so the ground never reads as one green wash.
 */
const FIELDS: Record<"light" | "dark", Field> = {
  light: {
    ground: "239, 236, 230",
    end: "231, 226, 216",
    colors: ["92, 128, 186", "226, 172, 72", "196, 122, 86", "198, 112, 150", "122, 136, 152"],
    pointer: "40, 74, 126",
    amount: 0.62,
    grain: 0.3,
    grainBlend: "multiply",
  },
  dark: {
    ground: "13, 14, 16",
    end: "20, 21, 27",
    // Low-lightness warm hues turn to mud on graphite, so dark leans on cool inks (Prussian blue,
    // deep teal, indigo) with one marigold glow kept bright enough to read as light, not brown.
    colors: ["34, 66, 140", "168, 116, 22", "22, 92, 104", "62, 48, 128", "112, 40, 82"],
    pointer: "84, 116, 178",
    amount: 0.42,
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
