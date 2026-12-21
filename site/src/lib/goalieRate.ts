// Goalie numbers are always this season's own (KJ, 2026-12-21: goaltending is streaky, and a blended save figure read
// as this season's). Under Blended, last season only steadies the RANKINGS (pips, markers, scale lanes), and only until
// he has RATE_ALONE starts this season; under This season everything is this season. Picked by predicting the rest of
// 2024-25 and 2025-26 from a goalie's first N starts (rank correlation, goals saved above expected and shots faced per
// 60): adding last season helped up to about 15 starts; from 20 on, this season alone did as well or better (goals
// saved above expected at 20 starts 0.34 this season alone vs 0.18 blended).
export const RATE_ALONE = 20;
type Two<T> = { blend: T; season: T };
type Starts = { starts: number };
/** The figures behind his rankings in this mode. */
export const rateOf = <T extends Starts>(g: Two<T>, mode: 'blend' | 'season'): T => (mode === 'season' || g.season.starts >= RATE_ALONE ? g.season : g.blend);
/** True when his rankings in this mode also count last season. */
export const leans = <T extends Starts>(g: Two<T>, mode: 'blend' | 'season') => mode === 'blend' && g.season.starts < RATE_ALONE;
