const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,500);
(async()=>{
 const W="warehouse@kainnusantara.id";
 const all=(await api(W,"GET","/inventory/rolls?product_id=prod_64fe64b772f7&status=available&limit=60")).body.filter(r=>r.warehouse_id==="wh_jakarta"&&!r.reserved_ref&&!(r.length_reserved>0));
 let k=0;
 for(const [dest,note] of [["wh_2f3844e9aad7","Pindah stok ke gudang woven Rancamalang (tangkapan MG3)"],["wh_09954f5f9a69","Kirim ke gudang Soreang untuk PT Kanda (tangkapan MG3)"]]){
  const rolls=all.slice(k*2,k*2+2); k++;
  const r=await api(W,"POST","/transfers",{source_warehouse_id:"wh_jakarta",dest_warehouse_id:dest,owner_entity_id:"ent_ksc",items:[{product_id:"prod_64fe64b772f7",qty:+rolls.reduce((a,x)=>a+x.length_remaining,0).toFixed(2),unit:"yard",roll_ids:rolls.map(x=>x.id)}],notes:note});
  console.log(dest,r.status,j(r.body.code?{c:r.body.code,s:r.body.status,id:r.body.id,kind:r.body.transfer_kind}:r.body));
 }
 const x=await api("wh.admin@kainnusantara.id","GET","/warehouse-admin/desk"); for(const q of x.body.queues) if(q.id==="persetujuan_gudang") console.log(q.id,j(q.rows));
})();
