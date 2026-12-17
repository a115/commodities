"""Whether a comparison with published figures was complete. Every check in `tools/` uses this.

A count is not enough: 142 months and one of them twice is 143. So each check names what it should compare, worked
out without the downloads, and gives what it did compare, repeats and all. Anything left out must be on a list of
exclusions, each with its reason.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

PROBLEMS = ("missing", "repeated", "not expected", "excluded but compared")


def completeness(
    expected: Iterable[str], compared: Iterable[str], excluded: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """What was compared, against what should have been.

    - `missing`: expected, not compared, and not excluded.
    - `repeated`: compared more than once.
    - `not expected`: compared, though not expected.
    - `excluded`: expected and not compared, with the reason that is allowed.
    - `excluded but compared`: on the list of exclusions, and compared all the same. Take it off the list.
    """
    wanted = set(expected)
    seen = Counter(compared)
    left_out = dict(excluded or {})
    return {
        "expected": len(wanted),
        "compared": len(wanted & seen.keys()),
        "missing": sorted(wanted - seen.keys() - left_out.keys()),
        "repeated": sorted(key for key, times in seen.items() if times > 1),
        "not expected": sorted(seen.keys() - wanted),
        "excluded": {key: left_out[key] for key in sorted(wanted & left_out.keys() - seen.keys())},
        "excluded but compared": sorted(left_out.keys() & seen.keys()),
    }


def complete(found: Mapping[str, Any]) -> bool:
    """Whether something was compared, and nothing is missing, repeated, unexpected or excluded for nothing."""
    return bool(found["compared"]) and not any(found[problem] for problem in PROBLEMS)
