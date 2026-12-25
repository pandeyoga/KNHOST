"""G2-B putaran 6 — baris status hanya bila statusnya benar berpindah; catatan lain di `status_history` tampil sebagai kejadian
dengan namanya sendiri. Satu tulisan yang memindahkan status dan mengganti tanggal mencatat keduanya, PO yang sudah diterima
sebagian tidak bolak-balik status saat diubah, dan surat jalan kirim balik retur masuk riwayat pesanan asalnya."""
from __future__ import annotations

import uuid

import pytest

from db import db as _db
from services import doc_events
from test_GB_G2B_pelaku import LAMA, TAK_TERCATAT, _id, _isi, _kini, _pencatat_sehat, _riwayat, _tenang, sebagai  # noqa: F401 — fixture
from test_latih_s2_amandemen_po import bahan, buat_po, terima_sebagian  # noqa: F401 — `bahan` = fixture
from tests_mem import pembantu_kirim as pk

UJI_CATATAN = "yang diuji pencatatan kejadiannya, bukan syarat statusnya"   # G2-C — pintu status menuntut asal atau alasan

pytestmark = pytest.mark.anyio
T = "2026-10-0{}T0{}:00:00+00:00".format


def _semua(d):
    return [(k["event"], k["status_dari"], k["status_ke"], k["actor_name"]) for k in d["kejadian"]]


async def _pesanan(*riwayat, status="reserved", koleksi="sales_orders", **kw):
    return await _isi(koleksi, id=_id("so"), number=_id("SO"), status=status, created_by="Budi", created_at=LAMA, status_history=[*riwayat], **kw)


async def _tercatat(doc_id, at, event, dari="", ke="", oleh="", note="", jenis="sales_order"):
    i = f"evt_{uuid.uuid4().hex}"
    await _db.doc_events.insert_one({"_id": i, "id": i, "doc_type": jenis, "doc_id": doc_id, "at": at, "event": event, "status_dari": dari,
                                     "status_ke": ke, "actor": {"id": "", "name": oleh}, "note": note, "pic_id": "", "due_at": ""})


VERIFIKASI = {"status": "reserved", "stage": "verified_by_sales_admin", "timestamp": T(2, 1), "user": "Rina",
              "note": "Kelengkapan administratif diverifikasi"}


# ── 1. Baris status hanya bila statusnya berpindah ─────────────────────────────────────────────────────────────────
async def test_verifikasi_admin_sales_bukan_perpindahan_status(aplikasi):
    """Pesanan lama yang riwayatnya hanya berisi verifikasi: statusnya sudah Dipesan sejak dibuat, bukan sejak diperiksa Rina."""
    d = await _riwayat("sales_order", await _pesanan(VERIFIKASI))
    assert _semua(d) == [("dibuat", "", "", "Budi"), ("verified_by_sales_admin", "", "", "Rina")]
    assert d["kejadian"][1]["event_label"] == "Diverifikasi admin sales"
    assert d["terputus"] is False and not any(k["lubang"] for k in d["kejadian"])


async def test_pesanan_lewat_pintu_mencatat_verifikasi_sebagai_kejadian(klien, db, akun, sesi, kepala_admin):
    d = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    so = await pk.pesan(klien, db, d, [(await pk.barang(db, d, "Rayon Verifikasi"), 50)])
    await _tenang("sales_orders", so["id"])
    r = await _riwayat("sales_order", so["id"])
    periksa = [k for k in r["kejadian"] if k["event"] == "verified_by_sales_admin"]
    assert len(periksa) == 1 and periksa[0]["note"] == "Kelengkapan administratif diverifikasi"
    pindah = [k for k in r["kejadian"] if k["event"] in ("dibuat", "status")]
    assert all(a["status_ke"] == b["status_dari"] != b["status_ke"] for a, b in zip(pindah, pindah[1:])), pindah
    assert r["kejadian"][0]["event"] == "dibuat" and r["kejadian"][0]["actor_name"] == d["sales"]["name"]
    assert not r["terputus"] and not any(k["lubang"] for k in r["kejadian"])


async def test_langkah_yang_belum_dikenal_ikut_aturan_yang_sama(aplikasi):
    """Aturannya umum: langkah yang baru lahir nanti pun tidak menjadi baris status, dan tetap punya nama yang terbaca."""
    i = await _pesanan(
        {"status": "draft", "timestamp": LAMA, "user": "Budi"},
        {"status": "reserved", "timestamp": T(1, 2), "user": "Budi"},
        {"status": "reserved", "stage": "label_dicetak", "timestamp": T(2, 1), "user": "Rina"},
        {"status": "fulfillment_decision", "stage": "reorder", "timestamp": T(2, 2), "user": "Rina", "note": "PO supplier"},
        {"status": "reserved", "timestamp": T(2, 3), "user": "Dewi", "note": "Pelanggan minta dikemas ulang"},
        {"status": "approved", "timestamp": T(3, 1), "user": "Dewi"}, status="approved")
    d = await _riwayat("sales_order", i)
    assert _semua(d) == [
        ("dibuat", "", "draft", "Budi"), ("status", "draft", "reserved", "Budi"), ("label_dicetak", "", "", "Rina"),
        ("fulfillment_decision", "", "", "Rina"), ("catatan", "", "", "Dewi"), ("status", "reserved", "approved", "Dewi")]
    assert [k["event_label"] for k in d["kejadian"]][2:5] == ["Label dicetak", "Cara pemenuhan ditetapkan", "Catatan"]
    assert not d["terputus"] and not any(k["lubang"] for k in d["kejadian"])


async def test_status_yang_disebut_langkah_lain_tidak_memberi_pelaku_palsu(aplikasi):
    """Draf → Dipesan tidak tercatat; Rina hanya memeriksa. Perpindahannya tetap dikatakan tidak tercatat."""
    draf = {"status": "draft", "timestamp": LAMA, "user": "Budi"}
    d = await _riwayat("sales_order", await _pesanan(draf, VERIFIKASI))
    assert _semua(d) == [("dibuat", "", "draft", "Budi"), ("verified_by_sales_admin", "", "", "Rina")] and d["terputus"] is True
    # status yang disebut pemeriksaannya tetap dipakai untuk menilai catatan sesudahnya
    i = await _pesanan(VERIFIKASI, status="confirmed")
    await _tercatat(i, T(3, 1), "status", "approved", "confirmed", "Dewi")
    d = await _riwayat("sales_order", i)
    assert [(k["event"], k["lubang"]) for k in d["kejadian"]] == [("dibuat", False), ("verified_by_sales_admin", False), ("status", True)]
    i = await _pesanan(VERIFIKASI)
    await _tercatat(i, T(3, 1), "status", "", "reserved", note=TAK_TERCATAT)
    assert [k["event"] for k in (await _riwayat("sales_order", i))["kejadian"]] == ["dibuat", "verified_by_sales_admin"]


async def test_kejadian_yang_juga_tercatat_tidak_tampil_dua_kali(aplikasi):
    """Persetujuan tingkat 1 ditulis di dokumennya dan di catatan kejadian; catatan lain sesudahnya tetap tampil."""
    i = await _pesanan(
        {"status": "pending_approval", "timestamp": T(1, 1), "user": "Budi"},
        {"status": "pending_approval", "timestamp": T(2, 1), "user": "Dewi", "note": "Disetujui tingkat 1 (Manager) — lanjut ke Direksi"},
        {"status": "pending_approval", "timestamp": T(2, 2), "user": "Dewi", "note": "Alamat diperbaiki"},
        status="pending_approval", koleksi="special_orders")
    d = await _riwayat("special_order", i)
    assert [(k["event"], k["note"][:18]) for k in d["kejadian"] if k["actor_name"] == "Dewi"] == [
        ("catatan", "Disetujui tingkat "), ("catatan", "Alamat diperbaiki")], "tanpa catatan kejadian, riwayat dokumennya tampil"
    await _tercatat(i, "2026-10-02T01:00:01+00:00", "disetujui_tingkat", "pending_approval", "pending_approval", "Dewi", "Tingkat 1", "special_order")
    d = await _riwayat("special_order", i)
    assert [(k["event"], k["note"][:18]) for k in d["kejadian"] if k["actor_name"] == "Dewi"] == [
        ("disetujui_tingkat", "Tingkat 1"), ("catatan", "Alamat diperbaiki")]


async def test_jumlah_tugas_disesuaikan_bukan_perpindahan(aplikasi):
    """Entri pertama riwayat tugas yang menyebut status sebelumnya: statusnya tetap, jadi bukan baris status."""
    from services.outbound_task_state import history_entry
    i = await _isi("wms_tasks", id=_id("wt"), flow_type="outbound", status="created", created_at=LAMA,
                   status_history=[history_entry("created", "Ayu", "override_qty", "pesanan diubah", "created")])
    d = await _riwayat("picking_task", i)
    assert [(k["event_label"], k["status_ke"]) for k in d["kejadian"]] == [("Dibuat", ""), ("Jumlah disesuaikan", "")] and not d["terputus"]


# ── 2. Status dan tanggal berubah pada satu tulisan ────────────────────────────────────────────────────────────────
async def _ubah_po(klien, bahan, po, **isi):  # noqa: F811
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=bahan["h_buat"], json=isi)
    assert r.status_code == 200, r.text
    await _tenang("purchase_orders", po["id"])
    return r.json()


async def _baru(po, sejak):
    """Baris riwayat PO sesudah `sejak` baris pertama."""
    k = (await _riwayat("purchase_order", po["id"]))["kejadian"]
    assert not [x for x in k if x["note"] == TAK_TERCATAT or x["lubang"]], k
    return [(x["event"], x["status_dari"], x["status_ke"]) for x in k[sejak:]], k[sejak:]


def _baris_po(bahan, qty):  # noqa: F811
    return [{"product_id": bahan["pid"], "quantity": qty, "unit": "yard", "price": 10_000}]


async def _po_diterima_sebagian(klien, db, bahan, h):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"expected_delivery_date": "2027-03-01"}})
    await _tenang("purchase_orders", po["id"])
    await terima_sebagian(klien, h, db, bahan, po, 600)
    await _tenang("purchase_orders", po["id"])
    assert (await db.purchase_orders.find_one({"id": po["id"]}))["status"] == "partial"
    return po, len((await _riwayat("purchase_order", po["id"]))["kejadian"])


async def test_po_diubah_sampai_perlu_disetujui_lagi_mencatat_status_dan_tanggal(klien, db, bahan, kepala_admin):  # noqa: F811
    po, n = await _po_diterima_sebagian(klien, db, bahan, kepala_admin)
    d = await _ubah_po(klien, bahan, po, reason="Pabrik minta mundur", items=_baris_po(bahan, 600), expected_delivery_date="2027-05-05")
    assert d["status"] == "waiting_approval"
    rantai, k = await _baru(po, n)
    assert rantai == [("status", "partial", "waiting_approval"), ("tenggat", "waiting_approval", "waiting_approval")]
    assert "1 Mar 2027 menjadi 5 Mei 2027" in k[1]["note"] and "Pabrik minta mundur" in k[1]["note"]
    assert {x["actor_name"] for x in k} == {bahan["pembuat"]["name"]}
    # disetujui: barangnya sudah ada, jadi tidak kembali "Menunggu barang" dulu
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 200 and r.json()["status"] == "completed", r.text
    await _tenang("purchase_orders", po["id"])
    assert "pending" not in [x[2] for x in (await _baru(po, n))[0]]


async def test_po_diterima_sebagian_diubah_tanpa_berpindah_status(klien, db, bahan, kepala_admin):  # noqa: F811
    po, n = await _po_diterima_sebagian(klien, db, bahan, kepala_admin)
    jejak = len((await db.purchase_orders.find_one({"id": po["id"]}))["timeline"])
    await _ubah_po(klien, bahan, po, reason="Tanggal sama, catatan dilengkapi", expected_delivery_date="2027-03-01", notes="Kirim pagi")
    assert (await _baru(po, n))[0] == []
    d = await _ubah_po(klien, bahan, po, reason="Pabrik minta mundur", expected_delivery_date="2027-05-05")
    assert d["status"] == "partial" and (await _baru(po, n))[0] == [("tenggat", "partial", "partial")]
    jejak_baru = (await db.purchase_orders.find_one({"id": po["id"]}))["timeline"][jejak:]
    assert len(jejak_baru) == 2, "dua perubahan = dua baris di jejak PO, tanpa 'Barang diterima sebagian' yang tidak terjadi"
    sisa = [t async for t in db.wms_tasks.find({"po_id": po["id"], "status": "waiting_goods"}, {"_id": 0, "expected_qty": 1})]
    assert [t["expected_qty"] for t in sisa] == [400]


async def test_po_menunggu_persetujuan_yang_diubah_kembali_ke_diterima_sebagian(klien, db, bahan, kepala_admin):  # noqa: F811
    """Perubahannya dibatalkan, jadi tidak perlu persetujuan: langsung kembali "Diterima sebagian", tidak lewat "Menunggu barang"."""
    po, n = await _po_diterima_sebagian(klien, db, bahan, kepala_admin)
    d = await _ubah_po(klien, bahan, po, reason="Sisanya ditutup", items=_baris_po(bahan, 600))
    assert d["status"] == "waiting_approval"
    d = await _ubah_po(klien, bahan, po, reason="Batal menutup sisanya", items=_baris_po(bahan, 1000))   # G1-H — seperti yang berlaku
    assert d["status"] == "partial"
    assert (await _baru(po, n))[0] == [("status", "partial", "waiting_approval"), ("status", "waiting_approval", "partial")]


async def test_biaya_pesanan_khusus_tetap_disamakan_saat_po_diubah(klien, db, bahan, kepala_admin, monkeypatch):  # noqa: F811
    """Dulu ikut terpanggil karena statusnya bolak-balik; sekarang statusnya diam, biayanya tetap mengikuti harga PO."""
    from services import special_order_beli
    po, _n = await _po_diterima_sebagian(klien, db, bahan, kepala_admin)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"special_order_id": "sord_uji_p6"}})
    dipanggil = []

    async def samakan(od_id, _actor):
        dipanggil.append(od_id)
    monkeypatch.setattr(special_order_beli, "samakan_biaya", samakan)
    await _ubah_po(klien, bahan, po, reason="Catatan dilengkapi", notes="Kirim pagi")
    assert dipanggil == ["sord_uji_p6"]


async def test_status_pindah_tanpa_ganti_tanggal_tetap_satu_baris(aplikasi, sebagai):  # noqa: F811
    from services import pintu_status
    sebagai("Dewi")
    i = await _isi("purchase_orders", id=_id("po"), po_number="PO-6", status="pending", created_at=_kini(-9), created_by="Budi",
                   created_by_id="user_budi", expected_delivery_date="2027-03-01")
    await doc_events.catat_dibuat("purchase_orders", await _db.purchase_orders.find_one({"id": i}, {"_id": 0}), "Budi")
    await pintu_status.tulis("purchase_orders", {"id": i}, {"$set": {"status": "receiving", "updated_at": _kini()}}, tanpa_syarat=UJI_CATATAN)
    await pintu_status.tulis("purchase_orders", {"id": i}, {"$set": {
        "status": "partial", "expected_delivery_date": "2027-04-01", "updated_at": _kini(1)}}, catatan="Sisa menyusul", tanpa_syarat=UJI_CATATAN)
    assert [(k["event"], k["status_ke"], k["note"]) for k in (await _riwayat("purchase_order", i))["kejadian"][1:]] == [
        ("status", "receiving", ""), ("status", "partial", "Sisa menyusul"), ("tenggat", "partial", "1 Mar 2027 menjadi 1 Apr 2027. Sisa menyusul")]


# ── 3. Surat jalan kirim balik dari retur ──────────────────────────────────────────────────────────────────────────
async def _asal():
    return await _isi("sales_orders", id=_id("so"), number=_id("SO"), status="shipped", created_by="Budi", created_at=LAMA)


async def _sj_di_pesanan(oid):
    d = await _riwayat("sales_order", oid)
    assert not any(k["lubang"] for k in d["kejadian"])
    return [(k["note"], k["actor_name"]) for k in d["kejadian"] if k["event"] == "sj_terbit"]


async def test_sj_kirim_balik_roll_retur_masuk_riwayat_pesanan_asal(klien, db, kepala_admin):
    from test_PK33_atomisitas import _retur_kirim_balik
    oid = await _asal()
    rid, rolls = await _retur_kirim_balik(db)
    await db.sales_returns.update_one({"id": rid}, {"$set": {"order_id": oid}})
    ret = await db.sales_returns.find_one({"id": rid})
    url = f"/api/sales-returns/{rid}/roll-settlement/back-shipment"
    r = await klien.post(url, headers=kepala_admin, json={"roll_ids": rolls})
    assert r.status_code == 200, r.text
    assert (await klien.post(url, headers=kepala_admin, json={"roll_ids": rolls})).status_code in (400, 409)
    [(isi, siapa)] = await _sj_di_pesanan(oid)
    assert isi.startswith(f"{r.json()['shipment_no']}: ") and ret["number"] in isi and "10 yard" in isi and siapa == r.json()["created_by"], isi


async def test_sj_potongan_baik_retur_masuk_riwayat_pesanan_asal(klien, db, kepala_admin):
    from test_RQC8_nasib_barang_b import _seed
    oid = await _asal()
    rid, roll = await _seed(db, {"defect_from": 45, "defect_to": 60, "treatment": "bs"})
    await db.sales_returns.update_one({"id": rid}, {"$set": {"order_id": oid}})
    url = f"/api/sales-returns/{rid}/cutloss/{roll['ctl']}"
    assert (await klien.post(f"{url}/split", headers=kepala_admin)).status_code == 200
    r = await klien.post(f"{url}/return-shipment", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [(isi, _siapa)] = await _sj_di_pesanan(oid)
    assert isi.startswith(f"{r.json()['shipment_no']}: ") and "105 yard" in isi, isi
