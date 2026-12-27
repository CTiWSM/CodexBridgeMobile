"""Search and page positioning within the current shared selection only."""
import secrets,time,threading
from collections import OrderedDict
from native_bridge import BridgeFault,guid
from private_store import read,sha,stamp

class MessageSearch:
    def __init__(self,desk):
        self.desk=desk
        self.guard=threading.Lock()
        self.cursors=OrderedDict()
        self.hits=OrderedDict()
    def _put(self,table,obj):
        key=secrets.token_urlsafe(20)
        with self.guard:
            table[key]=(time.monotonic()+900,obj)
            while len(table)>1800:table.popitem(last=False)
        return key
    def _get(self,table,key):
        if not isinstance(key,str):raise BridgeFault('INVALID')
        with self.guard:item=table.get(key)
        if not item or item[0]<time.monotonic():raise BridgeFault('PAGE')
        return item[1]
    def search(self,query,tid,token,reader,authorized):
        if not isinstance(query,str) or not 1<=len(query.strip())<=128:raise BridgeFault('INVALID')
        term=query.strip()
        rev=stamp('threads.dat')
        choices=[guid(tid)] if tid else [r['id'] for r in read('threads.dat',[])]
        binding=(reader,rev,sha(term),tid)
        pos=0;cursor=None
        if token:
            stored,pos,cursor=self._get(self.cursors,token)
            if binding!=stored:raise BridgeFault('PAGE')
        results=[];deadline=time.monotonic()+4;scanned=0
        while pos<len(choices) and len(results)<36:
            if not authorized() or rev!=stamp('threads.dat'):raise BridgeFault('DENIED')
            thread=choices[pos]
            args=dict(threadId=thread,searchTerm=term,limit=min(10,36-len(results)))
            if cursor:args['cursor']=cursor
            with self.desk.serial:
                self.desk.allowed(thread)
                page=self.desk._rpc('thread/searchOccurrences',**args)
            scanned+=1
            for match in page.get('data',[]):
                text=match.get('snippet') or ''
                if not text or not match.get('turnId') or not match.get('itemId'):continue
                ref=self._put(self.hits,(reader,thread,rev,match['turnId'],match['itemId'],match.get('turnCursor')))
                results.append(dict(id=thread,hit=ref,snippet=text[:950],highlight=match.get('snippetMatchRange') or {}))
            nxt=page.get('nextCursor')
            if nxt and nxt!=cursor:cursor=nxt
            else:pos+=1;cursor=None
            if time.monotonic()>deadline or scanned>=24:break
        if not authorized() or rev!=stamp('threads.dat'):raise BridgeFault('DENIED')
        more=self._put(self.cursors,(binding,pos,cursor)) if pos<len(choices) else None
        return dict(hits=results,next=more)
    def locate(self,tid,hit,turn,reader,authorized):
        self.desk.allowed(tid);rev=stamp('threads.dat')
        cursor=None;item=None
        if hit:
            who,thread,old,turn,item,cursor=self._get(self.hits,hit)
            if (who,thread,old)!=(reader,tid,rev):raise BridgeFault('DENIED')
        if not isinstance(turn,str) or not turn or len(turn)>160:raise BridgeFault('INVALID')
        # A saved reading anchor can outlive an app-server cursor. Walk metadata only.
        if not cursor:
            for _ in range(80):
                if not authorized() or stamp('threads.dat')!=rev:raise BridgeFault('DENIED')
                args=dict(threadId=tid,limit=64,sortDirection='desc',itemsView='notLoaded',deferImages=True)
                if cursor:args['cursor']=cursor
                with self.desk.serial:page=self.desk._rpc('thread/turns/list',**args)
                rows=page['data']
                found=next((i for i,r in enumerate(rows) if r['id']==turn),None)
                if found is not None:
                    if found:
                        args['limit']=found
                        with self.desk.serial:cursor=self.desk._rpc('thread/turns/list',**args).get('nextCursor')
                    break
                nxt=page.get('nextCursor')
                if not nxt or nxt==cursor:raise BridgeFault('PAGE')
                cursor=nxt
            else:raise BridgeFault('PAGE')
        with self.desk.serial:
            if not authorized() or stamp('threads.dat')!=rev:raise BridgeFault('DENIED')
            token=None
            if cursor:
                token=secrets.token_hex(12);self.desk.pages[token]=(tid,rev,cursor)
            response=self.desk.fetch(tid,token)
            target=next((r for r in response['turns'] if r['id']==turn),None)
            if not target:raise BridgeFault('PAGE')
            if item and not any(m.get('item')==item for m in target['messages']):
                # A historical progress update may have been folded into its final answer.
                raw=self.desk._rpc('thread/items/read',threadId=tid,turnId=turn,itemIds=[item])
                values=raw.get('data',raw.get('items',[]))
                if isinstance(values,dict):values=values.values()
                for it in values:
                    if isinstance(it,dict) and 'item' in it:it=it['item']
                    if not isinstance(it,dict) or it.get('id')!=item:continue
                    if it.get('type')=='agentMessage' and it.get('phase') in ('partial_answer','commentary','final_answer') and it.get('text'):
                        target['messages'].append(dict(item=item,role='progress',text=it['text'][:160000]))
            if not authorized() or stamp('threads.dat')!=rev:raise BridgeFault('DENIED')
            return {**response,'anchor':turn,'item':item}
