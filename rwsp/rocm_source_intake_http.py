"""Two literal HTTPS requests; bounded HTTP/1 framing, no ambient proxy or auth."""
import re
import socket
import ssl
import time

from . import rocm_source_intake_contract as c
from .rocm_prepare_provenance import check


class IntakeError(ValueError):
    def __init__(self, reason, status=None):
        super().__init__(reason)
        self.reason, self.status = reason, status


class Reader:
    def __init__(self, connection, deadline):
        self.connection, self.deadline = connection, deadline
        self.buffer = bytearray()

    def receive(self, maximum):
        check(self.deadline)
        while True:
            self.connection.settimeout(min(.25, max(.001, self.deadline - time.monotonic())))
            try:
                block = self.connection.recv(min(c.CHUNK, maximum))
            except socket.timeout:
                check(self.deadline)
                continue
            if type(block) is not bytes or len(block) > min(c.CHUNK, maximum):
                raise IntakeError('http_read')
            return block

    def read(self, count):
        if not self.buffer:
            self.buffer.extend(self.receive(count))
        value = bytes(self.buffer[:count])
        del self.buffer[:count]
        return value

    def exact(self, count):
        result = bytearray()
        while len(result) < count:
            block = self.read(min(c.CHUNK, count - len(result)))
            if not block:
                raise IntakeError('http_truncated')
            result.extend(block)
        return bytes(result)

    def line(self, maximum=8192):
        while True:
            index = self.buffer.find(b'\r\n')
            if index >= 0:
                if index + 2 > maximum:
                    raise IntakeError('http_line_cap')
                line = bytes(self.buffer[:index])
                del self.buffer[:index + 2]
                if b'\r' in line or b'\n' in line:
                    raise IntakeError('http_line')
                return line
            if len(self.buffer) >= maximum:
                raise IntakeError('http_line_cap')
            # No body read-ahead: the body cap gets only its one-byte sentinel.
            block = self.receive(1)
            if not block:
                raise IntakeError('http_truncated')
            self.buffer.extend(block)


def _headers(reader):
    line = reader.line()
    match = re.fullmatch(rb'HTTP/1\.[01] ([1-5][0-9]{2})(?: [\x20-\x7e]*)?', line)
    if not match:
        raise IntakeError('http_status')
    status = int(match[1])
    if status != 200:
        raise IntakeError('http_non_200', status)
    result, total = {}, len(line) + 2
    while True:
        line = reader.line()
        total += len(line) + 2
        if total > 32768:
            raise IntakeError('http_header_cap', status)
        if not line:
            return result
        name, colon, value = line.partition(b':')
        if (not colon or not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
                or any(byte < 32 and byte != 9 or byte > 126 for byte in value)):
            raise IntakeError('http_header', status)
        name = name.lower()
        if name in result or len(result) >= 100:
            raise IntakeError('http_header_duplicate_or_cap', status)
        result[name] = value.strip(b' \t')


def _copy(reader, sink, count, cap):
    if count > cap - sink.size:
        raise IntakeError('body_cap', 200)
    remaining = count
    while remaining:
        block = reader.read(min(c.CHUNK, remaining))
        if not block:
            raise IntakeError('http_truncated', 200)
        sink.write(block)
        remaining -= len(block)


def response(reader, sink, cap):
    headers = _headers(reader)
    if headers.get(b'content-encoding', b'identity') != b'identity':
        raise IntakeError('http_encoding', 200)
    transfer, length = headers.get(b'transfer-encoding'), headers.get(b'content-length')
    if transfer is not None:
        if transfer != b'chunked' or length is not None:
            raise IntakeError('http_framing', 200)
        while True:
            line = reader.line()
            if not re.fullmatch(rb'[0-9A-Fa-f]{1,16}', line):
                raise IntakeError('http_chunk', 200)
            size = int(line, 16)
            if not size:
                if reader.line():
                    raise IntakeError('http_trailer', 200)
                break
            _copy(reader, sink, size, cap)
            if reader.exact(2) != b'\r\n':
                raise IntakeError('http_chunk', 200)
    elif length is not None:
        if not re.fullmatch(rb'0|[1-9][0-9]{0,9}', length):
            raise IntakeError('http_length', 200)
        _copy(reader, sink, int(length), cap)
    else:
        while True:
            block = reader.read(min(c.CHUNK, cap - sink.size + 1))
            if not block:
                return {'status': 200, 'body_bytes': sink.size, 'framing': 'eof'}
            if len(block) > cap - sink.size:
                raise IntakeError('body_cap', 200)
            sink.write(block)
    if reader.read(1):
        raise IntakeError('http_trailing', 200)
    return {'status': 200, 'body_bytes': sink.size,
            'framing': 'chunked' if transfer else 'length'}


def _connect(host, deadline):
    # One address/connection, never a proxy, redirect, TLS downgrade or retry.
    check(deadline)
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or len(addresses) > 64:
        raise IntakeError('dns')
    family, kind, protocol, _, address = addresses[0]
    raw = socket.socket(family, kind, protocol)
    connection = None
    try:
        raw.settimeout(max(.001, deadline - time.monotonic()))
        raw.connect(address)
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        check(deadline)
        raw.settimeout(max(.001, deadline - time.monotonic()))
        connection = context.wrap_socket(raw, server_hostname=host, suppress_ragged_eofs=False)
        check(deadline)
        return connection
    except BaseException:
        if connection is not None:
            connection.close()
        raw.close()
        raise


def capture(index, sink, deadline):
    if type(index) is not int or index not in (0, 1):
        raise IntakeError('request_index')
    host, path, accept, cap, seconds = c.REQUESTS[index]
    expires = min(deadline, time.monotonic() + seconds)
    request = (f'GET {path} HTTP/1.1\r\nHost: {host}\r\n'
               'User-Agent: rwsp-source-intake-v2\r\n'
               f'Accept: {accept}\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n').encode('ascii')
    with _connect(host, expires) as connection:
        connection.settimeout(max(.001, expires - time.monotonic()))
        connection.sendall(request)
        result = response(Reader(connection, expires), sink, cap)
        check(expires)
        return result
