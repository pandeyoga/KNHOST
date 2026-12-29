"""G6-C putaran 2 — harga modal (HPP) di dokumen retur, penyelesaian, transit, dan nasib barang hanya untuk pemegang izinnya.

Dua lapis:
  * dinamis — satu retur dijalankan utuh (uang, transit, QC, turun grade, potong, hapus-buku), lalu semua pintu bacanya dibuka
    sebagai sales. Harga modal sengaja 31.337/yd: angka kelipatannya di mana pun = modal ikut terkirim, apa pun nama fieldnya.
  * statik — setiap nama field berpola biaya di kode retur wajib dikenal saringan (`KUNCI_HPP_RESPONS`) atau tercatat di
    `BUKAN_MODAL` dengan alasannya. Field biaya baru yang lupa didaftarkan membuat uji ini gagal.
"""
import ast
import glob
import os
import re
from typing import Any, Dict, List

import pytest

import nominal_registry as reg
import pembantu_rqc
from pembantu_rqc import KSC, ambil, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai, proses_uang, setujui
from pembantu_rqc_nasib import terapkan
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

MODAL = 31_337.0
AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BERKAS = ("services/return_*.py", "services/credit_note_service.py", "routers/sales_return*.py", "routers/return_*.py")
POLA = re.compile(r"(^|_)(cogs|hpp|modal|cost|costs|wac|margin|impairment|writeoff|book_unit|adjust_amount)(_|$)")
#: nama → alasan bukan harga modal barang (atau bukan angka yang dikirim ke layar)
BUKAN_MODAL: Dict[str, str] = {
    "grade_impairment_id": "nomor catatan turun mutu di roll (G7-T2, supaya tertulis sekali), bukan nilainya",
    "grade_impairment_ids": "nomor catatan turun mutu yang sudah dijumlahkan ke returnya (G7-T2), bukan nilainya",
    # bukan angka: penanda, nama akun, sumber jurnal, id, izin
    "cogs_source": "teks sumber potret biaya", "cost_basis": "teks dasar biaya", "cost_hidden": "penanda layar",
    "cost_history": "nama koleksi/riwayat; isinya memakai kunci terdaftar", "costing": "nama izin", "cost_type": "jenis ongkir",
    "writeoff_reason": "alasan membuang yang ditulis orangnya (PP-06)", "scrap_writeoff": "alasan riwayat", "scrap_writeoff_reversal": "alasan riwayat", "inventory_writeoff": "sumber jurnal",
    "inventory_writeoff_reversal": "sumber jurnal",
    "return_grade_impairment": "sumber jurnal", "return_grade_impairments": "nama koleksi",
    "sales_return_writeoff_reversed": "nama audit", "sales_return_reverse_writeoff": "nama kunci proses",
    "return_manifest_cost": "sumber jurnal ongkir", "return_manifest_cost_retry": "jenis perbaikan",
    "writeoff_at": "tanggal", "writeoff_je_id": "id jurnal", "writeoff_je_number": "nomor jurnal", "writeoff_jes": "nomor jurnal",
    "writeoff_gl_status": "status", "writeoff_gl_error": "teks", "writeoff_journal_entry_id": "id jurnal", "writeoff": "nama langkah",
    "writeoff_tanpa_jurnal": "penanda", "writeoff_reversed": "penanda", "writeoff_reversed_at": "tanggal",
    "writeoff_reversed_by": "nama", "writeoff_reversal": "jenis mutasi", "writeoff_reversal_reason": "teks",
    "writeoff_reversal_je_id": "id jurnal", "writeoff_reversal_je_number": "nomor jurnal", "writeoffs": "daftar status",
    "last_writeoff_reversal_at": "tanggal", "last_writeoff_reversal_by": "nama",
    "_writeoff_reversal_summary": "objek; `amount` di dalamnya disaring (`KUNCI_HPP_DI_DALAM`)", "impairment": "nama langkah",
    # ongkir kiriman retur, bukan harga modal barang
    "cost": "ongkir kiriman; baris jurnal ber-`cost: true` dibuang utuh (`nominal.buang_hpp`)", "costs": "daftar ongkir",
    "logistics_costs": "daftar ongkir", "logistics_cost": "ongkir", "cost_set": "nama audit",
    # nama argumen fungsi, tidak pernah menjadi field dokumen atau jawaban
    "cost_override": "argumen", "return_cogs": "argumen `sales_return_lines`",
}


# ═══ statik ═════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _nama_field() -> Dict[str, List[str]]:
    """Teks yang dipakai sebagai nama field di kode retur → tempatnya (keterangan/docstring tidak ikut)."""
    out: Dict[str, List[str]] = {}
    for pola in BERKAS:
        for berkas in sorted(glob.glob(os.path.join(AKAR, pola))):
            pohon = ast.parse(open(berkas, encoding="utf-8").read())
            for n in ast.walk(pohon):
                nama = [n.value] if isinstance(n, ast.Constant) and isinstance(n.value, str) else (
                    [k.arg for k in n.keywords if k.arg] if isinstance(n, ast.Call) else [])
                for x in nama:
                    for bagian in (x.split(".")[-1],):
                        if re.fullmatch(r"[a-z_][a-z0-9_]*", bagian) and POLA.search(bagian):
                            out.setdefault(bagian, []).append(f"{os.path.relpath(berkas, AKAR)}:{n.lineno}")
    return out


def test_G6C2_nama_field_biaya_dikenal_saringan():
    lolos = {k: v[:3] for k, v in _nama_field().items() if k not in reg.KUNCI_HPP_RESPONS and k not in BUKAN_MODAL}
    assert not lolos, ("Field biaya baru di dokumen retur belum dikenal saringan. Tambahkan ke `KUNCI_HPP_GLOBAL`, atau catat di "
                       f"BUKAN_MODAL bila memang bukan harga modal: {lolos}")
    assert not set(BUKAN_MODAL) & reg.KUNCI_HPP_RESPONS
    assert all(BUKAN_MODAL.values())


def test_G6C2_penjaga_menangkap_nama_baru():
    for nama in ("cogs_karantina", "transit_hpp", "unit_cost_awal", "impairment_potongan"):
        assert POLA.search(nama) and nama not in reg.KUNCI_HPP_RESPONS and nama not in BUKAN_MODAL


# ═══ dinamis ════════════════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    lama, pembantu_rqc.BIAYA = pembantu_rqc.BIAYA, MODAL
    try:
        d = await dunia_rqc(db)
    finally:
        pembantu_rqc.BIAYA = lama
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture(scope="module")
async def retur(klien, h_sales, kepala_admin, dunia):
    """R1 diterima sebelum uang (karantina), R2 dibawa sales (transit) → uang → QC → nasib: R1 turun grade, R2 potong BS.
    B2 (retur kedua) dibuang → hapus-buku."""
    r1, r2, b2 = (dunia["rolls"][k] for k in ("R1", "R2", "B2"))
    [a] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    [b] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B2"}])
    for rid, roll in ((a["id"], (r1, r2)), (b["id"], (b2,))):
        await setujui(klien, kepala_admin, rid)
        await ambil(klien, h_sales, rid, [x["roll_no"] for x in roll])
    await pindai(klien, kepala_admin, a["id"], "received", r1["roll_no"], dunia["rcm"])
    for rid, roll in ((a["id"], (r1, r2)), (b["id"], (b2,))):
        r = await proses_uang(klien, kepala_admin, rid, {x["id"]: "store_credit" for x in roll})
        assert r.status_code == 200, r.text
    uang = r.json()
    await pindai(klien, kepala_admin, a["id"], "received", r2["roll_no"], dunia["rcm"])
    await pindai(klien, kepala_admin, b["id"], "received", b2["roll_no"], dunia["rcm"])
    hasil = {r1["id"]: (a["id"], {"grade": "B", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}),
             r2["id"]: (a["id"], {"grade": "A", "actual_qty": 48, "fate": "potong", "cut_from": 40, "cut_to": 48,
                                  "cut_treatment": "bs", "cause": "pelanggan", "finding": "Sisa roll disimpan di tempat lembap."}),
             b2["id"]: (b["id"], {"grade": "BS", "actual_qty": 10, "fate": "buang", "cause": "tidak_diketahui"})}
    spk = {rid: (await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"]))["id"] for rid in (a["id"], b["id"])}
    for roll_id, (rid, isian) in hasil.items():
        r = await isi_baris(klien, kepala_admin, spk[rid], roll_id, **isian)
        assert r.status_code == 200, r.text
        r = await terapkan(klien, kepala_admin, rid, roll_id)
        assert r.status_code == 200, r.text
    return {"a": a["id"], "b": b["id"], "uang": uang}


def _modal(o: Any, jalur: str = "") -> List[str]:
    """Kunci yang dikenal saringan, baris jurnal biaya, atau angka kelipatan harga modal."""
    out: List[str] = []
    if isinstance(o, dict):
        if o.get("cost") is True:
            out.append(f"{jalur} (baris jurnal biaya)")
        for k, v in o.items():
            angka = isinstance(v, (int, float)) and not isinstance(v, bool)
            if angka and k in reg.KUNCI_HPP_RESPONS:
                out.append(f"{jalur}.{k}={v}")
            out += _modal(v, f"{jalur}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += _modal(v, f"{jalur}[{i}]")
    elif isinstance(o, (int, float)) and not isinstance(o, bool) and abs(o) >= MODAL and abs(o / MODAL - round(o / MODAL)) < 1e-9:
        out.append(f"{jalur}={o}")
    return out


PINTU = ("", *(f"/{x}" for x in ("grade-impairments", "compensation", "disposition", "quarantine", "timeline", "logistics",
                                 "roll-settlement", "replacement", "qc2/fates", "qc2/receipt")))


async def test_G6C2_sales_tidak_menerima_harga_modal(klien, h_sales, kepala_admin, retur):
    terbuka, bocor = [], {}
    for url in ("/api/sales-returns", "/api/penjualan-saya/retur", "/api/desks/me",
                *(f"/api/sales-returns/{retur[k]}{p}" for k in ("a", "b") for p in PINTU)):
        r = await klien.get(url, headers=h_sales)
        if r.status_code != 200:   # tertutup bagi sales: pintunya harus benar ada, dan jawabannya tidak membawa angka
            assert r.status_code == 403 and (await klien.get(url, headers=kepala_admin)).status_code == 200, (url, r.text)
            continue
        terbuka.append(url)
        if _modal(r.json()):
            bocor[url] = _modal(r.json())
    assert len(terbuka) >= 10 and not bocor, bocor


async def test_G6C2_pemegang_izin_tetap_melihat(klien, kepala_admin, retur):
    """Pembanding: datanya memang ada, jadi uji di atas bukan lulus karena kosong."""
    j = (await klien.get(f"/api/sales-returns/{retur['a']}", headers=kepala_admin)).json()
    plan = j["settlements"][0]["plan"]
    assert plan["cogs_stock"] == 100 * MODAL and plan["cogs_transit"] == 50 * MODAL, plan
    assert any(ln.get("cost") for ln in plan["journal"]) and _modal(j)
    j = (await klien.get(f"/api/sales-returns/{retur['a']}/grade-impairments", headers=kepala_admin)).json()
    assert j["total"] > 0 and j["items"][0]["book_unit_before"] == MODAL, j


async def test_G6C2_turun_grade_tanpa_angka_kerugian(klien, h_sales, retur):
    """Kerugian dibatasi nilai buku, jadi angkanya bisa sama dengan harga modal."""
    j = (await klien.get(f"/api/sales-returns/{retur['a']}/grade-impairments", headers=h_sales)).json()
    assert j["cost_hidden"] is True and len(j["items"]) >= 1 and "total" not in j, j
    assert all(x["roll_no"] and not {"amount", "unit_loss", "capped_to_book"} & set(x) for x in j["items"]), j


def test_G6C2_arti_lain_tidak_ikut_terbuang():
    from services import nominal
    isi = {"stats": {"writeoff_amount": 5_000}}
    assert nominal.buang_hpp(isi, "/api/payment-variances") == isi        # sisa piutang yang dihapus, bukan harga modal
    assert nominal.buang_hpp({"rolls": [{"writeoff_amount": 5_000, "qty": 1}]}, "/api/apa-saja") == {"rolls": [{"qty": 1}]}
    assert nominal.buang_hpp({"journal": [{"cost": True, "debit": 9}, {"cost": False, "debit": 7}]}) == {
        "journal": [{"cost": False, "debit": 7}]}
    assert nominal.buang_hpp({"cost": {"amount": 25_000}}) == {"cost": {"amount": 25_000}}   # ongkir kiriman tetap
