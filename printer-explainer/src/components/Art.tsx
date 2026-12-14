import React, {useMemo} from 'react';
import {C} from '../theme';
import {proj} from '../iso';

export type Grid = string[][];

const poly = (pts: [number, number][]) => pts.map((p) => `${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(' ');

/** 2D 版：一张「像素照片」，每格一个方块色 */
export const PixelGrid: React.FC<{
  grid: Grid;
  x: number;
  y: number;
  cell: number;
  gap?: number;
  reveal?: (i: number, j: number) => number;
  radius?: number;
}> = ({grid, x, y, cell, gap = 0, reveal, radius = 0}) => {
  const h = grid.length;
  const w = grid[0].length;
  return (
    <g>
      {grid.map((row, j) =>
        row.map((col, i) => {
          const p = reveal ? reveal(i, j) : 1;
          if (p <= 0.001) return null;
          const cw = (cell - gap) * p;
          const cx = x + i * cell + (cell - cw) / 2;
          const cy = y + j * cell + (cell - cw) / 2;
          return (
            <rect
              key={`${i}-${j}`}
              x={cx}
              y={cy}
              width={cw}
              height={cw}
              fill={col}
              rx={radius}
              opacity={Math.min(1, p * 1.4)}
            />
          );
        }),
      )}
      {h && w ? null : null}
    </g>
  );
};

/**
 * 等距版：一面由图片铺成的墙。
 * morph=0 竖着立在地上，morph=1 平铺在地面 —— 顶点直接插值，像整面墙倒下去。
 * 每个格子的 4 个角都是 3D 点，投影到屏幕再连成四边形，所以两种姿态共用一套数据。
 */
export const ArtWall: React.FC<{
  grid: Grid;
  s: number;
  ox: number;
  oy: number;
  morph?: number;
  /** 0 = 屏幕上的平面照片，1 = 立起来的等距墙。给「照片变成墙」用 */
  card?: {x: number; y: number; cell: number};
  cardProgress?: number;
  at?: (i: number, j: number) => number;
  dur?: number;
  gap?: number;
  depth?: number;
  shell?: boolean;
  shellColor?: string;
  opacity?: number;
}> = ({grid, s, ox, oy, morph = 0, card, cardProgress = 1, at, dur = 8, gap = 0.045, depth = 1, shell = true, shellColor = '#0B1A28', opacity = 1}) => {
  const n = grid.length;
  const m = morph;
  const cells = useMemo(() => grid.flatMap((row, j) => row.map((col, i) => ({i, j, col}))), [grid]);

  const P = (x: number, y: number, z: number): [number, number] => proj(x, y, z, s, ox, oy);
  const corner = (i: number, j: number, dx: number, dy: number): [number, number] => {
    // 竖墙：x 向右、y 向上，前面在 z=depth
    const vy = n - 1 - j;
    const v = P(i + dx, vy + dy, depth);
    // 平铺：x 向右、z 向里，顶面在 y=0
    const f = P(i + dx, 0, j + dy);
    let out: [number, number] = [v[0] + (f[0] - v[0]) * m, v[1] + (f[1] - v[1]) * m];
    if (card && cardProgress < 1) {
      // 从屏幕上的照片飞到等距位置：按格子对角线错开，形成一波「飞出来」的浪
      const t = Math.max(0, Math.min(1, 1 - cardProgress));
      const local = Math.max(0, Math.min(1, (t * 1.45 - ((i + j) / (n * 2)) * 0.45) / 0.55));
      const cx0 = card.x + (i + dx) * card.cell;
      const cy0 = card.y + (j + dy) * card.cell;
      out = [cx0 + (out[0] - cx0) * local, cy0 + (out[1] - cy0) * local];
    }
    return out;
  };

  // 外壳（厚度）：整面墙的轮廓往屏幕右下挪一点，露出一条边
  const shellPts = [
    corner(0, 0, 0, 1),
    corner(n - 1, 0, 1, 1),
    corner(n - 1, n - 1, 1, 0),
    corner(0, n - 1, 0, 0),
  ].map((p) => [p[0] + 12, p[1] + 12] as [number, number]);

  return (
    <g opacity={opacity}>
      {shell ? <polygon points={poly(shellPts)} fill={shellColor} opacity={0.92} /> : null}
      {cells.map(({i, j, col}) => {
        const p0 = at ? Math.max(0, Math.min(1, at(i, j))) : 1;
        if (p0 <= 0.001) return null;
        const g = gap / 2;
        const q = [corner(i, j, g, g), corner(i, j, 1 - g, g), corner(i, j, 1 - g, 1 - g), corner(i, j, g, 1 - g)];
        const cx = (q[0][0] + q[1][0] + q[2][0] + q[3][0]) / 4;
        const cy = (q[0][1] + q[1][1] + q[2][1] + q[3][1]) / 4;
        const sc = 0.55 + 0.45 * p0;
        return (
          <g key={`${i}-${j}`} opacity={Math.min(1, p0 * 1.5)}>
            <polygon
              points={poly(q)}
              fill={col}
              stroke="rgba(4,9,15,0.35)"
              strokeWidth={0.8}
              transform={`translate(${cx.toFixed(2)} ${cy.toFixed(2)}) scale(${sc.toFixed(3)}) translate(${(-cx).toFixed(2)} ${(-cy).toFixed(2)})`}
            />
          </g>
        );
      })}
    </g>
  );
};

/** 地面上的青色网格，给等距场景一个落脚点 */
export const Floor: React.FC<{n: number; s: number; ox: number; oy: number; opacity?: number}> = ({n, s, ox, oy, opacity = 1}) => {
  const lines: React.ReactNode[] = [];
  for (let i = 0; i <= n; i++) {
    const a = proj(i, 0, 0, s, ox, oy);
    const b = proj(i, 0, n, s, ox, oy);
    const c = proj(0, 0, i, s, ox, oy);
    const d = proj(n, 0, i, s, ox, oy);
    lines.push(
      <line key={`a${i}`} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={C.line} strokeWidth={1} />,
      <line key={`b${i}`} x1={c[0]} y1={c[1]} x2={d[0]} y2={d[1]} stroke={C.line} strokeWidth={1} />,
    );
  }
  return <g opacity={opacity}>{lines}</g>;
};

/** 屏幕空间里的「纸」：给照片加一圈边、一个文件名 */
export const PhotoFrame: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  label?: string;
  accent?: string;
  opacity?: number;
}> = ({x, y, w, h, label, accent = C.amber, opacity = 1}) => (
  <g opacity={opacity}>
    <rect x={x - 14} y={y - 14} width={w + 28} height={h + 28} fill="#0A1622" stroke={`${accent}66`} strokeWidth={1.5} />
    <rect x={x - 14} y={y - 14} width={w + 28} height={8} fill={accent} opacity={0.5} />
    {label ? (
      <text x={x - 14} y={y + h + 34} fill={C.muted} fontFamily="'JetBrains Mono', monospace" fontSize={20} letterSpacing={1}>
        {label}
      </text>
    ) : null}
  </g>
);

/**
 * 屏幕空间里的「3D 墙」：把一张像素画放进 css 3D，靠 rotateY 从「平铺的照片」
 * 慢慢转成「立在场景里的一面墙」。比等距投影更直观，也更好做补间。
 */
export const Wall3D: React.FC<{
  grid: Grid;
  size: number;
  rotateY?: number;
  rotateX?: number;
  cellGap?: number;
  opacity?: number;
  glow?: boolean;
  style?: React.CSSProperties;
}> = ({grid, size, rotateY = 0, rotateX = 0, cellGap = 1, opacity = 1, glow = true, style}) => {
  const n = grid.length;
  const cell = size / n;
  return (
    <div style={{position: 'absolute', ...style, opacity}}>
      <div
        style={{
          width: size,
          height: size,
          transform: `perspective(1500px) rotateX(${rotateX}deg) rotateY(${rotateY}deg)`,
          transformStyle: 'preserve-3d',
          boxShadow: glow
            ? `0 0 0 1px rgba(127,213,242,0.25), 0 40px 90px rgba(0,0,0,0.65)`
            : undefined,
        }}
      >
        <svg width={size} height={size} style={{display: 'block'}}>
          <rect x={0} y={0} width={size} height={size} fill="#0A1622" />
          {grid.map((row, j) =>
            row.map((col, i) => (
              <rect
                key={`${i}-${j}`}
                x={i * cell + cellGap / 2}
                y={j * cell + cellGap / 2}
                width={cell - cellGap}
                height={cell - cellGap}
                fill={col}
              />
            )),
          )}
        </svg>
      </div>
    </div>
  );
};
