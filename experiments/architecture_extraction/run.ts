import { createHash } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { getGlobalTraceProvider, OpenAIProvider, Runner, withTrace } from "@openai/agents";
import { parse } from "yaml";
import { analyzeThreagile, checkThreagile, readThreagile } from "./threagile.js";
import { canonicalizer, score, type Gold } from "./score.js";
import { applyReview, discoverFlows, reviewFlows } from "./flow-review.js";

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
  progress("preflight", 1, 1);
  if (process.argv.includes("--preflight")) return;

  await checkThreagile();
  await mkdir(output, { recursive: true });
  await writeFile(join(output, "draft.yaml"), frozen.yaml, "utf8");
  const runner = new Runner({ modelProvider: new OpenAIProvider({ useResponses: false }), traceIncludeSensitiveData: false });
  let traceId: string | null = null;
  try {
    await withTrace("Independent source-first MediaStore diagnostic", async (trace) => {
      traceId = trace.traceId;
      progress("extract", 0, 2);
      const discovery = await discoverFlows(runner, variantModel, spans, draft.assets);
      await save(join(output, "discovery.json"), discovery);
      progress("extract", 1, 2);
      const observed = new Set(discovery.checked.map(({ source, target }) => key([names.get(source)!, names.get(target)!])));
      const review = await reviewFlows(runner, variantModel, "odr_review", frozen.yaml, spans, discovery.checked);
      const applied = applyReview(frozen.yaml, spans, review);
      await save(join(output, "review.json"), { review, outcomes: applied.outcomes });
      const yamlPath = join(output, "threagile.yaml");
      await writeFile(yamlPath, applied.yaml, "utf8");
      let validationError: string | null = null;
      try {
        await analyzeThreagile(yamlPath, output);
      } catch (error) {
        validationError = error instanceof Error ? error.message : String(error);
      }
      progress("extract", 2, 2);
      progress("score", 0, 1);
      const final = validationError === null ? score(readThreagile(applied.yaml), gold).data_flows! : null;
      const finalMisses = new Set(final?.missed.map((flow) => JSON.stringify(flow)));
      const targetResults = targets.map((flow) => ({
        flow, discovered_with_matching_quote: observed.has(key(flow)),
        present_in_runnable_yaml: final === null ? null : !finalMisses.has(key(flow)),
      }));
      const summary = { case: caseId, model: variantModel, trace_id: traceId, baseline_run: frozen.draft_run,
        baseline_commit: frozen.draft_commit, quote_check: "verbatim only", target_results: targetResults,
        initial, final, validation_error: validationError };
      await save(join(output, "summary.json"), summary);
      console.log(JSON.stringify(summary));
      progress("score", 1, 1, {
        independent_targets_discovered: targetResults.filter((row) => row.discovered_with_matching_quote).length,
        ...(final && { independent_targets_in_runnable_yaml: targetResults.filter((row) => row.present_in_runnable_yaml).length }),
      });
    });
  } finally {
    await getGlobalTraceProvider().forceFlush();
  }
}

await main();
