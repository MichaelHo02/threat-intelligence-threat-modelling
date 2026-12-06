import { createHash } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { getGlobalTraceProvider, OpenAIProvider, Runner, withTrace } from "@openai/agents";
import { parse } from "yaml";
import { readThreagile } from "./threagile.js";
import { canonicalizer, score, type Gold } from "./score.js";
import { discoverFlows } from "./flow-review.js";

type Case = {
  id: string;
  input: string;
  input_sha256: string;
  gold: string;
  gold_sha256: string;
};
type Manifest = { cases: Case[] };
type Frozen = {
  run: string; commit: string; model: string;
  cases: Record<string, { status: string; input_sha256: string; gold_sha256: string; yaml: string; draft_run: string; draft_commit: string }>;
};
const variantModel = "gpt-4.1-2025-04-14";
const root = import.meta.dirname;
const digest = (data: string | Buffer) => createHash("sha256").update(data).digest("hex");

async function verifiedJson<T>(path: string, expected: string): Promise<T> {
  const data = await readFile(path);
  if (digest(data) !== expected) throw new Error(`Input changed: ${path}`);
  return JSON.parse(data.toString("utf8")) as T;
}

async function save(path: string, value: unknown) {
  await mkdir(dirname(path), { recursive: true });
  await writeFile(`${path}.tmp`, JSON.stringify(value, null, 2) + "\n", "utf8");
  await rename(`${path}.tmp`, path);
}

function progress(phase: string, step: number, of: number, metrics?: Record<string, number>) {
  console.log("::orx:: " + JSON.stringify({ phase, step, of, m: metrics }));
}

async function main() {
  const inputRoot = resolve(process.env.ARCHITECTURE_INPUT_DIR || join(root, "data/inputs"));
  const output = resolve("architecture-results");
  const caseId = "busch-mediastore-2019";
  const targets = [["mediaaccess", "reencoder"], ["userdb", "userdbadapter"]];
  const key = (flow: string[]) => JSON.stringify(flow);
  progress("preflight", 0, 1);
  const manifest = parse(await readFile(join(root, "data/manifest.yaml"), "utf8")) as Manifest;
  const spec = manifest.cases.find(({ id }) => id === caseId)!;
  const baseline = JSON.parse(await readFile(join(root, "data/frozen-flow-review-control.json"), "utf8")) as Frozen;
  const frozen = baseline.cases[caseId];
  if (baseline.model !== variantModel || frozen.status !== "ok" || frozen.input_sha256 !== spec.input_sha256 ||
      frozen.gold_sha256 !== spec.gold_sha256) throw new Error("Incompatible frozen draft");
  const [gold, packet] = await Promise.all([
    verifiedJson<Gold>(join(root, "data", spec.gold), spec.gold_sha256),
    verifiedJson<{ document_id: string; spans: { text: string }[] }>(join(inputRoot, spec.input), spec.input_sha256),
  ]);
  if (packet.document_id !== caseId) throw new Error("Unexpected document");
  const spans = packet.spans.map(({ text }) => text);
  const draft = readThreagile(frozen.yaml);
  const canonical = canonicalizer(gold.aliases);
  const names = new Map(draft.assets.map(({ id, name }) => [id, canonical(name)]));
  const initial = score(draft, gold).data_flows!;
  const misses = new Set(initial.missed.map((flow) => JSON.stringify(flow)));
  if (!targets.every((flow) => misses.has(key(flow)) && flow.every((name) => [...names.values()].includes(name)))) {
    throw new Error("Expected two audited misses with both endpoints already present");
  }
  console.log(`MediaStore diagnostic using ${variantModel}; draft from ${frozen.draft_run} at ${frozen.draft_commit}`);
  const webhook = JSON.parse(await readFile(join(root, "data/webhook-direction-check.json"), "utf8")) as {
    id: string;
    assets: { id: string; name: string }[];
    sources: { text: string }[];
    targets: { source: string; target: string; span: number }[];
  };
  const pairKey = (source: string, target: string) => key([source, target]);
  const cases = [
    { id: caseId, scope: "development", spans, assets: draft.assets,
      targets: targets.map(([source, target]) => ({ source, target, span: null as number | null })),
      normalizeId: (id: string) => names.get(id)! },
    { id: webhook.id, scope: "new diagnostic", spans: webhook.sources.map(({ text }) => text), assets: webhook.assets,
      targets: webhook.targets, normalizeId: (id: string) => id },
  ];
  if (webhook.targets.length !== 2 || webhook.targets.some(({ source, target, span }) =>
    !webhook.assets.some(({ id }) => id === source) || !webhook.assets.some(({ id }) => id === target) ||
    !webhook.sources[span]?.text.trim())) throw new Error("Invalid webhook references");
  progress("preflight", 1, 1);
  if (process.argv.includes("--preflight")) return;
  const runner = new Runner({ modelProvider: new OpenAIProvider({ useResponses: false }), traceIncludeSensitiveData: false });
  const arms = ["original", "direction_check"] as const;
  const total = cases.length * arms.length;
  let completed = 0;
  progress("extract", 0, total);
  try {
    const results = await Promise.all(cases.flatMap((testCase) => arms.map(async (arm) => {
      return withTrace("Source-first direction comparison", async (trace) => {
        const { id, scope, spans, assets, targets, normalizeId } = testCase;
        const result = await discoverFlows(runner, variantModel, spans, assets, arm === "direction_check");
        const matched = targets.map((target) => ({
          ...target,
          matches: result.checked.filter((flow) =>
            pairKey(normalizeId(flow.source), normalizeId(flow.target)) === pairKey(target.source, target.target) &&
            (target.span === null || flow.span === target.span)),
        }));
        const row = { id, scope, arm, trace_id: trace.traceId, ...result, targets: matched,
          matched_targets: matched.filter(({ matches }) => matches.length).length };
        await save(join(output, id, `${arm}.json`), row);
        progress("extract", ++completed, total);
        return row;
      }, { metadata: { case: testCase.id, arm } });
    })));
    progress("score", 0, 1);
    const summary = results.map(({ id, scope, arm, matched_targets, targets }) => ({ id, scope, arm, matched_targets, targets }));
    await save(join(output, "summary.json"), { model: variantModel, summary });
    console.log(JSON.stringify({ model: variantModel, summary }));
    progress("score", 1, 1, Object.fromEntries(summary.map(({ id, arm, matched_targets }) =>
      [`${id === caseId ? "mediastore" : "webhook"}_${arm}_flow_matches`, matched_targets])));
  } finally {
    await getGlobalTraceProvider().forceFlush();
  }
}

await main();
