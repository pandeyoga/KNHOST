"""BM-1 (catatan pemilik 28 Des no 2) — lot pemasok, kamus pemasok, dan roll surat jalan yang ditekan dua petugas.

Satu kedatangan sering berisi beberapa lot. Kartu lot dulu memakai nomor lot pemasok PERTAMA untuk semuanya, jadi klaim ke pemasok menyebut lot yang salah.
Satu kode pemasok bisa dipakai beberapa warna; kamus hasil belajar dulu hanya mengingat kodenya, jadi surat jalan RED dikenali sebagai barang biru.
"""
import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu import AKTOR_UJI
from pembantu_bsk import HARI, baris_grn_tiruan as larik, gudang, pemasok, produk, uid
from services import dn_rules as R

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


async def _po(db, *barang):
    """PO berisi `barang` = [(nama, yard)], satu tugas terima per barang. → (po, [id tugas], pemasok, gudang)."""
    wid, sid = await gudang(db, KSC), await pemasok(db, KSC)
    po = {"id": uid("po"), "entity_id": KSC, "status": "approved", "supplier_id": sid, "supplier_name": "Pemasok Uji BM1", "warehouse_id": wid, "tax_mode": "non_ppn",
          "items": [], "timeline": [], "created_at": now_iso(), "ppn_amount": 0.0}
    po["po_number"], tugas = f"PO/BM1/{po['id'][-8:]}", []
    for i, (nama, yard) in enumerate(barang, 1):
        pid = await produk(db, nama)
        po["items"].append({"line_id": f"L{i}", "product_id": pid, "sku": f"SKU-{pid}", "product_name": nama, "unit": "yard", "quantity": yard, "price": 20_000.0,
                            "discount_percent": 0.0, "subtotal": yard * 20_000.0, "line_total": yard * 20_000.0, "received_qty": 0.0})
        tugas.append(uid("tsk"))
        await db.wms_tasks.insert_one({"id": tugas[-1], "flow_type": "inbound", "status": "waiting_goods", "po_id": po["id"], "po_number": po["po_number"], "product_id": pid,
                                       "product_name": nama, "sku": f"SKU-{pid}", "warehouse_id": wid, "entity_id": KSC, "unit": "yard", "expected_qty": yard, "quantity": 0.0,
                                       "received_qty": 0.0, "created_at": now_iso()})
    total = sum(x["line_total"] for x in po["items"])
    await db.purchase_orders.insert_one({**po, "total_amount": total, "net_subtotal": total, "grand_total": total})
    return po, tugas, sid, wid


async def _mulai(klien, h, po, sid, baris):
    """Kedatangan sampai siap dihitung. `baris` = [(id tugas, yard, jumlah roll, lot di surat jalan, [panjang per roll])]."""
    g = await _ok(await klien.post("/api/goods-receipts", headers=h, json={"partner_type": "supplier", "partner_id": sid, "po_ids": [po["id"]]}))
    url = f"/api/goods-receipts/{g['id']}"
    g = await _ok(await klien.post(f"{url}/manual-entry", headers=h, json={"expected_version": g["version"]}))
    g = await _ok(await klien.patch(f"{url}/dn", headers=h, json={"expected_version": g["version"], "number": f"SJ-{g['id'][-6:]}", "date": HARI}))
    for n, (tid, yard, roll, lot, panjang) in enumerate(baris, 1):
        g = await _ok(await klien.post(f"{url}/lines", headers=h, json={"expected_version": g["version"], "description": f"Baris {n}", "target": {"type": "po_task", "task_id": tid},
                                                                       "declared": {"qty": yard, "unit": "yard", "rolls": roll, "lot": lot}}))
        if panjang:
            g = await _ok(await klien.patch(f"{url}/lines/{n}", headers=h, json={"expected_version": g["version"], "expected_rolls": [
                {"length": p, "length_unit": "yard", "lot": lt, "grade": ""} for p, lt in panjang]}))
    return await _ok(await klien.post(f"{url}/start-count", headers=h, json={"expected_version": g["version"]})), url


async def _hitung(klien, h, url, baris, **isi):
    return await klien.post(f"{url}/lines/{baris}/rolls", headers=h, json={"length_unit": "yard", "grade": "A", **isi})


async def _tutup(klien, h, db, url):
    g = await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]}, {"_id": 0})
    if g["status"] == "counting":
        g = await _ok(await klien.post(f"{url}/finish-count", headers=h, json={"expected_version": g["version"]}))
    with larik():
        return await _ok(await klien.post(f"{url}/close", headers=h, json={"expected_version": g["version"]}))


async def _kartu(db, pids):
    """{lot pemasok di kartu lot: lot pemasok di roll-rollnya}."""
    out = []
    async for lot in db.inventory_lots.find({"product_id": {"$in": pids}}, {"_id": 0}):
        out.append((lot["supplier_lot"], sorted({r["supplier_lot"] async for r in db.inventory_rolls.find({"lot_id": lot["id"]}, {"_id": 0, "supplier_lot": 1})})))
    return sorted(out)


# ═══ Lot pemasok ═════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_dua_lot_satu_barang(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun dua lot", 148.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 148.0, 3, "", [])])
    for panjang, lot in ((50, "72315"), (50, "72315"), (48, "72316")):
        await _ok(await _hitung(klien, kepala_admin, url, 1, length=panjang, lot=lot))
    await _tutup(klien, kepala_admin, db, url)
    assert await _kartu(db, [po["items"][0]["product_id"]]) == [("72315", ["72315"]), ("72316", ["72316"])]


async def test_lot_dikosongkan_memakai_lot_barisnya(db, klien, kepala_admin):
    """Dua baris surat jalan, barangnya sama, lotnya beda. Petugas tidak mengetik lot: rollnya ikut lot baris yang dihitung, bukan lot baris pertama."""
    po, (t,), sid, _ = await _po(db, ("Katun dua baris", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 50.0, 1, "81001", []), (t, 50.0, 1, "81002", [])])
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50))
    await _ok(await _hitung(klien, kepala_admin, url, 2, length=50))
    await _tutup(klien, kepala_admin, db, url)
    assert await _kartu(db, [po["items"][0]["product_id"]]) == [("81001", ["81001"]), ("81002", ["81002"])]


async def test_label_tanpa_lot_tidak_ditebak(db, klien, kepala_admin):
    """Cara lama (Terima per PO): tiga label, dua lot, satu tanpa lot. Yang tanpa lot tidak diberi lot milik roll lain."""
    po, (t,), sid, _ = await _po(db, ("Katun label", 150.0))
    for i, lot in enumerate(("90001", "90002", "")):
        await _ok(await klien.post(f"/api/inbound/tasks/{t}/scan-label", headers=kepala_admin, json={"raw": "", "manual": {
            "supplier_roll_no": uid("R"), "declared_length": 50, "length_unit": "yard", "lot": lot, "reason": "no_barcode"}}))
    await _ok(await klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={}))
    assert await _kartu(db, [po["items"][0]["product_id"]]) == [("", [""]), ("90001", ["90001"]), ("90002", ["90002"])]


async def test_satu_lot_diketik_di_penerimaan(db, klien, kepala_admin):
    """Yang memang hanya punya satu isian tetap memakainya untuk semua dye lot."""
    from schemas import GRCompletePayload
    from services.inbound_complete_service import complete_task
    po, (t,), _, _ = await _po(db, ("Katun satu isian", 100.0))
    await db.wms_tasks.update_one({"id": t}, {"$set": {"status": "qc_check", "quantity": 100.0, "received_qty": 100.0}})
    await complete_task(t, GRCompletePayload(supplier_lot="55001", rolls=[{"length": 60, "dye_lot": "D1"}, {"length": 40, "dye_lot": "D2"}]), AKTOR_UJI)
    assert await _kartu(db, [po["items"][0]["product_id"]]) == [("55001", ["55001"]), ("55001", ["55001"])]


async def test_lot_wajib_ditolak_sebelum_ditutup(db, klien, kepala_admin, monkeypatch):
    """Nomor lot pemasok diwajibkan: roll tanpa lot menahan penutupan sebelum ada yang ditulis, bukan lolos memakai lot roll lain."""
    from services import lot_service
    asli = lot_service.get_settings

    async def wajib(ent):
        return {**await asli(ent), "enforcement_mode": "block", "require_supplier_lot": True, "require_dye_lot": False}
    monkeypatch.setattr(lot_service, "get_settings", wajib)
    po, (t,), sid, _ = await _po(db, ("Katun lot wajib", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, lot="60001"))
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50))
    g = await _ok(await klien.post(f"{url}/finish-count", headers=kepala_admin, json={"expected_version": (await db.goods_receipts.find_one({"id": url.rsplit('/', 1)[1]}))["version"]}))
    r = await klien.post(f"{url}/close", headers=kepala_admin, json={"expected_version": g["version"]})
    assert r.status_code == 400 and "lot supplier" in r.text.lower(), r.text
    assert (await db.goods_receipts.find_one({"id": g["id"]}))["status"] == "reconcile"


async def test_skrip_lapor_kartu_lama(db):
    """Kartu lot yang terlanjur salah didaftar, tidak ditulis."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("cek_lot", Path(__file__).resolve().parents[2] / "scripts" / "cek_data_2026_12_29_lot_pemasok.py")
    cek = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cek)
    tag = uid("k")

    async def kartu(nama, tercatat, celup, *rolls, **lain):
        await db.inventory_lots.insert_one({"id": f"{tag}{nama}", "lot_number": f"{tag}{nama}", "supplier_lot": tercatat, "dye_lot": celup, "source": "receiving",
                                            "source_ref": {"type": "wms_task", "id": lain.pop("tugas", f"{tag}T")}, **lain})
        for i, r in enumerate(rolls):
            await db.inventory_rolls.insert_one({"id": uid("roll"), "roll_no": f"{tag}{nama}{i}", "lot_id": f"{tag}{nama}", **r})
    await kartu("benar", "72315", "72315", {"supplier_lot": "72315"})
    await kartu("salah", "72315", "72316", {"supplier_lot": "72316"}, {"supplier_lot": "72316"})
    await kartu("campur", "72315", "72315", {"supplier_lot": "72315"}, {"supplier_lot": "72319"})
    await kartu("ikut", "72315", "LOT-PO-1", {"supplier_lot": "72315"})
    await kartu("gabungan", "1", "1", {"supplier_lot": "2"}, source="merge")
    await kartu("diubah", "BARU", "1", {"supplier_lot": "2"}, identity_history=[{"field": "supplier_lot", "before": "2", "after": "BARU"}])
    await db.goods_receipts.insert_one({"id": f"{tag}G", "number": f"{tag}G", "status": "closed", "lines": [{"line_no": 1, "declared": {"lot": "A"}}, {"line_no": 2, "declared": {"lot": "B"}}]})
    await kartu("baris", "A", "LOT-PO-2", {"supplier_lot": "A", "grn_id": f"{tag}G", "grn_line_no": 1}, {"supplier_lot": "A", "grn_id": f"{tag}G", "grn_line_no": 2}, tugas=f"{tag}U")
    sebelum = [await db[k].find({}, {"_id": 0}).to_list(None) for k in ("inventory_lots", "inventory_rolls", "goods_receipts")]
    hasil = {r["lot"].removeprefix(tag): (r["golongan"], r["seharusnya"]) for r in await cek.periksa(db) if r["lot"].startswith(tag)}
    assert hasil == {"salah": ("nomor lot lain", "72316"), "campur": ("rollnya campur", ""), "ikut": ("roll ikut-ikutan", ""), "baris": ("roll ikut-ikutan", "A, B")}
    assert sebelum == [await db[k].find({}, {"_id": 0}).to_list(None) for k in ("inventory_lots", "inventory_rolls", "goods_receipts")]
    # kartu yang lahir sesudah perbaikan (uji di atas) tidak dilaporkan
    assert not [r for r in await cek.periksa(db) if not r["lot"].startswith(tag)]


# ═══ Jalan lain yang mencatat lot ════════════════════════════════════════════════════════════════════════════════════
async def test_jalan_lain_tidak_saling_menimpa(db, klien, kepala_admin):
    """Hasil makloon, Barang Masuk Manual, dan Pendaftaran awal melahirkan roll lewat satu pintu, satu kartu per lot: nomor lot satu roll tidak pindah ke yang lain."""
    from services.roll_service import create_inbound_roll
    wid = await gudang(db, KSC)
    for asal, ref in (("makloon", {"type": "makloon_order", "id": uid("mko"), "number": "MKO-1"}), ("manual", {"type": "manual_receipt", "id": uid("bmm"), "number": "BMM-1"}),
                      ("adjustment", {"type": "initial_registration", "session_id": uid("reg"), "line_id": "L"})):
        pid = await produk(db, f"Kain {asal}")
        for lot in ("A-1", "A-2", "A-1"):
            await create_inbound_roll(pid, wid, KSC, 50, acquired_via="manual_receipt", ref_id=ref.get("id") or ref["session_id"], lot=lot, dye_lot=lot, lot_source=asal, lot_source_ref=ref, created_by="Uji")
        kartu = await db.inventory_lots.find({"product_id": pid}, {"_id": 0}).to_list(10)
        assert sorted(x["dye_lot"] for x in kartu) == ["A-1", "A-2"], asal
        for x in kartu:
            assert {r["dye_lot"] async for r in db.inventory_rolls.find({"lot_id": x["id"]}, {"_id": 0, "dye_lot": 1})} == {x["dye_lot"]}


# ═══ Kamus pemasok ═══════════════════════════════════════════════════════════════════════════════════════════════════
MERAH = {"id": "t_merah", "product_id": "p_merah", "product_name": "Katun Merah"}
BIRU = {"id": "t_biru", "product_id": "p_biru", "product_name": "Katun Biru"}


def _baca(kode="K-20", warna="", nama="COTTON"):
    return {"item_code": kode, "description": nama, "color": warna, "source": "ocr"}


def _ajar(*pasangan):
    from services.supplier_dn_profile_service import _item_learnings
    return _item_learnings({"lines": [{"read": _baca(*b), "verified": True, "target": {"product_id": p}} for b, p in pasangan]})


def _cocok(m):
    return m["status"], m["task_id"]


def test_kode_dua_warna_diingat_per_warna():
    kamus = _ajar((("K-20", "RED 12"), "p_merah"), (("K-20", "BLUE 04"), "p_biru"))
    assert _cocok(R.match_line(_baca(warna="RED 12"), [MERAH, BIRU], [], kamus)) == ("exact", "t_merah")
    assert _cocok(R.match_line(_baca(warna="red-12"), [MERAH, BIRU], [], kamus)) == ("exact", "t_merah")
    assert _cocok(R.match_line(_baca(warna="BLUE 04"), [MERAH, BIRU], [], kamus)) == ("exact", "t_biru")


def test_warna_tidak_terbaca_tidak_ditebak():
    kamus = _ajar((("K-20", "RED 12"), "p_merah"), (("K-20", "BLUE 04"), "p_biru"))
    m = R.match_line(_baca(), [MERAH, BIRU], [], kamus)
    assert _cocok(m) == ("ambiguous", "") and set(m["candidates"]) == {"t_merah", "t_biru"} and "beberapa warna" in m["alasan"]
    m = R.match_line(_baca(), [MERAH], [], kamus)          # di PO ini tinggal satu yang mungkin
    assert _cocok(m) == ("probable", "t_merah") and m["alasan"]


def test_warna_baru_untuk_kode_yang_dikenal():
    kamus = _ajar((("K-20", "BLUE 04"), "p_biru"))
    m = R.match_line(_baca(warna="RED 12"), [MERAH, BIRU], [{"product_id": "p_biru", "supplier_sku": "K-20"}], kamus)
    assert _cocok(m) == ("ambiguous", "") and "RED 12" in m["alasan"]
    m = R.match_line(_baca(warna="RED 12"), [BIRU], [], kamus)
    assert _cocok(m) == ("probable", "t_biru") and m["alasan"]


def test_kamus_lama_tanpa_warna_tidak_lagi_pasti():
    lama = {"code:K-20": {"product_id": "p_biru", "text": "K-20", "count": 3}}
    m = R.match_line(_baca(warna="RED 12"), [MERAH, BIRU], [], lama)
    assert _cocok(m) == ("ambiguous", "") and m["alasan"]
    assert _cocok(R.match_line(_baca(warna="Biru"), [MERAH, {**BIRU, "internal_color": "Biru"}], [], lama)) == ("probable", "t_biru")
    assert _cocok(R.match_line(_baca(), [MERAH, BIRU], [], lama)) == ("exact", "t_biru")      # surat jalannya memang tidak menulis warna


def test_kode_di_barang_pemasok_ikut_dicek_warnanya():
    barang = [{"product_id": "p_biru", "supplier_sku": "K-20"}]
    biru = {**BIRU, "supplier_colors": [{"supplier_color_name": "BLUE 04"}]}
    m = R.match_line(_baca(warna="RED 12"), [MERAH, biru], barang)
    assert _cocok(m) == ("ambiguous", "") and m["alasan"]
    assert _cocok(R.match_line(_baca(warna="BLUE 04"), [MERAH, biru], barang)) == ("exact", "t_biru")
    assert _cocok(R.match_line(_baca(warna="BLUE"), [MERAH, biru], barang)) == ("exact", "t_biru")
    assert _cocok(R.match_line(_baca(warna="RED 12"), [MERAH, BIRU], barang)) == ("exact", "t_biru")      # warna pemasoknya belum pernah dicatat
    assert _cocok(R.match_line(_baca(warna="RED"), [MERAH, {**BIRU, "supplier_colors": [{"supplier_color_code": "B4"}]}], barang)) == ("exact", "t_biru")      # hanya kodenya yang tercatat


async def test_belajar_dua_kali(db):
    """Kode tanpa warna yang ditunjuk ke dua barang tidak "pasti"; koreksi menjadi pasti lagi sesudah dipastikan dua kali."""
    from services.supplier_dn_profile_service import learn_from_grn
    sid = uid("sup")

    async def ajar(*pasangan):
        return (await learn_from_grn({"id": uid("grn"), "entity_id": KSC, "partner_id": sid, "partner_name": "P", "partner_type": "supplier", "lines": [
            {"line_no": i, "read": _baca(*b), "verified": True, "target": {"product_id": p, "product_name": p}} for i, (b, p) in enumerate(pasangan, 1)]}))["item_map"]
    dua = await ajar((("K-7",), "p_merah"), (("K-7",), "p_biru"))
    assert _cocok(R.match_line(_baca("K-7"), [MERAH, BIRU], [], dua))[0] != "exact"
    await ajar((("K-8", "RED"), "p_biru"))
    ganti = await ajar((("K-8", "RED"), "p_merah"))
    assert _cocok(R.match_line(_baca("K-8", "RED"), [MERAH, BIRU], [], ganti)) == ("probable", "t_merah")
    pasti = await ajar((("K-8", "RED"), "p_merah"))
    assert _cocok(R.match_line(_baca("K-8", "RED"), [MERAH, BIRU], [], pasti)) == ("exact", "t_merah")
    assert pasti["code:K-8|red"]["text"] == "K-8 RED"


async def test_warna_barang_pemasok_ikut_dibaca(db):
    from services.goods_receipt_ocr_service import _enrich_supplier_names
    pid = await produk(db, "Katun kamus")
    tugas = [{"id": "t", "product_id": pid}]
    await _enrich_supplier_names(tugas, [{"product_id": pid, "supplier_item_name": "CTN", "supplier_color": "BLUE 04", "supplier_color_code": "B4"}], "sup_x")
    assert [(v["supplier_color_name"], v["supplier_color_code"]) for v in tugas[0]["supplier_colors"]] == [("BLUE 04", "B4")]


# ═══ Roll surat jalan yang sama ══════════════════════════════════════════════════════════════════════════════════════
async def test_roll_yang_sama_ditekan_dua_kali(db, klien, kepala_admin, monkeypatch):
    """Petugas kedua membuka layar sebelum roll itu dicatat petugas pertama. (Yang benar-benar bersamaan: `scripts/uji_mati/terima.py sama`.)"""
    from services import goods_receipt_service as gs
    po, (t,), sid, _ = await _po(db, ("Katun ditekan dua kali", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    asli, sekali = gs.wajib_roll_belum_dihitung, []

    async def menyela(*a, **kw):
        if not sekali:
            sekali.append(1)      # roll dicatat petugas lain sesudah kedatangannya dibaca, sebelum rollnya ditulis; barisnya belum sempat dihitung ulang
            rid = uid("roll")
            await db.wms_tasks.update_one({"id": t}, {"$push": {"scan_log": {"roll_id": rid}}, "$inc": {"received_qty": 50.0}})
            await db.inventory_rolls.insert_one({"id": rid, "roll_no": uid("RL"), "grn_id": url.rsplit("/", 1)[1], "grn_task_id": t, "grn_line_no": 1, "grn_expected_seq": 1,
                                                 "status": "receiving", "length_initial": 50.0, "actual_task_qty": 50.0, "unit": "yard", "created_at": now_iso()})
        return await asli(*a, **kw)
    monkeypatch.setattr(gs, "wajib_roll_belum_dihitung", menyela)
    r = await _hitung(klien, kepala_admin, url, 1, length=50, lot="L1", expected_seq=1)
    assert r.status_code == 409 and "sudah" in r.text, r.text
    assert await db.inventory_rolls.count_documents({"grn_id": url.rsplit("/", 1)[1]}) == 1
    g = await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]})
    assert g["lines"][0]["counted"]["rolls"] == 1 and g["lines"][0]["expected_rolls"][0]["status"] == "counted"      # layarnya ikut dibetulkan
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, lot="L1", expected_seq=2))
