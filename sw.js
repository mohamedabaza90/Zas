// phone alerts only. pages and data always come from the network, so nobody ever sees an old number
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',()=>{});
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch{}
 e.waitUntil(Promise.all([self.registration.showNotification(d.t||'ZAS',{body:d.b||'',icon:'icon-192.png',badge:'badge.png',lang:'ar',dir:'rtl',tag:'n'+(d.id||''),data:{t:d.tab||'',p:d.pj||''}}),d.u&&self.navigator.setAppBadge?self.navigator.setAppBadge(d.u).catch(()=>{}):0]))});
self.addEventListener('notificationclick',e=>{e.notification.close();const q=new URLSearchParams(e.notification.data||{}).toString();
 const at=(e.notification.data||{}).t==='attend';
 e.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(a=>{if(at){const y=a.find(x=>/attend/.test(x.url));return y?y.focus():self.clients.openWindow('./attend.html')}const c=a.find(x=>!/attend/.test(x.url));if(c)return c.focus().then(w=>(w||c).postMessage({go:q}));return self.clients.openWindow('./?'+q)}))});
