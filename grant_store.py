"""Cross-process optimistic update for the Windows picker and logged-in mobile clients."""
from private_store import HOME,write,stamp,read

def save_grants(items,expected):
    import msvcrt
    from native_bridge import BridgeFault
    with (HOME/'selection.lock').open('a+b') as file:
        file.seek(0)
        msvcrt.locking(file.fileno(),msvcrt.LK_LOCK,1)
        try:
            if str(stamp('threads.dat'))!=str(expected):raise BridgeFault('CONFLICT')
            old=read('threads.dat',[])
            if items==old:return
            write('threads.dat',items)
            write('shared-selection.dat',dict(version=str(stamp('threads.dat'))))
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)
