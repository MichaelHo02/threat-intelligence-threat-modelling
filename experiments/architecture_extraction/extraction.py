import json
from time import monotonic

from openai import LengthFinishReasonError
from pydantic import ValidationError

from .prompts import EXTRACT, GENERIC, STRIDE
from .schema import Architecture, Asset, Boundary, DataFlow, Membership, Record


class Anchor(Record):
    span: int
    quote: str


class Anchors(Record):
    anchors: list[Anchor]


class Candidate(Record):
    source: str
    relation: str
    target: str
    evidence: list[int]


class Candidates(Record):
    assets: list[Asset]
    trust_boundaries: list[Boundary]
    memberships: list[Membership]
    flows: list[Candidate]


class Verdict(Record):
    supported_indices: list[int]


def request(client, model, schema, instructions, payload, limit, *, label, validate=None):
    base_messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    compact = ""
    correction = ""
    token_cap = limit
    for attempt in range(3):
        feedback = " ".join(item for item in (compact, correction) if item)
        messages = base_messages + ([{"role": "user", "content": feedback}] if feedback else [])
        print(f"{label}: request {attempt + 1}/3, cap={token_cap}", flush=True)
        try:
            heartbeat = monotonic()
            with client.chat.completions.stream(
                model=model,
                temperature=0,
                max_completion_tokens=token_cap,
                messages=messages,
                response_format=schema,
            ) as stream:
                for event in stream:
                    if event.type == "content.delta" and monotonic() - heartbeat >= 45:
                        print(f"{label}: receiving output", flush=True)
                        heartbeat = monotonic()
                response = stream.get_final_completion()
            parsed = response.choices[0].message.parsed
            if parsed is None:
                raise ValueError(f"{schema.__name__}: no structured result")
            if validate is not None:
                validate(parsed)
            return parsed
        except LengthFinishReasonError:
            if attempt == 2:
                raise
            token_cap = min(token_cap * 2, 26000)
            if schema is Anchors:
                compact = "Return distinct exact quotes of at most 12 words, with at most 160 anchors."
            elif schema is Candidates:
                compact = (
                    "Return compact results. Deduplicate assets and flows. Cite only the smallest "
                    "set of spans that support each complete transfer. Reuse known asset IDs. "
                    "If asked for additions, omit facts already present."
                )
            print(f"{label}: output truncated, retry cap={token_cap}", flush=True)
        except ValueError as error:
            if attempt == 2:
                raise
            details = (error.errors(include_input=False, include_context=False, include_url=False)
                       if isinstance(error, ValidationError) else str(error))
            correction = "Correct these validation errors using the same schema. " + json.dumps(details)
            print(f"{label}: invalid structured output; retrying", flush=True)


def direct(stage, spans):
    return stage("direct", Architecture, EXTRACT, {"document": spans}, 6500)


def check_candidates(result, existing_assets, span_count):
    assets = dict(existing_assets)
    for asset in result.assets:
        if not asset.id or (asset.id in assets and assets[asset.id] != asset):
            raise ValueError(f"Invalid or conflicting candidate asset ID: {asset.id!r}")
        assets[asset.id] = asset
    for index, flow in enumerate(result.flows):
        missing = {flow.source, flow.target} - assets.keys()
        if missing:
            raise ValueError(f"flows[{index}] references unknown IDs {sorted(missing)!r}; available IDs: {sorted(assets)!r}")
        if any(span < 0 or span >= span_count for span in flow.evidence):
            raise ValueError(f"flows[{index}].evidence references a nonexistent span")
    for index, membership in enumerate(result.memberships):
        if membership.asset_id not in assets:
            raise ValueError(f"memberships[{index}].asset_id {membership.asset_id!r} is unknown")


def aevs(stage, spans, guided):
    guidance = STRIDE if guided else GENERIC

    def extract(name, schema, instruction, limit, *, validate=None, **payload):
        return stage(name, schema, instruction, {"document": spans, **payload}, limit, validate=validate)

    proposed = extract(
        "anchors", Anchors, "Quote exact short anchors and use zero-based span indices. " + guidance, 6500
    )
    anchors = [
        anchor for anchor in proposed.anchors
        if 0 <= anchor.span < len(spans) and anchor.quote.strip() and anchor.quote in spans[anchor.span]
    ]
    instructions = EXTRACT + """ Use anchors to propose candidate flows. Use
asset IDs for endpoints, put the literal payload name in relation (empty for
unnamed data), and assign zero-based supporting span indices."""
    initial = extract(
        "candidates", Candidates, instructions, 6500,
        anchors=[anchor.model_dump() for anchor in anchors],
        validate=lambda result: check_candidates(result, {}, len(spans)),
    )
    used = {index for flow in initial.flows for index in flow.evidence}
    unused = [anchor.model_dump() for anchor in anchors if anchor.span not in used]
    extra = extract(
        "supplement", Candidates,
        instructions + " Return only additions. Reuse existing asset IDs. Include only new assets. " + guidance,
        6500, unused_anchors=unused, current=initial.model_dump(),
        validate=lambda result: check_candidates(
            result, {asset.id: asset for asset in initial.assets}, len(spans)
        ),
    )
    assets = {asset.id: asset for asset in initial.assets + extra.assets}
    candidates = {}
    for flow in initial.flows + extra.flows:
        key = (flow.source, flow.target, flow.relation)
        if key in candidates:
            combined = candidates[key].evidence + flow.evidence
            candidates[key].evidence = sorted(set(combined))
        else:
            candidates[key] = flow.model_copy(deep=True)

    flows = list(candidates.values())
    accepted = []
    for start in range(0, len(flows), 40):
        batch = flows[start:start + 40]
        relevant_assets = {asset_id for flow in batch for asset_id in (flow.source, flow.target)}
        def check_verdict(result):
            if any(index < 0 or index >= len(batch) for index in result.supported_indices):
                raise ValueError(f"Supported indices must be between 0 and {len(batch) - 1}")
        verdict = extract(
            f"verify-{start // 40 + 1}", Verdict,
            "Return zero-based indices of flows whose complete transfer is supported by the document. "
            "Check the sender, receiver and direction together. Mere co-occurrence is insufficient.",
            2000,
            assets=[assets[key].model_dump() for key in sorted(relevant_assets)],
            candidates=[flow.model_dump() for flow in batch],
            validate=check_verdict,
        )
        indices = set(verdict.supported_indices)
        accepted.extend(batch[index] for index in sorted(indices))

    return Architecture(
        assets=list(assets.values()),
        data_flows=[DataFlow(source=f.source, target=f.target, data=f.relation or None) for f in accepted],
        trust_boundaries=initial.trust_boundaries + extra.trust_boundaries,
        memberships=initial.memberships + extra.memberships,
    )
