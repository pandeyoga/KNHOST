"""Perbaikan tinjauan akhir G4 — Makloon I-1 (+ rekomendasi R-2): lampiran progres & Riwayat SPK tidak hilang karena saga.

Akar (probe peninjau `probe-mt/test_probe_lampiran_saga.py`): `tambah_lampiran` menulis `$push progress_attachments` tanpa
syarat `saga_lock` (beda dengan catat progres), dan lima pintu saga makloon menulis ulang dokumen dari potret lama —
`receive_step` (`$set` semua isian potret klaim), `issue_step` (`replace_one` dari potret SEBELUM klaim), `cancel_order`,
`record_service_step`, retur bahan batal (`replace_one`). Unggahan di tengah saga dijawab 200 lalu tertimpa: foto hilang
dari riwayat, baris Riwayat "lampiran … ditambahkan" hilang, berkas yatim.

Perbaikan yang dikunci di sini:
  U1  unggah lampiran SAAT SPK sedang diterima → 409 berpesan (seperti catat progres); berkas tidak ditulis; lampiran &
      baris Riwayat yang sudah ada sebelum penerimaan tetap ada sesudahnya.
  U2–U6 (R-2) kelima pintu saga — kirim, terima, batal, catat jasa, retur batal: larik yang BUKAN milik saga
      (`progress_attachments`) dan baris Riwayat yang ditulis pihak lain selama saga tetap ada; baris Riwayat milik saga
      ikut tertulis; kunci saga lepas. Tulisan "pihak lain" = `$push` langsung ke basis data tepat sesudah klaim (jalur
      penulis yang tidak memegang kunci, atau jendela potret-sebelum-klaim `issue_step`/`record_service_step`).

Fixture = rantai G2-F (master produk/mitra/kontrak, roll bahan) dan SPK jasa murni disisipkan langsung; alur = API atau
fungsi layanan utuh yang dipanggil API (`receive_step`).
"""
import uuid

import pytest

pytestmark = pytest.mark.anyio

from test_G2F_stok_wip_mitra import KSC, buat_spk, kirim, rantai, terima, tiga_langkah  # noqa: F401,E402
from test_G4D_pemantauan_makloon import PNG, catat, simpanan, spk_progres, url_lampiran, url_riwayat  # noqa: F401,E402

ATT_LAIN = {"id": "att_g4mt1_lain", "note_id": "mkp_lain", "seq": 1, "filename": "lain.png", "path": "x/lain.png",
            "content_type": "image/png", "size": 10, "uploaded_by": "Pihak Lain", "uploaded_by_id": "",
            "uploaded_at": "2026-11-30T01:00:00+00:00", "is_deleted": False}
TL_LAIN = {"at": "2026-11-30T01:00:00+00:00", "event": "progress_attachment", "note": "baris pihak lain G4MT1"}


@pytest.fixture
def sela_klaim(monkeypatch, db):
    """Sesudah klaim saga atas SPK `mko`, pihak lain menulis lampiran + baris Riwayat langsung ke basis data."""
    from services import atomic_claim
    asli = atomic_claim.claim
    sasaran = {}

    async def klaim(collection, doc_id, *a, **k):
        doc = await asli(collection, doc_id, *a, **k)
        if collection == "makloon_orders" and doc_id == sasaran.get("mko"):
            await db.makloon_orders.update_one({"id": doc_id},
                                               {"$push": {"progress_attachments": ATT_LAIN, "timeline": TL_LAIN}})
            sasaran["kali"] = sasaran.get("kali", 0) + 1
        return doc

    monkeypatch.setattr(atomic_claim, "claim", klaim)

    def pasang(mko: str) -> dict:
        sasaran.update({"mko": mko, "kali": 0})
        return sasaran
    return pasang


async def _cek_selamat(db, mko: str, event_saga: str, sasaran: dict) -> dict:
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert sasaran["kali"] == 1, "klaim saga tidak terjadi"
    assert "saga_lock" not in o
    assert [a["id"] for a in o.get("progress_attachments") or []].count(ATT_LAIN["id"]) == 1, o.get("progress_attachments")
    events = [t.get("event") for t in o.get("timeline") or []]
    assert TL_LAIN in o["timeline"], events
    assert event_saga in events, events
    # baris milik saga ditulis SESUDAH baris pihak lain (ditambah, bukan menimpa)
    assert events.index(event_saga) > o["timeline"].index(TL_LAIN), events
    return o


async def test_MT1_U1_unggah_di_tengah_penerimaan_ditolak_lampiran_lama_selamat(klien, kepala_admin, db, rantai,
                                                                               simpanan, monkeypatch):
    d = rantai
    o = await spk_progres(klien, kepala_admin, d)
    cat = await catat(klien, kepala_admin, o["id"], 1, progress_pct=80, note="Hampir selesai")
    r0 = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                          files={"file": ("awal.png", PNG, "image/png")})
    assert r0.status_code == 200, r0.text

    from services import makloon_kiriman_service as mks   # G7-T — bahan dipakai lewat rencana per roll
    asli = mks._konsumsi
    hasil = {}

    async def sela(ref, *a, **k):
        sd = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0, "saga_lock": 1})
        hasil["kunci"] = bool(sd.get("saga_lock"))
        r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                             files={"file": ("foto.png", PNG, "image/png")})
        hasil["status"], hasil["detail"] = r.status_code, r.json().get("detail")
        return await asli(ref, *a, **k)

    monkeypatch.setattr(mks, "_konsumsi", sela)
    await terima(db, o["id"], 1, 900)

    assert hasil["kunci"] is True
    assert hasil["status"] == 409 and "sedang diproses" in hasil["detail"], hasil
    j = (await klien.get(url_riwayat(o["id"]), headers=kepala_admin)).json()
    (c,) = [x for x in j["catatan"] if x["id"] == cat["id"]]
    assert [a["filename"] for a in c["lampiran"]] == ["awal.png"]
    akhir = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert akhir["steps"][0]["status"] == "received"
    baris = [t["note"] for t in akhir["timeline"] if t.get("event") == "progress_attachment"]
    assert len(baris) == 1 and "awal.png" in baris[0], baris
    assert [p.name for p in simpanan.rglob("*") if p.is_file()].__len__() == 1   # unggahan ditolak tidak menulis berkas


async def test_MT1_U2_kirim_bahan(klien, kepala_admin, db, rantai, sela_klaim):
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=500, steps=tiga_langkah(d))
    s = sela_klaim(o["id"])
    await kirim(klien, kepala_admin, d, o["id"], 1)
    akhir = await _cek_selamat(db, o["id"], "issued", s)
    assert akhir["steps"][0]["status"] == "issued"


async def test_MT1_U3_terima_hasil(klien, kepala_admin, db, rantai, sela_klaim):
    d = rantai
    o = await spk_progres(klien, kepala_admin, d, qty=600)
    s = sela_klaim(o["id"])
    await terima(db, o["id"], 1, 540)
    akhir = await _cek_selamat(db, o["id"], "received", s)
    assert akhir["steps"][0]["status"] == "received"


async def test_MT1_U4_batal_lalu_U6_retur_bahan_batal(klien, kepala_admin, db, rantai, sela_klaim):
    d = rantai
    o = await spk_progres(klien, kepala_admin, d, qty=400)
    s = sela_klaim(o["id"])
    r = await klien.post(f"/api/makloon-orders/{o['id']}/cancel", headers=kepala_admin,
                         json={"reason": "Pesanan pelanggan batal (uji G4 MT1)"})
    assert r.status_code == 200, r.text
    akhir = await _cek_selamat(db, o["id"], "cancelled", s)
    assert akhir["status"] == "cancelled" and akhir["material_at_partner"] is True

    # U6 — retur bahan batal (seluruh roll kembali): pihak lain menulis lagi sesudah klaim retur.
    await db.makloon_orders.update_one({"id": o["id"]}, {"$pull": {"progress_attachments": {"id": ATT_LAIN["id"]},
                                                                   "timeline": TL_LAIN}})
    s = sela_klaim(o["id"])
    r = await klien.post(f"/api/makloon-orders/{o['id']}/steps/1/return-material", headers=kepala_admin,
                         json={"reason": "Bahan kembali utuh dari mitra"})
    assert r.status_code == 200, r.text
    akhir = await _cek_selamat(db, o["id"], "material_returned", s)
    assert akhir["steps"][0]["status"] == "returned"


async def test_MT1_U5_catat_jasa(klien, kepala_admin, db, sela_klaim):
    t = uuid.uuid4().hex[:6]
    pid, wid, mko = f"prd_g4mt1_{t}", f"wh_g4mt1_{t}", f"mko_g4mt1_{t}"
    await db.products.insert_one({"id": pid, "name": "Kain PFP G4MT1", "sku": f"G4MT1-{t}", "base_unit": "meter",
                                  "stage": "pfp", "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang G4MT1", "entity_id": KSC, "is_active": True})
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": f"KSC/MKO-G4MT1{t}", "entity_id": KSC, "status": "in_process",
        "from_warehouse_id": wid, "timeline": [], "progress_attachments": [], "steps": [{
            "seq": 1, "status": "pending", "material_flow": "service_only", "input_product_id": pid,
            "input_name": "Kain", "input_qty": 10, "input_unit": "meter", "output_product_id": pid,
            "process_type": "screen", "stage_label": "Screen", "makloon_id": "mitra_g4mt1",
            "makloon_name": "Mitra Screen G4MT1", "issue_ref": f"{mko}:1", "expected_output_qty": 10}]})
    s = sela_klaim(mko)
    r = await klien.post(f"/api/makloon-orders/{mko}/record-service", headers=kepala_admin,
                         json={"step_seq": 1, "tariff": 300_000})
    assert r.status_code == 200, r.text
    akhir = await _cek_selamat(db, mko, "service_recorded", s)
    assert akhir["steps"][0]["status"] == "received"
