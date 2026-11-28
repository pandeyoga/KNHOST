const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,500);
(async()=>{
 const S="sales@kainnusantara.id";
 const mk=async(cust,billing,note,prod)=>{
  const c=(await api(S,"GET",`/customers/${cust}`)).body;
  const r=await api(S,"POST","/sales-orders",{customer_id:cust,shipping_address_id:((c.addresses||[{}])[0]||{}).id||"",entity_id:"ent_ksc",order_type:"sample",sample_billing:billing,items:[{product_id:prod,quantity:3,unit:"yard",base_quantity:3,is_sample:true,sample_kind:"standard"}],notes:note});
  console.log(billing,r.status,j(r.body.number?{n:r.body.number,s:r.body.status,id:r.body.id}:r.body)); return r.body; };
 await mk("cust_toko_kain","paid","Sample berbayar untuk tangkapan MG3 (Batalkan latihan)","prod_50a6a5ec3be2");
 await mk("cust_butik_bali","paid","Sample berbayar kedua untuk tangkapan MG3","prod_7ed7f0812a73");
 const f=await mk("cust_butik_bali","free","Sample gratis untuk tangkapan MG3","prod_312ffffdbf68");
 for(const em of ["sampleadmin@kainnusantara.id"]){ const x=await api(em,"GET","/sample-orders/desk"); for(const q of x.body.queues) console.log(q.id,j(q.rows.map(r=>[r.number,r.action_kind,r.badge])));}
 const cu=await api("warehouse@kainnusantara.id","GET","/cutting/desk"); console.log(cu.status,j(cu.body).slice(0,500));
})();
