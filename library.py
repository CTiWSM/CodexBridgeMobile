"""The mobile catalog is metadata only. Project handles resolve exclusively on this PC."""
from pathlib import Path
import contextlib,os,threading,time,uuid
from private_store import HOME,read,write,sha,stamp
from native_bridge import BridgeFault,guid,select_item
from grant_store import save_grants

SOURCES=['cli','vscode','appServer','exec','unknown']
def clean_title(item):
    title=item.get('name') or item.get('title') or ''
    return ' '.join(title.split())[:110] or '未命名对话'

def local_dir(raw):
    if not isinstance(raw,str):return None
    if raw.startswith('\\\\?\\'):raw=raw[4:]
    p=Path(raw)
    if not p.is_absolute() or p.drive.startswith('\\') or len(p.parts)<2:return None
    try:
        if not p.is_dir():return None
        real=p.resolve(strict=True)
        if real.drive.startswith('\\') or len(real.parts)<2:return None
        return str(real)
    except (OSError,ValueError,RuntimeError):return None

def project_key(path):return sha(os.path.normcase(path))[:24]
def summary(row):
    path=row.get('cwd','')
    return dict(id=row['id'],title=row['title'],project=project_key(path) if path else '',
      folder=Path(path).name or '无项目',updated=row.get('updated',0))

def snapshot():
    for _ in range(3):
        rev=str(stamp('threads.dat'));rows=read('threads.dat',[])
        if rev==str(stamp('threads.dat')):return {'version':rev,'threads':[summary(row) for row in rows]}
    raise BridgeFault('CONFLICT')

class Library:
    def __init__(self,desktop):
        self.desktop=desktop
        self.serial=desktop.serial
        self.tree=None
        self.until=0
    def directory(self,refresh=False):
        with self.serial:
            if not refresh and self.tree and time.monotonic()<self.until:return self.tree
            rows={};projects={};seen=set()
            def add_dir(raw,project=None,name=None):
                key=os.path.normcase(raw or '')
                if key in seen:return
                seen.add(key)
                resolved=local_dir(raw)
                if not resolved:return
                pid=project_key(raw)
                projects[pid]=dict(id=pid,path=resolved,raw=raw,name=name or Path(resolved).name,projectId=project)
            try:
                cursor=None
                while True:
                    args={'limit':100}
                    if cursor:args['cursor']=cursor
                    page=self.desktop._rpc('project/list',**args)
                    for p in page.get('data',[]):
                        for root in p.get('roots',[]):
                            add_dir(root['path'],p.get('id'),p.get('name'))
                    if not page.get('nextCursor') or cursor==page.get('nextCursor'):break
                    cursor=page['nextCursor']
            except BridgeFault:pass
            cursor=None
            while True:
                args=dict(archived=False,currentAccountOnly=True,useStateDbOnly=True,sourceKinds=SOURCES,limit=100)
                if cursor:args['cursor']=cursor
                page=self.desktop._rpc('thread/list',**args)
                for item in page['data']:
                    if not main_thread(item):continue
                    try:r=select_item(item)
                    except BridgeFault:continue
                    r['title']=clean_title(item)
                    rows[r['id']]=r
                    add_dir(r['cwd'],item.get('projectId'))
                nxt=page.get('nextCursor')
                if not nxt:break
                if nxt==cursor:raise BridgeFault('PAGE')
                cursor=nxt
            for created in read('created.dat',{}).values():
                saved=created.get('empty')
                if saved and saved['id'] not in rows and time.time()-created['time']<7*86400:
                    # Empty threads have no first turn yet, so Codex omits them from thread/list.
                    try:
                        p=self.desktop._rpc('thread/read',threadId=saved['id'],includeTurns=False)['thread']
                        if (main_thread(p) and not p.get('preview') and saved['cwd']==p.get('cwd') and
                            not self.desktop._rpc('thread/turns/list',threadId=saved['id'],limit=1,itemsView='full',deferImages=True)['data']):
                            rows[saved['id']]=saved
                    except BridgeFault:continue
            self.tree=rows,projects
            self.until=time.monotonic()+15
            return self.tree
    def catalog(self,force=False):
        rows,projects=self.directory(force)
        return {**snapshot(),'catalog':[summary(v) for v in rows.values()],
           'projects':[dict(id=p['id'],name=p['name'],folder=' / '.join(Path(p['path']).parts[-2:])) for p in projects.values()]}
    def allowed_change(self,version,authorized):
        if not authorized():raise BridgeFault('DENIED')
        if not isinstance(version,str) or version!=str(stamp('threads.dat')):raise BridgeFault('CONFLICT')
        return {r['id']:r for r in read('threads.dat',[])}
    def change(self,action,ids,version,authorized):
        if action not in ('add','remove') or not isinstance(ids,list) or not (1<=len(ids)<=100):
            raise BridgeFault('INVALID')
        ids=list(dict.fromkeys(guid(t) for t in ids))
        with self.serial:
            rows=self.allowed_change(version,authorized)
            if action=='add':
                page=self.desktop._rpc('thread/list',archived=False,currentAccountOnly=True,useStateDbOnly=True,
                            sourceKinds=SOURCES,limit=100,includedThreadIds=ids)
                items={v['id']:v for v in page['data'] if main_thread(v)}
                own={x['id']:x for x in read('created.dat',{}).values() if x.get('id')}
                if set(items)!=set(ids):
                    missing=set(ids)-set(items)
                    if not missing.issubset(own):raise BridgeFault('DENIED')
                    blank,_=self.directory(True)
                    if not missing.issubset(blank):raise BridgeFault('DENIED')
                for tid in ids:
                    if tid in items:
                        row=select_item(items[tid]);row['title']=clean_title(items[tid])
                    else:row=blank[tid]
                    if tid in own:row['createdHere']=True
                    if tid not in rows:rows[tid]=row
            else:
                for tid in ids:rows.pop(tid,None)
            if not authorized():raise BridgeFault('DENIED')
            save_grants(list(rows.values()),version)
            self.desktop.cache.clear();self.desktop.pages.clear()
            return snapshot()
    def create(self,project,title,mid,version,authorized):
        if not isinstance(project,str) or not isinstance(title,str) or len(title)>100:raise BridgeFault('INVALID')
        guid(mid)
        with self.serial:
            if not authorized():raise BridgeFault('DENIED')
            history=read('created.dat',{})
            if mid in history:
                item=history[mid]
                if not item.get('id'):raise BridgeFault('CREATE_CHECK')
                self.desktop.allowed(item['id'])
                return {**snapshot(),'created':item['id']}
            rows=self.allowed_change(version,authorized)
            _,projects=self.directory(refresh=True)
            p=projects.get(project)
            if not p or local_dir(p['raw'])!=p['path']:raise BridgeFault('WORKSPACE')
            name=' '.join(title.split()) or '新对话 · '+time.strftime('%m-%d %H:%M')
            if not authorized():raise BridgeFault('DENIED')
            history[mid]={'time':int(time.time())}
            write('created.dat',history)
            args={'cwd':p['raw'],'ephemeral':False}
            if p['projectId']:args['projectId']=p['projectId']
            t=self.desktop._rpc('thread/start',**args)['thread']
            tid=guid(t.get('id'))
            if t.get('ephemeral') or local_dir(t.get('cwd'))!=p['path']:raise BridgeFault('WORKSPACE')
            row=select_item(t);row['title']=name;row['createdHere']=True
            history[mid].update(id=tid,empty=row);write('created.dat',history)
            try:self.desktop._rpc('thread/name/set',threadId=tid,name=name)
            except BridgeFault:pass
            self.desktop.hand_over(tid)
            if not authorized():raise BridgeFault('DENIED')
            save_grants([row,*rows.values()],version)
            self.tree=None
            return {**snapshot(),'created':tid}

def main_thread(item):
    return (isinstance(item,dict) and item.get('source') in SOURCES and not item.get('parentThreadId')
        and not item.get('attachedToThreadId') and not item.get('ephemeral') and not item.get('archived')
        and item.get('canAcceptDirectInput') is not False)
