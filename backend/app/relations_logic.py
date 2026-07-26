"""Mirrors the relation_type storage convention used by immich-analyze
(server/src or rather the Rust `people.rs`/`database.rs`): person_id_a is
always the lexicographically smaller UUID, and directional relation types
(parent, aunt/uncle, grandparent, parent-in-law) encode which side is which
via an 'a_..._b' / 'b_..._a' suffix. Keeping this logic in one place so the
API never produces a row the Rust side wouldn't recognize.
"""

SYMMETRIC_KINDS = {"siblings", "cousins", "friends", "spouses", "sibling_in_law", "frequent_companion"}

# kind (from person_a's perspective) -> (base name used in storage, is person_a the subject?)
# e.g. "parent_of" means person_a IS the parent (subject); "child_of" means
# person_b is the parent, so person_a is the object and we flip subject/object.
DIRECTIONAL_KIND_MAP = {
    "parent_of": ("parent", True),
    "child_of": ("parent", False),
    "aunt_uncle_of": ("aunt_uncle", True),
    "nephew_niece_of": ("aunt_uncle", False),
    "grandparent_of": ("grandparent", True),
    "grandchild_of": ("grandparent", False),
    "parent_in_law_of": ("parent_in_law", True),
    "child_in_law_of": ("parent_in_law", False),
}
DIRECTIONAL_KINDS = set(DIRECTIONAL_KIND_MAP)
ALL_KINDS = SYMMETRIC_KINDS | DIRECTIONAL_KINDS

# base name -> (kind when person_id is the subject, kind when person_id is the object)
_BASE_TO_KINDS: dict[str, tuple[str, str]] = {}
for _kind, (_base, _is_subject) in DIRECTIONAL_KIND_MAP.items():
    pair = list(_BASE_TO_KINDS.get(_base, (None, None)))
    pair[0 if _is_subject else 1] = _kind
    _BASE_TO_KINDS[_base] = tuple(pair)


def kind_to_storage(person_a_id: str, person_b_id: str, kind: str) -> tuple[str, str, str]:
    """Given a (person_a, person_b, kind-from-a's-perspective) triple as chosen
    by the user, return (storage_id_a, storage_id_b, relation_type) ready to
    upsert into analyze_person_relation."""
    if kind not in ALL_KINDS:
        raise ValueError(f"Unknown relation kind: {kind}")

    if kind in SYMMETRIC_KINDS:
        lo, hi = sorted([person_a_id, person_b_id])
        return lo, hi, kind

    base, a_is_subject = DIRECTIONAL_KIND_MAP[kind]
    subject, obj = (person_a_id, person_b_id) if a_is_subject else (person_b_id, person_a_id)

    lo, hi = sorted([subject, obj])
    relation_type = f"a_{base}_of_b" if subject == lo else f"b_{base}_of_a"
    return lo, hi, relation_type


def storage_to_kind(person_id: str, row_person_a: str, relation_type: str) -> str:
    """Given a stored row and which side `person_id` is on, return the kind of
    relation `person_id` has TO the other person (the inverse of kind_to_storage)."""
    if relation_type in SYMMETRIC_KINDS:
        return relation_type

    is_a = person_id == row_person_a
    for base, (kind_subject, kind_object) in _BASE_TO_KINDS.items():
        if relation_type == f"a_{base}_of_b":
            return kind_subject if is_a else kind_object
        if relation_type == f"b_{base}_of_a":
            return kind_object if is_a else kind_subject
    return relation_type
