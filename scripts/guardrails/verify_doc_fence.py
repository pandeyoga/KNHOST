#!/usr/bin/env python3
"""INV-SCOPE-02 — SETIAP PINTU YANG MEMUAT DOKUMEN BER-PAGAR MEMANGGIL PAGARNYA (ratchet, G1-E).

MASALAH YANG DICEGAH
====================
Cakupan data (badan usaha dan pemilik) dulu ditulis ulang di tiap rute, jadi rute baru yang lupa menulisnya terbuka tanpa
ada yang memberi tahu. Sejak G1-E pagarnya satu: registri `entity_scope.OWNER_SCOPE` + pelaksana `services/owner_scope.py`.
Penjaga ini menolak rute BARU yang tidak memakainya.

YANG DIPERIKSA (pohon AST `backend/routers/*.py`; setiap fungsi berdekorator rute + pembantu di berkas yang sama)
  · PEMILIK — rute memuat koleksi ber-pemilik (`db.<koleksi>.…`, koleksi di `OWNER_SCOPE`) atau jalurnya menyebut
    `{order_id}` / `{customer_id}`, tetapi tidak memanggil satu pun pagar pemilik (`owner_scope.*`, `guard_doc`,
    `sales_ownership.*`, `can_access_customer`, …);
  · BADAN USAHA — jalur rute berisi id dokumen (`{…}`) tetapi tidak memanggil satu pun pagar badan usaha
    (`assert_entity_access`, `guard_doc`, `resolve_*`, `ambil_dokumen`, …). Router gudang/RFID diperiksa penjaga
    kembarannya `verify_scope_guard.py`, jadi tidak dihitung dua kali;
  · SEBAGIAN JALUR (P1-G) — pagarnya ada, tetapi hanya di salah satu cabang badan rutenya (`_jalur.selalu`), misalnya hanya
    untuk satu nilai status. Tidak punya garis dasar: pengecualiannya `SEBAGIAN`, beralasan dan hanya boleh berkurang.

YANG TIDAK TERLIHAT DI SINI: pagar yang dipasang di dalam layanan (rutenya tercatat di garis dasar) dan pagar yang
dipanggil dengan dokumen yang salah. Pelengkapnya matriks peran × pintu `backend/tests_mem/test_GB_G1-E_cakupan_pemilik.py`.

RATCHET: garis dasar `scripts/guardrails/baselines/doc_fence.json` (`berkas::fungsi` → jumlah pelanggaran) hanya boleh
MENYUSUT. Rute baru yang memang tanpa dokumen ber-pagar (konfigurasi, master bersama) menulis alasannya di dalam
fungsinya: `# tanpa-pagar: <alasan>`.

Pakai:
    python scripts/guardrails/verify_doc_fence.py
    python scripts/guardrails/verify_doc_fence.py --self-test
    python scripts/guardrails/verify_doc_fence.py --update     # kencangkan garis dasar (hanya turun)
    python scripts/guardrails/verify_doc_fence.py --init       # tulis garis dasar (HANYA saat penjaga dibuat)
    python scripts/guardrails/verify_doc_fence.py --list       # cetak tiap pelanggaran termasuk yang di garis dasar
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, G, R, X  # noqa: E402
from _jalur import selalu  # noqa: E402
from _ratchet import BASE_DIR, compare, load_baseline, tightened, write_baseline  # noqa: E402
from verify_scope_guard import SCOPE_ROUTERS  # noqa: E402

NAME = "doc_fence"
NOTE = ("Garis dasar ratchet INV-SCOPE-02 (rute yang memuat dokumen ber-pagar tanpa memanggil pagarnya di router), dibuat "
        "G1-E. Sebagian besar dipagari di layanannya atau berisi konfigurasi. Hanya boleh MENYUSUT; kencangkan dengan "
        "--update.")
PENANDA = re.compile(r"#\s*tanpa-pagar:\s*\S")
_RUTE = {"get", "post", "put", "patch", "delete"}

#: Pemanggilan yang memagari PEMILIK dokumen.
PAGAR_PEMILIK = {
    # services/owner_scope.py
    "ambil_dokumen", "pagari", "pagari_dokumen", "pagari_jejak", "pagari_pelanggan", "pagari_uang_toko",
    "pagari_angka_pt", "saring", "saring_daftar", "saring_jejak", "saring_pesanan", "saring_baris_pesanan",
    "klausa_pemilik", "pesanan_di_luar_cakupan",
    # entity_scope / party_card (memanggil owner_scope / can_access_customer)
    "guard_doc", "guard_party",
    # services/sales_ownership.py, customer_service.py, party_card_lists.py
    "assert_may_open", "assert_may_open_tagih", "owner_clause", "return_clause", "own_customer_clause",
    "can_access_customer", "can_collect_customer", "can_view_credit", "lingkup_pesanan",
}
#: Konteks badan usaha (`ctx`) diteruskan ke layanan = layanannya yang memagari badan usaha (tidak berlaku untuk pemilik).
CTX = "(ctx diteruskan)"
#: Pemanggilan yang memagari BADAN USAHA dokumen.
PAGAR_PT = PAGAR_PEMILIK | {
    CTX,
    "assert_entity_access", "assert_active_entity_access", "resolve_list_scope", "resolve_list_scope_inherit",
    "resolve_work_scope", "resolve_scope_ids", "resolve_requested_entity", "can_access",
    # G3-A — `assert_entity_access` + kaitan fisik gudang (entity_scope.pastikan_akses)
    "pastikan_akses",
    # permintaan desain: pagar PT + "milik sendiri" desainernya (routers/design_requests.py)
    "_get_guarded",
    "_operator_device",   # perangkat RFID: gudang perangkat + PT yang boleh memakai gudangnya (routers/rfid_v2.py)
}
#: Rute yang pagarnya memang cukup di sebagian jalur: (berkas, fungsi) → alasannya. Hanya boleh berkurang (baris basi = merah).
SEBAGIAN = {
    ("routers/approval_rules.py", "get_approval_rule"): "aturan bersama tidak ber-PT; aturan PT dipagari",
    ("routers/expense_vendors.py", "get_expense_vendor"): "master pemasok biaya dipakai bersama; sisa tagihannya disaring per PT",
    ("routers/hr_tracking.py", "visit_photo"): "pemilik kunjungan selalu boleh; orang lain dipagari",
    ("routers/settings.py", "delete_payment_term"): "baris bersama tidak ber-PT (pemegang izinnya); baris PT lewat `ems.revert(ctx)`",
}
#: Parameter jalur yang selalu id dokumen ber-pemilik, walau dokumennya dimuat di layanan.
PARAM_PEMILIK = {"order_id": "sales_orders", "customer_id": "customers"}


def koleksi_ber_pemilik() -> Set[str]:
    """Kunci `OWNER_SCOPE` dibaca dari sumbernya (tanpa mengimpor aplikasi)."""
    tree = ast.parse((BACKEND / "entity_scope.py").read_text(encoding="utf-8"))
    for n in tree.body:
        target = n.target if isinstance(n, ast.AnnAssign) else n.targets[0] if isinstance(n, ast.Assign) else None
        if isinstance(target, ast.Name) and target.id == "OWNER_SCOPE" and isinstance(n.value, ast.Dict):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
    return set()


def _nama(fn: ast.AST) -> str:
    return fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""


def _koleksi(n: ast.AST) -> str:
    """`db.x` / `db["x"]` → "x"."""
    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "db":
        return n.attr
    if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "db" \
            and isinstance(n.slice, ast.Constant):
        return str(n.slice.value)
    return ""


def _jalur(fn: ast.AST) -> List[str]:
    out = []
    for d in getattr(fn, "decorator_list", []):
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in _RUTE and d.args \
                and isinstance(d.args[0], ast.Constant):
            out.append(str(d.args[0].value))
    return out


SEBAGIAN_JALUR = "badan usaha: pagarnya hanya di sebagian jalur"


def _memagari(n: ast.AST, isi: Dict[str, tuple], jangkau) -> bool:
    """Panggilan ini memagari badan usaha: pagarnya sendiri, `ctx` diteruskan, atau pembantu berkas ini yang memuat pagar."""
    if not isinstance(n, ast.Call):
        return False
    nama = _nama(n.func)
    return nama in PAGAR_PT or any(isinstance(a, ast.Name) and a.id == "ctx" for a in [*n.args, *[k.value for k in n.keywords]]) \
        or (nama in isi and bool(jangkau(nama)[0] & PAGAR_PT))


def periksa(rel: str, text: str, ber_pemilik: Set[str]) -> List[Tuple[str, int, str]]:
    """→ [(fungsi, baris, jenis)] untuk satu berkas router."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    baris = text.splitlines()
    fungsi = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    isi: Dict[str, Tuple[Set[str], Set[str]]] = {}
    for nama, fn in fungsi.items():
        panggil, kol = set(), set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                panggil.add(_nama(n.func))
                if any(isinstance(a, ast.Name) and a.id == "ctx" for a in [*n.args, *[k.value for k in n.keywords]]):
                    panggil.add(CTX)
            k = _koleksi(n)
            if k:
                kol.add(k)
        isi[nama] = (panggil, kol)

    def jangkau(nama: str) -> Tuple[Set[str], Set[str]]:
        lihat, antre, panggil, kol = set(), [nama], set(), set()
        while antre:
            x = antre.pop()
            if x in lihat or x not in isi:
                continue
            lihat.add(x)
            panggil |= isi[x][0]
            kol |= isi[x][1]
            antre += [p for p in isi[x][0] if p in isi]
        return panggil, kol

    out: List[Tuple[str, int, str]] = []
    gudang = rel.split("/")[-1] in SCOPE_ROUTERS
    for nama, fn in fungsi.items():
        jalur = _jalur(fn)
        if not jalur:
            continue
        akhir = getattr(fn, "end_lineno", fn.lineno)
        if any(PENANDA.search(b) for b in baris[fn.lineno - 1:akhir]):
            continue
        panggil, kol = jangkau(nama)
        params = {p.split(":")[0] for j in jalur for p in re.findall(r"{([^}]+)}", j)}
        kena = kol & ber_pemilik
        if not any(j.startswith("/special-orders") for j in jalur):   # Pesanan Khusus: cakupan pemilik belum diputuskan
            kena |= {PARAM_PEMILIK[p] for p in params if p in PARAM_PEMILIK}
        if kena and not gudang and not (panggil & PAGAR_PEMILIK):
            out.append((nama, fn.lineno, "pemilik (" + ", ".join(sorted(kena)) + ")"))
        if params and not gudang and not (panggil & PAGAR_PT):
            out.append((nama, fn.lineno, "badan usaha"))
        elif params and not gudang and not selalu(fn.body, lambda n: _memagari(n, isi, jangkau)):
            out.append((nama, fn.lineno, SEBAGIAN_JALUR))
    return out


def sumber() -> Iterable[Tuple[str, str]]:
    for p in sorted((BACKEND / "routers").rglob("*.py")):
        yield str(p.relative_to(BACKEND)).replace("\\", "/"), p.read_text(encoding="utf-8")


def semua(src: Iterable[Tuple[str, str]] = None, ber_pemilik: Set[str] = None) -> List[Tuple[str, str, int, str]]:
    ber_pemilik = koleksi_ber_pemilik() if ber_pemilik is None else ber_pemilik
    return [(rel, *h) for rel, text in (sumber() if src is None else src) for h in periksa(rel, text, ber_pemilik)]


def hitung(rows: List[Tuple[str, str, int, str]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for rel, fn, _ln, _j in rows:
        out[f"{rel}::{fn}"] = out.get(f"{rel}::{fn}", 0) + 1
    return out


# ─── Uji diri ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def uji_diri() -> int:
    P = {"ar_receipts", "sales_orders", "customers"}
    kepala = "from x import *\n"

    def n(src: str, rel: str = "routers/baru.py") -> int:
        return len(periksa(rel, kepala + src, P))

    kasus = [
        ("daftar dokumen ber-pemilik tanpa pagar", 1,
         "@router.get('/x')\nasync def a(request):\n    return await db.ar_receipts.find({}).to_list(5)\n"),
        ("daftar yang sama lewat saring_daftar", 0,
         "@router.get('/x')\nasync def a(request):\n    return await db.ar_receipts.find(await owner_scope.saring_daftar('ar_receipts', {}, ctx)).to_list(5)\n"),
        ("rincian tanpa pagar apa pun = dua pelanggaran", 2,
         "@router.get('/x/{rid}')\nasync def a(rid, request):\n    return await db.ar_receipts.find_one({'id': rid})\n"),
        ("rincian yang hanya memagari badan usaha = satu", 1,
         "@router.get('/x/{rid}')\nasync def a(rid, request):\n    d = await db.ar_receipts.find_one({'id': rid})\n    assert_entity_access(d, 'ar_receipts', ctx)\n    return d\n"),
        ("rincian lewat ambil_dokumen", 0,
         "@router.get('/x/{rid}')\nasync def a(rid, request):\n    return await owner_scope.ambil_dokumen(request, 'ar_receipts', rid)\n"),
        ("pagar di pembantu berkas yang sama", 0,
         "async def _muat(rid, request):\n    return await ambil_dokumen(request, 'ar_receipts', rid)\n\n@router.get('/x/{rid}')\nasync def a(rid, request):\n    return await _muat(rid, request)\n"),
        ("koleksi dibaca lewat pembantu tanpa pagar", 1,
         "async def _muat():\n    return await db['ar_receipts'].find({}).to_list(5)\n\n@router.get('/x')\nasync def a(request):\n    return await _muat()\n"),
        ("aksi atas pesanan yang memanggil layanan tanpa pagar", 2,
         "@router.post('/orders/{order_id}/kerja')\nasync def a(order_id, request):\n    return await layanan.kerjakan(order_id)\n"),
        ("dokumen PT lewat layanan tanpa pagar", 1,
         "@router.get('/kontrak/{kid}')\nasync def a(kid, request):\n    return await layanan.ambil(kid)\n"),
        ("dokumen PT, konteks diteruskan ke layanan", 0,
         "@router.get('/kontrak/{kid}')\nasync def a(kid, request):\n    ctx = await entity_ctx(request)\n    return await layanan.ambil(kid, ctx)\n"),
        ("meneruskan konteks tidak memagari pemilik", 1,
         "@router.get('/orders/{order_id}/x')\nasync def a(order_id, request):\n    ctx = await entity_ctx(request)\n    return await layanan.ambil(order_id, ctx)\n"),
        ("dokumen PT lewat layanan + guard_doc", 0,
         "@router.get('/kontrak/{kid}')\nasync def a(kid, request):\n    d = await layanan.ambil(kid)\n    await guard_doc(request, 'kontrak', d)\n    return d\n"),
        ("konfigurasi beralasan", 0,
         "@router.get('/konfig/{kid}')\nasync def a(kid, request):\n    # tanpa-pagar: konfigurasi bersama\n    return await layanan.ambil(kid)\n"),
        ("penanda tanpa alasan tetap dihitung", 1,
         "@router.get('/konfig/{kid}')\nasync def a(kid, request):\n    # tanpa-pagar:\n    return await layanan.ambil(kid)\n"),
        ("fungsi biasa bukan rute", 0, "async def a(kid):\n    return await db.ar_receipts.find_one({'id': kid})\n"),
        ("koleksi tanpa pemilik di daftar", 0,
         "@router.get('/x')\nasync def a(request):\n    return await db.warehouses.find({}).to_list(5)\n"),
    ]
    kasus += [
        ("pagar hanya untuk satu nilai status (P1-G)", 1,
         "async def _muat(kid, request):\n    d = await db.kontrak.find_one({'id': kid})\n    assert_entity_access(d, 'kontrak', ctx)\n    return d\n\n"
         "@router.post('/kontrak/{kid}/status')\nasync def a(kid, payload, request):\n    if payload.status == 'siap':\n        await _muat(kid, request)\n    return await layanan.ubah(kid)\n"),
        ("pagar di kedua cabang, atau cabang lainnya menolak", 0,
         "@router.post('/kontrak/{kid}/status')\nasync def a(kid, payload, request):\n    if payload.x:\n        await guard_doc(request, 'kontrak', d)\n    else:\n        raise HTTPException(400)\n    return 1\n"),
        ("pagar bila dokumennya ada", 0,
         "@router.post('/kontrak/{kid}')\nasync def a(kid, request):\n    d = await layanan.ambil(kid)\n    if d:\n        await guard_doc(request, 'kontrak', d)\n    return d\n"),
    ]
    gagal = [(nama, harap, n(src)) for nama, harap, src in kasus if n(src) != harap]
    if n(kasus[2][2], "routers/wms.py") != 0:
        gagal.append(("router gudang diperiksa verify_scope_guard", 0, 1))
    if not {"sales_orders", "ar_receipts", "customers"} <= koleksi_ber_pemilik():
        gagal.append(("registri OWNER_SCOPE terbaca", 1, 0))
    naik, baru, turun = compare({"a::x": 2, "b::y": 1}, {"a::x": 1, "c::z": 1})
    if [r[0] for r in naik] != ["a::x"] or [r[0] for r in baru] != ["b::y"] or [r[0] for r in turun] != ["c::z"]:
        gagal.append(("ratchet naik/baru/turun", 1, 0))
    for nama, harap, dapat in gagal:
        print(f"{R}GAGAL{X} {nama}: harap {harap}, dapat {dapat}")
    print(f"{R if gagal else G}uji diri: {len(kasus) + 3 - len(gagal)}/{len(kasus) + 3} kasus{X}")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return uji_diri()
    rows = semua()
    if "--list" in sys.argv:
        for rel, fn, ln, jenis in rows:
            print(f"backend/{rel}:{ln}\t{fn}\t{jenis}")
        return 0
    sebagian = [r for r in rows if r[3] == SEBAGIAN_JALUR]
    rows = [r for r in rows if r[3] != SEBAGIAN_JALUR]
    cur = hitung(rows)
    if "--init" in sys.argv:
        p = write_baseline(NAME, cur, NOTE)
        print(f"garis dasar ditulis: {p} ({len(cur)} rute)")
        return 0
    g = Guard("INV-SCOPE-02", "rute yang memuat dokumen ber-pagar memanggil pagarnya")
    if not (BASE_DIR / f"{NAME}.json").exists():
        g.add(f"garis dasar scripts/guardrails/baselines/{NAME}.json tidak ada — jalankan dengan --init SEKALI.")
        return g.finish()
    base = load_baseline(NAME)
    g.bump(len(cur) + len(base) + 1)
    naik, baru, turun = compare(cur, base)
    jenis = {}
    for rel, fn, ln, j in rows:
        jenis.setdefault(f"{rel}::{fn}", []).append(f"{j} (baris {ln})")
    for kunci, _n, _b in naik + baru:
        g.add(f"backend/{kunci} — tanpa pagar {'; '.join(jenis[kunci])}. Pakai `owner_scope.ambil_dokumen` (satu dokumen) "
              "atau `owner_scope.saring_daftar` (daftar); bila memang tanpa dokumen ber-pagar tulis "
              "`# tanpa-pagar: <alasan>` di fungsinya.")
    for rel, fn, ln, j in sebagian:
        if (rel, fn) not in SEBAGIAN:
            g.add(f"backend/{rel}::{fn} (baris {ln}) — {j}. Panggil pagarnya sebelum percabangan; bila memang cukup di satu cabang, "
                  "catat di `SEBAGIAN` beserta alasannya.")
    for kunci in sorted(set(SEBAGIAN) - {(rel, fn) for rel, fn, _ln, _j in sebagian}):
        g.add(f"SEBAGIAN {kunci[0]}::{kunci[1]} — pengecualian basi (sudah berpagar atau tidak ada); hapus barisnya.")
    if "--update" in sys.argv:
        write_baseline(NAME, tightened(cur, base), NOTE)
        print("garis dasar dikencangkan")
    elif turun:
        print(f"{G}{len(turun)} rute sudah lebih baik dari garis dasar — kencangkan dengan --update{X}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
