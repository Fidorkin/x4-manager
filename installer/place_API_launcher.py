"""Place the stable HTTP launcher beside the application on a clean install."""
LAUNCHER = 'start_HTTP_server.py'


def install(workspace, staged_app):
    api = workspace / 'api'
    source = staged_app / 'api' / LAUNCHER
    api.mkdir()
    target = api / LAUNCHER
    try:
        # Both directories are on the workspace filesystem.
        source.rename(target)
    except OSError:
        api.rmdir()
        raise
    return target
