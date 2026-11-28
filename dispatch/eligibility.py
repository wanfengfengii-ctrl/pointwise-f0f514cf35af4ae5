from dataclasses import asdict, dataclass

from rounds.materials import read_round_material
from rounds.roster import check_round_member
from wire import Problem, fields, positive_int, text


@dataclass(frozen=True)
class ReviewOption:
    option_id: str
    reviewer: str
    author: str
    revision_id: int
    material_digest: str

    @property
    def edge(self):
        return self.reviewer, self.author

    def to_dict(self):
        return asdict(self)


def normalize_options(kind, options):
    if kind not in ('online', 'choice'):
        raise Problem('invalid_order_kind')
    if not isinstance(options, list) or len(options) != (1 if kind == 'online' else 2):
        raise Problem('invalid_option_count')
    identifiers = set()
    normalized = []
    for option in options:
        fields(option, 'option_id', 'reviewer', 'author', optional=('revision_id',))
        option_id = text(option['option_id'], 'invalid_option_id')
        text(option['reviewer'], 'invalid_reviewer')
        text(option['author'], 'invalid_author')
        if option_id in identifiers:
            raise Problem('duplicate_option')
        identifiers.add(option_id)
        if 'revision_id' in option:
            positive_int(option['revision_id'], 'invalid_revision')
        normalized.append(option.copy())
    return sorted(normalized, key=lambda option: option['option_id'])


def resolve_order_options(connection, workshop, options):
    resolved = []
    materials = {}
    for proposed in options:
        reviewer, author = proposed['reviewer'], proposed['author']
        check_round_member(workshop.roster, reviewer)
        check_round_member(workshop.roster, author)
        material = read_round_material(connection, workshop.round_id, author)
        revision_id = material.revision.revision_id
        if proposed.get('revision_id', revision_id) != revision_id:
            raise Problem('wrong_frozen_revision', 422)
        option_id = proposed['option_id']
        resolved.append(ReviewOption(option_id, reviewer, author, revision_id, material.digest()))
        materials[option_id] = material.to_dict()
    return tuple(resolved), materials
