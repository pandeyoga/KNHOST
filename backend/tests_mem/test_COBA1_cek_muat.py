"""COBA-1 — yang buntu saat contoh pemilik dijalankan di layar: roll dicek saat naik truk dengan nomor, QR, atau tag; cek yang masih berjalan; roll tanpa
tag disebut sejak Siap dimuat; cek sesudah surat jalan terbit (Soreang); nomor dokumen di gerbang; dan perangkat bawaan tiap gudang."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_alur as pa
from tests_mem.pembantu_kirim import pesan

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pa.buat_dunia(db, akun, sesi, kepala_admin)


async def _truk(klien, db, d, nama, *, gudang="woven", rol=(50, 40), tag=True):
    a = await pa.barang(db, d, nama, gudang, rol=rol)
    if not tag:
        await db.inventory_rolls.update_many({"product_id": a}, {"$unset": {"rfid_tag_id": ""}})
    so = await pesan(klien, db, d, [(a, sum(rol))])
    await (pa.ambil if gudang == "soreang" else pa.ke_transit)(klien, d, gudang, so)
    k, = await pa.siap(klien, d, so)
    tempat = "soreang" if gudang == "soreang" else "transit"
    p = await pa.buat_pengiriman(klien, d, [pa.muat(k)], tempat=tempat, db=db)
    return so, p, sorted(k["rolls"], key=lambda r: r["roll_no"]), tempat, k


def _lingkup(d, p, tempat):
    return {"warehouse_id": d["w"][tempat], "perjalanan_id": p["id"]}


async def _mulai(klien, d, so, p, tempat, status=200):
    r = await klien.post(f"/api/outbound/so/{so['id']}/loading-check/start", headers=d["h"][tempat], params=_lingkup(d, p, tempat))
    assert r.status_code == status, r.text
    return r.json()


async def _keadaan(klien, d, so, p, tempat):
    r = await klien.get(f"/api/outbound/so/{so['id']}/loading-check", headers=d["h"][tempat], params=_lingkup(d, p, tempat))
    assert r.status_code == 200, r.text
    return r.json()


async def _cek(klien, d, sesi, kode, tempat, cara="ketik", status=200):
    r = await klien.post(f"/api/outbound/loading-check/{sesi['id']}/scan-roll", headers=d["h"][tempat], json={"code": kode, "cara": cara})
    assert r.status_code == status, r.text
    return r.json() if status == 200 else r.json()["detail"]


async def _selesai(klien, d, sesi, tempat):
    r = await klien.post(f"/api/outbound/loading-check/{sesi['id']}/complete", headers=d["h"][tempat])
    assert r.status_code == 200, r.text
    return r.json()


async def test_diketik_qr_dan_rfid_semuanya_menghitung(klien, db, d):
    """Tiga cara membaca, satu hitungan; layar lain (komputer) membaca jumlah yang sama selagi ceknya berjalan, lalu truknya boleh berangkat."""
    from services import rfid_print_service as rps
    so, p, rolls, t, _k = await _truk(klien, db, d, "Cek Tiga Cara", rol=(50, 40, 30))
    sesi = await _mulai(klien, d, so, p, t)
    assert (sesi["matched_count"], sesi["expected_count"]) == (0, 3)
    x = await _cek(klien, d, sesi, rolls[0]["roll_no"].lower(), t)
    assert x["roll_no"] == rolls[0]["roll_no"] and not x["sudah"] and (x["dicek"], x["dari"]) == (1, 3)
    assert (await _keadaan(klien, d, so, p, t))["open_session"]["matched_count"] == 1, "komputer ikut naik"
    assert (await _cek(klien, d, sesi, rolls[1]["roll_no"], t, "qr"))["dicek"] == 2
    epc = {r["roll_no"]: r["epc"] for r in sesi["expected"]}
    await rps.scan_session(sesi["id"], [epc[rolls[2]["roll_no"]]], None, ["loading_check"], "device", "Alat C5")
    assert (await _keadaan(klien, d, so, p, t))["open_session"]["matched_count"] == 3
    ulang = await _cek(klien, d, sesi, epc[rolls[0]["roll_no"]], t)
    assert ulang["sudah"] and ulang["dicek"] == 3, "kode tag yang diketik mengenali roll yang sama, tidak dihitung dua kali"
    h = await _selesai(klien, d, sesi, t)
    assert h["result"] == "clean", h
    akhir = (await _keadaan(klien, d, so, p, t))["last_result"]
    assert akhir["cara"] == {"ketik": 1, "qr": 1, "alat": 1}, "tercatat dengan cara apa tiap roll dicek"
    assert (await pa.tekan(klien, d, p["id"]))["status"] == "berangkat"


async def test_roll_yang_salah_ditolak_dengan_sebabnya(klien, db, d):
    so, p, rolls, t, _k = await _truk(klien, db, d, "Cek Roll Salah")
    lain_so, lain_p, lain, _t, _k2 = await _truk(klien, db, d, "Cek Roll Truk Lain")
    sesi = await _mulai(klien, d, so, p, t)
    x = await _cek(klien, d, sesi, lain[0]["roll_no"], t, status=409)
    assert x["code"] == "BUKAN_ISI" and lain[0]["roll_no"] in x["message"] and lain_p["number"] in x["message"], x
    assert "tidak dikenal" in (await _cek(klien, d, sesi, "RL-TIDAK-ADA", t, status=409))["message"]
    di_rak = (await pa.rolls(db, await pa.barang(db, d, "Masih Di Rak", "woven")))[0]
    assert "tidak ada di surat jalan ini" in (await _cek(klien, d, sesi, di_rak["roll_no"], t, status=409))["message"]
    s = (await _keadaan(klien, d, so, p, t))["open_session"]
    assert s["matched_count"] == 0 and not s["extra"], "yang ditolak tidak mengotori hitungan"


async def test_cek_masih_berjalan_saat_berangkat(klien, db, d):
    """Penolakannya menyebut ceknya sendiri, bukan menyuruh mengeluarkan kirimannya; layar pengirimannya tahu ceknya sampai mana."""
    so, p, rolls, t, _k = await _truk(klien, db, d, "Cek Berjalan")
    sesi = await _mulai(klien, d, so, p, t)
    await _cek(klien, d, sesi, rolls[0]["roll_no"], t)
    x = await pa.tekan(klien, d, p["id"], status=409)
    m, = x["muatan"]
    assert m["kode"] == "CEK_BERJALAN" and "1 dari 2" in m["sebab"] and "eluarkan kirimannya" not in x["message"], x
    r = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h"][t])).json()
    assert r["muatan"][0]["cek"] == {"id": sesi["id"], "dicek": 1, "dari": 2}
    r = await klien.post(f"/api/outbound/loading-check/{sesi['id']}/cancel", headers=d["h"][t], json={"reason": "salah mulai"})
    assert r.status_code == 200, r.text
    assert (await pa.tekan(klien, d, p["id"]))["status"] == "berangkat"


async def test_roll_tanpa_tag_disebut_sejak_siap_dimuat(klien, db, d):
    """Aturannya tetap (sama dengan versi yang terpasang): tanpa tag tidak berangkat. Sebabnya tampil sebelum tombolnya ditekan."""
    so, p, rolls, t, k = await _truk(klien, db, d, "Tanpa Tag", tag=False)
    no = [r["roll_no"] for r in rolls]
    assert k["boleh"] and k["tanpa_tag"]["roll_ids"] and all(n in k["tanpa_tag"]["kalimat"] for n in no) and not any(r["bertag"] for r in k["rolls"])
    r = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h"][t])).json()
    assert sorted(r["muatan"][0]["tanpa_tag"]["roll_ids"]) == sorted(x["roll_id"] for x in rolls)
    assert not r["tombol"]["boleh"] and "belum bertag" in r["tombol"]["sebab"]
    x = await pa.tekan(klien, d, p["id"], status=409)
    assert x["muatan"][0]["kode"] == "BELUM_BERTAG" and sorted(x["muatan"][0]["roll_ids"]) == sorted(y["roll_id"] for y in rolls)
    h = {**d["h_log"]}
    from services import loading_check_service as lcs
    await lcs.override(so["id"], "tag habis, sudah dicocokkan", "Kepala Gudang", d["w"][t], "", None, p["id"])
    r = (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=h)).json()
    assert r["muatan"][0]["tanpa_tag"] is None and r["tombol"]["boleh"], r["tombol"]


async def test_soreang_dicek_sesudah_surat_terbit_sampai_berangkat(klien, db, d):
    """Barangnya naik truk sesudah suratnya terbit dan lewat gerbang: ceknya masih bisa, hasil yang belum cocok menahan Berangkat, isinya tetap."""
    so, p, rolls, t, _k = await _truk(klien, db, d, "Soreang Cek", gudang="soreang")
    p = await pa.tekan(klien, d, p["id"], tahap="surat_jalan")
    assert p["muatan"][0]["surat"]["berlaku"]
    s = await _keadaan(klien, d, so, p, t)
    assert [r["roll_no"] for r in s["rolls"]] == [r["roll_no"] for r in rolls], "isi surat jalannya tetap terbaca"
    sesi = await _mulai(klien, d, so, p, t)
    assert sesi["expected_count"] == 2
    await _cek(klien, d, sesi, rolls[0]["roll_no"], t)
    assert (await pa.tekan(klien, d, p["id"], status=409))["muatan"][0]["kode"] == "CEK_BERJALAN"
    await _selesai(klien, d, sesi, t)
    x = await pa.tekan(klien, d, p["id"], status=409)
    assert x["muatan"][0]["kode"] == "CEK_BELUM_COCOK", x
    gudang = (await db.sales_orders.find_one({"id": so["id"]})).get("loading_checks") or {}
    assert d["w"][t] not in gudang, "hasil sesudah terbit tidak mengubah yang dibaca gerbang"
    sesi = await _mulai(klien, d, so, p, t)
    for r in rolls:
        await _cek(klien, d, sesi, r["roll_no"], t)
    assert (await _selesai(klien, d, sesi, t))["result"] == "clean"
    assert (await pa.tekan(klien, d, p["id"]))["status"] == "berangkat"
    r = await klien.post(f"/api/outbound/so/{so['id']}/loading-check/start", headers=d["h"][t], params=_lingkup(d, p, t))
    assert r.status_code == 409, "sesudah berangkat tidak ada lagi yang dicek"


async def test_kalimat_cek_muat_tidak_bertentangan(klien, db, d):
    """Satu kalimat dari server, sesuai aturan gudangnya. Alat pintu yang mati tidak membuat cek muat wajib di gudang yang tidak mewajibkannya."""
    so, p, _rolls, t, _k = await _truk(klien, db, d, "Soreang Kalimat", gudang="soreang")
    s = await _keadaan(klien, d, so, p, t)
    assert not s["wajib_cek"] and s["gate_out_configured"] and "tidak wajib" in s["kalimat_cek"] and "Alat baca di pintu" in s["kalimat_cek"], s["kalimat_cek"]
    assert "WAJIB" not in s["gate_out_reason"]
    await db.warehouses.update_one({"id": d["w"][t]}, {"$set": {"loading_check_policy": "required"}})
    try:
        s = await _keadaan(klien, d, so, p, t)
        assert s["wajib_cek"] and "wajib" in s["kalimat_cek"] and "tidak wajib" not in s["kalimat_cek"]
        p = await pa.tekan(klien, d, p["id"], tahap="surat_jalan")      # yang wajib dicek saat naik truk, jadi ditagih saat Berangkat
        x = await pa.tekan(klien, d, p["id"], status=409)
        assert x["muatan"][0]["kode"] == "CEK_WAJIB", x
    finally:
        await db.warehouses.update_one({"id": d["w"][t]}, {"$unset": {"loading_check_policy": ""}})
    s = await _keadaan(klien, d, *(await _truk(klien, db, d, "Transit Kalimat"))[:2], "transit")
    assert "tidak wajib" in s["kalimat_cek"] and "pintu" not in s["kalimat_cek"]


async def test_gerbang_menyebut_nomor_surat_jalannya(klien, db, d):
    from services import gate_evaluator as ge
    so, p, rolls, t, _k = await _truk(klien, db, d, "Nomor Gerbang", gudang="soreang")
    p = await pa.tekan(klien, d, p["id"], tahap="surat_jalan")
    nomor = p["muatan"][0]["surat"]["nomor"]
    r = await db.inventory_rolls.find_one({"id": rolls[0]["roll_id"]}, {"_id": 0})
    v = await ge.evaluate("out", d["w"][t], r)
    assert v["result"] == "green" and f"surat jalan {nomor}" in v["reason"] and so["number"] in v["reason"], v
    assert v["movement"]["dokumen"] == f"{nomor}, pesanan {so['number']}" and v["movement"]["number"] == so["number"] and v["movement"]["id"] == so["id"]
    v = await ge.evaluate("out", d["w"]["woven"], r)
    assert v["code"] == "WRONG_WAREHOUSE" and nomor in v["reason"]


async def test_perangkat_bawaan_untuk_tiap_gudang(klien, db, d):
    """Gudang yang tiga huruf pertama kodenya sama (RCM-WOVEN, RCM-KNIT) masing-masing mendapat gerbangnya, dan yang dilewati disebut."""
    from services import rfid_service
    baru = []
    for kode in ("WH-RCMX-WOVEN", "WH-RCMX-KNIT"):
        wid = pa.uid("wh")
        await db.warehouses.insert_one({"id": wid, "code": kode, "name": f"Gudang {kode}", "active": True})
        baru.append(wid)
    h = await rfid_service.seed_default_devices("Uji")
    for wid in baru:
        assert sorted((x["type"], x["direction"]) for x in await db.rfid_devices.find({"warehouse_id": wid}).to_list(None)) == [("fixed_reader", "n/a"), ("gate", "in"), ("gate", "out")]
    kode = [x["code"] for x in await db.rfid_devices.find({"warehouse_id": {"$in": baru}}).to_list(None)]
    assert "GATE-RCMX-WOVEN-OUT" in kode and "GATE-RCMX-KNIT-IN" in kode and len(set(kode)) == 6
    per = {x["warehouse_id"]: x for x in h["gudang"]}
    assert per[baru[0]]["dibuat"] and not per[baru[0]]["sudah_ada"]
    assert await db.rfid_devices.count_documents({"warehouse_id": d["w"]["soreang"], "type": "gate", "direction": "out"}) == 1, "gerbang yang sudah ada tidak digandakan"
    h2 = await rfid_service.seed_default_devices("Uji")
    assert h2["created"] == 0 and all(x["sudah_ada"] and not x["dibuat"] for x in h2["gudang"])
