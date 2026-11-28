"""Character-level provenance for follow-up drafts.

Every character of a frozen revision is identified by its zero-based index in
the original passage. A follow-up edit is an ordered list of *parts*:

* ``{"origin": [start, end)}`` keeps the original characters in that half-open
  range, carrying their original identity wherever they land (move/keep);
* ``{"insert": "text"}`` introduces brand-new characters without identity.

The same part list therefore describes every supported edit:

* keep   -> an origin part in its original position;
* delete -> a base index referenced by no part;
* insert -> an insert part;
* move   -> an origin part placed at a new position;
* copy   -> one retained origin part plus a new insert holding the same glyph,
            so the duplicate has no identity and cannot inherit annotations;
* replace -> the old index referenced by no part plus an insert.

Merge plans reuse the same representation. A single follow-up may reference a
base index at most once; a merge plan may repeat an index, which is reported as
an unresolved conflict instead of being silently accepted.
"""
from dataclasses import dataclass

from wire import Problem


@dataclass(frozen=True)
class Part:
    origin: tuple[int, int] | None = None
    insert: str | None = None

    def to_dict(self):
        if self.origin is not None:
            return {'origin': list(self.origin)}
        return {'insert': self.insert}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise Problem('invalid_edit_part')
        keys = set(value)
        if keys == {'origin'}:
            return cls(origin=range_tuple(value['origin'], 'invalid_origin'))
        if keys == {'insert'}:
            insert = value['insert']
            if not isinstance(insert, str) or not insert:
                raise Problem('invalid_insert')
            return cls(insert=insert)
        raise Problem('invalid_edit_part')


def range_tuple(value, code='invalid_range'):
    if not isinstance(value, (list, tuple)) or len(value) != 2 \
            or any(type(item) is not int for item in value):
        raise Problem(code)
    start, end = value
    if start < 0 or end <= start:
        raise Problem(code)
    return start, end


def _check_bounds(origin, base_length):
    start, end = origin
    if end > base_length:
        raise Problem('origin_out_of_bounds')


@dataclass(frozen=True)
class CompiledEdit:
    text: str
    origins: tuple[int | None, ...]
    duplicate_origins: tuple[int, ...]


def compile_edit(base_text, parts, *, reject_duplicates=True):
    """Build the resulting text and the per-character origin list.

    ``origins[i]`` is the base index of the character at output position ``i``,
    or ``None`` for newly inserted characters.
    """
    if not isinstance(parts, list) or not parts:
        raise Problem('empty_edit')
    compiled = [item if isinstance(item, Part) else Part.from_dict(item) for item in parts]
    output: list[str] = []
    origins: list[int | None] = []
    seen: dict[int, int] = {}
    duplicates: set[int] = set()
    for part in compiled:
        if part.origin is not None:
            _check_bounds(part.origin, len(base_text))
            for index in range(*part.origin):
                if index in seen:
                    duplicates.add(index)
                seen[index] = seen.get(index, 0) + 1
                output.append(base_text[index])
                origins.append(index)
        else:
            output.extend(part.insert)
            origins.extend([None] * len(part.insert))
    if reject_duplicates and duplicates:
        raise Problem('duplicate_origin')
    return CompiledEdit(''.join(output), tuple(origins), tuple(sorted(duplicates)))


def part_list_to_dict(parts):
    return [part.to_dict() for part in parts]


def part_list_from_dict(values):
    if not isinstance(values, list):
        raise Problem('invalid_edit')
    return [Part.from_dict(value) for value in values]


def occurrence_indices(origins, base_index):
    return [position for position, origin in enumerate(origins) if origin == base_index]


def resolve_annotation(base_text, origins, start, end):
    """Resolve a base range ``[start, end)`` against one derived text.

    Retained characters become ``retained`` segments (split whenever the range
    is broken by movement). Base characters with no surviving occurrence become
    one ``deleted`` segment per contiguous run, carrying the literal original
    text. Inserted or replacement characters never appear because they have no
    base identity and therefore cannot inherit the annotation.
    """
    positions = {index: occurrence_indices(origins, index) for index in range(start, end)}
    segments = []
    missing_run: list[int] = []

    def flush_missing():
        if missing_run:
            first, last = missing_run[0], missing_run[-1]
            segments.append({
                'status': 'deleted',
                'base_range': [first, last + 1],
                'original_text': base_text[first:last + 1],
            })
            missing_run.clear()

    for index in range(start, end):
        occurrences = positions[index]
        if not occurrences:
            missing_run.append(index)
            continue
        flush_missing()
        # One base index has at most one occurrence in a single follow-up; a
        # merge conflict is resolved before an annotation view is published.
        position = occurrences[0]
        if segments and segments[-1]['status'] == 'retained' and \
                segments[-1]['output_range'][1] == position and \
                segments[-1]['base_range'][1] == index:
            previous = segments.pop()
            segments.append({
                'status': 'retained',
                'base_range': [previous['base_range'][0], index + 1],
                'output_range': [previous['output_range'][0], position + 1],
                'text': previous['text'] + base_text[index],
            })
        else:
            segments.append({
                'status': 'retained',
                'base_range': [index, index + 1],
                'output_range': [position, position + 1],
                'text': base_text[index],
            })
    flush_missing()
    segments.sort(key=lambda segment: (segment['base_range'][0], 0 if segment['status'] == 'deleted' else 1))
    return segments
