"""G1-E — uang yang dicatat atau dipegang orang lain.

* Kwitansi/titipan atas nama toko: peran bercakupan "milik sendiri" hanya mencatat untuk tokonya sendiri, atau untuk
  pesanan yang memang miliknya (pesanan lama tetap milik pembuatnya walau tokonya sudah pindah sales).
* Pengajuan dana & pertanggungjawaban: hanya yang ia buat atau yang uangnya ia pegang (akun sendiri / karyawan tertaut).
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan, pesanan

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def uji(db, akun, sesi):
    ayu, bima = await akun("sales"), await akun("sales")
    fin = await akun("finance")
    out = {"akun": {"ayu": ayu, "bima": bima}, "ayu": await sesi(ayu), "bima": await sesi(bima), "keuangan": await sesi(fin)}
    await db.bank_accounts.insert_one({"id": "rek_g1e", "name": "Bank G1E", "entity_id": KSC, "account_type": "bank",
                                       "is_active": True})
    out["toko_ayu"] = await pelanggan(db, nama="Toko Ayu Uang", sales_id=ayu["id"])
    out["toko_bima"] = await pelanggan(db, nama="Toko Bima Uang", sales_id=bima["id"])
    out["so_ayu"] = await pesanan(db, out["toko_ayu"], total=JT, created_by=ayu["id"])
    out["so_bima"] = await pesanan(db, out["toko_bima"], total=JT, created_by=bima["id"])
    return out


def _kwitansi(toko, so=None, jumlah=100_000) -> dict:
    return {"customer_id": toko["id"], "amount": jumlah, "method": "transfer", "entity_id": KSC, "reference_no": f"T-{toko['id']}",
            **({"allocations": [{"order_id": so["id"], "amount": jumlah}]} if so else {})}


async def _jejak_uang(db) -> tuple:
    return (await db.ar_receipts.count_documents({}), await db.journal_entries.count_documents({}),
            await db.cash_transactions.count_documents({}))


async def test_kwitansi_toko_sendiri(klien, uji):
    r = await klien.post("/api/ar-receipts", headers=uji["ayu"], json=_kwitansi(uji["toko_ayu"], uji["so_ayu"]))
    assert r.status_code == 200, r.text[:300]


@pytest.mark.parametrize("beralokasi", [True, False])
async def test_kwitansi_toko_sales_lain_ditolak(klien, uji, db, beralokasi):
    sebelum = await _jejak_uang(db)
    r = await klien.post("/api/ar-receipts", headers=uji["ayu"],
                         json=_kwitansi(uji["toko_bima"], uji["so_bima"] if beralokasi else None))
    assert r.status_code == 403, r.text[:300]
    assert await _jejak_uang(db) == sebelum, "kwitansi/jurnal/kas tetap tercatat"


async def test_kwitansi_pesanan_lama_milik_pembuatnya(klien, uji, db):
    """Toko sudah dipegang Bima, pesanannya dibuat Ayu: Ayu tetap mencatat pembayarannya."""
    ayu = uji["akun"]["ayu"]
    so = await pesanan(db, uji["toko_bima"], total=JT, sales_id=ayu["id"], created_by=ayu["id"],
                       sales_team=[{"sales_id": ayu["id"], "role": "pic", "split_pct": 100.0}])
    r = await klien.post("/api/ar-receipts", headers=uji["ayu"], json=_kwitansi(uji["toko_bima"], so))
    assert r.status_code == 200, r.text[:300]


async def test_finance_mencatat_untuk_toko_mana_pun(klien, uji):
    for toko, so in ((uji["toko_ayu"], uji["so_ayu"]), (uji["toko_bima"], uji["so_bima"])):
        r = await klien.post("/api/ar-receipts", headers=uji["keuangan"], json=_kwitansi(toko, so, 50_000))
        assert r.status_code == 200, r.text[:300]


# ─── Pengajuan dana & pertanggungjawaban ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def dana(db, uji):
    ayu, bima = uji["akun"]["ayu"], uji["akun"]["bima"]
    await db.hr_employees.insert_one({"id": "emp_g1e_ayu", "entity_id": KSC, "name": "Ayu Karyawan", "status": "active",
                                      "user_id": ayu["id"], "created_at": now_iso()})
    dasar = {"entity_id": KSC, "status": "draft", "lines": [], "total": 100_000.0, "total_amount": 100_000.0,
             "kegiatan": "Uji", "created_at": now_iso(), "updated_at": now_iso()}
    await db.cash_advances.insert_many([
        {**dasar, "id": "pd_ayu", "number": "PD-AYU", "created_by": ayu["name"], "created_by_id": ayu["id"]},
        {**dasar, "id": "pd_bima", "number": "PD-BIMA", "created_by": bima["name"], "created_by_id": bima["id"]},
        # dibuat Finance, uangnya dipegang Ayu sebagai karyawan
        {**dasar, "id": "pd_pegang", "number": "PD-PEGANG", "created_by": "Finance", "created_by_id": "user_lain",
         "pemegang": {"jenis": "karyawan", "id": "emp_g1e_ayu", "nama": "Ayu Karyawan"}},
        # data lama: hanya nama pembuat
        {**dasar, "id": "pd_lama", "number": "PD-LAMA", "created_by": ayu["name"]},
    ])
    await db.cash_advance_settlements.insert_many([
        {**dasar, "id": "lpj_pegang", "number": "LPJ-PEGANG", "cash_advance_id": "pd_pegang", "created_by": "Finance",
         "created_by_id": "user_lain"},
        {**dasar, "id": "lpj_bima", "number": "LPJ-BIMA", "cash_advance_id": "pd_bima", "created_by": bima["name"],
         "created_by_id": bima["id"]}])
    return True


async def test_daftar_pengajuan_dana(klien, uji, dana):
    r = await klien.get("/api/cash-advances", headers=uji["ayu"])
    assert r.status_code == 200, r.text[:300]
    baris = r.json() if isinstance(r.json(), list) else r.json().get("items") or []
    assert {d["id"] for d in baris} == {"pd_ayu", "pd_pegang", "pd_lama"}
    r = await klien.get("/api/petty-cash/worklist", headers=uji["ayu"])
    assert r.status_code == 200 and "PD-AYU" in r.text and "PD-BIMA" not in r.text, r.text[:300]
    r = await klien.get("/api/cash-advances", headers=uji["keuangan"])
    assert all(f"pd_{x}" in r.text for x in ("ayu", "bima", "pegang", "lama")), "cakupan Finance berubah"


async def test_rincian_dan_aksi_pengajuan_dana(klien, uji, dana, db):
    for pd in ("pd_ayu", "pd_pegang", "pd_lama"):
        assert (await klien.get(f"/api/cash-advances/{pd}", headers=uji["ayu"])).status_code == 200, pd
    sebelum = await db.cash_advances.find_one({"id": "pd_bima"}, {"_id": 0})
    for metode, jalur, badan in (("GET", "", None), ("PATCH", "", {"kegiatan": "Diubah"}), ("POST", "/submit", {})):
        r = await klien.request(metode, f"/api/cash-advances/pd_bima{jalur}", headers=uji["ayu"],
                                **({"json": badan} if badan is not None else {}))
        assert r.status_code == 403, (metode, r.status_code, r.text[:300])
    assert await db.cash_advances.find_one({"id": "pd_bima"}, {"_id": 0}) == sebelum
    r = await klien.patch("/api/cash-advances/pd_ayu", headers=uji["ayu"], json={"kegiatan": "Milik sendiri"})
    assert r.status_code == 200, r.text[:300]


async def test_pertanggungjawaban_ikut_uang_mukanya(uji, dana, db):
    """Aturannya diuji di pelaksananya: peran bawaan bercakupan sendiri tidak memegang izin pertanggungjawaban."""
    from services import owner_scope as own
    ayu = await db.users.find_one({"id": uji["akun"]["ayu"]["id"]}, {"_id": 0})
    ids = await db.cash_advance_settlements.distinct("id", await own.saring(ayu, "cash_advance_settlements", {}))
    assert set(ids) == {"lpj_pegang"}
    for i, boleh in (("lpj_pegang", True), ("lpj_bima", False)):
        d = await db.cash_advance_settlements.find_one({"id": i}, {"_id": 0})
        assert await own.milik(ayu, "cash_advance_settlements", d) is boleh, i
