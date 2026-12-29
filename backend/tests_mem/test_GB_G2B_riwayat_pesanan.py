"""G2-B putaran 5 — riwayat pesanan: kejadian yang tidak memindahkan status tidak melahirkan baris palsu, perpanjangan tidak
tertulis dua kali, tanggal kirim PO menyebut pengubahnya, dan kejadian kiriman (G4-A) masuk sekali dengan kalimat biasa."""
from __future__ import annotations

import pytest

from db import db as _db
from services import doc_events
from test_GB_G2B_pelaku import (KSC, LAMA, TAK_TERCATAT, _id, _isi, _kini, _pencatat_sehat, _riwayat,  # noqa: F401 — fixture
                                _tenang, sebagai)
from test_latih_s2_amandemen_po import bahan, buat_po  # noqa: F401 — `bahan` = fixture
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import ambil_semua, armada, barang, hari, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("riwayat"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _catatan(doc_id, at, event, dari="", ke="", oleh="", note="", jenis="sales_order", due=""):
    i = f"evt_{doc_id}_{at}_{event}"
    await _db.doc_events.insert_one({"_id": i, "id": i, "doc_type": jenis, "doc_id": doc_id, "at": at, "event": event, "status_dari": dari,
                                     "status_ke": ke, "actor": {"id": "", "name": oleh}, "note": note, "pic_id": "", "due_at": due})


def _isinya(d):
    return [(k["event"], k["status_ke"], k["actor_name"]) for k in d["kejadian"]]


# ── 1. Kejadian tanpa perpindahan status tidak pernah dibandingkan ─────────────────────────────────────────────────
async def test_kejadian_tanpa_status_tidak_melahirkan_baris_palsu(aplikasi, sebagai):
    from services import keep_pending
    i = await _isi("sales_orders", id=_id("so"), number="SO-1", status="draft", created_by="Rina", created_at=_kini(-5),
                   delivery_date="2027-01-05", reservation_expires_at=_kini(-60))
    await _tenang("sales_orders", i)
    from services import pintu_status
    await pintu_status.tulis("sales_orders", {"id": i, "status": "draft"}, {"$set": {"status": "reserved", "updated_at": _kini()}}, aktor="Dewi")
    so = await _db.sales_orders.find_one({"id": i}, {"_id": 0})
    for n in range(12):     # lebih banyak dari yang dibaca sekali jalan
        await doc_events.catat_kejadian("sales_order", {**so, "updated_at": f"v{n}"}, "Pasokan berkurang", aktor="Sistem", catatan=f"ke-{n}")
    await keep_pending.perpanjang(so, {"id": "user_yuni", "name": "Yuni"})
    assert await doc_events.selaraskan("sales_orders", i, {"after": {"notes": "x"}, "actor": "Eko"}) is None
    d = await _riwayat("sales_order", i)
    assert _isinya(d) == [("dibuat", "draft", "Rina"), ("status", "reserved", "Dewi"), *[("Pasokan berkurang", "", "Sistem")] * 12,
                          ("tenggat", "", "Yuni")]
    assert not any(k["lubang"] for k in d["kejadian"]) and not d["terputus"]
    # perpindahan yang memang tidak tercatat tetap ketahuan walau sesudah kejadian tanpa status
    await _db.sales_orders.update_one({"id": i}, {"$set": {"status": "approved", "updated_at": _kini()}})
    await _tenang("sales_orders", i)
    akhir = (await _riwayat("sales_order", i))["kejadian"][-1]
    assert (akhir["status_ke"], akhir["note"], akhir["lubang"]) == ("approved", TAK_TERCATAT, True)


async def test_baris_palsu_yang_telanjur_tersimpan_tidak_tampil(aplikasi):
    i = await _isi("sales_orders", id=_id("so"), number="SO-2", status="confirmed", created_by="Rina", created_at=LAMA)
    await _catatan(i, "2026-10-01T01:00:00+00:00", "dibuat", "", "draft", "Rina")
    await _catatan(i, "2026-10-02T01:00:00+00:00", "status", "draft", "approved", "Dewi")
    await _catatan(i, "2026-10-03T01:00:00+00:00", "Pasokan berkurang", oleh="Sistem", note="50 meter")
    await _catatan(i, "2026-10-04T01:00:00+00:00", "status", "", "approved", note=TAK_TERCATAT)
    await _catatan(i, "2026-10-05T01:00:00+00:00", "status", "approved", "confirmed", "Hendra")
    d = await _riwayat("sales_order", i)
    assert _isinya(d) == [("dibuat", "draft", "Rina"), ("status", "approved", "Dewi"), ("Pasokan berkurang", "", "Sistem"),
                          ("status", "confirmed", "Hendra")]
    assert not any(k["lubang"] for k in d["kejadian"])
    # pesanan yang perpindahannya masih di riwayat dokumennya: nama penyetujunya yang tampil, bukan baris palsunya
    j = await _isi("sales_orders", id=_id("so"), number="SO-3", status="approved", created_by="Rina", created_at=LAMA, status_history=[
        {"status": "reserved", "timestamp": "2026-10-01T01:00:00+00:00", "user": "Rina"},
        {"status": "approved", "timestamp": "2026-10-02T01:00:00+00:00", "user": "Dewi"}])
    await _catatan(j, "2026-10-01T12:00:00+00:00", "Pasokan berkurang", oleh="Sistem")
    await _catatan(j, "2026-10-04T01:00:00+00:00", "status", "", "approved", note=TAK_TERCATAT)
    assert _isinya(await _riwayat("sales_order", j)) == [("dibuat", "reserved", "Rina"), ("Pasokan berkurang", "", "Sistem"),
                                                         ("status", "approved", "Dewi")]


# ── 2. Memperpanjang batas tahan: sekali, dan "Dibuat" selalu paling awal ──────────────────────────────────────────
async def test_perpanjang_batas_tahan_sekali_dan_dibuat_paling_awal(aplikasi, sebagai):
    from services import keep_pending
    for sudah_dicatat in (True, False):
        i = await _isi("sales_orders", id=_id("so"), number=f"SO-4{int(sudah_dicatat)}", status="reserved", created_by="Rina", reservation_expires_at=_kini(-60),
                       created_at=_kini() if sudah_dicatat else LAMA)
        if sudah_dicatat:
            await doc_events.catat_dibuat("sales_orders", await _db.sales_orders.find_one({"id": i}, {"_id": 0}), "Rina")
        await keep_pending.perpanjang(await _db.sales_orders.find_one({"id": i}, {"_id": 0}), {"id": "user_yuni", "name": "Yuni"})
        await _tenang("sales_orders", i)
        d = await _riwayat("sales_order", i)
        assert [(k["event"], k["actor_name"]) for k in d["kejadian"]] == [("dibuat", "Rina"), ("tenggat", "Yuni")], d["kejadian"]
        assert not any(k["lubang"] for k in d["kejadian"])


async def test_perpanjang_sesudah_laporan_bayar_juga_sekali(aplikasi, sebagai):
    """Baris `batas_diperpanjang` di riwayat pesanan bukan perpindahan status, siapa pun penulisnya: tampil sekali sebagai
    kejadian, juga pada pesanan yang perpanjangannya belum tercatat di `doc_events`."""
    i = await _isi("sales_orders", id=_id("so"), number="SO-5", status="reserved", created_by="Rina", created_at=LAMA, status_history=[
        {"status": "reserved", "stage": "batas_diperpanjang", "timestamp": "2026-10-02T01:00:00+00:00", "user": "Sri", "note": "Batas bayar"}])
    assert _isinya(await _riwayat("sales_order", i)) == [("dibuat", "", "Rina"), ("batas_diperpanjang", "", "Sri")]


# ── 3. Tanggal kirim diubah: pengubahnya disebut ───────────────────────────────────────────────────────────────────
async def test_tanggal_kirim_po_menyebut_pengubahnya(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"expected_delivery_date": "2027-03-01"}})
    await _tenang("purchase_orders", po["id"])
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=bahan["h_buat"], json={
        "reason": "Pabrik minta mundur", "expected_delivery_date": "2027-05-05"})
    assert r.status_code == 200, r.text
    await _tenang("purchase_orders", po["id"])
    k = [x for x in (await _riwayat("purchase_order", po["id"]))["kejadian"] if x["event"] != "dibuat"]
    assert [x["actor_name"] for x in k] == [bahan["pembuat"]["name"]], k
    assert "1 Mar 2027" in k[0]["note"] and "5 Mei 2027" in k[0]["note"] and "Pabrik minta mundur" in k[0]["note"]


async def test_tanggal_po_lama_dibaca_dari_catatan_perubahannya(aplikasi):
    i = await _isi("purchase_orders", id=_id("po"), po_number="PO-L", status="pending", created_by="Rina", created_at=LAMA, amendments=[
        {"version": 2, "amended_by": "Dewi", "amended_at": "2026-10-03T01:00:00+00:00", "reason": "Pabrik mundur",
         "changes": [{"field": "expected_delivery_date", "from": "2027-03-01", "to": "2027-05-05"}]}])
    await _catatan(i, "2026-10-01T01:00:00+00:00", "dibuat", "", "pending", "Rina", jenis="purchase_order")
    await _catatan(i, "2026-10-03T01:00:01+00:00", "tenggat", "pending", "pending", note=TAK_TERCATAT, jenis="purchase_order", due="2027-05-05")
    await _catatan(i, "2026-10-09T01:00:01+00:00", "tenggat", "pending", "pending", note=TAK_TERCATAT, jenis="purchase_order", due="2027-06-05")
    k = (await _riwayat("purchase_order", i))["kejadian"]
    assert [(x["event"], x["actor_name"]) for x in k] == [("dibuat", "Rina"), ("tenggat", "Dewi"), ("tenggat", "")]
    assert "Pabrik mundur" in k[1]["note"] and k[2]["note"] == TAK_TERCATAT, "tanpa bukti tetap dikatakan tidak tercatat"


async def test_tanggal_kirim_pesanan_yang_diubah_menyebut_pengubahnya(klien, db, d):
    from services import so_override_service
    a = await barang(db, d, "Rayon Tanggal")
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    await _tenang("sales_orders", so["id"])
    await so_override_service.apply(so["id"], {"header": {"delivery_date": hari(6)}, "note": "Toko minta mundur"}, d["log"])
    await _tenang("sales_orders", so["id"])
    k = [x for x in (await _riwayat("sales_order", so["id"]))["kejadian"] if x["event"] == "tenggat"]
    assert [(x["actor_name"], "Toko minta mundur" in x["note"]) for x in k] == [(d["log"]["name"], True)], k


# ── 4. Kejadian kiriman (G4-A) di riwayat pesanannya ───────────────────────────────────────────────────────────────
async def _kiriman(oid):
    await _tenang("sales_orders", oid)
    k = (await _riwayat("sales_order", oid))["kejadian"]
    assert not [x for x in k if x["note"] == TAK_TERCATAT or x["lubang"]], k
    assert not [x for x in k if x["event_label"] == x["event"]], "setiap kejadian punya nama yang dibaca orang"
    return [(x["event"], x["note"], x["actor_name"]) for x in k if x["event"] not in ("dibuat", "status", "verified_by_sales_admin")]


def _muat(so, r, **kw):
    return {"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"], **kw}


async def _terbit(klien, d, pid):
    r = await pk.terbit_truk(klien, d, pid, h=d["h_log"], status=None)
    assert r.status_code == 200, r.text
    return r.json()


async def test_rencana_kirim_diubah_dan_ditetapkan(klien, db, d):
    from services.digest_service import _fmt_tanggal
    a = await barang(db, d, "Katun Rencana")
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    lihat = await pk.rencana(klien, d, so["id"])
    r = lihat["rencana"][0]
    isi = {**{k: r[k] for k in ("id", "cara", "address_id", "lokasi_ambil", "kurir", "ongkir")}, "tanggal": hari(5),
           "baris": [{"line_id": a, "qty": 50}]}
    x = await klien.put(f"/api/sales-orders/{so['id']}/rencana-kirim", headers=d["h_sales"],
                        json={"versi": lihat["versi"], "rencana": [isi], "alasan": "Toko belum siap"})
    assert x.status_code == 200, x.text
    (event, note, oleh), = await _kiriman(so["id"])
    assert (event, oleh) == ("rencana_kirim", d["sales"]["name"]) and "Toko belum siap" in note
    assert _fmt_tanggal(hari(2)) in note and _fmt_tanggal(hari(5)) in note and hari(5) not in note, note
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    x = await klien.post(f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", headers=d["h_log"], json={
        "versi": r["versi"], "tanggal": hari(7), "kurir": {"jenis": "armada"}, "alasan": "Truk penuh"})
    assert x.status_code == 200, x.text
    _, (event, note, oleh) = await _kiriman(so["id"])
    assert (event, oleh) == ("kirim_ditetapkan", d["log"]["name"]) and "Truk penuh" in note and "Armada sendiri" in note, note


async def test_perjalanan_surat_jalan_berangkat_dan_diterima(klien, db, d):
    a, b = await barang(db, d, "Katun Jalan A"), await barang(db, d, "Katun Jalan B")
    so = await pesan(klien, db, d, [(a, 50), (b, 50)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, r)])
    await ambil_semua(klien, db, d, so["id"])
    await _terbit(klien, d, p["id"])
    nomor = (await sj(db, so["id"]))[0]["shipment_no"]
    kini = await _kiriman(so["id"])
    assert [x[0] for x in kini] == ["kirim_ditetapkan", "masuk_perjalanan", "sj_terbit"], kini
    assert p["number"] in kini[1][1] and d["sopir"]["name"] in kini[1][1] and kini[1][2] == d["log"]["name"]
    assert all(t in kini[2][1] for t in (nomor, "Katun Jalan A 50 meter", "Katun Jalan B 50 meter")), kini[2]
    # surat jalan batal, terbit lagi dengan nomor baru
    x = await klien.post(f"/api/logistics/surat-jalan/{(await sj(db, so['id']))[0]['id']}/batal", headers=d["h_log"], json={"alasan": "Salah muat barang"})
    assert x.status_code == 200, x.text
    await _terbit(klien, d, p["id"])
    kini = (await _kiriman(so["id"]))[3:]
    assert [x[0] for x in kini] == ["sj_batal", "sj_terbit"] and nomor in kini[0][1] and "Salah muat barang" in kini[0][1]
    await klien.post(f"/api/logistics/perjalanan/{p['id']}/foto", headers=d["h_sopir"], files={"file": ("muat.png", pk.PNG, "image/png")})
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"])      # ALUR-KIRIM: petugas tempat muat, bukan sopirnya
    assert x.status_code == 200, x.text
    (event, note, oleh), = (await _kiriman(so["id"]))[5:]
    assert (event, oleh) == ("berangkat", d["log"]["name"]) and p["vehicle_plate"] in note, note
    from services import logistics_service as lg
    await lg.transition(x.json()["pengiriman"][0]["id"], {"to": "failed", "reason": "Toko tutup"}, d["sopir"]["name"])
    (event, note, oleh), = (await _kiriman(so["id"]))[6:]
    assert (event, oleh) == ("gagal_kirim", d["sopir"]["name"]) and "Toko tutup" in note, note


async def test_perjalanan_diubah_dikeluarkan_dan_batal(klien, db, d):
    a, b = await barang(db, d, "Katun Keluar A"), await barang(db, d, "Katun Keluar B")
    so, lain = await pesan(klien, db, d, [(a, 50)]), await pesan(klien, db, d, [(b, 50)])
    r, r2 = [(await pk.rencana(klien, d, s["id"]))["rencana"][0] for s in (so, lain)]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, r), _muat(lain, r2)])
    r2 = (await pk.rencana(klien, d, lain["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, {**armada(d, 1), "versi": p["versi"]}, [_muat(lain, r2)], pid=p["id"])
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/batal", headers=d["h_log"], json={"alasan": "Truk rusak di jalan"})
    assert x.status_code == 200, x.text
    satu, dua = await _kiriman(so["id"]), await _kiriman(lain["id"])
    assert [x[0] for x in satu] == ["kirim_ditetapkan", "masuk_perjalanan", "keluar_perjalanan"] and p["number"] in satu[-1][1]
    assert [x[0] for x in dua] == ["kirim_ditetapkan", "masuk_perjalanan", "perjalanan_diubah", "perjalanan_batal"], dua
    assert p["vehicle_plate"] in dua[2][1] and "Truk rusak di jalan" in dua[3][1]


async def test_dua_kiriman_satu_pesanan_di_satu_perjalanan_ditulis_satu_baris(klien, db, d):
    a, b = await barang(db, d, "Katun Barengan A"), await barang(db, d, "Katun Barengan B")
    so = await pesan(klien, db, d, [(a, 50), (b, 50)], rencana=[
        {"baris": [{"line_id": x, "qty": 50}], "cara": "kirim", "address_id": d["toko"][KSC][al], "tanggal": hari(1), "kurir": {"jenis": "armada"}}
        for x, al in ((a, "a"), (b, "b"))])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, x) for x in r])
    tujuan = [m["tujuan"] for m in p["muatan"]]
    assert len(set(tujuan)) == 2
    masuk, = [x for x in await _kiriman(so["id"]) if x[0] == "masuk_perjalanan"]
    assert all(t in masuk[1] for t in tujuan), masuk

async def test_terbit_yang_terhenti_lalu_diteruskan_tetap_sekali(klien, db, d, monkeypatch):
    from services import niat
    a = await barang(db, d, "Katun Terus")
    so = await pesan(klien, db, d, [(a, 50)])
    await ambil_semua(klien, db, d, so["id"])
    asli = niat.tutup

    async def putus(*_a, **_k):
        raise RuntimeError("server mati")
    monkeypatch.setattr(niat, "tutup", putus)
    x = await pk.kirim_muatan(klien, d, so["id"])
    assert x.status_code == 500, x.text
    pj = (await db.shipments.find_one({"order_id": so["id"]}))["perjalanan_id"]
    monkeypatch.setattr(niat, "tutup", asli)
    await db.order_work_locks.delete_many({})
    x = await pk.berangkatkan(klien, d, pj, terbit=True)      # ditekan lagi: yang terhenti dituntaskan, bukan diterbitkan dua kali
    assert x.status_code == 200, x.text
    kini = [x for x in await _kiriman(so["id"]) if x[0] == "sj_terbit"]
    assert [oleh for _e, _n, oleh in kini] == [d["log"]["name"]] and len(await sj(db, so["id"])) == 1, kini


async def test_kirim_per_barang_ditutup_yang_lewat_truk_tercatat(klien, db, d):
    a = await barang(db, d, "Katun Satuan")
    so = await pesan(klien, db, d, [(a, 50)])
    await ambil_semua(klien, db, d, so["id"])
    t, = await tugas(db, so["id"])
    x = await klien.post(f"/api/outbound/tasks/{t['id']}/dispatch", headers=d["h_gdg"])
    assert x.status_code in (404, 405, 410) and not await sj(db, so["id"]), x.text      # PP-03 (A08)
    x = await pk.kirim_muatan(klien, d, so["id"])
    assert x.status_code == 200, x.text
    (event, note, _oleh), = [x for x in await _kiriman(so["id"]) if x[0] == "sj_terbit"]
    assert event == "sj_terbit" and (await sj(db, so["id"]))[0]["shipment_no"] in note


@pytest.mark.parametrize("pencatat", ["ubah pesanan", "tetapkan rencana", "ubah jadwal"])
async def test_jaring_menunggu_pencatat_tanggal_yang_lambat(klien, db, d, monkeypatch, pencatat):
    """GALAT-JENDELA B (GitHub, `ca200190`): di mesin lambat, menghitung ulang janji barang memisahkan tanggal yang sudah tertulis dari catatannya.
    Jaring audit yang berjalan di sela itu dulu menulis "tidak tercatat siapa" lebih dulu, lalu pencatat aslinya datang."""
    import asyncio

    from services import alokasi_pesanan as ap
    from services import rencana_ubah, so_override_service
    a = await barang(db, d, f"Katun {pencatat}")
    so = await pesan(klien, db, d, [(a, 50)], delivery_date=hari(2))
    await _tenang("sales_orders", so["id"])
    asli = ap.bagikan_ulang

    async def lambat(*x, **k):
        await asyncio.sleep(0.25)
        return await asli(*x, **k)
    monkeypatch.setattr(ap, "bagikan_ulang", lambat)
    tenggat = so_override_service.catat_tenggat

    async def tenggat_lambat(*x, **k):
        await asyncio.sleep(0.25)
        await tenggat(*x, **k)
    monkeypatch.setattr(so_override_service, "catat_tenggat", tenggat_lambat)
    monkeypatch.setattr(doc_events, "MANTAP_DETIK", 0.03)
    versi = await pk.rencana(klien, d, so["id"])

    async def ubah():
        if pencatat == "ubah pesanan":
            return await so_override_service.apply(so["id"], {"header": {"delivery_date": hari(6)}, "note": "Toko minta mundur"}, d["log"])
        if pencatat == "ubah jadwal":
            kini = await _db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
            return await rencana_ubah._simpan_jadwal(kini, [{**kini["rencana_kirim"][0], "tanggal": hari(6)}] if kini.get("rencana_kirim") else [
                {**versi["rencana"][0], "status": "tetap", "tanggal": hari(6)}], d["log"], ["rencana_kirim", "Jadwal kirim mundur."])
        r = versi["rencana"][0]
        x = await klien.post(f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", headers=d["h_log"], json={
            "versi": r["versi"], "tanggal": hari(6), "alasan": "Toko minta mundur"})
        assert x.status_code == 200, x.text
    kerja = asyncio.create_task(ubah())
    while not kerja.done():
        await asyncio.gather(doc_events.selaraskan("sales_orders", so["id"]), asyncio.sleep(0.01))
    await kerja
    kini = await _kiriman(so["id"])   # tidak ada baris "tidak tercatat siapa"
    assert (await so_kini(db, so["id"]))["delivery_date"] == hari(6) and len(kini) == 1 and kini[0][2] == d["log"]["name"], kini


async def test_ongkir_dicatat_ditagih_dan_dibatalkan(klien, db, d):
    from services import config_resolver
    url = "/api/logistics/ongkir"
    a = await barang(db, d, "Katun Ongkir")
    so = await pesan(klien, db, d, [(a, 50)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    x = await klien.post(f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", headers=d["h_log"], json={
        "versi": r["versi"], "ongkir": {"perkiraan": 0, "ditanggung": "pelanggan"}, "alasan": "Sesuai kesepakatan toko"})
    await ambil_semua(klien, db, d, so["id"])
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, x.json())])
    await _terbit(klien, d, p["id"])
    sebelum = len(await _kiriman(so["id"]))
    isi = {"jenis": "perjalanan", "sumber_id": p["id"], "amount": 987650}
    for _ in range(2):      # klik kedua tidak menambah baris
        o = await klien.post(url, headers=d["h_log"], json=isi)
        assert o.status_code == 200, o.text
    o = o.json()[0]
    await config_resolver.set_value("sales.ongkir_tagih_aktif", True, scope_type="entity", scope_id=KSC, actor="uji", reason="uji riwayat ongkir")
    try:
        baris = o["rincian"][0]["id"]
        x = await klien.post(f"{url}/{o['id']}/tagih", headers=d["adm"], json={"baris_id": baris})
        assert x.status_code == 200, x.text
        nota = x.json()["rincian"][0]["nota"]["number"]
        x = await klien.post(f"{url}/{o['id']}/tagih/batal", headers=d["adm"], json={"baris_id": baris, "alasan": "Salah tagih toko"})
        assert x.status_code == 200, x.text
    finally:
        await config_resolver.set_value("sales.ongkir_tagih_aktif", False, scope_type="entity", scope_id=KSC, actor="uji", reason="uji riwayat ongkir")
    x = await klien.post(f"{url}/{o['id']}/batal", headers=d["h_log"], json={"alasan": "Salah baca nota"})
    assert x.status_code == 200, x.text
    kini = (await _kiriman(so["id"]))[sebelum:]
    assert [x[0] for x in kini] == ["ongkir_dicatat", "ongkir_ditagih", "ongkir_tagih_batal", "ongkir_batal"], kini
    assert p["number"] in kini[0][1] and "Ditagih ke pelanggan" in kini[0][1] and nota in kini[1][1] and "Salah tagih toko" in kini[2][1]
    assert not [x for x in kini if "987650" in x[1].replace(".", "").replace(",", "")], "nominal ongkir hanya untuk yang boleh melihat logistik"
    assert "Salah baca nota" in kini[3][1]


async def test_diterima_sebagian_tercatat_diterima_semua_tampil_sebagai_status(klien, db, d):
    from services import logistics_service as lg
    a = await barang(db, d, "Katun Dua Kali", rol=(60, 40))
    so = await pesan(klien, db, d, [(a, 100)])
    kirim = []
    for n, qty in enumerate((60, 40)):
        r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
        kirim.append(await pk.perjalanan(klien, d, armada(d, n, driver_user_id=d["sopir"]["id"] if not n else ""), [
            _muat(so, r, baris=[{"line_id": a, "qty": qty}])]))
    await ambil_semua(klien, db, d, so["id"])
    await pk.muat_truk(klien, d, so["id"], {kirim[0]["id"]: [60], kirim[1]["id"]: [40]})
    for p in kirim:
        await _terbit(klien, d, p["id"])
    ids = [(await db.logistics_deliveries.find_one({"perjalanan_id": p["id"]}, {"_id": 0}))["id"] for p in kirim]
    for i, did in enumerate(ids):
        await db.logistics_deliveries.update_one({"id": did}, {"$set": {"status": "in_transit", "photos": [{"id": "f", "kind": "pod"}]}})
        await lg.transition(did, {"to": "delivered", "receiver_name": f"Pak Dadang {i}"}, d["sopir"]["name"])
    assert (await so_kini(db, so["id"]))["status"] == "done"
    terima = [x for x in await _kiriman(so["id"]) if x[0] == "diterima_sebagian"]
    assert len(terima) == 1 and "Pak Dadang 0" in terima[0][1], terima
