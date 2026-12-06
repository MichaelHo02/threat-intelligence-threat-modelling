import { createHash } from "node:crypto";
import { mkdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { getGlobalTraceProvider, OpenAIProvider, Runner, withTrace } from "@openai/agents";
import pLimit from "p-limit";
import { parse } from "yaml";
import { extractAevs } from "./aevs.js";
import { extractMap, MissingEvidenceError, topologyFilename } from "./extraction.js";
import { topologySchema } from "./schema.js";
import { checkThreagile } from "./threagile.js";
import { dimensions, mean, score, summarize, type Gold, type Scores } from "./score.js";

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
const methods = ["direct", "aevs"] as const;
type Method = (typeof methods)[number];
type Row = {
  case: string;
  method: Method;
  cohort: string;
  status: "ok" | "failed" | "missing_evidence" | "missing";
  error: string | null;
  trace_id: string | null;
  scores: Scores | null;
  initial_candidate_recall: number | null;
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
  return Object.fromEntries(["all", "architecture", "sebs-flow"].map((cohort) => {
    const selected = rows.filter((row) => cohort === "all" || row.cohort === cohort);
    const paired = new Map<Method, Map<string, number>>();
    const methodReports = Object.fromEntries(methods.map((method) => {
      const attempts = selected.filter((row) => row.method === method);
      const valid = attempts.filter((row) => row.scores !== null);
      paired.set(method, new Map(valid.flatMap((row) => {
        const f1 = row.scores?.data_flows?.f1;
        return f1 == null ? [] : [[row.case, f1]];
      })));
      return [method, {
        expected: attempts.length,
        topology_scored: valid.length,
        runnable: attempts.filter((row) => row.status === "ok").length,
        failed: attempts.filter((row) => row.status === "failed").length,
        missing_evidence: attempts.filter((row) => row.status === "missing_evidence").length,
        missing: attempts.filter((row) => row.status === "missing").length,
        initial_candidate_recall: mean(attempts.flatMap(({ initial_candidate_recall }) =>
          initial_candidate_recall === null ? [] : [initial_candidate_recall])),
        metrics: summarize(valid.map((row) => row.scores!)),
      }];
    }));

    function compare(before: Method, after: Method) {
      const baseline = paired.get(before)!;
      const variant = paired.get(after)!;
      const matched = [...baseline.keys()].filter((id) => variant.has(id)).sort();
      return {
        f1_change: mean(matched.map((id) => variant.get(id)! - baseline.get(id)!)),
        paired_cases: matched.length,
      };
    }

    return [cohort, {
      methods: methodReports,
      topology_complete: selected.every((row) => row.scores !== null),
      paired_data_flow_f1_change: {
        "aevs-minus-direct": compare("direct", "aevs"),
      },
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
  const diagnosticIds = new Set(["sebs-mapreduce", "sebs-machine-learning", "sebs-video-analysis"]);
  const selected = [...manifest.cases.filter(({ cohort }) => cohort === "architecture").slice(0, 7),
    ...manifest.cases.filter(({ id }) => diagnosticIds.has(id))];
  if (selected.length !== 10) throw new Error("Expected ten paired diagnostic cases.");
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
    const exclusions = Object.entries(spec.exclude_from_scoring ?? {});
    const scorableGold = { ...gold };
    for (const [dimension, reason] of exclusions) {
      const key = dimensions.find((candidate) => candidate === dimension);
      if (!key || gold[key] === null || typeof reason !== "string" || !reason.trim()) {
        throw new Error(`Invalid scoring exclusion: ${spec.id}/${dimension}`);
      }
      scorableGold[key] = null;
    }
    return { spec, gold: scorableGold, exclusions, spans: packet.spans.map(({ text }) => text) };
  }));
  const scoring_exclusions = cases.flatMap(({ spec, exclusions }) =>
    exclusions.map(([dimension, reason]) => ({ case: spec.id, dimension, reason })),
  );
  console.log(`Verified ${cases.length} input/gold pairs.`);
  console.log(`Disabled ${scoring_exclusions.length} case/dimension annotations for scoring.`);
  console.log(`Paired Direct and AEVS on ${manifest.model}: ${cases.map(({ spec }) => spec.id).join(", ")}`);
  progress("preflight", 1, 1);
  if (options.preflight) return;

  if (!options["score-only"]) await checkThreagile();
  const configSha = digest(Buffer.concat(await Promise.all(
    ["aevs.ts", "extraction.ts", "schema.ts", "run.ts", "score.ts", "threagile.ts", "vendor/threagile/schema.json", "package-lock.json"].map((file) => readFile(join(root, file))),
  )));
  const runner = options["score-only"] ? null : new Runner({
    modelProvider: new OpenAIProvider({ useResponses: false }),
    traceIncludeSensitiveData: false,
  });
  const limit = pLimit(concurrency);
  const total = cases.length * methods.length;
  let completed = 0;
  console.log(`Concurrent case-method attempts: ${concurrency}`);
  progress("extract", 0, total);
  const rows = await Promise.all(cases.flatMap(({ spec, gold, spans }) => methods.map((method) =>
    limit(async (): Promise<Row> => {
      const outputPath = join(output, "predictions", spec.id, method, "threagile.yaml");
      const topologyPath = join(dirname(outputPath), topologyFilename);
      const receiptPath = join(output, "status", spec.id, `${method}.json`);
      const identity = digest(JSON.stringify([configSha, manifest.model, spec.input_sha256, method]));
      const receipt = await readJson(receiptPath) as {
        identity: string; status: Row["status"]; error: string | null; trace_id: string | null;
      } | null;
      const row: Row = {
        case: spec.id, method, cohort: spec.cohort, status: "missing",
        scores: null, initial_candidate_recall: null, error: null, trace_id: receipt?.identity === identity ? receipt.trace_id : null,
      };
      if (receipt?.identity === identity) {
        row.status = receipt.status;
        row.error = receipt.error;
      }
      if (runner && row.status !== "ok") {
        await mkdir(dirname(outputPath), { recursive: true });
        await rm(topologyPath, { force: true });
        const label = `${spec.id} ${method}`;
        try {
          await withTrace("Threagile architecture extraction", async (trace) => {
            row.trace_id = trace.traceId;
            console.log(`${label}: running agent, trace_id=${trace.traceId}`);
            const topology = method === "aevs"
              ? await extractAevs(runner, manifest.model, spans, label, topologyPath)
              : undefined;
            return extractMap(runner, manifest.model, method, spans, outputPath, label, topology);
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
      if (method === "aevs" && row.scores) {
        const evidence = await readJson(topologyPath.replace(/\.json$/, "-evidence.json")) as {
          initial_candidates?: import("./schema.js").Flow[];
        } | null;
        if (evidence?.initial_candidates) {
          const flows = evidence.initial_candidates;
          const names = new Set(flows.flatMap(({ source, target }) => [source, target]));
          row.initial_candidate_recall = score({
            assets: [...names].map((name) => ({ id: name, name })),
            data_flows: flows, trust_boundaries: [], memberships: [],
          }, gold).data_flows?.recall ?? null;
        }
      }
      console.log(`${spec.id} ${method}: Threagile=${row.status}, topology data-flow F1=${row.scores?.data_flows?.f1 ?? "n/a"}`, row.error ?? "");
      progress("extract", ++completed, total);
      return row;
    }),
  )));
  progress("score", 0, 1);
  const summary = report(rows);
  const reportWithExclusions = { ...summary, model: manifest.model, scoring_exclusions };
  await save(join(output, "scores.json"), rows);
  await save(join(output, "summary.json"), reportWithExclusions);
  const metrics: Record<string, number> = {};
  for (const method of methods) {
    const { runnable, expected, metrics: scores } = summary.all.methods[method];
    if (expected > 0) metrics[`${method}_runnable_rate`] = runnable / expected;
    const f1 = scores.data_flows.f1;
    if (summary.all.topology_complete && f1 !== null) metrics[`${method}_data_flow_f1`] = f1;
  }
  progress("score", 1, 1, metrics);
  console.log(JSON.stringify(reportWithExclusions));
  if (runner) await getGlobalTraceProvider().forceFlush();
}

await main();
