// The hero's 3D car: which model to load and how to pose it. Everything here depends on the model,
// so swapping the model means revisiting these numbers (see web/public/hero/ATTRIBUTION.md).

/** A note's anchor on the car, in the car's own box: u from rear (-1) to front (+1), v from ground (0)
 *  to roof (1), w from the left side (-1) to the right side (+1). `face` points out of that side of the
 *  car: the point is dropped onto the body along it, and the note dims when the side turns away. */
export interface CarAnchor {
  n: 1 | 2 | 3;
  at: [u: number, v: number, w: number];
  face: [number, number, number];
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
  /** Lens angle (degrees). A long lens keeps the car upright; a short one makes it lean. */
  fov: number;
  /** Camera height as a share of the car's height; 0.5 is dead level. */
  eye: number;
  anchors: CarAnchor[];
}

export const CAR: CarConfig = {
  url: "/hero/car.glb",
  yawOffset: 0,
  restYaw: 0.74,
  sway: 0.22,
  swayPeriod: 16,
  fov: 11,
  eye: 0.95,
  anchors: [
    { n: 1, at: [-0.78, 0.62, 1], face: [0, 0, 1], ball: [60, -300] }, // charging flap, rear quarter
    { n: 2, at: [-0.63, 0.2, 1], face: [0, 0, 1], ball: [70, 170] }, // rear wheel
    { n: 3, at: [-1, 0.6, 0], face: [-1, 0, 0], ball: [-190, -110] }, // badge on the tailgate
  ],
};


// Projected from the resting pose at the poster's aspect ratio.
export const CAR_POSTER_ANCHORS = [
  { n: 1, ball: CAR.anchors[0].ball, x: 0.36468, y: 0.45745, visible: 1 },
  { n: 2, ball: CAR.anchors[1].ball, x: 0.41628, y: 0.69398, visible: 1 },
  { n: 3, ball: CAR.anchors[2].ball, x: 0.16762, y: 0.46422, visible: 1 },
];
