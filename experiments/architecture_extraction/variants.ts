import { Runner } from "@openai/agents";
import { copyFile, mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { extractAevs } from "./aevs.js";
import { decomposeArchitecture } from "./decompose.js";
import { extractEdc } from "./edc.js";
import { extractMap, topologyFilename } from "./extraction.js";
import { applyReview, discoverFlows, reviewFlows } from "./flow-review.js";
import { analyzeThreagile, readThreagile } from "./threagile.js";
import { vote } from "./thinktwice.js";
import type { Architecture } from "./schema.js";

export const methods = [
  "aevs_online", "aevs_stride", "aevs_anchored", "edc", "decomposed", "thinktwice",
  "plain_review", "odr_review", "source_first", "direction_check", "relation_matching",
] as const;
export type Method = (typeof methods)[number];

export async function runVariant(
  runner: Runner, model: string, method: Method, spans: string[], draftYaml: string, directory: string, label: string,
) {
  const yamlPath = join(directory, "threagile.yaml");
  const topologyPath = join(directory, topologyFilename);
  const save = (file: string, value: unknown) => writeFile(join(directory, file), JSON.stringify(value, null, 2) + "\n");
  switch (method) {
    case "aevs_online":
    case "aevs_stride":
      return extractMap(runner, model, method === "aevs_online" ? "aevs" : method, spans, yamlPath, label);
    case "aevs_anchored": {
      const topology = await extractAevs(runner, model, spans, label, topologyPath);
      return extractMap(runner, model, "aevs", spans, yamlPath, label, topology);
    }
    case "edc": {
      const { topology, evidence } = await extractEdc(runner, model, spans);
      await save(topologyFilename, topology);
      await save("edc-evidence.json", evidence);
      return extractMap(runner, model, "aevs", spans, yamlPath, label, topology, true);
    }
    case "decomposed": {
      const facts = await decomposeArchitecture(runner, model, spans);
      await save("decomposition.json", facts);
      return extractMap(runner, model, "direct", spans, yamlPath, label, undefined, true, facts.grounded);
    }
    case "thinktwice": {
      const candidates: { yaml: string; topology: string; map: Architecture }[] = [];
      const failures: { sample: number; error: string }[] = [];
      for (let sample = 1; sample <= 3; sample++) {
        const sampleDir = join(directory, `sample-${sample}`);
        const yaml = join(sampleDir, "threagile.yaml");
        const topology = join(sampleDir, topologyFilename);
        try {
          await mkdir(sampleDir, { recursive: true });
          const map = await extractMap(runner, model, "direct", spans, yaml, `${label} sample ${sample}`,
            undefined, true, undefined, 0.7);
          candidates.push({ yaml, topology, map });
        } catch (error) {
          failures.push({ sample, error: error instanceof Error ? error.message : String(error) });
        }
      }
      if (failures.length) {
        await save("selection.json", { runnable: candidates.length, failures });
        throw new Error(`ThinkTwice complete pool unavailable (${candidates.length}/3 runnable)`);
      }
      const selection = vote(candidates.map(({ map }) => map));
      await save("selection.json", selection);
      await copyFile(candidates[selection.index].yaml, yamlPath);
      await copyFile(candidates[selection.index].topology, topologyPath);
      return candidates[selection.index].map;
    }
    default: {
      const draft = readThreagile(draftYaml);
      let candidates;
      if (method === "source_first" || method === "direction_check") {
        const found = await discoverFlows(runner, model, spans, draft.assets, method === "direction_check");
        await save("discovery.json", found);
        candidates = found.checked;
      } else if (method === "relation_matching") {
        const requests = await discoverFlows(runner, model, spans, draft.assets, "requests");
        await save("requests.json", requests);
        const returns = await discoverFlows(runner, model, spans, draft.assets, "returns");
        await save("returns.json", returns);
        candidates = [...requests.checked, ...returns.checked];
      }
      const review = await reviewFlows(runner, model, method === "plain_review" ? "plain_review" : "odr_review",
        draftYaml, spans, candidates);
      const revised = applyReview(draftYaml, spans, review);
      await save("review.json", { review, outcomes: revised.outcomes });
      const map = readThreagile(revised.yaml);
      await save(topologyFilename, map);
      await writeFile(yamlPath, revised.yaml);
      if (revised.yaml !== draftYaml) await analyzeThreagile(yamlPath, directory);
      return map;
    }
  }
}
