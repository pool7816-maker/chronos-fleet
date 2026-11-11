// Poll a small read-only marker. Financial writes remain explicit and forms stay mounted.
export function startRefreshPolling({read,refresh,currentKey,failed,
  document:doc=globalThis.document,window:win=globalThis.window,
  schedule=setTimeout,cancel=clearTimeout,interval=30000}) {
  let stopped=false,busy=false,timer;
  const controller=new AbortController();
  async function check() {
    if(stopped||busy||doc.visibilityState==='hidden'||win.navigator.onLine===false) return;
    busy=true;
    try {
      const marker=await read(controller.signal);
      if(!stopped && marker.key!==currentKey()) await refresh();
    } catch(error) {if(!stopped && error.name!=='AbortError') failed(error);}
    finally {busy=false;}
  }
  async function tick() {
    await check();
    if(!stopped) timer=schedule(tick,interval);
  }
  const resume=()=>{void check();};
  doc.addEventListener('visibilitychange',resume);
  win.addEventListener('focus',resume);
  win.addEventListener('online',resume);
  timer=schedule(tick,interval);
  return ()=>{stopped=true;cancel(timer);controller.abort();
    doc.removeEventListener('visibilitychange',resume);
    win.removeEventListener('focus',resume);win.removeEventListener('online',resume);};
}
