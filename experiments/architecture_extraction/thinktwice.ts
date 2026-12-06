import type { Architecture } from "./schema.js";
import { normalize } from "./score.js";

function directedEdges(map: Architecture): Set<string> {
  const names = new Map(map.assets.map(({ id, name }) => [id, normalize(name)]));
  return new Set(map.data_flows.map(({ source, target }) =>
    JSON.stringify([names.get(source), names.get(target)])));
}

function similarity(left: Set<string>, right: Set<string>): number {
  if (!left.size && !right.size) return 1;
  let overlap = 0;
  for (const edge of left) if (right.has(edge)) overlap++;
  return 2 * overlap / (left.size + right.size);
}

// ThinkTwice F1 Voting, with exact agreement on directed endpoint pairs in place of slot F1.
// Keep a whole valid YAML candidate; the first sample wins a tie.
export function vote(maps: Architecture[]) {
  if (maps.length < 2) throw new Error("F1 Voting requires at least two candidate maps.");
  const edges = maps.map(directedEdges);
  const agreement = edges.map((left, i) => edges.reduce((sum, right, j) =>
    i === j ? sum : sum + similarity(left, right), 0) / (edges.length - 1));
  const index = agreement.indexOf(Math.max(...agreement));
  return { index, agreement, unique_flow_sets: new Set(edges.map((set) => JSON.stringify([...set].sort()))).size };
}
