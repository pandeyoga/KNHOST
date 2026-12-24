"""G6-A — perkiraan selesai pesanan khusus: jalur paling lambat, isian divisi di layar kerjanya, pemberitahuan ke sales
beserta sebabnya, tanda terlambat, dan tanggal kirim Pesanan Penjualan."""
import datetime as dt

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, uid, warna
from pembantu_plg import pelanggan
from pembantu_rqc import larik_bertapis
from services import special_order_perkiraan as svc
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio


def hari(n: int) -> str:
    return (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=n)).isoformat()


@pytest.fixture(autouse=True)
def simpanan(tmp_path, monkeypatch):
    from services import storage_service
    monkeypatch.setattr(storage_service, "STORAGE_DIR", tmp_path)
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    sales = await akun("sales")
    return {"cus": await pelanggan(db, nama="Toko Perkiraan G6A", sales_id=sales["id"]), "sales": sales, "h_sales": await sesi(sales),
            "h_desainer": await sesi(await akun("designer")), "h_md": await sesi(await akun("md"))}


async def _pesan(klien, h, d, *, butuh: int = 90):
    """Dua barang: cetak dari contoh pelanggan (desain → sample) dan celup (labdip), kainnya diisi per barang."""
    butir = {"source_type": "customer_reference", "quantity": 100, "unit": "meter"}
    r = await klien.post("/api/special-orders", headers=h, json={
        "customer_id": d["cus"]["id"], "entity_id": KSC, "title": "Kawung", "expected_delivery": hari(butuh),
        "submit_for_approval": True, "items": [
            {**butir, "description": "Cetak", "request_types": ["printing"], "fabric_type": "woven", "gramasi": 135, "lebar": 150},
            {**butir, "description": "Celup", "request_types": ["labdip"], "fabric_type": "knit", "gramasi": 180,
             "color_targets": [{"hex": "#E65100", "name": "Jingga"}]}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _setujui(klien, h, od_id):
    r = await klien.post(f"/api/special-orders/{od_id}/approve", headers=h, json={"notes": ""})
    assert r.status_code == 200 and not r.json().get("routing_errors"), r.text


async def _lacak(klien, h, od_id):
    r = await klien.get(f"/api/special-orders/{od_id}/lacak", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _notif(db, d, od_id):
    return await db.notifications.find({"type": "special_order_perkiraan", "recipient_user": d["sales"]["id"],
                                        "ref": {"$regex": od_id}}, {"_id": 0}).to_list(50)


async def test_rencana_dari_lama_bawaan_dan_jalur_paling_lambat(klien, db, kepala_admin, d):
    od = await _pesan(klien, d["h_sales"], d)
    await _setujui(klien, kepala_admin, od["id"])
    j = await _lacak(klien, d["h_sales"], od["id"])
    cetak, celup = j["barang"]
    assert [t["tahap"] for t in cetak["tahap"]] == ["desain", "sample", "acc", "bahan", "qc", "kirim"]
    assert [t["tahap"] for t in celup["tahap"]] == ["labdip", "acc", "bahan", "qc", "kirim"]
    # desain 7 → sample 7 → ACC 3 → bahan 21 → QC 2 → kirim 2 = 42 hari; celup tanpa desain = 35 hari
    assert (cetak["perkiraan"], celup["perkiraan"], j["tanggal"], j["terlambat"]) == (hari(42), hari(35), hari(42), False)
    assert [t["keadaan"] for t in cetak["tahap"]] == ["berjalan"] + ["menunggu"] * 5
    simpan = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert (simpan["perkiraan"]["tanggal"], simpan["perkiraan"]["tahap"]) == (hari(42), "desain")
    # Tiap permintaan membawa kain barangnya sendiri dan target tahapnya sendiri (bukan tenggat pelanggan)
    dsr = await db.design_requests.find_one({"special_order_id": od["id"]}, {"_id": 0})
    smp = await db.md_samples.find_one({"special_order_id": od["id"]}, {"_id": 0})
    assert dsr["due_date"] == smp["target_date"] == hari(7)
    assert "135 gsm" in dsr["brief"] and "180 gsm" in smp["brief"] and "rajut" in smp["brief"]
    spek = await db.md_specs.find_one({"id": smp["spec_id"]}, {"_id": 0})
    assert (spek["target"]["fabric_type"], spek["target"]["gramasi"]) == ("knit", 180)


async def test_divisi_memundurkan_perkiraan_sales_diberi_tahu_sebabnya(klien, db, kepala_admin, d):
    od = await _pesan(klien, d["h_sales"], d, butuh=43)
    await _setujui(klien, kepala_admin, od["id"])
    dsr = await db.design_requests.find_one({"special_order_id": od["id"]}, {"_id": 0})
    smp = await db.md_samples.find_one({"special_order_id": od["id"]}, {"_id": 0})
    await db.design_requests.update_one({"id": dsr["id"]}, {"$set": {"assigned_name": "Desainer Uji"}})
    assert (await _lacak(klien, d["h_sales"], od["id"]))["pemegang"] == "Desainer Uji"
    url = f"/api/perkiraan-selesai/desain/{dsr['id']}"
    # sales tidak boleh mengisi pekerjaan divisi lain; mundur wajib bersebab (pilihan umum; catatan bebasnya tidak ke sales)
    assert (await klien.patch(url, headers=d["h_sales"], json={"tanggal": hari(12)})).status_code == 403
    r = await klien.patch(url, headers=d["h_md"], json={"tanggal": hari(12)})
    assert r.status_code == 400 and "sebab" in r.json()["detail"]
    r = await klien.patch(url, headers=d["h_md"], json={"tanggal": hari(12), "sebab": "antrean", "alasan": "desainer sakit"})
    assert r.status_code == 200, r.text
    j = await _lacak(klien, d["h_sales"], od["id"])
    # sebelumnya 42 hari, desain mundur 5 hari → 47 hari, lewat 4 hari dari yang dibutuhkan pelanggan
    assert (j["tanggal"], j["lewat_hari"], j["terlambat"]) == (hari(47), 4, True)
    assert j["barang"][0]["tahap"][0]["terlambat"] and not j["barang"][0]["tahap"][1]["terlambat"]
    r = (await klien.get("/api/special-orders", headers=d["h_sales"], params={"terlambat": True})).json()   # kartu Terlambat di daftar
    assert [x["id"] for x in r["items"]] == [od["id"]] and r["terlambat"] == 1
    n = await _notif(db, d, od["id"])
    assert len(n) == 1 and "Desain mundur dari" in n[0]["body"] and "antrean desain sedang penuh" in n[0]["body"] and "sakit" not in n[0]["body"], n
    # Labdip mundur tetapi jalurnya masih lebih cepat → perkiraan pesanan tetap, sales tidak diganggu
    r = await klien.patch(f"/api/perkiraan-selesai/sample/{smp['id']}", headers=d["h_md"],
                          json={"tanggal": hari(9), "alasan": "mesin celup antre"})
    assert r.status_code == 200, r.text
    assert (await _lacak(klien, d["h_sales"], od["id"]))["tanggal"] == hari(47)
    await svc.segarkan(od["id"])
    assert len(await _notif(db, d, od["id"])) == 1


async def test_tahap_lewat_tanggal_ditandai_dan_diberitahukan_sekali(klien, db, kepala_admin, d):
    od = await _pesan(klien, d["h_sales"], d)
    await _setujui(klien, kepala_admin, od["id"])
    smp = await db.md_samples.find_one({"special_order_id": od["id"]}, {"_id": 0})
    dsr = await db.design_requests.find_one({"special_order_id": od["id"]}, {"_id": 0})
    # desain disetujui hari ini → jalur cetak 35 hari; labdip lewat 1 hari → jalurnya mulai dihitung dari hari ini
    await db.design_requests.update_one({"id": dsr["id"]}, {"$set": {"status": "approved", "decided_at": now_iso()}})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"items.0.status": "cancelled"}})
    await svc.segarkan(od["id"])   # tinggal barang celup: 35 hari
    await db.md_samples.update_one({"id": smp["id"]}, {"$set": {"target_date": hari(-1)}})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"perkiraan.tanggal": hari(27), "perkiraan.rinci": {
        f"{od['items'][1]['id']}:{k}": hari(-1) for k in ("labdip", "acc", "bahan", "qc", "kirim")}}})
    await svc.job_harian()
    await svc.job_harian()
    simpan = (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["perkiraan"]
    assert simpan["tanggal"] == hari(28) and simpan["terlambat"] and simpan["tahap_terlambat"] == ["Labdip"]
    assert simpan["sebab_umum"].startswith("Labdip belum selesai, seharusnya")
    assert len(await _notif(db, d, od["id"])) == 1


async def test_perkiraan_po_dan_tanggal_kirim_pesanan_penjualan(klien, db, kepala_admin, d):
    """Pembelian mengisi perkiraan tiba di PO-nya; saat jadi Pesanan Penjualan tanggal kirimnya ikut."""
    dunia = await buat_dunia(db)
    w = await warna(db, dunia)
    od = await pesanan(db, dunia, w, so="so_g6a_ada", extra={"created_by": d["sales"]["email"], "routed_at": now_iso(),
                                                           "expected_delivery": hari(60)})
    po = uid("po")
    await db.purchase_orders.insert_one({"id": po, "po_number": f"KSC/PO-{po[-4:]}", "entity_id": KSC, "status": "pending", "items": [],
                                         "special_order_id": od["id"], "expected_delivery_date": hari(20), "created_at": now_iso()})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {
        "fulfillment": {od["items"][0]["id"]: {"docs": [{"type": "po", "id": po}]}}}})
    await svc.segarkan(od["id"])
    j = await _lacak(klien, kepala_admin, od["id"])
    assert [(t["tahap"], t["keadaan"]) for t in j["barang"][0]["tahap"]] == [
        ("labdip", "selesai"), ("acc", "selesai"), ("bahan", "berjalan"), ("qc", "menunggu"), ("kirim", "menunggu")]
    assert j["tanggal"] == hari(24)   # PO tiba 20 + QC 2 + kirim 2
    r = await klien.patch(f"/api/perkiraan-selesai/po/{po}", headers=kepala_admin, json={"tanggal": hari(26), "sebab": "pengiriman", "alasan": "kapal telat"})
    assert r.status_code == 200, r.text
    segar = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert segar["perkiraan"]["tanggal"] == hari(30) and "pengiriman pemasok terlambat" in segar["perkiraan"]["sebab_umum"]
    assert (await db.purchase_orders.find_one({"id": po}))["expected_delivery_date"] == hari(20)   # janji PO tidak berubah
    # Isi yang dibaca sales tidak memuat nama pemasok atau harga
    teks = str(await _lacak(klien, kepala_admin, od["id"]))
    assert "supplier" not in teks and "price" not in teks


async def test_pesanan_penjualan_memakai_tanggal_perkiraan(klien, db, kepala_admin, d, monkeypatch):
    from routers import sales_orders as jual
    dunia = await buat_dunia(db)
    od = await pesanan(db, dunia, await warna(db, dunia), extra={"routed_at": now_iso(), "expected_delivery": hari(60)})
    dapat = {}

    async def _buat(payload, _request):
        dapat["tanggal"] = payload.delivery_date
        return {"id": uid("so"), "number": "SO-UJI"}
    monkeypatch.setattr(jual, "create_order", _buat)
    r = await klien.post(f"/api/special-orders/{od['id']}/convert-to-so", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert dapat["tanggal"] == (await svc.hitung(od))["tanggal"] == hari(18)   # makloon 14 + QC 2 + kirim 2
