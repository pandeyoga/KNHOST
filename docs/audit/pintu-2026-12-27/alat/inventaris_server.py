#!/usr/bin/env python3
"""Daftar induk sisi server untuk audit pintu ganda (hanya membaca kode).

Keluaran (folder `daftar/`):
  server_aksi.jsonl    satu baris per rute yang bukan GET: id, metode, alamat, berkas:baris, izin, layanan yang dipanggil, koleksi yang ditulis
  server_baca.jsonl    satu baris per rute GET, dengan tanda `hitung` bila menjumlah atau mengelompokkan
  server_lain.jsonl    pintu tanpa layar: tugas terjadwal, dan rute publik/alat ikut ditandai di server_aksi
  penulis_koleksi.json koleksi → fungsi yang menulisnya langsung (berkas:baris, operasi, kolom yang ditulis)

Alamat dan awalannya diambil dari aplikasi yang benar-benar dirakit (`server.app.routes`), jadi tidak ada rute yang terlewat
karena salah baca awalan. Koleksi yang ditulis ditelusuri lewat pohon panggilan (AST): batas atas, bukan bukti bahwa
semuanya selalu ditulis.
"""
from __future__ import annotations
import ast, inspect, json, os, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]; B = ROOT / "backend"; OUT = Path(__file__).resolve().parents[1] / "daftar"
TULIS = {"insert_one", "insert_many", "update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace",
         "delete_one", "delete_many", "find_one_and_delete", "bulk_write"}
LEWATI = re.compile(r"(^|/)(tests?|tests_mem|tools|scripts|__pycache__)/|(^|/)(test_|backend_test|seed_|_smoke|_fase)")
# prasarana: dipanggil hampir semua rute, tidak menunjukkan pekerjaan
PRASARANA = re.compile(r"^(dependencies|auth|db|request_context|core_utils|pagination|entity_scope|idempotency|services\.(doc_events|notif|audit|owner_scope|lingkup_gudang|config_service|role_registry|wa_|turn_notification|notification|book_date|atomic_claim|saga_lock|penomoran|numbering|log_retention|ai_ops_metrics))")
HITUNG = re.compile(r"\$group|\$sum|\bsum\(|aggregate\(|\$facet|count_documents")

fn, mod_imp, konst, berkas = {}, {}, {}, {}

def nama_modul(p: Path) -> str:
    return str(p.relative_to(B)).removesuffix(".py").replace("/", ".").removesuffix(".__init__")

for p in sorted(B.rglob("*.py")):
    if LEWATI.search(str(p.relative_to(B))): continue
    try: t = ast.parse(p.read_text(encoding="utf8"))
    except SyntaxError as e: print("lewati", p, e); continue
    m = nama_modul(p); berkas[m] = (str(p.relative_to(ROOT)), t)

def impor(node, m):
    hasil = {}
    for n in ast.walk(node):
        if isinstance(n, ast.Import):
            for a in n.names: hasil[a.asname or a.name.split(".")[0]] = ("mod", a.name if a.asname else a.name.split(".")[0])
        elif isinstance(n, ast.ImportFrom):
            asal = n.module or ""
            if n.level:
                ind = m.split(".")[: -n.level]; asal = ".".join(ind + ([asal] if asal else []))
            for a in n.names:
                penuh = f"{asal}.{a.name}" if asal else a.name
                hasil[a.asname or a.name] = ("mod", penuh) if penuh in berkas else ("nama", asal, a.name)
    return hasil

for m, (f, t) in berkas.items():
    mod_imp[m] = impor(t, m); konst[m] = {}
    for n in t.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for g in n.targets:
                if isinstance(g, ast.Name): konst[m][g.id] = n.value.value
    def daftar(badan, awal=""):
        for n in badan:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)): fn[(m, awal + n.name)] = n
            elif isinstance(n, ast.ClassDef): daftar(n.body, n.name + ".")
            elif isinstance(n, (ast.If, ast.Try)): daftar(n.body, awal)
    daftar(t.body)

def cari_konst(m, nama, dalam=0):
    if nama in konst.get(m, {}): return konst[m][nama]
    i = mod_imp.get(m, {}).get(nama)
    return cari_konst(i[1], i[2], dalam + 1) if i and i[0] == "nama" and dalam < 4 else None

def koleksi_dari(x, m, lokal):
    """`db.sales_orders`, `db[COLL]`, `db["x"]`, nama lokal yang berisi salah satunya."""
    if isinstance(x, ast.Attribute):
        if isinstance(x.value, ast.Name) and x.value.id in ("db", "_db", "database"): return x.attr
        if isinstance(x.value, ast.Attribute) and x.value.attr == "db": return x.attr
    if isinstance(x, ast.Subscript) and (getattr(x.value, "id", "") in ("db", "_db") or getattr(x.value, "attr", "") == "db"):
        s = x.slice
        if isinstance(s, ast.Constant): return str(s.value)
        if isinstance(s, ast.Name): return cari_konst(m, s.id) or lokal.get(s.id) or f"?{s.id}"
        if isinstance(s, ast.Attribute) and isinstance(s.value, ast.Name):
            i = mod_imp[m].get(s.value.id)
            if i and i[0] == "mod": return cari_konst(i[1], s.attr) or f"?{s.attr}"
        return "?dinamis"
    if isinstance(x, ast.Name) and x.id in lokal: return lokal[x.id]
    return None

def kolom(call):
    k = set()
    for a in call.args[1:2] or call.args[:1]:
        for d in ast.walk(a):
            if isinstance(d, ast.Dict):
                for q in d.keys:
                    if isinstance(q, ast.Constant) and isinstance(q.value, str) and not q.value.startswith("$"): k.add(q.value.split(".")[0])
    return sorted(k)[:25]

info = {}
for (m, nama), node in fn.items():
    imp = {**mod_imp[m], **impor(node, m)}; lokal, tulis, panggil = {}, [], set()
    for n in ast.walk(node):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            c = koleksi_dari(n.value, m, lokal)
            if c: lokal[n.targets[0].id] = c
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in TULIS:
            c = koleksi_dari(n.func.value, m, lokal)
            if c: tulis.append({"koleksi": c, "op": n.func.attr, "baris": n.lineno, "kolom": kolom(n)})
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
            i = imp.get(n.func.value.id)
            if i and i[0] == "mod" and i[1].endswith(("pintu_status",)) and n.args:
                a = n.args[0]; c = a.value if isinstance(a, ast.Constant) else (cari_konst(m, a.id) if isinstance(a, ast.Name) else None)
                tulis.append({"koleksi": str(c or "?dinamis"), "op": "pintu_status." + n.func.attr, "baris": n.lineno,
                              "kolom": sorted({q.value for d in n.args[2:3] for z in ast.walk(d) if isinstance(z, ast.Dict) for q in z.keys if isinstance(q, ast.Constant) and isinstance(q.value, str) and not q.value.startswith("$")})[:25]})
        # rujukan fungsi (dipanggil atau dititipkan ke gather/latar)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            i = imp.get(n.value.id)
            if i and i[0] == "mod" and (i[1], n.attr) in fn: panggil.add((i[1], n.attr))
            elif n.value.id in ("self", "cls") and "." in nama and (m, nama.split(".")[0] + "." + n.attr) in fn: panggil.add((m, nama.split(".")[0] + "." + n.attr))
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            i = imp.get(n.id)
            if i and i[0] == "nama" and (i[1], i[2]) in fn: panggil.add((i[1], i[2]))
            elif (m, n.id) in fn and n.id != nama: panggil.add((m, n.id))
    info[(m, nama)] = {"tulis": tulis, "panggil": panggil}

_tutup = {}
def penutup(k):
    """Semua fungsi yang terjangkau, tidak menembus prasarana."""
    if k in _tutup: return _tutup[k]
    dilihat, tumpuk = {k}, [k]
    while tumpuk:
        for q in info.get(tumpuk.pop(), {}).get("panggil", ()):
            if q not in dilihat and not PRASARANA.search(q[0]): dilihat.add(q); tumpuk.append(q)
    _tutup[k] = dilihat; return dilihat

def izin(node):
    h = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = getattr(n.func, "id", getattr(n.func, "attr", ""))
            if re.search(r"require|izin|perm|wajib|boleh", f):
                h.append(f + "(" + ",".join(str(a.value) for a in n.args if isinstance(a, ast.Constant)) + ")")
    return sorted(set(h))[:8]

def izin_dalam(k, dalam=2):
    """Izin yang diperiksa rute ini, termasuk lewat pembungkus di berkas yang sama (mis. `_act`, `_ctx`)."""
    h = set(izin(fn[k]))
    if dalam: h |= {x for q in info[k]["panggil"] if q[0] == k[0] for x in izin_dalam(q, dalam - 1)}
    return h

def baris_rute(r, metode, idx):
    e = inspect.unwrap(r.endpoint); m = e.__module__; nama = e.__qualname__; k = (m, nama)
    if k not in fn: return {"id": idx, "metode": metode, "alamat": r.path, "fungsi": f"{m}.{nama}", "kode": f"{m}:?", "izin": [], "layanan": [], "tulis": []}
    node = fn[k]; jangkau = penutup(k); kol = defaultdict(set)
    for q in jangkau:
        for w in info.get(q, {}).get("tulis", ()): kol[w["koleksi"]].add(f"{q[0]}.{q[1]}")
    langsung = sorted({f"{a.removeprefix('services.')}.{b}" for a, b in info[k]["panggil"] if a.startswith("services") and not PRASARANA.search(a)})
    d = ast.get_docstring(node) or ""
    return {"id": idx, "metode": metode, "alamat": r.path, "fungsi": f"{m}.{nama}", "kode": f"{berkas[m][0]}:{node.lineno}", "uraian": d.strip().split("\n")[0][:160],
            "izin": sorted(izin_dalam(k))[:12], "layanan": langsung[:20], "tulis": {c: len(v) for c, v in sorted(kol.items())},
            "tulis_langsung_di_rute": sorted({w["koleksi"] for w in info[k]["tulis"]})}

def main():
    sys.path.insert(0, str(B)); os.chdir(B)
    import server  # noqa: E402  (butuh MONGO_URL/DB_NAME; tidak ada tulisan sebelum aplikasi menyala)
    aksi, baca = [], []
    rute = sorted(((r.path, met, r) for r in server.app.routes if getattr(r, "endpoint", None) and getattr(r, "methods", None) for met in r.methods if met not in ("HEAD", "OPTIONS")), key=lambda x: (inspect.unwrap(x[2].endpoint).__module__, x[0], x[1]))
    lihat = set()
    for alamat, met, r in rute:
        if (alamat, met) in lihat: continue
        lihat.add((alamat, met))
        if met == "GET":
            b = baris_rute(r, met, f"B{len(baca)+1:04d}"); k = tuple(b["fungsi"].rsplit(".", 1))
            teks = "".join(ast.unparse(fn[q]) for q in penutup((inspect.unwrap(r.endpoint).__module__, inspect.unwrap(r.endpoint).__qualname__)) if q in fn)[:400000] if b["kode"][-1] != "?" else ""
            b["hitung"] = bool(HITUNG.search(teks)); b.pop("tulis_langsung_di_rute", None); baca.append(b)
        else: aksi.append(baris_rute(r, met, f"A{len(aksi)+1:04d}"))
    OUT.mkdir(exist_ok=True)
    w = lambda n, d: (OUT / n).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in d), encoding="utf8")
    w("server_aksi.jsonl", aksi); w("server_baca.jsonl", baca)
    from services.scheduler_service import JOBS
    w("server_lain.jsonl", [{"id": f"J{i+1:03d}", "jenis": "terjadwal", "kunci": j["id"], "nama": j["label"], "uraian": j.get("description", "")[:300]} for i, j in enumerate(JOBS)])
    pk = defaultdict(list)
    for (m, nama), i in sorted(info.items()):
        for x in i["tulis"]: pk[x["koleksi"]].append({"fungsi": f"{m}.{nama}", "kode": f"{berkas[m][0]}:{x['baris']}", "op": x["op"], "kolom": x["kolom"]})
    (OUT / "penulis_koleksi.json").write_text(json.dumps(pk, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf8")
    print("aksi", len(aksi), "baca", len(baca), "baca yang menghitung", sum(b["hitung"] for b in baca), "tugas terjadwal", len(JOBS), "koleksi", len(pk), "tulisan langsung", sum(map(len, pk.values())))
    print("aksi tanpa jejak tulis", sum(not a["tulis"] for a in aksi), "rute menulis langsung", sum(bool(a["tulis_langsung_di_rute"]) for a in aksi if "tulis_langsung_di_rute" in a), "fungsi tak terbaca", sum(a["kode"].endswith("?") for a in aksi))

main()
