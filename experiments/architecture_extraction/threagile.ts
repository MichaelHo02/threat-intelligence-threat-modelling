import { execFile } from "node:child_process";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";
import { Ajv } from "ajv";
import addFormats from "ajv-formats";
import { parse } from "yaml";
import { referenceErrors, type Architecture, type Flow } from "./schema.js";

type ThreagileModel = {
  threagile_version: string;
  technical_assets: Record<string, {
    id: string;
    communication_links: Record<string, {
      target: string;
      data_assets_sent: string[] | null;
      data_assets_received: string[] | null;
    }> | null;
  }>;
  data_assets: Record<string, { id: string }>;
  trust_boundaries?: Record<string, { technical_assets_inside: string[] | null }> | null;
};

const official = JSON.parse(await readFile(new URL("./vendor/threagile/schema.json", import.meta.url), "utf8"));
const { $schema: _dialect, id: _legacyId, ...schema } = official;
const validator = new Ajv({ allErrors: true, strict: false });
addFormats.default(validator);
const validate = validator.compile<ThreagileModel>(schema);
const execute = promisify(execFile);
const version = "1.0.0";
const binary = () => process.env.THREAGILE_BIN || "threagile";

type SchemaField = { type?: string | string[]; enum?: string[] };
function requiredFields(section: { required: string[]; properties: Record<string, SchemaField> }) {
  return section.required.map((name) => {
    const field = section.properties[name];
    return `${name}: ${field.enum?.join(" | ") ?? field.type}`;
  }).join("\n");
}

const asset = schema.properties.technical_assets.additionalProperties;
export const requiredModelFields = [
  ["Model", schema],
  ["Technical asset", asset],
  ["Communication link", asset.properties.communication_links.additionalProperties],
  ["Data asset", schema.properties.data_assets.additionalProperties],
  ["Trust boundary", schema.properties.trust_boundaries.additionalProperties],
].map(([label, section]) => `${label}:\n${requiredFields(section)}`).join("\n\n");

export const modelInstructions = `Threagile model version ${version}. Submit a single self-contained YAML document.
Technical asset and data asset names are YAML keys. Their id fields are the
references used by links and memberships. Nest communication_links under the
source technical asset and set target to the receiver ID. Associate named
payloads using data_assets_sent or data_assets_received. Leave both arrays
empty if the transfer is explicit but its payload is unnamed. Use native
trust_boundaries objects with technical_assets_inside for explicit regions.
The author field is an object with a name. Use name: "unknown" if the author is unknown.
Use only supported values. Use unknown-technology and unknown-protocol where
applicable. If a required security property cannot be established from the
source and the schema has no unknown value, call report_missing_evidence
instead of inventing a control or claiming that one is absent. Fix missing keys
and invalid enum spellings using this list, then submit again.

Required fields and permitted values from the official schema:
${requiredModelFields}`;

export async function checkThreagile() {
  const { stdout } = await execute(binary(), ["-version"]);
  if (!stdout.includes(`Version: ${version} `)) {
    throw new Error(`The benchmark requires Threagile model version ${version} (release v0.9.1).`);
  }
}

export async function analyzeThreagile(modelPath: string, outputDir: string) {
  const args = [
    "-model", modelPath, "-output", outputDir,
    "-raa-plugin", process.env.THREAGILE_RAA_PLUGIN || "raa.so",
    "-generate-data-asset-diagram=false", "-generate-data-flow-diagram=false",
    "-generate-report-pdf=false", "-generate-risks-excel=false",
    "-generate-tags-excel=false", "-generate-risks-json=false",
    "-generate-stats-json=false", "-generate-technical-assets-json=true",
  ];
  try {
    await execute(binary(), args, { timeout: 30_000 });
    JSON.parse(await readFile(join(outputDir, "technical-assets.json"), "utf8"));
  } catch (error) {
    const failure = error as Error & { stderr?: string; stdout?: string; code?: string };
    if (failure.code === "ENOENT" || failure.code === "EACCES") throw failure;
    throw new Error((failure.stderr?.trim() || failure.stdout?.trim() || failure.message).slice(-4000));
  }
}

export function readThreagile(yaml: string): Architecture {
  const model: unknown = parse(yaml);
  if (!validate(model)) {
    const errors = validate.errors?.map(({ instancePath, message, params }) =>
      `${instancePath || "/"}: ${message} ${JSON.stringify(params)}`).join("\n");
    throw new Error(errors || "Invalid Threagile model.");
  }
  if (model.threagile_version !== version) throw new Error(`Expected threagile_version: ${version}.`);
  const payloadNames = new Map(Object.entries(model.data_assets).map(([name, asset]) => [asset.id, name]));
  const data_flows: Flow[] = [];
  function addFlow(source: string, target: string, payloads: string[]) {
    for (const id of payloads) {
      const data = payloadNames.get(id);
      if (data === undefined) throw new Error(`Unknown data asset ID: ${id}.`);
      data_flows.push({ source, target, data });
    }
  }
  for (const asset of Object.values(model.technical_assets)) {
    for (const link of Object.values(asset.communication_links ?? {})) {
      const sent = link.data_assets_sent ?? [];
      const received = link.data_assets_received ?? [];
      addFlow(asset.id, link.target, sent);
      addFlow(link.target, asset.id, received);
      if (!sent.length && !received.length) {
        data_flows.push({ source: asset.id, target: link.target, data: null });
      }
    }
  }
  const boundaries = Object.entries(model.trust_boundaries ?? {});
  const architecture = {
    assets: Object.entries(model.technical_assets).map(([name, asset]) => ({ id: asset.id, name })),
    data_flows,
    trust_boundaries: boundaries.map(([name]) => ({ name, zones: [] })),
    memberships: boundaries.flatMap(([zone, boundary]) =>
      (boundary.technical_assets_inside ?? []).map((asset_id) => ({ asset_id, zone }))),
  };
  const errors = referenceErrors(architecture);
  if (errors.length) throw new Error(errors.join("\n"));
  return architecture;
}

export function schemaForAgent() {
  return JSON.stringify(schema);
}
