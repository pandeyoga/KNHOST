"""G3-B — perbaikan tinjauan akhir G3 (B-M4): koreksi harga master (Daftar Dampak, `config_impact_service.apply`)
menghitung ulang pesanan dengan POTRET aturan pajak pesanan itu (`tax_config_service.potret_dokumen`), sama dengan semua
jalur hitung ulang lain (amandemen, batal baris, potong, sampel — TX-T1). Dulu memakai aturan PT hari ini: sesudah tarif
bertanggal baru berlaku, pesanan lama yang dikoreksi harganya memakai tarif baru sementara `tax_snapshot`-nya tetap lama.

Fixture (disisipkan langsung): produk Rp100.000 dan pesanan lama tanpa `tax_snapshot` ber-`ppn_rate` 5 % `excluded`
(potret dokumen lama). Hitungan tangan: harga baru Rp120.000 × 10 = Rp1.200.000; PPN potret 5 % dari DPP Rp1.200.000
(tanpa DPP nilai lain pada dokumen lama) = Rp60.000; total Rp1.260.000. Tarif PT hari ini (bukan 5 %) memberi angka lain.
"""
import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio


async def test_G3B_T10_U1_koreksi_harga_master_memakai_potret_pajak_pesanan(aplikasi, db):
    from services import config_impact_service as impact
    from services import tax_config_service as tcs
    pid, oid = "prd_g3b_t10", "so_g3b_t10"
    await db.products.insert_one({"id": pid, "sku": "G3BT10", "name": "Kain Uji Potret", "price": 100_000.0,
                                  "base_unit": "meter"})
    order = {"id": oid, "number": "KSC/SO-G3BT10", "entity_id": "ent_ksc", "status": "confirmed",
             "customer_name": "Toko Uji", "order_discount_percent": 0, "ppn_rate": 5.0, "ppn_mode": "excluded",
             "is_pkp": True, "items": [{"product_id": pid, "product_name": "Kain Uji Potret", "quantity": 10,
                                        "unit": "meter", "price": 100_000.0}],
             "total_amount": 1_000_000.0, "dpp": 1_000_000.0, "ppn_amount": 50_000.0, "grand_total": 1_050_000.0,
             "created_at": now_iso()}
    await db.sales_orders.insert_one(dict(order))
    hari_ini = tcs.potret(await tcs.tax_settings("ent_ksc"))
    assert float(hari_ini["ppn_rate"]) != 5.0        # tarif PT sekarang berbeda dari potret pesanan
    out = await impact.apply(pid, 120_000, [oid], reason="koreksi harga uji potret", actor="uji")
    assert [d["doc_id"] for d in out["changed_documents"]] == [oid]
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    assert so["total_amount"] == 1_200_000.0
    assert so["ppn_amount"] == 60_000.0 and so["grand_total"] == 1_260_000.0
