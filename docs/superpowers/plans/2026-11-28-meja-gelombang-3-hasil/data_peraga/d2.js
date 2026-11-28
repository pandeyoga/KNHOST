const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,300);
(async()=>{
 const MD="md@kainnusantara.id",D="designer@kainnusantara.id";
 const l=(await api(MD,"GET","/design-requests")).body; const rows=l.items||l;
 const byN=n=>rows.find(r=>r.number===n);
 let r=await api(MD,"POST",`/design-requests/${byN("KSC/DSR-00002").id}/assign`,{assigned_to:"user_3bc739189311",due_date:"2026-12-12"}); console.log(r.status,j(r.body.status||r.body));
 for(const em of [MD,D,"manager@kainnusantara.id"]){ for(const [p,qq] of [["/md/desk","desain"],["/desks/me","desain_saya"],["/desks/me","desain_bebas"]]){const x=await api(em,"GET",p); if(x.status==200)for(const q of x.body.queues||[]) if(q.id===qq) console.log(em,q.id,q.rows.map(a=>a.number+"/"+a.action_kind))}}
})();
