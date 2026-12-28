"""Reconnect to an existing, certificate-verified board. Never deploy to the X3."""
import asyncio
import os
import threading
from launch import PORT, STATE, spawn_worker, spawn_planner, maintain_vps
from relay import host


async def tunnel(reader,writer):
    async def pipe(source,dest):
        try:
            while block:=await source.read(65536):
                dest.write(block)
                await dest.drain()
        finally:
            dest.close()
    try:
        address=(STATE/'direct.txt').read_text().strip()
        r,w=await asyncio.wait_for(asyncio.open_connection(address,PORT),3)
        await asyncio.gather(pipe(reader,w),pipe(r,writer),return_exceptions=True)
    except OSError:
        pass
    finally:
        writer.close()


async def attach(online,stop):
    while not stop.is_set():
        if not online():
            await asyncio.sleep(3)
            continue
        try:
            server=await asyncio.start_server(tunnel,'127.0.0.1',PORT)
        except OSError:
            # A manually started workbench takes precedence.
            await asyncio.sleep(6)
            continue
        shutdown=threading.Event()
        children={}
        receipts=threading.Thread(target=maintain_vps,args=(host(),shutdown),daemon=True)
        receipts.start()
        try:
            async with server:
                while online() and not stop.is_set():
                    for name,start in (('worker',spawn_worker),('planner',spawn_planner)):
                        if name=='planner' and not os.getenv('DEEPSEEK_API_KEY'):
                            continue
                        if name not in children or children[name].poll() is not None:
                            children[name]=start()
                    await asyncio.sleep(2)
        finally:
            shutdown.set()
            for p in children.values():
                if p.poll() is None:
                    p.terminate()
            await asyncio.to_thread(receipts.join,12)
