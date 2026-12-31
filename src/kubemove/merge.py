"""Put a rewrite back into the original text, so that only the changed lines change.

A YAML library writes a whole file in its own style. So the file is written twice,
once untouched and once fixed. The difference between those two is the real change,
and only that is placed into the original.
"""
from difflib import SequenceMatcher


def differences(a, b):
    ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return [op[1:] for op in ops if op[0] != "equal"]


def widen(edits, style):
    """Grow each edit until it no longer cuts through a restyled stretch, then join overlaps."""
    spans = sorted((i1, i2) for i1, i2, _, _ in edits)
    grown = True
    while grown:
        grown, out = False, []
        for low, high in spans:
            for i1, i2, _, _ in style:
                if i1 < high and low < i2 and (i1 < low or i2 > high):
                    low, high, grown = min(low, i1), max(high, i2), True
            if out and low <= out[-1][1]:
                out[-1] = (out[-1][0], max(high, out[-1][1]))
            else:
                out.append((low, high))
        spans = out
    return spans


def place(line, changes, after):
    """Where a line boundary falls in the other text. `after` puts it past an insertion there."""
    move = 0
    for i1, i2, j1, j2 in changes:
        if i2 < line or (i2 == line and (i1 < i2 or after)):
            move = j2 - i2
    return line + move


def merge(original, untouched, fixed):
    old, base, new = (t.splitlines(keepends=True) for t in (original, untouched, fixed))
    style, edits = differences(base, old), differences(base, new)
    out, at = [], 0
    for low, high in widen(edits, style):
        out += old[at:place(low, style, False)]
        out += new[place(low, edits, False):place(high, edits, True)]
        at = place(high, style, False)
    return "".join(out + old[at:])
