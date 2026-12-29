"""G2-C (SKM-16) — pesanan yang batal atau kedaluwarsa tidak meninggalkan SPK QC dan sesi cek muat di antrean gudang."""
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _id(p: str) -> str:
    return f"{p}_{uuid.uuid4().hex[:8]}"


async def _dunia(db, status: str = "confirmed") -> dict:
    so = {"id": _id("so"), "number": f"SO-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "", "customer_name": "Toko Uji",
          "status": status, "grand_total": 100_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0, "payment_status": "unpaid",
          "payment_term_code": "CBD", "items": [], "created_at": now_iso(), "qc_request": {"mode": "full", "status": "required"}}
    await db.sales_orders.insert_one(dict(so))
    dasar = {"entity_id": KSC, "warehouse_id": "wh_uji", "lines": [], "history": [], "created_at": now_iso()}
    spk = {s: _id("insp") for s in ("draft", "in_progress", "done", "milik_lain")}
    await db.inspections.insert_many([
        {**dasar, "id": i, "number": i, "kind": "sales_order", "ref_doc_id": "so_lain" if s == "milik_lain" else so["id"],
         "status": "draft" if s == "milik_lain" else s} for s, i in spk.items()])
    sesi = {s: _id("rvs") for s in ("open", "completed", "dikunci")}
    await db.rfid_verify_sessions.insert_many([
        {"id": i, "kind": "loading_check", "order_id": so["id"], "status": "open" if s == "dikunci" else s, "created_at": now_iso(),
         **({"saga_lock": {"action": "loading_check_complete", "token": "t"}} if s == "dikunci" else {})} for s, i in sesi.items()])
    return {"so": so, "spk": spk, "sesi": sesi}


async def _periksa(db, d: dict, alasan: str) -> None:
    async def baca(kol, i):
        return await db[kol].find_one({"id": i}, {"_id": 0})
    for s in ("draft", "in_progress"):
        x = await baca("inspections", d["spk"][s])
        assert x["status"] == "closed" and alasan in x["closed_reason"] and x["status_history"][-1]["from"] == s, x
    assert (await baca("inspections", d["spk"]["done"]))["status"] == "done"
    assert (await baca("inspections", d["spk"]["milik_lain"]))["status"] == "draft"
    x = await baca("rfid_verify_sessions", d["sesi"]["open"])
    assert x["status"] == "cancelled" and alasan in x["closed_reason"], x
    assert (await baca("rfid_verify_sessions", d["sesi"]["completed"]))["status"] == "completed"
    assert (await baca("rfid_verify_sessions", d["sesi"]["dikunci"]))["status"] == "open"   # petugas sedang menyelesaikannya


async def test_SKM16_batal_menutup_kerja_gudang(klien, db, kepala_admin):
    d = await _dunia(db)
    r = await klien.post(f"/api/sales-orders/{d['so']['id']}/cancel", headers={**kepala_admin, "X-Entity-Id": KSC},
                         json={"reason": "Pelanggan membatalkan pesanan"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    await _periksa(db, d, "Pelanggan membatalkan pesanan")
    assert await db.audit_logs.count_documents({"action": "order_work_closed", "entity_id": d["so"]["id"]}) <= 1


async def test_SKM16_aman_diulang_dan_dipakai_kedaluwarsa(aplikasi, db):
    import inspect

    from services import inventory_service, so_close_remaining_service, turunan_pesanan
    d = await _dunia(db, "expired")
    aktor = {"id": "", "name": "Sistem"}
    assert await turunan_pesanan.tutup(d["so"]["id"], aktor, "Reservasi kedaluwarsa") == {"inspections": 2, "rfid_verify_sessions": 1, "perjalanan_kirim": 0}
    await _periksa(db, d, "Reservasi kedaluwarsa")
    assert await turunan_pesanan.tutup(d["so"]["id"], aktor, "Reservasi kedaluwarsa") == {"inspections": 0, "rfid_verify_sessions": 0, "perjalanan_kirim": 0}
    for modul in (inventory_service, so_close_remaining_service):   # tiap jalur yang mematikan pesanan memanggilnya
        assert "turunan_pesanan.tutup(" in inspect.getsource(modul), modul.__name__
