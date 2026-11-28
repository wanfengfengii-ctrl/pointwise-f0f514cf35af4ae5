from contextlib import ExitStack
from http.client import RemoteDisconnected
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory

from desk.http import serve_desk
from dispatch.http import serve_dispatch
from studio.http import serve_studio
from wire import JSONHandler, running_server, send_json


def relation(option_id, reviewer, author, **binding):
    return {'option_id': option_id, 'reviewer': reviewer, 'author': author, **binding}


class Workshop:
    def __enter__(self):
        self.resources = ExitStack()
        directory = Path(self.resources.enter_context(TemporaryDirectory(prefix='workshop-test-')))
        self.dispatch_db = directory / 'dispatch.sqlite3'
        self.desk_db = directory / 'desk.sqlite3'
        self.desk_lifetime = self.resources.enter_context(ExitStack())
        self.dispatch_lifetime = self.resources.enter_context(ExitStack())
        self.studio_lifetime = self.resources.enter_context(ExitStack())
        try:
            self.restart()
        except BaseException:
            self.resources.close()
            raise
        return self

    def __exit__(self, *exc):
        return self.resources.__exit__(*exc)

    def stop_desk(self):
        self.desk_lifetime.close()

    def stop_dispatch(self):
        self.dispatch_lifetime.close()

    def stop_studio(self):
        self.studio_lifetime.close()

    def restart(self):
        self.stop_studio()
        self.stop_dispatch()
        self.stop_desk()
        self.desk = self.desk_lifetime.enter_context(running_server(serve_desk(self.desk_db)))
        dispatch = serve_dispatch(self.dispatch_db, self.desk.server_port)
        self.dispatch = self.dispatch_lifetime.enter_context(running_server(dispatch))
        studio = serve_studio(self.dispatch_db, self.desk.server_port)
        self.studio = self.studio_lifetime.enter_context(running_server(studio))

    def call(self, side, route, /, *, status=200, **payload):
        expected = status
        port = getattr(self, side).server_port
        status, response = send_json(port, '/' + route, payload)
        if status != expected:
            raise AssertionError(f'{side}/{route}: expected HTTP {expected}, got {status}: {response!r}')
        return response

    def put(self, author, passages=None, *, status=200):
        if passages is None:
            passages = [{'id': 'p1', 'text': f'{author} 的第一段。'}]
        return self.call('dispatch', 'put_manuscript', status=status,
                         author=author, manuscript=f'稿-{author}', passages=passages)

    def open(self, round_id='R', members=None):
        members = members if members is not None else ['A', 'B', 'C']
        revisions = {author: self.put(author) for author in members}
        self.call('dispatch', 'open_round', round_id=round_id, members=members,
                  revision_ids=[value['revision_id'] for value in revisions.values()])
        return revisions

    def issue(self, request_id, *options, round_id='R', status=200):
        kind = 'online' if len(options) == 1 else 'choice'
        return self.call('dispatch', 'issue', status=status, round_id=round_id,
                         request_id=request_id, kind=kind, options=list(options))

    def lookup(self, request_id, *, round_id='R', status=200):
        return self.call('dispatch', 'lookup', status=status, round_id=round_id, request_id=request_id)

    def load(self, issuance, *, status=200):
        return self.call('desk', 'load', status=status, round_id=issuance['round_id'],
                         order=issuance['order'], materials=issuance['materials'])

    def deliver(self, order_id, option_id, *, round_id='R', status=200):
        return self.call('desk', 'deliver', status=status, round_id=round_id, order_id=order_id, option_id=option_id)

    def close(self, close_id='finish', *, round_id='R', status=200):
        return self.call('dispatch', 'close_round', status=status, round_id=round_id, close_id=close_id)

    def followup(self, revision_id, edit, *, status=200):
        return self.call('studio', 'save_followup', status=status,
                         revision_id=revision_id, edit=edit)

    def merge(self, left_followup_id, right_followup_id, plan, *, status=200):
        return self.call('studio', 'open_merge', status=status,
                         left_followup_id=left_followup_id,
                         right_followup_id=right_followup_id, plan=plan)

    def decide(self, merge_id, decisions, *, status=200):
        return self.call('studio', 'decide_merge', status=status,
                         merge_id=merge_id, decisions=decisions)

    def release(self, merge_id, *, status=200):
        return self.call('studio', 'release_merge', status=status, merge_id=merge_id)

    def annotate(self, receipt, revision_id, passage_id, start, end, comment, *, status=200):
        return self.call('studio', 'annotate', status=status, receipt=receipt,
                         revision_id=revision_id, passage_id=passage_id,
                         start=start, end=end, comment=comment)

    def followup_view(self, followup_id, *, status=200):
        return self.call('studio', 'followup_view', status=status, followup_id=followup_id)

    def merge_view(self, merge_id, *, status=200):
        return self.call('studio', 'merge_view', status=status, merge_id=merge_id)

    def manuscript_view(self, manuscript, *, status=200):
        return self.call('studio', 'manuscript_view', status=status, manuscript=manuscript)

    def deliveries(self, round_id='R'):
        return self.call('desk', 'round_deliveries', round_id=round_id)['deliveries']

    def discard_delivery_reply(self, order_id, option_id, *, round_id='R'):
        observations = Queue()
        desk_port = self.desk.server_port

        class ReplyGate(JSONHandler):
            def do_POST(self):
                try:
                    response = send_json(desk_port, self.path, self._read_body())
                    observations.put(response)
                finally:
                    self.close_connection = True

        server = ThreadingHTTPServer(('127.0.0.1', 0), ReplyGate)
        with running_server(server):
            try:
                response = send_json(server.server_port, '/deliver', {
                    'round_id': round_id, 'order_id': order_id, 'option_id': option_id,
                })
            except RemoteDisconnected:
                committed_status, committed = observations.get(timeout=1)
            else:
                raise AssertionError(f'client received the withheld delivery reply: {response!r}')
        if committed_status != 200:
            raise AssertionError(f'desk failed before reply loss: {committed!r}')
        return committed


def scenario(case_id, stimulus, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': stimulus, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True))
