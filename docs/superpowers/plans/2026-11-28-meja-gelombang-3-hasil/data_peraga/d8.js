const {api,upload}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,300);
(async()=>{
 const W="wh.admin@kainnusantara.id"; const id="lgs_334475072909";
 await api(W,"GET","/meta");
 let r=await upload(W,`/logistics/deliveries/${id}/photos`,{kind:"load"}); console.log("foto",r.status,j(r.body));
 for(const t of [{to:"loaded"},{to:"in_transit"},{to:"failed",reason:"Toko tutup saat kurir tiba (tangkapan MG3)"}]){ const r=await api(W,"POST",`/logistics/deliveries/${id}/transition`,t); console.log(t.to,r.status,j(r.body.status||r.body)); }
})();
