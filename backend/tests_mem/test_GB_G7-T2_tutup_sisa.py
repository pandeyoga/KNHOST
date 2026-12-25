"""G7-T2 butir 3 — Tutup sisa yang servernya mati di tengah, dan barang yang sudah diambil gudang punya jalan kembali ke rak.

Dulu Tutup sisa tidak menyimpan niatnya: mati sesudah tugas gudangnya ditutup = pesanan "Dikirim sebagian" yang sisanya tidak bisa
dikirim maupun ditutup sampai Admin melepas kuncinya. Bila nota penarikan koreksinya sudah terbit lalu kuncinya dilepas, barangnya
masih bisa dikirim: tagihannya sudah dikurangi, barangnya tetap keluar. Versi `kill -9` + MongoDB asli:
`scripts/uji_mati/tutup_sisa.py`."""
from __future__ import annotations

import importlib

import pytest

from test_BTP4_tutup_sisa import _kirim_sebagian, _so, _teks, _titipan, _tutup, siap  # noqa: F401
from test_GB_G1H_tutup_sisa import _batal, _dua, _od, _pesanan_khusus, _baris  # noqa: F401

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_da = importlib.import_module("tests_mem.test_GB_G6-B_dua_arah")
_g7t.ABAIKAN.add("order_work_locks")
mesin, dunia, _larik = _g7t.mesin, _da.dunia, getattr(_da, "_larik", None) or importlib.import_module("tests_mem.test_GB_G6-B_retur_koreksi")._larik
KSC = "ent_ksc"
pytestmark = pytest.mark.anyio
LUNAS = 11_100_000


async def _jalankan(mesin, kerja, k=0):
    """→ (status, teks); dimatikan tepat sebelum tulisan ke-`k` (0 = tidak)."""
    mesin.update(aktif=True, n=0, k=k)
    try:
        r = await kerja()
        return r.status_code, r.text
    except BaseException as exc:  # noqa: BLE001 — proses mati
        return 0, repr(exc)
    finally:
        mesin.update(aktif=False)


async def _keadaan(db, k) -> dict:
    oid = k["so"]["id"]
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    rolls = [r async for r in db.inventory_rolls.find({"id": {"$in": [k["r1"]["id"], k["r2"]["id"]]}}, {"_id": 0})]
    rolls.sort(key=lambda r: r["id"] != k["r1"]["id"])
    return {
        "pesanan": (so["status"], "saga_lock" in so, so["grand_total"], so.get("payment_status"), round(so.get("paid_total") or 0, 2),
                    len(so.get("payments") or []), so["items"][0]["base_quantity"], bool(so.get("closed_short"))),
        "tutup": {f: (so.get("closed_short") or {}).get(f) for f in ("grand_total_before", "grand_total_after", "remaining_value", "excess_to_deposit")},
        "permintaan": ((so.get("cancel_request") or {}).get("status"), [r["status"] for r in so.get("cancel_requests") or []]),
        "linimasa": len([e for e in so.get("timeline") or [] if e.get("event") == "remaining_closed"]),
        "tugas": sorted([(t["quantity"], t["status"], "saga_lock" in t) async for t in db.wms_tasks.find({"order_id": oid})]),
        "roll": [(r["status"], bool(r.get("reserved_ref")), r.get("bin_id"), (r.get("return_to_rack") or {}).get("from_bin_id")) for r in rolls],
        "mutasi_lepas": await db.inventory_movements.count_documents({"source_document": oid, "movement_type": "release_reservation"}),
        "titipan": await _titipan(db, k["cus"]),
    }


@pytest.mark.parametrize("ambil_sisa", [60.0, 0.0], ids=["sisanya sudah diambil", "sisanya masih di rak"])
async def test_mati_di_tiap_titik_lalu_diteruskan(klien, db, siap, monkeypatch, mesin, ambil_sisa):
    """Lunas di muka 100 m, 40 m terkirim: kelebihan Rp 6,66 jt jadi titipan, roll sisa bebas, permintaannya tercatat disetujui."""
    from services import niat

    async def siapkan():
        k = await _kirim_sebagian(klien, db, siap, monkeypatch, termin="CBD", bayar_awal=LUNAS, ambil_sisa=ambil_sisa)
        r = await _tutup(klien, siap["hs"], k["so"])
        assert r.status_code == 202, r.text
        return k

    def setujui(k):
        return lambda: klien.post(f"/api/sales-orders/{k['so']['id']}/cancel-request/decision", headers=siap["hf"],
                                  json={"decision": "approve", "note": "ok"})
    k = await siapkan()
    belum = await _keadaan(db, k)
    st, teks = await _jalankan(mesin, setujui(k))
    assert st == 200, teks
    utuh, banyak = await _keadaan(db, k), mesin["n"]
    assert utuh["pesanan"][0] == "shipped" and utuh["titipan"] == 6_660_000 and banyak >= 10
    assert utuh["roll"][1] == ("available", False, None if ambil_sisa else "bin_a", "bin_a" if ambil_sisa else None)
    rusak = []
    for n in range(1, banyak + 1):
        k = await siapkan()
        await _jalankan(mesin, setujui(k), n)
        await _g7t._tuakan(db)
        lama = (await _so(db, k["so"])).get("cancel_request") or {}
        if lama.get("deciding"):
            await db.sales_orders.update_one({"id": k["so"]["id"]}, {"$set": {"cancel_request.deciding.at": "2020-01-01T00:00:00+00:00"}})
        ringkas = await niat.sapu()
        sesudah = await _keadaan(db, k)
        st, teks = await _jalankan(mesin, setujui(k))   # orangnya menekan lagi
        akhir = await _keadaan(db, k)
        # tertutup lengkap tetapi putusannya belum tercatat: penyetuju menekan sekali lagi, tidak ada yang berjalan dua kali
        tinggal_dicatat = {**utuh, "permintaan": ("pending", [])}
        if sesudah not in (utuh, belum, tinggal_dicatat) or akhir != utuh or st != (200 if sesudah != utuh else 409):
            rusak.append((n, {f: (sesudah[f], akhir[f], utuh[f]) for f in utuh if not sesudah[f] == akhir[f] == utuh[f]}, st, teks[:140], ringkas["sisa"]))
    assert not rusak, f"{len(rusak)} dari {banyak} titik\n" + "\n".join(map(str, rusak))


# ── nota penarikannya sudah terbit, pesanannya belum tertutup ───────────────────────────────────────────────────────
async def _mati_sesudah_nota(klien, db, dunia, monkeypatch, di=None, harga=None):
    """Dua barang, 2 roll terkirim, harganya pernah dikoreksi; Tutup sisa mati tepat sesudah nota penarikannya terbit."""
    from services import so_close_remaining_service as scr
    t = await _da._dua_barang(klien, db, dunia, KSC, kirim=2)
    await _da.ubah_harga(t, harga or {0: 0.8, 1: 1.3})

    async def mati(*_a, **_k):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(*(di or (scr, "_tutup_tugas")), mati)
        with pytest.raises(KeyboardInterrupt):
            await _da.tutup_sisa(t)
    await db.order_work_locks.delete_many({})
    assert await db.credit_notes.find_one({"id": f"cn_ts_{t.oid}"})
    assert (await t.so())["status"] == "partially_shipped"
    return t


async def test_kuncinya_tidak_bisa_dilepas_sesudah_notanya_terbit(klien, db, dunia, monkeypatch):
    t = await _mati_sesudah_nota(klien, db, dunia, monkeypatch)
    lalu = "2020-01-01T00:00:00+00:00"
    await db.sales_orders.update_one({"id": t.oid}, {"$set": {"saga_lock.started_at": lalu}})
    jalur = f"/api/saga-locks/sales_orders/{t.oid}"
    r = await klien.post(f"{jalur}/release", headers=dunia["adm"], json={"reason": "servernya mati tadi pagi", "acknowledge_effects": True})
    assert r.status_code == 409 and "Lanjutkan" in r.text, r.text
    assert "saga_lock" in await t.so()
    r = await klien.post(f"{jalur}/resume", headers=dunia["adm"])
    assert r.status_code == 200, r.text
    await _tertutup(db, t)


@pytest.mark.parametrize("faktor, jenis", [(0.8, "debit_note"), (1.3, "credit_note")])
async def test_notanya_baru_tersimpan_belum_masuk_tagihan(klien, db, dunia, monkeypatch, faktor, jenis):
    """Ditemukan uji MongoDB asli: nota debit terhitung di nilai pesanan baru sesudah menjadi baris tagihan. Mati di antaranya dulu
    membuat hitungan ulangnya berselisih dan tutup sisanya berhenti selamanya."""
    from services import credit_note_service as cns, niat
    t = await _mati_sesudah_nota(klien, db, dunia, monkeypatch, (cns, "settle"), {0: faktor, 1: faktor})
    assert (await db.credit_notes.find_one({"id": f"cn_ts_{t.oid}"}))["kind"] == jenis
    await _g7t._tuakan(db)
    r = await niat.sapu()
    so = await t.so()
    assert so["status"] == "shipped" and "saga_lock" not in so, r["sisa"]
    assert (await db.credit_notes.find_one({"id": f"cn_ts_{t.oid}"}))["status"] == "posted"
    assert (so["closed_short"]["grand_total_before"], so["closed_short"]["remaining_value"]) == await _tanpa_mati(t)
    t.roll = {r: x for r, x in t.roll.items() if x["kirim"]}
    await _da.cocok(t)


async def test_pintu_kirim_menuntaskan_tutup_sisanya_dulu(klien, db, dunia, monkeypatch):
    """Belum 10 menit dan belum ada yang menekan Lanjutkan: menekan Kirim menuntaskan tutup sisanya, barangnya tidak jadi keluar."""
    from fastapi import HTTPException
    from services import shipment_service as shs
    t = await _mati_sesudah_nota(klien, db, dunia, monkeypatch)
    tugas = await db.wms_tasks.find_one({"order_id": t.oid, "status": {"$nin": ["dispatched", "cancelled"]}}, {"_id": 0})
    with pytest.raises(HTTPException) as e:
        await shs.dispatch_task({k: v for k, v in tugas.items() if k != "saga_lock"}, 1.0, "Gudang Uji")
    assert e.value.status_code in (400, 409)
    await _tertutup(db, t)


async def _tertutup(db, t):
    so = await t.so()
    assert so["status"] == "shipped" and so["closed_short"] and "saga_lock" not in so
    assert not await db.wms_tasks.find_one({"order_id": t.oid, "$or": [{"saga_lock": {"$exists": True}},
                                                                       {"status": {"$nin": ["dispatched", "cancelled"]}}]})
    assert await db.credit_notes.count_documents({"id": f"cn_ts_{t.oid}"}) == 1
    t.roll = {r: x for r, x in t.roll.items() if x["kirim"]}
    k = await _da.cocok(t)
    assert k["sisa"] == pytest.approx(800_000 * t.g)
    assert (so["closed_short"]["grand_total_before"], so["closed_short"]["remaining_value"]) == await _tanpa_mati(t)


async def _tanpa_mati(t):
    """Nilai sebelum ditutup = roll yang dipesan × harga berlaku, bukan nilai yang sudah dipotong nota penarikannya."""
    cs = (await t.so())["closed_short"]
    sebelum = cs["grand_total_after"] + cs["remaining_value"]
    assert cs["remaining_value"] > 0
    return pytest.approx(sebelum, abs=0.05), pytest.approx(cs["grand_total_before"] - cs["grand_total_after"], abs=0.05)


async def test_belum_menulis_apa_pun_lalu_ditolak_aturan(klien, db, siap, monkeypatch, mesin):
    """Diteruskan ketika sudah tidak boleh (faktur terbit di sela itu): kuncinya lepas, pesanannya utuh, bukan macet."""
    from services import niat
    k = await _kirim_sebagian(klien, db, siap, monkeypatch)
    for n in range(1, 40):
        await _jalankan(mesin, lambda: _tutup(klien, siap["hs"], k["so"]), n)
        if "saga_lock" in await db.sales_orders.find_one({"id": k["so"]["id"]}):
            break
    await db.tax_invoices.insert_one({"id": f"fkt_{k['so']['id']}", "number": "FKT-UJI", "order_id": k["so"]["id"], "entity_id": KSC,
                                      "status": "normal", "doc_kind": "faktur", "items": []})
    await _g7t._tuakan(db)
    await niat.sapu()
    kini = await _keadaan(db, k)
    assert kini["pesanan"][:2] == ("partially_shipped", False) and not any(kunci for *_, kunci in kini["tugas"]), kini
    assert kini["roll"][1][:2] == ("committed", True)


# ── batal satu barang pesanan khusus ────────────────────────────────────────────────────────────────────────────────
async def test_batal_barang_melepas_cadangan_potong(klien, db, siap, monkeypatch):
    """Sebagian barangnya panjang yang dicadangkan di roll yang belum dipotong: ikut lepas, rollnya bisa dijual lagi seluruhnya."""
    od, k, _a, b, roll, _tugas = await _dua(klien, db, siap, monkeypatch)
    sid, induk = k["so"]["id"], f"roll_induk_{k['so']['id'][-6:]}"
    pb = (await db.inventory_rolls.find_one({"id": roll}))["product_id"]
    lain = {"id": "rsv_lain", "ref": {"type": "sales_order", "id": "so_lain"}, "qty": 5.0, "status": "reserved"}
    await db.inventory_rolls.insert_one({
        "id": induk, "roll_no": induk[-6:], "product_id": pb, "warehouse_id": siap["wid"], "owner_entity_id": KSC, "status": "available",
        "length_remaining": 80.0, "unit": "meter", "length_reserved": 25.0,
        "length_reservations": [{"id": "rsv_1", "ref": {"type": "sales_order", "id": sid}, "qty": 20.0, "status": "committed"}, lain]})
    r = await _batal(klien, siap["h"], od, b)
    assert r.status_code == 200, r.text
    x = await db.inventory_rolls.find_one({"id": induk}, {"_id": 0})
    assert x["length_reservations"] == [lain] and x["length_reserved"] == 5.0
    mutasi = await db.inventory_movements.find({"source_document": sid, "movement_type": "release_reservation"}).to_list(None)
    assert sorted((m["roll_id"], m["quantity"]) for m in mutasi) == sorted([(roll, 54.68), (induk, 20.0)])
    saldo = await db.inventory_balances.find_one({"product_id": pb}, {"_id": 0})
    assert saldo["available_qty"] == round(54.68 + 80 - 5, 2), saldo
    assert (await _so(db, k["so"]))["line_cancellations"][0]["released_qty"] == 74.68


async def test_batal_barang_yang_sudah_diambil_kembali_ke_rak(klien, db, siap, monkeypatch):
    """Sudah diambil dari rak, belum dikirim: dulu ditolak ("biarkan gudang mengirim"). Kini rollnya masuk antrean Penempatan Rak."""
    od, k, _a, b, roll, tugas = await _dua(klien, db, siap, monkeypatch)
    await db.wms_tasks.update_one({"id": tugas}, {"$set": {"picked_qty": 54.68, "status": "packing", "scan_log": [
        {"id": "s1", "scan_type": "pick", "roll_id": roll, "actual_qty": 54.68}]}})
    await db.inventory_rolls.update_one({"id": roll}, {"$set": {"status": "picked", "bin_id": "bin_b", "bin_code": "B-1"}})
    r = await _batal(klien, siap["h"], od, b)
    assert r.status_code == 200, r.text
    x = await db.inventory_rolls.find_one({"id": roll}, {"_id": 0})
    assert (x["status"], x.get("reserved_ref"), x["bin_id"], x["return_to_rack"]["from_bin_id"]) == ("available", None, None, "bin_b")
    t = await db.wms_tasks.find_one({"id": tugas})
    assert t["status"] == "cancelled" and "dibatalkan" in t["cancel_reason"]
    assert [i["product_id"] for i in (await _so(db, k["so"]))["items"]] == [siap["pid"]]
    assert r.json()["sales_order_line"]["returned_to_rack"] == 1
    assert (await _od(db, od))["shipping_progress"]["remaining_qty"] == 69.36
