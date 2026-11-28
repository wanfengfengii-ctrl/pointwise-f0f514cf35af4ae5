import hashlib
import inspect
import json
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
from threading import Thread


class Problem(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


class PeerUnavailable(Problem):
    def __init__(self):
        super().__init__('desk_unavailable', 503)


def text(value, code='invalid_text'):
    if not isinstance(value, str) or not value.strip():
        raise Problem(code)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise Problem(code) from exc
    return value


def positive_int(value, code='invalid_integer'):
    if type(value) is not int or not 0 < value < 2**63:
        raise Problem(code)
    return value


def fields(value, *required, optional=()):
    if not isinstance(value, dict):
        raise Problem('invalid_fields')
    keys = set(value)
    if not set(required) <= keys or keys - set(required) - set(optional):
        raise Problem('invalid_fields')
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(encode(value).encode('ascii')).hexdigest()


class JSONHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0:
                raise ValueError('missing body')
            value = json.loads(self.rfile.read(length))
        except (ValueError, RecursionError) as exc:
            raise Problem('invalid_json') from exc
        return fields(value, optional=value.keys()) if isinstance(value, dict) else fields(value)

    def _send(self, status, result):
        body = encode(result).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # A caller can lose the reply after the operation has committed.
            self.close_connection = True

    def do_POST(self):
        operation = self.server.routes.get(self.path)
        if operation is None:
            self._send(404, {'error': 'unknown_route'})
            return
        try:
            value = self._read_body()
            try:
                arguments = inspect.signature(operation).bind(**value)
            except TypeError as exc:
                raise Problem('invalid_fields') from exc
            result = operation(*arguments.args, **arguments.kwargs)
        except Problem as exc:
            self._send(exc.status, {'error': exc.code})
        else:
            self._send(200, result)


def send_json(port, path, payload, *, timeout=3):
    connection = HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        connection.request('POST', path, encode(payload), {'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


@contextmanager
def running_server(server):
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    try:
        thread.start()
    except BaseException:
        server.server_close()
        raise
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
