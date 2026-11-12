"""Contract-independent sanitized command environment."""
ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': '/home/openclaw'}


def failure_category(error):
    for kind in (TimeoutError, PermissionError, FileNotFoundError, FileExistsError,
                 OSError, ValueError, MemoryError, KeyboardInterrupt):
        if isinstance(error, kind):
            return kind.__name__
    return 'RuntimeError'
