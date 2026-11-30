"""G6-A T11 (MK-1; peta dampak Asisten Keuangan paket tutup buku G4-fix I-1) — lembar Pencocokan memuat baris WIP makloon
(1-1350) dan GR/IR (2-1150) dari rekonsiliasi `makloon_rekon_service` (angka yang SAMA dengan seksi Tutup Buku), dan skrip
cek data mode lapor (`scripts/cek_data_2026_11_30_g6a_wip_makloon.py`) tidak menulis apa pun.

Fixture (dicatat sebagai fixture): saldo 1-1350 Rp 300.000 dari jurnal kirim bahan tanpa roll di mitra (data menyimpang)
→ buku pembantu 0, selisih Rp 300.000. GR/IR: jurnal manual lama Cr 2-1150 Rp 40.000 → tak terhubung 40.000.
"""
import datetime
import importlib.util
from pathlib import Path

import pytest

from core_utils import now_iso

KSC = "ent_ksc"
IZIN_FIN = {"ai": ["view"], "ai_finance": ["view"], "accounting": ["view"], "cash": ["view"],
            "interco_finance": ["view"], "gl_mapping": ["view"]}


def _bulan_lalu():
    awal_ini = datetime.date.today().replace(day=1)
    return (awal_ini - datetime.timedelta(days=1)).strftime("%Y-%m")


async def _je(baris, st, sid):
    from services import gl_service as gl
    await gl._insert_entry(lines=[{"account_code": a, "debit": d, "credit": k} for a, d, k in baris],
                           description=f"fixture G6-A T11 {sid}", date=now_iso(), source_type=st, source_id=sid,
                           entity_id=KSC, created_by="uji")


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await _je([("1-1350", 300000.0, 0), ("1-1300", 0, 300000.0)], "subcon_issue", "mko_t11:1")
    await _je([("6-4000", 40000.0, 0), ("2-1150", 0, 40000.0)], "manual", "lama_t11")
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    r = await klien.patch(f"/api/users/{adm['id']}", headers=kepala_admin, json={"data": {"ai_finance": {"enabled": True}}})
    assert r.status_code == 200, r.text
    return {"h": {**kepala_admin, "X-Entity-Id": KSC}}


async def _pencocokan(klien, h):
    r = await klien.post("/api/ai/finance/closing-pack", headers=h, json={"period": _bulan_lalu()})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/ai/finance/closing-pack/{r.json()['id']}", headers=h)
    doc = r.json()
    res = {s["key"]: doc["results"].get(s["result_id"]) for s in doc["sections"]}
    return res["pencocokan"]["rows"]


@pytest.mark.anyio
async def test_G6A_T11_U1_pencocokan_memuat_wip_dan_grir(klien, siap):
    rows = await _pencocokan(klien, siap["h"])
    wip = next(r for r in rows if r["item"].startswith("WIP makloon"))
    assert "tidak tersedia" not in (wip.get("note") or ""), wip
    grir = next(r for r in rows if r["item"].startswith("GR/IR"))
    assert (wip["gl"], wip["sub"], wip["difference"]) == (300000.0, 0.0, 300000.0), wip
    assert "1-1350" in wip["item"]
    assert (grir["gl"], grir["difference"]) == (40000.0, 40000.0), grir
    assert "2-1150" in grir["item"] and "tak terhubung" in grir["note"]


def test_G6A_T11_U2_skrip_lapor_tidak_menulis():
    jalur = Path(__file__).resolve().parents[2] / "scripts" / "cek_data_2026_11_30_g6a_wip_makloon.py"
    spec = importlib.util.spec_from_file_location("cek_g6a_wip", jalur)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "cari") and hasattr(mod, "main")
    assert "--apply" not in jalur.read_text(encoding="utf-8")


@pytest.mark.anyio
async def test_G6A_T11_U3_skrip_lapor_hasil_tanpa_tulisan(db, siap):
    jalur = Path(__file__).resolve().parents[2] / "scripts" / "cek_data_2026_11_30_g6a_wip_makloon.py"
    spec = importlib.util.spec_from_file_location("cek_g6a_wip2", jalur)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    koleksi = ("vendor_bills", "journal_entries", "makloon_orders", "inventory_rolls")
    sebelum = {k: await db[k].count_documents({}) for k in koleksi}
    hasil = await mod.cari(db)
    assert set(hasil) == {"tagihan_batal_menggantung", "wip_per_pt", "klaim_cara_lama"}
    pt = next(x for x in hasil["wip_per_pt"] if x["entity_id"] == KSC)
    assert pt["selisih"] == 300000.0
    assert {k: await db[k].count_documents({}) for k in koleksi} == sebelum


@pytest.mark.anyio
async def test_G6A_T11_U4_potongan_selisih_3way_tidak_menambah_selisih(klien, db, siap):
    """Putaran perbaikan 1 (T6 I-2 diwarisi T11) — GR/IR PO yang selesai lewat potongan kontrabon selisih 3-way
    (GR Cr 1.000.000, tagihan Dr 1.100.000, potongan Cr 100.000 → bersih 0) tidak menambah selisih GR/IR di paket
    Asisten maupun skrip lapor: tetap Rp 40.000 dari jurnal manual lama."""
    from services import gl_service as gl
    for baris, st, sid, ref in (
            ([("1-1300", 1000000.0, 0), ("2-1150", 0, 1000000.0)], "goods_receipt", "wms_t11b", {"po_id": "po_t11b"}),
            ([("2-1150", 1100000.0, 0), ("2-1100", 0, 1100000.0)], "vendor_bill", "vb_t11b", {"po_id": "po_t11b"}),
            ([("2-1100", 100000.0, 0), ("2-1150", 0, 100000.0)], "contra_bon_deduction", "cb_t11b:cbd_1", None)):
        await gl._insert_entry(lines=[{"account_code": a, "debit": d, "credit": k} for a, d, k in baris],
                               description=f"fixture G6-A T11 {sid}", date=now_iso(), source_type=st, source_id=sid,
                               entity_id=KSC, created_by="uji", ref=ref)
    grir = next(r for r in await _pencocokan(klien, siap["h"]) if r["item"].startswith("GR/IR"))
    assert (grir["gl"], grir["difference"]) == (40000.0, 40000.0), grir
    assert "potongan kontrabon" in grir["note"], grir
    jalur = Path(__file__).resolve().parents[2] / "scripts" / "cek_data_2026_11_30_g6a_wip_makloon.py"
    spec = importlib.util.spec_from_file_location("cek_g6a_wip3", jalur)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pt = next(x for x in (await mod.cari(db))["wip_per_pt"] if x["entity_id"] == KSC)
    assert pt["grir_tak_terhubung"] == 40000.0, pt
