"""Prepare blinded review items and join their verdicts to scorer inputs.

Input claim keys are already canonicalized. The reviewer receives only the
blind queue and the source prose. Keep candidate attribution scorer-side.
"""

import hashlib
import json
from dataclasses import dataclass

from architecture_typed_score import SUPPORT


@dataclass
class ReviewBatch:
    queue: list
    attribution: dict

    def verdicts_for_scorer(self, *, system, arm, verdicts):
        """Return canonical claim-to-verdict mapping for one arm and system."""
        if verdicts.keys() - self.attribution.keys():
            raise ValueError("A verdict refers to a claim outside the review batch")
        allowed = set(SUPPORT) - {"pending"}
        if any(verdict not in allowed for verdict in verdicts.values()):
            raise ValueError("Use a review verdict or leave the claim pending")
        return {
            fact: verdicts[review_id]
            for review_id, (source, fact, arms) in self.attribution.items()
            if source == system and arm in arms and review_id in verdicts
        }


def make_review_batch(extras_by_system):
    """Take {system: {arm: iterable[canonical fact]}} and build a blind union."""
    attribution = {}
    queue = {}
    for system, arms in extras_by_system.items():
        for arm, facts in arms.items():
            for fact in facts:
                fact = tuple(fact)
                payload = json.dumps((system, fact), ensure_ascii=False).encode("utf-8")
                review_id = hashlib.sha256(payload).hexdigest()
                queue[review_id] = {"review_id": review_id, "system": system, "fact": list(fact)}
                _, _, seen_in = attribution.setdefault(review_id, (system, fact, set()))
                seen_in.add(arm)
    return ReviewBatch([queue[key] for key in sorted(queue)], attribution)
