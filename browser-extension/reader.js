import {openAndRead,readOwnedTab,originPattern} from './reader-core.js';
const $=id=>document.getElementById(id);
let token=null,base=null,pending=null,owned=null,working=false,polling=false;
function state(text){$('state').textContent=text;}
async function request(path,body){
 const res=await fetch(base+'/api/browser/bridge/'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},...(body===undefined?{}:{body:JSON.stringify(body)}),signal:AbortSignal.timeout(10000)});
 if(!res.ok)throw new Error('连接或任务已失效，请重新配对（'+res.status+'）');return res.json();
}
function disconnect(){token=null;pending=null;owned=null;$('allow').hidden=true;$('retry').hidden=true;state('已断开，请在工作台撤销连接以清理任务');}
$('pair').addEventListener('submit',async e=>{e.preventDefault();try{
 const u=new URL($('base').value);if(u.protocol!=='http:'||!['127.0.0.1','localhost'].includes(u.hostname)||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw new Error('仅支持 HTTP 本机地址');
 base=u.origin;token=null;const res=await request('pair',{code:$('code').value.trim().toUpperCase()});token=res.token;$('code').value='';owned=null;pending=null;state('已配对，等待读取任务');
}catch(error){disconnect();state(error.message);}});
$('disconnect').addEventListener('click',disconnect);
async function run(job){
 if(working||!token)return;working=true;pending=null;$('allow').hidden=true;$('retry').hidden=true;state('正在新增 Tab 并读取…');
 try{
  const output=await openAndRead(chrome,job,id=>request('jobs/'+id+'/claim',{}));owned={job,tabId:output.tabId};
  const {tabId,...result}=output;await request('jobs/'+job.id+'/result',result);
  $('retry').hidden=result.status!=='awaiting_user';state(result.status==='completed'?'读取完成，结果已回到本地工作台':result.error);
 }catch(error){state(error.message+'；不自动重试打开，回工作台检查任务');}
 finally{working=false;}
}
$('allow').addEventListener('click',()=>{
 const job=pending;if(!job)return;
 // Permission requests must start synchronously inside this user gesture.
 chrome.permissions.request({origins:[originPattern(job.url)]}).then(granted=>{if(granted)run(job);else state('站点授权已拒绝；未打开或读取页面');}).catch(error=>state(error.message));
});
$('retry').addEventListener('click',async()=>{
 if(!owned||working||!token)return;working=true;try{const result=await readOwnedTab(chrome,owned.job,owned.tabId);await request('jobs/'+owned.job.id+'/result',result);$('retry').hidden=result.status!=='awaiting_user';state(result.status==='completed'?'重读完成':result.error);}catch(error){state(error.message);}finally{working=false;}
});
async function poll(){
 if(!token||working||polling)return;polling=true;
 try{const {job}=await request('next');if(!job&&pending){pending=null;$('allow').hidden=true;state('待授权任务已失效，请回工作台重新发起');}if(job&&job.id!==pending?.id){$('target').textContent='本次目标：'+new URL(job.url).origin+new URL(job.url).pathname;
 if(await chrome.permissions.contains({origins:[originPattern(job.url)]}))await run(job);
 else{pending=job;$('allow').hidden=false;state('待站点授权，请点击下方按钮');}}}
 catch(error){disconnect();state(error.message);}finally{polling=false;}
}
setInterval(poll,2000);
