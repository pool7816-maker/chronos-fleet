"""Fake HTTPS/worker only: origin, size, deadlines and safe errors."""
import io
import subprocess
from types import SimpleNamespace

import pytest

from collectors.aaii import AAIIError, MAX_BYTES
from collectors.aaii_transport import _read_public_html, fetch_public_html


class Response:
    def __init__(self, status=200, body=b'fixture html', **headers):
        self.status = status
        self.headers = {'Content-Type': 'text/html; charset=utf-8', **headers}
        self.body = io.BytesIO(body)

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read1(self, size):
        return self.body.read(size)


def factory(responses):
    calls = []
    pending = iter(responses)
    def create(host, **kwargs):
        connection = SimpleNamespace(host=host, kwargs=kwargs, closed=False, request_args=None, timeouts=[])
        connection.connect = lambda: None
        connection.sock = SimpleNamespace(settimeout=connection.timeouts.append)
        connection.request = lambda *args, **kw: setattr(connection, 'request_args', (args, kw))
        connection.getresponse = lambda: next(pending)
        connection.close = lambda: setattr(connection, 'closed', True)
        calls.append(connection)
        return connection
    return create, calls


def test_exact_anonymous_request_and_connection_closed():
    connect, calls = factory([Response(**{'Content-Length': '12'})])
    raw, stamp = _read_public_html(connection_factory=connect)
    assert raw == b'fixture html' and stamp.endswith('+00:00')
    connection = calls[0]
    assert connection.host == 'www.aaii.com' and connection.kwargs['timeout'] <= 5 and connection.closed
    args, kw = connection.request_args
    assert args == ('GET', '/sentimentsurvey/sent_results')
    assert set(kw['headers']) == {'User-Agent', 'Accept', 'Accept-Encoding'}
    assert all(0 < value <= 15 for value in connection.timeouts)


@pytest.mark.parametrize('location', [
    'http://www.aaii.com/sentimentsurvey/sent_results',
    'https://evil.example/sentimentsurvey/sent_results',
    'https://www.aaii.com/login',
    'https://www.aaii.com:443/sentimentsurvey/sent_results',
    '/sentimentsurvey/sent_results?token=SECRET',
])
def test_redirect_rejected_before_second_connection(location):
    connect, calls = factory([Response(302, Location=location)])
    with pytest.raises(AAIIError, match='REDIRECT_NOT_ALLOWED'):
        _read_public_html(connection_factory=connect)
    assert len(calls) == 1 and calls[0].closed


@pytest.mark.parametrize('response,code', [
    (Response(403), 'ACCESS_OR_HTTP'), (Response(429), 'ACCESS_OR_HTTP'),
    (Response(**{'Content-Type': 'application/vnd.ms-excel'}), 'CONTENT_TYPE'),
    (Response(**{'Content-Encoding': 'gzip'}), 'CONTENT_ENCODING'),
    (Response(**{'Content-Length': str(MAX_BYTES+1)}), 'SIZE'),
    (Response(**{'Content-Length': '1'}), 'INCOMPLETE'),
    (Response(body=b'x'*(MAX_BYTES+1)), 'SIZE'),
])
def test_access_format_and_partial_responses_fail_without_retry(response, code):
    connect, calls = factory([response])
    with pytest.raises(AAIIError, match=code):
        _read_public_html(connection_factory=connect)
    assert len(calls) == 1 and calls[0].closed


def test_io_deadline_and_one_redirect_limit():
    connect, calls = factory([Response()])
    times = iter((0, 0, 0, 31))
    with pytest.raises(AAIIError, match='DEADLINE'):
        _read_public_html(connection_factory=connect, clock=lambda: next(times))
    assert calls[0].closed
    connect, calls = factory([Response(302, Location='/sentimentsurvey/sent_results')]*2)
    with pytest.raises(AAIIError, match='REDIRECT_NOT_ALLOWED'):
        _read_public_html(connection_factory=connect)
    assert len(calls) == 2 and all(c.closed for c in calls)


def test_worker_hard_timeout_covers_dns_and_does_not_echo_private_output():
    def timeout(command, **kwargs):
        assert kwargs['timeout'] == 40 and '-I' in command
        raise subprocess.TimeoutExpired(command, 40, output=b'PRIVATE_RESPONSE', stderr=b'PRIVATE_TOKEN')
    with pytest.raises(AAIIError) as error:
        fetch_public_html(runner=timeout)
    assert str(error.value) == 'NETWORK_WALL_TIMEOUT' and error.value.__suppress_context__
    def failed(*a, **kw):
        return SimpleNamespace(returncode=1, stderr=b'PRIVATE_TOKEN', stdout=b'PRIVATE_RESPONSE')
    with pytest.raises(AAIIError, match='NETWORK_WORKER_FAILED'):
        fetch_public_html(runner=failed)
    def denied(*a, **kw):
        return SimpleNamespace(returncode=1, stderr=b'ACCESS_OR_HTTP_FAILURE', stdout=b'')
    with pytest.raises(AAIIError, match='ACCESS_OR_HTTP_FAILURE'):
        fetch_public_html(runner=denied)
