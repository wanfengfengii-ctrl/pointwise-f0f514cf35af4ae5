from dataclasses import dataclass

from wire import Problem, fields, text


@dataclass(frozen=True)
class Passage:
    id: str
    text: str

    def to_dict(self):
        return {'id': self.id, 'text': self.text}


def validate_passages(passages):
    if not isinstance(passages, list) or not passages:
        raise Problem('empty_manuscript')
    seen = set()
    validated = []
    for item in passages:
        fields(item, 'id', 'text')
        passage_id = text(item['id'], 'invalid_passage_id')
        body = text(item['text'], 'empty_passage')
        if passage_id in seen:
            raise Problem('duplicate_passage')
        seen.add(passage_id)
        validated.append(Passage(passage_id, body))
    return tuple(validated)
