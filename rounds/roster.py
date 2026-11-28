from dataclasses import dataclass

from wire import Problem, text


@dataclass(frozen=True)
class RoundRoster:
    members: tuple[str, ...]


def build_roster(members):
    if not isinstance(members, list) or not members:
        raise Problem('empty_roster')
    names = tuple(text(member, 'invalid_member') for member in members)
    if len(set(names)) != len(names):
        raise Problem('duplicate_member')
    return RoundRoster(names)


def check_round_member(roster, member):
    if member not in roster.members:
        raise Problem('not_round_member', 422)
