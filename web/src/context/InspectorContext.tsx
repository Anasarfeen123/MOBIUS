// Contract between Track 4 (charts, tables) and Track 5 (Source Inspector drawer).
// Any figure calls `inspect(target)`; the drawer renders it. Track 5 owns the drawer contents.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { CatalogObservation, CompositionLine, InputUse, ParameterDef, RunResult, StageResult } from "../api/types";

export type InspectTarget =
  | { kind: "parameter"; parameter: ParameterDef; value?: number; userAssumption?: boolean }
  | { kind: "observation"; observation: CatalogObservation }
  | { kind: "composition"; line: CompositionLine; datasetVersion: string; variantName: string }
  | { kind: "input"; input: InputUse; run: RunResult }
  | { kind: "stage"; stage: StageResult; run: RunResult; variantName: string }
  | { kind: "run"; run: RunResult; variantName: string };

interface Api {
  target: InspectTarget | null;
  inspect(t: InspectTarget): void;
  close(): void;
}

const Ctx = createContext<Api>({ target: null, inspect: () => {}, close: () => {} });

export function InspectorProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<InspectTarget | null>(null);
  const inspect = useCallback((t: InspectTarget) => setTarget(t), []);
  const close = useCallback(() => setTarget(null), []);
  const value = useMemo(() => ({ target, inspect, close }), [target, inspect, close]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useInspector = () => useContext(Ctx);
