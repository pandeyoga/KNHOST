"""P1-B (G-1, G-3) — cek muat, label, dan izin berangkat dihitung dari roll yang SUDAH diambil, per kiriman.

Dulu semua roll yang dipegang pesanan di gudang itu ikut dituntut, juga yang masih di rak atau milik kiriman lain: kiriman yang sudah
siap tidak bisa berangkat, dan izin untuk satu kiriman ikut membebaskan kiriman lain."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import ambil_semua, barang, hari, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio
IZIN = "Alat baca label sedang rusak"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("muat"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _tanpa_label(db, *pids):
    await db.inventory_rolls.update_many({"product_id": {"$in": list(pids)}}, {"$set": {"rfid_tag_id": None}})


async def _dua_kiriman(klien, db, d, *, label: bool = False):
    """Pesanan dua kiriman (dua alamat, dua tanggal), masing-masing satu barang dua roll. → (pesanan, id kiriman 1, id kiriman 2)."""
    a, b = await barang(db, d, "Katun Muat A", rol=(25, 25)), await barang(db, d, "Katun Muat B", rol=(20, 30))
    if not label:
        await _tanpa_label(db, a, b)
    t = d["toko"][pk.KSC]
    so = await pesan(klien, db, d, [(a, 50), (b, 50)], rencana=[
        {"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": t["a"], "tanggal": hari(1), "kurir": {"jenis": "armada"}},
        {"baris": [{"line_id": b, "qty": 50}], "cara": "kirim", "address_id": t["b"], "tanggal": hari(3), "kurir": {"jenis": "armada"}}])
    r1, r2 = [r["id"] for r in so["rencana_kirim"]]
    return so, r1, r2


async def _nomor(db, so, rid=""):
    """Nomor roll cadangan pesanan ini (atau satu kirimannya)."""
    ids = [e["roll_id"] for a in so["allocations"] if not rid or a.get("rencana_id") == rid for e in a["rolls"]]
    return sorted([r["roll_no"] async for r in db.inventory_rolls.find({"id": {"$in": ids}})])


async def _keadaan(klien, d, so, rid=""):
    r = await klien.get(f"/api/outbound/so/{so['id']}/loading-check", headers=d["h_gdg"], params={"warehouse_id": d["wid"], "rencana_id": rid})
    assert r.status_code == 200, r.text
    return r.json()


async def _izinkan(klien, d, so, rid="", status=200, **kw):
    r = await klien.post(f"/api/outbound/so/{so['id']}/loading-check/override", headers=d["h_log"],
                         json={"reason": IZIN, "warehouse_id": d["wid"], "rencana_id": rid, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def _berangkat(klien, d, so, rid=""):
    """PP-03 (A08) — lewat truknya: kiriman yang belum punya truk disusunkan perjalanannya dulu."""
    return await pk.kirim_muatan(klien, d, so["id"], rid=rid)


async def test_yang_diharapkan_hanya_roll_yang_sudah_diambil(klien, db, d):
    so, r1, r2 = await _dua_kiriman(klien, db, d)
    assert (await _keadaan(klien, d, so))["untagged_rolls"] == [], "belum ada yang diambil: tidak ada yang naik truk"
    await ambil_semua(klien, db, d, so["id"], rencana_id=r2)
    k2 = await _keadaan(klien, d, so, r2)
    assert sorted(k2["untagged_rolls"]) == await _nomor(db, so, r2)
    assert sorted(x["roll_no"] for x in k2["rolls"]) == await _nomor(db, so, r2)
    assert (await _keadaan(klien, d, so, r1))["rolls"] == []
    # yang harus dicetak labelnya = yang menahan keberangkatannya
    t = next(t for t in await tugas(db, so["id"]) if t["rencana_id"] == r2)
    daftar = (await klien.get(f"/api/outbound/tasks/{t['id']}/pick-list", headers=d["h_gdg"])).json()["rolls"]
    assert set(k2["untagged_rolls"]) <= {x["roll_no"] for x in daftar}


async def test_kiriman_kedua_berangkat_sendiri_sesudah_dicek(klien, db, d):
    so, r1, r2 = await _dua_kiriman(klien, db, d)
    await ambil_semua(klien, db, d, so["id"], rencana_id=r2)
    dasar = f"/api/outbound/so/{so['id']}/loading-check"
    x = await _berangkat(klien, d, so, r2)
    assert x.status_code == 400 and "2 roll belum bertag" in x.text, x.text
    s = (await klien.post(f"{dasar}/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"], "rencana_id": r2})).json()
    assert sorted(u["roll_no"] for u in s["untagged"]) == await _nomor(db, so, r2)
    assert (await _berangkat(klien, d, so, r2)).status_code == 400, "ceknya masih terbuka"
    for u in s["untagged"]:
        r = await klien.post(f"/api/outbound/loading-check/{s['id']}/scan-label", headers=d["adm"], json={"code": u["roll_no"], "reason": IZIN})
        assert r.status_code == 200, r.text
    r = await klien.post(f"/api/outbound/loading-check/{s['id']}/complete", headers=d["h_gdg"])
    assert r.status_code == 200 and r.json()["result"] == "clean", r.text
    x = await _berangkat(klien, d, so, r2)
    assert x.status_code == 200, x.text
    baris = await sj(db, so["id"])
    assert [(b["rencana_id"], b["qty"]) for b in baris] == [(r2, 50)]
    assert (await so_kini(db, so["id"]))["status"] != "shipped"


async def test_izin_satu_kiriman_tidak_membebaskan_kiriman_lain(klien, db, d):
    so, r1, r2 = await _dua_kiriman(klien, db, d)
    await ambil_semua(klien, db, d, so["id"], rencana_id=r2)
    lc = await _izinkan(klien, d, so, r2)
    assert len(lc["manifest"]) == 2, "hanya dua roll yang dilihat penyetujunya"
    assert (await _berangkat(klien, d, so, r2)).status_code == 200
    await ambil_semua(klien, db, d, so["id"], rencana_id=r1)
    x = await _berangkat(klien, d, so, r1)
    assert x.status_code == 400 and "belum bertag" in x.text, x.text
    x = await klien.post(f"/api/outbound/so/{so['id']}/dispatch-batch", headers=d["h_gdg"], params={"warehouse_id": d["wid"]}, json={"roll_ids": []})
    assert x.status_code in (400, 409) and len(await sj(db, so["id"])) == 1, "tanpa menyebut kirimannya juga tidak lolos"
    k1 = await _keadaan(klien, d, so, r1)
    assert k1["last_result"] is None and sorted(k1["untagged_rolls"]) == await _nomor(db, so, r1)
    await _izinkan(klien, d, so, r1)
    assert (await _berangkat(klien, d, so, r1)).status_code == 200
    assert (await so_kini(db, so["id"]))["status"] == "shipped"


async def test_dua_izin_dua_kiriman_berlaku_bersama(klien, db, d):
    so, r1, r2 = await _dua_kiriman(klien, db, d)
    await ambil_semua(klien, db, d, so["id"])
    await _izinkan(klien, d, so, r2)
    x = await _berangkat(klien, d, so, r1)
    assert x.status_code == 400, "kiriman pertama belum diizinkan"
    await _izinkan(klien, d, so, r1)
    assert (await _keadaan(klien, d, so, r2))["last_result"]["result"] == "override"
    # PP-03 (A08): dua kiriman = dua truk. Satu tombol untuk keduanya sekaligus ditolak; masing-masing berangkat dengan truknya
    x = await klien.post(f"/api/outbound/so/{so['id']}/dispatch-batch", headers=d["h_gdg"], params={"warehouse_id": d["wid"]},
                         json={"roll_ids": [e["roll_id"] for al in (await so_kini(db, so["id"]))["allocations"] for e in al["rolls"]]})
    assert x.status_code == 409 and not await sj(db, so["id"]), x.text
    for rid in (r1, r2):
        x = await _berangkat(klien, d, so, rid)
        assert x.status_code == 200, x.text
    assert {b["rencana_id"] for b in await sj(db, so["id"])} == {r1, r2}


async def test_cek_satu_kiriman_tidak_menahan_kiriman_lain(klien, db, d):
    so, r1, r2 = await _dua_kiriman(klien, db, d, label=True)
    await ambil_semua(klien, db, d, so["id"])
    r = await klien.post(f"/api/outbound/so/{so['id']}/loading-check/start", headers=d["h_gdg"], params={"warehouse_id": d["wid"], "rencana_id": r1})
    assert r.status_code == 200 and len(r.json()["expected"]) == 2, r.text
    assert (await _keadaan(klien, d, so, r2))["open_session"] is None
    assert (await _keadaan(klien, d, so, r1))["open_session"]["id"] == r.json()["id"]
    x = await _berangkat(klien, d, so, r2)
    assert x.status_code == 200, x.text
    x = await _berangkat(klien, d, so, r1)
    assert x.status_code == 400 and "masih berjalan" in x.text, x.text


async def _ambil_satu(klien, db, d, so, ke):
    t, = [x for x in await tugas(db, so["id"])]
    rid = so["allocations"][0]["rolls"][ke]["roll_id"]
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": rid})
    assert r.status_code == 200, r.text
    return rid


async def test_ambil_sebagian_berangkat_dulu_dan_roll_susulan_butuh_izin_baru(klien, db, d):
    a = await barang(db, d, "Katun Sebagian", rol=(25, 25))
    await _tanpa_label(db, a)
    so = await pesan(klien, db, d, [(a, 50)])
    satu = await _ambil_satu(klien, db, d, so, 0)
    lc = await _izinkan(klien, d, so)
    assert [m["roll_id"] for m in lc["manifest"]] == [satu]
    dua = await _ambil_satu(klien, db, d, so, 1)      # diambil sesudah izinnya diberikan
    k = await _keadaan(klien, d, so)
    nomor = (await db.inventory_rolls.find_one({"id": dua}))["roll_no"]
    assert k["roll_susulan"] == [nomor]
    x = await _berangkat(klien, d, so)
    assert x.status_code == 400 and nomor in x.text, x.text
    await _izinkan(klien, d, so)
    assert (await _keadaan(klien, d, so))["roll_susulan"] == []
    assert (await _berangkat(klien, d, so)).status_code == 200


async def test_izin_hanya_untuk_roll_yang_tampil_di_layar_penyetuju(klien, db, d):
    a = await barang(db, d, "Katun Terlihat", rol=(25, 25))
    await _tanpa_label(db, a)
    so = await pesan(klien, db, d, [(a, 50)])
    satu = await _ambil_satu(klien, db, d, so, 0)
    await _ambil_satu(klien, db, d, so, 1)            # masuk sesudah layar penyetuju dimuat
    lc = await _izinkan(klien, d, so, roll_ids=[satu])
    assert [m["roll_id"] for m in lc["manifest"]] == [satu]
    assert (await _berangkat(klien, d, so)).status_code == 400
    await _izinkan(klien, d, so, status=400, roll_ids=["roll_lain"])


async def test_izin_lama_yang_memuat_roll_di_rak_tidak_membebaskan_roll_susulan(klien, db, d):
    """Data lama: hasil yang tersimpan sebelum perubahan ini memuat semua roll pesanan, juga yang belum diambil."""
    a = await barang(db, d, "Katun Izin Lama", rol=(25, 25))
    await _tanpa_label(db, a)
    so = await pesan(klien, db, d, [(a, 50)])
    await _ambil_satu(klien, db, d, so, 0)
    from core_utils import now_iso
    lama = {"session_id": None, "result": "override", "reason": IZIN, "by": "Pak Lama", "warehouse_id": d["wid"], "checked_at": now_iso(),
            "manifest": [{"roll_id": e["roll_id"], "length": 25.0} for e in so["allocations"][0]["rolls"]]}
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"loading_check": lama, f"loading_checks.{d['wid']}": lama}})
    await _ambil_satu(klien, db, d, so, 1)
    x = await _berangkat(klien, d, so)
    assert x.status_code == 400, x.text


async def test_roll_yang_diambil_selagi_surat_jalan_terbit_ikut_diperiksa(klien, db, d):
    """Pemeriksaannya diulang di dalam kunci pesanan: roll yang masuk sesudah pemeriksaan pertama tidak ikut terbawa."""
    a = await barang(db, d, "Katun Balapan", rol=(25, 25))
    await _tanpa_label(db, a)
    so = await pesan(klien, db, d, [(a, 50)])
    await _ambil_satu(klien, db, d, so, 0)
    await _izinkan(klien, d, so)
    from services import loading_check_service as lcs
    asli, sekali = lcs.dispatch_guard, []

    async def lalu_ada_yang_mengambil(*x, **kw):
        await asli(*x, **kw)
        if not sekali:
            sekali.append(1)
            await _ambil_satu(klien, db, d, so, 1)
    mp = pytest.MonkeyPatch()
    mp.setattr(lcs, "dispatch_guard", lalu_ada_yang_mengambil)
    try:
        x = await _berangkat(klien, d, so)
    finally:
        mp.undo()
    # PP-03 (A08): yang berangkat hanya roll di layar penekannya. Roll susulan tetap di gudang, tidak terbawa
    satu, dua = [e["roll_id"] for e in so["allocations"][0]["rolls"]]
    assert sekali and x.status_code == 200, x.text
    assert [y["roll_id"] for s in await sj(db, so["id"]) for y in s["rolls"]] == [satu]
    r = await db.inventory_rolls.find_one({"id": dua})
    assert (r["status"], r["warehouse_id"]) == ("picked", d["wid"]) or r["status"] in ("committed", "staged"), r["status"]


async def test_kirim_satu_barang_hanya_menilai_barang_itu(klien, db, d):
    a, b = await barang(db, d, "Katun Berlabel", rol=(50,)), await barang(db, d, "Katun Polos", rol=(50,))
    await _tanpa_label(db, b)
    so = await pesan(klien, db, d, [(a, 50), (b, 50)])
    # PP-03 (A08): kirim per barang ditutup. Dua barang yang berangkat sendiri-sendiri = dua truk, dan tiap truk menilai muatannya sendiri
    truk = {}
    for p in (a, b):
        r, = await pk.kiriman(klien, d, so["id"])
        truk[p] = (await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": p, "qty": 50}]))["id"]
    await ambil_semua(klien, db, d, so["id"])
    x = await pk.kirim_muatan(klien, d, so["id"], pj=truk[b])
    assert x.status_code == 400 and "1 roll belum bertag" in x.text, x.text
    x = await pk.kirim_muatan(klien, d, so["id"], pj=truk[a])
    assert x.status_code == 200, x.text
    assert [s["product_id"] for s in await sj(db, so["id"])] == [a]


async def test_periksa_siap_dan_surat_jalan_perjalanan_per_kiriman(klien, db, d):
    so, r1, r2 = await _dua_kiriman(klien, db, d)
    await ambil_semua(klien, db, d, so["id"], rencana_id=r2)
    await _izinkan(klien, d, so, r2)
    r = await klien.post("/api/logistics/trip/check", headers=d["h_log"], json={"kiriman": [
        {"order_id": so["id"], "rencana_id": r1}, {"order_id": so["id"], "rencana_id": r2}]})
    assert r.status_code == 200, r.text
    assert {x["rencana_id"]: x["ready"] for x in r.json()["rows"]} == {r1: False, r2: True}
    await ambil_semua(klien, db, d, so["id"], rencana_id=r1)      # sudah diambil, belum dicek: tidak menahan kiriman 2
    rr = {x["id"]: x for x in (await pk.rencana(klien, d, so["id"]))["rencana"]}
    p = await pk.perjalanan(klien, d, pk.armada(d, driver_user_id=""), [
        {"order_id": so["id"], "rencana_id": x, "versi": rr[x]["versi"]} for x in (r1, r2)])
    x = (await pk.terbit_truk(klien, d, p['id'], h=d["h_log"], status=None)).json()
    assert [t["rencana_id"] for t in x["terbit"]] == [r2] and len(x["belum"]) == 1 and "bertag" in x["belum"][0]["sebab"], x


async def test_alat_baca_menghitung_roll_yang_sudah_diambil(klien, db, d):
    """Daftar kerja alat baca label memakai hitungan yang sama dengan cek muatnya."""
    from services import handheld_tasks as ht
    so, r1, r2 = await _dua_kiriman(klien, db, d, label=True)
    await ambil_semua(klien, db, d, so["id"], rencana_id=r2)

    class Ctx:
        warehouse_ids, entity_ids, warehouses, actor_name = [d["wid"]], [pk.KSC], [{"id": d["wid"], "name": "Gudang"}], "uji"

        def wh_name(self, _):
            return "Gudang"

        def can(self, *_):
            return True
    per = {x["doc_id"]: x for x in await ht._list_outbound(Ctx(), "outbound_so", 100)}
    baris, lain = per[ht.gabung_doc(so["id"], d["wid"], "", r2)], per[ht.gabung_doc(so["id"], d["wid"], "", r1)]      # PP-03: satu baris per kiriman
    assert baris["expected_count"] == 2 and baris["ready"] and lain["expected_count"] == 0 and not lain["ready"], (baris, lain)


async def test_potongan_sample_kiriman_lain_tidak_menahan(db, d):
    """Hasil potong yang belum diserahkan ke Admin Cutting hanya menahan kiriman yang memuatnya."""
    from core_utils import new_id
    from services.cutting_service import pending_handoffs
    oid, r1, r2 = new_id("so"), new_id("rk"), new_id("rk")
    await db.sales_orders.insert_one({"id": oid, "rencana_kirim": [{"id": r, "status": "rencana", "baris": []} for r in (r1, r2)]})
    t = {"id": new_id("task"), "order_id": oid, "task_subtype": "sample_cut", "roll_id": new_id("roll"), "status": "packing",
         "child_roll_no": "R-POTONG", "rencana_id": r2}
    await db.wms_tasks.insert_one(dict(t))
    assert await pending_handoffs(oid) == ["R-POTONG"] == await pending_handoffs(oid, r2) == await pending_handoffs(oid, "", t["id"])
    assert await pending_handoffs(oid, r1) == [] == await pending_handoffs(oid, "", "tugas_lain")


async def test_pesanan_satu_kiriman_tidak_menulis_kolom_tanpa_nama(klien, db, d):
    """MongoDB asli menolak nama kolom kosong (DB uji menerimanya): izin dan cek muat pesanan yang tidak dipecah dulu gagal disimpan."""
    a = await barang(db, d, "Katun Muat Utuh", rol=(25, 25))
    await _tanpa_label(db, a)
    so = await pesan(klien, db, d, [(a, 50)])
    await ambil_semua(klien, db, d, so["id"])
    lc = await _izinkan(klien, d, so)
    kini = await so_kini(db, so["id"])
    assert lc["rencana_ids"] == [] and not kini.get("loading_checks_kiriman") and kini["loading_checks"][d["wid"]]["result"] == "override"
    assert (await _berangkat(klien, d, so)).status_code == 200


async def test_daftar_ambil_menyebut_untuk_siapa_ke_mana_dan_raknya(klien, db, d):
    """MEJA-PERAN (tinjauan 28 Des, temuan 5): rincian "Siapkan barang keluar" cukup untuk memutuskan, per kiriman."""
    so, r1, r2 = await _dua_kiriman(klien, db, d)
    per = {t["rencana_id"]: t for t in await tugas(db, so["id"])}
    isi = {rid: (await klien.get(f"/api/outbound/tasks/{per[rid]['id']}/pick-list", headers=d["h_gdg"])).json() for rid in (r1, r2)}
    for ke, rid in enumerate((r1, r2), 1):
        t = isi[rid]["tugas"]
        assert t["customer_name"] == so["customer_name"] and t["order_number"] == so["number"] and t["kiriman_ke"] == ke
        assert t["tanggal_kirim"] == hari(1 if ke == 1 else 3) and t["alamat_tujuan"] and t["product_name"]
    assert isi[r1]["tugas"]["alamat_tujuan"] != isi[r2]["tugas"]["alamat_tujuan"]
    # roll lama hanya menyimpan id raknya: nama raknya dicari dari denah gudangnya
    wh = await db.warehouses.find_one({"id": d["wid"]}, {"_id": 0})
    rid0 = isi[r1]["rolls"][0]["id"]
    try:
        await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"zones": [{"id": "z1", "name": "Zona A", "racks": [
            {"id": "rk1", "name": "Rak 3", "bins": [{"id": "bin_meja_1", "code": "A-03-1"}]}]}]}})
        await db.inventory_rolls.update_one({"id": rid0}, {"$set": {"bin_id": "bin_meja_1"}, "$unset": {"bin_code": "", "location_code": ""}})
        r = (await klien.get(f"/api/outbound/tasks/{per[r1]['id']}/pick-list", headers=d["h_gdg"])).json()["rolls"]
        assert next(x for x in r if x["id"] == rid0)["bin_code"].endswith("A-03-1")
    finally:
        await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"zones": wh["zones"]}} if "zones" in wh else {"$unset": {"zones": ""}})
