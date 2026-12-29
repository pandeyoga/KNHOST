"""ALUR-KIRIM (C1) — Berangkat yang servernya mati di tengah, roll yang berubah di selanya, barang yang dibagi beberapa truk, dan izin kirim dari
lonceng. Menggantikan uji tombol Kirim (PP-03) yang pintunya ditutup; di MongoDB asli: `scripts/uji_mati/kirim_transit.py berangkat`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, ambil_semua, barang, hari, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin, gerbang=False)


def _roll(s):
    return {x["roll_id"] for x in s["rolls"]}


async def _siap(klien, db, d, nama, *rol, isi=None, **kw):
    """Pesanan yang rollnya sudah diambil, dan pengirimannya sudah dibuat. → (pesanan, id roll, id pengiriman)."""
    a = await barang(db, d, nama, rol=rol)
    so = await pesan(klien, db, d, [(a, sum(rol))], **kw)
    await ambil_semua(klien, db, d, so["id"])
    ids = [x["id"] async for x in db.inventory_rolls.find({"product_id": a}).sort("roll_no", 1)]
    r, = await pk.kiriman(klien, d, so["id"])
    pj = (await pk.susun_truk(klien, d, so["id"], r))["id"]
    x = await pk.isi_pengiriman(klien, d, pj, roll={so["id"]: isi(ids) if isi else ids})
    assert x.status_code == 200, x.text
    return so, ids, pj


async def _mati(monkeypatch, titik):
    """Server mati: niat dan kuncinya tertinggal, tidak ada pembersih yang jalan."""
    from services import niat, roll_service, terbit_sj

    class Mati(BaseException):
        pass

    async def putus(*_a, **_k):
        raise Mati()
    if titik == "sebelum_roll":
        monkeypatch.setattr(roll_service, "_berangkatkan", putus)
    else:
        monkeypatch.setattr(terbit_sj, "_satu_baris", putus)
    monkeypatch.setattr(niat, "gagal", putus)


async def _tekan_lalu_mati(klien, db, d, monkeypatch, pj, titik):
    with monkeypatch.context() as mp:
        await _mati(mp, titik)
        with pytest.raises(BaseException):  # noqa: B017 — bentuk galatnya ditentukan klien HTTP uji
            await pk.berangkatkan(klien, d, pj)
    await db.order_work_locks.delete_many({})


async def _bersih(db, so):
    assert not await db.niat_transaksi.count_documents({"isi.order_ids": so["id"], "gl_status": {"$in": ["pending", "failed"]}})
    assert not await db.wms_tasks.count_documents({"order_id": so["id"], "saga_lock": {"$exists": True}})


@pytest.mark.parametrize("titik", ["sebelum_roll", "sesudah_roll"])
@pytest.mark.parametrize("pembatal", ["pesanan", "pindaian", "sisa", "truk"])
async def test_pembatal_menuntaskan_yang_terhenti(klien, db, d, monkeypatch, titik, pembatal):
    so, ids, pj = await _siap(klien, db, d, f"Terhenti {titik} {pembatal}", 50, 51)
    t, = await tugas(db, so["id"])
    await _tekan_lalu_mati(klien, db, d, monkeypatch, pj, titik)
    assert (await db.wms_tasks.find_one({"id": t["id"]}))["saga_lock"]["action"] == "dispatch", "tugasnya terkunci sebelum roll pertama keluar"
    p = (await klien.get(f"/api/logistics/perjalanan/{pj}", headers=d["h_log"])).json()
    assert p["tombol"]["boleh"] and (p["terhenti"] or titik == "sebelum_roll"), p["tombol"]
    x = await {"pesanan": lambda: klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "toko batal beli"}),
               "pindaian": lambda: klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick/batal", headers=d["h_gdg"], json={"roll_id": ids[0], "alasan": "salah ambil"}),
               "sisa": lambda: klien.post(f"/api/sales-orders/{so['id']}/close-remaining", headers=d["adm"], json={"reason": "sisanya tidak jadi"}),
               "truk": lambda: klien.post(f"/api/logistics/perjalanan/{pj}/batal", headers=d["h_log"], json={"alasan": "truknya mogok"})}[pembatal]()
    rows = await sj(db, so["id"])
    keluar = {z["id"] async for z in db.inventory_rolls.find({"id": {"$in": ids}, "status": "in_transit_sales"})}
    assert keluar == set().union(set(), *(_roll(s) for s in rows)), "tidak ada roll keluar tanpa surat jalan"
    if titik == "sesudah_roll":
        assert len(rows) == 1 and x.status_code in (400, 409), x.text
        assert (await db.perjalanan_kirim.find_one({"id": pj}))["status"] == "berangkat", "truknya ikut tercatat jalan"
    else:
        assert rows == [] and (x.status_code == 200 or pembatal == "sisa"), x.text
    await _bersih(db, so)


async def test_tombolnya_melanjutkan_yang_terhenti(klien, db, d, monkeypatch):
    so, ids, pj = await _siap(klien, db, d, "Lanjutkan", 50, 51)
    await _tekan_lalu_mati(klien, db, d, monkeypatch, pj, "sesudah_roll")
    p = (await klien.get(f"/api/logistics/perjalanan/{pj}", headers=d["h_log"])).json()
    assert p["terhenti"] and p["tombol"]["label"] == "Lanjutkan" and p["tombol"]["boleh"]
    x = await pk.berangkatkan(klien, d, pj)      # seketika, tanpa menunggu penyapu
    s, = await sj(db, so["id"])
    assert x.status_code == 200 and _roll(s) == set(ids) and s["gl_status"] == "posted", x.text
    p = (await klien.get(f"/api/logistics/perjalanan/{pj}", headers=d["h_log"])).json()
    assert not p["terhenti"] and p["status"] == "berangkat"
    await _bersih(db, so)


async def test_roll_memendek_sesudah_dibaca_menghentikan_tanpa_sisa(klien, db, d, monkeypatch):
    from services import roll_service
    so, ids, pj = await _siap(klien, db, d, "Dipotong Opname", 50, 52)
    asli = roll_service._berangkatkan

    async def opname_dulu(*a, **k):
        await db.inventory_rolls.update_one({"id": ids[0]}, {"$set": {"length_remaining": 45.0}})
        return await asli(*a, **k)
    with monkeypatch.context() as mp:
        mp.setattr(roll_service, "_berangkatkan", opname_dulu)
        x = await pk.berangkatkan(klien, d, pj)
    assert x.status_code == 409 and "berubah panjang" in x.text and "belum ada yang dikirim" in x.text, x.text
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "status": "in_transit_sales"}) == 0 and await sj(db, so["id"]) == []
    x = await pk.berangkatkan(klien, d, pj)
    s, = await sj(db, so["id"])
    assert x.status_code == 200 and s["qty"] == 97 and {r["length"] for r in s["rolls"]} == {45, 52}


async def test_roll_ditahan_tepat_selagi_berangkat_menyebut_kirimannya(klien, db, d, monkeypatch):
    """Ditahan sesudah semua syarat dinilai: tidak ada yang keluar, dan penolakannya menyebut kiriman mana supaya bisa dikeluarkan."""
    from services import roll_hold_service as rh, roll_service
    so, ids, pj = await _siap(klien, db, d, "Ditahan Mendadak", 50, 52)
    asli, sudah = roll_service._rencana_kirim, []

    async def ditahan_dulu(*a, **k):
        if not sudah:
            sudah.append(await rh.pasang(ids[0], rh.QC, "Ada noda di tepi", {"id": "u_uji", "name": "Uji"}))
        return await asli(*a, **k)
    with monkeypatch.context() as mp:
        mp.setattr(roll_service, "_rencana_kirim", ditahan_dulu)
        x = await pk.berangkatkan(klien, d, pj)
    d_ = x.json()["detail"]
    assert x.status_code == 409 and d_["code"] == "KIRIMAN_DITAHAN" and [(m["order_number"], m["kode"]) for m in d_["muatan"]] == [(so["number"], "ROLL_DITOLAK")], x.text
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "status": "in_transit_sales"}) == 0 and await sj(db, so["id"]) == []


@pytest.mark.parametrize("lalu", ["lanjutkan", "batal"])
async def test_isi_roll_berubah_selagi_terhenti_dikembalikan_bukan_buntu(klien, db, d, monkeypatch, lalu):
    from services import roll_service
    so, ids, pj = await _siap(klien, db, d, f"Berubah {lalu}", 50, 52)

    class Mati(BaseException):
        pass
    asli, n = roll_service._rs.transition, []

    async def mati_kedua(*a, **k):
        if k.get("action") == "ship":
            n.append(1)
            if len(n) > 1:
                raise Mati
        return await asli(*a, **k)
    with monkeypatch.context() as mp:      # server mati sesudah roll pertama keluar; roll keduanya dalam kelompok tulisan berikutnya
        mp.setattr(roll_service, "SEKALI_ANGKAT", 1)
        mp.setattr(roll_service._rs, "transition", mati_kedua)
        with pytest.raises(BaseException):  # noqa: B017
            await pk.berangkatkan(klien, d, pj)
    await db.order_work_locks.delete_many({})
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "status": "in_transit_sales"}) == 1
    diam = await db.inventory_rolls.find_one({"id": {"$in": ids}, "status": {"$ne": "in_transit_sales"}})
    await db.inventory_rolls.update_one({"id": diam["id"]}, {"$set": {"length_remaining": diam["length_remaining"] - 5}})
    if lalu == "batal":
        r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "toko batal beli"})
        assert r.status_code == 200, r.text
    else:
        x = await pk.berangkatkan(klien, d, pj)
        assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_DIKEMBALIKAN" and "kembali di gudang" in x.text, x.text
        assert (await pk.berangkatkan(klien, d, pj)).status_code == 200 and (await sj(db, so["id"]))[0]["qty"] == 97
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "ship_ref": {"$exists": True}}) == (0 if lalu == "batal" else 2)
    await _bersih(db, so)


async def test_roll_diukur_lebih_panjang_menyebut_jalan_keluarnya(klien, db, d):
    so, ids, pj = await _siap(klien, db, d, "Memanjang", 50, 52)
    await db.inventory_rolls.update_one({"id": ids[0]}, {"$set": {"length_remaining": 51.5}})
    x = await pk.berangkatkan(klien, d, pj)
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_MEMANJANG" and "kini 51,5" in x.text and "Lepas centangnya" in x.text, x.text
    assert (await pk.isi_pengiriman(klien, d, pj, roll={so["id"]: ids[1:]})).status_code == 200
    assert (await pk.berangkatkan(klien, d, pj)).status_code == 200


# ── satu pesanan, beberapa truk ─────────────────────────────────────────────────────────────────────────────────────
async def test_sisa_bebas_untuk_truk_berikutnya_dan_yang_sudah_jalan_terkunci(klien, db, d):
    from services import muat_truk, perjalanan_service
    so, ids, t1 = await _siap(klien, db, d, "Sisa Bebas", 50, 51, 52, isi=lambda i: i[:2])
    a = (await db.inventory_rolls.find_one({"id": ids[0]}))["product_id"]
    k, = await pk.siap_dimuat(klien, d, so["id"])
    assert [x["roll_id"] for x in k["rolls"]] == ids[2:], "yang tidak ikut langsung bisa dipilih untuk truk lain"
    r, = await pk.kiriman(klien, d, so["id"])
    t2 = (await pk.susun_truk(klien, d, so["id"], r, roll_ids=ids[2:]))["id"]
    assert (await pk.berangkatkan(klien, d, t1, setuju_kurang=False)).status_code == 200, "yang dipilih petugas itulah muatannya; sisanya bukan barang tertinggal"
    assert await muat_truk.kurang((await perjalanan_service.ambil(t1))["muatan"][0], t1) == []
    p = (await klien.get(f"/api/logistics/perjalanan/{t1}", headers=d["h_log"])).json()
    m = {"id": p["muatan"][0]["id"], "order_id": so["id"], "rencana_id": r["id"], "versi": p["muatan"][0]["versi"], "baris": [{"line_id": a, "qty": 150}]}
    x = await pk.perjalanan(klien, d, {"mode": "own_fleet", "tanggal": p["tanggal"], "vehicle_plate": "D 1 X", "driver_name": "Lain", "versi": p["versi"]}, [m], pid=t1, status=409)
    assert x["detail"]["code"] == "SUDAH_BERANGKAT", x
    x = await pk.isi_pengiriman(klien, d, t2)
    assert x.status_code == 200 and (await pk.berangkatkan(klien, d, t2)).status_code == 200, x.text
    assert (await so_kini(db, so["id"]))["status"] == "shipped" and [_roll(s) for s in await sj(db, so["id"])] == [set(ids[:2]), set(ids[2:])]


async def test_dikirim_di_luar_tanggal_rencana_sales_diberi_tahu(klien, db, d):
    a = await barang(db, d, "Lebih Awal", rol=(50,))
    so = await pesan(klien, db, d, [(a, 50)], rencana=[{"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": d["toko"][KSC]["a"], "tanggal": hari(3), "kurir": {"jenis": "armada"}}])
    await ambil_semua(klien, db, d, so["id"])
    k, = await pk.siap_dimuat(klien, d, so["id"])
    assert k["tanggal"] == hari(3)
    r, = await pk.kiriman(klien, d, so["id"])
    pj = (await pk.susun_truk(klien, d, so["id"], r, tanggal=hari(0), alasan="Truknya kosong hari ini", roll_ids=[x["roll_id"] for x in k["rolls"]]))["id"]
    r, = await pk.kiriman(klien, d, so["id"])
    assert pj and r["tanggal"] == hari(0) and "Truknya kosong hari ini" in r["final"]["alasan"]
    assert await db.notifications.count_documents({"recipient_user": d["sales"]["id"], "title": {"$regex": f"{so['number']} diubah logistik"}}) == 1


# ── cek muat dan izin kirim ─────────────────────────────────────────────────────────────────────────────────────────
async def test_gudang_wajib_cek_muat_menahan_sampai_dicek(klien, db, d):
    so, ids, pj = await _siap(klien, db, d, "Wajib Cek", 50, 51)
    await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"loading_check_policy": "required"}})
    try:
        x = await pk.berangkatkan(klien, d, pj)
        assert x.status_code == 409 and x.json()["detail"]["code"] == "KIRIMAN_DITAHAN" and so["number"] in x.text and "mewajibkan" in x.text, x.text
        s = (await klien.post(f"/api/outbound/so/{so['id']}/loading-check/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"], "perjalanan_id": pj})).json()
        epc = [z["epc"] async for z in db.rfid_tags.find({"roll_id": {"$in": ids}})]
        await db.rfid_verify_sessions.update_one({"id": s["id"]}, {"$set": {"scanned_epcs": epc, "proof_epcs": epc, "scan_sources": ["device"]}})
        h = await klien.post(f"/api/outbound/loading-check/{s['id']}/complete", headers=d["h_gdg"])
        assert h.status_code == 200 and h.json()["result"] == "clean", h.text
        x = await pk.berangkatkan(klien, d, pj)
        assert x.status_code == 200, x.text
    finally:
        await db.warehouses.update_one({"id": d["wid"]}, {"$unset": {"loading_check_policy": ""}})


async def test_izin_kirim_diminta_lalu_diberikan_dari_notifikasi(klien, db, d):
    so, ids, pj = await _siap(klien, db, d, "Minta Izin", 50, 52)
    tag = (await db.inventory_rolls.find_one({"id": ids[0]}))["rfid_tag_id"]
    await db.rfid_tags.update_one({"id": tag}, {"$set": {"status": "retired"}})
    nomor = (await db.inventory_rolls.find_one({"id": ids[0]}))["roll_no"]
    x = await pk.berangkatkan(klien, d, pj)
    assert x.status_code == 409 and nomor in x.text and "minta izin kirim" in x.text, x.text
    url = f"/api/outbound/so/{so['id']}/loading-check"
    isi = {"warehouse_id": d["wid"], "perjalanan_id": pj, "roll_ids": ids}
    r = await klien.post(f"{url}/override", headers=d["h_gdg"], json={**isi, "reason": "dicek manual"})
    assert r.status_code == 403, "petugas gudang tidak mengizinkan sendiri"
    r = await klien.post(f"{url}/minta-izin", headers=d["h_gdg"], json={**isi, "roll_ids": [*ids, "roll_entah"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DAFTAR_BERUBAH" and not await db.notifications.count_documents({"type": "izin_muat", "doc_id": so["id"]})
    r = await klien.post(f"{url}/minta-izin", headers=d["h_gdg"], json=isi)
    assert r.status_code == 200 and r.json()["penerima"] >= 1, r.text
    kabar = [n async for n in db.notifications.find({"type": "izin_muat", "doc_id": so["id"]})]
    assert kabar and all(nomor in n["body"] and "1 di antaranya belum bertag" in n["body"] for n in kabar) and d["gdg"]["id"] not in {n["recipient_user"] for n in kabar}
    assert (await klien.post(f"{url}/minta-izin", headers=d["h_gdg"], json=isi)).json()["penerima"] == r.json()["penerima"]
    assert await db.notifications.count_documents({"type": "izin_muat", "doc_id": so["id"]}) == len(kabar), "ditekan lagi: tidak menumpuk"
    oid, wid, rid, pj2 = kabar[0]["action_id"].split(":")
    r = await klien.post(f"/api/outbound/so/{oid}/loading-check/override", headers=d["adm"], json={"warehouse_id": wid, "rencana_id": rid, "perjalanan_id": pj2, "roll_ids": ids, "reason": "labelnya menyusul"})
    assert r.status_code == 200, r.text
    jawab = await db.notifications.find_one({"type": "izin_muat_diberikan", "recipient_user": d["gdg"]["id"]})
    assert so["number"] in jawab["title"] and "2 roll" in jawab["body"] and not await db.notifications.count_documents({"type": "izin_muat", "doc_id": so["id"], "read": False})
    assert (await pk.berangkatkan(klien, d, pj)).status_code == 200


async def test_yang_gagal_dan_yang_baru_siap_satu_truk(klien, db, d):
    """Satu kiriman: sebagian gagal diantar, sebagian baru diambil gudang. Keduanya naik truk yang sama, yang gagal dengan surat jalan lamanya dan yang baru
    dengan surat jalan baru; stok dan jurnal yang lama tidak bergerak lagi."""
    so, ids, t1 = await _siap(klien, db, d, "Gagal Sebagian", 50, 51, isi=lambda i: i[:1])
    x = await pk.berangkatkan(klien, d, t1)
    assert x.status_code == 200, x.text
    lama, = await sj(db, so["id"])
    x = await klien.post(f"/api/logistics/deliveries/{lama['logistics_id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Toko sedang tutup"})
    assert x.status_code == 200, x.text
    jurnal = await db.journal_entries.count_documents({"source_id": lama["id"]})
    k, = await pk.siap_dimuat(klien, d, so["id"])
    assert [y["roll_id"] for y in k["rolls"]] == ids[1:]
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r, roll_ids=ids[1:])
    m, = p["muatan"]
    assert m["surat_ulang"] == [lama["shipment_no"]] and m["surat"]["nomor"] not in ("", lama["shipment_no"]), "layarnya menyebut keduanya"
    assert (await pk.isi_pengiriman(klien, d, p["id"])).status_code == 200
    x = await pk.berangkatkan(klien, d, p["id"])
    assert x.status_code == 200, x.text
    rows = {s["shipment_no"]: s for s in await sj(db, so["id"])}
    assert set(rows) == {lama["shipment_no"], m["surat"]["nomor"]} and {s["perjalanan_id"] for s in rows.values()} == {p["id"]} and {s["logistics_status"] for s in rows.values()} == {"in_transit"}
    assert {i for s in rows.values() for i in _roll(s)} == set(ids) and len({s["logistics_id"] for s in rows.values()}) == 2
    assert await db.journal_entries.count_documents({"source_id": lama["id"]}) == jurnal
    assert await db.inventory_movements.count_documents({"source_document": so["id"], "movement_type": "outbound_ship"}) == 2, "tiap roll keluar sekali"
    # yang gagal lalu mau diambil pelanggan: disebut jalannya, bukan ikut diam-diam
    x = await klien.post(f"/api/logistics/deliveries/{rows[lama['shipment_no']]['logistics_id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Toko pindah alamat"})
    assert x.status_code == 200, x.text
    r, = await pk.kiriman(klien, d, so["id"])
    x = await pk.perjalanan(klien, d, {"mode": "diambil", "tanggal": hari(0), "warehouse_id": d["wid"], "alasan": "Mau diambil"}, [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}], status=409)
    assert x["detail"]["code"] == "GAGAL_LALU_DIAMBIL" and "ambil sendiri" in x["detail"]["message"], x


# ── truk dari versi sebelumnya ──────────────────────────────────────────────────────────────────────────────────────
async def _truk_lama(klien, db, d, nama):
    """FIXTURE: bentuk versi sebelumnya. Dua rollnya sudah diambil dan dipilih untuk truk yang dimuat langsung di Woven → (pesanan, roll, id truknya)."""
    from tests_mem import pembantu_alur as pa
    a = await pa.barang(db, d, nama, "woven", rol=(50, 51))
    so = await pesan(klien, db, d, [(a, 101)])
    ids = await pa.ambil(klien, d, "woven", so)
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r, driver_name="Pak Umar", warehouse_id=d["w"]["transit"])
    await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"warehouse_id": d["w"]["woven"], "muatan.0.roll": {d["w"]["woven"]: [{"roll_id": i, "oleh": "Lama", "pada": "2026-12-20", "cara": "pilih"} for i in ids]},
                                                                    "photos": [{"id": "f1", "kind": "load", "filename": "muat.jpg", "at": "2026-12-29", "by": "uji", "path": "x"}]}})
    return so, ids, p["id"]


@pytest.fixture(scope="module")
async def tiga(db, akun, sesi, kepala_admin):
    from tests_mem import pembantu_alur as pa
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def test_truk_lama_yang_dimuat_di_gudang_penyimpanan_boleh_jalan_dari_sana(klien, db, tiga):
    from tests_mem import pembantu_alur as pa
    d = tiga
    so, ids, pid = await _truk_lama(klien, db, d, "Truk Lama Langsung")
    kini = (await klien.get(f"/api/logistics/perjalanan/{pid}", headers=d["h_log"])).json()
    assert kini["tombol"]["aksi"] == "surat_jalan" and kini["tombol"]["boleh"] and await pa.gerbang(db, d, "woven", ids[0]) != "hijau", kini["tombol"]
    m = kini["muatan"][0]      # isinya dan sopirnya masih bisa diubah
    kini = await pa.buat_pengiriman(klien, d, [{"id": m["id"], "order_id": m["order_id"], "rencana_id": m["rencana_id"], "versi": None, "roll_ids": ids}], pid=pid, versi=kini["versi"], tempat="woven",
                                    vehicle_plate=kini["vehicle_plate"], driver_name="Pak Ganti")
    assert kini["driver_name"] == "Pak Ganti" and len([x for x in kini["muatan"][0]["rolls"] if x["dimuat"]]) == 2
    await pa.tekan(klien, d, pid, tahap="surat_jalan")
    assert await pa.gerbang(db, d, "woven", ids[0]) == "hijau"
    assert (await pa.tekan(klien, d, pid))["status"] == "berangkat" and [_roll(s) for s in await sj(db, so["id"])] == [set(ids)]


@pytest.mark.parametrize("bertahap", [False, True])
async def test_truk_lama_yang_rollnya_dipilih_di_gudang_penyimpanan_ikut_ke_transit(klien, db, tiga, bertahap):
    """Rollnya sudah dipilih untuk truk di Woven sebelum pembaruan, lalu dibawa ke Transit: truk, sopir, dan pilihannya tetap dipakai, dimuat di Transit."""
    from tests_mem import pembantu_alur as pa
    d = tiga
    so, ids, pid = await _truk_lama(klien, db, d, f"Truk Lama {bertahap}")
    for bagian in ([ids[:1], ids[1:]] if bertahap else [ids]):
        await pa.tiba(klien, d, await pa.bawa(klien, d, "woven", so, bagian))
        if bertahap and bagian == ids[:1]:
            kini = (await klien.get(f"/api/logistics/perjalanan/{pid}", headers=d["h_log"])).json()
            assert [(x["roll_id"], x["dimuat"]) for x in kini["muatan"][0]["rolls"]] == [(ids[0], True), (ids[1], False)], "yang belum tiba disebut, tidak hilang"
            assert (await pa.tekan(klien, d, pid, status=409))["code"] == "KURANG_MUAT"
    kini = (await klien.get(f"/api/logistics/perjalanan/{pid}", headers=d["h_log"])).json()
    assert kini["warehouse_id"] == d["w"]["transit"] and kini["driver_name"] == "Pak Umar" and {x["roll_id"] for x in kini["muatan"][0]["rolls"] if x["dimuat"]} == set(ids) and kini["tombol"]["boleh"], kini["tombol"]
    kini = await pa.tekan(klien, d, pid)
    s, = await sj(db, so["id"])
    assert kini["status"] == "berangkat" and s["warehouse_id"] == d["w"]["transit"] and _roll(s) == set(ids)
