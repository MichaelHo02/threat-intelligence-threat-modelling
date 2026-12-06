import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { Runner, Usage, type Model } from "@openai/agents";
import { extractAevs } from "./aevs.js";

test("restores complete transfers, verifies partial ones and supplements unused anchors", async () => {
  const first = {
    source: "/span[0]/tok[0]", relation: "transfer", target: "Beta", data: null,
    sourceAnchor: 0, relationAnchor: 1, targetAnchor: 2, dataAnchor: null,
  };
  const partial = {
    source: "Beta", relation: "sends the acknowledgment", target: "Alpha", data: null,
    sourceAnchor: 2, relationAnchor: null, targetAnchor: 0, dataAnchor: null,
  };
  const supplement = {
    source: "Beta", relation: "transfer", target: "Gamma", data: null,
    sourceAnchor: 2, relationAnchor: 3, targetAnchor: 4, dataAnchor: null,
  };
  const steps = [
    { check: /exact short substrings/, value: { anchors: [
      { kind: "entity", span: 0, text: "Alpha", relationType: null },
      { kind: "relation", span: 0, text: "forwards to", relationType: "transfer" },
      { kind: "entity", span: 0, text: "Beta", relationType: null },
      { kind: "relation", span: 2, text: "publishes to", relationType: "transfer" },
      { kind: "entity", span: 2, text: "Gamma", relationType: null },
      { kind: "entity", span: 2, text: "Invented", relationType: null },
    ] } },
    { check: /Anchor|anchor/, value: {
      assets: [
        { id: "a", name: "Alpha" }, { id: "b", name: "Beta" },
        { id: "alias-b", name: "Beta" }, { id: "a", name: "Delta" },
        { id: "", name: "Epsilon" },
      ],
      trust_boundaries: [{ name: "Internal", zones: ["Private"] }],
      memberships: ["missing", "a", "alias-b"].map((asset_id) => ({ asset_id, zone: "Private" })),
      flows: [first, partial],
    } },
    { check: /candidates.*acknowledgment/, value: {
      judgments: [{ index: 1, verdict: "supported", evidence: [0, 1] }],
    } },
    { check: /unused.*publishes to/, value: { flows: [first, supplement] } },
    { check: /candidates.*Gamma/, value: {
      judgments: [{ index: 0, verdict: "supported", evidence: [2] }],
    } },
  ];

  const model: Model = {
    async getResponse(request) {
      const stage = steps.shift();
      assert.ok(stage);
      assert.match(JSON.stringify([request.systemInstructions, request.input]), stage.check);
      return { usage: new Usage(), output: [{
        type: "message", role: "assistant", status: "completed",
        content: [{ type: "output_text", text: JSON.stringify(stage.value) }],
      }] };
    },
    async *getStreamedResponse() { throw new Error("Nonstreaming test."); },
  };

  const directory = await mkdtemp(join(tmpdir(), "aevs-stages-"));
  const output = join(directory, "topology.json");
  try {
    const topology = await extractAevs(new Runner({ tracingDisabled: true }), model,
      ["Alpha forwards to Beta.", "Beta acknowledges Alpha.", "Beta publishes to Gamma."], "fixture", output);
    assert.equal(steps.length, 0);
    assert.deepEqual(topology.assets.map(({ id }) => id), ["a", "b", "Delta", "Epsilon", "Gamma"]);
    assert.deepEqual(topology.memberships, [{ asset_id: "b", zone: "Private" }]);
    assert.deepEqual(topology.data_flows, [
      { source: "a", target: "b", data: null },
      { source: "b", target: "a", data: null },
      { source: "b", target: "Gamma", data: null },
    ]);
    const evidence = JSON.parse(await readFile(join(directory, "topology-evidence.json"), "utf8"));
    assert.equal(evidence.anchors.length, 5);
    assert.deepEqual(evidence.candidates.map(({ phase, decision }: { phase: string; decision: string }) => [phase, decision]),
      [["initial", "restored"], ["initial", "verified"], ["supplement", "verified"]]);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
