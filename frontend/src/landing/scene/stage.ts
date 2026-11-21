import * as THREE from "three";

/** Shared, mutable state that lets the figure, the floating sheets and the data beam react to one another. */
export interface Stage {
  count: number;
  /** sheets the figure can reach with its screen-right arm */
  eligible: number[];
  /** world position of each sheet (written by the sheets every frame) */
  sheets: THREE.Vector3[];
  /** index of the sheet the figure is attending to, or -1 */
  active: { current: number };
  /** 0..1 how strongly the figure is engaged with the active sheet */
  engage: { current: number };
  /** world position of the left fingertip (written by the figure) */
  hand: THREE.Vector3;
}

export function createStage(count: number, eligible: number[]): Stage {
  return {
    count,
    eligible,
    sheets: Array.from({ length: count }, () => new THREE.Vector3(0, 2, -1)),
    active: { current: -1 },
    engage: { current: 0 },
    hand: new THREE.Vector3(0, 1.3, 0.3),
  };
}
