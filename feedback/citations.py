from wire import Problem


def resolve_delivery_passage(delivery, revision_id, passage_id):
    if delivery['revision_id'] != revision_id:
        raise Problem('feedback_revision_mismatch', 422)
    for passage in delivery['passages']:
        if passage['id'] == passage_id:
            return passage
    raise Problem('passage_not_delivered', 422)
