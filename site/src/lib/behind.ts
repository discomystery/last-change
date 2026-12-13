import type { GameParts } from './gdParts';
// What's behind each team's record, written by pipeline/export/behind.py. Read through a glob so a build without it
// still works: team pages and Standings then leave the section out.
const files = import.meta.glob('../../public/data/behind.json', { eager: true, import: 'default' }) as Record<string, any>;

export type Check = { kind: string; text: string };
export type Parts = { ev: number; st: number; fin: number; gk: number; en: number; gd: number };
export type BehindTeam = {
  gp: number; pts: number; pp: number; play: number; gap: number; parts: Parts;
  verdict?: 'ahead' | 'behind' | 'little_ahead' | 'little_behind' | 'level'; head?: string; why?: string[]; tags?: string[]; checks?: Check[];
  names?: { id: number; name: string }[];
  games?: GameParts[];
};
export type Behind = { season: number; min_games: number; gap: number; fit: { base: number; per_goal: number }; teams: Record<string, BehindTeam> };

export const behind = Object.values(files)[0] as Behind | undefined;
export const behindFor = (abbr: string) => { const t = behind?.teams?.[abbr]; return t && t.checks ? t : null; };
export { PARTS, pp3, signed } from './gdParts';
