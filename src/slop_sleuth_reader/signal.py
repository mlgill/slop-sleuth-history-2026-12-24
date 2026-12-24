"""Optional local linear passage signal using independently supplied rank weights."""

import json
import math
import re
from hashlib import sha256
from pathlib import Path

from .document import Conflict, open_document


def predict(text: str, model: Path) -> str:
    """Evaluate a compatible English character model without loading executable code.

    Args:
        text: Exact draft, including any Markdown syntax.
        model: Local rank-format JSON with a sibling .sha256 digest.

    Returns:
        An experimental signal, abstention or unavailable message for the sidebar.
    """
    words = text.split()
    if len(words) < 45:
        return "Skipped · fewer than 45 words"
    passage = " ".join(words[:160]).replace("’", "'")
    if sum(bool(re.search("[A-Za-z]", word)) for word in words[:160]) < 45:
        return "Skipped · too little Latin-script text"
    passage = re.sub("[0-9]+", "0", passage)
    sample = " " + re.sub("[^a-zA-Z0,.'?!:;-]+", " ", passage).strip() + " "
    try:
        checksum = model.with_name(model.name + ".sha256")
        with open_document(model, False) as file:
            data = file.read().text.encode()
        digest = sha256(data).hexdigest()
        with open_document(checksum, False) as sidecar:
            line = sidecar.read().text.strip()
            if "\n" in line or line.split(maxsplit=1)[:1] != [digest]:
                raise ValueError
        spec = json.loads(data.decode())
        weights = spec["weights"]
        cutoff = spec["threshold"]
        if not isinstance(weights, dict) or not weights:
            raise ValueError
        if any(
            type(n) not in (int, float) or not math.isfinite(n)
            for n in [cutoff, *weights.values()]
        ):
            raise ValueError
        if any(not 1 <= len(key) <= 6 for key in weights):
            raise ValueError
        total = math.fsum(
            weights[gram]
            for i in range(len(sample))
            for size in range(1, min(6, len(sample) - i) + 1)
            if (gram := sample[i : i + size]) in weights
        )
    except (
        Conflict,
        OSError,
        TypeError,
        KeyError,
        ValueError,
        RecursionError,
        OverflowError,
    ):
        return "Unavailable · check the local weights and SHA-256 file"
    relation = "at or above" if total >= cutoff else "below"
    return (
        f"First {min(len(words), 160)} of {len(words)} words · raw {total:g}, "
        f"{relation} cutoff {cutoff:g}. Provenance proxy only. "
        f"Authorship unknown. Weights {digest[:12]} · origin unverified"
    )
