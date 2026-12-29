"""Conservative Word table sizing in twips. No font engine or pagination required."""
import math
import re

from word_cover import em_width

# Protect complete numeric ranges, attached units, identifiers and inline symbols.
UNIT = re.compile(r"\$[^$\n]+\$|[+−-]?\d+(?:[.,]\d+)*(?:[×/／～±–-]\d+(?:\.\d+)?)?"
                  r"(?:\s*[A-Za-zµμΩ²³%]+)?|[A-Za-zµμΩ][A-Za-z_0-9µμΩ²³]*")


def estimate(rows, sizes, minimum):
    return sum(max(minimum, max(math.ceil(em_width(c)*225/(size-96))
                                for c, size in zip(row, sizes))*265+24) for row in rows)


def _allocate(initial, floor):
    """Borrow from columns in proportion to their slack above the floor."""
    slack = [max(0, w-f) for w, f in zip(initial, floor)]
    total, room = sum(slack), sum(initial)-sum(floor)
    if room < 0:
        return None
    if not total:
        return list(floor)
    result = [f+room*s//total for f,s in zip(floor,slack)]
    # Largest remainder keeps the table at exactly the original text width.
    order = sorted(range(len(result)), key=lambda i:room*slack[i]%total, reverse=True)
    for i in order[:sum(initial)-sum(result)]:
        result[i] += 1
    return result


def fit(rows, initial, layout):
    """Keep a short table together if some feasible set of row line counts allows it."""
    minimum = layout.get("min_row_height", 340)
    budget = layout.get("small_table_twips", 2600)
    limit = layout.get("small_table_rows", 7)
    floors = [max(336, 96+math.ceil(225*max((em_width(m[0]) for s in col
                                             for m in UNIT.finditer(s)), default=0)))
              for col in zip(*rows)]
    guarded = _allocate(initial, floors)
    if guarded is None:
        # One overlong token must not force other short tokens to wrap.
        floors = [min(w, f) for w, f in zip(initial, floors)]
        guarded = initial
    if len(rows) > limit or estimate(rows, guarded, minimum) <= budget:
        return guarded
    # Bound work even for non-standard project settings. The default budget
    # allows at most nine lines across all rows, including the header.
    if len(rows) > 10 or len(rows)*minimum > budget:
        return guarded
    target = [[em_width(cell)*225 for cell in row] for row in rows]
    best, score = None, None
    remaining = 2048

    def choose(i, left, required):
        nonlocal best, score, remaining
        remaining -= 1
        if i == len(rows):
            sizes = _allocate(initial, required)
            cost = (sum(abs(a-b) for a,b in zip(initial, sizes)), -left)
            if score is None or cost < score:
                best, score = sizes, cost
            return
        for lines in range(1, 1+min(12, (left-24)//265)):
            rest = left-max(minimum, 265*lines+24)
            if rest < (len(rows)-i-1)*minimum or remaining <= 0:
                break
            needed = [max(v, 96+math.ceil(n/lines)) for n,v in zip(target[i], required)]
            if sum(needed) <= sum(initial):
                choose(i+1, rest, needed)

    choose(0, budget, floors)
    if best is not None:
        return best
    # Preserve existing keepNext eligibility when the soft token limits conflict.
    return initial if estimate(rows, initial, minimum) <= budget else guarded
