// Only fixed read functions are injected; no generated code, cookie or storage APIs.
export async function extractVisible(expectedOrigin) {
  const safeUrl = raw => {try {const u=new URL(raw,location.href);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password ? u.origin+u.pathname : null;} catch{return null;}};
  const actual = safeUrl(location.href);
  if (location.origin !== expectedOrigin) return {blocked:'redirect',url:actual};
  const visible = el => {
    if (el.closest('script,style,noscript,input,textarea,select,[contenteditable]:not([contenteditable="false"]),[hidden],[aria-hidden="true"]')) return false;
    for(let p=el;p;p=p.parentElement){const s=getComputedStyle(p);if(s.display==='none'||s.visibility==='hidden'||s.opacity==='0')return false;}
    return el.getClientRects().length>0;
  };
  const sensitive = value => value.replace(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g,'[邮箱已掩码]').replace(/(bearer\s+|(?:token|secret|password|cookie|authorization)\s*[:=]\s*)\S+/gi,'$1[已掩码]');
  const authBlocked = () => Array.from(document.querySelectorAll('input[type="password"],input[autocomplete="one-time-code"],[role="dialog"]')).some(el=>el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden'&&(el.matches('input')||/登录|验证码|sign.?in|captcha|verification/i.test(el.innerText)));
  if(authBlocked()||/^(登录|sign in|login|验证码|verification)/i.test(document.title.trim())) return {blocked:'auth',url:actual};
  const take = () => {
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    const chunks=[];let node,length=0,truncated=false;
    while((node=walker.nextNode())) {
      if(!node.parentElement||!visible(node.parentElement))continue;
      const text=node.textContent.replace(/\s+/g,' ').trim();if(!text)continue;
      if(length+text.length>20000){chunks.push(text.slice(0,20000-length));truncated=true;break;}
      chunks.push(text);length+=text.length+1;
    }
    return {text:sensitive(chunks.join('\n').slice(0,20000)),truncated};
  };
  let sample=take(),stable=0;
  for(let i=0;i<12;i++) {
    await new Promise(r=>setTimeout(r,500));
    if(location.origin!==expectedOrigin)return {blocked:'redirect',url:safeUrl(location.href)};
    const next=take();stable=next.text===sample.text?stable+1:0;sample=next;if(stable>=2&&sample.text)break;
  }
  // Recheck after asynchronous rendering; never return an authentication dialog body.
  if(authBlocked())return {blocked:'auth',url:safeUrl(location.href)};
  const elements=Array.from(document.querySelectorAll('a[href],button,[role="button"],label,h1,h2,h3')).filter(visible).slice(0,100).map(el=>({role:el.getAttribute('role')||(el.tagName==='A'?'link':el.tagName.toLowerCase()),name:sensitive((el.getAttribute('aria-label')||(el.tagName==='LABEL'?Array.from(el.childNodes).filter(n=>n.nodeType===3).map(n=>n.textContent).join(' '):el.innerText)||'').trim().slice(0,200)),href:el.tagName==='A'?safeUrl(el.getAttribute('href')):null}));
  return {title:sensitive(document.title).slice(0,300),url:safeUrl(location.href),...sample,elements,captured_at:new Date().toISOString(),limitations:['仅主文档已渲染的可见文本，不含输入值、iframe、Shadow DOM、画布及未加载内容','自动脱敏有限，请勿读取不适合交给本地模型的内容',...(stable<2?['动态内容尚未稳定']:[])]};
}

export function originPattern(raw) {
  const u=new URL(raw);
  if(!['http:','https:'].includes(u.protocol)||u.username||u.password)throw new Error('仅支持 HTTP/HTTPS 地址');
  return `${u.protocol}//${u.hostname}/*`; // Chrome host permission is host-wide, not port/path-scoped.
}

export async function readOwnedTab(api, job, tabId) {
  const before=await api.tabs.get(tabId);
  if(!before.url)return {status:'awaiting_user',error:'目标来源不可见或未授权，请检查目标标签页'};
  if(before.status!=='complete')return {status:'failed',error:'页面加载超时，请稍后重新发起'};
  if(new URL(before.url).origin!==new URL(job.url).origin)return {status:'awaiting_user',error:'跨来源跳转，请对实际网址新建读取任务'};
  const results=await api.scripting.executeScript({target:{tabId,frameIds:[0]},world:'ISOLATED',func:extractVisible,args:[new URL(job.url).origin]});
  const data=results[0]?.result;
  const after=await api.tabs.get(tabId);
  if(!after.url||new URL(after.url).origin!==new URL(job.url).origin||data?.blocked)return {status:'awaiting_user',error:'请检查登录、验证码或页面跳转'};
  if(!data?.text?.trim())return {status:'failed',error:'没有可读取正文'};
  return {status:'completed',snapshot:data};
}

export async function openAndRead(api,job,claim) {
  await claim(job.id); // Never create a second tab on a duplicated/uncertain claim.
  const tab=await api.tabs.create({url:job.url,active:true});
  const end=Date.now()+20000;
  while(Date.now()<end){const current=await api.tabs.get(tab.id);if(current.status==='complete')break;await new Promise(r=>setTimeout(r,300));}
  return {tabId:tab.id,...await readOwnedTab(api,job,tab.id)};
}
