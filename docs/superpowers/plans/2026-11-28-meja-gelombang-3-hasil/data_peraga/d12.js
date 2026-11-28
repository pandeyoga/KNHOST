const {api}=require("./lib.js");
const j=(x)=>JSON.stringify(x).slice(0,1500);
(async()=>{
 const SA="sampleadmin@kainnusantara.id";
 const cu=await api(SA,"GET","/cutting/desk"); console.log(j(cu.body));
})();
