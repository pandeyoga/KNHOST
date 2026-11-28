const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,500);
(async()=>{
 const MD="md@kainnusantara.id"; const id="smp_0a17b456e9fd";
 let p=await api(MD,"PATCH",`/rnd/samples/${id}`,{color_target:{name:"Taupe",pantone_code:"19-4052 TCX",hex:"#8B7D6B"}}); console.log("patch",p.status,j(p.body.detail||""));
 let r=await api(MD,"POST",`/rnd/samples/${id}/send`,{supplier_ids:["sup_a31316cccac6"],type_codes:["labdip"],due_date:"2026-12-08",note:"Kirim untuk uji ulang"});
 console.log(r.status,j(r.body.status||r.body));
 const x=await api(MD,"GET","/md/desk"); for(const q of x.body.queues) if(q.id==="sample"||q.id==="pr") console.log(q.id,j(q.rows.map(r=>[r.number,r.title,r.badge])));
})();
