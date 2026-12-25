"""G2-B putaran 3 — riwayat menyebut orang yang benar. Yang tidak diketahui dikatakan tidak diketahui: tidak ditebak dari
orang yang kebetulan menyentuh dokumen berikutnya."""
import datetime
import json
import uuid

import pytest

from db import db
from services import doc_events, pintu_status
from test_latih_s2_amandemen_po import bahan, buat_po, terima_sebagian  # noqa: F401 — `bahan` = fixture

UJI_CATATAN = "yang diuji pencatatan kejadiannya, bukan syarat statusnya"   # G2-C — pintu status menuntut asal atau alasan

pytestmark = pytest.mark.anyio
KSC, LAMA = "ent_ksc", "2026-10-01T01:00:00+00:00"
TAK_TERCATAT = "tidak tercatat siapa"


@pytest.fixture(autouse=True)
def _pencatat_sehat(monkeypatch, tmp_path):
    monkeypatch.setattr(doc_events, "_berkas_antrean", lambda: tmp_path / "antrean" / "doc_events.jsonl")
    monkeypatch.setattr(doc_events, "MANTAP_DETIK", 0.01)
    doc_events._TERTUNDA.clear()
    doc_events._JEDA["sampai"] = 0.0
    doc_events._CATATAN.update(gagal=0, dibuang=0, terakhir="", sebab="")
    doc_events._BERKAS.update(dimuat=False, berisi=False)


@pytest.fixture
def sebagai():
    """Jalankan sebagai pengguna tertentu, seperti di tengah permintaannya."""
    from request_context import reset, set_actor

    def pakai(nama, i=""):
        set_actor({"id": i or f"user_{nama.lower()}", "name": nama, "email": f"{nama.lower()}@uji.id"})
    yield pakai
    reset()


def _id(awalan):
    return f"{awalan}_{uuid.uuid4().hex[:8]}"


def _kini(geser=0):
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=geser)).isoformat()


async def _isi(koleksi, **doc):
    await db[koleksi].insert_one({"entity_id": KSC, "updated_at": _kini(), **doc})
    return doc["id"]


async def _riwayat(jenis, doc_id):
    from doc_status_registry import JENIS
    return await doc_events.linimasa(jenis, await db[JENIS[jenis]["koleksi"]].find_one({"id": doc_id}, {"_id": 0}))


def _baris(d):
    return [(k["status_dari"], k["status_ke"], k["actor_name"]) for k in d["kejadian"] if k["event"] == "status"]


async def _tenang(koleksi, doc_id):
    """Yang dikerjakan jaring di latar sesudah audit, tanpa menunggu waktunya."""
    await doc_events.selaraskan(koleksi, doc_id)


# ── 1. Alur harian: yang tercatat orang yang benar-benar melakukannya ──────────────────────────────────────────────
async def test_po_diterima_budi_tidak_ditulis_atas_nama_dewi(klien, db, bahan, akun, sesi):  # noqa: F811
    budi, dewi, penyetuju = await akun("warehouse"), await akun("manager"), await akun("admin")
    po = await buat_po(db, bahan, qty=100)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "status": "waiting_approval", "created_at": LAMA, "updated_at": LAMA, "line_codes": ["woven"], "lines": ["woven"]}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=await sesi(penyetuju), json={})
    assert r.status_code == 200, r.text
    await terima_sebagian(klien, await sesi(budi), db, bahan, po, 100)
    assert (await db.purchase_orders.find_one({"id": po["id"]}))["status"] == "completed"
    r = await klien.patch(f"/api/purchase-orders/{po['id']}/stage", headers=await sesi(dewi),
                          json={"stage_code": "yarn", "status": "done"})
    await _tenang("purchase_orders", po["id"])
    d = await _riwayat("purchase_order", po["id"])
    assert _baris(d) == [("waiting_approval", "pending", penyetuju["name"]), ("pending", "receiving", budi["name"]),
                         ("receiving", "completed", budi["name"])]
    assert d["terputus"] is False and not any(k["lubang"] for k in d["kejadian"])
    assert d["kejadian"][0]["event"] == "dibuat" and d["kejadian"][0]["actor_name"] == bahan["pembuat"]["name"]


async def test_po_ditolak_ditutup_dan_dibatalkan_tercatat(klien, db, bahan, kepala_admin):  # noqa: F811
    for aksi, dari, ke in (("reject", "waiting_approval", "rejected"), ("close", "pending", "closed_short"),
                           ("cancel", "pending", "cancelled")):
        po = await buat_po(db, bahan)
        tid = await _isi("wms_tasks", id=_id("wt"), flow_type="inbound", status="waiting_goods", po_id=po["id"], created_at=LAMA)
        await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": dari, "created_at": LAMA}})
        r = await klien.post(f"/api/purchase-orders/{po['id']}/{aksi}", headers=kepala_admin, json={"reason": "salah pesan warna"})
        assert r.status_code == 200, (aksi, r.text)
        d = await _riwayat("purchase_order", po["id"])
        assert [x[:2] for x in _baris(d)] == [(dari, ke)] and _baris(d)[0][2], aksi
        if aksi != "reject":
            t = await _riwayat("grn", tid)
            assert _baris(t)[-1][1] == "cancelled" and _baris(t)[-1][2] and not t["terputus"], aksi


async def test_rfq_dimenangkan_permintaan_beli_menyebut_pemutusnya(db, bahan, sebagai):  # noqa: F811
    from services import rfq_service as rfq
    baris = {"line_id": "l1", "product_id": bahan["pid"], "sku": "S2", "product_name": "Grey uji S2", "quantity": 100, "unit": "yard"}
    pr = await _isi("purchase_requisitions", id=_id("pr"), number="PR-1", status="approved", created_at=LAMA, created_by="Rina",
                    warehouse_id=bahan["wid"], items=[{**baris, "id": "l1", "description": "Grey", "fulfillment_mode": "purchase"}])
    dok = {"id": _id("rfq"), "rfq_number": "RFQ-1", "entity_id": KSC, "status": "open", "warehouse_id": bahan["wid"], "pr_id": pr,
           "needed_by_date": "2027-01-20", "timeline": [], "items": [baris], "suppliers": [
               {"supplier_id": bahan["sid"], "supplier_name": "Pemasok Uji S2", "quote_status": "quoted",
                "lines": [{"line_id": "l1", "price": 9100}]}], "created_at": LAMA}
    await db.rfqs.insert_one(dict(dok))
    sebagai("Sinta")
    await rfq.award_rfq(dok, "full", bahan["sid"], [], {"name": "Sinta", "id": "user_sinta"})
    sebagai("Dewi")
    await _tenang("purchase_requisitions", pr)
    assert (await db.purchase_requisitions.find_one({"id": pr}))["status"] == "converted"
    assert _baris(await _riwayat("purchase_requisition", pr)) == [("approved", "converted", "Sinta")]


async def test_rilis_tugas_terjadwal_bukan_oleh_yang_membuka_daftar(klien, sesi, akun, db):
    tid = await _isi("wms_tasks", id=_id("wt"), flow_type="outbound", status="scheduled", hold_until="2026-01-02", created_at=LAMA)
    r = await klien.get("/api/outbound/tasks", headers=await sesi(await akun("warehouse")))
    assert r.status_code == 200, r.text
    d = await _riwayat("picking_task", tid)
    assert _baris(d) == [("scheduled", "created", "Sistem")] and d["kejadian"][-1]["note"] == "Tanggal ambilnya tiba"


async def test_ganti_seluruh_dokumen_ikut_mencatat(aplikasi, sebagai):
    """SPK makloon disimpan utuh: statusnya yang ikut berganti tercatat, yang tetap tidak."""
    sebagai("Rina")
    i = await _isi("makloon_orders", id=_id("mko"), mko_number="MKO-1", status="partially_received", created_at=LAMA)
    dok = await db.makloon_orders.find_one({"id": i}, {"_id": 0})
    assert (await pintu_status.ganti("makloon_orders", {"id": i}, {**dok, "a": 1}, tanpa_syarat=UJI_CATATAN)).modified_count == 1
    assert (await pintu_status.ganti("makloon_orders", {"id": i}, {**dok, "status": "completed"}, tanpa_syarat=UJI_CATATAN)).modified_count == 1
    assert (await pintu_status.ganti("makloon_orders", {"id": "tidak_ada"}, {**dok}, tanpa_syarat=UJI_CATATAN)).matched_count == 0
    assert _baris(await _riwayat("makloon_order", i)) == [("partially_received", "completed", "Rina")]
    assert "a" not in await db.makloon_orders.find_one({"id": i}), "isinya diganti utuh, bukan ditambal"


async def test_pekerjaan_terhenti_yang_diteruskan_tetap_atas_nama_pemulainya(aplikasi, sebagai, monkeypatch):
    """Server mati saat Budi menerima barang; Dewi menekan Lanjutkan. Yang memindahkan statusnya tetap Budi."""
    from services import atomic_claim, niat

    async def pelanjut(doc, actor):
        await pintu_status.tulis("wms_tasks", {"id": doc["id"]}, {"$set": {"status": "completed", "updated_at": _kini()},
                                                                  "$unset": {"saga_lock": ""}}, tanpa_syarat=UJI_CATATAN)
    monkeypatch.setitem(niat.PELANJUT_KUNCI, "uji_g2b", "uji:uji")
    monkeypatch.setattr(niat, "_fungsi", lambda alamat: pelanjut)
    for isi, nama in (({"pelaku": {"id": "user_budi", "name": "Budi"}}, "Budi"), ({}, "Eko")):
        i = await _isi("wms_tasks", id=_id("wt"), flow_type="inbound", status="receiving", created_at=LAMA,
                       saga_lock=atomic_claim.kunci_baru("uji_g2b", "Eko", isi))
        sebagai("Dewi")
        await niat.lanjutkan_kunci("wms_tasks", i, {"id": "user_dewi", "name": "Dewi"})
        assert _baris(await _riwayat("grn", i)) == [("receiving", "completed", nama)]
        await pintu_status.tulis("wms_tasks", {"id": i}, {"$set": {"status": "cancelled", "updated_at": _kini(1)}}, tanpa_syarat=UJI_CATATAN)
        assert _baris(await _riwayat("grn", i))[-1] == ("completed", "cancelled", "Dewi"), "sesudahnya kembali ke pelaku permintaan"


# ── 2. Jaring: nama hanya bila ada bukti ───────────────────────────────────────────────────────────────────────────
async def _po_tercatat(status="pending", **isi):
    i = _id("po")
    await _isi("purchase_orders", id=i, po_number=i, status=status, created_at=LAMA, created_by="Rina", **isi)
    await doc_events.catat_kejadian("purchase_order", await db.purchase_orders.find_one({"id": i}, {"_id": 0}), "status",
                                    "waiting_approval", status, "Rina")
    return i


async def test_penyentuh_berikutnya_tidak_disebut_memindahkan(aplikasi, sebagai):
    i = await _po_tercatat()
    await db.purchase_orders.update_one({"id": i}, {"$set": {"status": "completed", "updated_at": _kini()}})
    sebagai("Dewi")
    await _tenang("purchase_orders", i)
    d = await _riwayat("purchase_order", i)
    akhir = d["kejadian"][-1]
    assert (akhir["status_ke"], akhir["actor_name"], akhir["note"], akhir["lubang"]) == ("completed", "", TAK_TERCATAT, True)
    assert "Dewi" not in json.dumps(d)
    await pintu_status.tulis("purchase_orders", {"id": i}, {"$set": {"status": "closed", "updated_at": _kini()}}, tanpa_syarat=UJI_CATATAN)
    d = await _riwayat("purchase_order", i)
    assert [(k["status_ke"], k["lubang"]) for k in d["kejadian"]][-2:] == [("completed", True), ("closed", False)], \
        "tandanya bertahan sesudah perpindahan berikutnya"


async def test_audit_yang_tidak_menyebut_perpindahan_bukan_bukti(aplikasi, sebagai):
    """Audit tahap papan PO juga berisi "status", tetapi itu status tahapnya."""
    from dependencies import audit
    i = await _po_tercatat("receiving")
    await db.purchase_orders.update_one({"id": i}, {"$set": {"status": "pending", "updated_at": _kini()}})
    sebagai("Dewi")
    await audit("Dewi", "po_stage_updated", "purchase_order", i, {"stage": "yarn", "status": "pending"})
    await doc_events.selaraskan("purchase_orders", i, {"after": {"stage": "yarn", "status": "pending"}, "actor": "Dewi"})
    assert _baris(await _riwayat("purchase_order", i))[-1] == ("", "pending", "")


async def test_audit_yang_menyebut_perpindahannya_dipakai(aplikasi, sebagai):
    import asyncio
    from dependencies import audit
    i = await _po_tercatat()
    await db.purchase_orders.update_one({"id": i}, {"$set": {"status": "completed", "updated_at": _kini()}})
    sebagai("Sinta")
    await audit("Sinta", "po_selesai", "purchase_order", i, {"status": "completed"}, before={"status": "pending"})
    for _ in range(40):
        await asyncio.sleep(0.05)
        if len(_baris(await _riwayat("purchase_order", i))) > 1:
            break
    d = await _riwayat("purchase_order", i)
    assert _baris(d)[-1] == ("pending", "completed", "Sinta") and not any(k["lubang"] for k in d["kejadian"])


async def test_riwayat_dokumen_menyebut_pelaku_dan_waktunya(aplikasi, sebagai):
    """Dua perpindahan yang hanya ada di `status_history`: keduanya dicatat, dengan nama dan waktu dari sana."""
    i = await _isi("sales_returns", id=_id("sret"), number="RJ-1", status="approved", created_at=LAMA, created_by="Rina")
    await doc_events.catat_kejadian("sales_return", {"id": i, "updated_at": "1"}, "status", "draft", "pending_approval", "Rina")
    jam = [_kini(1), _kini(2)]
    await db.sales_returns.update_one({"id": i}, {"$set": {"status": "inspected", "updated_at": _kini(), "status_history": [
        {"status": "pending_approval", "timestamp": _kini(-5), "user": "Rina"},
        {"status": "approved", "timestamp": jam[0], "user": "Sinta", "note": "Boleh"},
        {"status": "inspected", "timestamp": jam[1], "user": "Eko"}, {"status": "inspected", "timestamp": _kini(3), "user": "Dewi"}]}})
    sebagai("Dewi")
    await _tenang("sales_returns", i)
    baris = await db.doc_events.find({"doc_id": i}, {"_id": 0}).sort("at", 1).to_list(9)
    assert [(b["status_dari"], b["status_ke"], b["actor"]["name"], b["note"]) for b in baris][1:] == [
        ("pending_approval", "approved", "Sinta", "Boleh"), ("approved", "inspected", "Eko", "")]
    assert [b["at"] for b in baris][1:] == jam
    assert not any(k["lubang"] for k in (await _riwayat("sales_return", i))["kejadian"])


async def test_riwayat_dokumen_yang_lebih_tua_bukan_bukti(aplikasi, sebagai):
    i = await _po_tercatat("partial", status_history=[{"status": "completed", "timestamp": LAMA, "user": "Eko"}])
    await db.purchase_orders.update_one({"id": i}, {"$set": {"status": "completed", "updated_at": _kini()}})
    sebagai("Dewi")
    await _tenang("purchase_orders", i)
    assert _baris(await _riwayat("purchase_order", i))[-1] == ("", "completed", "")


async def test_tenggat_dan_pemegang_yang_berubah_diam_diam(aplikasi, sebagai):
    i = await _po_tercatat(expected_delivery_date="2026-12-30")
    await db.purchase_orders.update_one({"id": i}, {"$set": {"expected_delivery_date": "2027-01-09", "updated_at": _kini()}})
    sebagai("Dewi")
    await doc_events.selaraskan("purchase_orders", i, {"after": {"stage": "yarn"}, "actor": "Dewi"})
    akhir = (await _riwayat("purchase_order", i))["kejadian"][-1]
    assert (akhir["event"], akhir["actor_name"], akhir["note"], akhir["lubang"]) == ("tenggat", "", TAK_TERCATAT, False)
    await db.purchase_orders.update_one({"id": i}, {"$set": {"expected_delivery_date": "2027-01-10", "updated_at": _kini()}})
    await doc_events.selaraskan("purchase_orders", i, {"after": {"expected_delivery_date": "2027-01-10"}, "actor": "Dewi"})
    akhir = (await _riwayat("purchase_order", i))["kejadian"][-1]
    assert (akhir["event"], akhir["actor_name"], akhir["note"]) == ("tenggat", "Dewi", "")


# ── 3. Dibuat oleh pembuatnya, bukan oleh pemutusnya ───────────────────────────────────────────────────────────────
async def test_dibuat_menyebut_pembuat_dan_status_awalnya(aplikasi, sebagai):
    i = await _isi("purchase_orders", id=_id("po"), po_number="PO-D", status="approved", created_at=_kini(-40), created_by="Rina",
                   created_by_id="user_rina")
    sebagai("Dewi")
    await _tenang("purchase_orders", i)
    d = await _riwayat("purchase_order", i)
    assert [(k["event"], k["status_ke"], k["actor_name"], k["note"]) for k in d["kejadian"]] == [
        ("dibuat", "", "Rina", ""), ("status", "approved", "", TAK_TERCATAT)]
    assert "pic_id" not in await db.purchase_orders.find_one({"id": i}), "penyentuhnya bukan pemegangnya"
    sebagai("Rina")
    j = await _isi("purchase_orders", id=_id("po"), po_number="PO-E", status="draft", created_at=_kini(), created_by="Rina")
    await _tenang("purchase_orders", j)
    assert [(k["event"], k["status_ke"], k["actor_name"]) for k in (await _riwayat("purchase_order", j))["kejadian"]] == [
        ("dibuat", "draft", "Rina")]


async def test_riwayat_lama_yang_dimulai_dari_keputusan(aplikasi):
    """Retur beli dibuat Budi, disetujui Dewi 20 detik kemudian; riwayatnya baru mulai dari keputusan itu."""
    dibuat, putus = "2026-12-01T01:00:00+00:00", "2026-12-01T01:00:20+00:00"
    i = await _isi("purchase_returns", id=_id("pret"), number="RB-1", status="approved", created_by="Budi", created_at=dibuat,
                   status_history=[{"status": "approved", "timestamp": putus, "user": "Dewi", "action": "approve"}])
    d = await _riwayat("purchase_return", i)
    assert [(k["event"], k["status_ke"], k["actor_name"], k["lubang"]) for k in d["kejadian"]] == [
        ("dibuat", "", "Budi", False), ("status", "approved", "Dewi", False)]
    j = await _isi("inspections", id=_id("ins"), number="QC-1", status="draft", created_by="Gilang", created_at=dibuat,
                   status_history=[{"status": "draft", "timestamp": dibuat, "user": "Gilang", "action": "create"}])
    assert [(k["event"], k["status_ke"]) for k in (await _riwayat("inspection", j))["kejadian"]] == [("dibuat", "draft")]


async def test_baris_keputusan_pesanan_bukan_perpindahan_status(aplikasi):
    """`status_history` pesanan juga memuat pemeriksaan kelengkapan dan keputusan pemenuhan: bukan status pesanannya."""
    i = await _isi("sales_orders", id=_id("so"), number="SO-K", status="reserved", created_by="Rina", created_at=LAMA, status_history=[
        {"status": "reserved", "stage": "verified_by_sales_admin", "timestamp": "2026-10-01T01:00:02+00:00", "user": "Yuni"},
        {"status": "fulfillment_decision", "stage": "reorder", "timestamp": "2026-10-01T02:00:00+00:00", "user": "Yuni"}])
    d = await _riwayat("sales_order", i)
    assert [(k["event"], k["status_ke"], k["actor_name"]) for k in d["kejadian"]] == [
        ("dibuat", "", "Rina"), ("verified_by_sales_admin", "", "Yuni"), ("fulfillment_decision", "", "Yuni")]
    assert d["terputus"] is False and not any(k["lubang"] for k in d["kejadian"])


async def test_po_lama_tanpa_riwayat_disetujui_hari_ini(klien, db, bahan, akun, sesi):  # noqa: F811
    manajer = await akun("admin")
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "waiting_approval", "created_at": LAMA}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=await sesi(manajer), json={})
    assert r.status_code == 200, r.text
    await _tenang("purchase_orders", po["id"])
    d = await _riwayat("purchase_order", po["id"])
    assert [(k["event"], k["status_dari"], k["status_ke"], k["actor_name"], k["lubang"]) for k in d["kejadian"]] == [
        ("dibuat", "", "", bahan["pembuat"]["name"], False), ("status", "waiting_approval", "pending", manajer["name"], False)]
    assert d["terputus"] is False


# ── 4. Antrean di disk: isi aneh tidak pernah menggagalkan aksi utama ───────────────────────────────────────────────
class _Rusak:
    def __getattr__(self, _):
        raise RuntimeError("basis data tidak menjawab")


@pytest.mark.parametrize("isi", [
    b'{"dibuang": "banyak", "at": 7}\n', b'{"_id": ["x"], "doc_type": "sales_order"}\n', b'{"_id": "e1", "doc_type": ["a"]}\n',
    b'{"_id": "e2", "doc_type": "sales_order", "doc_id": {"a": 1}, "at": 5}\n', b'[1, 2]\n"x"\nnull\n', b"\xff\xfe\x00\x80\n",
    b'{"_id": "e3", "doc_type": "sales_order", "doc_no": "\\ud800"}\n', b'{"dibuang": NaN}\n', b'{"dibuang": Infinity, "at": null}\n',
    b"[" * 100_000 + b"\n"], ids=["hitungan_kata", "id_daftar", "jenis_daftar", "dokumen_objek", "bukan_objek", "bukan_utf8", "huruf_rusak",
                                 "bukan_angka", "tak_hingga", "bersarang_dalam"])
async def test_isi_berkas_yang_aneh_tidak_menggagalkan_aksi(aplikasi, monkeypatch, isi):
    berkas = doc_events._berkas_antrean()
    berkas.parent.mkdir(parents=True, exist_ok=True)
    berkas.write_bytes(isi)
    i = await _po_tercatat()
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        r = await pintu_status.tulis("purchase_orders", {"id": i}, {"$set": {"status": "completed", "updated_at": _kini()}}, aktor="Rina", tanpa_syarat=UJI_CATATAN)
    assert r.modified_count == 1
    await doc_events.kesehatan()
    assert _baris(await _riwayat("purchase_order", i))[-1] == ("pending", "completed", "Rina"), "baris yang sehat tetap disusulkan"
    assert not doc_events._TERTUNDA


async def test_huruf_rusak_di_dokumen_tidak_menggagalkan_dan_tidak_menyumbat(aplikasi, monkeypatch):
    """Satu baris yang tidak akan pernah bisa ditulis tidak menahan baris di belakangnya; hilangnya terhitung."""
    with monkeypatch.context() as m:
        m.setattr(doc_events, "_koleksi", lambda: _Rusak())
        for i, no in (("so_rusak", "SO-\ud800"), ("so_sehat", "SO-1")):
            assert await doc_events.catat_kejadian("sales_order", {"id": i, "number": no, "updated_at": "1"}, "status", "a", "b") is None
    asli = doc_events._tulis

    async def tulis(baris):   # MongoDB menolak huruf rusak saat menyandikannya
        json.dumps(baris, ensure_ascii=False, default=str).encode("utf-8")
        await asli(baris)
    monkeypatch.setattr(doc_events, "_tulis", tulis)
    k = await doc_events.kesehatan()
    assert (k["tertunda"], k["dibuang"]) == (0, 1), k
    assert await db.doc_events.count_documents({"doc_id": "so_sehat"}) == 1
