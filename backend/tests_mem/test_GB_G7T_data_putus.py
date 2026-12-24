"""G7-T — kunci antar-PT dari proses mati (KB-09), pemeriksa bawaan (UANG-12), dan skrip data yang terlanjur salah.

Hitung tangan: transaksi antar-PT 100 m × Rp 50.000 = 5.000.000; konfirmasi = 2 jurnal, batal = 2 pembalik, neto 0."""
from __future__ import annotations

import sys
from argparse import Namespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from core_utils import now_iso
from test_GB_G1F_antar_pt import KANDA, KSC, _asal, _pasangan
from test_GB_G1F_batal_antar_pt import _neto, _pembalik, _terkonfirmasi

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
pytestmark = pytest.mark.anyio


def _lalu(menit: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


async def _kunci(db, pid, aksi, menit=11, **niat):
    await db.interco_transactions.update_one({"id": f"{pid}_s"}, {"$set": {"saga_lock": {
        "action": aksi, "by": "Rina", "started_at": _lalu(menit), "token": "lk_mati", "niat": {"aksi": aksi, **niat}}}})


# ── KB-09 — kunci pasangan antar-PT ──────────────────────────────────────────────────────────────────────────────────
async def test_KB09_konfirmasi_mati_sesudah_status_dilanjutkan_penyapu(aplikasi, db):
    from services import niat
    await db.interco_transactions.insert_many([{**x, "gl_status": "pending", "updated_at": _lalu(11)} for x in _pasangan("k9a", "confirmed")])
    await _kunci(db, "k9a", "interco_confirm", menit=2)
    await niat.sapu()   # masih berjalan: tidak disentuh
    assert await db.journal_entries.count_documents({"source_id": {"$regex": "^k9a:"}}) == 0
    await _kunci(db, "k9a", "interco_confirm")
    await niat.sapu()
    await niat.sapu()
    d = await _asal(db, "k9a")
    assert "saga_lock" not in d and d["gl_status"] == "posted"
    assert await db.journal_entries.count_documents({"source_id": {"$regex": "^k9a:"}}) == 2


async def test_KB09_batal_mati_sebelum_status_diteruskan_dengan_alasan_aslinya(aplikasi, db):
    from services import niat
    await _terkonfirmasi(db, "k9b", tugas=True)
    await _kunci(db, "k9b", "interco_cancel", alasan="salah pilih PT", berjurnal=True)
    await niat.sapu()
    d = await _asal(db, "k9b")
    assert (d["status"], d["cancel_reason"], d["cancelled_by"], "saga_lock" in d) == ("cancelled", "salah pilih PT", "Rina", False)
    assert await _pembalik(db, "k9b") == 2 and await _neto(db, "k9b") == {}
    assert (await db.warehouse_transfers.find_one({"id": "wt_k9b"}))["status"] == "cancelled"


async def test_KB09_aksi_lain_menuntaskan_kunci_mati_dulu(aplikasi, db):
    """Konfirmasi mati sesudah status; orang lain membatalkan: jurnal konfirmasi terbit dulu, lalu dibalik."""
    from services import interco_service as ics
    await db.interco_transactions.insert_many([{**x, "gl_status": "pending"} for x in _pasangan("k9c", "confirmed")])
    await _kunci(db, "k9c", "interco_confirm")
    await ics.cancel("k9c_s", "Budi", "salah pilih PT")
    assert await _pembalik(db, "k9c") == 2 and await _neto(db, "k9c") == {}


async def test_KB09_tugas_gudang_mati_sebelum_tersimpan_rollnya_bebas(aplikasi, db):
    from services import niat
    await _terkonfirmasi(db, "k9d")
    await db.inventory_rolls.insert_one({"id": "r_k9d", "roll_no": "R-K9D", "product_id": "p", "warehouse_id": "w", "status": "reserved",
                                         "owner_entity_id": KSC, "length_remaining": 100, "length_initial": 100, "length_reserved": 0,
                                         "reserved_ref": {"type": "transfer", "id": "trn_mati"}, "unit": "meter"})
    await _kunci(db, "k9d", "interco_warehouse_task", transfer_id="trn_mati")
    await niat.sapu()
    r = await db.inventory_rolls.find_one({"id": "r_k9d"})
    assert (r["status"], r.get("reserved_ref")) == ("available", None)
    assert "saga_lock" not in await _asal(db, "k9d")


# ── UANG-12 — pemeriksa bawaan ───────────────────────────────────────────────────────────────────────────────────────
async def test_UANG12_tiap_kerusakan_tertangkap_dan_data_bersih_lolos(aplikasi, db):
    from integrity_terhenti import periksa_terhenti
    awal = {k: list(v) for k, v in (await periksa_terhenti(db)).items()}
    ts = _lalu(11)

    def je(sid, jenis="interco_transaction", ent=KSC):
        return {"id": f"je_{sid}", "source_type": jenis, "source_id": sid, "entity_id": ent, "status": "posted", "total_debit": 5_000_000,
                "lines": [], "created_at": ts}
    await db.interco_transactions.insert_many(_pasangan("k12", status="cancelled"))
    await db.journal_entries.insert_many([je("k12:seller"), je("k12:buyer", ent=KANDA), je("k12:seller:reversal"),
                                          je("kas_k12", "cash_transaction")])
    await db.cash_transactions.insert_one({"id": "kas_k12", "number": "KAS-K12", "status": "void", "entity_id": KSC, "updated_at": ts})
    await db.vendor_bills.insert_one({"id": "vb_k12", "number": "VB-K12", "entity_id": KSC, "updated_at": ts,
                                      "saga_lock": {"action": "x", "started_at": ts}})
    await db.store_credit_ledger.insert_many([{"id": f"scl_k12{i}", "customer_id": "c_k12", "entity_id": KSC, "amount": a}
                                              for i, a in enumerate((400_000, -900_000))])
    await db.purchase_returns.insert_one({"id": "pr_k12", "number": "PRET-K12", "source": "qc_reject", "status": "pending_approval",
                                          "items": [{"qty_base": 40}]})
    await db.inventory_rolls.insert_one({"id": "r_k12", "roll_no": "R-K12", "status": "available", "length_remaining": 10})
    await db.wms_tasks.insert_one({"id": "t_k12", "flow_type": "outbound", "source_type": "sales_order", "status": "picking", "order_number": "SO-K12",
                                   "scan_log": [{"scan_type": "pick", "roll_id": "r_k12"}]})
    await db.intercompany_eliminations.insert_many([{"id": f"el_k12{i}", "source_non_trade_key": "k12|2026-12"} for i in (1, 2)])
    hasil = await periksa_terhenti(db)
    baru = {k: [x for x in v if x not in awal[k]] for k, v in hasil.items()}
    assert baru["INV-HENTI-01"] == ["kunci x pada vendor_bills VB-K12"]
    assert baru["INV-HENTI-02"] == ["KAS-K12: 1 jurnal, 0 pembalik"]
    assert baru["INV-HENTI-03"] == [f"c_k12 di {KSC}: -500,000"]
    assert baru["INV-HENTI-04"] == ["PRET-K12 (pending_approval)"]
    assert baru["INV-HENTI-05"] == ["R-K12 (SO-K12)"]
    assert len(baru["INV-HENTI-06"]) == 1 and "1 jurnal belum dibalik" in baru["INV-HENTI-06"][0]
    assert baru["INV-HENTI-07"] == ["k12|2026-12 ×2"]


# ── Skrip data yang terlanjur salah ──────────────────────────────────────────────────────────────────────────────────
def _arg(**k):
    return Namespace(**{"apply": False, "undo": False, "run_id": "", "show": 5, "report": "", "petakan_kategori": [], "petakan_termin": [],
                        "tutup_saldo_minus": False, "script": "fix_data_2026_12_24_putus_di_tengah", "mode": "uji",
                        "guard_info": {"db": "uji", "production": False, "backup": None}, **k})


async def test_skrip_data_putus_lihat_dulu_terapkan_balik(aplikasi, db, capsys):
    import fix_data_2026_12_24_putus_di_tengah as sk
    ts = now_iso()
    await db.cash_advances.insert_one({"id": "pd_x", "number": "PD-X", "status": "disbursed", "entity_id": KSC})
    await db.cash_advance_settlements.insert_one({"id": "lpj_x", "number": "LPJ-X", "status": "posted_to_gl", "cash_advance_id": "pd_x"})
    await db.product_categories.insert_one({"id": "kat_x", "name": "Batik Tulis X", "nama_lama": ["Batik X"]})
    await db.incentive_rates.insert_many([{"id": f"rt_{n}", "entity_id": KSC, "rate_key": f"kategori:{n}", "category": n, "rate": 3000}
                                          for n in ("Batik X", "Lurik Y")])
    await db.warehouses.insert_one({"id": "wh_x", "name": "Gudang X", "storage_rules": {"categories": ["Batik X"]},
                                    "zones": [{"id": "z", "rules": {"categories": ["Batik X"]}, "racks": []}]})
    await db.payment_terms.insert_one({"id": "pt_x", "code": "TEMPO60X", "name": "Tempo 60", "net_days": 60, "entity_id": "all"})
    await db.suppliers.insert_one({"id": "sup_x", "name": "Pemasok X", "payment_term_code": "NET60X"})
    await db.sales_orders.insert_one({"id": "so_x", "number": "SO-X", "entity_id": KSC, "payment_term_code": "NET60X", "created_at": ts})
    await db.store_credit_ledger.insert_one({"id": "scl_x", "customer_id": "c_x", "entity_id": KSC, "amount": -75_000})
    await db.interco_transactions.insert_many(_pasangan("ptx", status="cancelled"))
    await db.journal_entries.insert_one({"id": "je_ptx", "source_type": "interco_transaction", "source_id": "ptx:buyer", "entity_id": KANDA,
                                         "status": "posted", "total_debit": 5_000_000, "lines": []})

    async def potret():
        out = {}
        for coll in ("cash_advances", "incentive_rates", "warehouses", "suppliers", "sales_orders", "store_credit_ledger", "journal_entries",
                     "interco_transactions"):
            out[coll] = await db[coll].find({}, {"_id": 0}).sort("id", 1).to_list(None)
        return out
    awal = await potret()
    lihat = await sk.jalankan(db, _arg(petakan_termin=["NET60X=TEMPO60X"]))
    assert await potret() == awal and await db.migrations.count_documents({"flag": sk.FLAG}) == 0   # lihat saja tidak menulis
    assert lihat.steps["uang_muka_macet"]["count"] >= 1 and lihat.steps["termin_putus"]["count"] >= 2
    teks = capsys.readouterr().out
    assert "tarif Lurik Y: kategori “Lurik Y” tidak dikenal" in teks and "c_x di" in teks and "belum dibalik di" in teks

    await sk.jalankan(db, _arg(apply=True, petakan_termin=["NET60X=TEMPO60X"]))
    pd = await db.cash_advances.find_one({"id": "pd_x"})
    assert (pd["status"], pd["settled_by_stl_id"]) == ("settled", "lpj_x")
    assert (await db.incentive_rates.find_one({"id": "rt_Batik X"}))["rate_key"] == "kategori:Batik Tulis X"
    assert (await db.incentive_rates.find_one({"id": "rt_Lurik Y"}))["rate_key"] == "kategori:Lurik Y"
    wh = await db.warehouses.find_one({"id": "wh_x"})
    assert wh["storage_rules"]["categories"] == wh["zones"][0]["rules"]["categories"] == ["Batik Tulis X"]
    so = await db.sales_orders.find_one({"id": "so_x"})
    assert (so["payment_term_code"], so["payment_term_days"]) == ("TEMPO60X", 60)
    kini = await potret()   # uang dan antar-PT hanya dilaporkan
    assert [kini[c] for c in ("store_credit_ledger", "journal_entries", "interco_transactions")] == [
        awal[c] for c in ("store_credit_ledger", "journal_entries", "interco_transactions")]
    lagi = await sk.jalankan(db, _arg(petakan_termin=["NET60X=TEMPO60X"]))
    assert not lagi.changes   # idempoten

    await sk.jalankan(db, _arg(apply=True, undo=True))
    assert await potret() == awal


async def test_KB15_makloon_pesanan_khusus_yang_sudah_lahir_dipakai_lagi(aplikasi, db):
    """Order makloonnya sudah lahir tetapi proses putus sebelum tercatat di pesanan: ulangi memakai yang itu."""
    from services import special_order_fulfillment as sof
    await db.makloon_orders.insert_one({"id": "mko_kb15", "mko_number": "MKO-KB15", "status": "draft"})
    await db.purchase_requisitions.insert_one({"id": "pr_kb15", "number": "PR-KB15", "items": [
        {"line_no": 1, "realizations": [{"type": "makloon_order", "ref_id": "mko_kb15", "ref_number": "MKO-KB15", "qty": 10}]}]})
    n = {"key": "k", "item_id": "i", "product_id": "p", "quantity": 10, "unit": "yard"}
    d = await sof._realize_mko({"id": "od_kb15", "number": "OD-KB15"}, n, "pr_kb15", {"name": "uji"})
    assert d["id"] == "mko_kb15" and (await db.makloon_orders.find_one({"id": "mko_kb15"}))["special_order_id"] == "od_kb15"
