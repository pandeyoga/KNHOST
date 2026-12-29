#!/usr/bin/env python3
"""INV-PINTU-03: uang atau stok yang bisa dicatat harus bisa dibatalkan.

KENAPA. 32 temuan audit 27 Des 2026 (19 berat): pintu maju dibuat, pintu mundurnya tidak. Pesan penolakan kas berkata "batalkan lewat dokumen asalnya",
padahal dokumen asalnya tidak punya batal (PG-467, 472, 509, 551, 553, 555, 577). Orang lalu membuat catatan palsu supaya angkanya cocok.

TIGA PEMERIKSAAN:
  K  jenis kas (dibaca dari kode, tidak tergantung buku daftar): setiap `create_cash(ref_type="X")` harus punya pembatal, yaitu fungsi yang memanggil
     `kas_void_klaim` di layanan yang membuat X atau yang menyebut "X". Kas yang boleh dibatalkan langsung dari Transaksi Kas = "manual".
  P  pekerjaan: setiap baris buku daftar ber-`uang_stok` harus mengisi `batal`: {"lewat": pekerjaan} yang punya alamat hidup, atau
     {"tidak_perlu": alasan} yang disetujui pemilik. {"tidak_ada": …} = masalah lama yang harus turun.
  T  alamat simpan yang baru menyentuh kas, jurnal, atau roll dan pekerjaannya belum bertanda `uang_stok` = menahan, supaya pertanyaan "bagaimana
     membatalkannya" selalu dijawab saat lahir. Alamat yang pekerjaannya sendiri pembatalan tidak ditanya.

TIDAK MENANGKAP: pembatalan yang ada tetapi tidak mengembalikan semuanya (mis. PPN masukan tertinggal, PG-516), dan pembatalan yang ada di server tetapi
tidak punya tombol (PG-370; terlihat di verify_pintu_alamat_yatim). Keduanya butuh uji maju lalu mundur di basis data.

Pakai: python scripts/guardrails/verify_pintu_tanpa_batal.py [--daftar] [--rapikan] [--self-test]
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict
from typing import Dict, List, Set, Tuple

import _satu_pintu as D
from _satu_pintu import Bagian, Hasil, Masalah

VOID = {"batal_kas", "void_dokumen", "batalkan", "selama_dibalik", "tahan", "lanjutkan_batal"}
UANG = {"cash_transactions": "kas", "journal_entries": "jurnal", "inventory_rolls": "roll", "inventory_movements": "gerak stok"}


#: layanan yang seluruh isinya memang urusan mundur; kas yang dicarinya (`{"ref_type": "X"}`) di fungsi mana pun dianggap punya pembatal
MUNDUR = re.compile(r"(void|batal|mundur)_|_(void|batal|mundur)\b|_void_")


def _jenis_sekitar(srv: D.Server, m: str) -> List[str]:
    return sorted({v for n in D.simpul(srv.pohon[m][1])
                   if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) != "create_cash" for w in n.keywords if w.arg == "ref_type" for v in [srv.teks_dari(w.value, m)] if v})


def _impor(srv, k, nama):
    i = srv.imp[k[0]].get(nama) or srv._impor(srv.fn[k], k[0]).get(nama)
    return i[1] + ("." + i[2] if i and i[0] == "nama" else "") if i else ""


def jenis_kas(srv: D.Server) -> Tuple[Dict[str, List[str]], Dict[str, Set[str]], List[str]]:
    """→ (jenis → tempat lahirnya, layanan pembatal → teks yang disebutnya, tempat yang jenisnya tidak terbaca)."""
    lahir, pembatal, buta = defaultdict(list), defaultdict(set), []
    for k, node in srv.fn.items():
        for c in D.simpul(node):
            if not isinstance(c, ast.Call):
                continue
            f = getattr(c.func, "attr", getattr(c.func, "id", ""))
            if f == "create_cash":
                a = next((x.value for x in c.keywords if x.arg == "ref_type"), None); v = srv.teks_dari(a, k[0]) if a is not None else None
                tempat = f"{srv.pohon[k[0]][0]}:{c.lineno}"
                if v:
                    lahir[v].append(tempat)
                elif not k[0].endswith("cash_ledger"):
                    jenis = _jenis_sekitar(srv, k[0])   # `_insert_cash(intent)`: jenisnya ditulis pemanggilnya di modul yang sama
                    for v in jenis:
                        lahir[v].append(tempat)
                    if not jenis:
                        buta.append(f"{srv.pohon[k[0]][0]}:{k[1]}")
            elif f in VOID and "kas_void_klaim" in _impor(srv, k, c.func.value.id if isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name) else f):
                pembatal[k[0]] |= {n.value for n in D.simpul(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
                if MUNDUR.search(k[0]):
                    pembatal[k[0]] |= {v.value for n in D.simpul(srv.pohon[k[0]][1]) if isinstance(n, ast.Dict) for q, v in zip(n.keys, n.values)
                                       if isinstance(q, ast.Constant) and q.value == "ref_type" and isinstance(v, ast.Constant)}
    return lahir, pembatal, buta


PINTU_BATAL = "batal_kas atau void_dokumen di services/kas_void_klaim.py, dipanggil dari tombol batal dokumen asalnya"
TULIS_BATAL = "Buat pembatalnya di perubahan yang sama: tombol di dokumen asalnya, dengan alasan, dan semua yang ditulis saat maju dikembalikan."


def terdaftar(srv: D.Server) -> Set[str]:
    """Jenis kas yang pembatalnya didaftarkan di `services/pembatalan.py::KAS` (PP-41): satu mesin, jadi jenisnya tidak tertulis di dekat pemanggil
    `kas_void_klaim`. Bahwa pintu dan tombolnya sungguh ada diperiksa `verify_pembatal_kas.py` (INV-CASH-04)."""
    pohon = srv.pohon.get("services.pembatalan")
    for n in (pohon[1].body if pohon else ()):
        t = n.target if isinstance(n, ast.AnnAssign) else n.targets[0] if isinstance(n, ast.Assign) else None
        if isinstance(t, ast.Name) and t.id == "KAS" and isinstance(n.value, ast.Dict):
            return {q.value for q in n.value.keys if isinstance(q, ast.Constant)}
    return set()


def kas_tanpa_batal(srv: D.Server) -> Tuple[Dict[str, Masalah], List[str], int]:
    """→ (kas tanpa pembatal, tempat yang jenisnya tidak terbaca, jumlah jenis kas)."""
    lahir, pembatal, buta = jenis_kas(srv); h, daftar = {}, terdaftar(srv)
    for x, tempat in lahir.items():
        if x == "manual" or x in daftar or any(x in teks or x in m for m, teks in pembatal.items()):
            continue
        tanpa = [t for t in tempat if t.split(":")[0].removeprefix("backend/").removesuffix(".py").replace("/", ".") not in pembatal]
        if tanpa:
            h[f"kas|{x}"] = Masalah(f"Kas jenis '{x}' bisa dicatat tetapi tidak bisa dibatalkan.", ", ".join(tanpa), PINTU_BATAL, TULIS_BATAL)
    for t in buta:
        if t.split(":")[0].removeprefix("backend/").removesuffix(".py").replace("/", ".") not in pembatal:
            h[f"kas|?{t}"] = Masalah("Kas dicatat di sini tanpa pembatal, dan jenisnya baru diketahui saat berjalan.", t, PINTU_BATAL, "Tulis jenis kasnya sebagai teks tetap. " + TULIS_BATAL)
    return h, buta, len(lahir)


def kerja_tanpa_batal(k: D.Keadaan) -> Dict[str, Masalah]:
    kerja, rute, hidup = k.kerja, k.rute, set(k.simpan); h = {}
    pintu = defaultdict(set)
    for q, r in rute.items():
        for i in r["pekerjaan"]:
            if q in hidup:
                pintu[i].add(q)
    for i, p in kerja.items():
        for d in p.get("pintu", ()):
            pintu[i] |= set(d["rute"]) & hidup
    for i, p in kerja.items():
        if not p.get("uang_stok"):
            continue
        b = p.get("batal") or {}; lewat, apa = b.get("lewat"), ""
        if lewat and lewat not in kerja:
            apa = f"'{p['nama']}' katanya dibatalkan lewat '{lewat}', tetapi pekerjaan itu tidak ada di buku daftar."
        elif lewat and not pintu[lewat]:
            apa = f"'{p['nama']}' dibatalkan lewat '{kerja[lewat]['nama']}', tetapi pekerjaan itu tidak punya alamat yang hidup."
        elif not lewat and not b.get("tidak_perlu"):
            apa = f"'{p['nama']}' menyentuh uang atau stok tetapi tidak bisa dibatalkan" + (f" ({b['tidak_ada']})." if b.get("tidak_ada") else ".")
        if apa:
            h[f"kerja|{i}"] = Masalah(apa, f"{D.BUKU}/pekerjaan.json, baris {i}", k.pintu_resmi(i), TULIS_BATAL + " Lalu isi `batal` dengan id pekerjaan pembatalannya. "
                                      "Memang tidak perlu dibatalkan: tanya pemilik, tulis jawabannya di `tidak_perlu`.")
    return h


def dekat(srv: D.Server, k, n: int = 3) -> Set[Tuple[str, str]]:
    lihat, tepi = {k}, [k]
    for _ in range(n):
        tepi = [q for t in tepi for q in srv.panggil(t) if q not in lihat and not srv.PRASARANA.search(q[0])]; lihat |= set(tepi)
    return lihat


def tanpa_tanda(k: D.Keadaan) -> Dict[str, Masalah]:
    h, ingat = {}, {}; srv = k.srv; mundur = {(p.get("batal") or {}).get("lewat") for p in k.kerja.values()}
    for q, r in k.simpan.items():
        if any(k.kerja.get(i, {}).get("uang_stok") or i in mundur or i.partition(".")[2].startswith("batal") for i in k.rute.get(q, {}).get("pekerjaan", ())):
            continue
        kena = set()
        for t in dekat(srv, (r.modul, r.fungsi)):
            if t not in ingat:
                ingat[t] = {c for c, _, _ in srv.tulisan(t)} & set(UANG)
            kena |= ingat[t]
        if kena:
            i = next((i for i in k.rute.get(q, {}).get("pekerjaan", ()) if i in k.kerja), "")
            h[q] = Masalah(f"{q} mengubah {', '.join(UANG[c] for c in sorted(kena))}, tetapi cara membatalkannya belum dijawab.", f"{r.berkas}:{r.baris} {r.fungsi}",
                           f"{k.kerja[i]['nama']}: {k.pintu_resmi(i)}" if i else "", f"Isi `uang_stok: true` dan `batal` pada pekerjaannya di {D.BUKU}/pekerjaan.json. " + TULIS_BATAL)
    return h


def periksa(k: D.Keadaan, dasar: Dict[str, Dict[str, str]] = None) -> Hasil:
    d = lambda n: None if dasar is None else dasar.get(n, {})  # noqa: E731
    kas, buta, n = kas_tanpa_batal(k.srv); kerja = kerja_tanpa_batal(k); tanda = tanpa_tanda(k); uang = sum(bool(p.get("uang_stok")) for p in k.kerja.values())
    return Hasil("INV-PINTU-03", "uang atau stok yang bisa dicatat harus bisa dibatalkan",
                 [Bagian("tanpa_batal", {**kas, **kerja}, "Jenis kas dan pekerjaan uang atau stok yang belum bisa dibatalkan. Hanya boleh menyusut.", d("tanpa_batal")),
                  Bagian("tanpa_batal_tanda", tanda, "Alamat lama yang menyentuh uang atau stok dan pekerjaannya belum dinilai cara batalnya. Hanya boleh menyusut.", d("tanpa_batal_tanda"))],
                 n + uang + len(k.simpan),
                 [f"jenis kas {n}, tanpa pembatal {len(kas)} · pekerjaan uang atau stok {uang}, tanpa pembatalan {len(kerja)} · alamat yang cara batalnya belum dinilai {len(tanda)} · jenis kas yang tidak terbaca {len(buta)}"])


def uji_diri() -> int:
    S = {"services/a.py": 'from services import cash_ledger\nfrom services import kas_void_klaim\nJ = "sewa"\nasync def bayar():\n    await cash_ledger.create_cash(ref_type=J)\nasync def batal():\n    await kas_void_klaim.batal_kas("x")\n',
         "services/b.py": 'from services.cash_ledger import create_cash\nasync def bayar():\n    await create_cash(ref_type="denda")\n',
         "services/c.py": 'from services import cash_ledger\nasync def bayar():\n    await cash_ledger.create_cash(ref_type="pajak")\nasync def lain(r):\n    await cash_ledger.create_cash(ref_type=r)\n',
         "services/d.py": 'from services import kas_void_klaim as kv\nasync def void():\n    q = {"ref_type": "pajak"}\n    await kv.void_dokumen(q)\n',
         "services/cash_ledger.py": "async def create_cash(**k): ...\n",
         "services/f.py": 'from services import cash_ledger\nfrom services.kas_void_klaim import batal_kas\nasync def bayar():\n    await cash_ledger.create_cash(ref_type="kecil")\nasync def batal():\n    await batal_kas("x")\n',
         "services/kas_void_klaim.py": "async def batal_kas(x): ...\nasync def void_dokumen(x): ...\n",
         "routers/r.py": 'from fastapi import APIRouter\nfrom services import e\nrouter = APIRouter(prefix="/api")\n@router.post("/jual")\nasync def j():\n    await e.jual()\n@router.post("/catatan")\nasync def c():\n    await db.catatan.insert_one({})\n@router.post("/x/batal")\nasync def b(): ...\n',
         "services/h.py": 'from services import cash_ledger\nasync def _tulis(n):\n    await cash_ledger.create_cash(ref_type=n["j"])\nasync def bayar():\n    await _tulis(rakit(ref_type="tagihan"))\n',
         "services/tagihan_void_service.py": 'from services import kas_void_klaim as kv\nasync def cari():\n    return {"ref_type": "tagihan"}\nasync def batal():\n    await kv.batal_kas("x")\n',
         "services/e.py": "async def jual():\n    await db.cash_transactions.insert_one({})\n"}
    K = {"x.bayar": {"nama": "Bayar", "uang_stok": True, "batal": {"lewat": "x.batal"}, "pintu_resmi": "Form bayar"}, "x.batal": {"nama": "Batal"}, "y.bayar": {"nama": "Y", "uang_stok": True, "batal": {}},
         "z.potong": {"nama": "Z", "uang_stok": True, "batal": {"tidak_perlu": "sudah dipotong"}}, "w.lihat": {"nama": "W"}}
    R = {"POST /api/x/batal": {"kelas": "pintu", "pekerjaan": ["x.batal"]}, "POST /api/jual": {"kelas": "pintu", "pekerjaan": ["w.lihat"]}}
    k = lambda s=S, kerja=K: D.Keadaan(D.Server(s), D.Layar({}), {"pekerjaan": kerja, "rute": R})  # noqa: E731
    kas, buta, _ = kas_tanpa_batal(k().srv); tanpa = {**S, "routers/r.py": S["routers/r.py"].replace('@router.post("/x/batal")\n', "")}
    dasar = {"tanpa_batal": {"kas|denda": "", "kas|?backend/services/c.py:lain": "", "kerja|y.bayar": ""}, "tanpa_batal_tanda": {"POST /api/jual": ""}}
    baru = periksa(k({**S, "services/g.py": S["services/b.py"].replace("denda", "sumbangan")}), dasar).baru
    return D.uji("INV-PINTU-03", "tanpa pembatalan (merah dan hijau)", [
        ("kas tanpa pembatal", sorted(kas), ["kas|?backend/services/c.py:lain", "kas|denda"]), ("jenis yang tidak terbaca dilaporkan", len(buta), 1),
        ("jenis yang ditulis pemanggilnya dan dibatalkan layanan lain tidak dituduh", [x for x in kas if "tagihan" in x or "h.py" in x], []),
        ("yang terdaftar di pintu pembatalan tidak dituduh", sorted(kas_tanpa_batal(D.Server({**S, "services/pembatalan.py": 'KAS = {"denda": "bayar_denda"}\n'}))[0]), ["kas|?backend/services/c.py:lain"]),
        ("pekerjaan tanpa batal", sorted(kerja_tanpa_batal(k())), ["kerja|y.bayar"]),
        ("batalnya tidak punya alamat hidup", sorted(kerja_tanpa_batal(k(tanpa))), ["kerja|x.bayar", "kerja|y.bayar"]),
        ("alamat uang tanpa tanda", sorted(tanpa_tanda(k())), ["POST /api/jual"]),
        ("sesudah bertanda hijau", sorted(tanpa_tanda(k(kerja={**K, "w.lihat": {"nama": "W", "uang_stok": True}}))), []),
        ("pembatalan tidak ditanya cara batalnya", [sorted(tanpa_tanda(D.Keadaan(k().srv, D.Layar({}), {"pekerjaan": {**K, "w.batal": {"nama": "Batal W"}}, "rute": {**R, "POST /api/jual": {"kelas": "pintu", "pekerjaan": [i]}}}))) for i in ("x.batal", "w.batal")], [[], []]),
        ("masalah lama tidak menahan", periksa(k(), dasar).baru, []),
        ("jenis kas baru tanpa pembatal menahan, pesannya menyebut pintunya", len(baru) == 1 and all(x in str(baru[0]) for x in ("sumbangan", "kas_void_klaim", "tombol di dokumen asalnya")), True)])


if __name__ == "__main__":
    D.utama(periksa, uji_diri)
