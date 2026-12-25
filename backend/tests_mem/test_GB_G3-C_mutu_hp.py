"""G3-C — HP untuk QC dan MD Quality: hasil tiap roll tersimpan sekali walau dikirim ulang, foto cacat ikut di barisnya,
grade usulan dari server, foto contoh yang disetujui untuk dibandingkan, dan jumlah pekerjaan di menu."""
from __future__ import annotations

import base64

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
WH, PO, TUGAS = "wh_g3c", "po_g3c", "tk_g3c"
KAIN, SAMPLE = "prod_g3c", "smp_g3c"
JPG = b"\xff\xd8\xff\xe0" + b"kain" * 20
KUNCI = "Idempotency-Key"


def foto(ref: str, nama: str = "cacat.jpg", isi: bytes = JPG, tipe: str = "image/jpeg") -> dict:
    return {"id": ref, "name": nama, "type": tipe, "data": base64.b64encode(isi).decode()}


def roll(rid: str, ent: str = KSC, status: str = "available", **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": "LOT-G3C", "owner_entity_id": ent, "entity_id": ent,
            "warehouse_id": WH, "status": status, "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0,
            "length_reserved": 0.0, "unit": "yard", "grade": "A", "unit_cost": 23456.0, "base_unit_cost": 23456.0,
            "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi):
    from services import inspection_service as ins
    from services import storage_service as storage
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Mutu", "code": "WH-G3C", "active": True, "sharing_mode": "shared",
                                    "entity_ids": [], "zones": []})
    await db.products.insert_one({"id": KAIN, "sku": "G3C-1", "name": "Kain Mutu", "base_unit": "yard", "unit": "yard", "active": True,
                                  "gramasi": 180, "lebar": 150})
    await db.suppliers.insert_one({"id": "sup_g3c", "name": "Pemasok Mutu", "status": "active"})
    await db.purchase_orders.insert_one({"id": PO, "po_number": "PO-G3C", "entity_id": KSC, "status": "approved", "supplier_id": "sup_g3c",
                                         "supplier_name": "Pemasok Mutu", "warehouse_id": WH, "items": [], "created_at": now_iso()})
    await db.wms_tasks.insert_one({"id": TUGAS, "flow_type": "inbound", "status": "qc_pending", "po_id": PO, "po_number": "PO-G3C",
                                   "product_id": KAIN, "warehouse_id": WH, "entity_id": KSC, "unit": "yard", "expected_qty": 100.0,
                                   "received_qty": 100.0, "created_at": now_iso(), "updated_at": now_iso()})
    await db.inventory_rolls.insert_many([
        roll("g3c-k1", status="quarantine", qc_task_id=TUGAS), roll("g3c-k2", status="quarantine", qc_task_id=TUGAS),
        roll("g3c-s1"), roll("g3c-s2"), roll("g3c-s3"), roll("g3c-s4"),
        roll("g3c-pesan", status="reserved", reserved_ref={"type": "sales_order", "id": "so_g3c", "number": "SO-G3C"}),
        roll("g3c-ptlain", KANDA)])
    # Contoh yang disetujui: putaran kedua yang diputus, berfoto; foto pesanan jadi cadangan.
    for nama in ("lama", "acc", "pesan"):
        await storage.put_object(f"kn7/uji/{nama}.jpg", JPG + nama.encode(), "image/jpeg")
    berkas = lambda k: {"id": f"file_{k}", "filename": f"{k}.jpg", "path": f"kn7/uji/{k}.jpg", "content_type": "image/jpeg"}  # noqa: E731
    await db.md_samples.insert_one({
        "id": SAMPLE, "number": "SMP-G3C", "entity_id": KSC, "status": "decided", "product_id": KAIN,
        "color_target": {"name": "Biru Laut", "code": "BL-01"}, "decision": {"round_id": "rnd_2", "round_no": 2, "supplier_id": "sup_g3c"},
        "rounds": [{"id": "rnd_1", "round_no": 1, "attachments": [berkas("lama")]}, {"id": "rnd_2", "round_no": 2, "attachments": [berkas("acc")]}],
        "order_briefs": [{"references": [berkas("pesan")]}], "created_at": now_iso()})
    qc, md = await akun("qc", entitas=(KSC,)), await akun("md_quality", entitas=(KSC,))
    tugas = await db.wms_tasks.find_one({"id": TUGAS}, {"_id": 0})
    spk_md = await ins.ensure_for_qc_task(tugas, {"id": "sistem", "name": "Sistem"}, tugas.get("entity_id"))
    return {"qc": await sesi(qc), "md": await sesi(md), "sales": await sesi(await akun("sales", entitas=(KSC,))),
            "gudang": await sesi(await akun("warehouse", entitas=(KSC,))), "admin": kepala_admin, "akun_qc": qc, "akun_md": md, "spk_md": spk_md}


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


async def _spk(klien, h, **isi) -> dict:
    return _ok(await klien.post("/api/inspections/qc-4point", headers=h, json=isi))


def _baris(doc: dict, rid: str) -> dict:
    return next(ln for ln in doc["lines"] if ln["roll_id"] == rid)


async def test_kirim_ulang_satu_roll_hanya_tercatat_sekali(klien, uji, db):
    spk = await _spk(klien, uji["qc"], roll_ids=["g3c-s1"])
    ln = _baris(spk, "g3c-s1")
    isi = {"part": "qc", "grade": "A", "defects": [{"point_value": 1, "count": 2}], "photos": [foto("f1")]}
    for _ in range(2):   # sinyal putus sesudah server menerima: HP mengirim lagi dengan kunci yang sama
        hasil = _ok(await klien.post(f"/api/inspections/{spk['id']}/lines/{ln['id']}/inspect", json=isi, headers={**uji["qc"], KUNCI: "g3c-ulang"}))
    assert len(_baris(hasil, "g3c-s1")["qc_photos"]) == 1
    dok = await db.inspections.find_one({"id": spk["id"]})
    assert sum(1 for h in dok["history"] if h.get("event") == "line_inspected") == 1, "riwayat pemeriksaan tidak ganda"
    assert dok["summary"]["inspected"] == 1


async def test_foto_cacat_tersimpan_diganti_dan_dibuka_lewat_spk(klien, uji, db):
    spk = await _spk(klien, uji["qc"], roll_ids=["g3c-s2"])
    ln = _baris(spk, "g3c-s2")
    alamat = f"/api/inspections/{spk['id']}/lines/{ln['id']}"
    satu = _ok(await klien.post(f"{alamat}/inspect", headers=uji["qc"], json={"part": "qc", "grade": "A", "photos": [foto("a"), foto("b")]}))
    pertama = _baris(satu, "g3c-s2")["qc_photos"]
    assert [p["ref"] for p in pertama] == ["a", "b"] and all("data" not in p for p in pertama)
    # Dikirim lagi dengan satu foto lama (tanpa isi) dan satu foto baru: yang lama tidak digandakan, yang dibuang hilang dari baris.
    dua = _ok(await klien.post(f"{alamat}/inspect", headers=uji["qc"], json={"part": "qc", "grade": "B", "photos": [{"id": "b"}, foto("c")], "seen": [_baris(satu, "g3c-s2")["qc_at"]]}))
    kini = _baris(dua, "g3c-s2")["qc_photos"]
    assert [p["ref"] for p in kini] == ["b", "c"] and kini[0]["id"] == pertama[1]["id"]
    # Satu simpan = satu hasil utuh (putaran 3): tanpa foto berarti hasil itu tanpa foto; foto sebelumnya tetap bisa dibuka dari arsip.
    tiga = _ok(await klien.post(f"{alamat}/inspect", headers=uji["qc"], json={"part": "qc", "grade": "B", "seen": [_baris(dua, "g3c-s2")["qc_at"]]}))
    assert not _baris(tiga, "g3c-s2")["qc_photos"] and len(_baris(tiga, "g3c-s2")["hasil_lama"][-1]["photos"]) == 2
    r = await klien.get(f"{alamat}/photos/{kini[0]['id']}", headers=uji["md"])
    assert r.status_code == 200 and r.content == JPG and r.headers["content-type"] == "image/jpeg"
    assert (await klien.get(f"{alamat}/photos/tidak-ada", headers=uji["qc"])).status_code == 404
    assert (await klien.get(f"{alamat}/photos/{kini[0]['id']}", headers=uji["sales"])).status_code == 403


async def test_foto_rusak_ditolak_sebelum_hasil_ditulis(klien, uji, db):
    spk = await _spk(klien, uji["qc"], roll_ids=["g3c-s3"])
    ln = _baris(spk, "g3c-s3")
    r = await klien.post(f"/api/inspections/{spk['id']}/lines/{ln['id']}/inspect", headers=uji["qc"],
                         json={"part": "qc", "grade": "A", "photos": [foto("x", isi=b"bukan gambar")]})
    assert r.status_code == 400 and "Foto 1" in r.text
    assert not _baris(await db.inspections.find_one({"id": spk["id"]}), "g3c-s3").get("inspected_at")


async def test_usulan_grade_dari_server(klien, uji, db):
    from services import qc_inspection_service as qc
    spk = await _spk(klien, uji["qc"], roll_ids=["g3c-s4"])
    alamat = f"/api/inspections/{spk['id']}/lines/{_baris(spk, 'g3c-s4')['id']}/usulan-grade"
    th = await qc.grade_thresholds(KSC)
    for poin in ({}, {"p1": 3, "p4": 1}, {"p4": 30}):
        u = _ok(await klien.get(alamat, params=poin, headers=uji["qc"]))
        jumlah = sum(int(k[1]) * v for k, v in poin.items())
        assert u["points"] == jumlah and u["grade"] == qc.grade_from_points(jumlah, th) and u["auto"] is False
    assert not _baris(await db.inspections.find_one({"id": spk["id"]}), "g3c-s4").get("inspected_at"), "usulan tidak menulis apa pun"
    assert (await klien.get(alamat, headers=uji["sales"])).status_code == 403


async def test_foto_contoh_disetujui_lewat_spk(klien, uji):
    spk = uji["spk_md"]
    a = _ok(await klien.get(f"/api/inspections/{spk['id']}/acuan", headers=uji["md"]))
    assert a["nomor"] == "SMP-G3C" and a["warna"].startswith("Biru Laut") and a["putaran"] == 2
    assert [f["id"] for f in a["foto"]] == ["file_acc"], "yang dibandingkan = putaran yang diputus, bukan putaran lama"
    assert "path" not in a["foto"][0]
    r = await klien.get(f"/api/inspections/{spk['id']}/acuan/file_acc", headers=uji["md"])
    assert r.status_code == 200 and r.content.endswith(b"acc")
    assert (await klien.get(f"/api/inspections/{spk['id']}/acuan/file_lama", headers=uji["md"])).status_code == 404
    assert (await klien.get(f"/api/inspections/{spk['id']}/acuan", headers=uji["sales"])).status_code == 403


async def test_foto_pesanan_jadi_cadangan(klien, uji, db):
    await db.md_samples.update_one({"id": SAMPLE}, {"$set": {"rounds.1.attachments": []}})
    try:
        a = _ok(await klien.get(f"/api/inspections/{uji['spk_md']['id']}/acuan", headers=uji["md"]))
        assert [f["id"] for f in a["foto"]] == ["file_pesan"]
    finally:
        await db.md_samples.update_one({"id": SAMPLE}, {"$set": {"rounds.1.attachments": [
            {"id": "file_acc", "filename": "acc.jpg", "path": "kn7/uji/acc.jpg", "content_type": "image/jpeg"}]}})


async def test_antrean_kedatangan_membawa_dua_tahap(klien, uji):
    baris = lambda rows: next(t for t in rows if t["id"] == TUGAS)  # noqa: E731
    t = baris(_ok(await klien.get("/api/inbound/qc/queue", headers=uji["qc"])))
    assert t["inspection"]["id"] == uji["spk_md"]["id"] and t["inspection"]["total"] == 2 and t["inspection"]["checked"] == 0
    assert t["qc_spk"] is None
    spk = await _spk(klien, uji["qc"], task_id=TUGAS)
    _ok(await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, 'g3c-k1')['id']}/inspect", headers=uji["qc"], json={"part": "qc", "grade": "A"}))
    t = baris(_ok(await klien.get("/api/inbound/qc/queue", headers=uji["qc"])))
    assert (t["qc_spk"]["id"], t["qc_spk"]["checked"], t["qc_spk"]["total"]) == (spk["id"], 1, 2)


async def test_ambil_sendiri_mengikuti_pengaturan(klien, uji, db):
    from services import inspection_service as ins
    from services.config_resolver import set_value
    spk = uji["spk_md"]
    assert (await db.inspections.find_one({"id": spk["id"]}))["status"] == "draft"
    assert _ok(await klien.get("/api/inspections/meta", headers=uji["md"]))["policy"]["petugas_ambil_sendiri"] is True, "bawaan"
    await set_value("qc.petugas_ambil_sendiri", False, scope_type="global", actor="Uji", reason="uji penugasan oleh manajer")
    r = await klien.post(f"/api/inspections/{spk['id']}/ambil", headers=uji["md"])
    assert r.status_code == 400 and "ditugaskan" in r.text, "dimatikan: penugasan oleh manajer"
    await set_value("qc.petugas_ambil_sendiri", True, scope_type="global", actor="Uji", reason="uji ambil sendiri")
    try:
        # SPK warna dan handfeel hanya bisa diambil pemegang izin MD Quality.
        assert (await klien.post(f"/api/inspections/{spk['id']}/ambil", headers=uji["qc"])).status_code == 403
        d = _ok(await klien.post(f"/api/inspections/{spk['id']}/ambil", headers=uji["md"]))
        assert d["status"] == "assigned" and d["assigned_to"] == uji["akun_md"]["id"]
        # Sudah dipegang orang: tidak bisa direbut.
        with pytest.raises(ins.InspectionError):
            await ins.ambil(spk["id"], {"id": uji["akun_qc"]["id"], "name": "Orang lain"})
    finally:
        await set_value("qc.petugas_ambil_sendiri", True, scope_type="global", actor="Uji", reason="selesai uji")


async def test_kartu_roll_untuk_pemeriksa_mutu(klien, uji):
    async def kartu(h, code, **p):
        return await klien.get("/api/wms/hp/kartu-roll", params={"code": code, "record": False, **p}, headers=h)
    k = _ok(await kartu(uji["qc"], "G3C-K1", untuk="mutu"))
    kunci = {t["key"]: t for t in k["tindakan"]}
    assert kunci["spk"]["boleh"] and kunci["spk"]["ref"]["nomor"], "roll yang sedang di SPK terbuka langsung menunjuk SPK-nya"
    assert "periksa" not in kunci, "roll yang SPK QC-nya sudah terbuka diteruskan, tidak dibuatkan SPK kedua"
    assert kunci["cek_acak"]["boleh"] is False and kunci["cek_acak"]["alasan"]
    assert "23456" not in str(k), "harga pokok tidak ikut"
    pesan = {t["key"]: t for t in _ok(await kartu(uji["qc"], "G3C-PESAN", untuk="mutu"))["tindakan"]}
    assert pesan["cek_acak"]["boleh"] is False and "SO-G3C" in pesan["cek_acak"]["alasan"]
    lain = {t["key"]: t for t in _ok(await kartu(uji["qc"], "G3C-PTLAIN", untuk="mutu"))["tindakan"]}
    assert lain["cek_acak"]["boleh"] and lain["periksa"]["boleh"], "barang PT mana pun di gudangnya"
    # Aplikasi gudang tidak berubah, dan yang tidak punya izin tetap ditolak.
    assert not {"spk", "cek_acak"} & {t["key"] for t in _ok(await kartu(uji["gudang"], "G3C-K1"))["tindakan"]}
    assert (await kartu(uji["sales"], "G3C-K1")).status_code == 403


async def test_jumlah_pekerjaan_sama_dengan_daftarnya(klien, uji):
    j = _ok(await klien.get("/api/inspections/hp/ringkas", headers=uji["qc"]))["jumlah"]
    assert j["kedatangan"] == len(_ok(await klien.get("/api/inbound/qc/queue", headers=uji["qc"])))
    terbuka = "draft,assigned,in_progress"
    for kunci, saring in (("saya", {"assigned_to": uji["akun_qc"]["id"], "status": terbuka}), ("belum", {"status": "draft"}),
                          ("ditahan", {"hold_only": True}), ("retur", {"kind": "return_customer", "status": terbuka})):
        d = _ok(await klien.get("/api/inspections", params={**saring, "page": 1, "page_size": 5}, headers=uji["qc"]))
        assert j[kunci] == d["total"], kunci
    assert "kedatangan" not in _ok(await klien.get("/api/inspections/hp/ringkas", headers=uji["md"]))["jumlah"]
    assert (await klien.get("/api/inspections/hp/ringkas", headers=uji["sales"])).status_code == 403


async def test_cari_spk_dengan_nomor_roll_dan_arti_poin(klien, uji):
    d = _ok(await klien.get("/api/inspections", params={"q": "g3c-k1", "page": 1, "page_size": 20}, headers=uji["md"]))
    assert uji["spk_md"]["id"] in {r["id"] for r in d["items"]}
    m = _ok(await klien.get("/api/inspections/meta", headers=uji["qc"]))
    assert [p["point"] for p in m["defect_points"]] == [1, 2, 3, 4] and all(p["label"] for p in m["defect_points"])


async def test_jumlah_roll_wajib_terbaca_petugas_mutu(klien, uji):
    """Jumlah roll yang wajib diperiksa bukan uang: tombol Putuskan bergantung padanya, jadi harus sampai utuh ke petugas yang tidak melihat harga."""
    from services import nominal
    spk = await _spk(klien, uji["qc"], roll_ids=["g3c-s1"])
    dok = _ok(await klien.get(f"/api/inspections/{spk['id']}", headers=uji["qc"]))
    assert dok["sampling"]["required_rolls"] == 1
    assert nominal.samarkan_gudang({"sampling": dict(dok["sampling"])}, f"/api/inspections/{spk['id']}")["sampling"]["required_rolls"] == 1


async def test_periksa_acak_menyebut_sebab_roll_belum_bisa_diperiksa(klien, uji, db):
    await db.inventory_rolls.update_one({"id": "g3c-s1"}, {"$set": {"status": "blocked", "hold": {"held": True, "reason": "uji"}}})
    r = await klien.post("/api/inspections/random-check", headers=uji["qc"], json={"scan_code": "g3c-s1"})
    assert r.status_code == 400 and "sedang ditahan, jadi belum bisa diperiksa acak" in str(r.json()) and "blocked" not in str(r.json())
