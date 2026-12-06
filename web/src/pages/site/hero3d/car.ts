// The hero's 3D car: which model to load and how to pose it. Everything here depends on the model,
// so swapping the model means revisiting these numbers (see web/public/hero/ATTRIBUTION.md).

/** A note's anchor on the car, in the car's own box: u from rear (-1) to front (+1), v from ground (0)
 *  to roof (1), w from the left side (-1) to the right side (+1). `normal` faces out of the body, in the
 *  same axes, and hides the note's dot when that face turns away from the viewer. */
export interface CarAnchor {
  n: 1 | 2 | 3;
  at: [u: number, v: number, w: number];
  normal: [number, number, number];
  /** Where the balloon sits relative to the anchor, in drawing units (the 1118 × 736 view). */
  ball: [dx: number, dy: number];
}

export interface CarConfig {
  url: string;
  /** The car's length is laid along X automatically; set this to Math.PI if its front ends up at -X. */
  yawOffset: number;
  /** Resting view: how far the car is turned from side-on (radians). Positive shows more of the rear. */
  restYaw: number;
  /** Idle sway either side of the resting view (radians) and its period (s). */
  sway: number;
  swayPeriod: number;
  /** Camera height as a share of the car's height; a little above the roof reads as a drawing. */
  eye: number;
  anchors: CarAnchor[];
}

export const CAR: CarConfig = {
  url: "/hero/car.glb",
  yawOffset: Math.PI,
  restYaw: 0.86,
  sway: 0.3,
  swayPeriod: 16,
  eye: 1.25,
  anchors: [
    { n: 1, at: [-0.5, 0.62, 1], normal: [0, 0.2, 1], ball: [-150, -150] }, // charging flap, rear quarter
    { n: 2, at: [-0.62, 0.2, 1], normal: [0, 0, 1], ball: [-110, 130] }, // rear wheel
    { n: 3, at: [-1, 0.55, 0], normal: [-1, 0, 0], ball: [-190, 40] }, // badge on the tailgate
  ],
};
