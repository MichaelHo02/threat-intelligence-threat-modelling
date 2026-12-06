import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { Runner, Usage, type Model, type ModelResponse } from "@openai/agents";
import { stringify } from "yaml";
import { extractMap, MissingEvidenceError, topologyFilename } from "./extraction.js";

const flow = { source: "a", target: "b", data: null };
const map = {
  assets: [{ id: "a", name: "A" }, { id: "b", name: "B" }],
  data_flows: [flow],
  trust_boundaries: [],
  memberships: [],
};

// Synthetic fixture with explicit technical settings for CLI integration tests.
const asset = {
  description: "",
  type: "process",
  usage: "business",
  used_as_client_by_human: false,
  out_of_scope: false,
  size: "component",
  technology: "unknown-technology",
  internet: false,
  machine: "virtual",
  encryption: "none",
  owner: "Example team",
  confidentiality: "internal",
  integrity: "operational",
  availability: "operational",
  multi_tenant: false,
  redundant: false,
  custom_developed_parts: true,
  data_assets_processed: [],
  data_assets_stored: [],
  data_formats_accepted: [],
  communication_links: {},
};
const fixture = {
  threagile_version: "1.0.0",
  title: "Synthetic transfer fixture",
  author: { name: "Benchmark test" },
  business_criticality: "operational",
  tags_available: [],
  shared_runtimes: {},
  data_assets: {},
  technical_assets: {
    A: {
      ...asset, id: "a", communication_links: {
        "Send to B": {
          target: "b", description: "", protocol: "unknown-protocol",
          authentication: "none", authorization: "none", vpn: false,
          ip_filtered: false, readonly: false, usage: "business",
          data_assets_sent: [], data_assets_received: [],
        },
      },
    },
    B: { ...asset, id: "b" },
  },
};
const submission = { yaml: stringify(fixture) };

function call(name: string, args: unknown, callId: string): ModelResponse["output"] {
  return [{ type: "function_call", name, arguments: JSON.stringify(args), callId }];
}

function scriptedModel(...steps: ((input: string, tools: string[]) => ModelResponse["output"])[]): Model {
  return {
    async getResponse(request) {
      assert.equal(request.modelSettings.toolChoice, "required");
      const next = steps.shift();
      assert.ok(next, "Runner should stop after an accepted submission");
      return { output: next(JSON.stringify(request.input), request.tools.map(({ name }) => name)), usage: new Usage() };
    },
    async *getStreamedResponse() {
      throw new Error("This benchmark uses the non-streaming Runner.");
    },
  };
}

test("Direct repairs a rejected submission through the SDK tool loop", async () => {
  const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
  try {
    const output = join(root, "threagile.yaml");
    const model = scriptedModel(
      (_, tools) => {
        assert.deepEqual(tools, ["submit_topology", "submit_map", "report_missing_evidence"]);
        return call("submit_topology", { map }, "topology");
      },
      () => {
        return call("submit_map", { yaml: stringify({ ...fixture, technical_assets: { A: fixture.technical_assets.A } }) }, "first");
      },
      (input) => {
        assert.match(input, /references unknown IDs: b/);
        return call("submit_map", submission, "second");
      },
    );
    assert.deepEqual(await extractMap(new Runner({ tracingDisabled: true }), model, "direct", ["A sends to B."], output), map);
    assert.equal(await readFile(output, "utf8"), submission.yaml);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

for (const method of ["aevs", "aevs_stride"] as const) {
  test(`${method} checks quotes before submitting flows`, async () => {
    const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
    try {
      const output = join(root, "threagile.yaml");
      const model = scriptedModel(
        (_, tools) => {
          assert.deepEqual(tools, ["check_evidence", "submit_topology", "submit_map", "report_missing_evidence"]);
          return call("submit_topology", { map }, "unchecked");
        },
        (input) => {
          assert.match(input, /has no checked quote/);
          return call("check_evidence", { citations: [{ flow, span: 0, quote: "A sends to B" }] }, "check");
        },
        (input) => {
          assert.match(input, /matched.*true/);
          return call("submit_topology", { map }, "checked");
        },
        () => {
          return call("submit_map", submission, "yaml");
        },
      );
      assert.deepEqual(await extractMap(new Runner({ tracingDisabled: true }), model, method, ["A sends to B."], output), map);
    } finally {
      await rm(root, { recursive: true, force: true });
    }
  });
}

test("YAML conversion returns missing and unexpected flows to the agent", async () => {
  const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
  try {
    const wrongDirection = {
      ...map,
      data_flows: [{ source: "b", target: "a", data: null }],
    };
    const model = scriptedModel(
      () => call("submit_map", submission, "wrong-direction"),
      (input) => {
        assert.match(input, /YAML flows differ from the verified topology/);
        assert.match(input, /unexpected.*source.*a.*target.*b.*missing.*source.*b.*target.*a/);
        return call("submit_map", submission, "second");
      },
      () => call("submit_map", submission, "third"),
    );
    await assert.rejects(
      extractMap(new Runner({ tracingDisabled: true }), model, "aevs", ["B sends to A."],
        join(root, "threagile.yaml"), "fixture", wrongDirection),
      /rejected after 3 submissions at topology comparison/,
    );
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("strict structured submission serializes named record lists to native YAML", async () => {
  const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
  try {
    const output = join(root, "threagile.yaml");
    const structuredModel = {
      ...fixture,
      data_assets: [],
      shared_runtimes: [],
      trust_boundaries: [],
      technical_assets: Object.entries(fixture.technical_assets).map(([name, value]) => ({
        name,
        value: { ...value, communication_links: Object.entries(value.communication_links)
          .map(([name, value]) => ({ name, value })) },
      })),
    };
    const model = scriptedModel(
      () => call("submit_topology", { map }, "topology"),
      () => call("submit_map", { model: structuredModel }, "structured"),
    );
    assert.deepEqual(await extractMap(new Runner({ tracingDisabled: true }), model, "direct",
      ["A sends to B."], output, "structured", undefined, true), map);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("A text claim does not count as a submitted map", async () => {
  const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
  try {
    const output = join(root, "threagile.yaml");
    const model = scriptedModel(() => [{
      type: "message", role: "assistant", status: "completed",
      content: [{ type: "output_text", text: "Done." }],
    }]);
    await assert.rejects(
      extractMap(new Runner({ tracingDisabled: true }), model, "direct", ["A sends to B."], output),
      /without a successful submit_map/,
    );
    await assert.rejects(readFile(output), { code: "ENOENT" });
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("a schema-valid model must also pass the official Threagile CLI", async () => {
  const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
  try {
    const output = join(root, "threagile.yaml");
    const invalid = {
      ...fixture,
      technical_assets: {
        ...fixture.technical_assets,
        A: { ...fixture.technical_assets.A, data_assets_processed: ["missing-payload"] },
      },
    };
    const model = scriptedModel(
      () => call("submit_topology", { map }, "topology"),
      () => call("submit_map", { yaml: stringify(invalid) }, "invalid-reference"),
      (input) => {
        assert.match(input, /missing-payload/);
        return call("submit_map", submission, "repaired-reference");
      },
    );
    assert.deepEqual(await extractMap(new Runner({ tracingDisabled: true }), model, "direct", ["A sends to B."], output), map);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("missing source evidence ends the attempt without creating a YAML file", async () => {
  const root = await mkdtemp(join(tmpdir(), "architecture-test-"));
  try {
    const output = join(root, "threagile.yaml");
    const model = scriptedModel(
      () => call("submit_topology", { map }, "topology"),
      () => call("report_missing_evidence", {
        reason: "The document does not specify authentication for A to B.",
      }, "missing-evidence"),
    );
    await assert.rejects(
      extractMap(new Runner({ tracingDisabled: true }), model, "direct", ["A sends to B."], output),
      MissingEvidenceError,
    );
    assert.deepEqual(JSON.parse(await readFile(join(root, topologyFilename), "utf8")), map);
    await assert.rejects(readFile(output), { code: "ENOENT" });
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
