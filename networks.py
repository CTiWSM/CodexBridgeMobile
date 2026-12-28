"""Only explicitly selected, currently attached IPv4 networks may listen."""
import ipaddress as ip
import json, os, socket, subprocess
from pathlib import Path
import psutil
from private_store import read,sha

LAN=tuple(map(ip.ip_network,("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))
TAIL=ip.ip_network('100.64.0.0/10')

def run(cmd):
    return subprocess.check_output(cmd,timeout=16,creationflags=subprocess.CREATE_NO_WINDOW,
               stderr=subprocess.DEVNULL).decode('utf-8-sig').strip()

def detect():
    script=r"""[Console]::OutputEncoding=[Text.Encoding]::UTF8
    @(Get-NetConnectionProfile | ForEach-Object {
      $p=$_
      $a=Get-NetAdapter -InterfaceIndex $p.InterfaceIndex -ErrorAction SilentlyContinue
      if($a.HardwareInterface -and $a.Status -eq 'Up'){
        [pscustomobject]@{guid=[string]$a.InterfaceGuid;alias=$p.InterfaceAlias;profile=$p.Name}
      }
    }) | ConvertTo-Json -Compress"""
    system=Path(os.environ["SystemRoot"])/'System32'
    shell=system/'WindowsPowerShell/v1.0/powershell.exe'
    try:physical=json.loads(run([shell,'-NoProfile','-NonInteractive','-Command',script]) or '[]')
    except Exception:physical=[]
    if isinstance(physical,dict):physical=[physical]
    interfaces=psutil.net_if_addrs()
    candidates=[]
    for nic in physical:
        for x in interfaces.get(nic['alias'],[]):
            if x.family!=socket.AF_INET or not x.netmask:continue
            a=ip.ip_interface(x.address+'/'+x.netmask)
            if not any(a.ip in block for block in LAN) or a.network.prefixlen<8:continue
            candidates.append(dict(kind='lan',address=x.address,network=str(a.network),
                     alias=nic['alias'],label=str(nic['profile'])[:36],
                     identity=sha(nic['guid']+'|'+nic['profile'])))
    cli=Path(os.environ['ProgramFiles'])/'Tailscale'/'tailscale.exe'
    if cli.is_file() and 'Tailscale' in interfaces:
        try:
            state=json.loads(run([cli,'status','--json']))
            me=state['Self']
            addr=next(i for i in me['TailscaleIPs'] if ip.ip_address(i) in TAIL)
            if state['BackendState']=='Running' and me.get('Online') and not me.get('Expired'):
                for peer in (state.get('Peer') or {}).values():
                    if peer.get('OS','').lower()!='android' or not peer.get('ID') or peer.get('Expired'):continue
                    for a in peer['TailscaleIPs']:
                        if ip.ip_address(a) in TAIL:
                            candidates.append(dict(kind='tailscale',address=addr,network=a+'/32',
                                alias='Tailscale',label='Tailscale · '+peer.get('HostName','Android')[:24],
                                identity=sha(me['ID']+'|'+peer['ID'])))
        except Exception:pass
    return candidates

def lan_address(address,network):
    try:
        subnet=ip.IPv4Network(network)
        value=ip.IPv4Address(address)
        return (8<=subnet.prefixlen<=30 and any(subnet.subnet_of(block) for block in LAN)
                and value in subnet and value not in (subnet.network_address,subnet.broadcast_address))
    except (ValueError,TypeError):return False

def active(saved,found):
    """Keep the original pairing address. Follow DHCP only on a unique, approved physical subnet."""
    result={}
    fields=('identity','kind','network','alias')
    for target in saved:
        if not all(target.get(k) for k in fields) or target['kind'] not in ('lan','tailscale'):continue
        matches=[net for net in found if all(net.get(k)==target[k] for k in fields)]
        fixed=[net for net in matches if net['address']==target['address']]
        if len(fixed)==1:net=fixed[0]
        elif (target['kind']=='lan' and len(matches)==1 and
              sum(all(r.get(k)==target[k] for k in fields) for r in saved)==1 and
              lan_address(target['address'],target['network']) and
              lan_address(matches[0]['address'],target['network'])):net=matches[0]
        else:continue
        if sum(r['address']==net['address'] for r in found if r['kind']=='lan')>1:continue
        result[net['address']]=dict(net,label=target['label'],enrolled=target['address'])
    return result

def addresses():
    return active(read('networks.dat',[]),detect())

def still_bound(routes):
    adapters=psutil.net_if_addrs()
    return all(any(x.address==a and x.family==socket.AF_INET and (d['kind']=='tailscale' or
        x.netmask and str(ip.ip_interface(a+'/'+x.netmask).network)==d['network'])
        for x in adapters.get(d['alias'],[])) for a,d in routes.items())
