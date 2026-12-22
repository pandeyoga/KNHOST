import json, sys, re, collections as C
d=[x for x in json.load(open(sys.argv[1])) if not x.get("gagal")]
seen=set(); D=[]
for x in d:
    k=(x.get("urlView") or x["view"], x["label"])
    if k in seen: continue
    seen.add(k); D.append(x)
S={}
for x in D: S.setdefault(x["urlView"] or x["view"], []).append(x)
N=len(S); dasar=[v[0] for v in S.values()]
print("layar unik",N,"keadaan",len(D),"belum siap",sum(not x.get("siap",True) for x in D))
norm=lambda s: re.sub(r"[^a-z0-9 ]"," ",s.lower()).split()
def mirip(a,b):
    A,B=set(norm(a)),set(norm(b)); return bool(A&B) and len(A&B)/max(1,min(len(A),len(B)))>=.6
ganda=[];beda=[];tanpa=[]
for x in dasar:
    tb=(x["topbar"] or {}).get("t",""); vt=[h for h in x["h"] if "view-title" in h["kelas"] or h["tag"]=="H1"]
    if vt and mirip(tb,vt[0]["t"]):
        ganda.append(x["view"]); 
        if tb.strip()!=vt[0]["t"].strip(): beda.append((x["view"],tb,vt[0]["t"]))
    if not vt: tanpa.append(x["view"])
print("judul ditulis lagi di isi:",len(ganda),"| di antaranya namanya berbeda:",len(beda),"| tanpa kepala halaman di isi:",len(tanpa))
for b in beda[:8]: print("   ",b)
print("judul bilah atas terpotong:",sum((x["topbar"] or {}).get("potong",False) for x in dasar))
print("tab hub ada:",sum(x["hubY"] is not None for x in dasar),"| tab hub + tab tingkat dua:",sum(x["hubY"] is not None and any(not t["hub"] for t in x["tab"]) for x in dasar))
print("tab membungkus >1 baris: hub",[x["view"] for x in dasar if x["barisHub"]>1],"| dalam layar",[x["view"] for x in dasar if x["barisTab"]>1 and len([t for t in x['tab'] if not t['hub']])>6])
print("pita PT:",sum(x["pitaPT"] for x in dasar),"tanpa nominal Rp:",[x["view"] for x in dasar if x["pitaPT"] and not any(y["adaRp"] for y in S[x["urlView"] or x["view"]])])
print("isi berhenti <45% tinggi layar:",len([x for x in dasar if x["isiSampai"]<45]),[x["view"] for x in dasar if x["isiSampai"]<45][:60])
print("id mentah:",{x["view"]:x["idMentah"][:2] for x in D if x["idMentah"]})
print("geser samping:",[ (x["view"],x["geserSamping"]) for x in dasar if x["geserSamping"]>2])
pt=C.Counter(); ex={}
for x in dasar:
    u={p["t"] for p in x["potong"] if not p["atas"] and not p["petunjuk"]}; 
    if u: pt[x["view"]]=len(u); ex[x["view"]]=list(u)[:2]
print("layar dgn teks terpotong tanpa petunjuk:",len(pt),pt.most_common(6),[ex[k] for k,_ in pt.most_common(3)])
kn=[(x["nama"],len(x["kartu"]),sum(k["nol"] for k in x["kartu"])) for x in D if len(x["kartu"])>=4]
print("keadaan dgn >=5 kartu angka:",sum(n>=5 for _,n,_ in kn),"| semua kartu nol:",sum(n==z for _,n,z in kn),[a for a,n,z in kn if n==z][:12]); print("kartu tidak bisa diklik:",sum(not k["klik"] for x in D for k in x["kartu"]),"/",sum(len(x["kartu"]) for x in D))
print("kartu selebar >900px:",sorted({x["nama"] for x in D for k in x["kartu"] if k["lebar"]>900}))
fs=C.Counter(); [fs.update({k:1 for k in x["ukuran"]}) for x in dasar]
print("ukuran huruf dipakai:",len(fs),sorted(((float(k),v) for k,v in fs.items())))
print("rata-rata ukuran huruf per layar:",round(sum(len(x["ukuran"]) for x in dasar)/N,1),"maks",max((len(x["ukuran"]),x["view"]) for x in dasar))
# sumber rupa kepala tabel
src=C.Counter(); 
for x in D:
    for t in x["th"]: src[("data-table" if "data-table" in t["c"] else "head-wrap" if "head-wrap" in t["c"] else "mentah", t["f"])]+=1
print("kepala tabel menurut sumber:"); [print("   ",v,k) for k,v in src.most_common(14)]
