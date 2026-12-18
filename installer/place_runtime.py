"""Place versioned runtime directories beside app on clean installations."""

LEGACY = ('api','adapter')
DIAGNOSTIC_LAYOUT = LEGACY + ('printer_data',)
SERVICE_DIRECTORIES = ('installer','updater','uninstaller')
DIRECTORIES = DIAGNOSTIC_LAYOUT + SERVICE_DIRECTORIES
STORAGE_DIRECTORIES = ('data','logs','temp','trash','backups/components')
STORAGE_LAYOUT = DIRECTORIES + STORAGE_DIRECTORIES
MARKER = 'printer_data\n'
SERVICE_MARKER = MARKER+'services\n'
STATE_MARKER = SERVICE_MARKER+'state\n'
STORAGE_MARKER = STATE_MARKER+'storage\n'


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
    if content == STORAGE_MARKER:
        return STORAGE_LAYOUT
    if content in (SERVICE_MARKER,STATE_MARKER):
        return DIRECTORIES
    raise ValueError('Unknown runtime layout')


def split(app, directories=STORAGE_LAYOUT, relocate_state=True):
    from components import place
    from portable import STATE_FILES
    if directories not in (LEGACY,DIAGNOSTIC_LAYOUT,DIRECTORIES,STORAGE_LAYOUT):
        raise ValueError('Unknown runtime layout')
    relocate_state = relocate_state and directories in (DIRECTORIES,STORAGE_LAYOUT)
    if directories==STORAGE_LAYOUT and not relocate_state:
        raise ValueError('Storage layout requires separate state')
    moved = []
    state_moved = []
    backup_parent = None
    try:
        for name in directories:
            source = app/('backups' if name=='backups/components' else name)
            if name=='backups/components':
                parent=app.parent/'backups'
                if parent.exists() or parent.is_symlink():
                    if parent.is_symlink() or not parent.is_dir():
                        raise ValueError('Unsafe backup container')
                else:
                    parent.mkdir(mode=0o700)
                    backup_parent=parent
            if source.is_symlink() or not source.is_dir():
                raise ValueError('Missing runtime directory: '+name)
            target=app.parent/name
            place(source,target)
            moved.append((source,target))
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
            out.write(STORAGE_MARKER if directories==STORAGE_LAYOUT else STATE_MARKER if relocate_state else SERVICE_MARKER if directories==DIRECTORIES
                      else MARKER if directories==DIAGNOSTIC_LAYOUT else '')
    except BaseException:
        for source,target in reversed(state_moved):
            place(target,source)
        for source,target in reversed(moved):
            place(target,source)
        if backup_parent is not None:
            backup_parent.rmdir()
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
    directories=placed(app)
    for name in directories:
        place(app.parent/name,app/('backups' if name=='backups/components' else name))
    if 'backups/components' in directories:
        parent=app.parent/'backups'
        if not any(parent.iterdir()):
            parent.rmdir()
    (app/'.split_runtime').unlink()
