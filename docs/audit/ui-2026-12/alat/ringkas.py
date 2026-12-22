import json, sys, collections as C
d = [x for x in json.load(open(sys.argv[1])) if not x.get("gagal")]
# Layar yang dialihkan ke view lain tidak dihitung dua kali
seen=set(); D=[]
for x in d:
    k=(x.get("urlView") or x["view"], x["label"])
    if k in seen: continue
    seen.add(k); D.append(x)
V=lambda xs: len({x["urlView"] or x["view"] for x in xs})
print("keadaan unik", len(D), "| layar unik", V(D))
def tab(nama, kunci, get, n=9, filt=lambda i: True):
    c=C.Counter(); w=C.defaultdict(set)
    for x in D:
        for i in x[nama]:
            if filt(i): c[get(i)]+=1; w[get(i)].add(x["urlView"] or x["view"])
    tot=sum(c.values()); print(f"\n### {kunci}: {len(c)} rupa · {tot} tampil · di {len(set().union(*w.values())) if w else 0} layar")
    for k,v in sorted(c.items(), key=lambda kv:-len(w[kv[0]]))[:n]: print(f"  {len(w[k]):>4} layar {v:>5}x  {k}   mis. {', '.join(sorted(w[k])[:3])}")
    return c,w
tab("th","KEPALA TABEL (ukuran/tebal/huruf/warna)",lambda i:i["f"],14)
tab("th","KEPALA TABEL + jarak",lambda i:i["f"]+" "+i["pad"],4)
tab("tabel","BARIS TABEL (ukuran huruf + jarak)",lambda i:i["f"]+" "+i["pad"],10,lambda i:i["f"])
tb=[i for x in D for i in x["tabel"]]; print("tabel tanpa kepala kolom:",sum(not i["kepala"] for i in tb),"dari",len(tb))
tab("kartu","KARTU ANGKA",lambda i:i["f"],14)
tab("tab","TAB tidak aktif",lambda i:i["f"]+" warna "+i["warna"]+(" [hub]" if i["hub"] else ""),12,lambda i:not i["aktif"])
tab("lencana","LENCANA (tanpa warna)",lambda i:i["f"],12)
tab("lencana","LENCANA jenis",lambda i:i["jenis"],5)
print("kombinasi warna lencana:",len({i["warna"] for x in D for i in x["lencana"]}))
tab("tombol","TOMBOL (tinggi/huruf/tebal/sudut)",lambda i:i["f"],10)
tab("tombol","TOMBOL UTAMA berwarna",lambda i:i["f"]+" "+i["warna"],10,lambda i:i["utama"])
tab("isian","ISIAN",lambda i:i["f"],12)
tab("isian","KOTAK CARI",lambda i:i["f"],6,lambda i:i["jenis"]=="cari")
tab("isian","KOTAK PILIH",lambda i:i["f"],8,lambda i:i["jenis"]=="pilih")
tab("kosong","KEADAAN KOSONG",lambda i:i["f"],10)
B=[x for x in D if x["tab"] is None]
