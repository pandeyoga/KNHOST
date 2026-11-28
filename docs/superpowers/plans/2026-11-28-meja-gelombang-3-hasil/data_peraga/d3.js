const {api,makeSO}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,400);
(async()=>{
 const S="sales@kainnusantara.id",M="manager@kainnusantara.id";
 // SO-A kredit
 let a=await makeSO(S,"cust_toko_kain","prod_8f0d830ff38d",2); console.log("SOA",a.status,a.body.number, a.body.status);
 if(a.status==200){
  let r=await api(S,"POST",`/sales-orders/${a.body.id}/request-credit-approval`,{reason:"Pelanggan minta tempo di atas plafon (tangkapan MG3)"}); console.log("kredit",r.status,j(r.body.detail||r.body.status));
  r=await api(S,"POST",`/sales-orders/${a.body.id}/submit-for-approval`,{}); console.log("submit",r.status,j(r.body.detail||r.body.status));
 }
 let b=await makeSO(S,"cust_butik_bali","prod_fcf0200f5362",2); console.log("SOB",b.status,b.body.number);
 if(b.status==200){
  const price=b.body.items[0].price; console.log("price",price);
  let r=await api(S,"POST",`/sales-orders/${b.body.id}/request-special-price`,{product_id:b.body.items[0].product_id,requested_price:Math.round(price*0.8),reason:"Pelanggan langganan, order besar (tangkapan MG3)"}); console.log("hk",r.status,j(r.body.detail||r.body.status));
  r=await api(S,"POST",`/sales-orders/${b.body.id}/submit-for-approval`,{}); console.log("submit",r.status,j(r.body.detail||r.body.status));
 }
 const x=await api(M,"GET","/desks/me"); for(const q of x.body.queues) if(q.rows.length) console.log(q.id,q.rows.map(r=>[r.number,r.action_kind,r.approval_id,r.approval_type]));
 const y=await api(S,"GET","/desks/me"); for(const q of y.body.queues) if(q.rows.length) console.log("sales",q.id,q.rows.map(r=>[r.number,r.action_kind]));
})();
