from dispatch.commitments import assess_commitments, read_commitments, store_order_commitment
from dispatch.eligibility import normalize_options, resolve_order_options
from dispatch.status import check_request_input, read_request, save_request
from dispatch.storage import dispatch_transaction
from rounds.lifecycle import require_open_round
from wire import text


def issue(database, round_id, request_id, kind, options):
    text(round_id, 'invalid_round_id')
    text(request_id, 'invalid_request_id')
    options = normalize_options(kind, options)
    proposed = {'kind': kind, 'options': options}

    with dispatch_transaction(database) as connection:
        previous = read_request(connection, round_id, request_id)
        check_request_input(previous, proposed)
        if previous is not None and previous.state != 'pending':
            return previous.result

        workshop = require_open_round(connection, round_id)
        resolved, materials = resolve_order_options(connection, workshop, options)
        state = assess_commitments(read_commitments(connection, round_id), resolved)
        result = {
            'round_id': round_id,
            'request_id': request_id,
            'requested': proposed,
            'state': state,
        }
        if state == 'approved':
            result['order'] = {
                'round_id': round_id,
                'order_id': request_id,
                'kind': kind,
                'options': [option.to_dict() for option in resolved],
            }
            result['materials'] = materials
        save_request(connection, round_id, request_id, proposed, result)
        if state == 'approved':
            store_order_commitment(connection, round_id, request_id, kind, resolved)
    return result
