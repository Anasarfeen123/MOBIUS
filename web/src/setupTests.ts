import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";

// The 1 s default for findBy/waitFor is too short when every jsdom file renders the lazy routes in
// parallel: the wizard and database suites failed about one run in three on a loaded machine.
configure({ asyncUtilTimeout: 5000 });

// jsdom has no canvas. The WebGL backgrounds already treat a missing context as "draw nothing",
// so a null context keeps tests quiet without changing what they exercise.
HTMLCanvasElement.prototype.getContext = (() => null) as unknown as HTMLCanvasElement["getContext"];

// jsdom has no IntersectionObserver; counting figures and reveals use it to start when seen.
if (!("IntersectionObserver" in globalThis)) {
  globalThis.IntersectionObserver = class {
    readonly root = null;
    readonly rootMargin = "";
    readonly thresholds = [];
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  } as unknown as typeof IntersectionObserver;
}
