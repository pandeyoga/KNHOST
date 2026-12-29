#!/usr/bin/env python3
"""INV-LOT-01 — pencadangan roll untuk pesanan penjualan hanya lewat `services/alokasi_pesanan.py` (gelombang besar G1-D).

KELAS CACAT YANG DICEGAH: aturan lot toko (`customers.lot_policy`) dulu hanya diteruskan dari satu pemanggil. Isi
kekurangan otomatis, roll pilihan, dan Ganti Roll memanggil mesin roll tanpa toko dan tanpa aturannya, sehingga sisa
pesanan toko "wajib satu lot" terisi lot lain tanpa bertanya. Pembungkusnya mewajibkan konteks pesanan lengkap; penjaga
ini menolak jalan pintas.

APA YANG DIPERIKSA (statik, `ast`, tanpa basis data): di `backend/routers/**` & `backend/services/**`, setiap pemakaian
nama `allocate_and_reserve_rolls`, `preview_line_allocation`, atau `reserve_specific_rolls` (dipanggil, diimpor, atau
diteruskan) di luar berkas yang boleh → MERAH. Yang boleh: `roll_service.py` (mesinnya), `alokasi_pesanan.py` (pintunya),
dan `manual_issue_service.py` (barang keluar tanpa pesanan: tidak punya toko). Juga: `KonteksPesanan` tidak boleh punya
isian berbawaan — bawaan membuat pemanggil bisa lupa lagi.

Dan: isi `backorders` (baris kekurangan) pesanan tersimpan hanya ditulis lewat `alokasi_pesanan.simpan_pesanan`. Roll yang
ditahan menunggu persetujuan toko dilepas di sana; tulisan langsung ke `sales_orders` meninggalkan roll tertahan untuk
pesanan yang sudah tidak membutuhkannya. Yang diikuti: variabel yang diisi kunci "backorders" dan fungsi berkas yang sama
yang mengembalikannya. Pesanan baru (`insert_one`) belum punya tahanan, jadi tidak diperiksa.

Dan: hasil `atomic_claim.claim("sales_orders", …)` tidak boleh dibuang. Fungsi yang membaca pesanan, menguncinya, lalu
menulis hasil hitungan dari bacaan lama menghapus perubahan orang lain yang selesai di antaranya. Yang sah: memakai dokumen
hasil kunci (`order = await claim(…)`), atau `claim_terbaca(…)` yang menolak bila isinya sudah berbeda. Yang memang tidak
menulis isi dari bacaan lama dicatat di `KUNCI_SAJA` beserta alasannya.

Dan: roll yang ditunjuk orang selalu melewati pemeriksaan kota tempat ambil. `cadangkan_roll` (satu-satunya pintu roll
pilihan) wajib memanggil `periksa_roll`, dan `periksa_roll` wajib memanggil `periksa_kota`, keduanya tanpa syarat (bukan di
dalam `if`) — dulu persetujuan campur lot melewati seluruh pemeriksaan.

Dan (LN-012, PG-001): mutu terendah toko ikut di semua cara roll masuk ke pesanan. `periksa_roll` wajib memanggil `periksa_mutu`
tanpa syarat, tiap panggilan pintu ke mesin roll (`roll_layak`, `saring_layak`, `preview_line_allocation`,
`allocate_and_reserve_rolls`) wajib membawa `ctx.mutu_minimum`, dan `roll_service.saring_layak` wajib memakainya — dulu batasnya
hanya diperiksa di Ganti roll, jadi toko yang meminta A mendapat roll B saat pesanannya dibuat.

    python scripts/guardrails/verify_alokasi_pesanan.py
    python scripts/guardrails/verify_alokasi_pesanan.py --self-test   # bukti-merah dua arah
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, ROOT, G, R, X, buka_pintu_status  # noqa: E402

MESIN = {"allocate_and_reserve_rolls", "preview_line_allocation", "reserve_specific_rolls"}
#: `reserve_specific_rolls` boleh dari barang keluar manual; dua fungsi otomatis tidak boleh dari siapa pun.
BOLEH = {"services/roll_service.py": MESIN, "services/alokasi_pesanan.py": MESIN,
         "services/manual_issue_service.py": {"reserve_specific_rolls"}}
PINTU = "services/alokasi_pesanan.py"


def periksa_sumber(sumber: str, nama: str, boleh: set) -> List[str]:
    out = []
    for n in ast.walk(ast.parse(sumber)):
        dipakai = ([n.id] if isinstance(n, ast.Name) else [n.attr] if isinstance(n, ast.Attribute)
                   else [a.name for a in n.names] if isinstance(n, ast.ImportFrom)
                   else [n.value] if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in MESIN else [])
        out += [f"{nama}:{n.lineno} memakai `{x}` langsung — lewat `services/alokasi_pesanan.py` (konteks pesanan wajib)."
                for x in dipakai if x in MESIN - boleh]
    return sorted(set(out))


TULIS = {"update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace", "bulk_write"}


#: Pembungkus yang meneruskan isinya; fungsi lain memakai argumennya untuk hal lain (hasilnya bukan isian pesanan).
PEMBUNGKUS = {"finish_set", "dict", "copy", "deepcopy"}


def _bawa(node: ast.AST, noda: set) -> bool:
    """Nilai `node` membawa isian "backorders": namanya ternoda, dict yang memuatnya, atau dibungkus."""
    if isinstance(node, ast.Name):
        return node.id in noda
    if isinstance(node, ast.Subscript):   # `order["id"]` = isian lain; `upd["$set"]` = isian yang sama
        kunci = node.slice.value if isinstance(node.slice, ast.Constant) else ""
        return str(kunci).startswith("$") and _bawa(node.value, noda)
    if isinstance(node, ast.Call):
        nama = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        return nama in noda or (nama in PEMBUNGKUS and (
            any(_bawa(a, noda) for a in node.args)
            or (isinstance(node.func, ast.Attribute) and _bawa(node.func.value, noda))))
    if isinstance(node, ast.Dict) and _memuat_kekurangan(node):
        return True
    return any(_bawa(x, noda) for x in ast.iter_child_nodes(node))


def _memuat_kekurangan(node: ast.AST) -> bool:
    """Ada dict berkunci "backorders" di dalam `node`."""
    return any(isinstance(n, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "backorders" for k in n.keys)
               for n in ast.walk(node))


def _ternoda(fungsi: ast.AST, asal: set) -> set:
    """Variabel (dan fungsi `asal`) yang membawa isian "backorders" di dalam satu fungsi — diulang sampai tetap."""
    noda = set(asal)
    while True:
        baru = set(noda)
        for n in ast.walk(fungsi):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and (
                            (isinstance(t.slice, ast.Constant) and t.slice.value == "backorders") or _bawa(n.value, noda)):
                        baru.add(t.value.id)
                    elif isinstance(t, ast.Name) and _bawa(n.value, noda):
                        baru.add(t.id)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("update", "setdefault") \
                    and isinstance(n.func.value, ast.Name) and any(_bawa(a, noda) for a in n.args):
                baru.add(n.func.value.id)
        if baru == noda:
            return noda
        noda = baru


def periksa_kekurangan(sumber: str, nama: str) -> List[str]:
    pohon = ast.parse(buka_pintu_status(sumber))
    fungsi = [n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    asal: set = set()
    while True:   # fungsi berkas ini yang mengembalikan isian kekurangan ikut dianggap membawa
        baru = asal | {f.name for f in fungsi for n in ast.walk(f) if isinstance(n, ast.Return) and n.value is not None
                       and _bawa(n.value, _ternoda(f, asal))}
        if baru == asal:
            break
        asal = baru
    out = set()
    for f in fungsi:
        noda = _ternoda(f, asal)
        for n in ast.walk(f):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in TULIS
                    and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "sales_orders" and len(n.args) > 1
                    and _bawa(n.args[1], noda)):
                out.add(f"{nama}:{n.lineno} menulis `backorders` pesanan langsung — lewat `alokasi_pesanan.simpan_pesanan` "
                        "(roll tahanan lot ikut dilepas).")
    return sorted(out)


#: (berkas, fungsi) → alasan hasil kunci boleh dibuang: tidak ada isi pesanan yang ditulis dari bacaan sebelum kunci.
KUNCI_SAJA = {
    ("services/so_cancel_service.py", "_claim_new"): "hanya memasang `cancel_request`; belum adanya permintaan = prasyarat kunci",
}


def _kunci_dibuang(fungsi: ast.AST) -> List[int]:
    return [n.lineno for n in ast.walk(fungsi) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Await)
            and isinstance(c := n.value.value, ast.Call) and isinstance(c.func, ast.Attribute)
            and c.func.attr in ("claim", "claim_tunggu") and c.args and isinstance(c.args[0], ast.Constant)
            and c.args[0].value == "sales_orders"]


def periksa_kunci(sumber: str, nama: str) -> List[str]:
    return [f"{nama}:{baris} hasil kunci pesanan dibuang — pakai dokumennya, atau `claim_terbaca` (menolak isi yang sudah "
            "diubah orang lain)."
            for f in ast.walk(ast.parse(sumber)) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
            and (nama, f.name) not in KUNCI_SAJA for baris in _kunci_dibuang(f)]


def kunci_saja_basi() -> List[str]:
    out = []
    for (nama, fungsi), _ in KUNCI_SAJA.items():
        f = next((n for n in ast.walk(ast.parse((BACKEND / nama).read_text(encoding="utf-8")))
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == fungsi), None)
        if f is None or not _kunci_dibuang(f):
            out.append(f"KUNCI_SAJA {nama} {fungsi}: tidak lagi membuang hasil kunci — hapus entrinya.")
    return out


def periksa_kota_roll(sumber: str) -> List[str]:
    fungsi = {n.name: n for n in ast.parse(sumber).body if isinstance(n, ast.AsyncFunctionDef)}
    out = []
    for nama, wajib in (("cadangkan_roll", "periksa_roll"), ("periksa_roll", "periksa_kota"), ("periksa_roll", "periksa_mutu")):
        langsung = {n.value.value.func.id for n in (fungsi[nama].body if nama in fungsi else [])
                    if isinstance(n, ast.Expr) and isinstance(n.value, ast.Await) and isinstance(n.value.value, ast.Call)
                    and isinstance(n.value.value.func, ast.Name)}
        if wajib not in langsung:
            out.append(f"{PINTU}: `{nama}` tidak selalu memanggil `{wajib}` — roll kota lain bisa masuk ke pesanan ambil sendiri.")
    return out


PEMILIH = {"roll_layak", "saring_layak", "preview_line_allocation", "allocate_and_reserve_rolls"}


def periksa_batas_mutu(pintu: str, mesin: str) -> List[str]:
    """LN-012 — panggilan pintu ke pemilih roll tanpa `mutu_minimum`, atau `saring_layak` yang tidak memakainya."""
    out = [f"{PINTU}:{n.lineno} memanggil `{n.func.attr}` tanpa `ctx.mutu_minimum` — roll di bawah batas mutu toko bisa masuk ke pesanannya."
           for n in ast.walk(ast.parse(pintu)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in PEMILIH
           and not any(isinstance(x, ast.Attribute) and x.attr == "mutu_minimum" for a in (*n.args, *(k.value for k in n.keywords)) for x in ast.walk(a))]
    saring = next((n for n in ast.walk(ast.parse(mesin)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "saring_layak"), None)
    if not any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "alasan_batas"
               and any(isinstance(a, ast.Name) and a.id == "mutu_minimum" for a in n.args) for n in (ast.walk(saring) if saring else ())):
        out.append("services/roll_service.py `saring_layak` tidak memeriksa `alasan_batas(mutu_minimum, …)`.")
    return out


def isian_berbawaan(sumber: str) -> List[str]:
    kelas = next((n for n in ast.walk(ast.parse(sumber)) if isinstance(n, ast.ClassDef) and n.name == "KonteksPesanan"), None)
    if kelas is None:
        return [f"{PINTU}: kelas `KonteksPesanan` tidak ditemukan."]
    return [f"{PINTU}:{n.lineno} isian `{getattr(n.target, 'id', '?')}` punya bawaan — pemanggil bisa lupa mengisinya."
            for n in kelas.body if isinstance(n, ast.AnnAssign) and n.value is not None]


def _berkas() -> List[Path]:
    return [p for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py")) if "__pycache__" not in p.parts]


def periksa() -> List[str]:
    out = []
    for p in _berkas():
        rel = p.relative_to(BACKEND).as_posix()
        sumber = p.read_text(encoding="utf-8")
        out += periksa_sumber(sumber, rel, BOLEH.get(rel, set()))
        out += periksa_kekurangan(sumber, rel) if "backorders" in sumber and rel != PINTU else []
        out += periksa_kunci(sumber, rel) if ".claim" in sumber else []
    pintu = (BACKEND / PINTU).read_text(encoding="utf-8")
    mesin = (BACKEND / "services/roll_service.py").read_text(encoding="utf-8")
    return out + kunci_saja_basi() + periksa_kota_roll(pintu) + periksa_batas_mutu(pintu, mesin) + isian_berbawaan(pintu)


def self_test() -> int:
    kasus = [
        ("panggil lewat impor", "from services.roll_service import allocate_and_reserve_rolls\n", set(), 1),
        ("panggil lewat modul", "from services import roll_service\nasync def f():\n    await roll_service.reserve_specific_rolls([], {})\n", set(), 1),
        ("impor berganti nama", "from services.roll_service import preview_line_allocation as p\n", set(), 1),
        ("getattr", "import services.roll_service as r\nf = getattr(r, 'allocate_and_reserve_rolls')\n", set(), 1),
        ("lewat pintu", "from services import alokasi_pesanan as ap\nasync def f(c):\n    await ap.cadangkan(c, 'p', 1, sebagian=True)\n", set(), 0),
        ("disebut di keterangan", '"""memakai allocate_and_reserve_rolls lewat pintu"""\n', set(), 0),
        ("barang keluar manual: roll pilihan boleh", "from services.roll_service import reserve_specific_rolls\n", {"reserve_specific_rolls"}, 0),
        ("barang keluar manual: otomatis tidak boleh", "from services.roll_service import allocate_and_reserve_rolls\n", {"reserve_specific_rolls"}, 1),
    ]
    gagal = [n for n, src, boleh, harap in kasus if bool(periksa_sumber(src, "x.py", boleh)) != bool(harap)]
    tulis = "    await db.sales_orders.update_one({'id': o}, {'$set': %s})\n"
    kekurangan = [
        ("kekurangan ditulis langsung", "async def f(o, b):\n" + tulis % "{'backorders': b}", 1),
        ("kekurangan lewat variabel", "async def f(o, b):\n    p = {}\n    p['backorders'] = b\n    q = {**p}\n" + tulis % "q", 1),
        ("kekurangan lewat fungsi lain", "def g():\n    return {'backorders': []}\nasync def f(o):\n    p = {}\n    p.update(g())\n" + tulis % "p", 1),
        ("kekurangan lewat pintu status", "async def f(o, b):\n    await pintu_status.tulis('sales_orders', {'id': o}, {'$set': {'backorders': b}})\n", 1),
        ("kekurangan lewat pembungkus kunci", "async def f(o, b):\n    p = {'backorders': b}\n    await db.sales_orders.find_one_and_update({'id': o}, {**saga.finish_set(p)})\n", 1),
        ("hasil fungsi lain yang menerima isian", "async def f(o, b):\n    p = {'backorders': b}\n    n = await nota(o, p)\n" + tulis % "{'nota': n['id']}", 0),
        ("kekurangan lewat pintu", "async def f(o, b):\n    await ap.simpan_pesanan({'id': o}, {'$set': {'backorders': b}})\n", 0),
        ("isian lain ditulis langsung", "async def f(o, b):\n    x = {'backorders': b}\n" + tulis % "{'status': 'a'}", 0),
        ("kekurangan hanya dibaca", "async def f(o):\n    return await db.sales_orders.find_one({'id': o}, {'backorders': 1})\n", 0),
    ]
    gagal += [n for n, src, harap in kekurangan if bool(periksa_kekurangan(src, "x.py")) != bool(harap)]
    kunci = [
        ("hasil kunci dibuang", "async def f(o):\n    await saga.claim('sales_orders', o, 'x')\n", 1),
        ("hasil kunci dipakai", "async def f(o):\n    d = await saga.claim('sales_orders', o, 'x')\n", 0),
        ("kunci membandingkan isi", "async def f(d):\n    await saga.claim_terbaca('sales_orders', d, 'x')\n", 0),
        ("kunci dokumen lain", "async def f(o):\n    await saga.claim('wms_tasks', o, 'x')\n", 0),
    ]
    gagal += [n for n, src, harap in kunci if bool(periksa_kunci(src, "x.py")) != bool(harap)]
    kota = "async def periksa_roll(c):\n    await periksa_kota(c)\n    await periksa_mutu(c)\nasync def cadangkan_roll(c, campur):\n    await periksa_roll(c)\n"
    if periksa_kota_roll(kota):
        gagal.append("pemeriksaan kota yang lengkap ikut dituduh")
    if not periksa_kota_roll(kota.replace("    await periksa_roll(c)", "    if not campur:\n        await periksa_roll(c)")):
        gagal.append("pemeriksaan kota bersyarat tidak tertangkap")
    if not periksa_kota_roll(kota.replace("    await periksa_mutu(c)\n", "")):
        gagal.append("pemeriksaan mutu yang hilang tidak tertangkap")
    pilih = "async def f(ctx):\n    return await roll_service.roll_layak('p', mutu_minimum=ctx.mutu_minimum)\n"
    saring = "async def saring_layak(rolls, mutu_minimum=''):\n    return [r for r in rolls if not alasan_batas(mutu_minimum, r)]\n"
    if periksa_batas_mutu(pilih, saring):
        gagal.append("batas mutu yang lengkap ikut dituduh")
    if not periksa_batas_mutu(pilih.replace(", mutu_minimum=ctx.mutu_minimum", ""), saring):
        gagal.append("pemilih roll tanpa batas mutu tidak tertangkap")
    if not periksa_batas_mutu(pilih, "async def saring_layak(rolls, mutu_minimum=''):\n    return rolls\n"):
        gagal.append("saringan yang mengabaikan batas mutu tidak tertangkap")
    if not isian_berbawaan("class KonteksPesanan:\n    order_id: str\n    customer_id: str = ''\n"):
        gagal.append("isian berbawaan tidak tertangkap")
    if isian_berbawaan("class KonteksPesanan:\n    order_id: str\n    customer_id: str\n"):
        gagal.append("isian tanpa bawaan ikut dituduh")
    if not isian_berbawaan("x = 1\n"):
        gagal.append("kelas hilang tidak tertangkap")
    for n in gagal:
        print(f"  {R}✗{X} {n}")
    print(f"{R}[SELF-TEST GAGAL]{X}" if gagal else f"{G}[SELF-TEST OK]{X} {len(kasus) + len(kekurangan) + len(kunci) + 9} kasus.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-LOT-01", "Pencadangan roll pesanan lewat satu pintu berkonteks")
    g.bump(len(_berkas()) + 1)
    for v in periksa():
        g.add(v)
    return g.finish()


if __name__ == "__main__":
    assert ROOT.exists()
    sys.exit(main())
