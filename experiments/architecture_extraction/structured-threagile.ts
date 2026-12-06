import { readFile } from "node:fs/promises";
import { stringify } from "yaml";

type Field = {
  type?: string | string[];
  description?: string;
  enum?: string[];
  properties?: Record<string, Field>;
  required?: string[];
  additionalProperties?: Field | false;
  items?: Field;
};
const native = JSON.parse(await readFile(new URL("./vendor/threagile/schema.json", import.meta.url), "utf8")) as Field;

function object(properties: Record<string, Field>) {
  return { type: "object" as const, properties, required: Object.keys(properties), additionalProperties: false as const };
}

function fields(field: Field) {
  const properties = field.properties ?? {};
  const keys = field.required ?? Object.keys(properties);
  return Object.fromEntries(keys.map((name) => [name, properties[name]]));
}

function strictField(field: Field): Field {
  const { type, description, enum: choices, additionalProperties, items } = field;
  if (additionalProperties) {
    return { type: Array.isArray(type) && type.includes("null") ? ["array", "null"] : "array",
      description, items: object({ name: { type: "string" }, value: strictField(additionalProperties) }) };
  }
  if (field.properties) {
    return { ...object(Object.fromEntries(Object.entries(fields(field)).map(([name, value]) =>
      [name, strictField(value)]))), type, description };
  }
  return { type, description, ...(choices && { enum: choices }), ...(items && { items: strictField(items) }) };
}

// Constrain the required fields and trust boundaries. Dynamic YAML maps are lists
// of named records in the tool schema, then restored before native validation.
const model: Field = { ...native, required: [...native.required!, "trust_boundaries"] };
export const structuredMapParameters = object({ model: strictField(model) });

function toNative(field: Field, input: unknown): unknown {
  if (input === null) return null;
  if (field.additionalProperties) {
    const entries = input as { name: string; value: unknown }[];
    const names = new Set<string>();
    const entrySchema = field.additionalProperties;
    return Object.fromEntries(entries.map(({ name, value }) => {
      if (!name.trim() || names.has(name)) throw new Error(`Empty or duplicate YAML map key: ${name}`);
      names.add(name);
      return [name, toNative(entrySchema, value)];
    }));
  }
  if (field.properties) {
    const values = input as Record<string, unknown>;
    return Object.fromEntries(Object.entries(fields(field)).map(([name, property]) =>
      [name, toNative(property, values[name])]));
  }
  return input;
}

export const serializeStructuredMap = (input: unknown) => stringify(toNative(model, input));
