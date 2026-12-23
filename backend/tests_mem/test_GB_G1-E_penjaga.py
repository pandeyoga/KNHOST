"""G1-E — registri cakupan pemilik sah dan penjaga statiknya hidup (INV-SCOPE-02)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import entity_scope as es
from services import owner_scope as own

pytestmark = pytest.mark.anyio

AKAR = Path(__file__).resolve().parents[2]
PENJAGA = AKAR / "scripts" / "guardrails" / "verify_doc_fence.py"
GARIS_DASAR = AKAR / "scripts" / "guardrails" / "baselines" / "doc_fence.json"
KUNCI = {"toko", "pesanan", "pesanan_bila", "pembuat", "pembuat_nama", "penerima_nama", "aturan"}


@pytest.mark.parametrize("koleksi", sorted(es.OWNER_SCOPE))
def test_registri_sah(koleksi):
    aturan = es.OWNER_SCOPE[koleksi]
    assert aturan and set(aturan) <= KUNCI, "kunci registri tidak dikenal"
    if "aturan" in aturan:
        assert set(aturan) == {"aturan"} and aturan["aturan"] in own._KHUSUS
    else:
        assert {"toko", "pesanan", "pesanan_bila", "pembuat"} & set(aturan), "tanpa jejak pemilik"
    for k in ("toko", "pesanan", "pembuat", "penerima_nama"):
        assert isinstance(aturan.get(k, ()), tuple), f"{k} wajib tuple (string tunggal terbaca per huruf)"


def test_yang_menunggu_keputusan_tidak_disaring():
    assert not set(es.OWNER_SCOPE) & set(es.OWNER_SCOPE_MENUNGGU)
    assert all(len(v) > 20 for v in es.OWNER_SCOPE_MENUNGGU.values()), "alasan menunggu wajib tertulis"


async def test_cakupan_semua_tanpa_kueri_tambahan(aplikasi, db, akun):
    """Peran bercakupan "semua" mendapat kueri apa adanya; peran bercakupan sendiri mendapat klausa di `$and`."""
    mgr, sales = await akun("manager"), await akun("sales")
    kueri = {"status": "posted", "$or": [{"number": "x"}, {"note": "x"}]}
    for koleksi in es.OWNER_SCOPE:
        assert await own.saring(mgr, koleksi, kueri) == kueri
        q = await own.saring(sales, koleksi, kueri)
        assert q != kueri and q.get("$or", kueri["$or"]) == kueri["$or"], (koleksi, q)
        assert not await own.milik(sales, koleksi, {"id": "x", "customer_id": "toko_lain", "order_id": "so_lain"}), koleksi


@pytest.mark.parametrize("koleksi", ["ar_receipts", "tax_invoices", "finance_cases", "penalties"])
async def test_daftar_dan_rincian_satu_keputusan(aplikasi, db, akun, koleksi):
    """Dokumen yang lolos saringan daftar sama persis dengan yang lolos pagar rincian."""
    from pembantu_plg import pelanggan, pesanan
    a, b = await akun("sales"), await akun("sales")
    ta, tb = await pelanggan(db, sales_id=a["id"]), await pelanggan(db, sales_id=b["id"])
    umum = await pelanggan(db, nama="Umum", shared_walk_in=True)
    sa, sb = await pesanan(db, ta, created_by=a["id"]), await pesanan(db, umum, sales_id=b["id"], created_by=b["id"])
    sc = await pesanan(db, tb, sales_id=a["id"], created_by=a["id"])   # toko Bima, pesanan lama Ayu
    rujuk = {"ar_receipts": lambda s: {"allocations": [{"order_id": s}]}, "tax_invoices": lambda s: {"order_id": s},
             "finance_cases": lambda s: {"order_ids": [s]}, "penalties": lambda s: {"doc_type": "sales_order", "doc_id": s}}[koleksi]
    kasus = {"sendiri": (ta, sa), "umum_pesanan_lain": (umum, sb), "pesanan_lama": (tb, sc), "rekan": (tb, None), "umum": (umum, None)}
    for nama, (toko, so) in kasus.items():
        await db[koleksi].insert_one({"id": f"{koleksi}_{nama}", "entity_id": "ent_ksc", "customer_id": toko["id"],
                                      **(rujuk(so["id"]) if so else {})})
    lolos = set(await db[koleksi].distinct("id", await own.saring(a, koleksi, {})))
    satu = {d["id"] async for d in db[koleksi].find({}, {"_id": 0}) if await own.milik(a, koleksi, d)}
    assert lolos == satu == {f"{koleksi}_{n}" for n in ("sendiri", "pesanan_lama", "umum")}


def _jalankan(*arg) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PENJAGA), *arg], capture_output=True, text=True, timeout=120)


def test_penjaga_menangkap_pintu_tanpa_pagar():
    r = _jalankan("--self-test")
    assert r.returncode == 0, r.stdout + r.stderr


def test_garis_dasar_hanya_menyusut():
    r = _jalankan()
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads(GARIS_DASAR.read_text(encoding="utf-8"))
    assert data["total"] == sum(data["files"].values()) <= TOTAL_SAAT_DIBUAT, "garis dasar dinaikkan"


#: Jumlah pelanggaran warisan saat penjaga dibuat. Angka ini tidak boleh naik.
TOTAL_SAAT_DIBUAT = 248
