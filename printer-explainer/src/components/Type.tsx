import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {C, F} from '../theme';

// 段落之间做了 12 帧的交叉溶解（见 Promo.tsx 的 OVERLAP），所以标题类元素
// 要把动画提前一点，否则切点之后会先空半秒。
const HEADSTART = 8;

export const Kicker: React.FC<{children: React.ReactNode; color?: string; delay?: number}> = ({
  children,
  color = C.accent,
  delay = 0,
}) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame - delay + HEADSTART, [0, 14], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 14,
        opacity: p,
        transform: `translateX(${(1 - p) * -18}px)`,
      }}
    >
      <div style={{width: 14, height: 14, background: color, boxShadow: `0 0 18px ${color}`}} />
      <div
        style={{
          fontFamily: F.mono,
          fontSize: 24,
          letterSpacing: 6,
          color,
          textTransform: 'uppercase',
          fontWeight: 700,
        }}
      >
        {children}
      </div>
    </div>
  );
};

/** 逐行上滑 + 擦除式入场，每行 stagger 8 帧 */
export const Headline: React.FC<{
  lines: React.ReactNode[];
  size?: number;
  delay?: number;
  stagger?: number;
  color?: string;
  lineHeight?: number;
  weight?: number;
}> = ({lines, size = 84, delay = 0, stagger = 7, color = C.ink, lineHeight = 1.18, weight = 900}) => {
  const frame = useCurrentFrame();
  return (
    <div style={{display: 'flex', flexDirection: 'column', gap: size * 0.12}}>
      {lines.map((line, i) => {
        const p = interpolate(frame - delay - i * stagger + HEADSTART, [0, 16], [0, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        return (
          <div key={i} style={{overflow: 'hidden', paddingBottom: size * 0.06}}>
            <div
              style={{
                fontFamily: F.cjk,
                fontWeight: weight,
                fontSize: size,
                lineHeight,
                color,
                letterSpacing: 1,
                transform: `translateY(${(1 - p) * size * 1.05}px)`,
                opacity: p,
                whiteSpace: 'nowrap',
              }}
            >
              {line}
            </div>
          </div>
        );
      })}
    </div>
  );
};

export const Sub: React.FC<{children: React.ReactNode; delay?: number; size?: number; color?: string}> = ({
  children,
  delay = 0,
  size = 34,
  color = C.muted,
}) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame - delay + HEADSTART, [0, 16], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        fontFamily: F.cjk,
        fontWeight: 400,
        fontSize: size,
        color,
        opacity: p,
        transform: `translateY(${(1 - p) * 14}px)`,
        letterSpacing: 1,
        lineHeight: 1.5,
      }}
    >
      {children}
    </div>
  );
};

export const Chip: React.FC<{
  children: React.ReactNode;
  delay?: number;
  accent?: string;
  mono?: boolean;
  size?: number;
}> = ({children, delay = 0, accent = C.accent, mono = true, size = 26}) => {
  const frame = useCurrentFrame();
  const p = spring({frame: frame - delay + HEADSTART, fps: 30, config: {damping: 200, mass: 0.5}});
  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 10,
        padding: `${size * 0.42}px ${size * 0.85}px`,
        border: `1.5px solid ${accent}55`,
        background: `${accent}12`,
        color: accent,
        fontFamily: mono ? F.mono : F.cjk,
        fontSize: size,
        fontWeight: 600,
        letterSpacing: 1,
        opacity: p,
        transform: `scale(${0.94 + 0.06 * p})`,
        whiteSpace: 'nowrap',
      }}
    >
      {children}
    </div>
  );
};

/** 指令文本：等号部分高亮，可带打字机光标 */
export const Cmd: React.FC<{text: string; delay?: number; size?: number; typed?: number; color?: string}> = ({
  text,
  delay = 0,
  size = 40,
  typed = 1,
  color = C.ink,
}) => {
  const frame = useCurrentFrame();
  const chars = Math.max(0, Math.round(text.length * Math.min(1, Math.max(0, typed))));
  const visible = text.slice(0, chars);
  const showCursor = frame - delay > 0 && Math.floor((frame - delay) / 8) % 2 === 0;
  const p = interpolate(frame - delay, [0, 8], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        fontFamily: F.mono,
        fontWeight: 700,
        fontSize: size,
        color,
        opacity: p,
        letterSpacing: 0.5,
      }}
    >
      <span style={{color: C.accent}}>{visible.slice(0, 1)}</span>
      <span>{visible.slice(1)}</span>
      <span
        style={{
          display: 'inline-block',
          width: size * 0.5,
          height: size * 1.05,
          marginLeft: 4,
          background: showCursor ? C.accent : 'transparent',
          opacity: chars < text.length || showCursor ? 1 : 0,
        }}
      />
    </div>
  );
};

/** 统一的场景容器：入场淡入 + 出场淡出（可叠加轻微位移） */
export const SceneWrap: React.FC<{
  children: React.ReactNode;
  duration: number;
  fadeIn?: number;
  fadeOut?: number;
  style?: React.CSSProperties;
}> = ({children, duration, fadeIn = 12, fadeOut = 0, style}) => {
  const frame = useCurrentFrame();
  const inP = fadeIn > 0 ? interpolate(frame, [0, fadeIn], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 1;
  const outP =
    fadeOut > 0
      ? interpolate(frame, [duration - fadeOut, duration], [1, 0], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        })
      : 1;
  const p = Math.min(inP, outP);
  return (
    <AbsoluteFill
      style={{
        opacity: p,
        transform: `translateY(${(1 - inP) * 18}px)`,
        ...style,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

/** 左侧文字栏 + 右侧画面栏的通用版式 */
export const Split: React.FC<{left: React.ReactNode; right: React.ReactNode; visualRight?: number}> = ({
  left,
  right,
  visualRight = 900,
}) => {
  const {height} = useVideoConfig();
  return (
    <AbsoluteFill>
      <div
        style={{
          position: 'absolute',
          left: 130,
          top: 0,
          height,
          width: 700,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          gap: 26,
        }}
      >
        {left}
      </div>
      <div style={{position: 'absolute', left: visualRight, top: 0, right: 40, height, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
        {right}
      </div>
    </AbsoluteFill>
  );
};

export const Stat: React.FC<{value: number; label: string; suffix?: string; delay?: number; width?: number}> = ({
  value,
  label,
  suffix,
  delay = 0,
  width = 280,
}) => {
  const frame = useCurrentFrame();
  const n = Math.round(interpolate(frame - delay, [0, 34], [0, value], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
  const p = interpolate(frame - delay, [0, 14], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div style={{opacity: p, transform: `translateY(${(1 - p) * 20}px)`, width, textAlign: 'center'}}>
      <div style={{fontFamily: F.mono, fontWeight: 700, fontSize: 132, color: C.accent, lineHeight: 1, letterSpacing: -2}}>
        {n}
        {suffix ? <span style={{fontSize: 54, color: C.muted, marginLeft: 8}}>{suffix}</span> : null}
      </div>
      <div style={{fontFamily: F.cjk, fontWeight: 500, fontSize: 30, color: C.ink, marginTop: 14, letterSpacing: 1, whiteSpace: 'nowrap'}}>
        {label}
      </div>
    </div>
  );
};

/** 小注释：等宽、弱化，跟在标题下面当「人话解释」 */
export const Note: React.FC<{children: React.ReactNode; delay?: number; color?: string; size?: number}> = ({
  children,
  delay = 0,
  color = C.muted,
  size = 24,
}) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame - delay + HEADSTART, [0, 14], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        fontFamily: F.mono,
        fontSize: size,
        color,
        opacity: p,
        letterSpacing: 0.6,
        lineHeight: 1.6,
        transform: `translateY(${(1 - p) * 10}px)`,
      }}
    >
      {children}
    </div>
  );
};

/** 细横线，用来分隔「标题」和「正文」 */
export const Rule: React.FC<{delay?: number; width?: number; color?: string; vertical?: boolean}> = ({
  delay = 0,
  width = 360,
  color = C.line,
  vertical = false,
}) => {
  const frame = useCurrentFrame();
  const p = spring({frame: frame - delay + HEADSTART, fps: 30, config: {damping: 200, mass: 0.4}});
  return (
    <div
      style={{
        width: vertical ? 2 : width * p,
        height: vertical ? width : 2,
        background: color,
        opacity: p,
      }}
    />
  );
};

/** 角标 / 小标签：一个方框，用来标 P1、4 KB 这种短词 */
export const Tag: React.FC<{children: React.ReactNode; color?: string; delay?: number; size?: number}> = ({
  children,
  color = C.accent,
  delay = 0,
  size = 22,
}) => {
  const frame = useCurrentFrame();
  const p = spring({frame: frame - delay + HEADSTART, fps: 30, config: {damping: 16, mass: 0.6}});
  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: `${size * 0.18}px ${size * 0.5}px`,
        border: `1.5px solid ${color}`,
        color,
        fontFamily: F.mono,
        fontWeight: 700,
        fontSize: size,
        lineHeight: 1,
        opacity: Math.min(1, p * 1.4),
        transform: `scale(${0.8 + 0.2 * p})`,
        whiteSpace: 'nowrap',
      }}
    >
      {children}
    </div>
  );
};
