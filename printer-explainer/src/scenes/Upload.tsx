import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';
import {Backdrop} from '../components/Voxel';
import {Headline, Kicker, Note, SceneWrap, Sub} from '../components/Type';

/** 面板里那段「编码」的长字符串，只做视觉用 */
const B64 =
  'iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAAJcEhZcwAADsMAAA7DAcdvqGQAAAE';

const SHARDS = 42;

/** 01 · 上传：一大串编码，被切成 4 KB 一片，一片一片送进服务端 */
export const Upload: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();

  // 服务端已收片数：从第 40 帧开始，一直到 150 帧收完
  const got = Math.round(interpolate(frame, [44, 168], [0, SHARDS], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));

  // 切割线从左往右扫过编码框
  const cut = interpolate(frame, [10, 34], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const typing = Math.round(interpolate(frame, [2, 26], [0, B64.length], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <Backdrop gridOpacity={0.35} />

      <AbsoluteFill>
        <div style={{position: 'absolute', left: 130, top: 0, height: 1080, width: 640, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 24}}>
          <Kicker>01 · 上传</Kicker>
          <Headline size={64} lines={['一次送不完，', '那就切片送']} />
          <Sub delay={12}>
            面板一次装不下整张图，所以按 4 KB 切成小片，
            <br />
            一片一片发给服务端。
          </Sub>
          <Note delay={22}>每片都带同一个编号 —— 少一片，最后拼不回去。</Note>
        </div>
      </AbsoluteFill>

      {/* 面板：左边那块「编码」输入框 */}
      <div
        style={{
          position: 'absolute',
          left: 790,
          top: 250,
          width: 470,
          padding: '26px 26px 22px',
          background: 'linear-gradient(180deg, rgba(15,32,46,0.96), rgba(8,18,28,0.96))',
          border: `1px solid ${C.line}`,
          borderRadius: 6,
          boxShadow: '0 30px 80px rgba(0,0,0,0.55)',
          opacity: interpolate(frame, [0, 12], [0, 1], {extrapolateRight: 'clamp'}),
        }}
      >
        <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 18}}>
          <div style={{fontFamily: F.cjk, fontWeight: 700, fontSize: 26, color: C.ink}}>地图画打印机</div>
          <div style={{fontFamily: F.mono, fontSize: 17, color: C.dim}}>面板</div>
        </div>

        <div style={{fontFamily: F.cjk, fontSize: 20, color: C.muted, marginBottom: 8}}>编码</div>
        <div
          style={{
            position: 'relative',
            height: 150,
            background: '#050C14',
            border: `1px solid rgba(127,213,242,${0.18 + 0.12 * cut})`,
            borderRadius: 4,
            padding: '10px 12px',
            overflow: 'hidden',
          }}
        >
          <div style={{fontFamily: F.mono, fontSize: 15, lineHeight: '21px', color: C.accent, opacity: 0.85, wordBreak: 'break-all'}}>
            {B64.slice(0, typing)}
          </div>
          {/* 切割线 */}
          <div
            style={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: `${cut * 100}%`,
              width: 2,
              background: C.amber,
              boxShadow: `0 0 18px ${C.amber}`,
              opacity: cut > 0 && cut < 1 ? 1 : 0,
            }}
          />
        </div>

        <div style={{display: 'flex', justifyContent: 'space-between', marginTop: 18, fontFamily: F.mono, fontSize: 16, color: C.muted}}>
          <span>4 KB / 片</span>
          <span style={{color: C.accent}}>{SHARDS} 片</span>
        </div>
      </div>

      {/* 中间：飞过去的小片 */}
      <svg width={1920} height={1080} style={{position: 'absolute', inset: 0}}>
        {/* 传输路径 */}
        <path d="M 1262 660 C 1390 660, 1450 660, 1594 660" stroke={C.accent} strokeWidth={1} strokeDasharray="6 10" opacity={0.28} fill="none" />
        {Array.from({length: 16}).map((_, i) => {
          const t0 = 30 + i * 7;
          const p = interpolate(frame, [t0, t0 + 30], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
          if (p <= 0 || p >= 1) return null;
          const e = p * p * (3 - 2 * p);
          const x = 1262 + (1594 - 1262) * e;
          const y = 660 + Math.sin(e * Math.PI) * -26 + (i % 3) * 7 - 7;
          const o = Math.sin(p * Math.PI);
          return (
            <g key={i} opacity={o}>
              <rect x={x - 30} y={y - 16} width={64} height={32} rx={3} fill="rgba(9,26,38,0.95)" stroke={C.accent} strokeWidth={1.4} />
              <text x={x - 22} y={y + 5} fontFamily={F.mono} fontSize={15} fill={C.accent}>
                {String((i * 3) % 42).padStart(2, '0')}
              </text>
              <rect x={x + 4} y={y - 6} width={22} height={3} fill={C.accent} opacity={0.7} />
              <rect x={x + 4} y={y + 2} width={14} height={3} fill={C.accent} opacity={0.4} />
            </g>
          );
        })}
      </svg>

      {/* 右边：服务端一格一格被填满 */}
      <div style={{position: 'absolute', left: 1566, top: 292}}>
        <div style={{fontFamily: F.mono, fontSize: 17, letterSpacing: 2, color: C.muted, marginBottom: 16}}>服务端 · 按编号重组</div>
        <div style={{display: 'grid', gridTemplateColumns: 'repeat(6, 34px)', gap: 8}}>
          {Array.from({length: SHARDS}).map((_, i) => {
            const on = i < got;
            return (
              <div
                key={i}
                style={{
                  width: 34,
                  height: 22,
                  borderRadius: 2,
                  background: on ? 'rgba(127,213,242,0.85)' : 'rgba(127,213,242,0.06)',
                  border: `1px solid ${on ? C.accent : 'rgba(127,213,242,0.16)'}`,
                  boxShadow: on ? `0 0 12px rgba(127,213,242,0.35)` : 'none',
                }}
              />
            );
          })}
        </div>
        <div style={{marginTop: 104, fontFamily: F.mono, fontSize: 30, fontWeight: 700, color: C.accent}}>
          {String(got).padStart(2, '0')}
          <span style={{color: C.dim, fontSize: 20}}> / {SHARDS} 片</span>
        </div>
      </div>
    </SceneWrap>
  );
};
