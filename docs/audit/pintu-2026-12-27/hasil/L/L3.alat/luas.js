// perluas isian yang kuncinya dinamis menjadi pemakaian nyata
const fs=require("fs"),path=require("path");const SRC="/home/user/KNHOST/frontend/src",OUT=process.env.KERJA+"/L3";
const {parse}=require("/tmp/claude-0/s/750330381627/scratchpad/wtMain/frontend/node_modules/@babel/parser");
const kot=JSON.parse(fs.readFileSync(OUT+"/kotak4.json"));const imp=JSON.parse(fs.readFileSync(OUT+"/imp.json"));
const C={};const ast=b=>{if(C[b])return C[b];const t=fs.readFileSync(path.join(SRC,b),"utf8");const s=[];const j=(n)=>{if(!n||typeof n!=="object")return;if(Array.isArray(n)){n.forEach(j);return;}if(typeof n.type!=="string")return;s.push(n);for(const k in n)if(!/^(loc|leadingComments|trailingComments|innerComments|extra)$/.test(k)&&n[k]&&typeof n[k]==="object")j(n[k]);};j(parse(t,{sourceType:"module",plugins:["jsx"],errorRecovery:true}).program);return C[b]={t,s};};
const lit=(n,t)=>!n?null:n.type==="StringLiteral"?n.value:n.type==="JSXExpressionContainer"?(n.expression.type==="StringLiteral"?n.expression.value:t.slice(n.expression.start,n.expression.end)):t.slice(n.start,n.end);
const KEY=/^(k|key|name|field|kunci|nama|id|f|bidang|path)$/,LAB=/^(label|title|judul|l|ph|teks|t|placeholder|nama)$/;
const out=[];let n=0;
for(const k of kot){const din=(!k.kunci.length||/\[(\w+|\w+\.\w+)\]/.test(k.nilai)||/\{\w*[lL]abel\}|\{ph\}|\{judul\}/.test(k.label+k.aria+k.ph)||/^(value|nilai|v|checked|v \?\? ""|value \?\? ""|value \|\| "")$/.test(k.nilai.trim()))&&k.gol!=="tampilan"&&!/^components\/(KN|Money|Decimal|Search|ui)/.test(k.berkas);
 if(!din||k.tipe==="file"){out.push(k);continue;}
 const hit=[];const nm=k.komponen;const seen=new Set();
 const tambah=(b,line,key,lab,extra)=>{if(!key&&!(lab||"").trim()&&!(extra&&extra.nilai&&extra.ubah))return;if(/(Modal|Dialog|Panel|Drawer|Popup|View|Wizard|Portal|Desk)$/.test(k.komponen||"")&&!key)return;const id=b+line+key+lab;if(seen.has(id))return;seen.add(id);hit.push({...k,berkas:b,baris:line,asalKomponen:k.berkas+":"+k.baris,label:(lab||"").replace(/\s+/g," ").slice(0,120),aria:"",ph:"",nilai:extra?.nilai??k.nilai,ubah:extra?.ubah??k.ubah,kunci:key?[key]:[],kunciPasti:!!key,kirim:key?[]:k.kirim});};
 if(nm)for(const b of [k.berkas,...(imp[k.berkas]||[])]){const a=ast(b);for(const x of a.s){
   if(x.type==="JSXElement"){const e=x.openingElement;if(e.name.name!==nm)continue;let key="",lab="",nil="",ub="";for(const at of e.attributes){if(at.type!=="JSXAttribute")continue;const an=at.name.name,v=lit(at.value,a.t);if(/^(k|kunci|field|name|bidang|nama|f)$/.test(an)&&at.value?.type==="StringLiteral")key=v;if(/^(label|title|judul|ariaLabel|placeholder)$/.test(an)&&!lab)lab=v;if(/^(value|nilai|checked|v|isi)$/.test(an))nil=v;if(/^(on\w+|ubah|set)$/.test(an)&&!ub)ub=v;}if(!lab){const ch=x.children.filter(c=>c.type==="JSXText").map(c=>c.value).join(" ").trim();lab=ch;}tambah(b,e.loc.start.line,key,lab,{nilai:nil||undefined,ubah:ub||undefined});}
   if(x.type==="CallExpression"&&x.callee.type==="Identifier"&&x.callee.name===nm&&x.arguments[0]?.type==="StringLiteral")tambah(b,x.loc.start.line,x.arguments[0].value,x.arguments.slice(1).map(q=>q.type==="StringLiteral"?q.value:"").find(Boolean)||x.arguments[0].value);
 }}
 const idx=(k.nilai.match(/\[(\w+(?:\.\w+)?)\]/)||[])[1]||"";if((!hit.length||!hit.some(h=>h.kunciPasti))&&(/^(k|key|kunci|name|field|kk|nama)$|\.(k|key|kunci|name|field|bidang)$/.test(idx)||/f\.label|\{label\}/.test(k.label+k.aria+k.ph))){const a=ast(k.berkas);const cfg=[];for(const x of a.s){if(x.type==="ObjectExpression"){const g={};for(const p of x.properties)if(p.type==="ObjectProperty"&&!p.computed)g[p.key.name||p.key.value]=p.value;const kk=["k","key","kunci","field","bidang","name","id"].find(q=>g[q]?.type==="StringLiteral"),ll=["label","l","title","judul","teks","ph"].find(q=>g[q]&&/StringLiteral|TemplateLiteral/.test(g[q].type));if(kk&&ll)cfg.push([g[kk].value,lit(g[ll],a.t),x.loc.start.line]);}
   if(x.type==="ArrayExpression"&&x.elements.length>=2&&x.elements.length<=6&&x.elements[0]?.type==="StringLiteral"&&x.elements[1]?.type==="StringLiteral"&&/^[a-z_0-9]+$/i.test(x.elements[0].value)&&!/^[a-z_0-9]+$/.test(x.elements[1].value))cfg.push([x.elements[0].value,x.elements[1].value,x.loc.start.line]);}
  if(cfg.length&&cfg.length<60){for(const[a1,b1,l1]of cfg)tambah(k.berkas,l1,a1,b1);}}
 if(hit.length){n+=hit.length;out.push(...hit);}else out.push(k);
}
// hapus dobel
const u=[],s=new Set();for(const k of out){const id=k.asalKomponen&&k.kunciPasti?[k.berkas,k.label,k.kunci.join()].join("|"):[k.berkas,k.baris,k.label,k.kunci.join(),k.nilai,k.asalKomponen?"":k.jenis].join("|");if(s.has(id))continue;s.add(id);u.push(k);}
fs.writeFileSync(OUT+"/kotak4b.json",JSON.stringify(u));console.log("asal",kot.length,"jadi",u.length,"hasil luas",n);
