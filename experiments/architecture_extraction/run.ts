import { gunzipSync } from "node:zlib";
import { createHash } from "node:crypto";
import { mkdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { getGlobalTraceProvider, OpenAIProvider, Runner, withTrace } from "@openai/agents";
import pLimit from "p-limit";
import { parse } from "yaml";
import { MissingEvidenceError, topologyFilename } from "./extraction.js";
import { checkThreagile, readThreagile } from "./threagile.js";
import { topologySchema } from "./schema.js";
import { mean, score, summarize, type Gold, type Scores } from "./score.js";

import { methods, runVariant, type Method } from "./variants.js";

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
const variantModel = "gpt-4.1-2025-04-14";
type Row = {
  case: string;
  repeat: number;
  control_run: string;
  method: Method;
  cohort: string;
  status: "ok" | "failed" | "missing_evidence" | "missing";
  error: string | null;
  trace_id: string | null;
  scores: Scores | null;
  yaml_scores: Scores | null;
  uniform_sample_f1?: number;
  direct: Scores;
  direct_structured: Scores;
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

function report(rows: Row[]) {
  return Object.fromEntries(methods.map((method) => {
    const attempts = rows.filter((row) => row.method === method);
    const paired = attempts.filter((row) => row.yaml_scores !== null);
    return [method, {
      expected: attempts.length,
      runnable: paired.length,
      failed: attempts.filter(({ status }) => status === "failed").length,
      missing_evidence: attempts.filter(({ status }) => status === "missing_evidence").length,
      missing: attempts.filter(({ status }) => status === "missing").length,
      topology: summarize(attempts.flatMap(({ scores }) => scores ? [scores] : [])),
      final_yaml: summarize(paired.map(({ yaml_scores }) => yaml_scores!)),
      paired_direct_yaml: summarize(paired.map(({ direct }) => direct)),
      paired_structured_yaml: summarize(paired.map(({ direct_structured }) => direct_structured)),
      thinktwice_delta_vs_uniform: method === "thinktwice" ? mean(paired.flatMap((row) =>
        row.uniform_sample_f1 === undefined ? [] : [row.yaml_scores!.data_flows!.f1! - row.uniform_sample_f1])) : undefined,
      f1_delta_vs_direct: mean(paired.map((row) => row.yaml_scores!.data_flows!.f1! - row.direct.data_flows!.f1!)),
      f1_delta_vs_structured: mean(paired.map((row) => row.yaml_scores!.data_flows!.f1! - row.direct_structured.data_flows!.f1!)),
    }];
  }));
}

async function main() {
  const { values: options } = parseArgs({ options: {
    inputs: { type: "string", default: process.env.ARCHITECTURE_INPUT_DIR || join(root, "data", "inputs") },
    output: { type: "string", default: "architecture-results" },
    preflight: { type: "boolean" },
    "score-only": { type: "boolean" },
    concurrency: { type: "string", default: "6" },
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
  type Control = { input_sha256: string; gold_sha256: string; direct: { yaml: string }; direct_structured: { yaml: string } };
  const controlFile = await readFile(join(root, "data/frozen-replicate-controls.json.gz"));
  const controlBundle = JSON.parse(gunzipSync(controlFile).toString("utf8")) as {
    model: string; runs: { id: string; commit: string; cases: Record<string, Control> }[];
  };
  if (controlBundle.model !== variantModel || controlBundle.runs.length !== 3 ||
      new Set(controlBundle.runs.map(({ id }) => id)).size !== 3) {
    throw new Error("Expected three fresh compatible control runs");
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
    const controls = controlBundle.runs.map((run) => {
      const c = run.cases[spec.id];
      if (c?.input_sha256 !== spec.input_sha256 || c.gold_sha256 !== spec.gold_sha256) {
        throw new Error(`Incompatible control ${run.id} for ${spec.id}`);
      }
      const direct = score(readThreagile(c.direct.yaml), scorableGold);
      const direct_structured = score(readThreagile(c.direct_structured.yaml), scorableGold);
      if (direct.data_flows?.f1 == null || direct_structured.data_flows?.f1 == null) throw new Error(`Missing flow gold for ${spec.id}`);
      return { id: run.id, draft: c.direct_structured.yaml, direct, direct_structured };
    });
    return { spec, gold: scorableGold, controls, spans: packet.spans.map(({ text }) => text) };
  }));
  console.log(`Three repeats of ${methods.length} variant arms on ${cases.length} inputs using ${variantModel}. Control snapshots ${controlBundle.runs.map(({ id }) => id).join(", ")}.`);
  progress("preflight", 1, 1);
  if (options.preflight) return;

  if (!options["score-only"]) await checkThreagile();
  const configSha = digest(Buffer.concat(await Promise.all(
    ["variants.ts", "aevs.ts", "edc.ts", "thinktwice.ts", "decompose.ts", "flow-review.ts", "extraction.ts", "structured-threagile.ts", "threagile.ts", "schema.ts", "run.ts", "score.ts", "vendor/threagile/schema.json", "package-lock.json"].map((file) => readFile(join(root, file))),
  )));
  const runner = options["score-only"] ? null : new Runner({
    modelProvider: new OpenAIProvider({ useResponses: false }),
    traceIncludeSensitiveData: false,
  });
  const limit = pLimit(concurrency);
  const total = cases.length * methods.length * controlBundle.runs.length;
  let completed = 0;
  console.log(`Concurrent case-method attempts: ${concurrency}`);
  progress("extract", 0, total);
  const rows = await Promise.all(controlBundle.runs.flatMap((_, repeat) => cases.flatMap(({ spec, gold, spans, controls }) => methods.map((method) =>
    limit(async (): Promise<Row> => {
      const control = controls[repeat];
      const topologyPath = join(output, `repeat-${repeat + 1}`, "predictions", spec.id, method, topologyFilename);
      const receiptPath = join(dirname(topologyPath), "receipt.json");
      const identity = digest(JSON.stringify([configSha, variantModel, spec.input_sha256, method, control.id, digest(control.draft)]));
      const receipt = await readJson(receiptPath) as {
        identity: string; status: Row["status"]; error: string | null; trace_id: string | null;
      } | null;
      const row: Row = {
        case: spec.id, method, cohort: spec.cohort, repeat: repeat + 1, control_run: control.id, status: "missing",
        direct: control.direct, direct_structured: control.direct_structured,
        scores: null, yaml_scores: null, error: null, trace_id: receipt?.identity === identity ? receipt.trace_id : null,
      };
      if (receipt?.identity === identity) {
        row.status = receipt.status;
        row.error = receipt.error;
      }
      if (runner && row.status !== "ok") {
        await mkdir(dirname(topologyPath), { recursive: true });
        await rm(topologyPath, { force: true });
        const label = `repeat ${repeat + 1} ${spec.id} ${method}`;
        try {
          await withTrace("Threagile architecture extraction", async (trace) => {
            row.trace_id = trace.traceId;
            console.log(`${label}: running agent, trace_id=${trace.traceId}`);
            await runVariant(runner, variantModel, method, spans, control.draft, dirname(topologyPath), label);
          }, { metadata: { case: spec.id, method, repeat: String(repeat + 1) } });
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
        if (method === "thinktwice") {
          const draws = await Promise.all([1, 2, 3].map(async (sample) => {
            const candidate = await readFile(join(dirname(topologyPath), `sample-${sample}`, "threagile.yaml"), "utf8");
            return score(readThreagile(candidate), gold).data_flows!.f1!;
          }));
          row.uniform_sample_f1 = mean(draws)!;
        }
      }
      console.log(`${spec.id} ${method}: status=${row.status}, topology data-flow F1=${row.scores?.data_flows?.f1 ?? "n/a"}`, row.error ?? "");
      progress("extract", ++completed, total);
      return row;
    }),
  ))));
  progress("score", 0, 1);
  const summary = {
    model: variantModel, expected_attempts: total, source_controls: controlBundle.runs.map(({ id, commit }) => ({ id, commit })),
    repeats: controlBundle.runs.map((_, repeat) => report(rows.filter((row) => row.repeat === repeat + 1))),
    aggregate: report(rows),
  };
  await save(join(output, "scores.json"), rows);
  await save(join(output, "summary.json"), summary);
  const metrics: Record<string, number> = {};
  for (const method of methods) {
    const result = summary.aggregate[method];
    metrics[`${method}_replicated_runnable_rate`] = result.runnable / result.expected;
    if (result.runnable === result.expected && result.f1_delta_vs_structured !== null) {
      metrics[`${method}_replicated_flow_delta`] = result.f1_delta_vs_structured;
    }
  }
  progress("score", 1, 1, metrics);
  console.log(JSON.stringify({ ...summary, repeats: undefined }));
  if (runner) await getGlobalTraceProvider().forceFlush();
}

await main();
