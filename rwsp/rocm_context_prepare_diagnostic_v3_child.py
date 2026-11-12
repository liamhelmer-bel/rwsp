"""Fixed diagnostic v3 service entry with a static nonzero failure boundary."""
from pathlib import Path
from .rocm_prepare_binding import _DIAGNOSTIC_V3
from .rocm_context_prepare_child import _main


def main():
    try:
        if Path(__file__) != _DIAGNOSTIC_V3.ROOT / 'rwsp/rocm_context_prepare_diagnostic_v3_child.py':
            raise PermissionError('fixed entry module location differs')
        return _main(_DIAGNOSTIC_V3)
    except BaseException:
        raise SystemExit('preparation child failed') from None
