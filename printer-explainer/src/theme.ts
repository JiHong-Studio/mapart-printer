// 配色沿用工作室主视觉：深蓝底 + 青色强调，另加两组暖色给「图片 / 纸」，
// 让画面里「玩家的东西」和「服务器的工作」一眼分得开。
export const C = {
  bg: '#04090F',
  bg2: '#0A1622',
  ink: '#EAF8FF',
  muted: '#87A2B6',
  dim: '#5F7A90',
  accent: '#7FD5F2', // 青：数据 / 服务器
  accentSoft: '#CDEDFA',
  accentDeep: '#0D2836',
  cyan: '#38AAD0',
  amber: '#FFC24B', // 暖：图片 / 玩家的操作
  amberSoft: '#FFE3A8',
  rose: '#F08A7A',
  paper: '#F6EFE2', // 纸白，用来画「照片」
  line: 'rgba(127, 213, 242, 0.22)',
  warmLine: 'rgba(255, 194, 75, 0.26)',
};

export const F = {
  cjk: "'Noto Sans SC'",
  pixel: "'Silkscreen', 'Noto Sans SC'",
  mono: "'JetBrains Mono', 'Noto Sans SC', monospace",
};

// 方块调色板：顶面最亮、+x 面中间、+z 面最暗，模拟等距光照
export type Pal = {top: string; right: string; left: string};

export const PAL = {
  stone: {top: '#CFD7DC', right: '#9AA5AB', left: '#77838A'},
  gold: {top: '#FFE9A3', right: '#F3C544', left: '#C79519'},
  grass: {top: '#A6EE8C', right: '#6FD65A', left: '#49A93C'},
  ice: {top: '#D3F0FF', right: '#A6D6F2', left: '#74A8CE'},
  snow: {top: '#F4FBFF', right: '#DBEFFA', left: '#B7D6E7'},
  dark: {top: '#2E4038', right: '#22322B', left: '#182520'},
  ghost: {top: 'rgba(127,213,242,0.20)', right: 'rgba(127,213,242,0.14)', left: 'rgba(127,213,242,0.10)'},
  wire: {top: 'none', right: 'none', left: 'none'},
} as const;

export type PalKey = keyof typeof PAL;

export const PAL_WOOL: {name: string; hex: string}[] = [
  {name: 'white', hex: '#E9ECEC'},
  {name: 'orange', hex: '#F07613'},
  {name: 'magenta', hex: '#BD44B3'},
  {name: 'light_blue', hex: '#3AAFD9'},
  {name: 'yellow', hex: '#F8C627'},
  {name: 'lime', hex: '#70B919'},
  {name: 'pink', hex: '#ED8DAC'},
  {name: 'gray', hex: '#3E4447'},
  {name: 'light_gray', hex: '#8E8E86'},
  {name: 'cyan', hex: '#158991'},
  {name: 'purple', hex: '#792AAC'},
  {name: 'blue', hex: '#35399D'},
  {name: 'brown', hex: '#724728'},
  {name: 'green', hex: '#546D1B'},
  {name: 'red', hex: '#A12722'},
  {name: 'black', hex: '#141519'},
];
