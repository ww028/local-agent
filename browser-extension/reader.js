import {originPattern} from './reader-core.js';
const $=id=>document.getElementById(id);
let initial=true,editing=false;
async function send(msg){const r=await chrome.runtime.sendMessage(msg);if(!r?.ok)throw Error(r?.error||'扩展后台未响应');return r;}
async function refresh(){try{
 const s=await send({type:'status'});$('state').textContent=s.state;$('pair').hidden=s.paired&&!editing;$('connected').hidden=!s.paired;
 if(initial){$('base').value=s.base;initial=false;}
 $('tasks').replaceChildren();
 for(const job of s.waiting){const row=document.createElement('p');const label=document.createElement('span');const url=new URL(job.url);label.textContent=url.origin+url.pathname+' · '+(job.status==='awaiting_permission'?'首次站点授权':'登录/验证后重读');
 const button=document.createElement('button');button.textContent=job.status==='awaiting_permission'?'授权并继续':'已处理，重读';
 button.addEventListener('click',()=>{
  if(job.status==='awaiting_permission'){
   // Begin request inside the click gesture, never from a background message.
   chrome.permissions.request({origins:[originPattern(job.url)]}).then(granted=>{if(!granted){$('error').textContent='已拒绝，未打开或读取';return;}return send({type:'continue',id:job.id}).then(refresh);}).catch(e=>$('error').textContent=e.message);
  }else send({type:'continue',id:job.id}).then(refresh).catch(e=>$('error').textContent=e.message);
 });row.append(label,button);$('tasks').append(row);}
}catch(e){$('error').textContent=e.message;}}
$('pair').addEventListener('submit',async e=>{e.preventDefault();$('error').textContent='';try{await send({type:'pair',base:$('base').value,code:$('code').value.trim().toUpperCase()});$('code').value='';editing=false;await refresh();}catch(e){$('error').textContent=e.message;}});
$('disconnect').addEventListener('click',async()=>{try{await send({type:'disconnect'});await refresh();}catch(e){$('error').textContent=e.message;}});
$('settings').addEventListener('click',()=>{editing=true;$('pair').hidden=false;});
void refresh();setInterval(refresh,2500);
