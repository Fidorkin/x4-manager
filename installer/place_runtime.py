"""Place versioned runtime directories beside app on clean installations."""

LEGACY = ('api','adapter')
DIAGNOSTIC_LAYOUT = LEGACY + ('printer_data',)
SERVICE_DIRECTORIES = ('installer','updater','uninstaller')
DIRECTORIES = DIAGNOSTIC_LAYOUT + SERVICE_DIRECTORIES
MARKER = 'printer_data\n'
SERVICE_MARKER = MARKER+'services\n'
STATE_MARKER = SERVICE_MARKER+'state\n'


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
        return DIAGNOSTIC_LAYOUT
    if content in (SERVICE_MARKER,STATE_MARKER):
        return DIRECTORIES
    raise ValueError('Unknown runtime layout')


def split(app, directories=DIRECTORIES, relocate_state=True):
    from components import place
    from portable import STATE_FILES
    if directories not in (LEGACY,DIAGNOSTIC_LAYOUT,DIRECTORIES):
        raise ValueError('Unknown runtime layout')
    relocate_state = relocate_state and directories==DIRECTORIES
    moved = []
    state_moved = []
    try:
        for name in directories:
            source = app/name
            if source.is_symlink() or not source.is_dir():
                raise ValueError('Missing runtime directory: '+name)
            place(source,app.parent/name)
            moved.append(name)
        if relocate_state:
            for name,directory in STATE_FILES.items():
                source=app/name
                if source.is_symlink() or (source.exists() and not source.is_file()):
                    raise ValueError('Unsafe state file: '+name)
                if source.is_file():
                    target=app.parent/directory/name
                    place(source,target)
                    state_moved.append((source,target))
        with (app/'.split_runtime').open('x') as out:
            out.write(STATE_MARKER if relocate_state else SERVICE_MARKER if directories==DIRECTORIES
                      else MARKER if directories==DIAGNOSTIC_LAYOUT else '')
    except BaseException:
        for source,target in reversed(state_moved):
            place(target,source)
        for name in reversed(moved):
            place(app.parent/name,app/name)
        raise


def join(app):
    from components import place
    from portable import STATE_FILES,state_layout,state_file
    if state_layout(app):
        for name in STATE_FILES:
            source=state_file(app,name)
            if source.is_symlink() or (source.exists() and not source.is_file()):
                raise ValueError('Unsafe state file: '+name)
            if source.is_file():
                place(source,app/name)
    for name in placed(app):
        place(app.parent/name,app/name)
    (app/'.split_runtime').unlink()
