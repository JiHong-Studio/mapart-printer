import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F, PAL_WOOL} from '../theme';
import {Backdrop} from '../components/Voxel';
import {Headline, Kicker, Note, SceneWrap, Sub} from '../components/Type';
import {ART_Q} from '../art';

/** 挑一个「正在被决定」的格子：取图片里太阳左边那块橙色天空 */
const PICK = {x: 17, y: 8};

/** 02 · 配色：一格一个平均色，然后去 16 个羊毛里找最像的 */
export const Quantize: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const idx = ART_Q[PICK.y][PICK.x];

  // 一格格扫过去，像在「逐格决定」
  const scan = interpolate(frame, [16, 74], [0, 16], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const hit = interpolate(frame, [52, 66], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <Backdrop gridOpacity={0.35} />

      <AbsoluteFill>
        <div style={{position: 'absolute', left: 130, top: 0, height: 1080, width: 600, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 24}}>
          <Kicker>03 · 配色</Kicker>
          <Headline size={64} lines={['只有 16 种羊毛，', '挑最像的那块']} />
          <Sub delay={12}>
            一格取一个平均色，再去 16 种羊毛里
            <br />
            找颜色最接近的一块。
          </Sub>
          <Note delay={22}>这不是「滤镜」，是取舍 —— 渐变到了方块世界，只剩 16 级台阶。</Note>
        </div>
      </AbsoluteFill>

      {/* 左：正在被决定的那一格 */}
      <div style={{position: 'absolute', left: 830, top: 300}}>
        <div style={{fontFamily: F.mono, fontSize: 16, color: C.dim, letterSpacing: 2, marginBottom: 16}}>这一格的平均色</div>
        <div
          style={{
            width: 176,
            height: 176,
            borderRadius: 4,
            background: 'linear-gradient(150deg, #FFC247 0%, #F28A3C 55%, #C2425E 100%)',
            border: `1px solid ${C.line}`,
            boxShadow: '0 24px 60px rgba(0,0,0,0.5)',
          }}
        />
        <div style={{marginTop: 18, fontFamily: F.mono, fontSize: 17, color: C.muted}}>≈ #E8913F</div>
      </div>

      {/* 中：连线 */}
      <svg width={1920} height={1080} style={{position: 'absolute', inset: 0}}>
        <path
          d="M 1018 388 C 1090 388, 1120 420, 1188 470"
          stroke={C.accent}
          strokeWidth={1.6}
          strokeDasharray="7 9"
          fill="none"
          opacity={hit * 0.9}
        />
      </svg>

      {/* 右：16 色板，选中的那块亮起来 */}
      <div style={{position: 'absolute', left: 1190, top: 236}}>
        <div style={{fontFamily: F.mono, fontSize: 16, color: C.dim, letterSpacing: 2, marginBottom: 18}}>羊毛 · 16 色</div>
        <div style={{display: 'grid', gridTemplateColumns: 'repeat(4, 118px)', gap: 14}}>
          {PAL_WOOL.map((w, i) => {
            const on = i === idx && hit > 0.4;
            return (
              <div
                key={w.name}
                style={{
                  width: 118,
                  height: 92,
                  borderRadius: 3,
                  background: w.hex,
                  border: `2px solid ${on ? C.ink : 'rgba(0,0,0,0.35)'}`,
                  boxShadow: on ? `0 0 0 3px ${C.accent}, 0 0 40px rgba(127,213,242,0.5)` : 'none',
                  transform: `scale(${on ? 1.06 : 1})`,
                  display: 'flex',
                  alignItems: 'flex-end',
                  padding: 8,
                  boxSizing: 'border-box',
                }}
              >
                <span style={{fontFamily: F.mono, fontSize: 13, color: 'rgba(6,12,18,0.75)'}}>{w.name}</span>
              </div>
            );
          })}
        </div>
        <div style={{marginTop: 24, fontFamily: F.cjk, fontSize: 22, color: C.ink, opacity: hit}}>
          最接近的是 <span style={{color: C.accent, fontFamily: F.mono}}>{PAL_WOOL[idx].name}</span>
        </div>
      </div>

      {/* 底部：一排格子一个个被决定 */}
      <div style={{position: 'absolute', left: 830, top: 836, display: 'flex', gap: 6}}>
        {Array.from({length: 16}).map((_, i) => {
          const on = scan > i;
          const c = PAL_WOOL[ART_Q[PICK.y][Math.max(0, Math.min(31, PICK.x - 8 + i))]].hex;
          return (
            <div
              key={i}
              style={{
                width: 46,
                height: 46,
                background: on ? c : 'rgba(127,213,242,0.05)',
                border: `1px solid ${on ? 'rgba(0,0,0,0.3)' : 'rgba(127,213,242,0.18)'}`,
                borderRadius: 2,
              }}
            />
          );
        })}
      </div>
      <div style={{position: 'absolute', left: 830, top: 806, fontFamily: F.mono, fontSize: 16, color: C.dim}}>
        每一格都这么办 —— 一共 1,024 次
      </div>
    </SceneWrap>
  );
};
