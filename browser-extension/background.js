import {openAndRead,readOwnedTab,originPattern} from './reader-core.js';
import {localBase,WorkGate} from './background-core.js';
let config=null,ws=null,retryTimer=null,heartbeat=null,lastWaiting=[],state='未配对',connecting=false,epoch=0;
const gate=new WorkGate();
async function request(path,body){
 if(!config)throw Error('未配对');
 const res=await fetch(config.base+'/api/browser/bridge/'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+config.token},...(body===undefined?{}:{body:JSON.stringify(body)}),signal:AbortSignal.timeout(10000)});
 if(!res.ok)throw Error('连接或任务失效（'+res.status+'）');return res.json();
}
function badge(text){chrome.action.setBadgeText({text}).catch(()=>{});}
async function rememberOwned(job,tabId){await chrome.storage.session.set({['owned_'+job.id]:{job,tabId}});}
async function execute(job){
 const version=epoch;
 return gate.run(job.id,async()=>{
  try{
   if(!await chrome.permissions.contains({origins:[originPattern(job.url)]})){
    await request('jobs/'+job.id+'/permission',{});state='首次站点待授权';badge('!');return;
   }
   const output=await openAndRead(chrome,job,async id=>{
    await request('jobs/'+id+'/claim',{});
    if(version!==epoch)throw Error('连接已撤销');
   });
   if(version!==epoch)return;
   const {tabId,...result}=output;
   if(result.status==='awaiting_user')await rememberOwned({...job,url:new URL(job.url).origin+new URL(job.url).pathname},output.tabId);
   await request('jobs/'+job.id+'/result',result);
   state=result.status==='completed'?'已连接 · 最近读取完成':'需人工处理';
   if(result.status==='awaiting_user')badge('!');
  }catch{state='读取未完成，不自动重放；请回工作台检查';}
 });
}
function schedule(){clearTimeout(retryTimer);if(config)retryTimer=setTimeout(connect,1500);}
async function connect(){
 if(!config||connecting||ws)return;connecting=true;
 try{
  const socket=new WebSocket(config.base.replace(/^http:/,'ws:')+'/api/browser/bridge/socket');ws=socket;
  socket.onopen=()=>{socket.send(JSON.stringify({token:config.token}));state='正在验证连接';heartbeat=setInterval(()=>{if(socket.readyState===WebSocket.OPEN)socket.send('ping');},20000);};
  socket.onmessage=event=>{try{
   const data=JSON.parse(event.data);if(state==='正在验证连接')state='已自动连接';lastWaiting=data.waiting||[];badge(lastWaiting.length?'!':'');
   if(data.job)void execute(data.job);
  }catch{state='连接数据无效';}};
  socket.onclose=event=>{clearInterval(heartbeat);if(ws!==socket)return;ws=null;connecting=false;if(event.code===4401){state='配对已撤销或失效，请重新配对';config=null;void chrome.storage.local.remove('connection');badge('!');return;}state=config?'服务暂未连接，自动重试':'未配对';schedule();};
  socket.onerror=()=>socket.close();
 }catch{connecting=false;ws=null;schedule();}
}
async function load(){config=(await chrome.storage.local.get('connection')).connection||null;if(config){try{config.base=localBase(config.base);}catch{config=null;}}void connect();}
chrome.runtime.onStartup.addListener(()=>void load());
chrome.runtime.onInstalled.addListener(()=>void load());
chrome.alarms.create('reader-reconnect',{periodInMinutes:.5});
chrome.alarms.onAlarm.addListener(alarm=>{if(alarm.name==='reader-reconnect')void load();});
chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
 if(sender.id!==chrome.runtime.id||sender.tab&&!sender.url?.startsWith(chrome.runtime.getURL('')))return false;
 (async()=>{
  if(msg.type==='status')return {paired:!!config,connected:ws?.readyState===WebSocket.OPEN,state,waiting:lastWaiting,base:config?.base||'http://127.0.0.1:8000'};
  if(msg.type==='pair'){
   if(gate.active)throw Error('读取中，稍后重新设置');
   const base=localBase(msg.base);
   const res=await fetch(base+'/api/browser/bridge/pair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:msg.code}),signal:AbortSignal.timeout(10000)});
   if(!res.ok)throw Error('配对失败，请重新生成配对码');
   const data=await res.json();epoch++;ws?.close();ws=null;connecting=false;
   config={base,token:data.token};await chrome.storage.local.set({connection:config});await chrome.storage.session.clear();gate.seen.clear();lastWaiting=[];void connect();return {ok:true};
  }
  if(msg.type==='continue'){
   const job=lastWaiting.find(j=>j.id===msg.id);if(!job)throw Error('任务已过期，请回工作台重新发起');
   if(job.status==='awaiting_permission'){
    if(!await chrome.permissions.contains({origins:[originPattern(job.url)]}))throw Error('站点未授权');gate.seen.delete(job.id);await execute(job);
   }else{
    const owned=(await chrome.storage.session.get('owned_'+job.id))['owned_'+job.id];
    if(!owned)throw Error('浏览器已重启，本次标签页无法安全恢复，请新建任务');
    await gate.run('retry_'+job.id+'_'+Date.now(),async()=>{const result=await readOwnedTab(chrome,owned.job,owned.tabId);await request('jobs/'+job.id+'/result',result);});
   }return {ok:true};
  }
  if(msg.type==='disconnect'){
   if(config){try{await request('session/revoke',{});}catch{throw Error('服务不可用，未完成撤销；请服务恢复后再断开');}}
   epoch++;config=null;ws?.close();ws=null;clearTimeout(retryTimer);clearInterval(heartbeat);await chrome.storage.local.remove('connection');await chrome.storage.session.clear();lastWaiting=[];state='已断开';badge('');return {ok:true};
  }
  throw Error('不支持的扩展操作');
 })().then(data=>reply({ok:true,...data})).catch(error=>reply({ok:false,error:error.message}));
 return true;
});
void chrome.storage.local.setAccessLevel({accessLevel:'TRUSTED_CONTEXTS'}).then(load);
