import React from 'react';
import {AbsoluteFill, Audio, Sequence, interpolate, staticFile} from 'remotion';
import {C} from './theme';
import {Title} from './scenes/Open';
import {Hook} from './scenes/Hook';
import {Upload} from './scenes/Upload';
import {Decode} from './scenes/Decode';
import {Quantize} from './scenes/Quantize';
import {Place} from './scenes/Place';
import {Pave} from './scenes/Pave';
import {Close} from './scenes/Close';

export const TOTAL = 2490;

export const Promo: React.FC = () => {
  return (
    <AbsoluteFill style={{background: C.bg}}>
      <Audio
        src={staticFile('audio/bed.wav')}
        volume={(f) =>
          interpolate(f, [0, 40, 2320, 2489], [0, 0.85, 0.85, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})
        }
      />
      <Sequence from={0} durationInFrames={162}>
        <Title duration={162} />
      </Sequence>
      <Sequence from={150} durationInFrames={282}>
        <Hook duration={282} />
      </Sequence>
      <Sequence from={420} durationInFrames={342}>
        <Upload duration={342} />
      </Sequence>
      <Sequence from={750} durationInFrames={342}>
        <Decode duration={342} />
      </Sequence>
      <Sequence from={1080} durationInFrames={342}>
        <Quantize duration={342} />
      </Sequence>
      <Sequence from={1410} durationInFrames={302}>
        <Place duration={302} />
      </Sequence>
      <Sequence from={1700} durationInFrames={372}>
        <Pave duration={372} />
      </Sequence>
      <Sequence from={2070} durationInFrames={420}>
        <Close duration={420} />
      </Sequence>
    </AbsoluteFill>
  );
};
