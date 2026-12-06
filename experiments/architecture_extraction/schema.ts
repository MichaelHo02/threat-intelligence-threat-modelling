import { z } from "zod";

export const flowSchema = z.strictObject({
  source: z.string(),
  target: z.string(),
  data: z.string().nullable(),
});

export type Flow = z.infer<typeof flowSchema>;

export const topologySchema = z.strictObject({
  assets: z.array(z.strictObject({ id: z.string(), name: z.string() })),
  data_flows: z.array(flowSchema),
  trust_boundaries: z.array(z.strictObject({ name: z.string(), zones: z.array(z.string()) })),
  memberships: z.array(z.strictObject({ asset_id: z.string(), zone: z.string() })),
});

export type Architecture = z.infer<typeof topologySchema>;

export function referenceErrors(map: Architecture): string[] {
  const ids = new Set(map.assets.map(({ id }) => id));
  const errors: string[] = [];
  if (ids.has("") || ids.size !== map.assets.length) {
    errors.push("Asset IDs must be unique and nonempty.");
  }
  for (const [index, flow] of map.data_flows.entries()) {
    const missing = [flow.source, flow.target].filter((id) => !ids.has(id));
    if (missing.length) errors.push(`data_flows[${index}] references unknown IDs: ${missing.join(", ")}.`);
  }
  for (const [index, { asset_id }] of map.memberships.entries()) {
    if (!ids.has(asset_id)) errors.push(`memberships[${index}] references unknown ID: ${asset_id}.`);
  }
  return errors;
}
