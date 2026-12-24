"""Locate literal dollar-marked magnitudes for review in short English windows.

No sign interpretation, ISO currency, payable amount or truth is implied.
Offsets are half-open Unicode indices into the unchanged input.
"""

import re
from decimal import Decimal

MONEY = re.compile(
    r"(?<![\w$.,+-])\$[ \t]*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]+)?"
    r"(?:[ \t]+(million|billion))?(?!\w|[.,][0-9]|,[ \t]+[0-9])",
    re.I,
)


def marked(text: str) -> list[dict]:
    if not 0 < len(text) <= 1600:
        raise ValueError("Expected 1..1600 characters")
    out = []
    for m in MONEY.finditer(text):
        raw = m[1].replace(",", "") + (m[2] or "")
        if len(raw) > 18:
            continue
        scale = {None: 0, "million": 6, "billion": 9}[(m[3] or "").lower() or None]
        out.append(
            dict(
                start=m.start(),
                end=m.end(),
                surface=m[0],
                value=format(Decimal(raw + "e" + str(scale)), "f"),
                marker="$",
            )
        )
    return out


def aligned(text: str, width: int) -> tuple[tuple[tuple[int, int], ...], ...]:
    """Candidate nonempty tab runs of requested width. Repeated tabs are padding.

    No header or null inference. Keep row boundaries, never fill missing cells.
    """
    if not 0 < len(text) <= 1600 or type(width) is not int or not 2 <= width <= 32:
        raise ValueError("Expected 1..1600 characters and 2..32 columns")
    rows = []
    offset = 0
    for line in text.splitlines(keepends=True):
        cells = []
        for m in re.finditer(r"[^\t\r\n]+", line):
            s = m[0]
            if s.strip():
                cells.append(
                    (
                        offset + m.start() + len(s) - len(s.lstrip()),
                        offset + m.start() + len(s.rstrip()),
                    )
                )
        if len(cells) == width:
            rows.append(tuple(cells))
        offset += len(line)
    return tuple(rows)
