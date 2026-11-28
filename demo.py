import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.http import serve_desk
from dispatch.http import serve_dispatch
from dispatch.storage import dispatch_transaction, initialize_dispatch_store
from manuscripts.intake import record_manuscript
from rounds.opening import create_round
from wire import running_server, send_json


SAMPLE_PATH = Path(__file__).with_name('sample-workshop.json')


def install_sample(database):
    sample = json.loads(SAMPLE_PATH.read_text(encoding='utf-8'))
    initialize_dispatch_store(database)
    with dispatch_transaction(database) as connection:
        exists = connection.execute(
            'SELECT 1 FROM sample_installations WHERE sample_id = ?', (sample['sample_id'],)
        ).fetchone()
        if exists is None:
            revisions = [record_manuscript(connection, **item) for item in sample['manuscripts']]
            create_round(connection, sample['round_id'], sample['members'], [r.revision_id for r in revisions])
            connection.execute('INSERT INTO sample_installations VALUES (?)', (sample['sample_id'],))
    return sample['round_id']


def call(port, route, **payload):
    status, result = send_json(port, '/' + route, payload)
    if status != 200:
        raise RuntimeError(f'{route} returned HTTP {status}: {result}')
    return result


def main():
    with TemporaryDirectory(prefix='workshop-demo-') as directory:
        database = Path(directory) / 'dispatch.sqlite3'
        round_id = install_sample(database)
        with running_server(serve_desk(Path(directory) / 'desk.sqlite3')) as desk:
            with running_server(serve_dispatch(database, desk.server_port)) as dispatch:
                online, offline = dispatch.server_port, desk.server_port
                choice = [
                    {'option_id': 'ab', 'reviewer': 'A', 'author': 'B'},
                    {'option_id': 'bc', 'reviewer': 'B', 'author': 'C'},
                ]
                old = call(online, 'issue', round_id=round_id, request_id='old', kind='choice', options=choice)
                call(offline, 'load', round_id=round_id, order=old['order'], materials=old['materials'])
                ca = call(online, 'issue', round_id=round_id, request_id='ca', kind='online',
                          options=[{'option_id': 'ca', 'reviewer': 'C', 'author': 'A'}])
                first = call(offline, 'deliver', round_id=round_id, order_id='old', option_id='ab')
                request = {'round_id': round_id, 'request_id': 'bc', 'kind': 'online', 'options': [choice[1]]}
                pending = call(online, 'issue', **request)
                confirmed = call(online, 'lookup', round_id=round_id, request_id='old')
                resolved = call(online, 'issue', **request)
                call(online, 'submit_feedback', receipt=first['receipt'], revision_id=first['revision_id'],
                     passage_id='p2', comment='末段的灯光适合回扣标题。')
                report = call(online, 'close_round', round_id=round_id, close_id='evening-record')

        expected = {'ca': 'approved', 'bc_before_lookup': 'pending', 'bc_after_lookup': 'conflict'}
        actual = {'ca': ca['state'], 'bc_before_lookup': pending['state'], 'bc_after_lookup': resolved['state']}
        downstream_expected = {'orders': ['old'], 'passage': '她在最后一盏灯下停住。'}
        rows = report['deliveries']
        if len(rows) != 1 or len(rows[0]['feedback']) != 1:
            raise AssertionError(report)
        downstream_actual = {'orders': [row['order_id'] for row in rows],
                             'passage': rows[0]['feedback'][0]['original_text']}
        if (actual != expected or downstream_actual != downstream_expected
                or confirmed['outcome']['delivery'] != first or 'order' in pending or 'order' in resolved):
            raise AssertionError((actual, downstream_actual, confirmed))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v6',
            'input': {'round_id': round_id, 'choice': ['A→B', 'B→C'], 'online': ['C→A', 'B→C'],
                      'desk_selection': 'A→B', 'sequence': ['issue C→A', 'deliver A→B', 'issue B→C', 'lookup', 'retry']},
            'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['dispatch/commitments.py', 'dispatch/status.py', 'desk/delivery.py',
                           'feedback/completion.py', 'feedback/reports.py'],
            'oracle': '手算。C→A 与任选其一无环。加入 B→C 仅在 A→B 实交分支成环。结课逐笔核对实交和原段落。',
        }, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
