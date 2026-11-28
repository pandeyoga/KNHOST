const API="http://localhost:8001/api"; const TOK={};
let n=0;
async function api(email,method,path,body,ent="ent_ksc"){
 if(!TOK[email]) TOK[email]=(await fetch(API+"/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({email,password:"demo12345"})}).then(r=>r.json())).token;
 const h={Authorization:"Bearer "+TOK[email],"X-Entity-Id":ent,"Content-Type":"application/json"};
 if(method!=="GET") h["Idempotency-Key"]=`mg3-${Date.now()}-${++n}`;
 const r=await fetch(API+path,{method,headers:h,body:body?JSON.stringify(body):undefined});
 const t=await r.text(); let b; try{b=JSON.parse(t)}catch{b=t}
 return {status:r.status,body:b};
}
module.exports={api};
async function makeSO(email,cust,prod,nRolls=2,ent="ent_ksc",wh="wh_jakarta",extra={}){
 const rolls=(await api(email,"GET",`/inventory/rolls?product_id=${prod}&status=available&limit=40`,null,ent)).body.filter(r=>r.warehouse_id===wh&&!r.reserved_ref&&!(r.length_reserved>0)).slice(nRolls*SKIP.n,nRolls*SKIP.n+nRolls); SKIP.n++;
 const c=(await api(email,"GET",`/customers/${cust}`,null,ent)).body;
 const q=+rolls.reduce((a,r)=>a+r.length_remaining,0).toFixed(2);
 const body={customer_id:cust,shipping_address_id:((c.addresses||[{}])[0]||{}).id||"",items:[{product_id:prod,quantity:q,unit:rolls[0].unit,purchase_mode:"roll",roll_lines:rolls.map(r=>({roll_id:r.id,take_qty:r.length_remaining})),qty_rolls:rolls.length}],entity_id:ent,payment_term_code:"NET30",allow_backorder:false,confirm_mixed_lot:true,delivery_date:new Date(Date.now()+3*864e5).toISOString().slice(0,10),...extra};
 return api(email,"POST","/sales-orders",body,ent);
}
const SKIP={n:0};
module.exports.makeSO=makeSO;
const PNG=Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==","base64");
async function upload(email,path,fields,ent="ent_ksc",name="bukti.png"){
 const fd=new FormData(); for(const [k,v] of Object.entries(fields||{})) fd.append(k,v);
 fd.append("file",new Blob([PNG],{type:"image/png"}),name);
 const r=await fetch(API+path,{method:"POST",headers:{Authorization:"Bearer "+TOK[email],"X-Entity-Id":ent,"Idempotency-Key":`mg3-${Date.now()}-${++n}`},body:fd});
 const t=await r.text(); let b; try{b=JSON.parse(t)}catch{b=t} return {status:r.status,body:b};
}
module.exports.upload=upload;
