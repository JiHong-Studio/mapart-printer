import {PAL_WOOL} from './theme';

/**
 * 一张 32×32 的「样例照片」：日落山谷与湖。全部用代码画，没有外部素材。
 * 先算成 RGB，再按真实的 16 色羊毛调色板量化 —— 视频里「原图 → 方块」
 * 前后两张图用的是同一份数据，缩放、色板都一致。
 *
 * 配色刻意贴着羊毛色走（暖色天空 / 棕色山影 / 蓝色湖面），
 * 量化之后形状仍然清楚，不会糊成一片灰。
 */
export const N = 32;
export const HORIZON = 21;

const clamp = (v: number, a = 0, b = 255) => Math.max(a, Math.min(b, v));
const hexToRgb = (h: string): [number, number, number] => {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const rgbToHex = (c: [number, number, number]) =>
  '#' + c.map((v) => clamp(Math.round(v)).toString(16).padStart(2, '0')).join('');

/** 确定性伪随机：同一份代码每次渲染出同一张图 */
export const rnd = (i: number) => {
  const x = Math.sin(i * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
};

const mix = (a: [number, number, number], b: [number, number, number], t: number): [number, number, number] => [
  a[0] + (b[0] - a[0]) * t,
  a[1] + (b[1] - a[1]) * t,
  a[2] + (b[2] - a[2]) * t,
];

/** 天空：紫 → 品红 → 红 → 橙 → 暖黄 */
const SKY: [number, [number, number, number]][] = [
  [0.0, hexToRgb('#4B2A6E')],
  [0.24, hexToRgb('#8A2E6B')],
  [0.46, hexToRgb('#C2425E')],
  [0.68, hexToRgb('#E46B42')],
  [0.86, hexToRgb('#F2923D')],
  [1.0, hexToRgb('#FFC55C')],
];

const skyAt = (t: number) => {
  for (let i = 1; i < SKY.length; i++) {
    if (t <= SKY[i][0]) {
      const [t0, c0] = SKY[i - 1];
      const [t1, c1] = SKY[i];
      return mix(c0, c1, (t - t0) / (t1 - t0));
    }
  }
  return SKY[SKY.length - 1][1];
};

const SUN = {x: 20.4, y: 11.6, r: 3.1};

/** 山脊线：平滑起伏，再在太阳正下方压出一个山口 */
const ridge = (x: number) =>
  4.6 +
  2.1 * Math.sin(x * 0.23 + 1.0) +
  1.2 * Math.sin(x * 0.61 + 0.3) -
  2.8 * Math.exp(-(((x - SUN.x) / 4.6) ** 2));

export const ART_RGB: [number, number, number][][] = (() => {
  const rows: [number, number, number][][] = [];
  for (let y = 0; y < N; y++) {
    const row: [number, number, number][] = [];
    for (let x = 0; x < N; x++) {
      let c: [number, number, number];
      if (y < HORIZON) {
        c = skyAt(y / (HORIZON - 1));

        // 太阳：实心圆 + 一圈暖光
        const d = Math.hypot(x + 0.5 - SUN.x, y + 0.5 - SUN.y);
        if (d < SUN.r) {
          const k = 1 - d / SUN.r;
          c = mix(hexToRgb('#FFC247'), hexToRgb('#FFFBE8'), Math.pow(k, 0.4));
        } else if (d < SUN.r * 2.4) {
          c = mix(c, hexToRgb('#FFD173'), 0.5 * (1 - (d - SUN.r) / (SUN.r * 1.4)));
        }

        // 山影：平滑的棕色剪影；靠近山脊的几行被夕阳照亮
        const top = HORIZON - ridge(x);
        if (y >= top) {
          const k = Math.min(1, (y - top) / 5);
          c = mix(hexToRgb('#6E3C1F'), hexToRgb('#3A2419'), k);
          const rim = Math.max(0, 1 - (y - top) / 1.6);
          c = mix(c, hexToRgb('#E0973F'), rim * 0.85);
        }
      } else {
        // 湖面：从近岸的青蓝渐变到远处的深蓝，再叠一层横向水波
        const t = (y - HORIZON) / Math.max(1, N - HORIZON - 1);
        c = mix(hexToRgb('#4B54C4'), hexToRgb('#2A2B78'), t);
        const band = Math.sin(y * 1.6 + x * 0.1) * 0.5 + 0.5;
        c = mix(c, hexToRgb('#5A63D6'), band * 0.55);

        // 倒影：太阳正下方一条晃动的暖色光带（边缘柔和过渡）
        const dx = Math.abs(x + 0.5 - SUN.x + Math.sin(y * 1.5) * 1.3);
        const w = 4.2 - t * 2.6;
        if (dx < w + 1.2) {
          const k = Math.min(1, (w + 1.2 - dx) / 1.2);
          const warm = y - HORIZON < 5 ? hexToRgb('#FFC247') : hexToRgb('#F2913D');
          c = mix(c, warm, k);
        }
        if (y === HORIZON) c = mix(c, hexToRgb('#2A1B2E'), 0.5);
      }
      row.push([clamp(c[0]), clamp(c[1]), clamp(c[2])]);
    }
    rows.push(row);
  }
  return rows;
})();

const wool = PAL_WOOL.map((p) => hexToRgb(p.hex));

export const nearestWool = (c: [number, number, number]) => {
  let best = 0;
  let bd = Infinity;
  for (let i = 0; i < wool.length; i++) {
    const w = wool[i];
    const d = (w[0] - c[0]) ** 2 * 0.3 + (w[1] - c[1]) ** 2 * 0.59 + (w[2] - c[2]) ** 2 * 0.11;
    if (d < bd) {
      bd = d;
      best = i;
    }
  }
  return best;
};

/** 量化后的整数索引：0 = 白羊毛 … 15 = 黑羊毛 */
export const ART_Q: number[][] = ART_RGB.map((row) => row.map((c) => nearestWool(c)));

export const ART_Q_HEX: string[][] = ART_Q.map((row) => row.map((i) => PAL_WOOL[i].hex));

export const ART_RGB_HEX: string[][] = ART_RGB.map((row) => row.map(rgbToHex));

/** 取一块矩形，给「放大看一个格子」用 */
export const cropOf = (grid: string[][], cx: number, cy: number, w: number, h: number) =>
  Array.from({length: h}, (_, y) => Array.from({length: w}, (_, x) => grid[cy + y]?.[cx + x] ?? '#000'));

/** 统计这张图用到的羊毛种类，用于画面里的「N 种颜色」 */
export const ART_COLORS = (() => {
  const set = new Set<number>();
  ART_Q.forEach((r) => r.forEach((i) => set.add(i)));
  return [...set].sort((a, b) => a - b);
})();

export const hexToRgbExport = hexToRgb;
export const rgbToHexExport = rgbToHex;
export const clampExport = clamp;
