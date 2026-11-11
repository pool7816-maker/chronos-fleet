import test from 'node:test';
import assert from 'node:assert/strict';
import {startRefreshPolling} from '../src/refresh-polling.mjs';

function events(extra={}) {
  const listeners=new Map();
  return {...extra,addEventListener:(name,fn)=>listeners.set(name,fn),
    removeEventListener:(name)=>listeners.delete(name),emit:name=>listeners.get(name)?.()};
}
function setup(overrides={}) {
  const doc=events({visibilityState:'visible'}),win=events({navigator:{onLine:true}}),timers=new Map();
  let sequence=0,key='old',reads=0,refreshes=0,marker='old';
  const stop=startRefreshPolling({document:doc,window:win,schedule:fn=>{timers.set(++sequence,fn);return sequence;},
    cancel:id=>timers.delete(id),read:async()=>{reads++;return {key:marker};},
    currentKey:()=>key,refresh:async()=>{refreshes++;key=marker;},failed:()=>{key=null;},...overrides});
  return {doc,win,stop,timers,get reads(){return reads;},get refreshes(){return refreshes;},set marker(value){marker=value;},
    async tick(){const [id,fn]=timers.entries().next().value;timers.delete(id);await fn();}};
}

test('only a new publication triggers a full read, unchanged markers retain form state',async()=>{
  const x=setup();await x.tick();assert.equal(x.refreshes,0);
  x.marker='new';await x.tick();assert.equal(x.refreshes,1);
  await x.tick();assert.equal(x.refreshes,1);assert.equal(x.reads,3);x.stop();
});

test('hidden and offline tabs suspend reads and cleanup stops timers',async()=>{
  const x=setup();x.doc.visibilityState='hidden';await x.tick();assert.equal(x.reads,0);
  x.doc.visibilityState='visible';x.win.navigator.onLine=false;await x.tick();assert.equal(x.reads,0);
  x.win.navigator.onLine=true;await x.tick();assert.equal(x.reads,1);
  x.stop();assert.equal(x.timers.size,0);x.win.emit('online');assert.equal(x.reads,1);
});

test('returning to the tab checks immediately and never overlaps a slow request',async()=>{
  let resolve,reads=0;
  const x=setup({read:()=>{reads++;return new Promise(done=>{resolve=done;});}});
  x.win.emit('focus');x.win.emit('online');x.doc.emit('visibilitychange');
  assert.equal(reads,1);resolve({key:'old'});await new Promise(setImmediate);x.stop();
});

test('unmount aborts a pending read and suppresses its late result',async()=>{
  let resolve,signal,refreshes=0;
  const x=setup({read:value=>{signal=value;return new Promise(done=>{resolve=done;});},refresh:()=>{refreshes++;}});
  x.win.emit('focus');x.stop();assert.equal(signal.aborted,true);
  resolve({key:'changed'});await new Promise(setImmediate);assert.equal(refreshes,0);
});

test('a failed check is reported and a subsequent successful check can recover',async()=>{
  let failed=0,attempt=0;
  const x=setup({read:async()=>{if(++attempt===1)throw new Error('unavailable');return {key:'changed'};},failed:()=>failed++});
  await x.tick();assert.equal(failed,1);assert.equal(x.refreshes,0);
  await x.tick();assert.equal(x.refreshes,1);x.stop();
});
