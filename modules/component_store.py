"""Download and manage independently versioned module and extension packages."""
import hashlib, json, os, re, shutil, stat, tempfile, zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, ProxyHandler
from modules import network_settings, public_api

ROOT = Path(__file__).resolve().parent.parent / "config" / "components"
MAX_PACKAGE, MAX_EXPANDED, MAX_FILES = 8*1024*1024, 16*1024*1024, 100
IDENT = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
ALLOWED = {".html",".css",".js",".json",".svg",".png",".webp",".woff2",".txt"}
CDN = {"release-assets.githubusercontent.com","objects.githubusercontent.com"}

class ComponentError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def _safe_id(value): return isinstance(value,str) and IDENT.fullmatch(value) is not None

def _safe_url(value):
    try:
        u=urlsplit(value)
        return (u.scheme=="https" and u.hostname=="github.com" and not u.username and not u.password
                and not u.port and not u.query and not u.fragment
                and re.fullmatch(r"/Fidorkin/x4-admin/releases/download/[^/]+/[^/]+\.zip",u.path,re.I))
    except (TypeError,ValueError): return False

def _current(component_id,version,digest):
    if not network_settings.load_settings()["online"]: raise ComponentError("offline",403)
    catalog=public_api.get_components()
    if not catalog["enabled"]: raise ComponentError("component_catalog_disabled",409)
    for item in catalog["items"]:
        if item["id"]==component_id:
            release=next((r for r in item["history"] if r["version"]==version),None)
            if not release or release["sha256"]!=digest: raise ComponentError("component_changed",409)
            if not _safe_url(release["url"]) or release["size_bytes"]>MAX_PACKAGE:
                raise ComponentError("component_package_unavailable",409)
            return item,release
    raise ComponentError("component_unavailable",404)

def _download(url,path,size,digest):
    opener=build_opener(ProxyHandler({}),NoRedirect())
    for _ in range(3):
        try:
            response=opener.open(Request(url,headers={"Accept-Encoding":"identity","User-Agent":"X4-Manager"}),timeout=5); break
        except HTTPError as exc:
            with exc:
                if exc.code not in (301,302,303,307,308) or urlsplit(url).hostname!="github.com":
                    raise ComponentError("component_download_failed",502)
                target=exc.headers.get("Location","")
            try:
                u=urlsplit(target)
                if u.scheme!="https" or u.hostname not in CDN or u.username or u.password or u.port or not u.query or len(target)>8192:
                    raise ComponentError("component_download_failed",502)
            except ValueError: raise ComponentError("component_download_failed",502)
            url=target
    else: raise ComponentError("component_download_failed",502)
    sha,count=hashlib.sha256(),0
    try:
        with response,path.open("xb") as out:
            if response.status!=200 or response.headers.get("Content-Encoding","identity").lower()!="identity":
                raise ComponentError("component_download_failed",502)
            length=response.headers.get("Content-Length")
            if length is not None and length!=str(size): raise ComponentError("component_integrity",409)
            while True:
                chunk=response.read(65536)
                if not chunk: break
                count+=len(chunk)
                if count>size: raise ComponentError("component_integrity",409)
                sha.update(chunk);out.write(chunk)
            out.flush();os.fsync(out.fileno())
    except (OSError,URLError,ValueError): raise ComponentError("component_download_failed",502)
    if count!=size or sha.hexdigest()!=digest: raise ComponentError("component_integrity",409)

def _manifest(path,component,version):
    try:
        with zipfile.ZipFile(path) as archive:
            members=archive.infolist()
            if not 1<=len(members)<=MAX_FILES+1: raise ValueError()
            entries={};total=0
            for info in members:
                name=info.filename;p=Path(name);mode=info.external_attr>>16
                if (not name or name in entries or p.is_absolute() or "\\" in name
                    or any(x in ("",".","..") for x in name.split("/")) or (mode and stat.S_ISLNK(mode))
                    or info.is_dir() or p.suffix.lower() not in ALLOWED or info.file_size>MAX_EXPANDED):
                    raise ValueError()
                total+=info.file_size
                if total>MAX_EXPANDED or (info.compress_size==0 and info.file_size) or (
                    info.compress_size and info.file_size>info.compress_size*100): raise ValueError()
                entries[name]=info
            m_info=entries.get("manifest.json")
            if not m_info or m_info.file_size>65536: raise ValueError()
            manifest=json.loads(archive.read(m_info).decode("utf-8"))
            files=manifest.get("files")
            if (manifest.get("schema")!=1 or manifest.get("id")!=component["id"]
                or manifest.get("kind")!=component["kind"] or manifest.get("module_id")!=component.get("module_id")
                or manifest.get("version")!=version or not isinstance(files,list) or not 1<=len(files)<=MAX_FILES):
                raise ValueError()
            declared={}
            for f in files:
                name,digest,size=f.get("path"),f.get("sha256"),f.get("size_bytes")
                p=Path(name) if isinstance(name,str) else Path("/")
                if (not isinstance(name,str) or name=="manifest.json" or p.is_absolute() or "\\" in name
                    or any(x in ("",".","..") for x in name.split("/")) or p.suffix.lower() not in ALLOWED
                    or not isinstance(digest,str) or not public_api.SHA256.fullmatch(digest)
                    or type(size) is not int or size<0 or size>MAX_EXPANDED or name in declared): raise ValueError()
                declared[name]=(digest,size)
            if set(entries)!=set(declared)|{"manifest.json"}: raise ValueError()
            for name,(digest,size) in declared.items():
                if entries[name].file_size!=size or hashlib.sha256(archive.read(entries[name])).hexdigest()!=digest:
                    raise ValueError()
            return manifest
    except (OSError,zipfile.BadZipFile,UnicodeError,ValueError,TypeError,KeyError,AttributeError):
        raise ComponentError("component_manifest_invalid",409)

def _record(path):
    try:
        if path.is_symlink() or not path.is_dir(): raise ValueError()
        data=json.loads((path/"state.json").read_text(encoding="utf-8"))
        if (not _safe_id(data["id"]) or data["kind"] not in ("module","extension")
            or (data["kind"]=="extension" and not _safe_id(data.get("module_id")))
            or type(data.get("enabled")) is not bool or not public_api.VERSION.fullmatch(data["version"])):
            raise ValueError()
        return data
    except (OSError,ValueError,KeyError,TypeError): raise ComponentError("component_integrity",409)

def inventory():
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True);items=[]
    for path in sorted(ROOT.iterdir()):
        if path.name.startswith(".") or path.name.endswith(".staged"): continue
        try: items.append(_record(path))
        except ComponentError: items.append({"id":path.name,"damaged":True})
    return {"items":items}

def change(data):
    if not isinstance(data,dict): raise ComponentError("invalid_settings")
    action=data.get("action")
    if action=="stage":
        cid,version,digest=data.get("id"),data.get("version"),data.get("sha256")
        if not _safe_id(cid) or not isinstance(version,str) or not public_api.VERSION.fullmatch(version) or not isinstance(digest,str) or not public_api.SHA256.fullmatch(digest):
            raise ComponentError("invalid_settings")
        component,release=_current(cid,version,digest);ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
        if shutil.disk_usage(ROOT).free<MAX_PACKAGE+32*1024*1024: raise ComponentError("component_space",507)
        temp=Path(tempfile.mkdtemp(prefix=".incoming-",dir=ROOT))
        try:
            _download(release["url"],temp/"package.zip",release["size_bytes"],digest)
            manifest=_manifest(temp/"package.zip",component,version)
            state={"id":cid,"kind":component["kind"],"module_id":component.get("module_id"),"version":version,
                   "sha256":digest,"name":component["name"],"manifest":manifest,"enabled":True}
            (temp/"state.json").write_text(json.dumps(state,ensure_ascii=False),encoding="utf-8")
            final=ROOT/(cid+".staged")
            if final.is_symlink(): raise ComponentError("component_integrity",409)
            if final.exists(): shutil.rmtree(final)
            os.replace(temp,final);return {**state,"staged":True}
        finally:
            if temp.exists(): shutil.rmtree(temp)
    cid=data.get("id")
    if not _safe_id(cid): raise ComponentError("invalid_settings")
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True);staged=ROOT/(cid+".staged")
    if action=="install":
        if staged.is_symlink() or not staged.is_dir(): raise ComponentError("component_unavailable",404)
        item=_record(staged)
        package=staged/"package.zip"
        try:
            st=package.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_size>MAX_PACKAGE:
                raise ValueError()
            digest=hashlib.sha256(package.read_bytes()).hexdigest()
            manifest=_manifest(package,{"id":item["id"],"kind":item["kind"],
                                        "module_id":item.get("module_id")},item["version"])
            if digest!=item["sha256"] or manifest!=item.get("manifest"):
                raise ValueError()
        except (OSError,ValueError):
            raise ComponentError("component_integrity",409)
        if item["kind"]=="extension":
            parent=ROOT/item["module_id"]
            if parent.is_symlink() or not parent.is_dir() or _record(parent)["kind"]!="module":
                raise ComponentError("component_parent_required",409)
        target=ROOT/cid
        if target.is_symlink(): raise ComponentError("component_integrity",409)
        if target.exists(): shutil.rmtree(target)
        os.replace(staged,target);return _record(target)
    path=ROOT/cid;item=_record(path)
    if action in ("enable","disable"):
        item["enabled"]=action=="enable"
        (path/"state.json").write_text(json.dumps(item,ensure_ascii=False),encoding="utf-8")
        return item
    if action=="remove":
        if item["kind"]=="module":
            for child in ROOT.iterdir():
                if child.name.endswith(".staged") or child.is_symlink() or not child.is_dir(): continue
                try: other=_record(child)
                except ComponentError: continue
                if other.get("kind")=="extension" and other.get("module_id")==cid:
                    raise ComponentError("remove_extensions_first",409)
        shutil.rmtree(path);return {"removed":True,"id":cid}
    raise ComponentError("invalid_settings")
