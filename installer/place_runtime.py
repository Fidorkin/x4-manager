"""Place the versioned runtime beside app on new installations."""

DIRECTORIES = ('api','adapter')


def split(app):
    from components import place
    moved = []
    try:
        for name in DIRECTORIES:
            source = app/name
            if source.is_symlink() or not source.is_dir():
                raise ValueError('Missing runtime directory: '+name)
            place(source,app.parent/name)
            moved.append(name)
        (app/'.split_runtime').touch(exist_ok=False)
    except BaseException:
        for name in reversed(moved):
            place(app.parent/name,app/name)
        raise


def join(app):
    from components import place
    for name in DIRECTORIES:
        place(app.parent/name,app/name)
    (app/'.split_runtime').unlink()
