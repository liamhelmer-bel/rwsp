"""Fixed diagnostic v3 controller entry; no profile selection."""
from pathlib import Path
from .rocm_prepare_binding import _DIAGNOSTIC_V3
from .rocm_context_prepare import _run


def run():
    try:
        if Path(__file__) != _DIAGNOSTIC_V3.ROOT / 'rwsp/rocm_context_prepare_diagnostic_v3.py':
            raise PermissionError('fixed entry module location differs')
        return _run(_DIAGNOSTIC_V3)
    except BaseException:
        raise SystemExit('preparation failed; preserve exclusive attempt') from None
