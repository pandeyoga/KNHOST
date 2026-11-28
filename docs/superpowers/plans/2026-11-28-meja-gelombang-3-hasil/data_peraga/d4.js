const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,400);
(async()=>{
 const A="admin@kainnusantara.id",M="manager@kainnusantara.id";
 const sup=(await api(A,"GET","/suppliers")).body; const s=(sup.items||sup).find(x=>/Grey Mandiri/.test(x.name))||(sup.items||sup)[0]; console.log(s.id,s.name);
 const body={supplier_id:s.id,supplier_name:s.name,warehouse_id:"wh_jakarta",items:[{product_id:"prod_a4510d27ff69",quantity:9000,unit:"yard",price:14000,expected_grade:"A"}],entity_id:"ent_ksc",tax_mode:"ppn",expected_delivery_date:new Date(Date.now()+10*864e5).toISOString().slice(0,10),notes:"Restock denim (tangkapan MG3)"};
 const r=await api(A,"POST","/purchase-orders",body); console.log(r.status,j(r.body.po_number?{n:r.body.po_number,s:r.body.status,t:r.body.grand_total}:r.body));
 const x=await api(M,"GET","/desks/me"); for(const q of x.body.queues) if(q.id==="po_acc") console.log(j(q.rows));
})();
