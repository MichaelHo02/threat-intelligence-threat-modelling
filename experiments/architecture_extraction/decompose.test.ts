import assert from "node:assert/strict";
import { test } from "node:test";
import { Runner, Usage, type Model } from "@openai/agents";
import { decomposeArchitecture } from "./decompose.js";

test("decomposition passes only facts with source-matching quotes to the writer", async () => {
  const transfer = { sender: "A", receiver: "B", payload: null, protocol: null,
    evidence: [{ span: 0, quote: "A sends to B" }] };
  const model: Model = {
    async getResponse() {
      return { usage: new Usage(), output: [{
        type: "message", role: "assistant", status: "completed",
        content: [{ type: "output_text", text: JSON.stringify({
          components: [], transfers: [transfer, { ...transfer, evidence: [] }],
          trust_boundaries: [], security_properties: [{
            subject: "A", property: "authentication", value: "mTLS", evidence: { span: 0, quote: "mTLS" },
          }], unknowns: [{ subject: "A", question: "Is authentication used?" }],
        }) }],
      }] };
    },
    async *getStreamedResponse() { throw new Error("Nonstreaming test."); },
  };
  const { proposed, grounded } = await decomposeArchitecture(new Runner({ tracingDisabled: true }), model, ["A sends to B."]);
  assert.equal(proposed.transfers.length, 2);
  assert.deepEqual(grounded.transfers, [transfer]);
  assert.deepEqual(grounded.security_properties, []);
  assert.deepEqual(grounded.unknowns, proposed.unknowns);
});
