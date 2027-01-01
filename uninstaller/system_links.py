"""Maintain links from the Manager workspace to its known system files."""
import os
from pathlib import Path


_DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW


def _change(parent, parts, target, create, prune=True):
    name = parts[0]
    if len(parts) == 1:
        if create:
            try:
                os.symlink(str(target), name, dir_fd=parent)
            except FileExistsError:
                try:
                    existing = os.readlink(name, dir_fd=parent)
                except OSError:
                    existing = None
                if existing == str(target):
                    return False
                # A conflicting entry may belong to the user. Never replace it.
                raise FileExistsError("Conflicting Manager link: " + str(target))
            return True
        else:
            try:
                if os.readlink(name, dir_fd=parent) == str(target):
                    os.unlink(name, dir_fd=parent)
            except OSError:
                # A missing entry or an entry without our target may be user-owned.
                pass
        return

    created = False
    if create:
        try:
            os.mkdir(name, 0o755, dir_fd=parent)
            created = True
        except FileExistsError:
            pass
    try:
        child = os.open(name, _DIRECTORY, dir_fd=parent)
    except OSError:
        if create:
            raise
        return
    try:
        if created:
            os.fchmod(child, 0o755)
        changed = _change(child, parts[1:], target, create, prune)
    finally:
        os.close(child)
    if not create and prune:
        try:
            os.rmdir(name, dir_fd=parent)
        except OSError:
            pass

    return changed


def create(workspace, targets):
    root = os.open(str(workspace), _DIRECTORY)
    try:
        created_targets = []
        created = False
        try:
            os.mkdir('Link', 0o755, dir_fd=root)
            created = True
        except FileExistsError:
            pass
        try:
            link_dir = os.open('Link', _DIRECTORY, dir_fd=root)
            try:
                if created:
                    os.fchmod(link_dir, 0o755)
            finally:
                os.close(link_dir)
            for target in targets:
                if _change(root, ('Link', *Path(target).parts[1:]), target, True):
                    created_targets.append(target)
        except BaseException:
            for target in reversed(created_targets):
                _change(root, ('Link', *Path(target).parts[1:]), target, False, prune=False)
            raise
    finally:
        os.close(root)


def remove(workspace, targets):
    root = os.open(str(workspace), _DIRECTORY)
    try:
        for target in targets:
            _change(root, ('Link', *Path(target).parts[1:]), target, False)
    finally:
        os.close(root)
