import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { parse } from "yaml";
import { applyReview } from "./flow-review.js";

const frozen = JSON.parse(await readFile(new URL("./data/frozen-flow-review-control.json", import.meta.url), "utf8"));
const { yaml } = frozen.cases["busch-mediastore-2019"];
const draft = parse(yaml);
const owner = Object.values(draft.technical_assets).find((asset: any) => Object.keys(asset.communication_links ?? {}).length) as {
  id: string; communication_links: Record<string, unknown>;
};
const link = Object.keys(owner.communication_links)[0];
const edit = {
  owner: owner.id, link, action: "delete" as const, after: null, new_link_metadata: null,
  evidence: [{ span: 0, quote: "fixture evidence" }], reasoning: "test",
};

test("flow patches require matching source quotes and preserve assets and boundaries", () => {
  const rejected = applyReview(yaml, ["different text"], { edits: [edit] });
  assert.equal(rejected.yaml, yaml);
  const result = applyReview(yaml, ["fixture evidence"], { edits: [edit] });
  assert.equal(result.outcomes[0].outcome, "applied");
  const revised = parse(result.yaml);
  assert.deepEqual(revised.trust_boundaries, draft.trust_boundaries);
  assert.deepEqual(revised.data_assets, draft.data_assets);
  const affectedName = Object.keys(draft.technical_assets).find((name) => draft.technical_assets[name].id === owner.id)!;
  delete draft.technical_assets[affectedName].communication_links[link];
  assert.deepEqual(revised, draft);
});
