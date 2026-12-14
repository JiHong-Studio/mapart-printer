import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';
import {Headline, Kicker, Note, SceneWrap, Sub} from '../components/Type';

const N = 32;
const CELL = 19;

/** 04 · 落位：锚点在手边，朝向决定画怎么长出来 */
export const Place: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const appear = interpolate(frame, [6, 30], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const anchor = interpolate(frame, [26, 44], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const wall = interpolate(frame, [70, 96], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const pulse = 0.5 + 0.5 * Math.sin(frame / 9);

  const size = N * CELL;
  const gx = 1080;
  const gy = 210;

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <AbsoluteFill>
        <div style={{position: 'absolute', left: 130, top: 0, height: 1080, width: 600, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 24}}>
          <Kicker>04 · 落位</Kicker>
          <Headline size={64} lines={['站哪儿，', '画就从哪儿长']} />
          <Sub delay={12}>
            右键道具选出锚点，再选方向。
            <br />
            剩下的坐标，交给程序算。
          </Sub>
          <Note delay={22}>锚点就是画的正中心 —— 想让它贴在哪，人站哪。</Note>
        </div>
      </AbsoluteFill>

      <svg width={1920} height={1080} style={{position: 'absolute', inset: 0}}>
        <g opacity={appear}>
          {/* 地面 */}
          <rect x={gx} y={gy} width={size} height={size} fill="rgba(10,22,34,0.55)" stroke={C.line} />
          {Array.from({length: N / 4 + 1}).map((_, i) => (
            <g key={i}>
              <line x1={gx + i * CELL * 4} y1={gy} x2={gx + i * CELL * 4} y2={gy + size} stroke="rgba(127,213,242,0.10)" />
              <line x1={gx} y1={gy + i * CELL * 4} x2={gx + size} y2={gy + i * CELL * 4} stroke="rgba(127,213,242,0.10)" />
            </g>
          ))}

          {/* 画的占位：平铺时是一片，竖墙时是一条线 */}
          <rect
            x={gx}
            y={gy}
            width={size}
            height={size}
            fill={`rgba(127,213,242,${0.12 + 0.05 * (1 - wall)})`}
            stroke={C.accent}
            strokeWidth={1.6}
            opacity={0.92 - 0.22 * wall}
          />

          {/* 锚点：正中心 */}
          <g opacity={anchor}>
            <circle cx={gx + size / 2} cy={gy + size / 2} r={16 + pulse * 10} fill="none" stroke={C.amber} strokeWidth={1.4} opacity={0.5} />
            <circle cx={gx + size / 2} cy={gy + size / 2} r={7} fill={C.amber} />
            <line x1={gx + size / 2} y1={gy + size / 2} x2={gx + size / 2} y2={gy + size / 2 - 54} stroke={C.amber} strokeWidth={1.2} strokeDasharray="4 6" />
            <text x={gx + size / 2 + 18} y={gy + size / 2 - 46} fill={C.amber} fontFamily={F.mono} fontSize={19}>
              锚点
            </text>
          </g>

          {/* 朝向：一条从锚点指向正前方的箭头 */}
          <g opacity={appear}>
            <line
              x1={gx + size / 2}
              y1={gy + size / 2}
              x2={gx + size + 76}
              y2={gy + size / 2}
              stroke={C.accent}
              strokeWidth={1.6}
              strokeDasharray="8 8"
            />
            <circle cx={gx + size + 76} cy={gy + size / 2} r={17} fill="rgba(127,213,242,0.9)" />
            <path
              d={`M ${gx + size + 70} ${gy + size / 2} L ${gx + size + 83} ${gy + size / 2} M ${gx + size + 78} ${gy + size / 2 - 5} L ${gx + size + 84} ${gy + size / 2} L ${gx + size + 78} ${gy + size / 2 + 5}`}
              stroke="#04121C"
              strokeWidth={2}
              fill="none"
            />
            <text x={gx + size + 60} y={gy + size / 2 - 34} fill={C.accent} fontFamily={F.mono} fontSize={18}>
              朝向
            </text>
          </g>
        </g>
      </svg>

      <div
        style={{
          position: 'absolute',
          left: gx,
          top: gy + size + 44,
          display: 'flex',
          gap: 40,
          fontFamily: F.mono,
          fontSize: 18,
          color: C.muted,
          opacity: appear,
        }}
      >
        <span>
          平铺 <span style={{color: wall > 0.5 ? C.dim : C.accent}}>32 × 32</span>
        </span>
        <span>
          竖墙 <span style={{color: wall > 0.5 ? C.accent : C.dim}}>32 × 32</span>
        </span>
        <span style={{color: C.dim}}>朝向 → 决定 x / z 怎么排</span>
      </div>
    </SceneWrap>
  );
};
