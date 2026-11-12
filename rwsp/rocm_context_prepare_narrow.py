"""Fixed successor controller entry; no profile selection."""
from pathlib import Path
from .rocm_prepare_binding import _SUCCESSOR
from .rocm_context_prepare import _run


def run():
    try:
        if Path(__file__) != _SUCCESSOR.ROOT / 'rwsp/rocm_context_prepare_narrow.py':
            raise PermissionError('fixed entry module location differs')
        return _run(_SUCCESSOR)
    except BaseException:
        raise SystemExit('preparation failed; preserve exclusive attempt') from None
