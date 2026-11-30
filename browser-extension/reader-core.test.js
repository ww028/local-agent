import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {readOwnedTab,openAndRead,originPattern,extractVisible} from './reader-core.js';

test('minimal permissions with no cookie/debugger/storage bridge',()=>{
 const m=JSON.parse(readFileSync(new URL('manifest.json',import.meta.url)));
 assert.deepEqual(m.permissions,['scripting','storage','alarms']);
 assert.equal(m.background.service_worker,'background.js');
 assert.ok(!m.host_permissions.includes('<all_urls>'));
 assert.equal(m.manifest_version,3);
 const core=readFileSync(new URL('reader-core.js',import.meta.url),'utf8');
 assert.ok(!/document\.cookie|localStorage|sessionStorage|\.click\(|\.submit\(|eval\(/.test(core));
});
test('host request is explicit and rejects credentials',()=>{
 assert.equal(originPattern('https://example.com:8443/a'),'https://example.com/*');
 assert.throws(()=>originPattern('https://user:secret@example.com'));
 assert.throws(()=>originPattern('file:///tmp/test'));
});
test('claim precedes one new tab; duplicate claim never opens',async()=>{
 const calls=[];const api={tabs:{create:async()=>{calls.push('create');return{id:5};},get:async()=>({url:'https://example.com/',status:'complete'})},scripting:{executeScript:async()=>[{result:{text:'hello'}}]}};
 const j={id:'one',url:'https://example.com/'};
 const r=await openAndRead(api,j,async()=>calls.push('claim'));
 assert.deepEqual(calls,['claim','create']);assert.equal(r.status,'completed');
 await assert.rejects(openAndRead(api,j,async()=>{throw Error('already claimed');}));
 assert.deepEqual(calls,['claim','create']);
});
test('cross-origin redirects never inject or return content',async()=>{
 let injected=false;const api={tabs:{get:async()=>({url:'https://other.example/',status:'complete'})},scripting:{executeScript:async()=>{injected=true;}}};
 assert.equal((await readOwnedTab(api,{url:'https://example.com'},5)).status,'awaiting_user');assert.equal(injected,false);
});
test('navigation during extraction discards snapshot',async()=>{
 let read=0;const api={tabs:{get:async()=>({url:++read===1?'https://example.com/':'https://other.example/',status:'complete'})},scripting:{executeScript:async()=>[{result:{text:'discard'}}]}};
 assert.equal((await readOwnedTab(api,{url:'https://example.com'},5)).status,'awaiting_user');
});
test('auth and empty page are not completed',async()=>{
 const api={tabs:{get:async()=>({url:'https://example.com/',status:'complete'})},scripting:{executeScript:async()=>[{result:{blocked:'auth'}}]}};
 assert.equal((await readOwnedTab(api,{url:'https://example.com'},5)).status,'awaiting_user');
 api.scripting.executeScript=async()=>[{result:{text:''}}];
 assert.equal((await readOwnedTab(api,{url:'https://example.com'},5)).status,'failed');
});
test('extractor synthetic DOM excludes inputs hidden text and bounds output',async()=>{
 const realTimeout=globalThis.setTimeout;
 const make=(tag,hidden=false)=>({parentElement:null,tagName:tag,getClientRects:()=>hidden?[]:[{}],closest:selector=>hidden||tag==='INPUT'?{}:null});
 const normal=make('P'),hidden=make('P',true),input=make('INPUT');
 const nodes=[{parentElement:normal,textContent:'Hello user@example.com'},{parentElement:hidden,textContent:'hidden-secret'},{parentElement:input,textContent:'password-secret'},{parentElement:normal,textContent:'x'.repeat(22000)}];
 globalThis.location={href:'https://example.com/?token=x',origin:'https://example.com'};
 globalThis.NodeFilter={SHOW_TEXT:4};globalThis.getComputedStyle=()=>({display:'block',visibility:'visible',opacity:'1'});
 globalThis.document={title:'Fixture',body:{},querySelectorAll:()=>[],createTreeWalker:()=>{let i=0;return{nextNode:()=>nodes[i++]||null};}};
 globalThis.setTimeout=fn=>{fn();return 0;};
 try{const r=await extractVisible('https://example.com');assert.equal(r.url,'https://example.com/');assert.ok(r.text.includes('[邮箱已掩码]'));assert.ok(!r.text.includes('secret'));assert.ok(r.text.length<=20000);assert.equal(r.truncated,true);}finally{globalThis.setTimeout=realTimeout;delete globalThis.document;delete globalThis.location;delete globalThis.NodeFilter;delete globalThis.getComputedStyle;}
});
