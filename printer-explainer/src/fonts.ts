import {loadFont} from '@remotion/fonts';
import {staticFile} from 'remotion';

// 字体全部本地化放在 public/fonts，渲染时离线可用。
// loadFont 内部会调用 delayRender，字体没就绪不会截图。
const load = (family: string, file: string, weight: string) =>
  loadFont({family, url: staticFile(`fonts/${file}`), weight});

load('Noto Sans SC', 'NotoSansSC-400.ttf', '400');
load('Noto Sans SC', 'NotoSansSC-700.ttf', '700');
load('Noto Sans SC', 'NotoSansSC-900.ttf', '900');
load('Silkscreen', 'Silkscreen-400.ttf', '400');
load('Silkscreen', 'Silkscreen-700.ttf', '700');
load('JetBrains Mono', 'JetBrainsMono-400.ttf', '400');
load('JetBrains Mono', 'JetBrainsMono-700.ttf', '700');
