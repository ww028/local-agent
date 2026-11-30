// Persistent setup belongs to the extension only, never a website or model.
export function localBase(raw='http://127.0.0.1:8000') {
 const u=new URL(raw);
 if(u.protocol!=='http:'||!['127.0.0.1','localhost'].includes(u.hostname)||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw Error('仅支持 HTTP 本机地址');
 return u.origin;
}
export class WorkGate {
 constructor(){this.active=false;this.seen=new Set();}
 async run(id,fn){if(this.active||this.seen.has(id))return false;if(this.seen.size>=100)this.seen.delete(this.seen.values().next().value);this.active=true;this.seen.add(id);try{await fn();return true;}finally{this.active=false;}}
}
