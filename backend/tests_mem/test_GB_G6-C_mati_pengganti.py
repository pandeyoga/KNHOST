"""G6-C putaran 4 — server mati di tengah "Buat pesanan pengganti": yang sudah lahir dipakai lagi, tidak pernah dua."""
import pytest

from core_utils import now_iso
from pembantu_g6c import KSC, pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_g6c_mati import disapu, tiap_titik
from pembantu_rqc import buat_qc2, proses_uang, setujui, uid

pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


# ═══ Pesanan pengganti (putaran 4) ═══════════════════════════════════════════════════════════════════════════════════
@pytest.fixture
async def ganti(klien, h_sales, kepala_admin, db, dunia):
    """Satu roll lunas yang diputus Tukar; permintaannya "Buat pesanan pengganti"."""
    from services.roll_service import rebuild_balance
    asal = await db.inventory_rolls.find_one({"id": dunia["rolls"]["RX"]["id"]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**asal, "id": uid("roll"), "roll_no": uid("STOK"), "status": "available", "length": 40.0,
                                           "length_initial": 40.0, "length_remaining": 40.0, "warehouse_id": dunia["gdj"]}
                                          for _ in range(70)])
    await rebuild_balance(dunia["produk"], dunia["gdj"], KSC)

    async def siapkan():
        so = await pesanan(db, dunia, bayar=1, panjang=(40.0,))
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": so["kode"][0]}])
        await setujui(klien, kepala_admin, r["id"])
        assert (await proses_uang(klien, kepala_admin, r["id"], {so["roll"][0]: "exchange"})).status_code == 200
        return {"id": r["id"], "so": so["id"]}

    async def aksi(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/replacement-order", headers=kepala_admin,
                                json={"items": [{"product_id": dunia["produk"], "qty_yard": 40}]})
    return siapkan, aksi


async def lihat_ganti(db, rid):
    d = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    so = await db.sales_orders.find({"replacement_for_return.return_id": rid}, {"_id": 0}).to_list(9)
    milik = {o["id"] for o in so}
    rolls = await db.inventory_rolls.find({"status": {"$in": ["reserved", "committed"]}}, {"_id": 0, "id": 1, "reserved_ref": 1}).to_list(500)
    semua = {o["id"] async for o in db.sales_orders.find({}, {"_id": 0, "id": 1})}
    return {"retur": (d["exchange_pending"], d["exchange_credit_open"], len(d.get("replaced_roll_ids") or []),
                      len(d.get("replacement_orders") or []), d.get("replacement_order_id") in milik, "saga_lock" in d,
                      (d.get("replacement_summary") or {}).get("to_bill")),
            "pesanan": [(o["status"], o["grand_total"], [p["amount"] for p in o.get("payments") or []], o["sales_id"]) for o in so],
            "roll": sum((r.get("reserved_ref") or {}).get("id") in milik for r in rolls),
            "roll_tanpa_pesanan": sum((r.get("reserved_ref") or {}).get("id") not in semua for r in rolls),
            "saldo_dipakai": sorted([(x["status"], x["applied_amount"]) async for x in db.store_credit_redemptions.find({"ref_id": rid})]),
            "harga_terbuka": await db.price_approvals.count_documents(
                {"replacement_return_id": rid, "$or": [{"scope": {"$ne": "order"}}, {"valid_until": {"$gt": now_iso()}}]}),
            "niat": await db.niat_transaksi.count_documents({"isi.pengganti_retur": rid, "gl_status": {"$in": ["pending", "failed"]}})}


async def test_G6C4_mati_membuat_pengganti_diteruskan_penyapu(db, mesin, ganti):
    await tiap_titik(db, mesin, *ganti, disapu, tiap=4, lihat=lihat_ganti)


async def test_G6C4_mati_membuat_pengganti_lalu_ditekan_lagi(db, mesin, ganti):
    """Tanpa penyapu: tombol yang sama memakai pesanan yang sudah lahir, juga bila kuncinya sudah dilepas paksa."""
    siapkan, aksi = ganti

    async def tekan(c):
        menunggu = (await db.sales_returns.find_one({"id": c["id"]}))["exchange_pending"]
        r = await aksi(c)
        assert r.status_code == 200 or not menunggu, r.text      # 400 hanya bila penggantinya sudah tercatat di returnya

    async def lepas_paksa(c):
        await db.sales_returns.update_one({"id": c["id"]}, {"$unset": {"saga_lock": ""}})
        await tekan(c)
    await tiap_titik(db, mesin, siapkan, aksi, tekan, tiap=6, lihat=lihat_ganti)
    await tiap_titik(db, mesin, siapkan, aksi, lepas_paksa, tiap=6, lihat=lihat_ganti)
