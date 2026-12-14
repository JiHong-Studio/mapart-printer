import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F, PAL_WOOL} from '../theme';
import {Backdrop} from '../components/Voxel';
import {SceneWrap} from '../components/Type';
import {PixelIcon, Wordmark} from '../components/Wordmark';

/** 片头：字标 + 一个问题。整片要回答的就是这一句。 */
export const Title: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const line = interpolate(frame, [22, 46], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const q = interpolate(frame, [40, 62], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const strip = PAL_WOOL.slice(0, 12);

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <Backdrop gridOpacity={0.6} />
      <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', flexDirection: 'column'}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 16, marginBottom: 26, opacity: q}}>
          <PixelIcon size={34} gap={1.2} />
          <div style={{fontFamily: F.cjk, fontSize: 24, letterSpacing: 12, color: C.accent, fontWeight: 500}}>网易版《我的世界》· 地图画生成器</div>
        </div>

        <Wordmark size={158} delay={4} />

        <div style={{height: 2, width: 620 * line, background: `linear-gradient(90deg, transparent, ${C.accent}, transparent)`, margin: '30px 0 30px'}} />

        <div
          style={{
            fontFamily: F.cjk,
            fontWeight: 900,
            fontSize: 62,
            color: C.ink,
            letterSpacing: 2,
            opacity: q,
            transform: `translateY(${(1 - q) * 18}px)`,
          }}
        >
          一张图片，怎么变成一面墙？
        </div>

        <div
          style={{
            display: 'flex',
            gap: 10,
            marginTop: 44,
            opacity: interpolate(frame, [56, 76], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}),
          }}
        >
          {strip.map((w, i) => (
            <div
              key={i}
              style={{
                width: 26,
                height: 26,
                background: w.hex,
                transform: `scale(${0.7 + 0.3 * Math.sin(frame / 9 + i * 0.7) ** 2})`,
                opacity: 0.9,
              }}
            />
          ))}
        </div>

        <div style={{marginTop: 30, fontFamily: F.mono, fontSize: 22, color: C.muted, letterSpacing: 6, opacity: q}}>
          原 理 解 释
        </div>
      </AbsoluteFill>
    </SceneWrap>
  );
};
