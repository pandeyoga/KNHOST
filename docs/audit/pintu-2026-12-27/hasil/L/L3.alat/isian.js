// L3: semua kotak isian di layar + kunci muatan tiap panggilan tulis, lalu disambungkan.
const fs=require("fs"),path=require("path");
const SRC="/home/user/KNHOST/frontend/src",AUD=process.env.AUDIT,OUT=process.env.KERJA+"/L3";
const {parse}=require("/tmp/claude-0/s/750330381627/scratchpad/wtMain/frontend/node_modules/@babel/parser");
const semua=[];(function j(d){for(const e of fs.readdirSync(d,{withFileTypes:true})){const f=path.join(d,e.name);if(e.isDirectory()){if(!/__tests__|__mocks__/.test(e.name))j(f);}else if(/\.jsx?$/.test(e.name)&&!/\.test\./.test(e.name))semua.push(f);}})(SRC);
const ada=new Set(semua),rel=f=>path.relative(SRC,f);
const temukan=(dari,s)=>{let b=s.startsWith("@/")?path.join(SRC,s.slice(2)):s.startsWith(".")?path.resolve(path.dirname(dari),s):null;if(!b)return null;for(const k of["",".js",".jsx","/index.js","/index.jsx"])if(ada.has(b+k))return b+k;return null;};
const pg=fs.readFileSync(AUD+"/daftar/panggilan.jsonl","utf8").trim().split("\n").map(JSON.parse);
const pgMap={};for(const p of pg)if(!p.hanya_disebut)(pgMap[p.berkas+":"+p.baris]=pgMap[p.berkas+":"+p.baris]||new Set()),p.aksi.forEach(a=>pgMap[p.berkas+":"+p.baris].add(a));
const sebutMap={};for(const p of pg)if(p.hanya_disebut)(sebutMap[p.berkas]=sebutMap[p.berkas]||new Set()),p.aksi.forEach(a=>sebutMap[p.berkas].add(a));
const A={};
const jalan=(n,h,ind=null)=>{if(!n||typeof n!=="object")return;if(Array.isArray(n)){for(const x of n)jalan(x,h,ind);return;}if(typeof n.type!=="string")return;n._p=ind;h(n);for(const k in n)if(!/^(_p|loc|leadingComments|trailingComments|innerComments|extra)$/.test(k)){const v=n[k];if(v&&typeof v==="object")jalan(v,h,n);}};
for(const f of semua){const teks=fs.readFileSync(f,"utf8");let ast;try{ast=parse(teks,{sourceType:"module",plugins:["jsx"],errorRecovery:true});}catch(e){console.log("gagal",f);continue;}
 const o=A[f]={teks,impor:Object.create(null),imporF:new Set(),nilai:Object.create(null),fn:{},simpul:[],ekspor:new Set()};
 jalan(ast.program,n=>{o.simpul.push(n);
  if(n.type==="ImportDeclaration"){const t=temukan(f,n.source.value);if(t){o.imporF.add(t);for(const s of n.specifiers)o.impor[s.local.name]=[t,s.type==="ImportDefaultSpecifier"?"default":(s.imported?.name||"*")];}}
  if(n.type==="CallExpression"&&n.callee.type==="Import"&&n.arguments[0]?.value){const t=temukan(f,n.arguments[0].value);if(t)o.imporF.add(t);}
  if(n.type==="ExportNamedDeclaration"&&n.source){const t=temukan(f,n.source.value);if(t){o.imporF.add(t);for(const s of n.specifiers)o.reekspor=(o.reekspor||{}),o.reekspor[s.exported.name]=[t,s.local.name];}}
  if(n.type==="VariableDeclarator"&&n.id.type==="Identifier"&&n.init)(o.nilai[n.id.name]=o.nilai[n.id.name]||[]).push(n.init);
  if(n.type==="VariableDeclarator"&&n.id.type==="ArrayPattern"&&n.init&&n.id.elements[0]?.type==="Identifier")(o.nilai[n.id.elements[0].name]=o.nilai[n.id.elements[0].name]||[]).push(n.init),n.id.elements[1]?.type==="Identifier"&&((o.setter=o.setter||Object.create(null))[n.id.elements[1].name]=n.id.elements[0].name);
  if(n.type==="FunctionDeclaration"&&n.id)(o.nilai[n.id.name]=o.nilai[n.id.name]||[]).push(n);
  if(n.type==="ExportDefaultDeclaration")o.def=n.declaration;
 });}
const isFn=n=>n&&/^(ArrowFunctionExpression|FunctionExpression|FunctionDeclaration)$/.test(n.type);
const S=(f,n)=>n?A[f].teks.slice(n.start,n.end):"";
const cari=(f,nama,d=0)=>{if(d>4||!A[f])return[];const o=A[f];if(o.nilai[nama])return o.nilai[nama].map(x=>[f,x]);if(nama==="default"&&o.def)return o.def.type==="Identifier"?cari(f,o.def.name,d+1):[[f,o.def]];if(o.impor[nama]){const[t,k]=o.impor[nama];return cari(t,k==="*"?nama:k,d+1);}if(o.reekspor?.[nama]){const[t,k]=o.reekspor[nama];return cari(t,k,d+1);}return[];};
// kunci objek muatan: [{k, src(ident akar), teks}]
const kunci=(f,n,d=0,lihat=new Set())=>{if(!n||d>7)return[];const id=f+":"+n.start+":"+n.end;if(lihat.has(id))return[];lihat.add(id);const r=[];
 switch(n.type){
 case"ObjectExpression":for(const p of n.properties){if(p.type==="SpreadElement")r.push(...kunci(f,p.argument,d+1,lihat));else if(p.type==="ObjectProperty"||p.type==="ObjectMethod"){const k=p.computed?null:(p.key.name||p.key.value);if(k){r.push({k,v:S(f,p.value).slice(0,120),f,sh:p.shorthand});if(p.value&&(p.value.type==="ArrayExpression"||p.value.type==="ObjectExpression"||(p.value.type==="CallExpression"&&/\.map$/.test(S(f,p.value.callee)))))r.push(...kunci(f,p.value,d+1,lihat).map(x=>({...x,k:x.k,dalam:k})));else if(p.value?.type==="Identifier"&&d<4){const q=cari(f,p.value.name).filter(([g,x])=>/\.map\(/.test(S(g,x))&&!/useState/.test(S(g,x)));for(const[g,x]of q)r.push(...kunci(g,x,d+1,lihat).map(y=>({...y,dalam:k})));}}}}break;
 case"ArrayExpression":for(const x of n.elements)r.push(...kunci(f,x,d+1,lihat));break;
 case"ConditionalExpression":r.push(...kunci(f,n.consequent,d+1,lihat),...kunci(f,n.alternate,d+1,lihat));break;
 case"LogicalExpression":r.push(...kunci(f,n.left,d+1,lihat),...kunci(f,n.right,d+1,lihat));break;
 case"Identifier":{const v=cari(f,n.name);for(const[g,x]of v)r.push(...kunci(g,x,d+1,lihat));
   // penugasan body.x = …
   for(const m of A[f].simpul){if(m.type==="AssignmentExpression"&&m.left.type==="MemberExpression"&&m.left.object.name===n.name&&!m.left.computed)r.push({k:m.left.property.name,v:S(f,m.right).slice(0,120),f});
    if(m.type==="CallExpression"&&m.callee.type==="MemberExpression"&&m.callee.object.name===n.name&&m.callee.property.name==="append"&&m.arguments[0]?.type==="StringLiteral")r.push({k:m.arguments[0].value,v:S(f,m.arguments[1]).slice(0,120),f});}
   // setForm({...form, x: v}) & set("x")
   const st=Object.entries(A[f].setter||{}).find(([,a])=>a===n.name);if(st)for(const m of A[f].simpul)if(m.type==="CallExpression"&&m.callee.name===st[0]){const a=m.arguments[0];const t=isFn(a)?a.body:a;if(t)r.push(...kunci(f,t,d+1,lihat));}
   break;}
 case"CallExpression":{const c=S(f,n.callee);if(/^(useState|useMemo|useRef|React\.useState|Object\.freeze|useReducer|useDraft|useDraf\w*|useForm\w*)$/.test(c)){const a=n.arguments[0];if(isFn(a))r.push(...kunci(f,a,d+1,lihat));else for(const a of n.arguments)r.push(...kunci(f,a,d+1,lihat));}
   else if(/\.(map|flatMap)$/.test(c)){for(const a of n.arguments)r.push(...kunci(f,a,d+1,lihat));}
   else if(/\.(filter|slice|sort|concat)$/.test(c))r.push(...kunci(f,n.callee.object,d+1,lihat));
   else if(/^Object\.assign$/.test(c))for(const a of n.arguments)r.push(...kunci(f,a,d+1,lihat));
   else if(n.callee.type==="Identifier")for(const[g,x]of cari(f,n.callee.name))if(isFn(x))r.push(...kunci(g,x,d+1,lihat));break;}
 case"ArrowFunctionExpression":case"FunctionExpression":case"FunctionDeclaration":if(n.body.type!=="BlockStatement")r.push(...kunci(f,n.body,d+1,lihat));else{const rt=[];const cr=x=>{if(!x||typeof x!=="object")return;if(Array.isArray(x)){x.forEach(cr);return;}if(isFn(x))return;if(x.type==="ReturnStatement"){rt.push(x.argument);return;}for(const k in x)if(!/^(_p|loc)$/.test(k)&&x[k]&&typeof x[k]==="object")cr(x[k]);};cr(n.body.body);for(const x of rt)r.push(...kunci(f,x,d+1,lihat));}break;
 case"AwaitExpression":r.push(...kunci(f,n.argument,d+1,lihat));break;
 case"MemberExpression":break;
 case"TemplateLiteral":break;
 }return r;};
// panggilan tulis: langsung, dan lewat pembungkus
const bungkus={};// f|nama -> Set aksi, idx argumen muatan
const pangg=[];
const induk=(n,t)=>{let p=n._p;while(p&&!t(p))p=p._p;return p;};
const argMuatan=(f,n)=>{const c=n.callee;const nm=c.type==="MemberExpression"?c.property.name:c.name;if(c.type==="MemberExpression"&&c.object.name==="grnApi")return n.arguments[2];return n.arguments[1];};
const namaFn=(n)=>{let p=n;while(p){if(p.type==="VariableDeclarator"&&p.id.type==="Identifier"&&isFn(p.init))return[p.id.name,p.init];if(p.type==="FunctionDeclaration"&&p.id&&(p._p?.type==="ExportNamedDeclaration"||p._p?.type==="Program"||p._p?.type==="ExportDefaultDeclaration"))return[p.id.name,p];if(p.type==="ObjectProperty"&&isFn(p.value)){const q=induk(p,x=>x.type==="VariableDeclarator");if(q&&q._p?._p?.type==="ExportNamedDeclaration"||q&&q._p?._p?.type==="Program")return[q.id.name+"."+(p.key.name||p.key.value),p.value];}p=p._p;}return null;};
const tambahPanggil=(f,n,aksi,arg)=>{const ks=kunci(f,arg);pangg.push({berkas:rel(f),baris:n.loc.start.line,aksi:[...aksi],arg:S(f,arg).slice(0,200),kunci:ks,fn:namaFn(n)?.[0]});};
let gel=[];
for(const f of semua){if(!A[f])continue;for(const n of A[f].simpul){if(n.type!=="CallExpression"&&n.type!=="OptionalCallExpression")continue;const a=pgMap[rel(f)+":"+n.loc.start.line];if(!a)continue;const c=n.callee;const nm=c.type==="MemberExpression"?(c.computed?"*":c.property.name):c.name;if(!/^(post|put|patch|delete|del|\*|moneyPost|moneyPut|moneyPatch|moneyDelete|offlinePost)$/.test(nm||""))continue;
  if(c.type==="MemberExpression"&&!/axios|api|http|client/i.test(c.object.name||""))continue;
  const arg=argMuatan(f,n);tambahPanggil(f,n,a,arg);
  const w=namaFn(n);if(w){gel.push([f,w[0],a,w[1],arg]);}}}
const terapkan=(daftar,tk)=>{const lanjut=[];for(const[f,nama,aksi,fnode,arg]of daftar){if(!/(api|Api|services|utils|lib|aksi|Aksi|Actions|actions|hooks|use[A-Z]|\.js$)/.test(rel(f))&&tk>0)continue;
  const pr=(fnode.params||[]).map(p=>p.type==="Identifier"?p.name:p.type==="AssignmentPattern"?(p.left.name||"{}"):p.type==="ObjectPattern"?"{}":"?");
  const at=S(f,arg);let idx=pr.findIndex(p=>p&&p!=="?"&&p!=="{}"&&new RegExp("(^|[^\\w.])"+p.replace(/\$/g,"\\$")+"($|[^\\w])").test(at)&&arg&&(arg.type==="Identifier"||arg.type==="ObjectExpression"&&arg.properties.some(q=>q.type==="SpreadElement"&&q.argument.name===p)));
  const[akar,sub]=nama.split(".");
  for(const g of semua){if(g===f||!A[g])continue;const im=Object.entries(A[g].impor).filter(([l,[t,k]])=>{let q=cari(g,l);return t===f&&(k===akar||k==="*"||k==="default")||(q.length&&q[0][0]===f&&q[0][1]===(A[f].nilai[akar]||[])[0]);}).map(([l,[t,k]])=>[l,k]);if(!im.length)continue;
   for(const n of A[g].simpul){if(n.type!=="CallExpression")continue;const c=n.callee;let ok=false;for(const[l,k]of im){if(sub){if(c.type==="MemberExpression"&&c.object.name===l&&c.property.name===sub)ok=true;}else if(k==="*"){if(c.type==="MemberExpression"&&c.object.name===l&&c.property.name===akar)ok=true;}else if(c.type==="Identifier"&&c.name===l)ok=true;}
    if(!ok)continue;const args=idx>=0?[n.arguments[idx]]:n.arguments;const ks=args.flatMap(a=>kunci(g,a));const fk=idx<0?kunci(f,arg):[];
    // pemetaan parameter ke kunci: {reason: alasan} dengan alasan = param ke-i
    if(idx<0)for(const q of fk){const i=pr.findIndex(p=>p&&new RegExp("(^|\\W)"+p+"($|\\W)").test(q.v||""));if(i>=0&&n.arguments[i])q.v=S(g,n.arguments[i]).slice(0,120),q.f=g;}
    pangg.push({berkas:rel(g),baris:n.loc.start.line,aksi:[...aksi],arg:args.map(a=>S(g,a)).join(", ").slice(0,200),kunci:[...ks,...fk],lewat:rel(f)+"#"+nama,fn:namaFn(n)?.[0]});
    const w=namaFn(n);if(w&&/\.js$/.test(g)&&tk<2)lanjut.push([g,w[0],aksi,w[1],args[0]]);}}}
 if(lanjut.length)terapkan(lanjut,tk+1);};
terapkan(gel,0);
const cb=[];for(const f of semua){if(!A[f])continue;for(const n of A[f].simpul){if(n.type!=="CallExpression"&&n.type!=="OptionalCallExpression")continue;const c=n.callee;const nn=c.type==="Identifier"?c.name:c.type==="MemberExpression"&&c.object.type==="Identifier"&&/^(props|p|aksi|ctx|api|a|act|actions)$/.test(c.object.name)&&!c.computed?c.property.name:"";if(!/^(on[A-Z]\w*|aksi\w*|jalan\w*|act\w*|run\w*|submit\w*|kirim\w*|simpan\w*|save\w*|do[A-Z]\w*|call\w*|exec\w*|lakukan\w*|post\w*|mutate\w*|req\w*|tulis\w*|putus\w*|decide\w*|create\w*|update\w*|catat\w*|buat\w*|ubah\w*|selesai\w*|confirm\w*|lanjut\w*|proses\w*|send\w*|apply\w*|terap\w*|minta\w*|ajukan\w*)$/.test(nn))continue;
  const ks=n.arguments.flatMap(a=>a.type==="Identifier"||a.type==="ObjectExpression"||a.type==="CallExpression"||a.type==="ConditionalExpression"||a.type==="LogicalExpression"?kunci(f,a):[]);if(ks.length)cb.push({berkas:rel(f),baris:n.loc.start.line,nama:nn,kunci:ks});}}
fs.writeFileSync(OUT+"/cb.json",JSON.stringify(cb));
// kotak isian
const NON=/^(SearchInput|FilterSelect|FilterField|FilterChips|CommandInput|PackageSearch|TraceSearch|DateRangeFilter|TableFilter|LineFilter|ListToolbar|SaringHp|OTPInput|FormField|FormItem|FormLabel)$/;
const KOTAK=/^(input|textarea|select)$|(Input|Select|Picker|Textarea|Combobox|CloudUpload|ImageUpload|PhotoPicker|Uploader|Upload|Checkbox|Switch|ColorField|AccountField|KasField|ChecklistField|ScriptField|MoneyField|NumberField|TextListField|ListField|LinesField|MultilineField|OrderedField|ContractField|IntAscField|DateField|TombolFoto|RichText|Editor|SupplierBankFields|LocationFields|ArmadaIsian|InspectionRequestToggle|RadioGroup|PilihanChip|PilihTombol|Segmented|ToggleGroup|PilihBesar|AlasanLebih|FotoIsian|AlasanIsian|IsianAngka|Pilihan|Foto)$/;
const nm=n=>n.type==="JSXIdentifier"?n.name:n.type==="JSXMemberExpression"?nm(n.property):"";
const atr=(el,k)=>el.attributes.find(a=>a.type==="JSXAttribute"&&a.name.name===k);
const teksJsx=(f,n)=>{if(!n)return"";if(n.type==="JSXText")return n.value;if(n.type==="StringLiteral")return n.value;if(n.type==="JSXExpressionContainer")return teksJsx(f,n.expression);if(n.type==="JSXElement"||n.type==="JSXFragment")return(n.children||[]).map(c=>teksJsx(f,c)).join(" ");if(n.type==="ConditionalExpression")return teksJsx(f,n.consequent)+" / "+teksJsx(f,n.alternate);if(n.type==="LogicalExpression")return teksJsx(f,n.right);if(n.type==="TemplateLiteral")return n.quasis.map(q=>q.value.cooked).join("…");return"";};
const nilaiAtr=(f,a)=>!a?"":!a.value?"true":a.value.type==="StringLiteral"?a.value.value:teksJsx(f,a.value)||S(f,a.value);
const kotak=[];
for(const f of semua){if(!A[f]||/^components\/ui\//.test(rel(f)))continue;for(const n of A[f].simpul){if(n.type!=="JSXElement")continue;const el=n.openingElement,nama=nm(el.name);if(!KOTAK.test(nama)||NON.test(nama))continue;
  const v=atr(el,"value")||atr(el,"checked")||atr(el,"nilai")||atr(el,"v")||atr(el,"defaultValue")||atr(el,"rows")||atr(el,"isi")||atr(el,"lines");const oc=["onChange","onValueChange","onSelect","onPick","onPilih","onUbah","ubah","onCheckedChange","onUploaded","onFile","onFiles","onIsi","onToggle","onSet","onFoto","onAmbil","onBerkas"].map(k=>atr(el,k)).find(Boolean);
  const tipe=nilaiAtr(f,atr(el,"type"));if(/^(submit|button|hidden|range)$/.test(tipe)&&tipe!=="hidden")continue;
  let label="";// a) induk dengan prop label
  let p=n._p,naik=0;while(p&&naik<14&&!label){if(p.type==="JSXElement"){const pe=p.openingElement;const l=atr(pe,"label")||atr(pe,"judul")&&/^(Isian|Kotak|Field|Baris)/.test(nm(pe.name))&&atr(pe,"judul");if(l&&/^(Field|Isian\w*|F|Baris\w*|Label|Row|Kolom|FormRow|Wrap|L)$/.test(nm(pe.name)))label=nilaiAtr(f,l);else if(nm(pe.name)==="label")label=teksJsx(f,{type:"JSXElement",children:p.children.filter(c=>!(c.start<=n.start&&c.end>=n.end))});else if(naik<8){const sb=p.children.filter(c=>c.type==="JSXElement"&&c.end<=n.start);const lb=sb.reverse().find(c=>/^(label|Label)$/.test(nm(c.openingElement.name))||/label|text-fs-1[12].*font-bold/.test(S(f,c.openingElement))&&/^(span|p|div)$/.test(nm(c.openingElement.name)));if(lb)label=teksJsx(f,lb)||nilaiAtr(f,atr(lb.openingElement,"children"));}}if(isFn(p))break;p=p._p;naik++;}
  if(!label)label=nilaiAtr(f,atr(el,"label"));
  const aria=nilaiAtr(f,atr(el,"aria-label")||atr(el,"ariaLabel")),ph=nilaiAtr(f,atr(el,"placeholder")||atr(el,"emptyLabel"));
  const testid=nilaiAtr(f,atr(el,"data-testid")||atr(el,"testId"))||S(f,(atr(el,"data-testid")||atr(el,"testId"))?.value);
  const fw=(()=>{let p=n._p;while(p){if(isFn(p)){let q=p._p;if(p.type==="FunctionDeclaration"&&p.id)return p.id.name;if(q?.type==="VariableDeclarator")return q.id.name;}p=p._p;}return"";})();
  kotak.push({berkas:rel(f),baris:n.loc.start.line,jenis:nama,tipe,label:label.replace(/\s+/g," ").trim().slice(0,120),aria:aria.replace(/\s+/g," ").trim().slice(0,100),ph:ph.replace(/\s+/g," ").trim().slice(0,100),nilai:v?S(f,v.value).replace(/^\{|\}$/g,"").slice(0,120):"",ubah:oc?S(f,oc.value).replace(/^\{|\}$/g,"").slice(0,200):"",testid:testid.slice(0,60),komponen:fw,wajib:!!atr(el,"required"),mati:S(f,(atr(el,"disabled")||atr(el,"readOnly"))?.value).slice(0,80)});
 }}
const impBalik={};for(const f of semua)if(A[f])for(const t of A[f].imporF)(impBalik[rel(t)]=impBalik[rel(t)]||new Set()).add(rel(f));
fs.writeFileSync(OUT+"/pangg.json",JSON.stringify(pangg));fs.writeFileSync(OUT+"/kotak.json",JSON.stringify(kotak));fs.writeFileSync(OUT+"/imp.json",JSON.stringify(Object.fromEntries(Object.entries(impBalik).map(([k,v])=>[k,[...v]]))));
console.log("panggilan",pangg.length,"kunci",pangg.reduce((a,p)=>a+p.kunci.length,0),"tanpa kunci",pangg.filter(p=>!p.kunci.length).length,"kotak",kotak.length);
