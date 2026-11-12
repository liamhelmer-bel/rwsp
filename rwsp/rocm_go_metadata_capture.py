"""Fixed tighter per-stream capture; legacy Clients ownership/cleanup is unchanged."""
import os
from .rocm_prepare_clients import Clients, _stream_state


class _Clients(Clients):
    def _read(self, key, streams, cap, tail=False, states=None):
        while True:
            remaining = min(65536 - len(streams[key.data]),
                            131072 - sum(map(len, streams.values())))
            try:
                data = os.read(key.fileobj.fileno(), min(8192, remaining + 1))
            except BlockingIOError:
                _stream_state(states, key.data, 'would_block')
                return True
            except OSError:
                _stream_state(states, key.data, 'error')
                raise
            if not data:
                _stream_state(states, key.data, 'eof')
                return False
            if len(data) > remaining:
                _stream_state(states, key.data, 'cap')
                raise ValueError('CAPTURE_CAP')
            streams[key.data].extend(data)
            if not tail:
                return True
