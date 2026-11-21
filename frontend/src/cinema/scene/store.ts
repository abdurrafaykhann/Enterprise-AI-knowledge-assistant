/** Mutable state shared between the page (DOM) and the WebGL scene, read every frame. */
export const sx = {
  /** 0..1 scroll progress through the whole page */
  p: 0,
  /** scroll velocity, roughly -1..1 */
  v: 0,
  /** pointer in NDC (-1..1) */
  px: 0,
  py: 0,
  /** pointer in uv (0..1, y up) */
  mx: 0.5,
  my: 0.5,
  /** 0 Ben, 1 Chloe, 2 Amira */
  persona: 0,
  /** document topic to highlight in the archive, or -1 */
  topic: -1,
  /** 0 = approval gate closed, 1 = open */
  gate: 0,
};

export const damp = (a: number, b: number, lambda: number, dt: number) => a + (b - a) * (1 - Math.exp(-lambda * dt));
