import { createHash } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { getGlobalTraceProvider, OpenAIProvider, Runner, withTrace } from "@openai/agents";
import pLimit from "p-limit";
import { parse } from "yaml";
import { analyzeThreagile, checkThreagile, readThreagile } from "./threagile.js";
import { canonicalizer, mean, score, summarize, type Gold, type Scores } from "./score.js";
import { applyReview, reviewFlows, reviewMethods } from "./flow-review.js";

type Case = {
  id: string;
  input: string;
  input_sha256: string;
  gold: string;
  gold_sha256: string;
  exclude_from_scoring?: Partial<Record<keyof Scores, string>>;
};
type Manifest = { cases: Case[] };
type Receipt = { identity: string; status: "ok" | "failed" | "rejected"; error: string | null; trace_id: string | null };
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

async function readJson(path: string): Promise<unknown> {
  try {
    return JSON.parse(await readFile(path, "utf8"));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return null;
    throw error;
  }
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
  const { values: options } = parseArgs({ options: {
    inputs: { type: "string", default: process.env.ARCHITECTURE_INPUT_DIR || join(root, "data", "inputs") },
    output: { type: "string", default: "architecture-results" },
    preflight: { type: "boolean" },
    "score-only": { type: "boolean" },
    concurrency: { type: "string", default: "4" },
  } });
  const concurrency = Number(options.concurrency);
  if (!Number.isSafeInteger(concurrency) || concurrency < 1) {
    throw new Error("--concurrency must be a positive integer.");
  }
  const inputRoot = resolve(options.inputs);
  const output = resolve(options.output);
  progress("preflight", 0, 1);
  const manifest = parse(await readFile(join(root, "data", "manifest.yaml"), "utf8")) as Manifest;
  if (manifest.cases.length !== 20 || new Set(manifest.cases.map(({ id }) => id)).size !== 20) {
    throw new Error("Expected the frozen set of 20 unique cases.");
  }
  const baseline = JSON.parse(await readFile(join(root, "data", "frozen-flow-review-control.json"), "utf8")) as Frozen;
  const selected = manifest.cases.filter(({ id }) => Object.hasOwn(baseline.cases, id));
  if (selected.length !== 3 || Object.keys(baseline.cases).length !== selected.length || baseline.model !== variantModel) {
    throw new Error("Expected the three eligible frozen Direct Structured drafts on the specified model.");
  }
  const cases = await Promise.all(selected.map(async (spec) => {
    const [gold, packet] = await Promise.all([
      verifiedJson<Gold>(join(root, "data", spec.gold), spec.gold_sha256),
      verifiedJson<{ document_id: string; spans: { text: string }[] }>(
        join(inputRoot, spec.input), spec.input_sha256,
      ),
    ]);
    if (packet.document_id !== spec.id || packet.spans.length === 0) {
      throw new Error(`Invalid input packet: ${spec.id}`);
    }
    const scorableGold = { ...gold };
    for (const [dimension, reason] of Object.entries(spec.exclude_from_scoring ?? {})) {
      if (!reason.trim()) throw new Error(`Missing exclusion reason: ${spec.id}/${dimension}`);
      scorableGold[dimension as keyof Scores] = null;
    }
    const { input_sha256, gold_sha256, yaml, ...receipt } = baseline.cases[spec.id];
    if (input_sha256 !== spec.input_sha256 || gold_sha256 !== spec.gold_sha256) {
      throw new Error(`Frozen Structured Outputs input or gold differs: ${spec.id}`);
    }
    if (!scorableGold.data_flows?.length) throw new Error(`Missing positive flow gold: ${spec.id}`);
    if (receipt.status !== "ok") throw new Error(`Frozen control did not produce a runnable YAML: ${spec.id}`);
    const frozen = readThreagile(yaml);
    const direct = score(frozen, scorableGold);
    const canonical = canonicalizer(scorableGold.aliases);
    const knownEndpoints = new Set(frozen.assets.map(({ name }) => canonical(name)));
    const eligible = direct.data_flows!.missed.filter((flow): flow is string[] =>
      Array.isArray(flow) && flow.slice(0, 2).every((endpoint) => knownEndpoints.has(endpoint)));
    if (!eligible.length) throw new Error(`No gold miss with both endpoints present: ${spec.id}`);
    const draftSource = { run: receipt.draft_run, commit: receipt.draft_commit };
    console.log(`${spec.id}: ${eligible.length} of ${direct.data_flows!.fn} missed gold flows have both endpoints in draft ${draftSource.run}.`);
    return {
      spec, gold: scorableGold, direct, eligible, draftSource, yaml,
      spans: packet.spans.map(({ text }) => text),
    };
  }));
  console.log(`REGREACT ODR adaptation on ${variantModel}: ${cases.map(({ spec }) => spec.id).join(", ")}`);
  console.log(`Frozen Direct Structured drafts from ${baseline.run} at ${baseline.commit}. One review call per case and arm.`);
  progress("preflight", 1, 1);
  if (options.preflight) return;

  if (!options["score-only"]) await checkThreagile();
  const configSha = digest(Buffer.concat(await Promise.all(
    ["flow-review.ts", "threagile.ts", "schema.ts", "run.ts", "score.ts",
      "vendor/threagile/schema.json", "package-lock.json"].map((file) => readFile(join(root, file))),
  )));
  const runner = options["score-only"] ? null : new Runner({
    modelProvider: new OpenAIProvider({ useResponses: false }),
    traceIncludeSensitiveData: false,
  });
  const limit = pLimit(concurrency);
  const total = cases.length * reviewMethods.length;
  let completed = 0;
  progress("extract", 0, total);
  const rows = await Promise.all(cases.map(async ({ spec, gold, direct, eligible, draftSource, spans, yaml }) => {
    const directory = join(output, "predictions", spec.id);
    await mkdir(directory, { recursive: true });
    await writeFile(join(directory, "direct_structured.yaml"), yaml, "utf8");
    const variants = await Promise.all(reviewMethods.map((method) => limit(async () => {
      const attempt = join(directory, method);
      const yamlPath = join(attempt, "threagile.yaml");
      const receiptPath = join(attempt, "receipt.json");
      const identity = digest(JSON.stringify([configSha, variantModel, spec.input_sha256, digest(yaml), method]));
      const cached = await readJson(receiptPath) as Receipt | null;
      let receipt = cached?.identity === identity ? cached : null;
      if (runner && receipt?.status !== "ok") {
        await mkdir(attempt, { recursive: true });
        let traceId: string | null = null;
        let phase: Receipt["status"] = "failed";
        try {
          await withTrace("Threagile flow review", async (trace) => {
            traceId = trace.traceId;
            const review = await reviewFlows(runner, variantModel, method, yaml, spans);
            const result = applyReview(yaml, spans, review);
            await save(join(attempt, "review.json"), { review, outcomes: result.outcomes });
            await writeFile(yamlPath, result.yaml, "utf8");
            if (result.yaml !== yaml) {
              phase = "rejected";
              await analyzeThreagile(yamlPath, attempt);
            }
          }, { metadata: { case: spec.id, method } });
          receipt = { identity, status: "ok", error: null, trace_id: traceId };
        } catch (error) {
          receipt = { identity, status: phase, error: error instanceof Error ? error.message : String(error), trace_id: traceId };
        }
        await save(receiptPath, receipt);
      }
      const revised = receipt?.status === "ok" ? await readFile(yamlPath, "utf8") : null;
      const scores = revised === null ? null : score(readThreagile(revised), gold);
      console.log(`${spec.id} ${method}: ${receipt?.status ?? "missing"}, YAML changed=${revised !== null && revised !== yaml}`, receipt?.error ?? "");
      progress("extract", ++completed, total);
      const missedKeys = new Set(scores?.data_flows?.missed.map((flow) => JSON.stringify(flow)));
      const recovered = scores === null ? null : eligible.filter((flow) => !missedKeys.has(JSON.stringify(flow)));
      return { method, receipt, scores, recovered, changed: revised !== null && revised !== yaml };
    })));
    return { case: spec.id, direct, eligible, draft_source: draftSource, variants };
  }));

  progress("score", 0, 1);
  const paired = rows.filter(({ variants }) => variants.every(({ scores }) => scores !== null));
  const metricsFor = (index: number) => summarize(paired.map((row) => row.variants[index].scores!));
  const direct = summarize(paired.map((row) => row.direct));
  const plain = metricsFor(0);
  const odr = metricsFor(1);
  const differences = paired.map((row) => {
    const plainF1 = row.variants[0].scores!.data_flows!.f1!;
    const odrF1 = row.variants[1].scores!.data_flows!.f1!;
    return { case: row.case, odr_minus_plain: odrF1 - plainF1,
      odr_minus_direct: odrF1 - row.direct.data_flows!.f1! };
  });
  const coverage = Object.fromEntries(reviewMethods.map((method) => {
    const attempts = rows.flatMap(({ variants }) => variants.filter((variant) => variant.method === method));
    return [method, {
      runnable: attempts.filter(({ receipt }) => receipt?.status === "ok").length,
      recovered_endpoint_eligible_flows: attempts.reduce((sum, attempt) => sum + (attempt.recovered?.length ?? 0), 0),
      changed: attempts.filter(({ changed }) => changed).length,
      rejected: attempts.filter(({ receipt }) => receipt?.status === "rejected").length,
      failed: attempts.filter(({ receipt }) => receipt?.status === "failed").length,
      missing: attempts.filter(({ receipt }) => receipt === null).length,
    }];
  }));
  const summary = {
    model: variantModel, temperature: 0, review_calls_per_arm_per_case: 1,
    case_ids: cases.map(({ spec }) => spec.id),
    baseline_run: baseline.run, baseline_commit: baseline.commit,
    eligible_missed_flows: rows.reduce((total, row) => total + row.eligible.length, 0),
    expected_cases: cases.length, paired_cases: paired.length, coverage,
    direct, plain_review: plain, odr_review: odr, differences,
    odr_minus_plain: mean(differences.map((row) => row.odr_minus_plain)),
    odr_minus_direct: mean(differences.map((row) => row.odr_minus_direct)),
  };
  await save(join(output, "scores.json"), rows);
  await save(join(output, "summary.json"), summary);
  const metrics: Record<string, number> = { flow_review_paired_cases: paired.length };
  if (paired.length === cases.length) {
    metrics.odr_minus_plain_yaml_flow_f1 = summary.odr_minus_plain!;
    metrics.odr_minus_direct_yaml_flow_f1 = summary.odr_minus_direct!;
    metrics.odr_review_yaml_flow_f1 = odr.data_flows.f1!;
    metrics.plain_review_yaml_flow_f1 = plain.data_flows.f1!;
    metrics.flow_review_direct_yaml_flow_f1 = direct.data_flows.f1!;
  }
  progress("score", 1, 1, metrics);
  console.log(JSON.stringify(summary));
  if (runner) await getGlobalTraceProvider().forceFlush();
}

await main();
