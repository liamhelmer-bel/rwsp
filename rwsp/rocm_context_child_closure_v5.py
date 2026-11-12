"""Fixed v5 service entry; no configurable selection or private failure output."""


def main():
    try:
        from pathlib import Path
        from .rocm_prepare_binding import _CLOSURE_V5
        if Path(__file__) != _CLOSURE_V5.ROOT / 'rwsp/rocm_context_child_closure_v5.py':
            raise PermissionError('fixed child entry location differs')
        from .rocm_context_prepare_child import _main
        return _main(_CLOSURE_V5)
    except BaseException:
        raise SystemExit(1) from None
