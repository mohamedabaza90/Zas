// phone alerts only. pages and data always come from the network, so nobody ever sees an old number
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{if(e.request.mode==='navigate')e.respondWith(fetch(e.request.url,{cache:'no-cache',credentials:'same-origin'}).catch(()=>fetch(e.request)))});
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch{}
 e.waitUntil(Promise.all([self.registration.showNotification(d.t||'ZAS',{body:d.b||'',icon:'icon-192.png',badge:'badge.png',lang:'ar',dir:'rtl',tag:'n'+(d.id||''),data:{t:d.tab||'',p:d.pj||''}}),d.u&&self.navigator.setAppBadge?self.navigator.setAppBadge(d.u).catch(()=>{}):0]))});
self.addEventListener('notificationclick',e=>{e.notification.close();const o={...(e.notification.data||{})};if(o.t==='attend')o.t='att';const q=new URLSearchParams(o).toString();
 e.waitUntil(caches.open('zas-go').then(c=>c.put('/go',new Response(JSON.stringify({t:o.t||'',p:o.p||'',at:Date.now()})))).catch(()=>{}).then(()=>self.clients.matchAll({type:'window',includeUncontrolled:true}).then(a=>{const c=a.find(x=>!/attend/.test(x.url));if(c)return c.focus().then(w=>(w||c).postMessage({go:q}));return self.clients.openWindow('./?'+q)})))});
