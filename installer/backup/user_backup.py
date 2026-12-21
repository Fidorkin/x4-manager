"""Private, local backup and verified restoration of Manager data only."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid
import zipfile

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'update'))
import components as c

p=c.p
FORMAT='x4-user-backup-1'
LIMIT=256*1024*1024
COUNT=4096
META_LIMIT=4*1024*1024
CHUNK=131072
VERSION=re.compile(r'[0-9]+[.][0-9]+[.][0-9]+(?:-[a-z0-9.-]+)?')


def safe_dir(path,owner,device,private=False):
    st=path.lstat()
    if (path.resolve()!=path or not stat.S_ISDIR(st.st_mode)
            or st.st_uid!=owner or st.st_dev!=device or st.st_mode&0o022
            or (private and st.st_mode&0o077)):
        raise ValueError('Unsafe backup directory: '+str(path))
    return path


def mountpoints():
    with open('/proc/self/mountinfo',encoding='utf8') as stream:
        return [Path(re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),line.split()[4]))
                for line in stream]


def disk_scope(path,device,mounts,root):
    if (path.resolve()!=path or path.stat().st_dev!=device
            or any(m==path or path in m.parents or (root in m.parents and m in path.parents) for m in mounts)):
        raise ValueError('Linked or mounted data: '+str(path))


def component(folder,kind):
    data=p.read(folder/(kind+'.json'))
    uid,version=data['id'],data['version']
    match=p.IDENT.fullmatch(uid)
    if not match or match[2]!=kind or not VERSION.fullmatch(version) or len(version)>80:
        raise ValueError('Invalid component identity')
    return uid,version


def sources(app):
    """Include fixed, active, disabled and trashed component data by permanent ID."""
    result={'shared':(p.storage(app,'data'),{'kind':'shared'})}
    used=set()
    def add(folder,kind,token=None):
        uid,version=component(folder,kind)
        if uid in used:
            raise ValueError('Duplicate component ID in backup: '+uid)
        used.add(uid)
        data=folder/'data'
        if not data.exists() and not data.is_symlink():
            return
        prefix='trash/'+token if token else 'components/'+uid
        result[prefix]=(p.child(folder,'data'),dict(kind=kind,id=uid,version=version))
    modules=[p.fixed_page(app,k) for k in p.FIXED]+sorted(p.movable_entries(app))
    for module in modules:
        if module.name.startswith('.') or (module.name=='languages' and not (module/'module.json').is_file()):
            continue
        if module.is_symlink():
            raise ValueError('Linked module in backup scope')
        if not module.is_dir():
            continue
        if not (module/'module.json').is_file():
            if any(module.iterdir()):
                raise ValueError('Unidentified module: '+module.name)
            continue
        add(module,'module')
        for folder in sorted(module.iterdir()):
            if folder.name.startswith('.') or p.module_files(folder):
                continue
            if folder.is_symlink():
                raise ValueError('Linked extension in backup scope')
            if not folder.is_dir():
                continue
            if not (folder/'extension.json').is_file():
                if any(folder.iterdir()):
                    raise ValueError('Unidentified extension: '+folder.name)
                continue
            add(folder,'extension')
    for entry in sorted(p.storage(app,'trash').iterdir()):
        if not re.fullmatch('[a-f0-9]{32}',entry.name):
            raise ValueError('Unidentified trash entry: '+entry.name)
        _,_,folder,_=c.trash_entry(app,entry.name)
        add(folder,'extension',entry.name)
    return result


def normalized(name):
    if not isinstance(name,str) or not name or len(name.encode('utf8'))>1024 or '\\' in name:
        raise ValueError('Invalid user archive path')
    parts=name.split('/')
    if len(parts)>24 or any(part in ('','.','..') or any(ord(x)<32 for x in part) for part in parts):
        raise ValueError('Invalid user archive path')
    return name


def snapshot(app,device):
    result={}
    mounts=mountpoints()
    total=0
    count=0
    for prefix,(folder,meta) in sources(app).items():
        disk_scope(folder,device,mounts,app.parent)
        state=c.directory_state(folder)
        for rel,stamp in state.items():
            path=folder/rel
            st=path.lstat()
            if st.st_dev!=device or (stat.S_ISREG(st.st_mode) and st.st_nlink!=1):
                raise ValueError('Linked or mounted data: '+str(path))
            name=prefix if rel==Path('.') else prefix+'/'+rel.as_posix()
            normalized(name)
            total+=st.st_size if stat.S_ISREG(st.st_mode) else 0
            count+=1
            if total>LIMIT or count>COUNT:
                raise ValueError('User backup limit')
        result[prefix]=(folder,meta,state)
    return result,total


def zip_entry(name,directory=False):
    info=zipfile.ZipInfo(name+('/' if directory else ''))
    info.create_system=3
    info.external_attr=(0o40700 if directory else 0o100600)<<16
    info.compress_type=zipfile.ZIP_DEFLATED
    return info


def stamp(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


def copy_file(out,path,name,expected):
    digest=hashlib.sha256()
    size=0
    if path.resolve()!=path:
        raise ValueError('Unsafe data path')
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        st=os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or stamp(st)!=expected:
            raise ValueError('Data changed while backing up')
        with out.open(zip_entry(name),'w') as dest:
            for block in iter(lambda:stream.read(CHUNK),b''):
                size+=len(block)
                if size>expected[2]:
                    raise ValueError('Data changed while backing up')
                digest.update(block)
                dest.write(block)
        if size!=expected[2] or stamp(os.fstat(stream.fileno()))!=expected:
            raise ValueError('Data changed while backing up')
    return dict(size=size,sha256=digest.hexdigest())


def check_group(prefix,meta):
    if prefix=='shared' and meta=={'kind':'shared'}:
        return
    if not isinstance(meta,dict) or set(meta)!={'kind','id','version'}:
        raise ValueError('Invalid backup group')
    match=p.IDENT.fullmatch(meta['id'])
    if (not match or match[2]!=meta['kind'] or not VERSION.fullmatch(meta['version'])
            or len(meta['version'])>80):
        raise ValueError('Invalid backup identity')
    if prefix!='components/'+meta['id'] and not (meta['kind']=='extension' and re.fullmatch('trash/[a-f0-9]{32}',prefix)):
        raise ValueError('Invalid backup group path')


@contextmanager
def archive_open(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Unsafe user backup')
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>LIMIT+META_LIMIT+COUNT*2048:
            raise ValueError('Unsafe user backup')
        with zipfile.ZipFile(stream) as src:
            yield src
        if stamp(os.fstat(stream.fileno()))!=stamp(info):
            raise ValueError('Backup archive changed during verification')


def verify(path):
    with archive_open(path) as src:
        report,_=inspect(src)
    return report


def distinct_json(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError('Duplicate manifest key')
        result[key]=value
    return result


def inspect(src):
    items=src.infolist()
    if len(items)>COUNT+1 or len({i.filename for i in items})!=len(items):
        raise ValueError('Duplicate or excessive archive entries')
    meta=src.getinfo('manifest.json')
    if meta.file_size>META_LIMIT or not stat.S_ISREG(meta.external_attr>>16):
        raise ValueError('Invalid backup manifest')
    manifest=json.loads(src.read(meta),object_pairs_hook=distinct_json)
    if (not isinstance(manifest,dict) or set(manifest)!={'format','created','manager_version','groups','files','directories'}
            or manifest['format']!=FORMAT or not VERSION.fullmatch(manifest['manager_version'])
            or len(manifest['manager_version'])>80 or not isinstance(manifest['created'],str)):
        raise ValueError('Invalid user backup format')
    groups,files,dirs=manifest['groups'],manifest['files'],manifest['directories']
    if not isinstance(groups,dict) or not isinstance(files,dict) or not isinstance(dirs,list):
        raise ValueError('Invalid user backup manifest')
    if 'shared' not in groups or len(set(dirs))!=len(dirs) or set(files)&set(dirs):
        raise ValueError('Invalid backup contents')
    identities=[]
    for prefix,group in groups.items():
        check_group(normalized(prefix),group)
        if prefix not in dirs:
            raise ValueError('Missing backup group directory')
        if prefix!='shared':
            identities.append(group['id'])
    if len(identities)!=len(set(identities)):
        raise ValueError('Duplicate backup identities')
    expected={'manifest.json'}|set(files)|{name+'/' for name in dirs}
    for name in set(files)|set(dirs):
        normalized(name)
        group=next((prefix for prefix in groups if name==prefix or name.startswith(prefix+'/')),None)
        if group is None or (name!=group and name.rsplit('/',1)[0] not in dirs):
            raise ValueError('Missing backup directory')
    if expected!={i.filename for i in items}:
        raise ValueError('Backup contents differ from manifest')
    total=0
    for item in items:
        if item.filename=='manifest.json':
            continue
        name=normalized(item.filename.rstrip('/') if item.is_dir() else item.filename)
        if not any(name==prefix or name.startswith(prefix+'/') for prefix in groups):
            raise ValueError('Archive path outside user data')
        attrs=item.external_attr>>16
        if item.is_dir():
            if not stat.S_ISDIR(attrs) or item.file_size!=0:
                raise ValueError('Invalid archive directory')
            continue
        if not stat.S_ISREG(attrs):
            raise ValueError('Invalid archive file')
        record=files[name]
        total+=item.file_size
        if (total>LIMIT or set(record)!={'size','sha256'} or type(record['size']) is not int
                or item.file_size!=record['size'] or not re.fullmatch('[a-f0-9]{64}',record['sha256'])):
            raise ValueError('Invalid backup file record')
        digest=hashlib.sha256()
        with src.open(item) as stream:
            for block in iter(lambda:stream.read(CHUNK),b''):
                digest.update(block)
        if digest.hexdigest()!=record['sha256']:
            raise ValueError('Backup file checksum differs: '+name)
    return dict(format=FORMAT,groups=len(groups),files=len(files),bytes=total,manager_version=manifest['manager_version']), manifest

@contextmanager
def locked(app,recover=False):
    root=app.parent
    if app.name!='app' or os.geteuid()==0 or root.resolve()!=root:
        raise ValueError('Run as owner of installed Manager workspace')
    device=root.stat().st_dev
    safe_dir(root,os.geteuid(),device)
    safe_dir(app,os.geteuid(),device)
    fd=os.open(str(root),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        pending=root/'.x4-switch.json'
        if pending.is_symlink() or (pending.exists() and not recover):
            raise ValueError('Finish pending switch before backup or restore')
        temp=safe_dir(p.storage(app,'temp'),os.geteuid(),device)
        lock=os.open(str(temp/'.lock'),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield root,device
        finally:
            os.close(lock)
    finally:
        os.close(fd)


def backup_folder(root,device):
    parent=root/'backups'
    parent.mkdir(mode=0o700,exist_ok=True)
    safe_dir(parent,os.geteuid(),device)
    folder=parent/'user'
    folder.mkdir(mode=0o700,exist_ok=True)
    safe_dir(folder,os.geteuid(),device,private=True)
    disk_scope(folder,device,mountpoints(),root)
    return folder


def create(app):
    with locked(app) as (root,device):
        return create_locked(app,root,device)


def create_locked(app,root,device):
    before,total=snapshot(app,device)
    version=p.read(p.release_file(app,'build_info.json'))['installer_version']
    if not VERSION.fullmatch(version):
        raise ValueError('Invalid Manager version')
    folder=backup_folder(root,device)
    c.space(folder,total+META_LIMIT+COUNT*2048)
    name='user-backup.'+uuid.uuid4().hex
    final=folder/(name+'.zip')
    temp=folder/('.'+name+'.tmp')
    fd=os.open(str(temp),os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:
        files,dirs={},[]
        with os.fdopen(fd,'wb') as stream:
            with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as out:
                for prefix,(source,_,state) in sorted(before.items()):
                    for rel,expected in sorted(state.items(),key=lambda entry:str(entry[0])):
                        path=source/rel
                        key=prefix if rel==Path('.') else prefix+'/'+rel.as_posix()
                        if path.is_dir() and not path.is_symlink():
                            dirs.append(key)
                            out.writestr(zip_entry(key,True),b'')
                        else:
                            files[key]=copy_file(out,path,key,expected)
                manifest=dict(format=FORMAT,created=datetime.now(timezone.utc).isoformat(),
                              manager_version=version,groups={k:v[1] for k,v in before.items()},
                              files=files,directories=dirs)
                content=json.dumps(manifest,ensure_ascii=False,sort_keys=True).encode('utf8')
                if len(content)>META_LIMIT:
                    raise ValueError('Backup manifest is too large')
                out.writestr(zip_entry('manifest.json'),content)
            stream.flush()
            os.fsync(stream.fileno())
        if snapshot(app,device)!=(before,total):
            raise ValueError('User data changed during backup')
        report=verify(temp)
        # Publish only a fully verified archive, without overwriting an old backup.
        os.link(str(temp),str(final))
        temp.unlink()
        parent_fd=os.open(str(folder),os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
        return dict(report,path=str(final))
    finally:
        if temp.exists():
            temp.unlink()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--create',action='store_true')
    action.add_argument('--verify',type=Path)
    action.add_argument('--plan-restore',type=Path)
    action.add_argument('--restore',type=Path)
    action.add_argument('--recover',action='store_true')
    parser.add_argument('--select',action='append',help='restore only the selected source group; repeat as needed')
    parser.add_argument('--confirm',action='store_true',help='confirm data replacement')
    opt=parser.parse_args()
    try:
        if not opt.verify and c.APP!=Path('/home/mks/x4-manager/app'):
            raise ValueError('Run from the installed Manager')
        if opt.create:
            result=create(c.APP)
        elif opt.verify:
            result=verify(opt.verify)
        else:
            import user_restore
            if opt.plan_restore:
                result=user_restore.plan(c.APP,opt.plan_restore)
            elif opt.restore:
                if not opt.confirm:
                    raise ValueError('Use --plan-restore before confirming replacement with --confirm')
                result=user_restore.restore(c.APP,opt.restore,opt.select)
            else:
                result=user_restore.recover(c.APP)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,zipfile.BadZipFile) as error:
        parser.error(str(error))


if __name__=='__main__':
    main()
