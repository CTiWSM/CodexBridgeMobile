"""Address hints for an enrolled Android route. No secret or pairing ticket is advertised."""
import contextlib
import re
import socket
import threading
import time

from networks import lan_address
from private_store import PORT, read, write, sha

TYPE='_codexbridge._tcp.local.'
HINTS='discovery-hints.dat'
LOCK=threading.Lock()
LIFETIME=24*3600


def tag(pin,host):
    return 'cbm-'+sha('dns-sd-v1|'+pin+'|'+host)[:24]


def enrolled(route):
    return route['enrolled']+':'+str(PORT)


def permitted(route,device_tag):
    epoch=read('login.dat',{}).get('epoch')
    return bool(epoch and any(re.fullmatch('[0-9a-f]{48}',r.get('androidId','')) and r.get('host')==enrolled(route) and
        r.get('expires',0)>time.time() and r.get('epoch')==epoch and sha('peer-v1|'+digest)==device_tag
        for digest,r in read('devices.dat',{}).items()))


def remember(route,peer,digest):
    """Record only a verified source address, never an address from a client header."""
    if route['kind']!='lan' or peer==route['address'] or not lan_address(peer,route['network']):return
    key=sha('peer-v1|'+digest)
    with LOCK:
        if not permitted(route,key):return
        now=int(time.time())
        hints=read(HINTS,{})
        label=route['enrolled']
        item=dict(peer=peer,server=route['address'],tag=key)
        prev=hints.get(label,{})
        if 0<=now-prev.get('when',0)<1800 and all(prev.get(k)==v for k,v in item.items()):return
        hints={k:v for k,v in hints.items() if 0<=now-v['when']<LIFETIME}
        hints[label]=dict(**item,when=now)
        write(HINTS,hints)


def recent(route,boot):
    if route['kind']!='lan':return
    with LOCK:
        hints=read(HINTS,{})
        label=route['enrolled']
        row=hints.get(label)
        if not row:return
        if not 0<=time.time()-row['when']<LIFETIME or not permitted(route,row['tag']):
            hints.pop(label);write(HINTS,hints);return
        if not boot and row['server']==route['address']:return
        if row['peer']!=route['address'] and lan_address(row['peer'],route['network']):return row['peer']


def advertise(routes,host,done):
    """IPv4 DNS-SD is optional. Discovery failures never block the TLS listener."""
    from zeroconf import IPVersion,ServiceInfo,Zeroconf
    handles=[]
    try:
        for addr,route in routes.items():
            if done.is_set():return
            if (route['kind']!='lan' or addr!=route.get('address') or route.get('enrolled') not in host['addresses']
                or not lan_address(addr,route['network'])):continue
            z=None
            try:
                z=Zeroconf(interfaces=[addr],ip_version=IPVersion.V4Only)
                record=ServiceInfo(TYPE,tag(host['pin'],enrolled(route))+'.'+TYPE,
                    addresses=[socket.inet_aton(addr)],server=host['name']+'.',port=PORT)
                z.register_service(record)
                handles.append((z,record,route))
            except Exception:
                if z:z.close()
        if not handles:return
        start=time.monotonic()
        broadcast=start+12
        while not done.is_set():
            now=time.monotonic()
            for z,record,route in handles:
                if done.is_set():break
                with contextlib.suppress(Exception):
                    if now>=broadcast:z.send(z.generate_service_broadcast(record,None))
                    peer=recent(route,boot=now-start<65)
                    if peer:z.send(z.generate_service_broadcast(record,None),addr=peer,port=5353)
            if now>=broadcast:broadcast=now+12
            done.wait(3.25)
    finally:
        for z,_,_ in handles:
            with contextlib.suppress(Exception):z.close()
