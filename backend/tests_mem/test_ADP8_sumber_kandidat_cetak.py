"""ADAPTASI P5 — daftar Cetak & Verifikasi: tiap roll kandidat membawa dokumen asalnya
(`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.6; rencana Task 8).

`GET /rfid/untagged-rolls` dan `GET /rfid/print-candidates` menambah `source_key` (bentuk `source` yang diterima
pratinjau/job cetak: `po:<id>`, `manual_receipt:<id>`, `reg:<sesi>`, `grn:<tugas>`, `cut:<induk>`, `""`) dan
`source_label` (nomor dokumen dari resolver yang SAMA dengan pratinjau/job — `rfid_print_plan.source_labels`).

    python -m pytest backend/tests_mem/test_ADP8_sumber_kandidat_cetak.py -n 0 -q
"""
from __future__ import annotations

import uuid
from typing import Any, Dict

import pytest

from pembantu_prn import gudang, larik_tapis, printer, roll, uid

KSC = "ent_ksc"
PT_BMM = "ent_kanda"


@pytest.fixture(autouse=True)
def _larik():
    with larik_tapis():
        yield


async def _tag(db, r: Dict[str, Any], status: str = "pending_print") -> None:
    """Tag hidup tanpa bukti chip (meniru `encode_tag`) → roll masuk daftar "tag belum dicetak"."""
    tid = uid("rtag")
    epc = ("E2" + uuid.uuid4().hex[:22]).upper()
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": status, "roll_id": r["id"],
                                   "owner_entity_id": r["owner_entity_id"], "warehouse_id": r["warehouse_id"],
                                   "encoded_at": "2026-12-20T01:00:00+00:00", "label_pending": True})
    await db.inventory_rolls.update_one(
        {"id": r["id"]}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc, "tracking_mode": "rfid"}})


async def _dokumen(db) -> Dict[str, Any]:
    """Satu roll per jenis asal + roll tanpa dokumen, di satu gudang PT KSC."""
    wh = await gudang(db)
    po, bmm, ses, tsk = uid("po"), uid("bmm"), uid("ses"), uid("tsk")
    n = uuid.uuid4().hex[:4].upper()                                      # nomor dokumen ber-indeks unik
    no_po, no_bmm, no_reg = f"PO-ADP8-{n}", f"BMM-2612-{n}", f"REG-ADP8-{n}"
    await db.purchase_orders.insert_one({"id": po, "po_number": no_po, "entity_id": KSC})
    await db.manual_receipts.insert_one({"id": bmm, "number": no_bmm, "entity_id": KSC, "status": "posted"})
    await db.cycle_count_sessions.insert_one({"id": ses, "number": no_reg})
    await db.wms_tasks.insert_one({"id": tsk, "po_number": "", "product_name": "LILYSA LOKAL"})
    induk = await roll(db, wh, KSC, roll_no=f"RL-ADP8-INDUK-{n}", po_id=po)
    await _tag(db, induk, "active")
    await db.rfid_tags.update_one({"roll_id": induk["id"]}, {"$set": {"last_seen_at": "2026-12-20T02:00:00+00:00"}})
    R = {
        "po": await roll(db, wh, KSC, po_id=po, po_number=no_po, grn_task_id=uid("tsk"),
                         acquired={"via": "inbound", "ref_id": po}),
        "bmm": await roll(db, wh, KSC, acquired={"via": "manual_receipt", "ref_id": bmm},
                          manual_receipt={"number": no_bmm}),
        "reg": await roll(db, wh, KSC, registration={"session_id": ses, "line_id": uid("ln")},
                          acquired={"via": "initial_registration", "ref_id": ses}),
        "grn": await roll(db, wh, KSC, grn_task_id=tsk, acquired={"via": "inbound", "ref_id": tsk}),
        # potongan menyalin field induk (termasuk po_id) — asalnya = potongan roll induk itu
        "cut": await roll(db, wh, KSC, parent_roll_id=induk["id"], po_id=po, acquired={"via": "inbound", "ref_id": po}),
        "tanpa": await roll(db, wh, KSC, acquired={"via": "initial", "ref_id": "seed"}),
    }
    want = {"po": (f"po:{po}", no_po), "bmm": (f"manual_receipt:{bmm}", no_bmm),
            "reg": (f"reg:{ses}", f"Opname {no_reg}"), "grn": (f"grn:{tsk}", "Penerimaan LILYSA LOKAL"),
            "cut": (f"cut:{induk['id']}", f"Potong {induk['roll_no']}"), "tanpa": ("", "")}
    return {"wh": wh, "R": R, "want": want}


async def test_roll_tanpa_tag_membawa_dokumen_asal(db, klien, kepala_admin):
    from services import rfid_print_plan as plan
    d = await _dokumen(db)
    r = await klien.get("/api/rfid/untagged-rolls", headers=kepala_admin, params={"warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    got = {x["id"]: x for x in r.json()["rolls"]}
    assert set(got) == {x["id"] for x in d["R"].values()}               # induk ber-tag tidak ikut
    for k, x in d["R"].items():
        row = got[x["id"]]
        assert (row["source_key"], row["source_label"]) == d["want"][k], k
        # kunci = `source` yang dimengerti resolver pratinjau/job: roll itu termasuk roll dokumennya
        if row["source_key"]:
            assert x["id"] in [y["id"] for y in await plan.document_rolls(row["source_key"], [KSC])], k
    # bentuk lama tetap (layar HP gudang & encode otomatis memakai daftar yang sama)
    lama = {"id", "roll_no", "product_id", "sku", "product_name", "lot", "length_remaining", "unit"}
    assert lama <= set(got[d["R"]["po"]["id"]])


async def test_tag_belum_dicetak_membawa_dokumen_asal(db, klien, kepala_admin):
    d = await _dokumen(db)
    for k in ("po", "bmm"):
        await _tag(db, d["R"][k])
    r = await klien.get("/api/rfid/print-candidates", headers=kepala_admin, params={"warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    got = {x["id"]: x for x in r.json()["rolls"]}
    assert set(got) == {d["R"]["po"]["id"], d["R"]["bmm"]["id"]}
    for k in ("po", "bmm"):
        row = got[d["R"][k]["id"]]
        assert (row["source_key"], row["source_label"]) == d["want"][k], k
        assert row["print_state"] == "tag_belum_chip"


async def test_label_massal_sama_dengan_label_satuan(db):
    """Satu resolver: label massal (daftar) = label satuan (pratinjau / job cetak), termasuk kode tetap & tak dikenal."""
    from services import rfid_print_plan as plan
    d = await _dokumen(db)
    keys = [k for k, _ in d["want"].values()] + ["rfid_screen", "retag", "tidak_dikenal:1", f"po:{uid('po')}", ""]
    massal = await plan.source_labels(keys)
    assert massal == {k: await plan.source_label(k) for k in keys}
    assert massal["rfid_screen"] == "Tag RFID › Cetak & Verifikasi" and massal["tidak_dikenal:1"] == ""


async def test_label_tanpa_awalan_ganda_dan_nomor_kosong(db):
    """Tindak lanjut tinjauan P5 — awalan tidak digandakan ("PO-2026-0456", bukan "PO PO-2026-0456"); nomor tanpa
    awalan tetap diberi jenisnya ("PO 4500123"); dokumen bernomor kosong / tidak ditemukan TIDAK tampil "PO" polos."""
    from services import rfid_print_plan as plan
    n = uuid.uuid4().hex[:4].upper()
    po_a, po_b, po_c, lot, tsk, bmm = (uid(x) for x in ("po", "po", "po", "lot", "tsk", "bmm"))
    await db.purchase_orders.insert_one({"id": po_a, "po_number": f"PO-ADP8-{n}"})
    await db.purchase_orders.insert_one({"id": po_b, "po_number": f"4500{n}"})
    await db.purchase_orders.insert_one({"id": po_c, "po_number": ""})
    await db.inventory_lots.insert_one({"id": lot, "lot_number": f"KSC/LOT-2612-{n}"})
    await db.wms_tasks.insert_one({"id": tsk, "po_number": f"KSC/PO-2612-{n}", "product_name": "LILYSA"})
    got = await plan.source_labels([f"po:{po_a}", f"po:{po_b}", f"po:{po_c}", f"po:{uid('po')}", f"lot:{lot}",
                                    f"grn:{tsk}", f"manual_receipt:{bmm}", f"grn:{uid('tsk')}"])
    assert list(got.values()) == [f"PO-ADP8-{n}", f"PO 4500{n}", "PO tanpa nomor", "PO tanpa nomor",
                                  f"KSC/LOT-2612-{n}", f"Penerimaan KSC/PO-2612-{n} · LILYSA",
                                  "Barang Masuk Manual tanpa nomor", "Penerimaan tanpa nomor"]


async def test_dua_penerimaan_tanpa_po_produk_sama_dua_kunci(db, klien, kepala_admin):
    """Dua tugas penerimaan tanpa PO untuk produk yang sama: label sama, KUNCI berbeda → layar tetap dua kelompok."""
    wh = await gudang(db)
    t1, t2 = uid("tsk"), uid("tsk")
    for t in (t1, t2):
        await db.wms_tasks.insert_one({"id": t, "po_number": "", "product_name": "KATUN SAMA"})
    a = await roll(db, wh, KSC, grn_task_id=t1, acquired={"via": "inbound", "ref_id": t1})
    b = await roll(db, wh, KSC, grn_task_id=t2, acquired={"via": "inbound", "ref_id": t2})
    r = await klien.get("/api/rfid/untagged-rolls", headers=kepala_admin, params={"warehouse_id": wh})
    got = {x["id"]: x for x in r.json()["rolls"]}
    assert (got[a["id"]]["source_key"], got[b["id"]]["source_key"]) == (f"grn:{t1}", f"grn:{t2}")
    assert got[a["id"]]["source_label"] == got[b["id"]]["source_label"] == "Penerimaan KATUN SAMA"


async def test_job_dari_layar_cetak_berasal_dokumen(db, klien, kepala_admin):
    """Layar Cetak & Verifikasi mengirim `source` = kunci dokumen bila semua roll terpilih satu dokumen: pratinjau &
    job memakai `roll_ids` pilihan (bukan seluruh dokumen, urutan pilihan) dan berlabel nomor dokumen; job ditemukan
    dari dokumennya (`/rfid/print-jobs?source=` — tombol "Cetak label RFID" di layar BMM)."""
    wh = await gudang(db)
    bmm, no = uid("bmm"), f"BMM-2612-{uuid.uuid4().hex[:4].upper()}"
    await db.manual_receipts.insert_one({"id": bmm, "number": no, "entity_id": KSC, "status": "posted"})
    rs = [await roll(db, wh, KSC, roll_no=f"RL-ADP8-B{i}", acquired={"via": "manual_receipt", "ref_id": bmm})
          for i in range(3)]
    pilih = [rs[2]["id"], rs[0]["id"]]                                    # dua dari tiga, urutan pilihan
    p = (await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin,
                          json={"roll_ids": pilih, "source": f"manual_receipt:{bmm}"})).json()
    assert p["source_label"] == no and p["print_roll_ids"] == pilih and p["can_create"] is True
    c = await klien.post("/api/rfid/print-jobs", headers=kepala_admin,
                         json={"roll_ids": p["print_roll_ids"], "kind": "rfid_tag", "source": f"manual_receipt:{bmm}"})
    assert c.status_code == 200, c.text
    job = c.json()
    assert (job["source"], job["source_label"], job["item_count"]) == (f"manual_receipt:{bmm}", no, 2)
    lst = (await klien.get("/api/rfid/print-jobs", headers=kepala_admin,
                           params={"source": f"manual_receipt:{bmm}", "kind": "rfid_tag", "limit": 1})).json()
    assert [j["id"] for j in lst["jobs"]] == [job["id"]]


# ── roll dari posting BMM sungguhan (Task 1) ─────────────────────────────────────────────────────────────────────
async def test_roll_bmm_sungguhan_membawa_nomor_bmm(db, klien, kepala_admin, sesi):
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": True, "scope_type": "entity", "scope_id": PT_BMM,
        "reason": "uji sumber kandidat cetak"}]})
    assert r.status_code == 200, r.text
    h = await sesi("admin@kainnusantara.id", entitas=PT_BMM)
    wh = {"id": uid("wh"), "code": f"ADP8-{uuid.uuid4().hex[:4]}", "name": "Gudang Uji ADP8", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True, "zones": []}
    await db.warehouses.insert_one(dict(wh))
    pid = f"prod_adp8_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "yard",
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    body = {"warehouse_id": wh["id"], "supplier_name": "CV Uji", "note": "uji ADP8",
            "lines": [{"product_id": pid, "lot": "LOT 8", "grade": "A", "unit": "yard", "lengths": [50, 40]}]}
    r = await klien.post("/api/inventory/manual-receipts", headers=h, json=body)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/inventory/manual-receipts/{r.json()['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    doc = r.json()
    u = await klien.get("/api/rfid/untagged-rolls", headers=h, params={"warehouse_id": wh["id"]})
    assert u.status_code == 200, u.text
    rows = {x["id"]: x for x in u.json()["rolls"]}
    assert set(rows) == set(doc["roll_ids"]) and len(rows) == 2
    for rid in doc["roll_ids"]:
        assert rows[rid]["source_key"] == f"manual_receipt:{doc['id']}"
        assert rows[rid]["source_label"] == doc["number"] and doc["number"].startswith("BMM-")


# ── Uji pakai T4 (21 Des): jam yang dilihat staf di dialog cetak = WIB, bukan UTC ────────────────────────────────────
async def test_uji_pakai_printer_mati_terakhir_terlihat_wib(db):
    """"Connector printer tidak aktif (terakhir terlihat …)" memakai jam WIB berformat layar (`formatDateTime`):
    detak 12.06 UTC = 19.06 WIB; detak lewat tengah malam UTC tetap tanggal WIB yang benar. Tidak ada kata UTC."""
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    await printer(db, wh, last_heartbeat="2026-12-20T12:06:30+00:00")
    pr = await plan.printer_readiness(wh)
    assert pr["state"] == "offline", pr
    assert "terakhir terlihat 20 Des 2026, 19.06 WIB" in pr["warning"] and "UTC" not in pr["warning"], pr["warning"]
    assert plan.waktu_wib("2026-12-31T18:30:00Z") == "01 Jan 2027, 01.30 WIB"
    assert plan.waktu_wib("2026-12-20T12:06:00") == "20 Des 2026, 19.06 WIB"   # tanpa zona = UTC tersimpan
    assert plan.waktu_wib("bukan waktu") == ""
