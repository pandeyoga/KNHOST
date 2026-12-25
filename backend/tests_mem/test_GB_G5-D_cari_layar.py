"""G5-D — kotak cari Dasbor Penjualan, papan pengiriman, dan tugas gudang: barang ditemukan menurut kode dan nama yang TERLIHAT pencari."""
import pytest

from pembantu_plg import pelanggan, pesanan
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC

SKU, NAMA = "KF-WV21000077-I-QVP-004-BS", "Kain Layar Navy BS"
RAHASIA = ("-QVP-", "QVP-004", "Navy BS")
TERLIHAT = ("KF-WV21000077", "layar navy")
NOV = {"periode": "bebas", "dari": "2026-11-01", "sampai": "2026-11-30"}
IZIN = {"order": ["view"], "sales_dashboard": ["view"], "logistics": ["view"], "wms": ["view"], "warehouse": ["view"]}
JALUR = {"rincian": ("/api/penjualan/rincian", {**NOV, "belah": "barang"}), "opsi": ("/api/penjualan/opsi", {**NOV, "jenis": "barang"}),
         "dokumen": ("/api/penjualan/dokumen", NOV), "terkirim": ("/api/penjualan/dokumen", {**NOV, "ukuran": "terkirim"}),
         "rencana": ("/api/logistics/rencana", {"page": 1, "page_size": 20})}


@pytest.fixture(scope="module")
async def isi(aplikasi, klien, db, akun, sesi, kepala_admin):
    d = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    pid = await pk.barang(db, d, NAMA)
    await db.products.update_one({"id": pid}, {"$set": {"sku": SKU, "grade": "BS", "variant_attrs": {"grade": "BS", "origin": "I"}}})
    t = await pelanggan(db, nama="Toko Layar", sales_id=d["sales"]["id"])
    so = await pesanan(db, t, status="shipped", total=500_000, created_at="2026-11-04", items=[
        {"product_id": pid, "sku": SKU, "product_name": NAMA, "line_code": "woven", "quantity": 5, "base_quantity": 5, "unit": "meter",
         "base_unit": "meter", "price": 100_000, "line_total": 500_000}])
    await db.shipments.insert_one({"id": "sj_g5dl", "shipment_no": "SJ-L1", "order_id": so["id"], "entity_id": KSC, "product_id": pid, "qty": 5, "status": "shipped",
                                   "rolls": [], "created_at": "2026-11-12T03:00:00+00:00", "updated_at": "2026-11-12T03:00:00+00:00"})
    await pk.pesan(klien, db, d, [(pid, 50)])   # satu roll utuh: potongan roll memakai perintah yang tidak dikenal database tiruan
    from services import analytics_facts, incentive_facts
    await analytics_facts.rebuild_facts()
    await incentive_facts.rebuild()   # daftar "terkirim" membaca fakta pengiriman
    return d


async def _ada(klien, kepala, jalur, kata):
    alamat, isian = JALUR[jalur]
    r = await klien.get(alamat, headers={**kepala, "X-Entity-Id": KSC}, params={**isian, "q": kata})
    assert r.status_code == 200, (jalur, r.text)
    return bool(r.json()["items"])


async def test_bagian_yang_disamarkan_tidak_bisa_dicari(isi, klien, akun, sesi, peran_tanpa_acuan):
    kepala = await sesi(await akun(await peran_tanpa_acuan(IZIN)))
    salah = [(j, k, "ditemukan") for j in JALUR for k in RAHASIA if await _ada(klien, kepala, j, k)]
    salah += [(j, k, "tidak ditemukan") for j in JALUR for k in TERLIHAT if not await _ada(klien, kepala, j, k)]
    assert not salah, salah


async def test_yang_melihat_kode_utuh_tetap_menemukan(isi, klien, kepala_admin):
    assert not [(j, k) for j in JALUR for k in RAHASIA + TERLIHAT if not await _ada(klien, kepala_admin, j, k)]
