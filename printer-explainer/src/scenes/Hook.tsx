import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';
import {Backdrop, GroundPlane} from '../components/Voxel';
import {Chip, Headline, Kicker, SceneWrap, Sub} from '../components/Type';
import {PhotoFrame, Wall3D} from '../components/Art';
import {ART_Q_HEX} from '../art';

const N = 32;

/** 开场的问题：照片 → 墙。整支片子就是把这一下拆开讲。 */
export const Hook: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const cell = 17;
  const cardX = 1345 - (N * cell) / 2;
  const cardY = 545 - (N * cell) / 2;
  const s = 15;
  const ox = 1150;
  const oy = 629;

  // 照片先亮着，再「飞」成墙；整体还有一个很慢的推镜
  const mix = interpolate(frame, [40, 128], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const push = 1 + interpolate(frame, [0, duration], [0, 0.05]);

  const counter = Math.round(interpolate(frame, [96, 140], [0, N * N], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));

  return (
    <SceneWrap duration={duration} fadeOut={12}>
      <Backdrop gridOpacity={0.45} />
      <AbsoluteFill>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            transform: `scale(${push})`,
            transformOrigin: '62% 52%',
          }}
        >
          <svg width={1920} height={1080} style={{position: 'absolute', inset: 0}}>
            <GroundPlane n={N + 4} s={s} ox={ox - 2 * s * 0.866} oy={oy + 2 * s * 0.5} opacity={0.05} />
            {/* 照片外面的纸框：墙一立起来就淡掉 */}
            <PhotoFrame
              x={cardX}
              y={cardY}
              w={N * cell}
              h={N * cell}
              label="sunset.png  32 × 32"
              opacity={interpolate(frame, [86, 110], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}
            />
          </svg>
          <Wall3D
            grid={ART_Q_HEX}
            size={N * cell}
            rotateY={-30 * (1 - mix)}
            rotateX={4 * (1 - mix)}
            cellGap={1.5}
            style={{left: cardX, top: cardY + 12 * (1 - mix)}}
          />
        </div>
      </AbsoluteFill>

      <AbsoluteFill>
        <div
          style={{
            position: 'absolute',
            left: 130,
            top: 0,
            height: 1080,
            width: 780,
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'center',
            gap: 28,
          }}
        >
          <Kicker>00 · 起点</Kicker>
          <Headline size={68} lines={['你选的，是一张图']} />
          <Headline size={68} weight={900} delay={8} lines={[<>它要变成 1,024 块方块</>]} />
          <Sub delay={14}>每一格像素对应一块羊毛，颜色不对就换一块 —— 就这么简单。</Sub>
          <div style={{display: 'flex', gap: 14, marginTop: 6}}>
            <Chip delay={26}>传</Chip>
            <Chip delay={30}>解</Chip>
            <Chip delay={34}>算</Chip>
            <Chip delay={38}>铺</Chip>
          </div>
        </div>
      </AbsoluteFill>

      <div
        style={{
          position: 'absolute',
          left: 1180,
          top: 196,
          fontFamily: F.mono,
          fontWeight: 700,
          fontSize: 30,
          color: C.accent,
          opacity: interpolate(frame, [100, 120], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}),
        }}
      >
        {counter.toLocaleString('en-US')} 块
      </div>
    </SceneWrap>
  );
};
