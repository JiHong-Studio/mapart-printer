import React from 'react';
import {interpolate, spring, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';

const BRAND = 'Printer';

/** 逐字从下往上顶出来的像素字标；末尾带一个会闪的方块光标 */
export const Wordmark: React.FC<{
  size?: number;
  delay?: number;
  color?: string;
  cursor?: boolean;
  spread?: number;
}> = ({size = 132, delay = 0, color = C.ink, cursor = true, spread = 2.4}) => {
  const frame = useCurrentFrame();
  const blink = Math.floor(frame / 15) % 2 === 0;
  return (
    <div style={{display: 'flex', alignItems: 'flex-end', justifyContent: 'center'}}>
      {BRAND.split('').map((ch, i) => {
        const p = spring({
          frame: frame - delay - i * spread,
          fps: 30,
          config: {damping: 15, mass: 0.55, stiffness: 150},
        });
        return (
          <span
            key={i}
            style={{
              display: 'inline-block',
              fontFamily: F.cjk,
              fontWeight: 900,
              fontSize: size,
              lineHeight: 1,
              color,
              letterSpacing: 1,
              overflow: 'hidden',
              height: size * 1.02,
            }}
          >
            <span
              style={{
                display: 'inline-block',
                transform: `translateY(${(1 - p) * size}px)`,
                opacity: Math.min(1, p * 1.6),
              }}
            >
              {ch}
            </span>
          </span>
        );
      })}
      {cursor ? (
        <span
          style={{
            display: 'inline-block',
            width: size * 0.42,
            height: size * 0.86,
            marginLeft: size * 0.12,
            marginBottom: size * 0.1,
            background: C.accent,
            opacity: interpolate(frame - delay, [0, 20], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) * (blink ? 1 : 0.15),
            boxShadow: `0 0 30px ${C.accent}66`,
          }}
        />
      ) : null}
    </div>
  );
};

/** 9×9 的像素小图标：一个「图片」框，里面有太阳和山 */
const ICON = [
  '.........',
  '.#######.',
  '.#.....#.',
  '.#..#..#.',
  '.#.....#.',
  '.#.##..#.',
  '.#.#.#.#.',
  '.#######.',
  '.........',
];

export const PixelIcon: React.FC<{size?: number; delay?: number; gap?: number}> = ({size = 96, delay = 0, gap = 2}) => {
  const frame = useCurrentFrame();
  const cell = (size - gap * 8) / 9;
  return (
    <svg width={size} height={size} style={{overflow: 'visible'}}>
      {ICON.map((row, y) =>
        row.split('').map((ch, x) => {
          if (ch === '.') return null;
          const isBorder = ICON[y][x] === '#' && (y === 1 || y === 7 || x === 1 || x === 7);
          const isSun = x === 4 && y === 3;
          const p = spring({
            frame: frame - delay - (x + y) * 0.6,
            fps: 30,
            config: {damping: 18, mass: 0.5},
          });
          const color = isSun ? C.amber : isBorder ? C.accent : C.accentSoft;
          return (
            <rect
              key={`${x}-${y}`}
              x={x * (cell + gap)}
              y={y * (cell + gap)}
              width={cell}
              height={cell}
              fill={color}
              opacity={(isBorder ? 1 : 0.85) * Math.min(1, p * 1.5)}
              transform={`translate(${size / 2} ${size / 2}) scale(${0.6 + 0.4 * p}) translate(${-size / 2} ${-size / 2})`}
            />
          );
        }),
      )}
    </svg>
  );
};

/** 右下角常驻水印 */
export const Watermark: React.FC<{text?: string}> = ({text = '霽虹工作室'}) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame, [10, 40], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        position: 'absolute',
        right: 56,
        bottom: 44,
        display: 'flex',
        alignItems: 'center',
        gap: 14,
        opacity: 0.34 * p,
      }}
    >
      <div style={{position: 'relative', width: 34, height: 34}}>
        <PixelIcon size={34} gap={1} />
      </div>
      <div style={{fontFamily: F.cjk, fontSize: 22, color: C.ink, letterSpacing: 4}}>{text}</div>
    </div>
  );
};
