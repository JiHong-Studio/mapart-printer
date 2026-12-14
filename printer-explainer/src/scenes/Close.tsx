import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {C, F} from '../theme';
import {Backdrop} from '../components/Voxel';
import {SceneWrap} from '../components/Type';
import {Wordmark, Watermark} from '../components/Wordmark';
import {Wall3D} from '../components/Art';
import {ART_Q_HEX} from '../art';

/** 结尾：把话收回去 —— 一张图，一面墙 */
export const Close: React.FC<{duration: number}> = ({duration}) => {
  const frame = useCurrentFrame();
  const enter = interpolate(frame, [0, 26], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const line = interpolate(frame, [40, 70], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const drift = interpolate(frame, [0, duration], [0, -26]);

  return (
    <SceneWrap duration={duration} fadeOut={16}>
      <Backdrop gridOpacity={0.4} />
      <AbsoluteFill>
        <Wall3D
          grid={ART_Q_HEX}
          size={430}
          rotateY={-32}
          rotateX={5}
          cellGap={1.4}
          opacity={0.9 * enter}
          style={{left: 1240, top: 250 + drift}}
        />
      </AbsoluteFill>

      <AbsoluteFill style={{alignItems: 'flex-start', justifyContent: 'center', flexDirection: 'column', paddingLeft: 200, gap: 30}}>
        <div style={{opacity: enter, transform: `translateY(${(1 - enter) * 24}px)`}}>
          <Wordmark size={148} />
        </div>
        <div style={{fontFamily: F.cjk, fontSize: 48, fontWeight: 900, color: C.ink, letterSpacing: 2, opacity: line}}>
          一张图，一面墙
        </div>
        <div style={{width: 520, height: 1, background: C.line, opacity: line}} />
        <div style={{fontFamily: F.cjk, fontSize: 23, color: C.muted, opacity: line, lineHeight: 1.9}}>
          右键道具 → 打开面板 → 贴上编码 → 选点 → 等它铺完
        </div>
      </AbsoluteFill>

      <Watermark />
    </SceneWrap>
  );
};
