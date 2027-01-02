// the owner looks at the system as one of the staff. every read goes through pva_as, which the database allows for him only and always undoes.
// files, uploads and sign out are stopped here. leaving brings him back to his own account
window.ZAS_AS=(()=>{const SS=sessionStorage,K='as-who';let w=null;try{w=JSON.parse(SS.getItem(K)||'null')}catch{}
const wipe=()=>{for(const k of Object.keys(SS))if(k.startsWith('as~'))SS.removeItem(k)},top_=()=>{const q=window.top;q.location.replace(q.location.pathname)};
const api={on:!!w?.email,who:w,open(p,list){wipe();SS.setItem(K,JSON.stringify({email:p.email,name:p.name,role:p.role}));if(list)SS.setItem('as-list',JSON.stringify(list));top_()},exit(){wipe();SS.removeItem(K);SS.removeItem('as-list');top_()},list(){try{return JSON.parse(SS.getItem('as-list')||'[]')}catch{return[]}},guard(sb){if(api.on)sb.auth.signOut=async()=>{api.exit();return{error:null}}}};
if(!api.on)return api;
const no='إنت بتتفرج بس. مفيش حاجة اتحفظت.',F=window.fetch.bind(window),J=(b,s)=>new Response(JSON.stringify(b),{status:s,headers:{'content-type':'application/json'}}),stop=()=>J({message:no,error:no,code:'ZVIEW',statusCode:'403'},403);
window.fetch=async(u,o={})=>{const url=new URL(typeof u==='string'?u:u.url||u,location.href),m=(o.method||u.method||'GET').toUpperCase(),p=url.pathname;
 if(url.origin===new URL(CFG.url).origin){if(p.startsWith('/rest/v1/')){const r=p.match(/^\/rest\/v1\/rpc\/(pva_\w+)$/);if(!r||m!=='POST')return stop();let b={};try{b=JSON.parse(o.body||'{}')}catch{}return F(CFG.url+'/rest/v1/rpc/pva_as',{...o,body:JSON.stringify({p_as:w.email,p_fn:r[1],p:b})})}
  if(p.startsWith('/auth/v1/'))return p.startsWith('/auth/v1/token')||p.startsWith('/auth/v1/.well-known')||m==='GET'?F(u,o):stop();
  if(p.startsWith('/storage/v1/'))return m==='GET'||/^\/storage\/v1\/object\/(sign|list)\//.test(p)?F(u,o):stop();return stop()}
 return m==='GET'||m==='HEAD'?F(u,o):stop()};
XMLHttpRequest.prototype.send=function(){this.dispatchEvent(new Event('error'))};navigator.sendBeacon=()=>false;try{navigator.setAppBadge=navigator.clearAppBadge=async()=>{}}catch{}
// his own saved drafts and choices on this phone stay as they are
{const P=Storage.prototype;for(const f of['getItem','setItem','removeItem']){const g=P[f];P[f]=function(k,...z){return this===localStorage&&String(k).startsWith('zas-')?g.call(SS,'as~'+k,...z):g.call(this,k,...z)}}}
return api})();
