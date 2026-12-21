// Hockey's usual abbreviations, as the site uses them beside numbers (KJ, 2026-12-21: wherever the site shows numbers
// rather than sentences, abbreviate). Each one is spelled out here once; the Methods page lists them all, and every
// abbreviated figure also carries its full sentence as a tooltip. Prose keeps the full words.
export const ABBR: [string, string][] = [
  ['xG', 'Expected goals: what the chances were worth, from how often shots like them go in'],
  ['xGF', 'Expected goals for: the chances his or their team created'],
  ['xGA', 'Expected goals against: the chances the other team created'],
  ['ixG', 'Individual expected goals: the chances from a player’s own shots'],
  ['GAx', 'Goals above expected: goals scored compared with what the chances were worth'],
  ['GSAx', 'Goals saved above expected: goals a goalie kept out compared with an average goalie facing the same shots'],
  ['SV%', 'Save percentage: the share of shots on goal a goalie stops'],
  ['SAT', 'Shot attempts: shots on goal, misses and blocked shots together'],
  ['A1', 'First assists: the last pass before a goal'],
  ['HIT', 'Hits'],
  ['BLK', 'Blocked shots'],
  ['TK', 'Takeaways'],
  ['FO%', 'Faceoff percentage: the share of faceoffs won'],
  ['OZ', 'Offensive zone'],
  ['PP / PK', 'Power play / penalty kill'],
  ['WAR', 'Wins above replacement: how many wins a player adds over a fill-in'],
  ['/60', 'Per 60 minutes of ice time: a full game’s worth, so players with different ice time compare fairly'],
];
