"""Fixed v4 service entry; no configurable selection or private failure output."""


def main():
    try:
        from pathlib import Path
        from .rocm_prepare_binding import _EARLY_V4
        if Path(__file__) != _EARLY_V4.ROOT / 'rwsp/rocm_context_child_early_v4.py':
            raise PermissionError('fixed child entry location differs')
        from .rocm_context_prepare_child import _main
        return _main(_EARLY_V4)
    except BaseException:
        raise SystemExit(1) from None
