const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,600);
(async()=>{
 const MD="md@kainnusantara.id";
 const m=await api(MD,"GET","/rnd/meta"); console.log(j(m.body).slice(0,600));
 let r=await api(MD,"POST","/rnd/samples",{product_id:"prod_50a6a5ec3be2",sample_types:["labdip"],title:"Uji ulang warna Denim Taupe (tangkapan MG3)",brief:"Uji ulang warna untuk batch baru",line_code:"woven",revalidation_supplier_id:"sup_a31316cccac6",revalidation_reason:"Batch baru dari pemasok berbeda",target_date:"2026-12-10"});
 console.log(r.status,j(r.body.number?{n:r.body.number,s:r.body.status,id:r.body.id}:r.body));
})();
