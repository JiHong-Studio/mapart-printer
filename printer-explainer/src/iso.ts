import {PAL, PalKey} from './theme';

export const COS30 = Math.cos(Math.PI / 6);

/** 等距投影：x 向右下、z 向左下、y 向上 */
export const proj = (x: number, y: number, z: number, s: number, ox: number, oy: number): [number, number] => [
  ox + (x - z) * COS30 * s,
  oy + ((x + z) * 0.5 - y) * s,
];

const poly = (pts: [number, number][]) => pts.map((p) => `${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(' ');

export type Cell = {x: number; y: number; z: number};

const cubeFace = (x: number, y: number, z: number, s: number, ox: number, oy: number) => {
  const p = (a: number, b: number, c: number) => proj(a, b, c, s, ox, oy);
  return {
    // 顶面 y+1
    top: poly([p(x, y + 1, z), p(x + 1, y + 1, z), p(x + 1, y + 1, z + 1), p(x, y + 1, z + 1)]),
    // +x 面
    right: poly([p(x + 1, y, z), p(x + 1, y + 1, z), p(x + 1, y + 1, z + 1), p(x + 1, y, z + 1)]),
    // +z 面
    left: poly([p(x, y, z + 1), p(x + 1, y, z + 1), p(x + 1, y + 1, z + 1), p(x, y + 1, z + 1)]),
    center: p(x + 0.5, y + 0.5, z + 0.5),
  };
};

export type Cube = Cell & {pal: PalKey};
export type Face = ReturnType<typeof cubeFace> & {
  key: string;
  ci: number;
  depth: number;
  fillTop: string;
  fillRight: string;
  fillLeft: string;
};

export const buildFaces = (
  cubes: Cube[],
  s: number,
  ox: number,
  oy: number,
  palOfCube: (c: Cube) => {top: string; right: string; left: string},
): Face[] =>
  cubes
    .map((c, i) => {
      const p = palOfCube(c);
      return {
        ...cubeFace(c.x, c.y, c.z, s, ox, oy),
        key: `${c.x},${c.y},${c.z},${i}`,
        ci: i,
        depth: c.x + c.y + c.z,
        fillTop: p.top,
        fillRight: p.right,
        fillLeft: p.left,
      };
    })
    .sort((a, b) => a.depth - b.depth);

/** 实心盒子的可见外壳：只画 +x / +z / +y 三面朝向的方块 */
export const boxShell = (w: number, h: number, d: number, origin: Cell = {x: 0, y: 0, z: 0}, pal: PalKey = 'stone'): Cube[] => {
  const out: Cube[] = [];
  for (let x = 0; x < w; x++) {
    for (let y = 0; y < h; y++) {
      for (let z = 0; z < d; z++) {
        if (x === w - 1 || z === d - 1 || y === h - 1) {
          out.push({x: origin.x + x, y: origin.y + y, z: origin.z + z, pal});
        }
      }
    }
  }
  return out;
};

/** 实心球体只保留朝向相机的八分之一外壳 */
export const sphereShell = (r: number, center: Cell = {x: 0, y: 0, z: 0}, pal: PalKey = 'stone'): Cube[] => {
  const inside = (x: number, y: number, z: number) => {
    const dx = x + 0.5, dy = y + 0.5, dz = z + 0.5;
    return dx * dx + dy * dy + dz * dz <= r * r;
  };
  const out: Cube[] = [];
  for (let x = -r; x < r; x++) {
    for (let y = -r; y < r; y++) {
      for (let z = -r; z < r; z++) {
        if (!inside(x, y, z)) continue;
        if (inside(x + 1, y, z) && inside(x, y + 1, z) && inside(x, y, z + 1)) continue;
        out.push({x: center.x + x, y: center.y + y, z: center.z + z, pal});
      }
    }
  }
  return out;
};

export const cylinderShell = (r: number, h: number, center: Cell = {x: 0, y: 0, z: 0}, pal: PalKey = 'stone'): Cube[] => {
  const inside = (x: number, z: number) => {
    const dx = x + 0.5, dz = z + 0.5;
    return dx * dx + dz * dz <= r * r;
  };
  const out: Cube[] = [];
  for (let y = 0; y < h; y++) {
    for (let x = -r; x < r; x++) {
      for (let z = -r; z < r; z++) {
        if (!inside(x, z)) continue;
        const top = y === h - 1;
        const sideVisible = !inside(x + 1, z) || !inside(x, z + 1);
        if (!top && !sideVisible) continue;
        out.push({x: center.x + x, y: center.y + y, z: center.z + z, pal});
      }
    }
  }
  return out;
};

export const pyramidCells = (n: number, center: Cell = {x: 0, y: 0, z: 0}, pal: PalKey = 'stone'): Cube[] => {
  const out: Cube[] = [];
  for (let layer = 0; layer < n; layer++) {
    const half = n - layer;
    for (let x = -half; x < half; x++) {
      for (let z = -half; z < half; z++) {
        out.push({x: center.x + x, y: center.y + layer, z: center.z + z, pal});
      }
    }
  }
  return out;
};

/** 12 条棱的投影，用来画选区线框 */
export const boxEdges = (
  x0: number, y0: number, z0: number,
  x1: number, y1: number, z1: number,
  s: number, ox: number, oy: number,
): {a: [number, number]; b: [number, number]}[] => {
  const p = (a: number, b: number, c: number) => proj(a, b, c, s, ox, oy);
  const c = [
    p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1),
    p(x0, y1, z0), p(x1, y1, z0), p(x1, y1, z1), p(x0, y1, z1),
  ];
  const idx: [number, number][] = [
    [0, 1], [1, 2], [2, 3], [3, 0],
    [4, 5], [5, 6], [6, 7], [7, 4],
    [0, 4], [1, 5], [2, 6], [3, 7],
  ];
  return idx.map(([a, b]) => ({a: c[a], b: c[b]}));
};

export const centroid = (cubes: Cell[], s: number, ox: number, oy: number): [number, number] => {
  if (!cubes.length) return [ox, oy];
  let sx = 0, sy = 0, n = 0;
  for (const c of cubes) {
    const [px, py] = proj(c.x + 0.5, c.y + 0.5, c.z + 0.5, s, ox, oy);
    sx += px; sy += py; n++;
  }
  return [sx / n, sy / n];
};

export const palOf = (k: PalKey) => PAL[k] ?? PAL.stone;

/** 按 1:1 投影量出包围盒，再把形状缩放/平移到指定中心与尺寸内 */
export const fitShape = (
  cells: Cell[],
  cx: number,
  cy: number,
  maxW: number,
  maxH: number,
): {s: number; ox: number; oy: number; w: number; h: number} => {
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const c of cells) {
    for (let dx = 0; dx <= 1; dx++) {
      for (let dy = 0; dy <= 1; dy++) {
        for (let dz = 0; dz <= 1; dz++) {
          const [px, py] = proj(c.x + dx, c.y + dy, c.z + dz, 1, 0, 0);
          if (px < minX) minX = px;
          if (px > maxX) maxX = px;
          if (py < minY) minY = py;
          if (py > maxY) maxY = py;
        }
      }
    }
  }
  const w = maxX - minX;
  const h = maxY - minY;
  const s = Math.min(maxW / w, maxH / h);
  return {s, ox: cx - (s * (minX + maxX)) / 2, oy: cy - (s * (minY + maxY)) / 2, w: w * s, h: h * s};
};
