"""GQ-1 — QC yang diminta sales: satu pintu `services/qc_pesanan.py` (aturan INV-QC-PESANAN-01).

Aturannya (roll 50 m semua):
  SPK QC lahir sendiri begitu pesanannya di gudang, satu per gudang, dan mengikuti roll yang dipegang pesanan;
  petugas QC memutus Lolos atau Tidak lolos per roll dan mengirim hasilnya sendiri; tidak lolos wajib beralasan;
  roll yang tidak lolos ditahan, keluar dari pesanan, dan penggantinya ikut diperiksa;
  contoh yang tidak lolos membuat SEMUA roll pesanan itu diperiksa, jadi hasil jelek tidak bisa diundi ulang;
  barang tidak dipindah ke area muat dan tidak berangkat sebelum lulus;
  hasilnya sampai ke sales dan gudang.
"""
from __future__ import annotations

import asyncio

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, ambil_semua, barang, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio
ALASAN = "Ada garis lusi putus sepanjang dua meter"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    dunia = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    qc, qc2 = await akun("qc", entitas=(KSC,)), await akun("qc", entitas=(KSC,))
    return {**dunia, "qc": qc, "h_qc": await sesi(qc), "qc2": qc2, "h_qc2": await sesi(qc2)}


# ── pembantu ─────────────────────────────────────────────────────────────
async def spk(db, oid: str, *, terbuka: bool = True) -> list:
    st = {"$in": ["draft", "assigned", "in_progress"]} if terbuka else {"$exists": True}
    return [x async for x in db.inspections.find({"kind": "sales_order", "ref_doc_id": oid, "status": st}, {"_id": 0}).sort("created_at", 1)]


async def dipegang(db, oid: str) -> set:
    return {r["id"] async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": oid}, {"length_reservations.ref.id": oid}]}, {"_id": 0, "id": 1})}


async def periksa(klien, d, doc: dict, tolak=(), alasan: str = ALASAN, kepala=None, lewati=()) -> None:
    """Ambil SPK lalu isi hasil tiap rollnya: yang ada di `tolak` Tidak lolos."""
    h = kepala or d["h_qc"]
    if doc["status"] == "draft":
        r = await klien.post(f"/api/inspections/{doc['id']}/ambil", headers=h)
        assert r.status_code == 200, r.text
    for ln in doc["lines"]:
        if ln["roll_id"] in lewati:
            continue
        gagal = ln["roll_id"] in tolak
        r = await klien.post(f"/api/inspections/{doc['id']}/lines/{ln['id']}/inspect", headers=h, json={
            "part": "qc", "grade": "A", "defects": [], "inspect_length_yard": 50, "decision": "tolak" if gagal else "terima",
            "remark": alasan if gagal else ""})
        assert r.status_code == 200, r.text


async def kirim_hasil(klien, d, doc: dict, *, kepala=None, decision: str = "terima", remark: str = ""):
    return await klien.post(f"/api/inspections/{doc['id']}/finish", headers=kepala or d["h_qc"], json={"decision": decision, "remark": remark})


async def lulus(klien, db, d, oid: str) -> None:
    """Periksa dan luluskan semua SPK QC yang terbuka di pesanan ini."""
    for doc in await spk(db, oid):
        await periksa(klien, d, doc)
        r = await kirim_hasil(klien, d, doc)
        assert r.status_code == 200, r.text


async def berangkat(klien, d, oid: str):
    return await pk.kirim_muatan(klien, d, oid)


async def layar_muat(klien, d, oid: str) -> dict:
    r = await klien.get(f"/api/outbound/so/{oid}/loading-check", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})
    assert r.status_code == 200, r.text
    return r.json()["qc"]


async def kabar(db, jenis: str, oid: str, **saring) -> list:
    return [n async for n in db.notifications.find({"type": jenis, "ref": {"$regex": oid}, **saring}, {"_id": 0})]


def qr(so: dict) -> dict:
    return so["qc_request"]


# ── S2: SPK lahir sendiri dan mengikuti pesanannya ─────────────────────────────
async def test_spk_lahir_begitu_pesanan_di_gudang_dan_petugas_dikabari(klien, db, d):
    pid = await barang(db, d, "Kain QC", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], jadi=False, qc_request="full")
    assert await spk(db, so["id"]) == [], "belum disetujui: belum ada yang diperiksa"
    assert not await kabar(db, "so_qc_requested", so["id"]), "petugas QC tidak disuruh memeriksa barang yang belum tentu jadi"
    await pk.konfirmasi(klien, d, so["id"])
    doc, = await spk(db, so["id"])
    assert {ln["roll_id"] for ln in doc["lines"]} == await dipegang(db, so["id"]) and len(doc["lines"]) == 2
    assert (doc["status"], doc["entity_id"], doc["ref_doc_number"]) == ("draft", KSC, so["number"])
    n = await kabar(db, "so_qc_requested", so["id"], recipient_user=d["qc"]["id"])
    assert len(n) == 1 and so["number"] in n[0]["title"] and "Buat SPK" not in n[0]["body"] and doc["number"] in n[0]["body"]
    r = qr(await so_kini(db, so["id"]))
    assert r["status"] == "required" and r["ringkas"] == {"total": 2, "wajib": 2, "lulus": 0, "ditolak": 0, "belum": 2}
    from services import qc_pesanan
    await asyncio.gather(*(qc_pesanan.selaraskan(so["id"]) for _ in range(4)))
    await qc_pesanan.susulkan()
    assert len(await spk(db, so["id"], terbuka=False)) == 1 and len(await kabar(db, "so_qc_requested", so["id"], recipient_user=d["qc"]["id"])) == 1


async def test_pesanan_tanpa_qc_tidak_disentuh(klien, db, d):
    pid = await barang(db, d, "Kain Biasa", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)])
    await ambil_semua(klien, db, d, so["id"])
    assert await spk(db, so["id"], terbuka=False) == [] and "ringkas" not in qr(await so_kini(db, so["id"]))
    assert await layar_muat(klien, d, so["id"]) is None
    assert (await berangkat(klien, d, so["id"])).status_code == 200


# ── S4: petugas QC memutus sendiri ───────────────────────────────────────────
async def test_petugas_qc_mengirim_hasil_dan_pesanan_lulus(klien, db, d):
    pid = await barang(db, d, "Kain Lulus", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    await ambil_semua(klien, db, d, so["id"])
    x = await berangkat(klien, d, so["id"])
    assert x.status_code == 409 and "meminta QC" in x.text and "2 roll belum diperiksa" in x.text, x.text
    m = await layar_muat(klien, d, so["id"])
    assert m["sebab"] == x.json()["detail"]["muatan"][0]["sebab"], "layar muat menyebut sebab yang sama sebelum tombolnya ditekan"
    assert m["semua"] and m["tahan_muat"] and set(m["per"].values()) == {"belum"} and len(m["per"]) == 2
    doc, = await spk(db, so["id"])
    a, b = [ln["roll_id"] for ln in doc["lines"]]
    await periksa(klien, d, doc, lewati=(b,))
    x = await kirim_hasil(klien, d, doc)
    assert x.status_code == 400 and "1 roll belum diperiksa" in x.text, x.text
    await periksa(klien, d, {**(await spk(db, so["id"]))[0]}, lewati=(a,))
    x = await kirim_hasil(klien, d, doc)
    assert x.status_code == 200 and x.json()["decision"] == "terima", x.text
    r = qr(await so_kini(db, so["id"]))
    assert (r["status"], r["inspection_id"], r["ringkas"]["lulus"]) == ("passed", doc["id"], 2)
    ks = await kabar(db, "so_qc_lulus", so["id"])
    assert [n for n in ks if n["recipient_user"] == d["sales"]["id"]] and [n for n in ks if n["recipient_role"] == "warehouse_admin"]
    assert await spk(db, so["id"]) == [] and (await layar_muat(klien, d, so["id"]))["sebab"] == ""
    x = await berangkat(klien, d, so["id"])
    assert x.status_code == 200, x.text


async def test_tidak_lolos_wajib_beralasan(klien, db, d):
    pid = await barang(db, d, "Kain Alasan", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 50)], qc_request="full")
    doc, = await spk(db, so["id"])
    rid = doc["lines"][0]["roll_id"]
    await periksa(klien, d, doc, tolak=(rid,), alasan="")
    x = await kirim_hasil(klien, d, doc)
    assert x.status_code == 400 and "alasan" in x.text.lower() and doc["lines"][0]["roll_no"] in x.text, x.text
    assert rid in await dipegang(db, so["id"]), "belum ada yang berubah"
    x = await kirim_hasil(klien, d, doc, remark=ALASAN)
    assert x.status_code == 200 and x.json()["decision"] == "tolak", x.text


async def test_dua_petugas_mengirim_hasil_bersamaan(klien, db, d):
    pid = await barang(db, d, "Kain Rebutan", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    doc, = await spk(db, so["id"])
    rid = doc["lines"][0]["roll_id"]
    await periksa(klien, d, doc, tolak=(rid,))
    hasil = await asyncio.gather(kirim_hasil(klien, d, doc), kirim_hasil(klien, d, doc, kepala=d["h_qc2"]))
    assert sorted(r.status_code for r in hasil) == [200, 400], [r.text[:200] for r in hasil]
    kini = await so_kini(db, so["id"])
    assert len(kini["roll_ditolak"]) == 1 and rid not in await dipegang(db, so["id"])
    assert len(await spk(db, so["id"], terbuka=False)) == 2, "yang lama, dan satu untuk roll penggantinya"


# ── S1: hasil jelek tidak bisa diundi ulang ───────────────────────────────────
async def test_contoh_yang_tidak_lolos_membuat_semua_roll_diperiksa(klien, db, d):
    pid = await barang(db, d, "Kain Contoh", rol=(50,) * 6)
    so = await pesan(klien, db, d, [(pid, 200)], qc_request="sampling", qc_sample_pct=50)
    doc, = await spk(db, so["id"])
    contoh = [ln["roll_id"] for ln in doc["lines"]]
    assert len(contoh) == 2 and set(contoh) == set(qr(await so_kini(db, so["id"]))["contoh"])
    await periksa(klien, d, doc, tolak=contoh[:1])
    assert (await kirim_hasil(klien, d, doc)).status_code == 200
    pegang = await dipegang(db, so["id"])
    assert contoh[0] not in pegang and len(pegang) == 4, "yang tidak lolos keluar dan diganti"
    assert (await db.inventory_rolls.find_one({"id": contoh[0]}))["status"] == "blocked"
    r = qr(await so_kini(db, so["id"]))
    assert r["status"] == "required" and r["naik"] and r["ringkas"] == {"total": 4, "wajib": 4, "lulus": 1, "ditolak": 0, "belum": 3}
    assert r["tolakan"][0]["roll_no"] and r["tolakan"][0]["alasan"] == ALASAN, "sebabnya terbaca di pesanan"
    lagi, = await spk(db, so["id"])
    assert {ln["roll_id"] for ln in lagi["lines"]} == pegang - {contoh[1]}
    await ambil_semua(klien, db, d, so["id"])
    assert (await berangkat(klien, d, so["id"])).status_code == 409
    await lulus(klien, db, d, so["id"])
    assert qr(await so_kini(db, so["id"]))["status"] == "passed"
    x = await berangkat(klien, d, so["id"])
    assert x.status_code == 200, x.text
    assert contoh[0] not in {e["roll_id"] for s in await sj(db, so["id"]) for e in s["rolls"]}


async def test_contoh_ditambah_bila_rollnya_pergi(klien, db, d):
    from services import qc_pesanan
    pid = await barang(db, d, "Kain Contoh Pergi", rol=(50,) * 5)
    so = await pesan(klien, db, d, [(pid, 200)], qc_request="sampling", qc_sample_pct=25)
    doc, = await spk(db, so["id"])
    lama = doc["lines"][0]["roll_id"]
    from services import roll_hold_service as rh
    await rh.pasang(lama, rh.GUDANG, "Bungkusnya sobek kena air", {"id": "u", "name": "Eko"})     # bukan dari QC pesanan
    await qc_pesanan.selaraskan(so["id"])
    kini, = await spk(db, so["id"])
    baru, = [ln["roll_id"] for ln in kini["lines"]]
    assert baru != lama and baru in await dipegang(db, so["id"])
    r = qr(await so_kini(db, so["id"]))
    assert r["contoh"] == [baru] and not r.get("naik"), "bukan tolakan QC: contohnya cukup diganti"


# ── S2/S4: penggantinya ikut diperiksa ─────────────────────────────────────────
async def test_roll_yang_sudah_diambil_ditolak_diganti_sendiri_dan_gantinya_diperiksa(klien, db, d):
    pid = await barang(db, d, "Kain Diambil", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    await ambil_semua(klien, db, d, so["id"])
    doc, = await spk(db, so["id"])
    buruk, baik = [ln["roll_id"] for ln in doc["lines"]]
    await periksa(klien, d, doc, tolak=(buruk,))
    x = await kirim_hasil(klien, d, doc)
    assert x.status_code == 200 and x.json()["decision"] == "terima_sebagian", x.text
    pegang = await dipegang(db, so["id"])
    assert buruk not in pegang and baik in pegang and len(pegang) == 2, "gudang tidak perlu menekan Ganti roll"
    no = (await db.inventory_rolls.find_one({"id": buruk}))["roll_no"]
    isi = [n["body"] async for n in db.notifications.find({"body": {"$regex": f"{no}.*Gantinya"}})]
    assert isi and all(x.lower().count("tidak lolos qc pesanan") == 1 for x in isi), f"kabarnya menyebut sebabnya sekali: {isi[:1]}"
    ganti, = pegang - {baik}
    lagi, = await spk(db, so["id"])
    assert [ln["roll_id"] for ln in lagi["lines"]] == [ganti], "yang sudah lulus tidak diperiksa dua kali"
    ts = await tugas(db, so["id"])
    assert (sum(t["quantity"] for t in ts), sum(t["picked_qty"] for t in ts)) == (100, 50)
    t = next(t for t in ts if t["picked_qty"] < t["quantity"])
    assert (await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": ganti})).status_code == 200
    x = await berangkat(klien, d, so["id"])
    assert x.status_code == 409 and "1 roll belum diperiksa" in x.text, x.text
    await lulus(klien, db, d, so["id"])
    assert (await berangkat(klien, d, so["id"])).status_code == 200


async def test_tanpa_pengganti_menjadi_pending_lalu_yang_datang_diperiksa(klien, db, d):
    from services.backorder_service import auto_fulfill_backorders
    pid = await barang(db, d, "Kain Habis QC", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    doc, = await spk(db, so["id"])
    a, b = [ln["roll_id"] for ln in doc["lines"]]
    await periksa(klien, d, doc, tolak=(a,))
    assert (await kirim_hasil(klien, d, doc)).status_code == 200
    assert await dipegang(db, so["id"]) == {b} and await spk(db, so["id"]) == []
    assert qr(await so_kini(db, so["id"]))["status"] == "passed", "yang dipegang sekarang sudah lulus; sisanya Pending"
    await db.inventory_rolls.insert_one({**(await db.inventory_rolls.find_one({"id": b}, {"_id": 0})), "id": pk.uid("roll"), "roll_no": f"R-BARU-{pid[-4:]}", "status": "available",
                                         "reserved_ref": None, "rfid_tag_id": None, "inspection": {}})
    from services.roll_service import rebuild_balance
    await rebuild_balance(pid, d["wid"], KSC)
    await auto_fulfill_backorders(pid, KSC)
    baru, = await dipegang(db, so["id"]) - {b}
    lagi, = await spk(db, so["id"])
    assert [ln["roll_id"] for ln in lagi["lines"]] == [baru] and qr(await so_kini(db, so["id"]))["status"] == "required"


async def test_kirim_sebagian_hanya_yang_sudah_lulus(klien, db, d):
    """Roll yang lulus boleh berangkat dulu; penggantinya menyusul sesudah diperiksa. Contoh yang sudah berangkat tetap terhitung."""
    pid = await barang(db, d, "Kain Sebagian", rol=(50,) * 5)
    so = await pesan(klien, db, d, [(pid, 200)], qc_request="sampling", qc_sample_pct=50)
    await ambil_semua(klien, db, d, so["id"])
    doc, = await spk(db, so["id"])
    await periksa(klien, d, doc, tolak=(doc["lines"][0]["roll_id"],))
    assert (await kirim_hasil(klien, d, doc)).status_code == 200
    x = await berangkat(klien, d, so["id"])
    assert x.status_code == 409 and "2 roll belum diperiksa" in x.text, x.text
    await lulus(klien, db, d, so["id"])
    assert (await berangkat(klien, d, so["id"])).status_code == 200
    kini = await so_kini(db, so["id"])
    assert kini["status"] == "partially_shipped" and await spk(db, so["id"]) == []
    assert qr(kini)["status"] == "passed" and qr(kini)["ringkas"]["total"] == 1


async def test_kirim_sebagian_tidak_meminta_contoh_baru(klien, db, d):
    from services import qc_pesanan
    pid = await barang(db, d, "Kain Contoh Berangkat", rol=(50,) * 4)
    so = await pesan(klien, db, d, [(pid, 200)], qc_request="sampling", qc_sample_pct=50)
    await lulus(klien, db, d, so["id"])
    contoh = qr(await so_kini(db, so["id"]))["contoh"]
    await db.inventory_rolls.update_many({"id": {"$in": contoh}}, {"$set": {"status": "in_transit_sales"}})
    await qc_pesanan.selaraskan(so["id"])
    assert await spk(db, so["id"]) == [] and sorted(qr(await so_kini(db, so["id"]))["contoh"]) == sorted(contoh)


async def test_periksa_ulang_menahan_barangnya_lagi(klien, db, d):
    pid = await barang(db, d, "Kain Ulang", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)], qc_request="full")
    ent = {**d["h_kepala"], "X-Entity-Id": KSC} if "h_kepala" in d else {**d["adm"], "X-Entity-Id": KSC}
    isi = {"kind": "sales_order", "ref_doc_id": so["id"]}
    x = await klien.post("/api/inspections", headers=ent, json=isi)
    assert x.status_code == 400 and "masih berjalan" in x.text, x.text
    await lulus(klien, db, d, so["id"])
    await ambil_semua(klien, db, d, so["id"])
    x = await klien.post("/api/inspections", headers=ent, json=isi)
    assert x.status_code == 200, x.text
    assert qr(await so_kini(db, so["id"]))["status"] == "required" and (await berangkat(klien, d, so["id"])).status_code == 409
    await lulus(klien, db, d, so["id"])
    assert (await berangkat(klien, d, so["id"])).status_code == 200


async def test_roll_yang_diizinkan_dikirim_tidak_ditahan_qc(klien, db, d):
    """Orang berizin boleh mengirim roll yang tidak lolos dengan alasan; izin untuk tahanan lain tidak menggantikan pemeriksaan."""
    from services import roll_ditolak_pesanan as rdt, roll_hold_service as rh
    pid = await barang(db, d, "Kain Izin", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 50)], qc_request="full")
    await ambil_semua(klien, db, d, so["id"])
    doc, = await spk(db, so["id"])
    rid = doc["lines"][0]["roll_id"]
    await rh.pasang(rid, rh.GUDANG, "Bungkusnya sobek kena air", {"id": "u", "name": "Eko"})
    x = await klien.post(f"/api/outbound/so/{so['id']}/roll/{rid}/izin-kirim", headers=d["adm"], json={"reason": "Toko mau menerima bungkusnya sobek"})
    assert x.status_code == 200, x.text
    x = await berangkat(klien, d, so["id"])
    assert x.status_code == 409 and "belum diperiksa" in x.text, "izin bungkus sobek bukan izin tanpa QC"
    assert rdt.izin_sah(await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}), so["id"])


async def test_potongan_dari_roll_yang_sudah_lulus_tidak_diperiksa_lagi(klien, db, d):
    from services import qc_pesanan
    pid = await barang(db, d, "Kain Potong QC", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 20)], qc_request="full")
    doc, = await spk(db, so["id"])
    induk, = [ln["roll_id"] for ln in doc["lines"]]
    await lulus(klien, db, d, so["id"])
    r = await db.inventory_rolls.find_one({"id": induk}, {"_id": 0})
    anak = {**r, "id": pk.uid("roll"), "roll_no": f"{r['roll_no']}-1", "parent_roll_id": induk, "status": "reserved", "length_remaining": 20, "length_reservations": [],
            "length_reserved": 0, "reserved_ref": {"type": "sales_order", "id": so["id"]}, "inspection": {}}
    await db.inventory_rolls.insert_one(anak)
    await db.inventory_rolls.update_one({"id": induk}, {"$set": {"length_reservations": [], "length_reserved": 0, "length_remaining": 30}})
    await qc_pesanan.selaraskan(so["id"])
    assert qr(await so_kini(db, so["id"]))["status"] == "passed" and await spk(db, so["id"]) == []


# ── mati di tengah ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("titik", ["tahan", "ganti", "selaras"])
async def test_server_mati_sesudah_hasil_terkirim_diteruskan(klien, db, d, monkeypatch, titik):
    from services import qc_pesanan, roll_ditolak_pesanan as rdt
    pid = await barang(db, d, f"Kain Mati QC {titik}", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    await ambil_semua(klien, db, d, so["id"])
    doc, = await spk(db, so["id"])
    buruk = doc["lines"][0]["roll_id"]
    await periksa(klien, d, doc, tolak=(buruk,))

    async def mati(*_a, **_k):
        raise RuntimeError("server mati")
    with monkeypatch.context() as m:
        modul, nama = {"tahan": (rdt, "tahan_gagal_qc"), "ganti": (rdt, "_jalankan"), "selaras": (qc_pesanan, "_selaraskan")}[titik]
        m.setattr(modul, nama, mati)
        x = await kirim_hasil(klien, d, doc)
        assert x.status_code == 200, "hasilnya sudah tersimpan; akibatnya menyusul"
        if titik != "selaras":      # di titik itu yang buruk sudah keluar; yang tersisa di truk memang sudah lulus
            assert (await berangkat(klien, d, so["id"])).status_code in (400, 409), "yang tidak lolos tidak ikut berangkat"
    await qc_pesanan.susulkan()
    pegang = await dipegang(db, so["id"])
    assert buruk not in pegang and len(pegang) == 2 and (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"
    lagi, = await spk(db, so["id"])
    assert len(lagi["lines"]) == 1 and len((await so_kini(db, so["id"]))["roll_ditolak"]) == 1
    await qc_pesanan.susulkan()
    assert len(await spk(db, so["id"], terbuka=False)) == 2, "aman diulang"


# ── S3 & S5: terlihat di gudang ────────────────────────────────────────────────
async def test_daftar_ambil_menandai_dan_area_muat_menunggu(klien, db, d):
    from services.config_resolver import set_value
    pid = await barang(db, d, "Kain Tanda", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    t, = await tugas(db, so["id"])

    async def daftar():
        return (await klien.get(f"/api/outbound/tasks/{t['id']}/pick-list", headers=d["h_gdg"])).json()
    x = await daftar()
    assert x["qc"]["status"] == "required" and x["qc"]["spk"][0]["number"] and {r["qc"] for r in x["rolls"]} == {"belum"}
    baris = next(b for b in (await klien.get("/api/outbound/tasks", headers=d["h_gdg"], params={"order_id": so["id"]})).json() if b["id"] == t["id"])
    assert baris["qc"]["status"] == "required"
    hp = next(b for b in (await klien.get("/api/wms/tasks", headers=d["h_gdg"], params={"jenis": "keluar"})).json() if b["id"] == t["id"])
    assert hp["qc"] == baris["qc"], "kartu di HP dan baris di komputer membaca keadaan yang sama"
    await ambil_semua(klien, db, d, so["id"])
    maju = lambda: klien.post(f"/api/outbound/so/{so['id']}/loading-check/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})  # noqa: E731
    r = await maju()
    assert r.status_code == 400 and "meminta QC" in r.text, r.text
    await set_value("qc.pesanan_sebelum_muat", False, scope_type="global", actor="Uji", reason="uji GQ-1")
    try:
        cek = await maju()
        assert cek.status_code == 200, "pengaturannya mati: hanya surat jalannya yang menunggu"
        assert (await klien.post(f"/api/outbound/loading-check/{cek.json()['id']}/cancel", headers=d["h_gdg"], json={"reason": "uji selesai"})).status_code == 200
        assert (await berangkat(klien, d, so["id"])).status_code == 409
    finally:
        await set_value("qc.pesanan_sebelum_muat", True, scope_type="global", actor="Uji", reason="uji GQ-1")
    await lulus(klien, db, d, so["id"])
    x = await daftar()
    assert x["qc"]["status"] == "passed" and {r["qc"] for r in x["rolls"]} == {"lulus"}
    assert (await berangkat(klien, d, so["id"])).status_code == 200


async def test_meja_gudang_menyebut_yang_menunggu_hasil(klien, db, d):
    pid = await barang(db, d, "Kain Meja QC", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")

    async def baris():
        q = (await klien.get("/api/warehouse-admin/desk", headers=d["adm"])).json()["queues"]
        return next((r for x in q if x["id"] == "qc_pesanan" for r in x["rows"] if r["ref_id"] == so["id"]), None)
    r = await baris()
    doc, = await spk(db, so["id"])
    assert "0 dari 2 roll sudah lulus" in r["subtitle"] and r["inspection_id"] == doc["id"] and r["action_kind"] == "open"
    await lulus(klien, db, d, so["id"])
    assert await baris() is None


# ── S6: sales mengubah permintaannya ────────────────────────────────────────────
async def test_sales_menambah_mengubah_dan_membatalkan(klien, db, d):
    pid = await barang(db, d, "Kain Susulan", rol=(50, 50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 200)])
    alamat = f"/api/sales-orders/{so['id']}/qc-request"
    assert (await klien.put(alamat, headers=d["h_sales2"], json={"mode": "full"})).status_code in (403, 404), "bukan pesanannya"
    assert (await klien.put(alamat, headers=d["h_sales"], json={"mode": "semua"})).status_code in (400, 422)
    r = await klien.put(alamat, headers=d["h_sales"], json={"mode": "sampling", "sample_pct": 50})
    assert r.status_code == 200, r.text
    doc, = await spk(db, so["id"])
    assert len(doc["lines"]) == 2 and qr(await so_kini(db, so["id"]))["status"] == "required"
    r = await klien.put(alamat, headers=d["h_sales"], json={"mode": "full"})
    assert r.status_code == 200 and len((await spk(db, so["id"]))[0]["lines"]) == 4
    assert (await klien.put(alamat, headers=d["h_sales"], json={"mode": "none", "reason": "x"})).status_code == 400, "membatalkan perlu alasan"
    r = await klien.put(alamat, headers=d["h_sales"], json={"mode": "none", "reason": "Toko sudah melihat kainnya langsung"})
    assert r.status_code == 200, r.text
    assert await spk(db, so["id"]) == [] and [x["status"] for x in await spk(db, so["id"], terbuka=False)] == ["closed"]
    await ambil_semua(klien, db, d, so["id"])
    assert (await berangkat(klien, d, so["id"])).status_code == 200
    r = await klien.put(alamat, headers=d["h_sales"], json={"mode": "full"})
    assert r.status_code == 409 and "berangkat" in r.text, r.text


async def test_tolakan_tidak_hilang_karena_permintaannya_dibatalkan(klien, db, d):
    pid = await barang(db, d, "Kain Tolak Batal", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    doc, = await spk(db, so["id"])
    buruk = doc["lines"][0]["roll_id"]
    await periksa(klien, d, doc, tolak=(buruk,))
    assert (await kirim_hasil(klien, d, doc)).status_code == 200
    r = await klien.put(f"/api/sales-orders/{so['id']}/qc-request", headers=d["h_sales"], json={"mode": "none", "reason": "Toko minta cepat dikirim saja"})
    assert r.status_code == 200, r.text
    assert buruk not in await dipegang(db, so["id"]) and (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"


async def test_dibatalkan_sebelum_hasil_dikirim_roll_yang_tidak_lolos_tetap_ditahan(klien, db, d):
    """Petugas sudah menandai satu roll tidak lolos tetapi belum mengirim hasil, lalu sales membatalkan QC: roll itu tidak berangkat."""
    pid = await barang(db, d, "Kain Tolak Belum Kirim", rol=(50, 50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 150)], qc_request="full")
    await ambil_semua(klien, db, d, so["id"])
    doc, = await spk(db, so["id"])
    buruk, belum = doc["lines"][0]["roll_id"], doc["lines"][2]["roll_id"]
    await periksa(klien, d, doc, tolak=(buruk,), lewati=(belum,))
    r = await klien.put(f"/api/sales-orders/{so['id']}/qc-request", headers=d["h_sales"], json={"mode": "none", "reason": "Toko minta cepat dikirim saja"})
    assert r.status_code == 200, r.text
    assert buruk not in await dipegang(db, so["id"]) and (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"
    assert belum in await dipegang(db, so["id"]), "yang belum diperiksa tetap milik pesanan"
    akhir, = await spk(db, so["id"], terbuka=False)
    assert akhir["status"] == "done" and akhir["efek_pesanan"] == "selesai" and {ln["roll_id"] for ln in akhir["lines"]} == {x["roll_id"] for x in doc["lines"]} - {belum}
    ganti, = await dipegang(db, so["id"]) - {x["roll_id"] for x in doc["lines"]}
    t = next(t for t in await tugas(db, so["id"]) if t["picked_qty"] < t["quantity"])
    assert (await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": ganti})).status_code == 200
    assert (await berangkat(klien, d, so["id"])).status_code == 200
    assert (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"


async def test_diubah_ke_contoh_roll_yang_sudah_ditandai_tidak_lolos_tidak_berangkat(klien, db, d):
    """Contoh gudangnya sudah lulus, roll susulan ditandai tidak lolos dan hasilnya belum dikirim, lalu sales mengubah QC-nya ke contoh."""
    from services.backorder_service import auto_fulfill_backorders
    from services.roll_service import rebuild_balance
    pid = await barang(db, d, "Kain Ke Contoh", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 150)], qc_request="full", allow_backorder=True)
    await lulus(klien, db, d, so["id"])
    lama = await dipegang(db, so["id"])
    await db.inventory_rolls.insert_one({**(await db.inventory_rolls.find_one({"id": min(lama)}, {"_id": 0})), "id": pk.uid("roll"), "roll_no": f"R-SUSUL-{pid[-4:]}", "status": "available",
                                         "reserved_ref": None, "rfid_tag_id": None, "inspection": {}})
    await rebuild_balance(pid, d["wid"], KSC)
    await auto_fulfill_backorders(pid, KSC)
    buruk, = await dipegang(db, so["id"]) - lama
    doc, = await spk(db, so["id"])
    await periksa(klien, d, doc, tolak=(buruk,))
    await ambil_semua(klien, db, d, so["id"])
    r = await klien.put(f"/api/sales-orders/{so['id']}/qc-request", headers=d["h_sales"], json={"mode": "sampling", "sample_pct": 10})
    assert r.status_code == 200, r.text
    q = qr(await so_kini(db, so["id"]))
    assert q["status"] == "required" and q["ringkas"]["belum"] == 1, "hasil roll itu belum dikirim, jadi pesanannya belum lulus"
    assert (await berangkat(klien, d, so["id"])).status_code == 409
    doc, = await spk(db, so["id"])
    assert [ln["roll_id"] for ln in doc["lines"]] == [buruk], "SPK-nya tetap terbuka supaya petugas bisa mengirim hasilnya"
    assert (await kirim_hasil(klien, d, doc)).status_code == 200
    assert buruk not in await dipegang(db, so["id"]) and (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"


@pytest.mark.parametrize("titik", ["_keluarkan", "_efek"])
async def test_petugas_menandai_tidak_lolos_tepat_saat_qc_dibatalkan(klien, db, d, monkeypatch, titik):
    """Tanda petugas masuk di tengah pembatalan (sebelum roll belum diperiksa dikeluarkan, atau selagi roll lain diganti): tetap berlaku."""
    from services import qc_pesanan
    pid = await barang(db, d, f"Kain Selip {titik}", rol=(50,) * 6)
    so = await pesan(klien, db, d, [(pid, 150)], qc_request="full")
    doc, = await spk(db, so["id"])
    satu, x = doc["lines"][0], doc["lines"][2]
    if titik == "_efek":                                   # roll x di SPK tersendiri, seperti pesanan dari dua gudang
        await db.inspections.update_one({"id": doc["id"]}, {"$pull": {"lines": {"id": x["id"]}}})
        lain = {k: v for k, v in doc.items() if k != "_id"} | {"id": pk.uid("ins"), "number": doc["number"] + "-B", "lines": [x], "created_at": "9999"}
        await db.inspections.insert_one(lain)
        doc["lines"].remove(x)
        await periksa(klien, d, lain, lewati=(x["roll_id"],))
    else:
        lain = doc
    await periksa(klien, d, doc, tolak=(satu["roll_id"],), lewati=(x["roll_id"],))
    asli, sekali = getattr(qc_pesanan, titik), []

    async def selip(*a, **kw):
        if not sekali:
            sekali.append(1)
            r = await klien.post(f"/api/inspections/{lain['id']}/lines/{x['id']}/inspect", headers=d["h_qc"], json={
                "part": "qc", "grade": "A", "defects": [], "inspect_length_yard": 50, "decision": "tolak", "remark": ALASAN})
            assert r.status_code == 200, r.text
        return await asli(*a, **kw)
    monkeypatch.setattr(qc_pesanan, titik, selip)
    r = await klien.put(f"/api/sales-orders/{so['id']}/qc-request", headers=d["h_sales"], json={"mode": "none", "reason": "Toko minta cepat dikirim saja"})
    assert r.status_code == 200 and sekali, r.text
    for buruk in (satu["roll_id"], x["roll_id"]):
        assert buruk not in await dipegang(db, so["id"]) and (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"
    assert await spk(db, so["id"]) == []


async def test_satu_pesanan_galat_tidak_menghentikan_pesanan_lain(klien, db, d, monkeypatch):
    from services import qc_pesanan
    pid = await barang(db, d, "Kain Galat Satu", rol=(50,) * 6)
    ids = [(await pesan(klien, db, d, [(pid, 50)], qc_request="full"))["id"] for _ in range(3)]
    await db.inspections.delete_many({"ref_doc_id": {"$in": ids}})
    asli = qc_pesanan._selaraskan
    rusak = [o["id"] async for o in db.sales_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1})][0]

    async def galat(oid):
        if oid == rusak:
            raise RuntimeError("data pesanan ini rusak")
        return await asli(oid)
    monkeypatch.setattr(qc_pesanan, "_selaraskan", galat)
    assert await qc_pesanan.susulkan(ids) == 2
    assert [len(await spk(db, i)) for i in ids] == [0 if i == rusak else 1 for i in ids]


@pytest.mark.parametrize("lanjut", ["job", "ulang"])
@pytest.mark.parametrize("titik", ["tahan_gagal_qc", "tangani"])
async def test_server_mati_saat_membatalkan_qc_roll_cacat_tetap_tertahan(klien, db, d, monkeypatch, titik, lanjut):
    """Prosesnya mati ketika roll yang tidak lolos sedang ditahan atau diganti: barangnya belum boleh berangkat, dan job menuntaskannya."""
    from services import qc_pesanan, roll_ditolak_pesanan as rdt
    pid = await barang(db, d, f"Kain Mati Batal {titik} {lanjut}", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], qc_request="full")
    await ambil_semua(klien, db, d, so["id"])
    doc, = await spk(db, so["id"])
    buruk = doc["lines"][0]["roll_id"]
    await periksa(klien, d, doc, tolak=(buruk,))

    async def mati(*a, **k):
        raise RuntimeError("server mati")
    with monkeypatch.context() as m:
        m.setattr(rdt, titik, mati)
        with pytest.raises(RuntimeError):
            await qc_pesanan.ubah(so["id"], "none", 0, "Toko minta cepat dikirim saja", {"name": "Sales"})
    assert qr(await so_kini(db, so["id"]))["mode"] == "full" and (await berangkat(klien, d, so["id"])).status_code in (400, 409)
    if lanjut == "job":
        await qc_pesanan.susulkan()
    else:      # sales menekan Batalkan sekali lagi sebelum job sempat jalan
        await qc_pesanan.ubah(so["id"], "none", 0, "Toko minta cepat dikirim saja", {"name": "Sales"})
        assert qr(await so_kini(db, so["id"]))["mode"] == "none"
    assert buruk not in await dipegang(db, so["id"]) and (await db.inventory_rolls.find_one({"id": buruk}))["status"] == "blocked"


# ── batal & data lama ────────────────────────────────────────────────────────
async def test_pesanan_batal_menutup_spk_dan_tidak_lahir_lagi(klien, db, d):
    from services import qc_pesanan
    pid = await barang(db, d, "Kain Batal QC", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)], qc_request="full")
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=d["adm"], json={"reason": "Toko batal membeli kain ini"})
    assert r.status_code == 200, r.text
    await qc_pesanan.selaraskan(so["id"])
    await qc_pesanan.susulkan()
    assert await spk(db, so["id"]) == [] and len(await spk(db, so["id"], terbuka=False)) == 1


@pytest.mark.parametrize("putusan, boleh", [("terima", True), ("tolak", False)])
async def test_hasil_lama_tetap_berlaku(klien, db, d, putusan, boleh):
    """SPK sebelum perubahan ini: satu keputusan untuk semua barisnya, tanpa keputusan per roll."""
    from services import qc_pesanan
    pid = await barang(db, d, f"Kain Lama {putusan}", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 100)])
    await ambil_semua(klien, db, d, so["id"])
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"qc_request": {"mode": "full", "sample_pct": 10, "status": "passed" if boleh else "failed"}}})
    await db.inspections.insert_one({"id": pk.uid("ins"), "number": f"INS-LAMA-{putusan}", "kind": "sales_order", "ref_doc_type": "sales_order", "ref_doc_id": so["id"],
                                     "entity_id": KSC, "status": "done", "decision": putusan, "finished_at": now_iso(), "created_at": now_iso(),
                                     "lines": [{"id": pk.uid("ln"), "roll_id": r, "inspected_at": now_iso()} for r in await dipegang(db, so["id"])]})
    await qc_pesanan.selaraskan(so["id"])
    assert len(await spk(db, so["id"])) == (0 if boleh else 1), "yang dulu ditolak tetapi tidak pernah ditahan diperiksa ulang"
    assert (await berangkat(klien, d, so["id"])).status_code == (200 if boleh else 409)


async def test_contoh_yang_lulus_di_versi_lama_boleh_dimuat_sesudah_pemasangan(klien, db, d):
    """Versi lama tidak menyimpan daftar roll contoh. Tanpa disiapkan saat server menyala, pesanan yang sudah lulus tertahan."""
    from services import qc_pesanan
    pid = await barang(db, d, "Kain Contoh Lama", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 150)])
    await ambil_semua(klien, db, d, so["id"])
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"qc_request": {"mode": "sampling", "sample_pct": 10, "status": "passed"}}})
    await db.inspections.insert_one({"id": pk.uid("ins"), "number": "INS-LAMA-CONTOH", "kind": "sales_order", "ref_doc_type": "sales_order", "ref_doc_id": so["id"],
                                     "entity_id": KSC, "status": "done", "decision": "terima", "finished_at": now_iso(), "created_at": now_iso(),
                                     "lines": [{"id": pk.uid("ln"), "roll_id": sorted(await dipegang(db, so["id"]))[0], "inspected_at": now_iso()}]})
    assert await qc_pesanan.siapkan_data_lama() >= 1
    assert qr(await so_kini(db, so["id"]))["status"] == "passed" and await spk(db, so["id"]) == []
    assert await qc_pesanan.siapkan_data_lama() == 0, "sekali jalan"
    r = await berangkat(klien, d, so["id"])
    assert r.status_code == 200, r.text
