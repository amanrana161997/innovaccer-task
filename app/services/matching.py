"""Decides which source records belong to the same person."""
import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

NICKNAMES = {
    "betty": "elizabeth",
    "bill": "william",
    "bob": "robert",
    "kate": "katherine",
    "kathy": "katherine",
    "liz": "elizabeth",
    "lupe": "guadalupe",
    "mike": "michael",
    "paco": "francisco",
    "pancho": "francisco",
    "peggy": "margaret",
}


@dataclass(frozen=True)
class MatchFields:
    mbr_id: str
    first_name: str
    last_name: str
    birth_year: int
    phone: str | None


def normalize_name(raw: str) -> str:
    return " ".join(raw.lower().split())


def normalize_phone(raw) -> str | None:
    """Ten digits, or None when it can't be a real number (N/A, 000-000-0000, too short)."""
    digits = re.sub(r"[^0-9]", "", str(raw or ""))
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    if not re.fullmatch(r"[2-9]\d{2}[2-9]\d{6}", digits) or len(set(digits)) == 1:
        return None
    return digits


def pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def first_names_compatible(a: str, b: str) -> bool:
    a, b = normalize_name(a), normalize_name(b)
    a, b = NICKNAMES.get(a, a), NICKNAMES.get(b, b)
    shorter, longer = sorted((a, b), key=len)
    if not shorter:
        return True
    return a == b or (len(shorter) >= 3 and longer.startswith(shorter))


def group_records(records: list[MatchFields], same: set, different: set) -> list[list[str]]:
    """Group member IDs into people.

    Records merge when last name, birth year and phone all match. Human decisions
    come first: `same` pairs are joined, `different` pairs never share a group.
    """
    groups = {r.mbr_id: {r.mbr_id} for r in records}

    def join(a, b):
        if a not in groups or b not in groups or groups[a] is groups[b]:
            return
        combined = groups[a] | groups[b]
        if any(x in combined and y in combined for x, y in different):
            return
        for mbr_id in combined:
            groups[mbr_id] = combined

    for a, b in sorted(same):
        join(a, b)

    matches = defaultdict(list)
    for r in records:
        if r.phone:
            matches[(r.last_name, r.birth_year, r.phone)].append(r.mbr_id)
    for ids in matches.values():
        # Once a reviewer has split a match, the rest of it is in doubt too.
        if any(pair(a, b) in different for a, b in combinations(ids, 2)):
            continue
        for other in ids[1:]:
            join(ids[0], other)

    unique = {id(g): g for g in groups.values()}
    return sorted(sorted(g) for g in unique.values())


def find_unclear_pairs(records: list[MatchFields], groups: list[list[str]]) -> dict[tuple, str]:
    """Pairs of people who match on two of the three values and share a first name."""
    primary = {mbr_id: group[0] for group in groups for mbr_id in group}
    found = {}
    checks = (
        ("phone differs or is unusable", lambda r: (r.last_name, r.birth_year)),
        ("birth year differs", lambda r: (r.last_name, r.phone) if r.phone else None),
        ("last name differs", lambda r: (r.birth_year, r.phone) if r.phone else None),
    )
    for reason, key in checks:
        buckets = defaultdict(list)
        for r in records:
            if key(r):
                buckets[key(r)].append(r)
        for bucket in buckets.values():
            for a, b in combinations(bucket, 2):
                people = pair(primary[a.mbr_id], primary[b.mbr_id])
                if people[0] != people[1] and first_names_compatible(a.first_name, b.first_name):
                    found.setdefault(people, reason)
    return found
