#!/usr/bin/env python3
"""INV-PINTU-04: kolom penting hanya ditulis di pintunya.

KENAPA. 199 temuan audit 27 Des 2026 (38 berat) lahir karena aturan dipasang di tombol, sedangkan tulisannya bisa dilakukan dari mana saja. Pemeriksa yang
sudah ada menjaga status roll dan status dokumen bernomor; panjang, grade, gudang, pemilik, harga pokok, tahap, dan sisa tagihan tidak dijaga siapa pun.

APA YANG DIHITUNG. Setiap tulisan langsung ke basis data (`db.<koleksi>.update/replace/find_one_and_update/bulk_write`, `pintu_status.*`) yang `$set`,
`$inc`, `$setOnInsert`, atau pipelinenya memuat kolom di `data/satu_pintu/kolom_penting.json`, di luar berkas atau fungsi pintunya. Kolom `lahir` =
penyisipan dokumen baru (`insert_*`). Isian yang dirakit di fungsi yang sama, di fungsi pembantu, dan yang dititipkan ke
`roll_state.transition(extra_set=…)` ikut dibaca (yang terakhir lolos dari verify_roll_status_writer).
Isian yang datang dari pemanggil dan tidak terbaca dilaporkan sebagai "tidak terbaca", tidak dituduh.

MENAHAN per (kolom, fungsi): fungsi baru yang menulis kolom penting ditahan walau berkasnya sudah punya penulis lain. Fungsi yang hanya berganti nama di
modul yang sama tidak ditahan.

TIDAK MENANGKAP: tulisan lewat pintu tetapi dengan aturan yang salah, tulisan yang kolomnya baru diketahui saat berjalan, dan skrip di luar aplikasi.

Pakai: python scripts/guardrails/verify_pintu_penulis_kolom.py [--daftar] [--rapikan] [--self-test]
"""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Set, Tuple

import _satu_pintu as D
from _satu_pintu import Bagian, Hasil, Masalah
from verify_roll_status_writer import _Fn

SETEL = {"$set", "$setOnInsert", "$inc", "$min", "$max", "$mul", "$addFields"}


class Isian:
    """Kunci dokumen yang ditulis. Menelusuri variabel di fungsi yang sama, `**isian`, pilihan `a if b else c`, kunci f-string, dan fungsi pembantu
    yang mengembalikan kamus (`{"$set": tulisan(rencana)}`). "?" = ada bagian yang tidak terbaca."""

    def __init__(self, srv: D.Server, k: Tuple[str, str], fn: _Fn):
        self.srv, self.k, self.fn = srv, k, fn

    def teks_kunci(self, n) -> str:
        if isinstance(n, ast.Constant):
            return str(n.value)
        if isinstance(n, ast.Name):
            return self.srv.teks_konstan(self.k[0], n.id) or "?"
        if isinstance(n, ast.JoinedStr):
            h = ""
            for v in n.values:
                t = v.value if isinstance(v, ast.Constant) else self.srv.teks_dari(v.value, self.k[0]) if isinstance(v, ast.FormattedValue) else None
                if t is None:
                    return h if h.strip("$.") else "?"
                h += str(t)
            return h
        return self.srv.teks_dari(n, self.k[0]) or "?"

    def pasangan(self, n, dalam=0) -> List[Tuple[str, ast.AST]]:
        h: List[Tuple[str, ast.AST]] = []
        if n is None or dalam > 6:
            return [("?", n)]
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                h += self.pasangan(v, dalam + 1) if k is None else [(self.teks_kunci(k), v)]
        elif isinstance(n, ast.DictComp):
            h.append((self.teks_kunci(n.key), n.value))
        elif isinstance(n, ast.IfExp):
            h += self.pasangan(n.body, dalam + 1) + self.pasangan(n.orelse, dalam + 1)
        elif isinstance(n, ast.BoolOp):
            for v in n.values:
                h += self.pasangan(v, dalam + 1)
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr):
            h += self.pasangan(n.left, dalam + 1) + self.pasangan(n.right, dalam + 1)
        elif isinstance(n, ast.Await):
            h += self.pasangan(n.value, dalam)
        elif isinstance(n, ast.Constant) and n.value is None:
            pass
        elif isinstance(n, ast.Call):
            f = getattr(n.func, "attr", getattr(n.func, "id", ""))
            if f in ("dict", "finish_set", "deepcopy", "copy"):
                for a in n.args[:1]:
                    q = self.pasangan(a, dalam + 1); h += [("$set", x) for x in [a]] if f == "finish_set" else q
                h += [(w.arg, w.value) if w.arg else ("?", w.value) for w in n.keywords]
            else:
                h += self.dari_fungsi(n, dalam)
        elif isinstance(n, ast.Name):
            ada = False
            for v in self.fn.assign.get(n.id, []):
                ada = True; h += self.pasangan(v, dalam + 1)
            for rantai, v in self.fn.sub.get(n.id, []):
                ada = True
                if rantai and rantai[-1] == "**":
                    q = self.pasangan(v, dalam + 1); h += q if len(rantai) == 1 else [(rantai[0] or "?", v)]
                elif len(rantai) == 1:
                    h.append((rantai[0] or "?", v))
                elif rantai:
                    h.append((rantai[0] or "?", ast.Dict(keys=[ast.Constant(rantai[1] or "?")], values=[v])))
            if not ada:
                h.append(("?", n))
        else:
            h.append(("?", n))
        return h

    def dari_fungsi(self, n: ast.Call, dalam: int) -> List[Tuple[str, ast.AST]]:
        m = self.k[0]; tujuan = None
        if isinstance(n.func, ast.Name):
            i = self.srv.imp[m].get(n.func.id) or self.srv._impor(self.srv.fn[self.k], m).get(n.func.id)
            tujuan = (i[1], i[2]) if i and i[0] == "nama" else (m, n.func.id)
        elif isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
            i = self.srv.imp[m].get(n.func.value.id) or self.srv._impor(self.srv.fn[self.k], m).get(n.func.value.id)
            tujuan = (i[1], n.func.attr) if i and i[0] == "mod" else None
        node = self.srv.fn.get(tujuan) if tujuan else None
        if node is None or dalam > 4:
            return [("?", n)]
        lain = Isian(self.srv, tujuan, _Fn(node)); h = []
        for r in D.simpul(node):
            if isinstance(r, ast.Return) and r.value is not None:
                h += lain.pasangan(r.value, dalam + 2)
        return h or [("?", n)]

    def kolom(self, upd, op: str, dalam=0) -> Set[str]:
        h: Set[str] = set()

        def tambah(ps):
            for k, _ in ps:
                p = [x for x in k.split(".") if x and not x.startswith("$")]; h.add(".".join(p) if p and k != "?" else "?")
        if upd is None:
            return {"?"}
        if op.endswith(("replace_one", "find_one_and_replace", "ganti")) or op.startswith("insert"):
            tambah(self.pasangan(upd)); return h
        if isinstance(upd, ast.List):
            return set().union(*(self.kolom(x, op, dalam + 1) for x in upd.elts)) if upd.elts else set()
        if isinstance(upd, ast.BinOp) and isinstance(upd.op, ast.Add):
            return self.kolom(upd.left, op, dalam + 1) | self.kolom(upd.right, op, dalam + 1)
        if isinstance(upd, ast.Name) and dalam < 4 and any(isinstance(v, (ast.List, ast.BinOp)) for v in self.fn.assign.get(upd.id, [])):
            return set().union(*(self.kolom(v, op, dalam + 1) for v in self.fn.assign[upd.id]))
        for k, v in self.pasangan(upd):
            if k in SETEL:
                tambah(self.pasangan(v))
            elif k == "?":
                h.add("?")
        return h


def tulisan(srv: D.Server) -> List[Tuple[str, str, Tuple[str, str], int, Set[str]]]:
    """[(koleksi, operasi, fungsi, baris, kolom)] seluruh aplikasi."""
    h = []
    for k, node in srv.fn.items():
        if k[0] == "bootstrap":   # data contoh, dijalankan sebelum ada pemakai
            continue
        isi = None
        for c, op, call in srv.tulisan(k):
            isi = isi or Isian(srv, k, _Fn(node))
            if op == "bulk_write":
                kol: Set[str] = set()
                for x in D.simpul(node):
                    if isinstance(x, ast.Call) and getattr(x.func, "id", getattr(x.func, "attr", "")) in ("UpdateOne", "UpdateMany", "ReplaceOne", "InsertOne") and x.args:
                        kol |= isi.kolom(x.args[1] if len(x.args) > 1 else x.args[0], "update_one")
                h.append((c, op, k, call.lineno, kol or {"?"})); continue
            if op.startswith("pintu_status."):
                a = call.args[2] if len(call.args) > 2 else next((q.value for q in call.keywords if q.arg in ("ubah", "update", "isi", "dok")), None)
            else:
                i = 0 if op.startswith("insert") else 1
                a = call.args[i] if len(call.args) > i else next((q.value for q in call.keywords if q.arg in ("update", "replacement", "document", "documents")), None)
            if op in ("delete_one", "delete_many", "find_one_and_delete"):
                continue
            h.append((c, op, k, call.lineno, isi.kolom(a, op)))
        # `roll_state.transition(..., extra_set={"length_remaining": 0})`: statusnya lewat pintu, tetapi kolom lain ditulis pemanggilnya
        for n in D.simpul(node):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "transition" and isinstance(n.func.value, ast.Name) \
                    and k[0] != "services.roll_state":
                i = srv.imp[k[0]].get(n.func.value.id) or srv._impor(node, k[0]).get(n.func.value.id)
                if i and i[1].endswith("roll_state"):
                    isi = isi or Isian(srv, k, _Fn(node)); kol = set()
                    for w in n.keywords:
                        if w.arg == "extra_set":
                            kol |= {x.split(".")[0] for x, _ in isi.pasangan(w.value)}
                        elif w.arg == "pipeline":
                            kol |= isi.kolom(w.value, "update_one")
                    kol -= {"status"}   # statusnya sendiri memang lewat pintu
                    if kol:
                        h.append(("inventory_rolls", "titip_transition", k, n.lineno, kol))
    return h


def nilai(srv: D.Server, aturan: Dict[str, dict]) -> Tuple[Dict[str, Masalah], Counter, Counter]:
    """→ (tulisan di luar pintu, jumlah fungsinya per kolom, jumlah tulisan yang tidak terbaca per kolom)."""
    kini, per, buta = {}, Counter(), Counter()
    menurut = defaultdict(list)
    for nama, a in aturan.items():
        menurut[a["koleksi"]].append((nama, a))
    for c, op, (m, f), baris, kol in tulisan(srv):
        for nama, a in menurut.get(c, ()):
            if any(m == p or f"{m}.{f}" == p for p in a["pintu"]):
                continue
            lahir = op.startswith("insert")
            if a["kolom"] == ["lahir"]:
                kena = lahir
            else:
                if lahir or (op.startswith("pintu_status.") and "pintu_status" in a["pintu"]):
                    continue
                kena = bool(set(a["kolom"]) & kol)
                if not kena and "?" in kol:
                    buta[nama] += 1
            q = f"{nama}|{m}.{f}"
            if kena and q not in kini:
                per[nama] += 1
                kini[q] = Masalah(f"{m}.{f} " + (f"membuat {a.get('awam', nama)} di luar pintunya." if a["kolom"] == ["lahir"] else f"mengubah {a.get('awam', nama)} di luar pintunya ({', '.join(sorted(set(a['kolom']) & kol))})."),
                                  f"{srv.pohon[m][0]}:{baris}", a.get("resmi") or ", ".join(a["pintu"]) or "belum ada satu fungsinya",
                                  "Panggil pintunya. Kalau pintunya belum punya fungsi yang cocok, tambahkan di sana, bukan di sini." if a["pintu"] else
                                  "Pintunya belum dibuat, jadi jangan menambah penulis lagi: panggil fungsi yang sudah menulisnya, atau buat pintunya dulu dan pindahkan yang lama ke sana.",
                                  ", ".join(sorted(set(a["kolom"]) & kol)))
    return kini, per, buta


def periksa(k: D.Keadaan, dasar: Optional[Dict[str, str]] = None) -> Hasil:
    kini, per, buta = nilai(k.srv, k.kolom)
    b = Bagian("penulis_kolom", kini, "Fungsi yang menulis kolom penting di luar pintunya. Hanya boleh menyusut.", dasar)
    for q in b.baru:   # kolom yang pintunya belum ada: sebut penulis yang sudah ada supaya tidak lahir satu lagi
        nama = q.split("|")[0]; lama = [x.split("|")[1] for x in b.dasar if x.startswith(nama + "|")]
        if not k.kolom[nama]["pintu"] and lama:
            kini[q].pintu += "; yang sudah menulisnya: " + ", ".join(lama[:3])
    return Hasil("INV-PINTU-04", "kolom penting hanya ditulis di pintunya", [b], len(k.srv.fn),
                 [f"{len(k.kolom)} kelompok kolom · " + " · ".join(f"{n} {per[n]}" for n in k.kolom if per[n]),
                  f"tulisan yang isinya tidak terbaca (dilaporkan, tidak dituduh): {sum(buta.values())}"])


def uji_diri() -> int:
    A = {"grade": {"koleksi": "inventory_rolls", "kolom": ["grade"], "pintu": ["services.grade"], "keadaan": "ada"},
         "terima": {"koleksi": "purchase_orders", "kolom": ["items.received_qty"], "pintu": [], "keadaan": "belum"},
         "lahir": {"koleksi": "inventory_rolls", "kolom": ["lahir"], "pintu": ["services.lahir.buat"], "keadaan": "ada"},
         "status": {"koleksi": "sales_orders", "kolom": ["status"], "pintu": ["pintu_status"], "keadaan": "ada"}}
    kasus = [
        ("set langsung", 'async def f():\n    await db.inventory_rolls.update_one({}, {"$set": {"grade": "B"}})\n', "services/x.py", ["grade|services.x.f"]),
        ("dict dirakit bertahap", 'async def f():\n    s = {"a": 1}\n    s["grade"] = "B"\n    await db["inventory_rolls"].update_many({}, {"$set": s})\n', "services/x.py", ["grade|services.x.f"]),
        ("di pintunya", 'async def f():\n    await db.inventory_rolls.update_one({}, {"$set": {"grade": "B"}})\n', "services/grade.py", []),
        ("grade hanya di saringan", 'async def f():\n    await db.inventory_rolls.update_one({"grade": "A"}, {"$set": {"x": 1}})\n', "services/x.py", []),
        ("kolom di dalam baris", 'async def f():\n    await db.purchase_orders.update_one({}, {"$inc": {"items.$.received_qty": 5}})\n', "services/x.py", ["terima|services.x.f"]),
        ("tanda di dalam baris bukan kolomnya", 'async def f():\n    await db.sales_orders.update_one({}, {"$set": {"status.ket": 1}})\n', "services/x.py", []),
        ("bulk_write", 'async def f():\n    await db.inventory_rolls.bulk_write([UpdateOne({}, {"$set": {"grade": "C"}})])\n', "services/x.py", ["grade|services.x.f"]),
        ("isian dari fungsi pembantu", 'def isi(r):\n    return {"grade": r}\nasync def f(r):\n    await db.inventory_rolls.update_one({}, {"$set": isi(r)})\n', "services/x.py", ["grade|services.x.f"]),
        ("titipan lewat roll_state.transition", 'from services import roll_state as rs\nasync def f(r):\n    await rs.transition(r, "consumed", extra_set={"grade": "C"})\n', "services/x.py", ["grade|services.x.f"]),
        ("lahir di luar pintu", 'async def f():\n    await db.inventory_rolls.insert_one({"grade": "A"})\n', "routers/x.py", ["lahir|routers.x.f"]),
        ("lahir di fungsi pintunya, fungsi lain tetap merah", 'async def buat():\n    await db.inventory_rolls.insert_one({})\nasync def lain():\n    await db.inventory_rolls.insert_many([])\n', "services/lahir.py", ["lahir|services.lahir.lain"]),
        ("status lewat pintu_status", 'from services import pintu_status\nasync def f():\n    await pintu_status.tulis("sales_orders", {}, {"$set": {"status": "x"}})\n', "services/x.py", []),
        ("status langsung", 'async def f():\n    await db.sales_orders.update_one({}, {"$set": {"status": "x"}})\n', "services/x.py", ["status|services.x.f"]),
    ]
    bantu = {"services/pintu_status.py": "async def tulis(*a): ...\n", "services/roll_state.py": "async def transition(*a, **k): ...\n"}
    hasil = [(n, sorted(nilai(D.Server({berkas: src, **bantu}), A)[0]), harap) for n, src, berkas, harap in kasus]
    k = lambda *f: D.Keadaan(D.Server({"services/x.py": "".join(f'async def {n}():\n    await db.inventory_rolls.update_one({{}}, {{"$set": {{"grade": "B"}}}})\n' for n in f), **bantu}), D.Layar({}),  # noqa: E731
                             {"kolom_penting": {"grade": {**A["grade"], "awam": "mutu roll", "resmi": "putusan di SPK Inspeksi"}}})
    dasar = {"grade|services.x.lama": ""}; baru = periksa(k("lama", "kilat"), dasar).baru
    return D.uji("INV-PINTU-04", "penulis kolom penting (merah dan hijau)", hasil + [
        ("penulis lama tidak menahan", periksa(k("lama"), dasar).baru, []), ("fungsi yang berganti nama tidak menahan", periksa(k("nama_baru"), dasar).baru, []),
        ("penulis kedua di berkas yang sama menahan, pesannya menyebut pintunya", len(baru) == 1 and all(x in str(baru[0]) for x in ("services.x.kilat", "mutu roll", "putusan di SPK Inspeksi", "Panggil pintunya")), True)])


if __name__ == "__main__":
    D.utama(periksa, uji_diri)
