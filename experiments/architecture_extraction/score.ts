import { caseFold } from "unicode-case-folding";
import type { Architecture } from "./schema.js";

export const dimensions = ["data_flows", "assets", "trust_boundaries", "memberships"] as const;
type Dimension = (typeof dimensions)[number];
type Gold = {
  aliases?: Record<string, string>;
  assets: string[] | null;
  data_flows: string[][] | null;
  trust_boundaries: string[][] | null;
  memberships: string[][] | null;
};
export type { Gold };

type Row = string | string[];
type Metrics = {
  tp: number;
  fp: number;
  fn: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  missed: Row[];
  extra: Row[];
};
export type Scores = Record<Dimension, Metrics | null>;

export function mean(values: number[]): number | null {
  return values.length ? values.reduce((total, value) => total + value, 0) / values.length : null;
}

export function normalize(value: string): string {
  return (caseFold(value.normalize("NFKC")).match(/[\p{L}\p{N}]+/gu) ?? []).join(" ");
}

// Compare by Unicode code point, as Python does for strings and tuple elements.
function compareText(left: string, right: string): number {
  const a = Array.from(left);
  const b = Array.from(right);
  for (let index = 0; index < Math.min(a.length, b.length); index++) {
    const order = a[index].codePointAt(0)! - b[index].codePointAt(0)!;
    if (order) return order;
  }
  return a.length - b.length;
}

function compareRows(left: Row, right: Row): number {
  if (typeof left === "string" && typeof right === "string") return compareText(left, right);
  const a = Array.isArray(left) ? left : [left];
  const b = Array.isArray(right) ? right : [right];
  for (let index = 0; index < Math.min(a.length, b.length); index++) {
    const order = compareText(a[index], b[index]);
    if (order) return order;
  }
  return a.length - b.length;
}

export function canonicalizer(aliasesByName: Gold["aliases"]) {
  const aliases = new Map(Object.entries(aliasesByName ?? {}).map(([alias, name]) => [normalize(alias), normalize(name)]));
  return (value: string) => {
    const name = normalize(value);
    return aliases.get(name) ?? name;
  };
}

export function score(map: Architecture, gold: Gold): Scores {
  const canonical = canonicalizer(gold.aliases);

  function convert(dimension: Dimension, rows: Row[]): Map<string, Row> {
    return new Map(rows.map((row) => {
      const normalized = typeof row === "string" ? canonical(row) : row.map(canonical);
      if (dimension === "trust_boundaries" && Array.isArray(normalized)) normalized.sort(compareText);
      return [JSON.stringify(normalized), normalized];
    }));
  }

  const names = new Map(map.assets.map(({ id, name }) => [id, name]));
  const payloadPairs = new Set((gold.data_flows ?? []).filter((row) => row.length === 3)
    .map((row) => JSON.stringify(row.slice(0, 2).map(canonical))));
  const prediction: Record<Dimension, Row[]> = {
    assets: [...names.values()],
    trust_boundaries: map.trust_boundaries.map(({ zones, name }) => zones.length ? zones : [name]),
    memberships: map.memberships.map(({ asset_id, zone }) => [names.get(asset_id)!, zone]),
    data_flows: map.data_flows.map(({ source, target, data }) => {
      const endpoints = [names.get(source)!, names.get(target)!];
      return payloadPairs.has(JSON.stringify(endpoints.map(canonical))) ? [...endpoints, data ?? ""] : endpoints;
    }),
  };

  function scoreDimension(dimension: Dimension): Metrics | null {
    const annotated = gold[dimension];
    if (annotated === null) return null;
    const expected = convert(dimension, annotated);
    const returned = convert(dimension, prediction[dimension]);
    const missed = [...expected.entries()].filter(([key]) => !returned.has(key)).map(([, value]) => value);
    const extra = [...returned.entries()].filter(([key]) => !expected.has(key)).map(([, value]) => value);
    const tp = expected.size - missed.length;
    return {
      tp, fp: extra.length, fn: missed.length,
      precision: returned.size ? tp / returned.size : (expected.size ? 0 : null),
      recall: expected.size ? tp / expected.size : null,
      f1: expected.size ? 2 * tp / (expected.size + returned.size) : null,
      missed: missed.sort(compareRows),
      extra: extra.sort(compareRows),
    };
  }

  return {
    data_flows: scoreDimension("data_flows"),
    assets: scoreDimension("assets"),
    trust_boundaries: scoreDimension("trust_boundaries"),
    memberships: scoreDimension("memberships"),
  };
}

export function summarize(rows: Scores[]) {
  return Object.fromEntries(dimensions.map((dimension) => {
    const annotated = rows.flatMap((row) => row[dimension] ?? []);
    const positive = annotated.filter(({ f1 }) => f1 !== null);
    const f1 = positive.flatMap((row) => row.f1 ?? []);
    const precision = positive.flatMap((row) => row.precision ?? []);
    const recall = positive.flatMap((row) => row.recall ?? []);
    return [dimension, {
      annotated_cases: annotated.length,
      positive_cases: positive.length,
      false_positives: annotated.reduce((total, row) => total + row.fp, 0),
      f1: mean(f1), f1_cases: f1.length,
      precision: mean(precision), precision_cases: precision.length,
      recall: mean(recall), recall_cases: recall.length,
    }];
  }));
}
