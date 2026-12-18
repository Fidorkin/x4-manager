"""Create an editable, independent module or extension without registering any code."""
from pathlib import Path
import sys
import argparse

sys.path.insert(0,str(Path(__file__).resolve().parent))
from kit_paths import CORE
sys.path.insert(0,str(CORE))
import portable as p


def create(kind,path):
    path.mkdir()
    p.init(path,kind)
    if kind=='extension':
        (path/'data').mkdir()
        (path/'scripts').mkdir()
        for event in ('install','update','remove'):
            p.write(path/'scripts'/(event+'.json'),[])
        p.write(path/'languages/en.json',{'title':path.name,'description':'Edit languages/en.json to describe this extension.'})
        (path/'view.html').write_text('<!doctype html><meta charset="utf-8"><style>body{color:inherit;font:16px sans-serif}</style><main></main>')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('kind',choices=['module','extension'])
    parser.add_argument('directory',type=Path)
    opt=parser.parse_args()
    create(opt.kind,opt.directory)
