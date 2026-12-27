// nilai awal tiap kotak isian: kosong / hari ini / dari dokumen / tetap; dan apakah kode lain mengisinya
const fs=require("fs"),path=require("path");const SRC="/home/user/KNHOST/frontend/src",OUT=process.env.KERJA+"/L3";
const {parse}=require("/tmp/claude-0/s/750330381627/scratchpad/wtMain/frontend/node_modules/@babel/parser");
const kot=JSON.parse(fs.readFileSync(OUT+"/kotak5.json"));const imp=JSON.parse(fs.readFileSync(OUT+"/imp.json"));
const C={};const ast=b=>{if(C[b]!==undefined)return C[b];try{const t=fs.readFileSync(path.join(SRC,b),"utf8");const o={t,v:Object.create(null),set:Object.create(null),s:[]};const j=n=>{if(!n||typeof n!=="object")return;if(Array.isArray(n)){n.forEach(j);return;}if(typeof n.type!=="string")return;o.s.push(n);
 if(n.type==="VariableDeclarator"&&n.init){if(n.id.type==="Identifier")(o.v[n.id.name]=o.v[n.id.name]||[]).push(n.init);if(n.id.type==="ArrayPattern"&&n.id.elements[0]?.name){(o.v[n.id.elements[0].name]=o.v[n.id.elements[0].name]||[]).push(n.init);if(n.id.elements[1]?.name)o.set[n.id.elements[0].name]=n.id.elements[1].name;}}
 if(n.type==="FunctionDeclaration"&&n.id)(o.v[n.id.name]=o.v[n.id.name]||[]).push(n);
 for(const k in n)if(!/^(loc|leadingComments|trailingComments|innerComments|extra)$/.test(k)&&n[k]&&typeof n[k]==="object")j(n[k]);};j(parse(t,{sourceType:"module",plugins:["jsx"],errorRecovery:true}).program);return C[b]=o;}catch(e){return C[b]=null;}};
const golong=s=>{s=(s||"").trim();if(!s)return"";if(/^(""|''|null|undefined|\[\]|\{\}|\(\) => ""|\(\) => null)$/.test(s))return"kosong";if(/today|new Date|hariIni|WIB|\bnow\b/i.test(s)&&!/\?\./.test(s))return"hari_ini";if(/^(["'][^"']*["']|-?\d+(\.\d+)?|true|false|String\(\d+\))$/.test(s))return"tetap:"+s.slice(0,24);if(/\|\| ?""$|\?\? ?""$|\.\w+|\?\.|\w+/.test(s))return"dokumen:"+s.replace(/\s+/g," ").slice(0,90);return"?";};
const cariKunci=(o,n,key,d=0)=>{if(!n||d>6)return null;switch(n.type){case"ObjectExpression":{let hit=null;for(const p of n.properties){if(p.type==="ObjectProperty"&&!p.computed&&(p.key.name||p.key.value)===key)hit=o.t.slice(p.value.start,p.value.end);if(p.type==="SpreadElement"){const q=cariKunci(o,p.argument,key,d+1);if(q&&!hit)hit=q;}}return hit;}
 case"CallExpression":for(const a of n.arguments){const q=cariKunci(o,a,key,d+1);if(q)return q;}if(n.callee.type==="Identifier"&&o.v[n.callee.name])for(const x of o.v[n.callee.name]){const q=cariKunci(o,x,key,d+1);if(q)return q;}return null;
 case"ArrowFunctionExpression":case"FunctionExpression":case"FunctionDeclaration":{if(n.body.type!=="BlockStatement")return cariKunci(o,n.body,key,d+1);let hit=null;const w=x=>{if(!x||typeof x!=="object"||hit)return;if(Array.isArray(x)){x.forEach(w);return;}if(x.type==="ReturnStatement"){hit=cariKunci(o,x.argument,key,d+1);return;}for(const k in x)if(k!=="loc"&&x[k]&&typeof x[k]==="object")w(x[k]);};w(n.body.body);return hit;}
 case"ArrayExpression":for(const e of n.elements){const q=cariKunci(o,e,key,d+1);if(q)return q;}return null;
 case"ConditionalExpression":return cariKunci(o,n.consequent,key,d+1)||cariKunci(o,n.alternate,key,d+1);case"LogicalExpression":return cariKunci(o,n.left,key,d+1)||cariKunci(o,n.right,key,d+1);
 case"Identifier":for(const x of o.v[n.name]||[]){const q=cariKunci(o,x,key,d+1);if(q)return q;}return null;}return null;};
let isi=0;
for(const k of kot){if(k.gol==="tampilan")continue;const o=ast(k.berkas);if(!o)continue;const m=(k.nilai||"").match(/([A-Za-z_$][\w$]*)((?:\??\.\w+|\??\.?\[[^\]]+\])*)/);if(!m)continue;const akar=m[1];let key=(m[2].match(/\.([A-Za-z_]\w*)(?!.*\.[A-Za-z_])/)||[])[1]||"";if(/^(trim|toString|length|join|map|value)$/.test(key))key="";
 let a="",kode=0;
 const init=(o.v[akar]||[]);
 if(key){for(const x of init){const q=cariKunci(o,x,key);if(q){a=golong(q);break;}}
  // cari di seluruh berkas: objek apa pun berkunci sama di luar kotaknya (baris daftar)
  if(!a)for(const x of o.s)if(x.type==="ObjectProperty"&&!x.computed&&(x.key.name||x.key.value)===key&&/^(""|0|null|"[^"]*")$/.test(o.t.slice(x.value.start,x.value.end))){a=golong(o.t.slice(x.value.start,x.value.end));break;}
  const re=new RegExp("[{,]\\s*"+key+"\\s*:\\s*([^,}]+)","g");let q;while((q=re.exec(o.t))){const s=q[1].trim();if(/^(e\.target|v|e|val|value|x|""|0|null|undefined|true|false)\b/.test(s)||s==='""')continue;if(new RegExp("\\b"+akar+"\\b").test(s))continue;kode++;}
 }else{for(const x of init){if(x.type==="CallExpression"&&/useState|useDraft/.test(o.t.slice(x.callee.start,x.callee.end))){a=golong(x.arguments[0]?o.t.slice(x.arguments[0].start,x.arguments[0].end):"");break;}}
  const st=o.set[akar];if(st){const re=new RegExp("\\b"+st+"\\(([^)]*)","g");let q;while((q=re.exec(o.t))){const s=q[1].trim();if(/^(""|''|null|\[\]|e\.target|v\b|e\b|e =>|\(v|\(e|false|true|0$|$)/.test(s)||/=> ?!/.test(s))continue;kode++;}}}
 // nilai datang dari induk (prop)
 if(!a&&!init.length)a="dari_induk";
 k.awal=a||"?";k.diisi_kode=kode;if(a)isi++;}
fs.writeFileSync(OUT+"/kotak6.json",JSON.stringify(kot));console.log("nilai awal diketahui",isi,"dari",kot.filter(k=>k.gol!=="tampilan").length);
const c={};for(const k of kot)if(k.awal){const g=k.awal.split(":")[0];c[g]=(c[g]||0)+1;}console.log(c);
