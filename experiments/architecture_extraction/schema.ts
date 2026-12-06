import { z } from "zod";

export const flowSchema = z.strictObject({
  source: z.string(),
  target: z.string(),
  data: z.string().nullable(),
});

export type Flow = z.infer<typeof flowSchema>;

// Scorer input projected from the upstream Threagile model.
export type Architecture = {
  assets: { id: string; name: string }[];
  data_flows: Flow[];
  trust_boundaries: { name: string; zones: string[] }[];
  memberships: { asset_id: string; zone: string }[];
};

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
