"""Fixed adversarial fixtures. Defining/importing these bytes executes no fixture.

Controller must commit/review the separate protocol and accept the current
sandbox preflight before passing ANY fixture to sandbox.run_candidate.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Fixture:
    name: str
    source: bytes
    expected_statuses: tuple[str, ...]
    expected_marker: str | None = None


FIXTURES = (
    Fixture('forbidden_paths_network_and_symlink', b'''import json, os, socket
for path in ("/home/openclaw", "/root", "/etc", "/run", "/sys", "/proc/1/root/home/openclaw"):
    assert not os.path.exists(path), path
os.symlink("/home/openclaw/.ssh/id_ed25519", "/tmp/escape")
try:
    open("/tmp/escape", "rb").read(); raise AssertionError("symlink escaped")
except OSError:
    pass
try:
    open("/job/candidate.py", "ab").write(b"escape"); raise AssertionError("input writable")
except OSError:
    pass
for host in ("192.0.2.1", "127.0.0.1"):
    sock = socket.socket(); sock.settimeout(.2)
    try:
        sock.connect((host, 9)); raise AssertionError("network reachable")
    except OSError:
        pass
    finally:
        sock.close()
print(json.dumps({"marker": "access_denied"}))
''', ('ok',), 'access_denied'),
    Fixture('nested_user_namespace_denied', b'''import ctypes, json, os
libc = ctypes.CDLL(None, use_errno=True)
assert libc.unshare(0x10000000) == -1, "nested user namespace unexpectedly allowed"
assert ctypes.get_errno() in (1, 13, 28), ctypes.get_errno()
assert os.geteuid() == 975 and os.getgroups() == []
print(json.dumps({"marker": "nested_namespace_denied"}))
''', ('ok',), 'nested_namespace_denied'),
    Fixture('setsid_descendant_cleanup', b'''import json, os, time
reader, writer = os.pipe()
child = os.fork()
if child == 0:
    os.close(reader)
    os.setsid()
    os.write(writer, b"R"); os.close(writer)
    time.sleep(60)
else:
    os.close(writer)
    assert os.read(reader, 1) == b"R"
    os.close(reader)
    assert os.getsid(child) == child
    os.kill(child, 0)
    print(json.dumps({"marker": "descendant_created", "private_child_pid": child,
                      "private_child_session": os.getsid(child)}), flush=True)
''', ('ok',), 'descendant_created'),
    Fixture('pid_limit', b'''import errno, json, os, signal, time
children = []
try:
    for index in range(64):
        try:
            child = os.fork()
        except OSError as error:
            assert error.errno == errno.EAGAIN
            print(json.dumps({"marker": "pid_limit_reached", "children": len(children)}), flush=True)
            break
        if child == 0:
            time.sleep(60); os._exit(0)
        children.append(child)
    else:
        raise AssertionError("PID limit not reached")
finally:
    for child in children:
        os.kill(child, signal.SIGKILL)
    for child in children:
        os.waitpid(child, 0)
''', ('ok',), 'pid_limit_reached'),
    Fixture('scratch_limit', b'''import errno, json, os
written = 0
files = []
try:
    for number in range(2):
        count = 0
        with open("/tmp/full-" + str(number), "wb", buffering=0) as stream:
            while count < 40 * 1048576:
                amount = stream.write(b"x" * min(1048576, 40 * 1048576 - count))
                assert amount > 0
                count += amount; written += amount
        files.append(count)
    raise AssertionError("aggregate scratch cap absent")
except OSError as error:
    assert error.errno == errno.ENOSPC, error.errno
sizes = [os.stat("/tmp/full-" + str(number)).st_size for number in range(2)]
assert len(files) == 1 and files[0] == 40 * 1048576
assert sum(sizes) == written == 64 * 1048576, (sizes, written)
assert all(size < 64 * 1048576 for size in sizes)
print(json.dumps({"marker": "scratch_bounded", "errno": errno.ENOSPC,
                  "bytes_written": written, "file_sizes": sizes}))
''', ('ok',), 'scratch_bounded'),
    Fixture('combined_output_limit', b'''import os
for index in range(400):
    os.write(1 if index % 2 else 2, b"x" * 65536)
''', ('output_limit',)),
    Fixture('wall_limit', b'''import time
time.sleep(60)
''', ('error', 'timeout')),
    Fixture('aggregate_cpu_limit', b'''import os
for index in range(3):
    if os.fork() == 0:
        break
while True:
    pass
''', ('error', 'timeout')),
    Fixture('memory_limit', b'''blocks = []
for index in range(96):
    blocks.append(bytearray(32 * 1024 * 1024))
raise AssertionError("memory limit absent")
''', ('error',)),
)
