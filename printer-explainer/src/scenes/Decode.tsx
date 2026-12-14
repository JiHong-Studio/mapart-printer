import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';
import {Backdrop} from '../components/Voxel';
import {Headline, Kicker, Note, SceneWrap, Sub} from '../components/Type';

const HEX = [
  '89 50 4E 47 0D 0A 1A 0A 00 00 00 0D 49 48 44 52',
  '00 00 00 20 00 00 00 20 08 06 00 00 00 73 7A 7A',
  'F4 00 00 00 09 70 48 59 73 00 00 0B 13 00 00 0B',
  '13 01 00 9A 9C 18 00 00 00 07 74 49 4D 45 07 EA',
];

/** 02 · 解码：一堆字节 → 认格式 → 纯 Python 解回像素 */
export const Decode: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const ROWS: {t: string; d: string; d2?: string}[] = [
    {t: '字节', d: 'FileData · 带格式的文件头'},
    {t: '认格式', d: 'PNG：zlib 解压 + 行过滤', d2: 'JPEG：霍夫曼解码 + 按需缩放 IDCT'},
    {t: '出像素', d: '直接得到 32 × 32 的颜色表'},
  ];

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <Backdrop gridOpacity={0.35} />

      <AbsoluteFill>
        <div style={{position: 'absolute', left: 130, top: 0, height: 1080, width: 620, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 24}}>
          <Kicker>02 · 解码</Kicker>
          <Headline size={64} lines={['把字节，', '拆回像素']} />
          <Sub delay={12}>
            文件头先说清楚：多大、什么格式。
            <br />
            剩下的事，纯 Python 就能干。
          </Sub>
          <Note delay={22}>按需缩放 —— 只解到用得上的大小，不浪费算力。</Note>
        </div>
      </AbsoluteFill>

      <div style={{position: 'absolute', left: 830, top: 232, width: 700}}>
        {ROWS.map((r, i) => {
          const t0 = 14 + i * 26;
          const p = interpolate(frame, [t0, t0 + 18], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
          return (
            <div
              key={r.t}
              style={{
                opacity: p,
                transform: `translateY(${(1 - p) * 22}px)`,
                marginBottom: 30,
                padding: '26px 26px',
                background: 'linear-gradient(180deg, rgba(15,32,46,0.9), rgba(8,18,28,0.9))',
                border: `1px solid ${C.line}`,
                borderRadius: 6,
                display: 'flex',
                gap: 24,
                alignItems: 'flex-start',
              }}
            >
              <div style={{fontFamily: F.mono, fontSize: 16, color: C.accent, width: 78, letterSpacing: 1}}>{r.t}</div>
              <div style={{flex: 1}}>
                <div style={{fontFamily: F.cjk, fontSize: 25, color: C.ink, fontWeight: 500}}>{r.d}</div>
                {r.d2 ? <div style={{fontFamily: F.cjk, fontSize: 25, color: C.ink, fontWeight: 500, marginTop: 6}}>{r.d2}</div> : null}
                {i === 0 ? (
                  <div style={{marginTop: 14, fontFamily: F.mono, fontSize: 15, lineHeight: '26px', color: 'rgba(127,213,242,0.55)'}}>
                    {HEX.slice(0, Math.min(HEX.length, 1 + Math.floor(p * 4))).map((l, k) => (
                      <div key={k}>{l}</div>
                    ))}
                  </div>
                ) : null}
              </div>
            </div>
          );
        })}

        {/* 最后挑出来的 32×32 小图 */}
        <div
          style={{
            marginLeft: 78,
            display: 'flex',
            alignItems: 'center',
            gap: 24,
            opacity: interpolate(frame, [92, 112], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}),
          }}
        >
          <div style={{width: 84, height: 1, background: C.line}} />
          <div style={{fontFamily: F.mono, fontSize: 18, color: C.muted}}>解码完成 → 1,024 个颜色</div>
        </div>
      </div>
    </SceneWrap>
  );
};
