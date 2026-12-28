"""G2-A T5 (10-DP-06, keputusan pemilik M4) — pesanan yang sedang diajukan batal/tutup sisa tidak dilepas ke gudang;
lepas otomatis ditunda dan berjalan lagi sesudah permintaannya ditolak atau ditarik.

Rencana `docs/superpowers/plans/2026-11-29-g2-a-instruksi-bayar.md` Task 5. Dulu `so_release_service.auto_release` /
`try_release` → `confirm_core` melepas pesanan yang sedang diajukan batal: tugas gudang lahir lalu langsung tertahan pintu
BTP-3. Kini `confirm_core` menolak (409 berpesan tahan), `try_release` mengembalikan `{released: False, waiting:
"batal"}` tanpa tugas gudang, `release_state.waiting = "batal"`, dan `so_cancel_service.decide(reject)` / `withdraw`
memanggil lepas otomatis.

Persiapan (alur API): pengaturan `sales.cancel_approval_when = selalu` untuk PT uji (pembatalan sales selalu menjadi
permintaan menunggu); pesanan tempo NET30 100 m × Rp10.000 lewat `POST /api/sales-orders` (`reserved`), sales pemilik
(FIXTURE `sales_id`) mengajukan batal (202), lalu Admin "Periksa & lepas". Pelanggan, produk, gudang, roll = FIXTURE.
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji G2A T5 tanpa PPN"}
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g2a5_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    from services import config_resolver as resolver
    cus, adr, prd, wid = _id("cus"), _id("adr"), _id("prd"), _id("wh")
    await db.customers.insert_one({"id": cus, "name": "Toko G2A T5", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                  "address": "Jl. Uji 5", "recipient_name": "Bu Uji",
                                                  "phone": "081200000005"}]})
    await db.products.insert_one({"id": prd, "sku": "G2A5-KAIN", "name": "Kain G2A T5", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang G2A T5", "entity_id": KSC, "city": "Bandung"})
    await resolver.set_value("sales.cancel_approval_when", "selalu", scope_type="entity", scope_id=KSC, actor="uji",
                             reason="uji G2A T5 — setiap pembatalan menjadi permintaan")
    sales, fin = await akun("sales"), await akun("finance")
    return {"h": kepala_admin, "cus": cus, "adr": adr, "prd": prd, "wid": wid, "sales": sales,
            "h_sales": await sesi(sales), "h_fin": await sesi(fin)}


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _tugas(db, oid: str) -> int:
    return await db.wms_tasks.count_documents({"order_id": oid, "flow_type": "outbound", "status": {"$ne": "cancelled"}})


async def _pesan_diajukan_batal(klien, db, siap) -> dict:
    """Alur: pesanan NET30 `reserved` → sales mengajukan batal (202) → Admin "Periksa & lepas" (lepas ditunda)."""
    await db.inventory_rolls.insert_one({
        "id": _id("roll"), "roll_no": f"R-G2A5-{next(_n)}", "product_id": siap["prd"], "owner_entity_id": KSC,
        "warehouse_id": siap["wid"], "status": "available", "active_movement": None, "length_remaining": 100.0,
        "lot": "L-G2A5", "created_at": now_iso()})
    r = await klien.post("/api/sales-orders", headers=siap["h"], json={
        "customer_id": siap["cus"], "shipping_address_id": siap["adr"], "entity_id": KSC, "payment_term_code": "NET30",
        "items": [{"product_id": siap["prd"], "quantity": 100, "unit": "meter"}], **TANPA_PPN})
    assert r.status_code == 200, r.text
    so = r.json()
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": siap["sales"]["id"]}})   # FIXTURE
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=siap["h_sales"],
                         json={"reason": "Pelanggan ingin membatalkan"})
    assert r.status_code == 202, r.text
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={"note": "uji"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["released"] is False and j["release_state"]["waiting"] == "batal", j["release_state"]
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["release"]["requested"] is True, cur["status"]
    assert await _tugas(db, so["id"]) == 0, "tidak ada tugas gudang selama diajukan batal"
    return cur


async def test_G2A_T5_U1_lepas_otomatis_ditunda(klien, db, siap):
    from services import so_release_service as rel
    so = await _pesan_diajukan_batal(klien, db, siap)
    assert await rel.auto_release(so["id"], {"id": "", "name": "uji"}, why="ACC") is None
    assert (await _so(db, so["id"]))["status"] == "approved" and await _tugas(db, so["id"]) == 0
    assert rel.release_state(await _so(db, so["id"]))["waiting"] == "batal"


async def test_G2A_T5_U2_periksa_lepas_menunda(klien, db, siap):
    """PP-02 — "Konfirmasi" cara lama (409) ditutup; "Periksa & lepas" menundanya, dan layanannya sendiri tetap menolak."""
    from fastapi import HTTPException
    from services.so_cancel_service import MESSAGE_HELD
    from services.so_lifecycle_service import confirm_core
    so = await _pesan_diajukan_batal(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={})
    assert r.status_code == 200, r.text
    assert (r.json()["released"], r.json()["release_state"]["waiting"]) == (False, "batal")
    with pytest.raises(HTTPException) as galat:
        await confirm_core(so["id"], {"id": "u", "name": "Uji", "role": "admin"})
    assert (galat.value.status_code, galat.value.detail) == (409, MESSAGE_HELD)
    assert await _tugas(db, so["id"]) == 0


async def test_G2A_T5_U3_ditolak_lepas_otomatis_berjalan(klien, db, siap):
    so = await _pesan_diajukan_batal(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel-request/decision", headers=siap["h_fin"],
                         json={"decision": "reject", "note": "Pelanggan jadi mengambil barangnya"})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "confirmed" and await _tugas(db, so["id"]) >= 1, cur["status"]


async def test_G2A_T5_U4_ditarik_lepas_otomatis_berjalan(klien, db, siap):
    so = await _pesan_diajukan_batal(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel-request/withdraw", headers=siap["h_sales"])
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "confirmed" and await _tugas(db, so["id"]) >= 1, cur["status"]


async def test_G2A_T5_U5_disetujui_batal_tanpa_tugas_gudang(klien, db, siap):
    so = await _pesan_diajukan_batal(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel-request/decision", headers=siap["h_fin"],
                         json={"decision": "approve", "note": "Disetujui"})
    assert r.status_code == 200, r.text
    assert (await _so(db, so["id"]))["status"] == "cancelled" and await _tugas(db, so["id"]) == 0
