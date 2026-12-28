"""G4-C T1 (VB-1, rancangan vendor biaya §5.13; keputusan F2, M17) — pemasok non-produk tidak dipakai dokumen pembelian.

Fixture: pemasok `sup_atk` (`vendor_kind=non_produk`) dan `sup_kain` (tanpa field = produk) disisipkan langsung.
Pintu tulis yang diuji (alur API atau fungsi layanan pintunya): PO, amandemen PO, PR (pemasok preferensi), realisasi PR,
blanket PO, RFQ (undangan & award), kontrak pemasok, barang pemasok, daftar harga pemasok, retur beli, sampel R&D,
mitra rute produk. Semua menolak `sup_atk` dengan kalimat yang menyebut pemasok non-produk; `sup_kain` tetap lolos.
"""
import pytest
from fastapi import HTTPException

from core_utils import now_iso

KSC = "ent_ksc"
ATK = {"id": "sup_atk", "code": "SUP-ATK", "name": "Toko ATK Sentosa", "entity_id": "all", "status": "active",
       "vendor_kind": "non_produk", "created_at": now_iso()}
KAIN = {"id": "sup_kain", "code": "SUP-KAIN", "name": "Pabrik Kain Jaya", "entity_id": KSC, "status": "active",
        "created_at": now_iso()}


@pytest.fixture(scope="module")
async def pemasok(db):
    await db.suppliers.insert_many([dict(ATK), dict(KAIN)])
    await db.warehouses.insert_one({"id": "wh_g4c1", "code": "G4C1", "name": "Gudang Uji G4C", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                                    "zones": [], "created_at": now_iso()})
    return True


def _non_produk(detail) -> bool:
    return "pemasok non-produk" in str(detail)


async def test_G4C_T1_U1_po_lewat_api_ditolak(klien, kepala_admin, pemasok):
    r = await klien.post("/api/purchase-orders", headers=kepala_admin,
                         json={"supplier_id": "sup_atk", "items": [], "entity_id": KSC, "warehouse_id": "wh_g4c1"})
    assert r.status_code == 409, r.text
    assert _non_produk(r.json()["detail"]) and "Pesanan Pembelian (PO)" in r.json()["detail"]


async def test_G4C_T1_U1_penjaga_langsung(pemasok):
    from services import vendor_kind as vk
    with pytest.raises(HTTPException) as e:
        await vk.assert_pemasok_produk(dict(ATK), doc_label="Permintaan Penawaran (RFQ)")
    assert e.value.status_code == 409 and _non_produk(e.value.detail)
    await vk.assert_pemasok_produk(dict(KAIN), doc_label="Permintaan Penawaran (RFQ)")   # produk lolos
    assert vk.jenis({}) == "produk" and vk.jenis({"vendor_kind": "xx"}) == "produk"


async def test_G4C_T1_U1_rfq_blanket_amandemen(pemasok):
    from services import po_susun
    from services import po_amendment_service as pas
    from services import rfq_service as rfq
    with pytest.raises(HTTPException) as e:
        await rfq.build_suppliers(["sup_atk"], KSC)
    assert e.value.status_code == 409 and _non_produk(e.value.detail)
    assert (await rfq.build_suppliers(["sup_kain"], KSC))[0]["supplier_id"] == "sup_kain"
    with pytest.raises(HTTPException) as e:
        await po_susun.pemasok_sah("sup_atk", entity_id=KSC, sebutan="Kontrak pembelian")   # PP-07 — satu pintu pemasok untuk kontrak, PO, dan revisinya
    assert _non_produk(e.value.detail) and "Kontrak pembelian" in e.value.detail

    class _P:
        supplier_id = "sup_atk"
    with pytest.raises(HTTPException) as e:
        await pas._resolve_supplier({"supplier_id": "sup_kain"}, _P())
    assert _non_produk(e.value.detail)


async def test_G4C_T1_U1_pr_preferensi_ditolak(klien, kepala_admin, pemasok):
    r = await klien.post("/api/purchase-requisitions", headers=kepala_admin,
                         json={"items": [{"description": "Kertas HVS", "quantity": 1, "unit": "pcs"}],
                               "preferred_supplier_id": "sup_atk", "reason": "uji", "warehouse_id": "wh_g4c1",
                               "entity_id": KSC})
    assert r.status_code in (400, 409), r.text
    assert _non_produk(r.json()["detail"]), r.text


async def test_G4C_T1_U1_kontrak_barang_harga(klien, kepala_admin, pemasok):
    from services import contract_service as cs
    from services import supplier_item_service as sis
    from fastapi import HTTPException   # R1 (keputusan lead) — 409 seragam
    with pytest.raises(HTTPException) as e:
        await cs._partner_snapshot("purchase", "sup_atk")
    assert e.value.status_code == 409 and _non_produk(e.value.detail)
    assert (await cs._partner_snapshot("purchase", "sup_kain"))["name"] == "Pabrik Kain Jaya"
    with pytest.raises(HTTPException) as e:
        await sis._supplier_snapshot("sup_atk")
    assert e.value.status_code == 409 and _non_produk(e.value.detail)
    r = await klien.post("/api/suppliers/sup_atk/price-list", headers=kepala_admin,
                         json={"product_id": "x", "price": 1000})
    assert r.status_code == 409 and _non_produk(r.json()["detail"]), r.text


async def test_G4C_T1_U1_retur_beli_sampel_rute(pemasok):
    from schemas_purchasing import PurchaseReturnCreate
    from services import product_route_service as prs
    from services import purchase_return_service as prt
    from services import rnd_sample_service as rss
    from fastapi import HTTPException   # R1 (keputusan lead) — 409 seragam
    with pytest.raises(HTTPException) as e:
        await prt.create_purchase_return(PurchaseReturnCreate(supplier_id="sup_atk", items=[], warehouse_id="wh"),
                                         "uji")
    assert e.value.status_code == 409 and _non_produk(e.value.detail)
    with pytest.raises(HTTPException) as e:
        await rss._supplier_snapshot("sup_atk")
    assert e.value.status_code == 409 and _non_produk(e.value.detail)
    ids = {p["id"] for p in await rss.partner_options({"entity_id": KSC})}
    assert "sup_kain" in ids and "sup_atk" not in ids
    assert await prs._partner("supplier", "sup_atk", KSC) is None
    assert (await prs._partner("supplier", "sup_kain", KSC))["id"] == "sup_kain"
