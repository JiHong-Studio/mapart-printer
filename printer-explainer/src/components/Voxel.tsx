import React, {useMemo} from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, PAL} from '../theme';
import {Cube, buildFaces, boxEdges, proj} from '../iso';

/**
 * 等距方块场：整体是一张 SVG，每个方块 3 个面。
 * 所有动画都由 frame 直接算出来（不用 CSS 动画），保证逐帧可复现。
 */
export const VoxelField: React.FC<{
  cubes: Cube[];
  s: number;
  ox: number;
  oy: number;
  at: (c: Cube, i: number) => number;
  dur?: number;
  style?: 'rise' | 'pop' | 'fade';
  stroke?: string;
  strokeWidth?: number;
  palOfCube?: (c: Cube) => {top: string; right: string; left: string};
}> = ({
  cubes,
  s,
  ox,
  oy,
  at,
  dur = 10,
  style = 'rise',
  stroke = 'rgba(4,10,7,0.55)',
  strokeWidth = 0.9,
  palOfCube,
}) => {
  const frame = useCurrentFrame();
  const faces = useMemo(
    () => buildFaces(cubes, s, ox, oy, palOfCube ?? ((c) => PAL[c.pal] ?? PAL.stone)),
    [cubes, s, ox, oy, palOfCube],
  );

  return (
    <g>
      {faces.map((f) => {
        const start = at(cubes[f.ci], f.ci);
        const p = interpolate(frame, [start, start + dur], [0, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        if (p <= 0.001) return null;

        const rise = style === 'rise' ? (1 - p) * 26 : 0;
        const scale = style === 'fade' ? 1 : 0.72 + 0.28 * p;
        const [cx, cy] = f.center;
        const transform = `translate(${cx.toFixed(2)} ${(cy + rise).toFixed(2)}) scale(${scale.toFixed(3)}) translate(${(-cx).toFixed(2)} ${(-cy).toFixed(2)})`;

        return (
          <g key={f.key} transform={transform} opacity={p}>
            <polygon points={f.top} fill={f.fillTop} />
            <polygon points={f.right} fill={f.fillRight} />
            <polygon points={f.left} fill={f.fillLeft} />
            <polygon points={f.top} fill="none" stroke={stroke} strokeWidth={strokeWidth} />
            <polygon points={f.right} fill="none" stroke={stroke} strokeWidth={strokeWidth} />
            <polygon points={f.left} fill="none" stroke={stroke} strokeWidth={strokeWidth} />
          </g>
        );
      })}
    </g>
  );
};

/** y=0 的地面网格，用来给方块一个落脚点 */
export const GroundPlane: React.FC<{
  n: number;
  s: number;
  ox: number;
  oy: number;
  opacity?: number;
  color?: string;
}> = ({n, s, ox, oy, opacity = 0.5, color = 'rgba(127,213,242,0.30)'}) => {
  const lines: React.ReactNode[] = [];
  for (let i = 0; i <= n; i++) {
    const a = proj(i, 0, 0, s, ox, oy);
    const b = proj(i, 0, n, s, ox, oy);
    const c = proj(0, 0, i, s, ox, oy);
    const d = proj(n, 0, i, s, ox, oy);
    lines.push(
      <line key={`z${i}`} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={color} strokeWidth={1} />,
      <line key={`x${i}`} x1={c[0]} y1={c[1]} x2={d[0]} y2={d[1]} stroke={color} strokeWidth={1} />,
    );
  }
  return <g opacity={opacity}>{lines}</g>;
};

/** 选区线框：12 条棱 + 3 个可见面的淡填充 + 8 个角点 */
export const RegionWire: React.FC<{
  box: {x0: number; y0: number; z0: number; x1: number; y1: number; z1: number};
  s: number;
  ox: number;
  oy: number;
  progress: number;
  color?: string;
  fill?: boolean;
  dash?: boolean;
}> = ({box, s, ox, oy, progress, color = C.accent, fill = true, dash = true}) => {
  const frame = useCurrentFrame();
  const edges = boxEdges(box.x0, box.y0, box.z0, box.x1, box.y1, box.z1, s, ox, oy);
  const p = (a: number, b: number, c: number) => proj(a, b, c, s, ox, oy);
  const face = (pts: [number, number][]) => pts.map((q) => `${q[0].toFixed(2)},${q[1].toFixed(2)}`).join(' ');

  const {x0, y0, z0, x1, y1, z1} = box;
  const topFace = face([p(x0, y1, z0), p(x1, y1, z0), p(x1, y1, z1), p(x0, y1, z1)]);
  const rightFace = face([p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), p(x1, y0, z1)]);
  const leftFace = face([p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)]);

  return (
    <g opacity={progress}>
      {fill ? (
        <g opacity={0.16 * progress}>
          <polygon points={topFace} fill={color} />
          <polygon points={rightFace} fill={color} opacity={0.62} />
          <polygon points={leftFace} fill={color} opacity={0.42} />
        </g>
      ) : null}
      {edges.map((e, i) => (
        <line
          key={i}
          x1={e.a[0]}
          y1={e.a[1]}
          x2={e.b[0]}
          y2={e.b[1]}
          stroke={color}
          strokeWidth={2}
          strokeDasharray={dash ? '9 7' : undefined}
          strokeDashoffset={dash ? -frame * 0.8 : undefined}
          strokeLinecap="round"
          opacity={0.55 + 0.45 * progress}
        />
      ))}
      {[
        [x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1],
        [x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1],
      ].map(([x, y, z], i) => {
        const [px, py] = p(x, y, z);
        return <circle key={i} cx={px} cy={py} r={4} fill={color} opacity={0.9} />;
      })}
    </g>
  );
};

/** 背景：暗底 + 透视地板 + 暗角 */
export const Backdrop: React.FC<{gridOpacity?: number; hue?: number}> = ({gridOpacity = 0.35, hue = 0}) => {
  const frame = useCurrentFrame();
  const drift = (frame * 0.35) % 120;
  return (
    <AbsoluteFill style={{background: `radial-gradient(120% 90% at 50% 8%, ${C.bg2} 0%, ${C.bg} 62%, #03080E 100%)`}}>
      <AbsoluteFill
        style={{
          perspective: '900px',
          perspectiveOrigin: '50% 22%',
          overflow: 'hidden',
          opacity: gridOpacity,
        }}
      >
        <div
          style={{
            position: 'absolute',
            left: '-30%',
            top: '46%',
            width: '160%',
            height: '160%',
            transform: 'rotateX(74deg)',
            backgroundImage: `linear-gradient(${C.line} 1px, transparent 1px), linear-gradient(90deg, ${C.line} 1px, transparent 1px)`,
            backgroundSize: '120px 120px',
            backgroundPosition: `0px ${drift}px, 0px 0px`,
            maskImage: 'radial-gradient(52% 46% at 50% 22%, #000 0%, transparent 78%)',
            WebkitMaskImage: 'radial-gradient(52% 46% at 50% 22%, #000 0%, transparent 78%)',
            filter: `hue-rotate(${hue}deg)`,
          }}
        />
      </AbsoluteFill>
      <AbsoluteFill
        style={{
          background: 'radial-gradient(75% 60% at 50% 45%, transparent 40%, rgba(0,0,0,0.75) 100%)',
        }}
      />
    </AbsoluteFill>
  );
};
