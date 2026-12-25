"""G2-B — satu catatan kejadian dokumen: setiap perpindahan status meninggalkan jejak, sekali, tanpa mengganggu aksinya."""
import asyncio

import pytest

import doc_status_registry as kamus
from db import db
from services import doc_events, pintu_status

UJI_CATATAN = "yang diuji pencatatan kejadiannya, bukan syarat statusnya"   # G2-C — pintu status menuntut asal atau alasan

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _pencatat_sehat(monkeypatch, tmp_path):
    """Gangguan yang dibuat satu uji tidak terbawa ke uji berikutnya, juga tidak lewat berkas antreannya."""
    monkeypatch.setattr(doc_events, "_berkas_antrean", lambda: tmp_path / "antrean" / "doc_events.jsonl")
    _nyala_ulang()


def _nyala_ulang():
    """Keadaan modul sesudah server mati dan menyala lagi: memori kosong, berkas dan basis data tetap."""
    doc_events._TERTUNDA.clear()
    doc_events._JEDA["sampai"] = 0.0
    doc_events._CATATAN.update(gagal=0, dibuang=0, terakhir="", sebab="")
    doc_events._CATATAN["contoh"].clear()
    doc_events._BERKAS.update(dimuat=False, berisi=False)


AKTOR = {"id": "user_uji", "name": "Rina"}


async def _so(so_id="so_g2b", **isi):
    doc = {"id": so_id, "number": f"SO-{so_id}", "status": "confirmed", "entity_id": "ent_ksc", "customer_id": "cust_1",
           "sales_id": "user_sales_01", "delivery_date": "2026-12-30", "updated_at": "2026-12-24T01:00:00+00:00", **isi}
    await db.sales_orders.delete_many({"id": so_id})
    await db.doc_events.delete_many({"doc_id": so_id})
    await db.sales_orders.insert_one({**doc})
    return doc


async def _jejak(doc_id):
    return await db.doc_events.find({"doc_id": doc_id}, {"_id": 0}).sort("at", 1).to_list(50)


async def test_catat_kejadian_lengkap_dan_idempoten(aplikasi):
    so = await _so()
    for _ in range(3):   # permintaan yang diulang untuk versi dokumen yang sama = satu kejadian
        assert await doc_events.catat_kejadian("sales_order", so, "status", "approved", "confirmed", AKTOR, catatan="uji")
    baris = await _jejak("so_g2b")
    assert len(baris) == 1
    b = baris[0]
    assert (b["doc_type"], b["doc_no"], b["event"], b["status_dari"], b["status_ke"]) == (
        "sales_order", "SO-so_g2b", "status", "approved", "confirmed")
    assert b["entity_id"] == "ent_ksc" and b["customer_id"] == "cust_1" and b["note"] == "uji"
    assert b["actor"] == {"id": "user_uji", "name": "Rina"}
    assert b["pic_id"] == "user_sales_01" and b["due_at"] == "2026-12-30"
    # versi berikutnya = kejadian baru, walau perpindahannya sama
    await doc_events.catat_kejadian("sales_order", {**so, "updated_at": "2026-12-24T02:00:00+00:00"}, "status",
                                    "approved", "confirmed", AKTOR)
    assert len(await _jejak("so_g2b")) == 2


async def test_status_tidak_berubah_tidak_dicatat(aplikasi):
    so = await _so()
    assert await doc_events.catat_kejadian("sales_order", so, "status", "confirmed", "confirmed", AKTOR) is None
    assert await _jejak("so_g2b") == []


async def test_gagal_mencatat_tidak_menggagalkan_aksi_dan_terlihat(aplikasi, monkeypatch, caplog):
    await _so()
    class Rusak:
        async def update_one(self, *a, **k):
            raise RuntimeError("basis data penuh")
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Rusak())
    r = await pintu_status.tulis("sales_orders", {"id": "so_g2b"}, {"$set": {"status": "picked"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
    assert r.modified_count == 1
    assert (await db.sales_orders.find_one({"id": "so_g2b"}))["status"] == "picked"
    monkeypatch.undo()
    sehat = await doc_events.kesehatan()
    assert sehat["gagal"] >= 1 and "SO-so_g2b" in str(sehat["contoh"])
    assert any("so_g2b" in r.getMessage() for r in caplog.records)


async def test_pencatat_lambat_dilepas(aplikasi, monkeypatch):
    so = await _so()
    class Lambat:
        async def update_one(self, *a, **k):
            await asyncio.sleep(5)
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Lambat())
    monkeypatch.setattr(doc_events, "BATAS_DETIK", 0.05)
    awal = asyncio.get_running_loop().time()
    assert await doc_events.catat_kejadian("sales_order", so, "status", "a", "b", AKTOR) is None
    assert asyncio.get_running_loop().time() - awal < 1


async def test_pintu_mencatat_status_lama_dan_baru(aplikasi):
    await _so()
    r = await pintu_status.tulis("sales_orders", {"id": "so_g2b", "status": "confirmed"},
                                 {"$set": {"status": "picked", "updated_at": "2026-12-24T03:00:00+00:00"}}, aktor=AKTOR)
    assert (r.matched_count, r.modified_count) == (1, 1)
    # saringan yang tidak cocok lagi: tidak menulis, tidak mencatat
    r = await pintu_status.tulis("sales_orders", {"id": "so_g2b", "status": "confirmed"}, {"$set": {"status": "picked"}})
    assert (r.matched_count, r.modified_count) == (0, 0)
    # tulisan tanpa status: tidak ada kejadian
    await pintu_status.tulis("sales_orders", {"id": "so_g2b"}, {"$set": {"note": "x"}})
    baris = await _jejak("so_g2b")
    assert [(b["status_dari"], b["status_ke"]) for b in baris] == [("confirmed", "picked")]
    assert baris[0]["actor"]["name"] == "Rina"


async def test_pintu_ambil_mengembalikan_dokumen_sesudahnya(aplikasi):
    await _so()
    doc = await pintu_status.ambil("sales_orders", {"id": "so_g2b", "status": "confirmed"},
                                   {"$set": {"status": "picked"}}, aktor=AKTOR)
    assert doc["status"] == "picked" and "_id" not in doc
    assert await pintu_status.ambil("sales_orders", {"id": "so_g2b", "status": "confirmed"}, {"$set": {"status": "x"}}) is None
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_g2b")] == [("confirmed", "picked")]


async def test_pintu_ambil_status_lama_tak_disebut_di_saringan(aplikasi):
    await _so()
    await pintu_status.ambil("sales_orders", {"id": "so_g2b"}, {"$set": {"status": "cancelled"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_g2b")] == [("confirmed", "cancelled")]


async def test_pintu_tulis_banyak(aplikasi):
    for i in ("so_b1", "so_b2"):
        await _so(i, grup="g2b", status="reserved")
    await _so("so_b3", grup="g2b", status="cancelled")
    r = await pintu_status.tulis_banyak("sales_orders", {"grup": "g2b", "status": "reserved"},
                                        {"$set": {"status": "cancelled"}}, aktor=AKTOR)
    assert r.modified_count == 2
    assert [len(await _jejak(i)) for i in ("so_b1", "so_b2", "so_b3")] == [1, 1, 0]


async def test_tugas_gudang_dimiliki_gudang(aplikasi):
    await db.wms_tasks.delete_many({"id": "wms_g2b"})
    await db.wms_tasks.insert_one({"id": "wms_g2b", "flow_type": "outbound", "order_number": "SO-9", "status": "created",
                                   "entity_id": "ent_ksc", "warehouse_id": "wh_jakarta", "created_by": "Rina"})
    await pintu_status.tulis("wms_tasks", {"id": "wms_g2b"}, {"$set": {"status": "picking"}}, aktor={"name": "Budi"}, tanpa_syarat=UJI_CATATAN)
    b = (await _jejak("wms_g2b"))[0]
    assert b["doc_type"] == "picking_task" and b["warehouse_id"] == "wh_jakarta" and b["pic_id"] == ""
    assert kamus.pemegang("picking_task", {"warehouse_id": "wh_jakarta"})["pemilik"] == "gudang"


async def test_kemajuan_gudang_mengganti_status_pesanan_dengan_jejak(aplikasi):
    """Cacat asal: status pesanan dari kemajuan gudang berganti tanpa catatan siapa dan kapan."""
    from services.fulfillment_status import recompute_so_status
    await _so()
    await db.wms_tasks.delete_many({"order_id": "so_g2b"})
    await db.wms_tasks.insert_one({"id": "wms_g2b2", "flow_type": "outbound", "order_id": "so_g2b", "quantity": 10,
                                   "picked_qty": 10, "status": "packing"})
    assert await recompute_so_status("so_g2b") == "picked"
    assert await recompute_so_status("so_g2b") == "picked"   # hitung ulang tanpa perubahan: tidak menambah jejak
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_g2b")] == [("confirmed", "picked")]


async def test_gangguan_panjang_hanya_menahan_satu_aksi(aplikasi, monkeypatch):
    """Penyimpanan kejadian macet: aksi pertama menunggu sampai batas, aksi berikutnya tidak ikut menunggu; semua disusulkan."""
    panggil = []

    class Macet:
        async def update_one(self, *a, **k):
            panggil.append(1)
            await asyncio.sleep(5)
    asli = doc_events._koleksi
    monkeypatch.setattr(doc_events, "BATAS_DETIK", 0.05)
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Macet())
    doc_events._TERTUNDA.clear()
    doc_events._JEDA["sampai"] = 0.0
    for i in range(20):
        await doc_events.catat_kejadian("sales_order", {"id": f"so_macet{i}", "updated_at": "1"}, "status", "a", "b")
    assert len(panggil) == 1 and len(doc_events._TERTUNDA) == 20
    monkeypatch.setattr(doc_events, "_koleksi", asli)
    assert await doc_events.susulkan() == 20
    assert await doc_events.catat_kejadian("sales_order", {"id": "so_pulih", "updated_at": "1"}, "status", "a", "b")


# ── Putaran 2: antrean kejadian yang gagal ─────────────────────────────────────────────────────────────────────────
class _Rusak:
    async def update_one(self, *a, **k):
        raise RuntimeError("basis data penuh")

    async def find_one(self, *a, **k):
        return None


async def test_antrean_bertahan_saat_server_mati(aplikasi, monkeypatch):
    await _so("so_mati")
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        await pintu_status.tulis("sales_orders", {"id": "so_mati"}, {"$set": {"status": "picked", "updated_at": "u1"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
        await pintu_status.tulis("sales_orders", {"id": "so_mati"}, {"$set": {"status": "shipped", "updated_at": "u2"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
    assert await _jejak("so_mati") == []
    _nyala_ulang()
    sehat = await doc_events.kesehatan()
    assert [(b["status_dari"], b["status_ke"], b["actor"]["name"]) for b in await _jejak("so_mati")] == [
        ("confirmed", "picked", "Rina"), ("picked", "shipped", "Rina")]
    assert sehat["tertunda"] == 0 and sehat["gagal"] == 2, "gangguan sebelum server mati tetap terlihat"
    assert not doc_events._berkas_antrean().exists(), "sudah tertulis semua: berkasnya selesai dipakai"
    _nyala_ulang()
    assert (await doc_events.kesehatan())["gagal"] == 0


async def test_berkas_rusak_atau_tidak_bisa_ditulis_tidak_mengganggu(aplikasi, monkeypatch, tmp_path):
    berkas = tmp_path / "doc_events.jsonl"
    berkas.write_text('{"_id": "evt_x", "doc_ty\nbukan json\n', encoding="utf-8")
    monkeypatch.setattr(doc_events, "_berkas_antrean", lambda: berkas)
    _nyala_ulang()
    assert (await doc_events.kesehatan())["tertunda"] == 0
    (tmp_path / "ini_berkas").write_text("x", encoding="utf-8")
    monkeypatch.setattr(doc_events, "_berkas_antrean", lambda: tmp_path / "ini_berkas" / "doc_events.jsonl")
    await _so("so_disk")
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        r = await pintu_status.tulis("sales_orders", {"id": "so_disk"}, {"$set": {"status": "picked"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
    assert r.modified_count == 1 and len(doc_events._TERTUNDA) == 1
    assert await doc_events.susulkan() == 1


async def test_yang_dibuang_ikut_terhitung(aplikasi, klien, kepala_admin, monkeypatch):
    monkeypatch.setattr(doc_events, "BATAS_ANTREAN", 3)
    _nyala_ulang()
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        for i in range(5):
            so = await _so(f"so_buang{i}")
            await doc_events.catat_kejadian("sales_order", so, "status", "approved", "confirmed", AKTOR)
    assert len(doc_events._TERTUNDA) == 3
    r = await klien.get("/api/config/health", headers=kepala_admin)
    assert r.status_code == 200, r.text
    k = r.json()["kejadian"]
    assert (k["gagal"], k["dibuang"], k["tertunda"]) == (5, 2, 0), k
    assert len(await _jejak("so_buang0")) == 1 and await _jejak("so_buang4") == []
    _nyala_ulang()
    assert (await doc_events.kesehatan())["dibuang"] == 2, "yang hilang tetap dilaporkan sesudah server menyala lagi"


async def test_susulkan_bersamaan(aplikasi, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        for i in range(4):
            so = await _so(f"so_brg{i}")
            await doc_events.catat_kejadian("sales_order", so, "status", "approved", "confirmed", AKTOR)
    asli = doc_events._tulis

    async def lambat(baris):
        await asyncio.sleep(0.01)
        await asli(baris)
    monkeypatch.setattr(doc_events, "_tulis", lambat)
    assert sum(await asyncio.gather(*(doc_events.susulkan() for _ in range(6)))) == 4
    assert not doc_events._TERTUNDA
    assert [len(await _jejak(f"so_brg{i}")) for i in range(4)] == [1] * 4


async def test_susulkan_yang_dihentikan_tidak_menghilangkan_baris(aplikasi, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        await doc_events.catat_kejadian("sales_order", await _so("so_henti"), "status", "approved", "confirmed", AKTOR)

    async def macet(_baris):
        await asyncio.sleep(30)
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_tulis", macet)
        t = asyncio.create_task(doc_events.susulkan())
        await asyncio.sleep(0.02)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
    assert await doc_events.susulkan() == 1 and len(await _jejak("so_henti")) == 1


# ── Putaran 2: jaring audit tidak mencatat perpindahan yang tidak pernah terjadi ───────────────────────────────────
class _Kursor:
    def __init__(self, kursor, sebelum):
        self._k, self._sebelum = kursor, sebelum

    def sort(self, *a, **k):
        self._k = self._k.sort(*a, **k)
        return self

    def limit(self, n):
        self._k = self._k.limit(n)
        return self

    async def to_list(self, n=None):
        await self._sebelum()
        return await self._k.to_list(n)


class _Selip:
    """Basis data yang menjalankan `aksi` tepat sebelum bacaan ke-`saat`: jaring dan pengguna bekerja bersamaan."""
    def __init__(self, asli, saat, aksi):
        self._asli, self._saat, self._aksi, self.n = asli, saat, aksi, 0

    async def _sebelum(self):
        n, self.n = self.n, self.n + 1
        if n == self._saat:
            await self._aksi()

    def __getitem__(self, nama):
        luar, asli = self, self._asli[nama]

        class Kol:
            def __getattr__(self, x):
                return getattr(asli, x)

            async def find_one(self, *a, **k):
                await luar._sebelum()
                return await asli.find_one(*a, **k)

            def find(self, *a, **k):
                return _Kursor(asli.find(*a, **k), luar._sebelum)
        return Kol()

    def __getattr__(self, nama):
        return self[nama]


@pytest.mark.parametrize("saat", range(4))
async def test_jaring_tidak_mengarang_perpindahan(aplikasi, monkeypatch, saat):
    """Perpindahan sungguhan yang menyelip di antara dua bacaan jaring tidak menghasilkan kejadian palsu atau ganda."""
    so = await _so("so_selip", status="confirmed")
    await doc_events.catat_kejadian("sales_order", so, "status", "approved", "confirmed", AKTOR)
    monkeypatch.setattr(doc_events, "MANTAP_DETIK", 0.01, raising=False)

    async def pindah():
        await pintu_status.tulis("sales_orders", {"id": "so_selip"}, {"$set": {"status": "picked", "updated_at": "u2"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
    with monkeypatch.context() as m:
        m.setattr(doc_events, "db", _Selip(db, saat, pindah))
        await doc_events.selaraskan("sales_orders", "so_selip")
    if (await db.sales_orders.find_one({"id": "so_selip"}))["status"] == "confirmed":
        await pindah()   # jaring selesai sebelum bacaan ke-`saat`
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_selip")] == [
        ("approved", "confirmed"), ("confirmed", "picked")]


async def test_jaring_menunggu_catatan_yang_sedang_ditulis(aplikasi, monkeypatch):
    """Statusnya sudah pindah, catatannya sedang ditulis pintu: pelakunya tetap orang yang memindahkan."""
    so = await _so("so_tulis", status="confirmed")
    await doc_events.catat_kejadian("sales_order", so, "status", "approved", "confirmed", AKTOR)
    asli, ke = doc_events._tulis, []

    async def lambat(baris):   # tulisan pertama = milik pintu
        ke.append(baris)
        if len(ke) == 1:
            await asyncio.sleep(0.1)
        await asli(baris)
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_tulis", lambat)
        m.setattr(doc_events, "MANTAP_DETIK", 0.02, raising=False)   # catatan pintu lebih lama daripada jeda jaring
        t = asyncio.create_task(pintu_status.tulis("sales_orders", {"id": "so_tulis"}, {"$set": {
            "status": "picked", "updated_at": "u2"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN))
        await asyncio.sleep(0.03)
        await doc_events.selaraskan("sales_orders", "so_tulis")
        await t
    b = await _jejak("so_tulis")
    assert [(x["status_dari"], x["status_ke"], x["actor"]["name"]) for x in b] == [
        ("approved", "confirmed", "Rina"), ("confirmed", "picked", "Rina")]


async def test_jaring_tidak_mendahului_antrean(aplikasi, monkeypatch):
    """Catatan yang masih menunggu disusulkan bukan perpindahan yang terlewat."""
    monkeypatch.setattr(doc_events, "MANTAP_DETIK", 0.01, raising=False)
    _nyala_ulang()
    so = await _so("so_antre", status="approved")
    await doc_events.catat_kejadian("sales_order", so, "dibuat", "", "approved", AKTOR)
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        for i, st in enumerate(("confirmed", "picked")):
            await pintu_status.tulis("sales_orders", {"id": "so_antre"}, {"$set": {"status": st, "updated_at": f"u{i}"}}, aktor=AKTOR, tanpa_syarat=UJI_CATATAN)
    await doc_events.selaraskan("sales_orders", "so_antre")
    await doc_events.susulkan()
    assert sorted((b["status_dari"], b["status_ke"]) for b in await _jejak("so_antre")) == [
        ("", "approved"), ("approved", "confirmed"), ("confirmed", "picked")]
