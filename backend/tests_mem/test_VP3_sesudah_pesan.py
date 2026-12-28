"""VP-3 — sesudah pesanan jadi: ubah pesanan, tawaran versi lain, persetujuan yang dicabut, tugas gudang, surat jalan, dan cetakan.

Contoh hitungan: versi 1 = 80 meter, versi 2 = 45 meter, toko memesan 100 meter → bagi kiriman: 80 dicadangkan, 20 menunggu versi 1.

    python -m pytest backend/tests_mem/test_VP3_sesudah_pesan.py -n 0 -q
"""
from __future__ import annotations

import pytest

import pembantu_kirim as pk
from pembantu_kirim import KSC, ambil_semua, konfirmasi, so_kini, tugas
from pembantu_vp3 import PEMASOK, SETUJU, isi, pegang, warna_dunia

pytestmark = pytest.mark.anyio
ALASAN = {"reason": "Warnanya terlalu beda di toko"}


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _pesan(klien, db, d, *items, **kw):
    r = await pk.buat(klien, d, list(items), **kw)
    assert r.status_code == 200, r.text
    return await so_kini(db, r.json()["id"])


async def _campur(klien, db, d, a, qty=100, **kw):
    return await _pesan(klien, db, d, (a, qty), versi_choice="approved_mix", versi_approval=SETUJU, **kw)


async def _ubah(klien, h, sid, jalan="changes", status=200, **body):
    r = await klien.post(f"/api/sales-orders/{sid}/{jalan}", headers=h, json=body)
    assert r.status_code == status, r.text
    assert not any(n in r.text for n in PEMASOK), r.text
    return r.json() if status == 200 else r.json()["detail"]


def _aksi(j):
    return {x["product_id"]: x["action"] for x in j["lines"]}


# ── ubah pesanan ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pindah_versi_wajib_menyebut_orang_toko(klien, db, d):
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _pesan(klien, db, d, (a, 40))
    ganti = {"lines": [{"product_id": a, "replace_with": b}]}
    for jalan in ("change-preview", "changes", "changes"):
        g = await _ubah(klien, d["h_sales"], o["id"], jalan, 409, **ganti)
        assert g["code"] == "VERSI_PERLU_SETUJU" and g["can_record"] and "versi 1 ke versi 2" in g["message"]
    assert isi(await so_kini(db, o["id"])) == [(a, 40, 40, 0)]
    p = await _ubah(klien, d["h_sales"], o["id"], "change-preview", **ganti, versi_approval=SETUJU)
    (x,) = p["lines"]
    assert "(versi 1)" in x["product_name"] and "(versi 2)" in x["to_product_name"], "dampaknya menyebut versinya, karena namanya sama"
    assert {s["product_name"][-9:] for s in p["stock"]["lines"]} == {"(versi 1)", "(versi 2)"}
    j = await _ubah(klien, d["h_sales"], o["id"], **ganti, versi_approval=SETUJU)
    assert j["status"] == "auto_applied" and _aksi(j) == {a: "ganti"}
    o = await so_kini(db, o["id"])
    assert isi(o) == [(b, 40, 40, 0)] and await pegang(db, o["id"]) == {b: 40} and o["items"][0]["versi_warna"] == 2
    (s,) = o["versi_approvals"]
    assert (s["jenis"], s["versi"], s["approved_by"], s["source"]) == ("ganti", [1, 2], SETUJU["approved_by"], "ubah_pesanan")
    g = await _ubah(klien, d["h_sales"], o["id"], status=409, add_items=[{"product_id": a, "quantity": 10}])
    assert g["code"] == "VERSI_PERLU_SETUJU", "setuju diganti bukan setuju dicampur"


async def test_menambah_versi_lain_dan_memindah_jumlah(klien, db, d):
    a, b = await warna_dunia(db, d, v1=[40, 20], v2=[20, 25])
    (lain,) = await warna_dunia(db, d, nama="Katun Lain", v1=80)
    o = await _pesan(klien, db, d, (a, 60))
    assert (await _ubah(klien, d["h_sales"], o["id"], "change-preview", add_items=[{"product_id": lain, "quantity": 5}]))["changes_value"]
    pindah = {"lines": [{"product_id": a, "quantity": 40}], "add_items": [{"product_id": b, "quantity": 20}]}
    assert (await _ubah(klien, d["h_sales"], o["id"], status=409, **pindah))["code"] == "VERSI_PERLU_SETUJU"
    j = await _ubah(klien, d["h_sales"], o["id"], **pindah, versi_approval=SETUJU)
    assert j["status"] == "auto_applied" and set(_aksi(j).values()) == {"pindah_versi"}, "nilai pesanan tetap: tidak menunggu siapa pun"
    o = await so_kini(db, o["id"])
    assert isi(o) == [(a, 40, 40, 0), (b, 20, 20, 0)] and [s["jenis"] for s in o["versi_approvals"]] == ["campur"]
    assert [i["versi_warna"] for i in o["items"]] == [1, 2]
    # susunan versinya sudah disetujui: mengubah jumlah tidak menanyakan lagi
    assert (await _ubah(klien, d["h_sales"], o["id"], "change-preview", lines=[{"product_id": a, "quantity": 45}]))["changes_value"]


async def test_persetujuan_ikut_tersimpan_saat_manajer_menyetujui_nilainya(klien, db, d):
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _pesan(klien, db, d, (a, 60))
    j = await _ubah(klien, d["h_sales"], o["id"], add_items=[{"product_id": b, "quantity": 30}], versi_approval=SETUJU)
    assert j["status"] == "pending_approval" and not (await so_kini(db, o["id"])).get("versi_approvals")
    r = await klien.post(f"/api/amendments/{j['id']}/decision", headers=d["adm"], json={"action": "approve", "note": "ok"})
    assert r.status_code == 200, r.text
    o = await so_kini(db, o["id"])
    assert isi(o) == [(a, 60, 60, 0), (b, 30, 30, 0)] and o["versi_approvals"][0]["by"] == d["sales"]["name"]


# ── sisa yang menunggu ──────────────────────────────────────────────────────────────────────────────────────────────
async def _versi(klien, h, sid):
    r = await klien.get(f"/api/sales-orders/{sid}/versi", headers=h)
    assert r.status_code == 200, r.text
    assert not any(n in r.text for n in PEMASOK) and "sup_" not in r.text
    return r.json()


async def _tawar(klien, h, sid, a, b, status=200, **kw):
    r = await klien.post(f"/api/sales-orders/{sid}/versi-approval", headers=h, json={"product_id": a, "to_product_id": b, **SETUJU, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def test_sisa_yang_menunggu_bisa_ditawarkan_versi_lain(klien, db, d):
    a, b = await warna_dunia(db, d, v1=80, v2=15)
    o = await _pesan(klien, db, d, (a, 100), versi_choice="split")
    v = await _versi(klien, d["h_sales"], o["id"])
    (w,) = v["waiting"]
    assert (w["product_id"], w["versi"], w["qty"], [(x["product_id"], x["versi"], x["siap"]) for x in w["others"]]) == (a, 1, 20, [(b, 2, 15)])
    assert "20 meter menunggu versi 1" in w["text"] and "Versi 2 ada 15 meter" in w["text"] and not v["locked"]
    await _tawar(klien, d["h_sales"], o["id"], a, b, 400, approved_by="x")
    j = await _tawar(klien, d["h_sales"], o["id"], a, b)
    assert (j["status"], j["qty"]) == ("berlaku", 15)
    o = await so_kini(db, o["id"])
    assert isi(o) == [(a, 85, 80, 5), (b, 15, 15, 0)] and o["versi_approvals"][0]["jenis"] == "campur" and o["total_amount"] == 1_000_000
    await _tawar(klien, d["h_sales"], o["id"], a, b, 409)      # versi 2 sudah habis
    assert (await _versi(klien, d["h_sales"], o["id"]))["waiting"] == []


async def test_seluruh_baris_menunggu_diganti_bukan_dicampur(klien, db, d):
    a, b = await warna_dunia(db, d, v1=10, v2=45)
    o = await _pesan(klien, db, d, (a, 30), versi_choice="wait")
    await _tawar(klien, d["h_sales"], o["id"], a, b)
    o = await so_kini(db, o["id"])
    assert isi(o) == [(b, 30, 30, 0)] and o["versi_approvals"][0]["jenis"] == "ganti"


async def test_versi_lain_datang_sales_dikabari_sekali(klien, db, d):
    from services.pembagian import bagikan
    a, b = await warna_dunia(db, d, v1=80, v2=0)
    o = await _pesan(klien, db, d, (a, 100), allow_backorder=True)
    r = await db.inventory_rolls.find_one({"product_id": a})
    await db.inventory_rolls.insert_one({**{k: v for k, v in r.items() if k not in ("_id", "reserved_ref", "rfid_tag_id")}, "id": pk.uid("roll"), "roll_no": pk.uid("R"),
                                         "product_id": b, "status": "available", "length_remaining": 30.0})
    for _ in range(2):
        await bagikan([(KSC, b)])
    n = [x async for x in db.notifications.find({"doc_id": o["id"], "type": "backorder_ready"})] or [
        x async for x in db.notifications.find({"doc_id": o["id"], "notif_type": "backorder_ready"})]
    n = [x for x in n if x.get("recipient_user") == d["sales"]["id"]]
    assert len(n) == 1 and "versi 1" in n[0]["body"] and "Tawarkan versi 2" in n[0]["body"] and "30 meter" in n[0]["body"], n
    assert await pegang(db, o["id"]) == {a: 80}


# ── persetujuan dicabut ─────────────────────────────────────────────────────────────────────────────────────────────
async def _cabut(klien, h, o, status=200, **kw):
    r = await klien.post(f"/api/sales-orders/{o['id']}/versi-approval/{o['versi_approvals'][0]['id']}/cabut", headers=h, json={**ALASAN, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def test_dicabut_sebelum_disiapkan_menjadi_satu_versi_lagi(klien, db, d):
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _campur(klien, db, d, a)
    assert isi(o) == [(a, 80, 80, 0), (b, 20, 20, 0)]
    await _cabut(klien, d["h_sales"], o, 400, reason=" ")
    j = await _cabut(klien, d["h_sales"], o)
    assert j["status"] == "berlaku" and "pindah ke versi 1: 20 meter masih menunggu" in j["message"], j
    o = await so_kini(db, o["id"])
    assert isi(o) == [(a, 100, 80, 20)] and await pegang(db, o["id"]) == {a: 80} and o["total_amount"] == 1_000_000
    s = o["versi_approvals"][0]["dicabut"]
    assert (s["reason"], s["pertahankan"], s["by"]) == (ALASAN["reason"], a, d["sales"]["name"])
    assert (await _cabut(klien, d["h_sales"], o))["status"] == "berlaku", "tekanan kedua tidak mengubah apa pun"
    assert isi(await so_kini(db, o["id"])) == [(a, 100, 80, 20)]
    from services.versi_warna import periksa_data
    assert not [x for x in await periksa_data() if o["number"] in x]


async def test_dicabut_saat_pesanannya_baru_saja_dilepas_dibaca_ulang_sendiri(klien, db, d, monkeypatch):
    """Statusnya ditulis orang lain tepat sebelum barisnya disusun ulang ("pesanan berubah"): server membaca ulang, orangnya tidak disuruh menekan lagi."""
    from services import permintaan_perubahan_service as pps
    asli, kali = pps.ajukan, []

    async def sela(order, *isi_, **kw):
        kali.append(1)
        if len(kali) <= sela.berapa:
            raise pps.tolak(pps.PESAN_BERUBAH, "pesanan_berubah", 409)
        return await asli(order, *isi_, **kw)
    monkeypatch.setattr(pps, "ajukan", sela)
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _campur(klien, db, d, a)
    sela.berapa = 1
    assert (await _cabut(klien, d["h_sales"], o))["status"] == "berlaku" and isi(await so_kini(db, o["id"])) == [(a, 100, 80, 20)]
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _campur(klien, db, d, a)
    kali.clear()
    sela.berapa = 99                                   # terus berubah: berhenti, versinya ditahan, langkahnya tertulis
    j = await _cabut(klien, d["h_sales"], o)
    assert j["status"] == "tertahan" and "Satukan versi" in j["message"] and len(kali) <= 4, (j, len(kali))
    sela.berapa = 0
    assert (await _cabut(klien, d["h_sales"], await so_kini(db, o["id"])))["status"] == "berlaku"


async def test_toko_yang_menolak_tidak_ditanya_lagi_lewat_kabar(klien, db, d):
    """Versi yang dilepas karena toko tidak jadi setuju bebas lagi: salesnya tidak disuruh menanyakan versi yang baru saja ditolak."""
    from services.pembagian import bagikan
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _campur(klien, db, d, a)
    await _cabut(klien, d["h_sales"], o)
    await bagikan([(KSC, b)])
    assert not await db.notifications.count_documents({"title": f"Versi lain sudah ada: {o['number']}"})


async def test_dicabut_memilih_versi_yang_dipertahankan(klien, db, d):
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _campur(klien, db, d, a)
    await _cabut(klien, d["h_sales"], o, 400, keep_product_id="prd_lain")
    await _cabut(klien, d["h_sales"], o, keep_product_id=b)
    assert isi(await so_kini(db, o["id"])) == [(b, 100, 45, 55)]


async def test_dicabut_sesudah_disiapkan_versinya_ditahan_di_surat_jalan(klien, db, d):
    from fastapi import HTTPException
    from services import shipment_service as shs, versi_warna
    a, b = await warna_dunia(db, d, v1=80, v2=[20, 25])
    o = await _campur(klien, db, d, a)
    await konfirmasi(klien, d, o["id"])
    r = await klien.get("/api/outbound/tasks", headers=d["h_gdg"], params={"cari": o["number"], "limit": 50})
    t = {x["product_id"]: x for x in r.json() if x["order_id"] == o["id"]}
    assert t[b]["versi_warna"]["nomor"] == 2 and SETUJU["approved_by"] in t[b]["versi_warna"]["text"] and t[b]["product_name"].endswith("(versi 2)")
    for saring in ({"jenis": "keluar"}, {}):      # daftar di HP gudang: dua tugas bernama sama harus bisa dibedakan
        r = await klien.get("/api/wms/tasks", headers=d["h_gdg"], params=saring)
        hp = {x["product_id"]: x for x in r.json() if x.get("order_id") == o["id"]}
        assert [hp[p]["product_name"][-9:] for p in (a, b)] == ["(versi 1)", "(versi 2)"] and hp[b]["versi_warna"]["nomor"] == 2, saring
    await ambil_semua(klien, db, d, o["id"])
    j = await _cabut(klien, d["h_sales"], o)
    assert j["status"] == "tertahan" and "Tutup sisa" in j["message"], j
    o = await so_kini(db, o["id"])
    assert isi(o)[1][0] == b, "barisnya belum berubah karena barangnya sudah disiapkan"
    with pytest.raises(HTTPException) as e:
        await versi_warna.pastikan_kirim(o["id"], [b])
    assert e.value.detail["code"] == "VERSI_DITAHAN" and "versi 2" in e.value.detail["message"]
    per = {x["product_id"]: x for x in await tugas(db, o["id"])}
    for _ in range(2):
        with pytest.raises(HTTPException) as e:
            await shs.dispatch_task(per[b], None, "Gudang Uji")
        assert e.value.status_code == 409 and e.value.detail["code"] == "VERSI_DITAHAN"
    assert not [s for s in await pk.sj(db, o["id"])]
    await shs.dispatch_task(per[a], None, "Gudang Uji")          # versi yang dipertahankan tetap berangkat
    assert [s["product_id"] for s in await pk.sj(db, o["id"])] == [a]
    r = await klien.get("/api/outbound/tasks", headers=d["h_gdg"], params={"cari": o["number"], "limit": 50})
    assert next(x for x in r.json() if x["id"] == per[b]["id"])["versi_warna"]["tertahan"] is True
    v = await _versi(klien, d["h_sales"], o["id"])
    assert v["held"] and v["held"][0]["approval_id"] == o["versi_approvals"][0]["id"]
    assert "Versi 2 tidak bisa dikirim. Kirim versi 1 dulu, tekan Tutup sisa" in v["held"][0]["text"], "langkahnya tetap tertulis sesudah halamannya dimuat ulang"
    # toko akhirnya mau: dicatat lagi, lalu boleh berangkat
    j = await _tawar(klien, d["h_sales"], o["id"], b, "")
    assert j["status"] == "tercatat"
    await shs.dispatch_task(await db.wms_tasks.find_one({"id": per[b]["id"]}, {"_id": 0}), None, "Gudang Uji")
    r = await klien.post(f"/api/sales-orders/{o['id']}/versi-approval/{(await so_kini(db, o['id']))['versi_approvals'][1]['id']}/cabut", headers=d["h_sales"], json=ALASAN)
    assert r.status_code == 409 and "retur" in r.json()["detail"]


async def test_persetujuan_ganti_tidak_dicabut_dan_orang_lain_tidak_boleh(klien, db, d, akun, sesi, peran_tanpa_acuan):
    a, b = await warna_dunia(db, d, v1=10, v2=45)
    o = await _pesan(klien, db, d, (a, 30), versi_choice="wait")
    await _tawar(klien, d["h_sales"], o["id"], a, b)
    o = await so_kini(db, o["id"])
    await _cabut(klien, d["h_sales"], o, 409)
    await _cabut(klien, d["h_sales2"], o, 403)
    x = await sesi(await akun(await peran_tanpa_acuan({"order": ["view"]})))
    assert (await klien.post(f"/api/sales-orders/{o['id']}/versi-approval", headers=x, json={"product_id": a, "to_product_id": b, **SETUJU})).status_code == 403


# ── cetakan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _html(klien, h, jenis, sid):
    r = await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})
    assert r.status_code == 200, (jenis, r.text[:300])
    return r.text


async def test_cetakan_membedakan_versi_hanya_bila_tercampur(klien, db, d):
    a, b = await warna_dunia(db, d, nama="Katun Cetak", v1=80, v2=[20, 25])
    satu = await _pesan(klien, db, d, ((await warna_dunia(db, d, nama="Katun Tunggal", v1=10, v2=10))[1], 10))
    dua = await _campur(klien, db, d, a, 100)
    for o in (satu, dua):
        await konfirmasi(klien, d, o["id"])
    for jenis in ("sales_order", "picking_list", "invoice", "delivery_note"):
        assert "(versi" not in await _html(klien, d["adm"], jenis, satu["id"]), jenis
        t = await _html(klien, d["adm"], jenis, dua["id"])
        assert "(versi 1)" in t and "(versi 2)" in t, jenis
        assert not any(n in t for n in PEMASOK), jenis
    for jenis in ("sales_order", "picking_list"):
        assert SETUJU["approved_by"] in await _html(klien, d["adm"], jenis, dua["id"]), jenis
    await ambil_semua(klien, db, d, dua["id"])
    from services import shipment_service as shs
    for t in await tugas(db, dua["id"]):
        await shs.dispatch_task(t, None, "Gudang Uji")
    for s in await pk.sj(db, dua["id"]):
        t = await _html(klien, d["adm"], "shipment", s["id"])
        assert "(versi " in t and SETUJU["approved_by"] in t


# ── data ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pemeriksa_data_menemukan_campuran_tanpa_persetujuan(klien, db, d):
    from services.versi_warna import periksa_data
    a, b = await warna_dunia(db, d, v1=80, v2=45)
    o = await _campur(klien, db, d, a)
    assert not [x for x in await periksa_data() if o["number"] in x]
    await db.sales_orders.update_one({"id": o["id"]}, {"$unset": {"versi_approvals": ""}})
    assert [x for x in await periksa_data() if o["number"] in x and "tanpa persetujuan toko" in x]
    await db.sales_orders.update_one({"id": o["id"]}, {"$set": {"status": "cancelled"}})
    assert not [x for x in await periksa_data() if o["number"] in x]
