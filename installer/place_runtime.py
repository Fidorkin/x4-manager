"""Place versioned runtime directories beside app on clean installations."""

LEGACY = ('api','adapter')
DIRECTORIES = LEGACY + ('printer_data',)
MARKER = 'printer_data\n'


def placed(app):
    marker = app/'.split_runtime'
    if marker.is_symlink():
        raise ValueError('Unsafe runtime marker')
    if not marker.exists():
        return ()
    content = marker.read_text()
    if content == '':
        return LEGACY
    if content == MARKER:
        return DIRECTORIES
    raise ValueError('Unknown runtime layout')


def split(app, directories=DIRECTORIES):
    from components import place
    if directories not in (LEGACY,DIRECTORIES):
        raise ValueError('Unknown runtime layout')
    moved = []
    try:
        for name in directories:
            source = app/name
            if source.is_symlink() or not source.is_dir():
                raise ValueError('Missing runtime directory: '+name)
            place(source,app.parent/name)
            moved.append(name)
        with (app/'.split_runtime').open('x') as out:
            out.write(MARKER if directories==DIRECTORIES else '')
    except BaseException:
        for name in reversed(moved):
            place(app.parent/name,app/name)
        raise


def join(app):
    from components import place
    for name in placed(app):
        place(app.parent/name,app/name)
    (app/'.split_runtime').unlink()
