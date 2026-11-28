const {api,makeSO}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,350);
(async()=>{
 const MD="md@kainnusantara.id",D="designer@kainnusantara.id",M="manager@kainnusantara.id";
 const meta=(await api(MD,"GET","/design-requests/meta")).body;
 console.log(j(meta.designers), j(meta.categories.pattern.slice(0,2)));
 // desain: 1 menunggu penugasan (md), 1 ditugaskan desainer, 1 bebas
 const mk=async(b)=>{const r=await api(MD,"POST","/design-requests",{source:"internal",line_code:"printing",design_category_code:meta.categories.design[0]?.code||"",category_code:meta.categories.pattern[0]?.code||"",submit_now:true,...b});console.log("DR",r.status,j(r.body.number?{n:r.body.number,s:r.body.status,a:r.body.assigned_name}:r.body));return r.body;};
 const a=await mk({brief:"Motif bunga tropis untuk koleksi musim hujan (tangkapan MG3)",due_date:"2026-12-10"});
 const b=await mk({brief:"Pola geometris etnik untuk rayon cetak (tangkapan MG3)",due_date:"2026-12-12"});
 const c=await mk({brief:"Warna pastel polos untuk linen (tangkapan MG3)",due_date:"2026-12-15"});
})();
