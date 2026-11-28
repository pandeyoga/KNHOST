const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,500);
(async()=>{
 const W="wh.admin@kainnusantara.id";
 const r=await api(W,"POST","/logistics/deliveries",{shipment_ids:["shp_2290b6b836d1"],mode:"expedition",courier_name:"JNE Trucking",service_level:"Reguler",tracking_no:"MG3-0001",shipping_cost:450000,eta:"2026-12-02",notes:"Pengiriman untuk tangkapan MG3"});
 console.log(r.status,j(r.body.delivery_number?{n:r.body.delivery_number,s:r.body.status,id:r.body.id}:r.body));
 const x=await api(W,"GET","/warehouse-admin/desk"); for(const q of x.body.queues) if(q.rows.length) console.log(q.id,j(q.rows.map(r=>[r.number,r.ref_type,r.title,r.action_kind,r.badge])));
})();
