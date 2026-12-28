"""Versions of tools, and the constraints on them (docs/configuration.md, Version constraints). Part of the reference for a kernel's status
command (decision 0092), and used by tools/use.py."""
from __future__ import annotations

import itertools
import re

NUMBERS = r"[0-9]+(?:\.[0-9]+)*"
VERSION = re.compile(NUMBERS)
CLAUSE = re.compile(f"(=|>=|<)({NUMBERS})")


def order(one: str, other: str) -> int:
    """Below 0 if the first version is the earlier one, above 0 if it is the later one, and 0 if both are the same."""
    def numbers(version: str) -> list[tuple[int, str]]:  # each by its length and then its digits, so that one of any length is compared exactly
        return [(len(digits), digits) for digits in (number.lstrip("0") for number in version.split("."))]

    pairs = itertools.zip_longest(numbers(one), numbers(other), fillvalue=(0, ""))
    return next(((here > there) - (here < there) for here, there in pairs if here != there), 0)


def satisfies(version: str, constraint: str) -> bool | None:
    """Whether a constraint accepts this version, or None if one of the two is not what it should be, so that nothing can be compared.
    A site may state a floor, `>=17`, in place of a version. It stands for 17 and every later one, and all of them have to be accepted."""
    clauses = [CLAUSE.fullmatch(clause) for clause in constraint.split(",")]
    lowest = version.removeprefix(">=")
    if not all(clauses) or not VERSION.fullmatch(lowest):
        return None
    if version != lowest:
        return all(operator == ">=" and order(lowest, other) >= 0 for operator, other in (clause.groups() for clause in clauses))
    return all({"=": order(lowest, other) == 0, ">=": order(lowest, other) >= 0, "<": order(lowest, other) < 0}[operator]
               for operator, other in (clause.groups() for clause in clauses))
