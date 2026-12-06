import { createHash } from "node:crypto";
import { mkdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { getGlobalTraceProvider, OpenAIProvider, Runner, withTrace } from "@openai/agents";
import pLimit from "p-limit";
import { parse } from "yaml";
import { extractMap, MissingEvidenceError, topologyFilename } from "./extraction.js";
import { checkThreagile, readThreagile } from "./threagile.js";
import { topologySchema } from "./schema.js";
import { mean, score, summarize, type Gold, type Scores } from "./score.js";

type Case = {
  id: string;
  cohort: string;
  input: string;
  input_sha256: string;
  gold: string;
  gold_sha256: string;
  exclude_from_scoring?: Partial<Record<keyof Scores, string>>;
};
type Manifest = { model: string; cases: Case[] };
const methods = ["direct", "direct_structured"] as const;
const variantModel = "gpt-4.1-2025-04-14";
type Method = (typeof methods)[number];
type Row = {
  case: string;
  method: Method;
  cohort: string;
  status: "ok" | "failed" | "missing_evidence" | "missing";
  error: string | null;
  trace_id: string | null;
  scores: Scores | null;
  yaml_scores: Scores | null;
};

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

function report(rows: Row[], diagnosticIds: Set<string>) {
  return Object.fromEntries(["all", "new_cases", "diagnostic_cases", "architecture", "sebs-flow"].map((cohort) => {
    const selected = rows.filter((row) => cohort === "all" || row.cohort === cohort ||
      (cohort === "new_cases" && !diagnosticIds.has(row.case)) ||
      (cohort === "diagnostic_cases" && diagnosticIds.has(row.case)));
    const methodReports = Object.fromEntries(methods.map((method) => {
      const attempts = selected.filter((row) => row.method === method);
      const valid = attempts.filter((row) => row.scores !== null);
      return [method, {
        expected: attempts.length,
        runnable: attempts.filter(({ status }) => status === "ok").length,
        topology_scored: valid.length,
        failed: attempts.filter((row) => row.status === "failed").length,
        missing_evidence: attempts.filter((row) => row.status === "missing_evidence").length,
        missing: attempts.filter((row) => row.status === "missing").length,
        metrics: summarize(valid.map((row) => row.scores!)),
        yaml_metrics: summarize(attempts.flatMap(({ yaml_scores }) => yaml_scores ? [yaml_scores] : [])),
      }];
    }));

    function compare(key: "scores" | "yaml_scores") {
      const direct = new Map(selected.filter(({ method }) => method === "direct")
        .map((row) => [row.case, row[key]?.data_flows?.f1]));
      const changes = selected.flatMap((row) => {
        const baseline = direct.get(row.case);
        const variant = row[key]?.data_flows?.f1;
        return row.method === "direct_structured" && baseline != null && variant != null
          ? [variant - baseline] : [];
      });
      return { f1_change: mean(changes), paired_cases: changes.length };
    }

    return [cohort, {
      methods: methodReports,
      topology_complete: selected.every((row) => row.scores !== null),
      paired_data_flow_f1_change: { "structured-minus-direct": compare("scores") },
      paired_yaml_data_flow_f1_change: compare("yaml_scores"),
    }];
  }));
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
  type Frozen = {
    run: string; commit: string; model: string;
    cases: Record<string, Pick<Row, "status" | "error" | "trace_id"> & {
      input_sha256: string; gold_sha256: string; topology: unknown; yaml: string;
    }>;
  };
  async function loadFrozen(filename: string): Promise<Frozen> {
    return JSON.parse(await readFile(join(root, "data", filename), "utf8"));
  }
  const [baseline, structured] = await Promise.all([
    loadFrozen("frozen-structured-control.json"), loadFrozen("frozen-structured-four.json"),
  ]);
  const diagnosticIds = new Set(Object.keys(baseline.cases));
  if (diagnosticIds.size !== 4 || Object.keys(structured.cases).length !== 4 ||
      baseline.model !== variantModel || structured.model !== variantModel ||
      manifest.cases.filter(({ id }) => diagnosticIds.has(id) && Object.hasOwn(structured.cases, id)).length !== 4) {
    throw new Error("Expected four matching frozen pairs on the current model.");
  }
  const cases = await Promise.all(manifest.cases.map(async (spec) => {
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
    const frozen = diagnosticIds.has(spec.id) ? methods.map((method): Row => {
      const source = method === "direct" ? baseline : structured;
      const { input_sha256, gold_sha256, topology, yaml, ...receipt } = source.cases[spec.id];
      if (input_sha256 !== spec.input_sha256 || gold_sha256 !== spec.gold_sha256) {
        throw new Error(`Frozen ${method} input or gold differs: ${spec.id}`);
      }
      return { ...receipt, case: spec.id, cohort: spec.cohort, method,
        scores: score(topologySchema.parse(topology), scorableGold),
        yaml_scores: score(readThreagile(yaml), scorableGold) };
    }) : [];
    return { spec, gold: scorableGold, frozen, spans: packet.spans.map(({ text }) => text) };
  }));
  const newCases = cases.filter(({ frozen }) => !frozen.length);
  console.log(`Verified ${cases.length} input/gold pairs; reusing four paired outputs from ${baseline.run} and ${structured.run}.`);
  console.log(`Structured Outputs versus Direct on ${variantModel}: ${newCases.length} live pairs.`);
  progress("preflight", 1, 1);
  if (options.preflight) return;

  if (!options["score-only"]) await checkThreagile();
  const configSha = digest(Buffer.concat(await Promise.all(
    ["extraction.ts", "structured-threagile.ts", "threagile.ts", "schema.ts", "run.ts", "score.ts", "vendor/threagile/schema.json", "package-lock.json"].map((file) => readFile(join(root, file))),
  )));
  const runner = options["score-only"] ? null : new Runner({
    modelProvider: new OpenAIProvider({ useResponses: false }),
    traceIncludeSensitiveData: false,
  });
  const limit = pLimit(concurrency);
  const total = newCases.length * methods.length;
  let completed = 0;
  console.log(`Concurrent case-method attempts: ${concurrency}`);
  progress("extract", 0, total);
  const newRows = await Promise.all(newCases.flatMap(({ spec, gold, spans }) => methods.map((method) =>
    limit(async (): Promise<Row> => {
      const topologyPath = join(output, "predictions", spec.id, method, topologyFilename);
      const receiptPath = join(output, "status", spec.id, `${method}.json`);
      const identity = digest(JSON.stringify([configSha, variantModel, spec.input_sha256, method]));
      const receipt = await readJson(receiptPath) as {
        identity: string; status: Row["status"]; error: string | null; trace_id: string | null;
      } | null;
      const row: Row = {
        case: spec.id, method, cohort: spec.cohort, status: "missing",
        scores: null, yaml_scores: null, error: null, trace_id: receipt?.identity === identity ? receipt.trace_id : null,
      };
      if (receipt?.identity === identity) {
        row.status = receipt.status;
        row.error = receipt.error;
      }
      if (runner && row.status !== "ok") {
        await mkdir(dirname(topologyPath), { recursive: true });
        await rm(topologyPath, { force: true });
        const label = `${spec.id} ${method}`;
        try {
          await withTrace("Threagile architecture extraction", async (trace) => {
            row.trace_id = trace.traceId;
            console.log(`${label}: running agent, trace_id=${trace.traceId}`);
            await extractMap(runner, variantModel, "direct", spans, join(dirname(topologyPath), "threagile.yaml"), label, undefined, method === "direct_structured");
          }, { metadata: { case: spec.id, method } });
          row.status = "ok";
          row.error = null;
        } catch (error) {
          row.status = error instanceof MissingEvidenceError ? "missing_evidence" : "failed";
          row.error = error instanceof Error ? error.message : String(error);
        }
        await save(receiptPath, { identity, status: row.status, error: row.error, trace_id: row.trace_id });
      }
      if (row.status !== "missing") {
        const topology = await readJson(topologyPath);
        if (topology !== null) row.scores = score(topologySchema.parse(topology), gold);
      }
      if (row.status === "ok") {
        const yaml = await readFile(join(dirname(topologyPath), "threagile.yaml"), "utf8");
        row.yaml_scores = score(readThreagile(yaml), gold);
      }
      console.log(`${spec.id} ${method}: status=${row.status}, topology data-flow F1=${row.scores?.data_flows?.f1 ?? "n/a"}`, row.error ?? "");
      progress("extract", ++completed, total);
      return row;
    }),
  )));
  const rows = [...cases.flatMap(({ frozen }) => frozen), ...newRows];
  progress("score", 0, 1);
  const summary = report(rows, diagnosticIds);
  const reportWithExclusions = { ...summary, model: variantModel, baseline_model: baseline.model, baseline_run: baseline.run, baseline_commit: baseline.commit, structured_source_run: structured.run, structured_source_commit: structured.commit };
  await save(join(output, "scores.json"), rows);
  await save(join(output, "summary.json"), reportWithExclusions);
  const metrics: Record<string, number> = {};
  for (const method of methods) {
    const { expected, runnable, metrics: scores, yaml_metrics } = summary.all.methods[method];
    if (expected) metrics[`${method}_runnable_rate`] = runnable / expected;
    if (runnable === expected && yaml_metrics.data_flows.f1 !== null) {
      metrics[`${method}_yaml_flow_f1`] = yaml_metrics.data_flows.f1;
    }
    const f1 = scores.data_flows.f1;
    if (summary.all.topology_complete && f1 !== null) metrics[`${method}_data_flow_f1`] = f1;
  }
  const pairedYaml = summary.new_cases.paired_yaml_data_flow_f1_change;
  if (pairedYaml.f1_change !== null) metrics.paired_new_yaml_flow_f1_change = pairedYaml.f1_change;
  metrics.paired_new_yaml_cases = pairedYaml.paired_cases;
  progress("score", 1, 1, metrics);
  console.log(JSON.stringify(reportWithExclusions));
  if (runner) await getGlobalTraceProvider().forceFlush();
}

await main();
