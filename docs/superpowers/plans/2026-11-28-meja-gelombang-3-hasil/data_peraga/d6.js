const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,500);
(async()=>{
 const W="warehouse@kainnusantara.id";
 let s=await api(W,"POST","/cycle-count/sessions",{warehouse_id:"wh_jakarta",name:"Opname rak A Jakarta (tangkapan MG3)",notes:"Opname untuk tangkapan layar"}); console.log(s.status,j(s.body.id||s.body)); const id=s.body.id;
 const items=[];
 for(const p of ["prod_50a6a5ec3be2","prod_312ffffdbf68","prod_8f0d830ff38d"]){ const r=await api(W,"POST",`/cycle-count/sessions/${id}/items`,{product_id:p}); console.log("item",r.status,j(r.body.expected_qty??r.body)); if(r.status==200)items.push(r.body); }
 const delta=[-12.5,0,+7.25];
 for(let i=0;i<items.length;i++){ const r=await api(W,"PATCH",`/cycle-count/sessions/${id}/items/${items[i].id}`,{actual_qty:Math.max(0,+(items[i].expected_qty+delta[i]).toFixed(2)),notes:i==0?"Roll sobek di ujung, tidak terhitung":""}); console.log("patch",r.status); }
 const r=await api(W,"POST",`/cycle-count/sessions/${id}/submit`,{}); console.log("submit",r.status,j(r.body.status||r.body));
 const x=await api("wh.admin@kainnusantara.id","GET","/warehouse-admin/desk"); for(const q of x.body.queues) if(q.id==="persetujuan_gudang") console.log(q.id,j(q.rows.map(r=>[r.number,r.ref_type,r.title,r.action_kind])));
})();
