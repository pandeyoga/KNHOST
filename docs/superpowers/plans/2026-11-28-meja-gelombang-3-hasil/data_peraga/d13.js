const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,600);
(async()=>{
 const S="sales@kainnusantara.id",SA="sampleadmin@kainnusantara.id",W="warehouse@kainnusantara.id";
 let r=await api(W,"POST","/outbound/so/so_a95206610b0d/cut-samples",{warehouse_id:"wh_jakarta"}); console.log("cut1",r.status,j(r.body));
 const c=(await api(S,"GET","/customers/cust_toko_kain")).body;
 const n=await api(S,"POST","/sales-orders",{customer_id:"cust_toko_kain",shipping_address_id:((c.addresses||[{}])[0]||{}).id||"",entity_id:"ent_ksc",order_type:"sample",sample_billing:"free",items:[{product_id:"prod_8f0d830ff38d",quantity:2,unit:"yard",base_quantity:2,is_sample:true,sample_kind:"standard"}],notes:"Sample gratis kedua (tangkapan MG3)"});
 console.log(n.status,n.body.number,n.body.status);
 r=await api(SA,"POST",`/sample-orders/${n.body.id}/confirm`,{}); console.log("confirm",r.status);
 r=await api(W,"POST",`/outbound/so/${n.body.id}/cut-samples`,{warehouse_id:"wh_jakarta"}); console.log("cut2",r.status,j(r.body).slice(0,200));
 r=await api(SA,"POST",`/cutting/orders/${n.body.id}/receive`,{to_warehouse_id:"wh_jakarta"}); console.log("recv",r.status,j(r.body).slice(0,300));
 const cu=await api(SA,"GET","/cutting/desk"); for(const q of cu.body.queues) console.log(q.key,q.rows.map(x=>[x.order_number,x.status]));
})();
