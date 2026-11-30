// Executes the actual background entry with public Chrome API mocks; not real Chrome certification.
import {test} from 'node:test';
import assert from 'node:assert/strict';

test('actual worker restores saved setup, reads two pushes without a control page, no duplicate replay',async()=>{
 const real={chrome:globalThis.chrome,fetch:globalThis.fetch,WebSocket:globalThis.WebSocket,setInterval:globalThis.setInterval,setTimeout:globalThis.setTimeout};
 const local={connection:{base:'http://127.0.0.1:8000',token:'synthetic-connection'}};const session={};const sockets=[];const claims=new Set();const completed=[];let opens=0;const handlers={};
 class MockSocket{static OPEN=1;constructor(url){this.url=url;this.readyState=1;sockets.push(this);}send(msg){this.last=msg;}close(){this.readyState=3;this.onclose?.({code:1000});}}
 const area=data=>({get:async key=>key?{[key]:data[key]}:{...data},set:async values=>Object.assign(data,values),remove:async key=>delete data[key],clear:async()=>{for(const k of Object.keys(data))delete data[k];},setAccessLevel:async()=>{}});
 globalThis.chrome={storage:{local:area(local),session:area(session)},runtime:{id:'synthetic-extension',getURL:path=>'chrome-extension://synthetic-extension/'+path,onStartup:{addListener:fn=>handlers.startup=fn},onInstalled:{addListener:()=>{}},onMessage:{addListener:fn=>handlers.message=fn}},alarms:{create:()=>{},onAlarm:{addListener:()=>{}}},action:{setBadgeText:async()=>{}},permissions:{contains:async()=>true},tabs:{create:async()=>({id:++opens}),get:async()=>({url:'https://example.com/',status:'complete'})},scripting:{executeScript:async()=>[{result:{url:'https://example.com/',title:'fixture',text:'fixture',elements:[],captured_at:'now'}}]}};
 globalThis.WebSocket=MockSocket;globalThis.setInterval=()=>0;globalThis.setTimeout=()=>0;
 globalThis.fetch=async(url,options)=>{const id=url.match(/jobs\/([^/]+)/)?.[1];if(url.endsWith('/claim')){assert.ok(!claims.has(id));claims.add(id);}if(url.endsWith('/result'))completed.push(id);return {ok:true,json:async()=>({})};};
 const flush=async()=>{for(let i=0;i<15;i++)await new Promise(setImmediate);};
 try{
  await import('./background.js?worker-test');await flush();assert.equal(sockets.length,1);assert.ok(!sockets[0].url.includes('synthetic-connection'));
  sockets[0].onopen();assert.equal(JSON.parse(sockets[0].last).token,'synthetic-connection');
  const push=id=>sockets[0].onmessage({data:JSON.stringify({job:{id,url:'https://example.com/'},waiting:[]})});
  push('one');push('one');await flush();assert.equal(opens,1);assert.deepEqual(completed,['one']);
  push('two');await flush();assert.equal(opens,2);assert.deepEqual(completed,['one','two']);
  // Normal disconnect is transient, config is retained for automatic reconnect.
  sockets[0].onclose({code:1006});assert.equal(local.connection.token,'synthetic-connection');handlers.startup();await flush();assert.equal(sockets.length,2);
  sockets[1].onopen();sockets[1].onmessage({data:JSON.stringify({job:null,waiting:[]})});
  // Explicit server revocation clears extension setup rather than retrying invalid auth forever.
  sockets[1].onclose({code:4401});await flush();assert.equal(local.connection,undefined);
 }finally{Object.assign(globalThis,real);}
});
