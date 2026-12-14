import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';
import {Headline, Kicker, Note, SceneWrap, Sub} from '../components/Type';
import {ART_Q_HEX} from '../art';

const N = 32;
const CELL = 15;

/** 05 · 铺设：一帧只写一点点，进度在头顶慢慢爬 */
export const Pave: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const cols = interpolate(frame, [24, 150], [0, N], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const done = Math.round((cols / N) * N * N);
  const pct = Math.round((cols / N) * 100);
  const ms = interpolate(frame, [30, 60], [0, 6], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <AbsoluteFill>
        <div style={{position: 'absolute', left: 130, top: 0, height: 1080, width: 580, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 24}}>
          <Kicker>05 · 铺设</Kicker>
          <Headline size={64} lines={['一帧只铺一点点']} />
          <Sub delay={12}>
            每帧只花几毫秒写方块，
            <br />
            剩下的时间，还给你继续玩。
          </Sub>
          <Note delay={22}>滑条拖到哪儿，每帧就多干多少活 —— 快，但会卡。</Note>
        </div>
      </AbsoluteFill>

      {/* 正在长出来的画 */}
      <svg width={1920} height={1080} style={{position: 'absolute', inset: 0}}>
        <g transform="translate(1080 190)">
          <rect x={-1} y={-1} width={N * CELL + 2} height={N * CELL + 2} fill="rgba(10,22,34,0.6)" stroke={C.line} />
          {ART_Q_HEX.map((row, j) =>
            row.map((col, i) => {
              if (i >= cols) return null;
              const edge = i > cols - 1.4;
              return (
                <rect
                  key={`${i}-${j}`}
                  x={i * CELL}
                  y={j * CELL}
                  width={CELL - 1}
                  height={CELL - 1}
                  fill={col}
                  opacity={edge ? 0.55 + 0.45 * (1 - (cols - i)) : 1}
                />
              );
            }),
          )}
          {/* 正在写的那一列 */}
          {cols > 0 && cols < N ? (
            <line x1={cols * CELL} y1={0} x2={cols * CELL} y2={N * CELL} stroke={C.amber} strokeWidth={2} opacity={0.9} />
          ) : null}
        </g>
      </svg>

      {/* 进度：动作栏一条 + 百分比 */}
      <div style={{position: 'absolute', left: 1080, top: 700, width: N * CELL}}>
        <div style={{display: 'flex', justifyContent: 'space-between', fontFamily: F.mono, fontSize: 16, color: C.muted, marginBottom: 10}}>
          <span>已铺 {done.toLocaleString('en-US')} / 1,024</span>
          <span style={{color: C.accent}}>{pct}%</span>
        </div>
        <div style={{height: 6, background: 'rgba(127,213,242,0.12)', borderRadius: 3, overflow: 'hidden'}}>
          <div style={{width: `${(cols / N) * 100}%`, height: '100%', background: C.accent, boxShadow: `0 0 16px ${C.accent}`}} />
        </div>

        {/* 动作栏里的那行字 */}
        <div
          style={{
            marginTop: 26,
            padding: '12px 18px',
            background: 'rgba(4,9,15,0.72)',
            border: `1px solid ${C.line}`,
            borderRadius: 4,
            fontFamily: F.cjk,
            fontSize: 19,
            color: C.accentSoft,
            opacity: 0.9,
          }}
        >
          正在铺设 32 × 32 …… {pct}%
        </div>
      </div>

      {/* 帧预算条 */}
      <div style={{position: 'absolute', left: 130, top: 880, width: 600}}>
        <div style={{display: 'flex', justifyContent: 'space-between', fontFamily: F.mono, fontSize: 16, color: C.muted, marginBottom: 10}}>
          <span>一帧 50 ms</span>
          <span style={{color: C.amber}}>铺设 {ms.toFixed(1)} ms</span>
        </div>
        <div style={{position: 'relative', height: 10, background: 'rgba(127,213,242,0.10)', borderRadius: 5}}>
          <div style={{position: 'absolute', left: 0, top: 0, bottom: 0, width: `${(ms / 50) * 100}%`, minWidth: 3, background: C.amber, borderRadius: 5}} />
          <div style={{position: 'absolute', left: '80%', top: -5, bottom: -5, width: 1.5, background: C.rose, opacity: 0.8}} />
        </div>
        <div style={{marginTop: 12, fontFamily: F.cjk, fontSize: 17, color: C.muted}}>剩下的时间，留给游戏本身</div>
      </div>
    </SceneWrap>
  );
};
