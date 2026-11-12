"""Fixed successor service entry with a static nonzero failure boundary."""
from pathlib import Path
from .rocm_prepare_binding import _SUCCESSOR
from .rocm_context_prepare_child import _main


def main():
    try:
        if Path(__file__) != _SUCCESSOR.ROOT / 'rwsp/rocm_context_prepare_narrow_child.py':
            raise PermissionError('fixed entry module location differs')
        return _main(_SUCCESSOR)
    except BaseException:
        raise SystemExit('preparation child failed') from None
