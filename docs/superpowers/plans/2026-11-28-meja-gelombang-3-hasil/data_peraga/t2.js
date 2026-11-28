const {api}=require("./lib.js");
(async()=>{
 const S="admin@kainnusantara.id", M="manager@kainnusantara.id";
 let r=await api(S,"POST","/customers/cust_moda_surabaya/credit-profile-requests",{entity_id:"ent_ksc",changes:{limit_mode:"khusus",credit_limit:1000000},reason:"Tangkapan MG3: plafon kecil agar SO baru butuh persetujuan kredit"});
 console.log(r.status,JSON.stringify(r.body).slice(0,400));
 if(r.status<300){ const d=await api(M,"POST",`/credit-profile-requests/${r.body.id}/decision`,{decision:"approve",note:"ok"}); console.log(d.status,JSON.stringify(d.body).slice(0,300)); }
})();
