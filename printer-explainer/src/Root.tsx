import {Composition} from 'remotion';
import {Promo, TOTAL} from './Promo';
import './fonts';

export const RemotionRoot: React.FC = () => {
  return <Composition id="Printer-Explain" component={Promo} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />;
};
