"""One fixed v4 entry; errors have a quiet nonzero boundary, never private text."""


def run():
    shared_entered = False
    try:
        from pathlib import Path
        from .rocm_prepare_binding import _EARLY_V4
        if Path(__file__) != _EARLY_V4.ROOT / 'rwsp/rocm_context_prepare_early_v4.py':
            raise PermissionError('fixed entry location differs')
        from .rocm_context_prepare import _run
        shared_entered = True
        return _run(_EARLY_V4)
    except BaseException as error:
        try:
            from .rocm_prepare_early import _Reported, _fallback
            if not shared_entered and not isinstance(error, _Reported):
                _fallback()
        except BaseException:
            pass
        raise SystemExit(1) from None
