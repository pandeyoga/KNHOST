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


@pytest.fixture
def lot_wajib(monkeypatch):
    from services import lot_service
    asli = lot_service.get_settings

    async def wajib(ent=""):
        return {**await asli(ent), "enforcement_mode": "block", "require_supplier_lot": True, "require_dye_lot": True}
    monkeypatch.setattr(lot_service, "get_settings", wajib)


async def _label(klien, h, url, nomor, panjang=50, lot=""):
    return await klien.post(url, headers=h, json={"raw": "", "manual": {"supplier_roll_no": nomor, "declared_length": panjang, "length_unit": "yard", "lot": lot}})


async def test_nomor_yang_diketik_selalu_dipakai(db, klien, kepala_admin, lot_wajib):
    """Satu roll sudah bernomor SL-1, satu tanpa nomor, dan orangnya mengetik SL-1 untuk seluruh penerimaan: itu jawabannya, bukan tebakan."""
    po, (t,), _, _ = await _po(db, ("Katun diketik", 100.0))
    for lot in ("SL-1", ""):
        await _ok(await _label(klien, kepala_admin, f"/api/inbound/tasks/{t}/scan-label", uid("R"), 50, lot))
    r = await klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={})
    assert r.status_code == 400 and "RL-" in r.text and "50 yard" in r.text and "Nomor lot supplier" in r.text, r.text      # menyebut rollnya dan isian yang harus diisi
    assert not any(x in r.text for x in ("supplier_lot", "dye_lot", "Mode penegakan")), r.text
    await _ok(await klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={"supplier_lot": "SL-1"}))
    assert await _kartu(db, [po["items"][0]["product_id"]]) == [("SL-1", ["SL-1"]), ("SL-1", ["SL-1"])]


async def test_lot_wajib_ditolak_sebelum_ditutup(db, klien, kepala_admin, lot_wajib):
    """Nomor lot pemasok diwajibkan: roll tanpa lot menahan penutupan sebelum ada yang ditulis, bukan lolos memakai lot roll lain."""
    po, (t,), sid, _ = await _po(db, ("Katun lot wajib", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "60001"), (50, "")])])
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1))
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=2))
    g = await _ok(await klien.post(f"{url}/finish-count", headers=kepala_admin, json={"expected_version": (await db.goods_receipts.find_one({"id": url.rsplit('/', 1)[1]}))["version"]}))
    r = await klien.post(f"{url}/close", headers=kepala_admin, json={"expected_version": g["version"]})
    assert r.status_code == 400 and "Roll nomor 2 (RL-" in r.text and "Roll nomor 1" not in r.text and "Hitung ulang" in r.text, r.text
    assert not any(x in r.text for x in ("supplier_lot", "dye_lot", "Mode penegakan")), r.text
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
    # kartu yang lahir sesudah perbaikan (uji di atas) tidak dilaporkan, kecuali yang nomornya memang diketik orang untuk seluruh penerimaan
    assert [(r["golongan"], r["tercatat"]) for r in await cek.periksa(db) if not r["lot"].startswith(tag)] == [("roll ikut-ikutan", "SL-1")]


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


def test_warna_tidak_tertulis_padahal_po_berisi_beberapa_warna():
    """Catatan lama atau baru tanpa warna hanya pasti bila di PO itu tidak ada warna lain dari artikel yang sama."""
    linen = {"id": "t_linen", "product_id": "p_linen", "product_name": "Linen", "artikel": "A2"}
    merah, biru = {**MERAH, "artikel": "A1"}, {**BIRU, "artikel": "A1"}
    for baca in (_baca(), _baca("")):      # dengan kode, dan nama saja
        kamus = {R.desc_key(baca): {"product_id": "p_biru", "text": "x", "count": 3}}
        m = R.match_line(baca, [merah, biru], [], kamus)
        assert _cocok(m) == ("probable", "t_biru") and "beberapa warna" in m["alasan"], m
        assert _cocok(R.match_line(baca, [MERAH, BIRU], [], kamus))[0] != "exact"      # artikelnya belum tercatat: tidak bisa dipastikan
        assert _cocok(R.match_line(baca, [biru, linen], [], kamus)) == ("exact", "t_biru")
        assert _cocok(R.match_line(baca, [biru], [], kamus)) == ("exact", "t_biru")


def test_nama_saja_yang_pernah_diajari_dua_warna():
    kamus = {**_ajar((("", "RED"), "p_merah"), (("", "BLUE"), "p_biru")), **_ajar((("",), "p_biru"))}
    m = R.match_line(_baca(""), [MERAH, BIRU], [], kamus)
    assert _cocok(m) == ("ambiguous", "") and set(m["candidates"]) == {"t_merah", "t_biru"} and "COTTON" in m["alasan"]
    assert _cocok(R.match_line(_baca("", "RED"), [MERAH, BIRU], [], kamus)) == ("exact", "t_merah")
    m = R.match_line(_baca("", "GREEN"), [MERAH, BIRU], [], kamus)
    assert m["status"] != "exact" and "GREEN" in m["alasan"]


def _berwarna(nama="", kode=""):
    return {**BIRU, "supplier_colors": [{"supplier_color_name": nama, "supplier_color_code": kode}]}


@pytest.mark.parametrize("nama, kode, tertulis, pasti", [
    ("BLUE 04", "", "BLUE 04", True), ("BLUE 04", "", "blue-04", True), ("BLUE", "04", "BLUE 04", True), ("NAVY", "12", "12", True), ("NAVY", "B-12", "NAVY B-12", True),
    ("BLUE", "", "LIGHT BLUE", False), ("NAVY BLUE", "", "BLUE", False), ("BLUE 04", "", "BLUE", False), ("BLUE", "", "RED", False),
    ("", "12", "RED 112", False), ("NAVY", "5", "15", False), ("", "R", "GREEN", False), ("", "", "RED", False), ("BLUE", "", "", False)])
def test_warna_barang_pemasok_dibandingkan_utuh(nama, kode, tertulis, pasti):
    m = R.match_line(_baca(warna=tertulis), [MERAH, _berwarna(nama, kode)], [{"product_id": "p_biru", "supplier_sku": "K-20"}])
    assert (m["status"] == "exact") is pasti and bool(m["alasan"]) is not pasti, m
    if pasti:
        assert m["task_id"] == "t_biru"


def test_barang_pemasok_tanpa_warna_sama_sekali():
    """Tidak ada warna di surat jalan maupun di Barang Pemasok: pasti hanya bila di PO itu tidak ada warna lain."""
    barang = [{"product_id": "p_biru", "supplier_sku": "K-20"}]
    assert _cocok(R.match_line(_baca(), [BIRU], barang)) == ("exact", "t_biru")
    m = R.match_line(_baca(), [MERAH, BIRU], barang)
    assert _cocok(m) == ("probable", "t_biru") and m["alasan"]


def test_nomor_warna_tidak_dicari_di_dalam_nomor_lain():
    m = R.match_line({"description": "Cotton", "color": "112"}, [MERAH, _berwarna("", "12")], [])
    assert m["task_id"] != "t_biru"
    assert R.match_line({"description": "Cotton", "color": "NAVY 12"}, [MERAH, _berwarna("", "12")], [])["task_id"] in ("", "t_biru")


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
async def _roll_tertinggal(db, url, t, seq, umur=120, **lain):
    """Server mati sesudah rollnya ditulis, sebelum masuk ke tugasnya."""
    from datetime import datetime, timedelta, timezone
    asal = await db.inventory_rolls.find_one({"grn_id": url.rsplit("/", 1)[1]}, {"_id": 0}) or {}
    rid, tag = uid("roll"), uid("tag")
    await db.rfid_tags.insert_one({"id": tag, "epc": tag, "roll_id": rid, "status": "active"})
    await db.inventory_rolls.insert_one({**asal, "id": rid, "roll_no": uid("RL"), "grn_id": url.rsplit("/", 1)[1], "grn_task_id": t, "grn_line_no": 1, "grn_expected_seq": seq,
                                         "status": "receiving", "length_initial": 50.0, "actual_task_qty": 50.0, "unit": "yard", "rfid_tag_id": None,
                                         "created_at": (datetime.now(timezone.utc) - timedelta(seconds=umur)).isoformat(), **lain})
    return rid, tag


async def _keadaan(db, url, t):
    ln = (await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]}))["lines"][0]
    return ln["counted"]["rolls"], [r["status"] for r in ln.get("expected_rolls") or []], (await db.wms_tasks.find_one({"id": t}))["received_qty"]


async def test_roll_yang_sama_ditekan_dua_kali(db, klien, kepala_admin):
    """(Yang benar-benar bersamaan: `scripts/uji_mati/terima.py sama`.)"""
    po, (t,), sid, _ = await _po(db, ("Katun ditekan dua kali", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    satu = await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1))
    r = await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1)
    assert r.status_code == 409 and satu["roll"]["roll_no"] in r.text, r.text
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=2))      # roll lain yang sama panjang dan lotnya
    assert await _keadaan(db, url, t) == (2, ["counted", "counted"], 100.0)


async def test_roll_tertinggal_tidak_dianggap_sudah_dihitung(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun server mati", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    rid, tag = await _roll_tertinggal(db, url, t, 1)
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=2))
    assert await _keadaan(db, url, t) == (1, ["open", "counted"], 50.0)
    assert rid not in {r["id"] for r in await _ok(await klien.get(f"{url}/rolls", headers=kepala_admin))}
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1))
    assert await _keadaan(db, url, t) == (2, ["counted", "counted"], 100.0)
    assert not await db.inventory_rolls.find_one({"id": rid}) and (await db.rfid_tags.find_one({"id": tag}))["status"] == "retired"
    await _tutup(klien, kepala_admin, db, url)
    assert sum([r["length_initial"] async for r in db.inventory_rolls.find({"grn_task_id": t})]) == 100


async def test_roll_tertinggal_tidak_masuk_stok_saat_ditutup(db, klien, kepala_admin):
    """Yang tidak pernah ditekan lagi dibuang waktu selesai hitung; yang baru saja ditulis orang lain ditunggu dulu."""
    po, (t,), sid, _ = await _po(db, ("Katun tertinggal", 50.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 50.0, 1, "", [(50, "L1")])])
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1))
    baru, _ = await _roll_tertinggal(db, url, t, None, umur=5)
    g = await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]})
    r = await klien.post(f"{url}/finish-count", headers=kepala_admin, json={"expected_version": g["version"]})
    assert r.status_code == 409 and "sedang dicatat" in r.text, r.text
    await db.inventory_rolls.update_one({"id": baru}, {"$set": {"created_at": "2026-12-01T00:00:00+00:00"}})
    await _tutup(klien, kepala_admin, db, url)
    assert [r["length_initial"] async for r in db.inventory_rolls.find({"grn_task_id": t})] == [50]


async def test_label_mengisi_daftar_surat_jalan(db, klien, kepala_admin):
    """HP memindai label, komputer mengukur Roll nomor 1: roll fisiknya satu, tercatat satu, dan yang tidak datang tetap ketahuan."""
    po, (t,), sid, _ = await _po(db, ("Katun label dan daftar", 155.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 155.0, 3, "", [(50, "L1"), (50, "L1"), (55, "L2")])])
    label = f"{url}/lines/1/scan-label"
    satu = await _ok(await _label(klien, kepala_admin, label, uid("R"), 50, "L1"))
    assert await _keadaan(db, url, t) == (1, ["counted", "open", "open"], 50.0)
    r = await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1)
    assert r.status_code == 409 and satu["roll"]["roll_no"] in r.text, r.text
    await _ok(await _label(klien, kepala_admin, label, uid("R"), 55, ""))                 # labelnya tanpa lot: panjangnya yang cocok, lotnya dari daftar
    assert await _keadaan(db, url, t) == (2, ["counted", "open", "counted"], 105.0)
    assert await db.inventory_rolls.count_documents({"grn_id": url.rsplit("/", 1)[1], "supplier_lot": "L2"}) == 1
    luar = await _ok(await _label(klien, kepala_admin, label, uid("R"), 42, "L1"))        # tidak ada di daftar
    ln = luar["grn"]["lines"][0]
    assert ln["counted"]["rolls"] == 3 and ln["roll_check"]["extra"] == 1 and ln["roll_check"]["missing"] == [2]


async def test_nomor_roll_pemasok_mulai_lagi_di_lot_lain(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun nomor roll", 250.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 250.0, 5, "", [])])
    label, no = f"{url}/lines/1/scan-label", uid("X")
    a = await _ok(await _label(klien, kepala_admin, label, no, 50, "L1"))
    await _ok(await _label(klien, kepala_admin, label, no, 50, "L2"))
    for lot in ("L1", "l1 ", "L2", ""):      # label yang sama dipindai lagi; tanpa lot tidak bisa dibedakan, jadi ditolak
        r = await _label(klien, kepala_admin, label, no, 50, lot)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "DUPLICATE", (lot, r.text)
    await _ok(await klien.delete(f"{url}/rolls/{a['roll']['id']}", headers=kepala_admin))
    await _ok(await _label(klien, kepala_admin, label, no, 50, "L1"))
    tanpa = uid("Y")
    await _ok(await _label(klien, kepala_admin, label, tanpa, 50, ""))
    assert (await _label(klien, kepala_admin, label, tanpa, 50, "L9")).status_code == 409


async def test_label_yang_tertinggal_bisa_dipindai_lagi(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun label mati", 50.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 50.0, 1, "", [(50, "L1")])])
    no = uid("Z")
    await _roll_tertinggal(db, url, t, 1, supplier_id=po["supplier_id"], supplier_roll_no=no, supplier_lot="L1")
    await db.supplier_roll_claims.insert_one({"_id": f"{po['supplier_id']}|L1|{no}", "task_id": t, "at": "2026-12-01T00:00:00+00:00"})
    await _ok(await _label(klien, kepala_admin, f"{url}/lines/1/scan-label", no, 50, "L1"))
    assert await _keadaan(db, url, t) == (1, ["counted"], 50.0)


# ═══ Komputer mengukur dulu, baru labelnya dipindai ══════════════════════════════════════════════════════════════════
async def _scan(klien, h, url, nomor, panjang=50, lot="", kg=0, **jawaban):
    return await klien.post(f"{url}/lines/1/scan-label", headers=h, json={**jawaban, "raw": "", "manual": {
        "supplier_roll_no": nomor, "length_unit": "yard", "lot": lot, **({"declared_weight_kg": kg} if kg else {"declared_length": panjang})}})


def _ditanya(r):
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_TADI", r.text
    return r.json()["detail"]["roll"]


async def test_label_untuk_roll_yang_tadi_diukur(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun roll tadi", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    satu = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1)))["roll"]
    no = uid("R")
    r = await _scan(klien, kepala_admin, url, no, 50, "L1")
    tanya = _ditanya(r)
    assert (tanya["id"], tanya["roll_no"], tanya["nomor"]) == (satu["id"], satu["roll_no"], 1) and satu["roll_no"] in r.json()["detail"]["message"]
    assert await _keadaan(db, url, t) == (1, ["counted", "open"], 50.0)                                  # belum ada yang tercatat
    d = await _ok(await _scan(klien, kepala_admin, url, no, 50, "L1", roll_tadi=satu["id"]))
    assert d["roll"]["id"] == satu["id"] and d["roll"]["supplier_roll_no"] == no
    assert await _keadaan(db, url, t) == (1, ["counted", "open"], 50.0)
    assert await db.inventory_rolls.count_documents({"grn_id": url.rsplit("/", 1)[1]}) == 1
    r = await _scan(klien, kepala_admin, url, no, 50, "L1")                                               # labelnya kini dikenal
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DUPLICATE", r.text
    await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1"))                                  # yang diukur sudah berlabel: tidak ditanya lagi
    assert await _keadaan(db, url, t) == (2, ["counted", "counted"], 100.0)


async def test_label_yang_dilekatkan_ikut_dilepas(db, klien, kepala_admin):
    """Rollnya dibatalkan: nomor labelnya bebas dipindai lagi. Label yang sudah dipakai roll lain tidak bisa dilekatkan."""
    po, (t,), sid, _ = await _po(db, ("Katun label lepas", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    a, b = [(await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=n)))["roll"]["id"] for n in (1, 2)]
    no = uid("R")
    await _ok(await _scan(klien, kepala_admin, url, no, 50, "L1", roll_tadi=a))
    r = await _scan(klien, kepala_admin, url, no, 50, "L1", roll_tadi=b)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DUPLICATE" and not (await db.inventory_rolls.find_one({"id": b})).get("supplier_roll_no")
    await _ok(await klien.delete(f"{url}/rolls/{a}", headers=kepala_admin))
    assert not await db.supplier_roll_claims.count_documents({"_id": {"$regex": no}})
    await _ok(await _scan(klien, kepala_admin, url, no, 50, "L1", roll_tadi=b))
    r = await _scan(klien, kepala_admin, url, uid("R"), 50, "L1", roll_tadi=a)      # roll yang sudah dibatalkan
    assert r.status_code == 409 and "code" not in str(r.json()["detail"]), r.text


async def test_label_untuk_roll_lain(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun roll lain", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    satu = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1)))["roll"]
    d = await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1", roll_lain=satu["id"]))
    assert d["roll"]["id"] != satu["id"] and await _keadaan(db, url, t) == (2, ["counted", "counted"], 100.0)
    assert not (await db.inventory_rolls.find_one({"id": satu["id"]})).get("supplier_roll_no")


async def test_beberapa_roll_cocok_yang_belum_berlabel_dulu(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun beberapa cocok", 150.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 150.0, 3, "", [(50, "L1"), (50, "L1"), (50, "L1")])])
    a, b = [(await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=n)))["roll"]["id"] for n in (1, 2)]
    no = uid("R")
    r = await _scan(klien, kepala_admin, url, no, 50, "L1")
    assert _ditanya(r)["id"] == a and "2 roll" in r.json()["detail"]["message"]
    assert [(o["label"], o["isi"]) for o in r.json()["detail"]["options"]] == [
        ("Roll yang tadi", {"roll_tadi": a, "roll_lain": ""}), ("Roll lain", {"roll_tadi": "", "roll_lain": a})]
    await _ok(await _scan(klien, kepala_admin, url, no, 50, "L1", roll_tadi=a))
    dua = uid("R")
    assert _ditanya(await _scan(klien, kepala_admin, url, dua, 50, "L1"))["id"] == b
    assert _ditanya(await _scan(klien, kepala_admin, url, dua, 50, "L1", roll_tadi=a))["id"] == b      # roll itu keburu berlabel: ditanya lagi, label lamanya tidak tertimpa
    assert (await db.inventory_rolls.find_one({"id": a}))["supplier_roll_no"] == no


@pytest.mark.parametrize("daftar, ukur, lot, label, ditanya", [
    ([(50, "L1")], 48.5, "L1", (50, "L1"), True),        # labelnya sama dengan daftar surat jalan, hasil ukurnya kurang
    ([], 50, "", (50, "L1"), True), ([], 50, "L1", (50, ""), True),
    ([(50, "L1"), (50, "L2")], 50, "L1", (50, "L2"), False), ([(50, "L1"), (60, "L1")], 50, "L1", (60, "L1"), False)])
async def test_yang_ditanya_hanya_yang_cocok(db, klien, kepala_admin, daftar, ukur, lot, label, ditanya):
    po, (t,), sid, _ = await _po(db, ("Katun cocok", 200.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 200.0, 4, "", daftar)])
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=ukur, lot=lot, **({"expected_seq": 1} if daftar else {})))
    r = await _scan(klien, kepala_admin, url, uid("R"), *label)
    if ditanya:
        tanya = _ditanya(r)
        d = await _ok(await _scan(klien, kepala_admin, url, uid("R"), *label, roll_tadi=tanya["id"]))
        assert d["roll"]["length_initial"] == ukur and d["roll"]["supplier_lot"] == "L1"      # ukurannya tetap yang diukur; lot yang kosong diisi dari labelnya
    else:
        await _ok(r)


# ═══ Kebalikannya: labelnya dipindai dulu, baru rollnya diukur tanpa memilih nomornya ═══════════════════════════════
@pytest.mark.parametrize("daftar", [[(50, "L1"), (50, "L1")], []])
async def test_label_dulu_baru_diukur(db, klien, kepala_admin, daftar):
    po, (t,), sid, _ = await _po(db, ("Katun label dulu", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", daftar)])
    satu, status = (await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1")))["roll"], (["counted", "open"] if daftar else [])
    tanya = _ditanya(await _hitung(klien, kepala_admin, url, 1, length=49.5, lot="L1"))
    assert tanya["id"] == satu["id"] and await _keadaan(db, url, t) == (1, status, 50.0)
    d = await _ok(await _hitung(klien, kepala_admin, url, 1, length=49.5, lot="L1", grade="B", roll_tadi=satu["id"]))
    r = await db.inventory_rolls.find_one({"id": satu["id"]})
    assert d["roll"]["id"] == satu["id"] and (r["length_initial"], r["grade"], r["supplier_roll_no"]) == (49.5, "B", satu["supplier_roll_no"])
    assert (r["label_variance"]["length_declared"], r["label_variance"]["length_actual"]) == (50, 49.5) and r["ukur_dilekatkan"]["by"]
    assert await _keadaan(db, url, t) == (1, status, 49.5)      # jumlah di tugasnya ikut hasil ukur
    d = await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, lot="L1"))      # yang tadi sudah diukur: ini pasti roll lain
    assert d["roll"]["id"] != satu["id"] and await db.inventory_rolls.count_documents({"grn_id": url.rsplit("/", 1)[1]}) == 2


async def test_yang_ditanya_roll_orang_lain_atau_roll_terakhir_sendiri(db, klien, kepala_admin, akun, sesi):
    kedua = await sesi(await akun("warehouse_admin"))
    po, (t,), sid, _ = await _po(db, ("Katun dua orang", 1000.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 1000.0, 20, "", [])])
    a, b = [(await _ok(await _scan(klien, kepala_admin, url, uid("R"), p, "L1")))["roll"]["id"] for p in (50, 60)]
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, lot="L1"))          # roll terakhir miliknya 60 yard, jadi tidak ditanya tentang yang 50
    r = await _hitung(klien, kedua, url, 1, length=50, lot="L1")                        # orang kedua: roll orang lain selalu ditanyakan, sebut namanya
    assert _ditanya(r)["id"] == a and " oleh " in r.json()["detail"]["message"]
    await _ok(await _hitung(klien, kedua, url, 1, length=50, lot="L1", roll_lain=a))
    await _ok(await _hitung(klien, kedua, url, 1, length=50, lot="L1"))                 # pasangan yang sama tidak ditanya lagi
    assert _ditanya(await _hitung(klien, kedua, url, 1, length=60, lot="L1"))["id"] == b
    await _ok(await _hitung(klien, kedua, url, 1, length=60, lot="L2"))                 # lotnya beda
    await _ok(await _hitung(klien, kedua, url, 1, length=57, lot="L1"))                 # beda 5%, di luar toleransi label


def _campur(pola):
    return [x for x in {"selang-seling": "PK" * 10, "lima label rusak": "PPPK" * 5, "sepuluh lalu sepuluh": "P" * 10 + "K" * 10, "ketik dulu": "K" * 10 + "P" * 10}[pola]]


@pytest.mark.parametrize("pola", ["selang-seling", "lima label rusak", "sepuluh lalu sepuluh", "ketik dulu"])
@pytest.mark.parametrize("daftar", [True, False])
async def test_dua_puluh_roll_sama_satu_orang(db, klien, kepala_admin, pola, daftar):
    """20 roll 50 yard, satu orang, sebagian dipindai (P) sebagian diketik (K). Ditanya paling banyak dua kali, dan tercatat tepat 20."""
    po, (t,), sid, _ = await _po(db, (f"Katun {pola}", 1000.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 1000.0, 20, "", [(50, "L1")] * 20 if daftar else [])])
    ditanya = 0
    for cara in _campur(pola):
        nomor = uid("R")
        kirim = (lambda **j: _scan(klien, kepala_admin, url, nomor, 50, "L1", **j)) if cara == "P" else (lambda **j: _hitung(klien, kepala_admin, url, 1, length=50, lot="L1", **j))
        r = await kirim()
        if r.status_code == 409:
            ditanya += 1
            r = await kirim(roll_lain=_ditanya(r)["id"])
        await _ok(r)
    assert ditanya <= 2 and (await _keadaan(db, url, t))[0] == 20, ditanya
    print(f"DITANYA {pola}, {'dengan' if daftar else 'tanpa'} daftar: {ditanya} dari 20")
    r = await _hitung(klien, kepala_admin, url, 1, length=50, lot="L1")                  # roll ke-21 melebihi surat jalan: ditanya lagi bila masih ada yang cocok
    assert r.status_code == (409 if _campur(pola)[-1] == "P" else 200), r.text


async def test_surat_jalan_tanpa_jumlah_tetap_ditanya():
    """Dua kali "Roll lain" menghentikan pertanyaan tentang roll miliknya sendiri hanya bila surat jalannya punya jumlah untuk menangkap roll yang tercatat dua kali."""
    from services.goods_receipt_service import _perlu_ditanya
    def roll(i, **x):
        return {"id": i, "grn_line_no": 1, "created_by": "saya", "declared_task_qty": 50, **x}
    lain = [roll(f"x{n}", roll_lain={"dari": f"y{n}", "milik_sendiri": True, "at": f"2026-12-29T0{n}"}) for n in (1, 2)]
    ada, orang_lain = roll("a"), roll("b", created_by="lain")
    for ln, harap in (({}, ["a", "b"]), ({"declared": {"rolls": 20}}, ["b"]), ({"converted": {"qty": 1000}}, ["b"]), ({"declared": {"rolls": 4}}, ["a", "b"]), ({"converted": {"qty": 200}}, ["a", "b"])):
        assert [r["id"] for r in _perlu_ditanya([ada, orang_lain], [*lain, ada, orang_lain], {"line_no": 1, **ln}, 50, {"id": "saya"})] == harap, ln


async def test_ukur_di_terima_per_po(db, klien, kepala_admin):
    """Jalan lama memakai pintu ukur yang sama: jumlah tugas ikut hasil ukur, juga bila diukur ulang; selisih lewat toleransi ditandai."""
    _, (t,), _, _ = await _po(db, ("Katun ukur PO", 100.0))
    r = (await _ok(await _label(klien, kepala_admin, f"/api/inbound/tasks/{t}/scan-label", uid("R"), 50, "L1")))["roll"]
    for panjang, ditandai in ((48, True), (49.5, False)):
        d = await _ok(await klien.post(f"/api/inbound/rolls/{r['id']}/confirm-measure", headers=kepala_admin, json={"actual_length": panjang, "grade": "B"}))
        roll, tugas = await db.inventory_rolls.find_one({"id": r["id"]}), await db.wms_tasks.find_one({"id": t})
        assert (roll["length_initial"], roll["length_remaining"], roll["grade"], roll["needs_qc"], roll["label_variance"]["length_declared"]) == (panjang, panjang, "B", ditandai, 50)
        assert (tugas["received_qty"], tugas["status"], tugas["label_variance_flagged"], d["task"]["received_qty"]) == (panjang, "receiving", 1, panjang)


async def _hilang(db, roll_id):
    """Server mati sesudah rollnya terhapus, sebelum jumlah di tugasnya ikut."""
    await db.inventory_rolls.delete_one({"id": roll_id})


async def _jumlah(db, t):
    tugas = await db.wms_tasks.find_one({"id": t})
    return tugas["received_qty"], tugas["qty_rolls_scanned"], tugas["status"]


@pytest.mark.parametrize("saat", ["sebelum", "di sela"])
async def test_harga_yang_terisi_selama_diterima(db, klien, kepala_admin, monkeypatch, saat):
    """Roll yang sedang diterima bisa sudah berharga (server yang menyala mengisinya dari harga pokok barang), juga tepat di sela mengukurnya. Nilainya tetap: panjang hasil ukur
    dikali harga PO, sama di stok dan di jurnal penerimaannya; selama belum diposting rollnya tidak ikut dihitung sebagai persediaan."""
    from services import gl_service, roll_service
    assert "receiving" not in gl_service.OWNED_ROLL_STATUSES
    po, (t,), sid, _ = await _po(db, ("Katun berharga", 50.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 50.0, 1, "", [])])
    a = (await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1")))["roll"]["id"]
    harga = {"$set": {"unit_cost": 9_999.0, "base_unit_cost": 9_999.0, "cost_basis": "proxy_demo"}}
    if saat == "sebelum":
        await db.inventory_rolls.update_one({"id": a}, harga)
    else:
        asli = roll_service.tulis_hasil_ukur

        async def sela(*x, **k):
            await db.inventory_rolls.update_one({"id": a}, harga)
            return await asli(*x, **k)
        monkeypatch.setattr(roll_service, "tulis_hasil_ukur", sela)
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=49.5, lot="L1", roll_tadi=a))
    await _tutup(klien, kepala_admin, db, url)
    r = await db.inventory_rolls.find_one({"id": a})
    assert (r["length_remaining"], r["unit_cost"], r["base_unit_cost"]) == (49.5, 20_000.0, 20_000.0) and roll_service.roll_value_cents(r) == 99_000_000
    j = await db.journal_entries.find_one({"source_type": "goods_receipt", "source_id": t}) or {}
    assert sum(x.get("debit") or 0 for x in j.get("lines") or []) == 990_000.0, j


async def test_batal_yang_terputus_di_kedatangan(db, klien, kepala_admin):
    """Jumlah di tugasnya dihitung ulang dari rollnya: ditekan lagi, sesudah batal berikutnya, atau saat Selesai hitung."""
    po, (t,), sid, _ = await _po(db, ("Katun batal putus", 200.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 200.0, 4, "", [])])
    a, b, c, d = [(await _ok(await _scan(klien, kepala_admin, url, uid("R"), p, "L1")))["roll"]["id"] for p in (50, 40, 30, 20)]
    assert await _jumlah(db, t) == (140.0, 4, "receiving")
    await _hilang(db, a)
    await _batalkan(klien, kepala_admin, url, a)                                    # ditekan lagi
    assert await _jumlah(db, t) == (90.0, 3, "receiving") and not await db.rfid_tags.count_documents({"roll_id": a, "status": "active"})
    await _hilang(db, b)
    g = await _batalkan(klien, kepala_admin, url, c)                                # roll lain dibatalkan
    assert await _jumlah(db, t) == (20.0, 1, "receiving") and g["lines"][0]["counted"]["qty"] == 20.0
    assert (await klien.delete(f"{url}/rolls/roll_tidak_ada", headers=kepala_admin)).status_code == 404
    await _hilang(db, d)
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=60))
    await _ok(await _selesai(klien, kepala_admin, db, url))                         # Selesai hitung
    assert await _jumlah(db, t) == (60.0, 1, "receiving")


async def test_batal_yang_terputus_di_terima_per_po(db, klien, kepala_admin):
    """Jumlah yang tertinggal dulu menolak roll berikutnya sebagai kelebihan pesanan, atau meloloskan penerimaan yang kurang."""
    _, (t,), _, _ = await _po(db, ("Katun batal putus PO", 100.0))
    kirim = lambda p: _label(klien, kepala_admin, f"/api/inbound/tasks/{t}/scan-label", uid("R"), p, "L1")      # noqa: E731
    selesai = lambda: klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={})             # noqa: E731
    a, b = [(await _ok(await kirim(50)))["roll"]["id"] for _ in (1, 2)]
    assert await _jumlah(db, t) == (100.0, 2, "qc_check")
    await _hilang(db, a)
    r = await selesai()                                                             # tugasnya kembali kurang, jadi belum bisa diselesaikan
    assert r.status_code == 400 and await _jumlah(db, t) == (50.0, 1, "receiving"), r.text
    c = (await _ok(await kirim(50)))["roll"]["id"]
    await _hilang(db, b)
    d = (await _ok(await kirim(50)))["roll"]["id"]                                  # tidak ditolak sebagai kelebihan
    assert await _jumlah(db, t) == (100.0, 2, "qc_check")
    await _hilang(db, c)
    await _ok(await klien.delete(f"/api/inbound/rolls/{c}/scan", headers=kepala_admin))      # ditekan lagi
    assert await _jumlah(db, t) == (50.0, 1, "receiving")
    await _ok(await klien.delete(f"/api/inbound/rolls/{d}/scan", headers=kepala_admin))
    assert await _jumlah(db, t) == (0.0, 0, "waiting_goods")
    assert (await klien.delete("/api/inbound/rolls/roll_tidak_ada/scan", headers=kepala_admin)).status_code == 400


async def test_batal_po_dan_tolak_baris_yang_terputus(db, klien, kepala_admin):
    from routers.purchase_orders_extra import cancel_open_inbound_tasks
    po, (t,), _, _ = await _po(db, ("Katun batal PO", 100.0))
    r = (await _ok(await _label(klien, kepala_admin, f"/api/inbound/tasks/{t}/scan-label", uid("R"), 50, "L1")))["roll"]["id"]
    await _hilang(db, r)
    await cancel_open_inbound_tasks(po["id"], "Uji", "batal")
    assert await _jumlah(db, t) == (0.0, 0, "cancelled")
    po, (t, t2), sid, _ = await _po(db, ("Katun tolak baris", 100.0), ("Katun baris lain", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 50.0, 1, "", []), (t2, 50.0, 1, "", [])])
    r = [(await _ok(await _hitung(klien, kepala_admin, url, n, length=50)))["roll"]["id"] for n in (1, 2)][0]
    g = await _ok(await _selesai(klien, kepala_admin, db, url))
    await _hilang(db, r)
    from services.goods_receipt_close_service import _undo_line_rolls
    await _undo_line_rolls(await db.goods_receipts.find_one({"id": g["id"]}, {"_id": 0}), 1)
    assert (await _jumlah(db, t))[:2] == (0.0, 0) and (await _jumlah(db, t2))[:2] == (50.0, 1)


async def test_jumlah_tanpa_roll_tidak_hilang(db, klien, kepala_admin):
    """Barang yang diterima sebagai jumlah saja (pindai lama, tanpa roll) tetap terhitung sesudah satu roll dibatalkan. Tugas yang tidak pernah punya roll tidak disentuh."""
    from services.receiving_roll_service import hitung_ulang_tugas
    po, (t, t2), _, _ = await _po(db, ("Katun jumlah saja", 100.0), ("Katun data lama", 100.0))
    pid = po["items"][0]["product_id"]
    await _ok(await klien.post(f"/api/inbound/tasks/{t}/scan-receive", headers=kepala_admin, json={"product_id": pid, "actual_qty": 30, "grade": "A"}))
    r = (await _ok(await _label(klien, kepala_admin, f"/api/inbound/tasks/{t}/scan-label", uid("R"), 50, "L1")))["roll"]["id"]
    await _ok(await klien.delete(f"/api/inbound/rolls/{r}/scan", headers=kepala_admin))
    assert await _jumlah(db, t) == (30.0, 0, "receiving")
    await db.wms_tasks.update_one({"id": t2}, {"$set": {"received_qty": 80.0, "status": "receiving"}})
    assert (await hitung_ulang_tugas(t2))["received_qty"] == 80.0


async def test_ukuran_yang_belum_masuk_ke_tugas(db, klien, kepala_admin):
    """Server mati sesudah hasil ukurnya tercatat di roll, sebelum jumlah tugasnya ikut: dihitung ulang saat diukur lagi atau saat Selesai hitung."""
    po, (t,), sid, _ = await _po(db, ("Katun ukur putus", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
    satu = (await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1")))["roll"]
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=49, lot="L1", roll_tadi=satu["id"]))
    await db.inventory_rolls.update_one({"id": satu["id"]}, {"$set": {"actual_task_qty": 47.0, "length_initial": 47.0, "length_remaining": 47.0}})
    await _ok(await _selesai(klien, kepala_admin, db, url))
    assert await _jumlah(db, t) == (47.0, 1, "receiving")


# ═══ Kain kilo ══════════════════════════════════════════════════════════════════════════════════════════════════════
async def _po_kilo(db, nama, kg):
    po, (t,), sid, _ = await _po(db, (nama, kg))
    pid = po["items"][0]["product_id"]
    await db.products.update_one({"id": pid}, {"$set": {"base_unit": "kg"}})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.unit": "kg"}})
    await db.wms_tasks.update_one({"id": t}, {"$set": {"unit": "kg"}})
    return po, t, sid


async def _mulai_kilo(klien, h, po, t, sid, kg, roll):
    g = await _ok(await klien.post("/api/goods-receipts", headers=h, json={"partner_type": "supplier", "partner_id": sid, "po_ids": [po["id"]]}))
    url = f"/api/goods-receipts/{g['id']}"
    g = await _ok(await klien.post(f"{url}/manual-entry", headers=h, json={"expected_version": g["version"]}))
    g = await _ok(await klien.patch(f"{url}/dn", headers=h, json={"expected_version": g["version"], "number": f"SJ-{g['id'][-6:]}", "date": HARI}))
    g = await _ok(await klien.post(f"{url}/lines", headers=h, json={"expected_version": g["version"], "description": "Kilo", "target": {"type": "po_task", "task_id": t},
                                                                   "declared": {"qty": kg, "unit": "kg", "rolls": roll}}))
    await _ok(await klien.post(f"{url}/start-count", headers=h, json={"expected_version": g["version"]}))
    return url


def _timbang(klien, h, url, kg, **isi):
    return klien.post(f"{url}/lines/1/rolls", headers=h, json={"length": 0, "length_unit": "", "weight_kg": kg, "grade": "A", **isi})


@pytest.mark.parametrize("label_dulu", [True, False])
async def test_kain_kilo_roll_yang_tadi(db, klien, kepala_admin, akun, sesi, label_dulu):
    """Label hanya memuat berat. Stok, tugas, PO, dan kedatangannya memakai hasil timbang yang sama."""
    kedua, no = await sesi(await akun("warehouse_admin")), uid("R")
    po, t, sid = await _po_kilo(db, "Rajut kilo", 20.5)
    url = await _mulai_kilo(klien, kepala_admin, po, t, sid, 20.5, 1)
    pindai = lambda **j: _scan(klien, kepala_admin if label_dulu else kedua, url, no, kg=20.5, **j)      # noqa: E731
    timbang = lambda **j: _timbang(klien, kedua if label_dulu else kepala_admin, url, 20.3, **j)         # noqa: E731
    dulu, nanti = (pindai, timbang) if label_dulu else (timbang, pindai)
    satu = (await _ok(await dulu()))["roll"]
    assert _ditanya(await nanti())["id"] == satu["id"]
    await _ok(await nanti(roll_tadi=satu["id"]))
    r = await db.inventory_rolls.find_one({"id": satu["id"]})
    assert (r["length_initial"], r["length_remaining"], r["weight_kg"], r["actual_task_qty"], r["supplier_roll_no"]) == (20.3, 20.3, 20.3, 20.3, no)
    assert (await _keadaan(db, url, t))[::2] == (1, 20.3)
    await _tutup(klien, kepala_admin, db, url)
    assert (await db.inventory_rolls.find_one({"id": satu["id"]}))["length_remaining"] == 20.3
    assert (await db.purchase_orders.find_one({"id": po["id"]}))["items"][0]["received_qty"] == 20.3


@pytest.mark.parametrize("isi", [{"actual_weight_kg": 20.3}, {"actual_length": 20.3}, {"actual_length": 20.5, "actual_weight_kg": 20.3}, {"actual_length": 20.3, "actual_weight_kg": 20.5}])
async def test_kain_kilo_terima_per_po(db, klien, kepala_admin, isi):
    po, t, _ = await _po_kilo(db, "Rajut kilo PO", 20.5)
    r = (await _ok(await klien.post(f"/api/inbound/tasks/{t}/scan-label", headers=kepala_admin, json={"raw": "", "manual": {"supplier_roll_no": uid("R"), "declared_weight_kg": 20.5}})))["roll"]
    ukur = lambda j: klien.post(f"/api/inbound/rolls/{r['id']}/confirm-measure", headers=kepala_admin, json=j)      # noqa: E731
    await _ok(await ukur(isi))
    d = (await _ok(await ukur({"actual_length": 20.3, "actual_weight_kg": 20.5})))      # dikoreksi kembali ke angka labelnya; layarnya mengirim kedua kolom
    assert (d["roll"]["length_initial"], d["task"]["received_qty"]) == (20.5, 20.5)
    await _ok(await ukur({"actual_length": 20.5, "actual_weight_kg": 20.3}))
    await _ok(await klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={}))
    r = await db.inventory_rolls.find_one({"id": r["id"]})
    assert (r["length_remaining"], r["weight_kg"]) == (20.3, 20.3)
    assert (await db.purchase_orders.find_one({"id": po["id"]}))["items"][0]["received_qty"] == 20.3


async def test_kain_yard_yang_ditimbang_saja(db, klien, kepala_admin):
    """Labelnya memuat panjang dan berat, orangnya hanya mengukur panjang: berat yang tercetak dipakai. Berat yang hanya taksiran ikut panjang yang baru."""
    for cetak, berat in ((17.0, 17.0), (0, 0)):
        po, (t,), sid, _ = await _po(db, ("Katun berat label", 100.0))
        _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
        satu = (await _ok(await klien.post(f"{url}/lines/1/scan-label", headers=kepala_admin, json={"raw": "", "manual": {
            "supplier_roll_no": uid("R"), "declared_length": 50, "length_unit": "yard", "declared_weight_kg": cetak}})))["roll"]
        await _ok(await _hitung(klien, kepala_admin, url, 1, length=49.5, roll_tadi=satu["id"]))
        r = await db.inventory_rolls.find_one({"id": satu["id"]})
        assert (r["length_remaining"], r["weight_kg"]) == (49.5, berat)


# ═══ Lot yang tertulis, bukan lot cadangan dari surat jalan ═════════════════════════════════════════════════════════
@pytest.mark.parametrize("lot_baris, daftar, label_dulu", [("L1", [], False), ("L1", [], True), ("", [(50, "L1"), (50, "L1")], False)])
async def test_lot_cadangan_tidak_membedakan(db, klien, kepala_admin, lot_baris, daftar, label_dulu):
    """Yang satu tidak menulis lot (diisi dari surat jalan: L1), yang lain tertulis L2: tetap ditanya, dan lot yang tertulis yang dipakai."""
    po, (t,), sid, _ = await _po(db, ("Katun lot cadangan", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, lot_baris, daftar)])
    no = uid("R")
    if label_dulu:
        satu = (await _ok(await _scan(klien, kepala_admin, url, no, 50, "")))["roll"]
        nanti = lambda **j: _hitung(klien, kepala_admin, url, 1, length=50, lot="L2", **j)      # noqa: E731
    else:
        satu = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, **({"expected_seq": 1} if daftar else {}))))["roll"]
        nanti = lambda **j: _scan(klien, kepala_admin, url, no, 50, "L2", **j)                  # noqa: E731
    assert satu["supplier_lot"] == "L1" and _ditanya(await nanti())["id"] == satu["id"]
    await _ok(await nanti(roll_tadi=satu["id"]))
    r = await db.inventory_rolls.find_one({"id": satu["id"]})
    assert (r["supplier_lot"], r["lot"], r["dye_lot"]) == ("L2", "L2", "L2")


# ═══ Selesai hitung: ada berapa roll di lantai? ═════════════════════════════════════════════════════════════════════
async def _selesai(klien, h, db, url, **isi):
    g = await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]}, {"_id": 0})
    return await klien.post(f"{url}/finish-count", headers=h, json={"expected_version": g["version"], **isi})


async def _batalkan(klien, h, url, roll_id):
    return await _ok(await klien.delete(f"{url}/rolls/{roll_id}", headers=h))


@pytest.mark.parametrize("ukur, nomor", [(58, None), (50, 2)])
async def test_dua_cara_lalu_ditanya_berapa_di_lantai(db, klien, kepala_admin, ukur, nomor):
    """Beda lebih dari toleransi, atau memilih nomor berikutnya di daftar: tidak ditanya per roll, tetapi tertangkap di Selesai hitung."""
    label = 60 if ukur == 58 else 50
    po, (t,), sid, _ = await _po(db, ("Katun lantai", 200.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 200.0, 4, "", [(label, "L1")] * 3 + [(80, "L9")])])
    a = (await _ok(await _scan(klien, kepala_admin, url, uid("R"), label, "L1")))["roll"]
    b = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=ukur, lot="L1", expected_seq=nomor)))["roll"]
    c = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=80, lot="L9", expected_seq=4)))["roll"]
    r = await _selesai(klien, kepala_admin, db, url)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HITUNG_LANTAI" and "3" not in r.json()["detail"]["message"]      # yang tercatat tidak disebut dulu
    r = await _selesai(klien, kepala_admin, db, url, roll_di_lantai=2)
    d = r.json()["detail"]
    assert r.status_code == 409 and d["code"] == "LANTAI_BEDA" and [(p["label"]["id"], p["ukur"]["id"]) for p in d["pasangan"]] == [(a["id"], b["id"])]      # c lotnya beda
    assert [o["key"] for o in d["options"]] == [f"satukan:{a['id']}:{b['id']}", b["id"], a["id"], "hitung"] and d["options"][0]["label"] == "Satukan, pakai ukuran hasil ukur"
    assert (await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]}))["status"] == "counting"
    await _batalkan(klien, kepala_admin, url, b["id"])
    g = await _ok(await _selesai(klien, kepala_admin, db, url, roll_di_lantai=2))
    assert g["status"] == "reconcile" and g["hitung_lantai"]["roll"] == 2 and g["hitung_lantai"]["oleh"] and c


async def test_dua_orang_satu_cara_ditanya(db, klien, kepala_admin, akun, sesi):
    kedua = await sesi(await akun("warehouse_admin"))
    po, (t,), sid, _ = await _po(db, ("Katun dua pemindai", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
    for siapa in (kepala_admin, kedua):
        await _ok(await _scan(klien, siapa, url, uid("R"), 50, "L1"))
    assert (await _selesai(klien, kepala_admin, db, url)).json()["detail"]["code"] == "HITUNG_LANTAI"
    await _ok(await _selesai(klien, kepala_admin, db, url, roll_di_lantai=2))


async def test_satu_cara_tidak_ditanya(db, klien, kepala_admin):
    for cara in ("label", "ukur", "tadi"):
        po, (t,), sid, _ = await _po(db, ("Katun satu cara", 100.0))
        _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
        for n in (1, 2):
            if cara == "ukur":
                await _ok(await _hitung(klien, kepala_admin, url, 1, length=50))
            else:
                r = (await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1")))["roll"]
                if cara == "tadi":
                    await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, roll_tadi=r["id"]))
        assert (await _ok(await _selesai(klien, kepala_admin, db, url)))["status"] == "reconcile", cara


async def test_dua_orang_mengetik_roll_yang_sama(db, klien, kepala_admin, akun, sesi):
    """Semuanya diketik, tetapi dua orang: nomor 1 dan nomor 2 bisa roll yang sama. Keduanya hasil ukur, jadi yang ditawarkan membatalkan salah satu."""
    kedua = await sesi(await akun("warehouse_admin"))
    po, (t,), sid, _ = await _po(db, ("Katun dua pengetik", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [(50, "L1"), (50, "L1")])])
    a = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=50, expected_seq=1)))["roll"]
    b = (await _ok(await _hitung(klien, kedua, url, 1, length=49.8, expected_seq=2)))["roll"]
    r = await _selesai(klien, kepala_admin, db, url)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HITUNG_LANTAI" and "lebih dari satu orang" in r.json()["detail"]["message"], r.text
    d = (await _selesai(klien, kepala_admin, db, url, roll_di_lantai=1)).json()["detail"]
    assert [o["key"] for o in d["options"]] == [b["id"], a["id"], "hitung"] and all(" oleh " in o["label"] for o in d["options"][:2])
    await _batalkan(klien, kepala_admin, url, b["id"])
    assert (await _ok(await _selesai(klien, kepala_admin, db, url, roll_di_lantai=1)))["hitung_lantai"]["roll"] == 1


@pytest.mark.parametrize("kilo", [False, True])
async def test_satukan_label_dan_ukuran(db, klien, kepala_admin, kilo):
    """Satu roll tercatat dua, dari label dan dari ukuran yang jauh bedanya: jadi satu roll, nomor labelnya dan ukuran hasil ukurnya dipakai."""
    no = uid("R")
    if kilo:
        po, t, sid = await _po_kilo(db, "Rajut satukan", 41.0)
        url = await _mulai_kilo(klien, kepala_admin, po, t, sid, 41.0, 2)
        a = (await _ok(await _scan(klien, kepala_admin, url, no, kg=20.5)))["roll"]
        b = (await _ok(await _timbang(klien, kepala_admin, url, 18.0, grade="B")))["roll"]
        ukuran, berat = 18.0, 18.0
    else:
        po, (t,), sid, _ = await _po(db, ("Katun satukan", 200.0))
        _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 200.0, 3, "", [(80, "L1"), (58, "L1")])])
        a = (await _ok(await klien.post(f"{url}/lines/1/scan-label", headers=kepala_admin, json={"raw": "", "manual": {
            "supplier_roll_no": no, "declared_length": 60, "length_unit": "yard", "declared_weight_kg": 17.5, "lot": "L1"}})))["roll"]
        b = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=58, grade="B", expected_seq=2)))["roll"]
        ukuran, berat = 58.0, 17.5      # berat yang tercetak di label tetap, karena tidak ditimbang
    d = (await _selesai(klien, kepala_admin, db, url, roll_di_lantai=1)).json()["detail"]
    pilih = d["options"][0]
    assert pilih["satukan"] == {"label": a["id"], "ukur": b["id"], "baris": 1}
    kirim = lambda: klien.post(f"{url}/lines/1/rolls", headers=kepala_admin, json={"roll_tadi": a["id"], "satukan_dari": b["id"]})      # noqa: E731
    d = await _ok(await kirim())
    r = await db.inventory_rolls.find_one({"id": a["id"]})
    assert (r["length_remaining"], r["weight_kg"], r["grade"], r["supplier_roll_no"], r["disatukan_dari"]["roll_no"]) == (ukuran, berat, "B", no, b["roll_no"])
    assert r["label_variance"]["length_actual"] == ukuran and (kilo or r["grn_expected_seq"] == 2)      # nomor di daftar yang dipilih saat mengukur ikut
    assert not await db.inventory_rolls.find_one({"id": b["id"]}) and not await db.rfid_tags.find_one({"roll_id": b["id"], "status": "active"})
    assert (await _keadaan(db, url, t))[::2] == (1, ukuran) and d["grn"]["lines"][0]["counted"]["rolls"] == 1
    r = await kirim()
    assert r.status_code == 409 and "Muat ulang" in r.text      # ditekan lagi
    assert (await _ok(await _selesai(klien, kepala_admin, db, url, roll_di_lantai=1)))["hitung_lantai"]["roll"] == 1


async def test_satukan_yang_terputus_di_tengah(db, klien, kepala_admin):
    """Server mati sesudah ukurannya pindah, sebelum roll keduanya dibatalkan: masih tercatat dua, Selesai hitung menawarkannya lagi, dan ditekan lagi beres."""
    from services import receiving_roll_service as RR
    po, (t,), sid, _ = await _po(db, ("Katun satukan putus", 200.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 200.0, 3, "", [])])
    a = (await _ok(await _scan(klien, kepala_admin, url, uid("R"), 60, "L1")))["roll"]
    b = (await _ok(await _hitung(klien, kepala_admin, url, 1, length=58)))["roll"]
    await RR.konfirmasi_ukuran(await db.inventory_rolls.find_one({"id": a["id"]}, {"_id": 0}), await db.wms_tasks.find_one({"id": t}, {"_id": 0}), AKTOR_UJI, panjang=58)
    pilih = (await _selesai(klien, kepala_admin, db, url, roll_di_lantai=1)).json()["detail"]["options"][0]
    assert pilih["satukan"]["ukur"] == b["id"]
    await _ok(await klien.post(f"{url}/lines/1/rolls", headers=kepala_admin, json={"roll_tadi": a["id"], "satukan_dari": b["id"]}))
    assert (await _keadaan(db, url, t))[::2] == (1, 58.0)


async def test_satukan_hanya_pasangan_yang_sah(db, klien, kepala_admin):
    po, (t,), sid, _ = await _po(db, ("Katun satukan sah", 300.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 300.0, 5, "", [])])
    a, c = [(await _ok(await _scan(klien, kepala_admin, url, uid("R"), p, lt)))["roll"]["id"] for p, lt in ((60, "L1"), (70, "L2"))]
    b, _ = [(await _ok(await _hitung(klien, kepala_admin, url, 1, length=p, lot="L1")))["roll"]["id"] for p in (50, 40)]
    for tadi, dari in ((c, b), (b, a), (a, c), (a, a), (a, "roll_tidak_ada")):      # lotnya beda; terbalik; dua-duanya berlabel; roll yang sama; tidak ada
        r = await klien.post(f"{url}/lines/1/rolls", headers=kepala_admin, json={"roll_tadi": tadi, "satukan_dari": dari})
        assert r.status_code == 409, (tadi, dari, r.text)
    assert (await _keadaan(db, url, t))[::2] == (4, 220.0)


async def test_kiriman_kurang_tertangkap_di_lantai(db, klien, kepala_admin):
    """Sepuluh di surat jalan, sembilan datang; sesudah dua kali "Roll lain" satu roll dipindai lalu diukur juga. Dulu tertutup sebagai sepuluh."""
    po, (t,), sid, _ = await _po(db, ("Katun kurang", 500.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 500.0, 10, "", [])])
    catat = []
    for cara in "PKPKPPPKPP":      # roll ketujuh dipindai (P) lalu diketik (K)
        nomor = uid("R")
        kirim = (lambda **j: _scan(klien, kepala_admin, url, nomor, 50, "L1", **j)) if cara == "P" else (lambda **j: _hitung(klien, kepala_admin, url, 1, length=50, lot="L1", **j))
        r = await kirim()
        catat.append((await _ok(await kirim(roll_lain=_ditanya(r)["id"]) if r.status_code == 409 else r))["roll"]["id"])
    assert (await _keadaan(db, url, t))[0] == 10
    d = (await _selesai(klien, kepala_admin, db, url, roll_di_lantai=9)).json()["detail"]
    pasangan = [(p["label"]["id"], p["ukur"]["id"]) for p in d["pasangan"]]
    assert d["code"] == "LANTAI_BEDA" and len(pasangan) == 3 and catat[7] in [u for _, u in pasangan[:2]] and (catat[0], catat[1]) not in pasangan[:2]      # yang sudah dijawab "Roll lain" di belakang
    r = await _selesai(klien, kepala_admin, db, url, roll_di_lantai=11)
    assert r.status_code == 409 and not r.json()["detail"]["pasangan"] and "1 roll" in r.json()["detail"]["message"]


async def test_terima_per_po_ditanya_berapa_di_lantai(db, klien, kepala_admin):
    _, (t,), _, _ = await _po(db, ("Katun lantai PO", 100.0))
    kirim = lambda **m: klien.post(f"/api/inbound/tasks/{t}/scan-label", headers=kepala_admin, json={"raw": "", "manual": {"length_unit": "yard", "lot": "L1", **m}})      # noqa: E731
    a = (await _ok(await kirim(supplier_roll_no=uid("R"), declared_length=50)))["roll"]
    b = (await _ok(await kirim(supplier_roll_no=uid("PO/T"), declared_length=49, reason="no_barcode", tanpa_label=True)))["roll"]
    selesai = lambda **isi: klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json=isi)      # noqa: E731
    r = await selesai()
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HITUNG_LANTAI", r.text
    d = (await selesai(roll_di_lantai=1)).json()["detail"]
    assert d["code"] == "LANTAI_BEDA" and [o["key"] for o in d["options"]] == [f"satukan:{a['id']}:{b['id']}", b["id"], a["id"], "hitung"]
    await _ok(await klien.delete(f"/api/inbound/rolls/{b['id']}/scan", headers=kepala_admin))
    await _ok(await kirim(supplier_roll_no=uid("PO/T"), declared_length=50, tanpa_label=True))      # roll kedua yang sungguhan
    await _ok(await selesai(roll_di_lantai=2))
    assert (await db.wms_tasks.find_one({"id": t}))["hitung_lantai"]["roll"] == 2 and await db.inventory_rolls.count_documents({"grn_task_id": t}) == 2


async def test_satukan_di_terima_per_po(db, klien, kepala_admin):
    _, (t,), _, _ = await _po(db, ("Katun satukan PO", 100.0))
    kirim = lambda **m: klien.post(f"/api/inbound/tasks/{t}/scan-label", headers=kepala_admin, json={"raw": "", "manual": {"length_unit": "yard", "lot": "L1", **m}})      # noqa: E731
    a = (await _ok(await kirim(supplier_roll_no=uid("R"), declared_length=50)))["roll"]
    b = (await _ok(await kirim(supplier_roll_no=uid("PO/T"), declared_length=48.5, tanpa_label=True)))["roll"]
    d = (await klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={"roll_di_lantai": 1})).json()["detail"]
    assert d["options"][0]["satukan"]["label"] == a["id"] and d["options"][0]["satukan"]["ukur"] == b["id"]
    d = await _ok(await klien.post(f"/api/inbound/rolls/{a['id']}/confirm-measure", headers=kepala_admin, json={"satukan_dari": b["id"]}))
    r = await db.inventory_rolls.find_one({"id": a["id"]})
    assert (r["length_remaining"], r["supplier_roll_no"], d["task"]["received_qty"], await db.inventory_rolls.count_documents({"grn_task_id": t})) == (48.5, a["supplier_roll_no"], 48.5, 1)


async def test_pesan_untuk_aplikasi_versi_lama(db, klien, kepala_admin):
    """Aplikasi HP yang belum diperbarui hanya menampilkan `message`: kalimatnya menyuruh memuat ulang. Yang baru memakai `tanya`, tanpa kalimat itu."""
    po, (t,), sid, _ = await _po(db, ("Katun versi lama", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
    await _ok(await _scan(klien, kepala_admin, url, uid("R"), 50, "L1"))
    tolak = [await _hitung(klien, kepala_admin, url, 1, length=50)]
    await _ok(await _hitung(klien, kepala_admin, url, 1, length=40))
    tolak += [await _selesai(klien, kepala_admin, db, url), await _selesai(klien, kepala_admin, db, url, roll_di_lantai=1)]
    for r, kode in zip(tolak, ("ROLL_TADI", "HITUNG_LANTAI", "LANTAI_BEDA")):
        d = r.json()["detail"]
        assert d["code"] == kode and d["message"].startswith(d["tanya"]) and "buka lagi" in d["message"] and "buka lagi" not in d["tanya"]
    for alamat in (f"{url}/rolls/satukan:a:b", "/api/inbound/rolls/satukan:a:b/scan"):      # mengenal pertanyaannya, belum mengenal "Satukan"
        r = await klien.delete(alamat, headers=kepala_admin)
        assert r.status_code == 409 and "versi lama" in r.json()["detail"]


@pytest.mark.parametrize("label_dulu", [True, False])
async def test_selesai_hitung_di_tengah_jawaban(db, klien, kepala_admin, monkeypatch, label_dulu):
    """Selesai hitung jatuh di antara bacaan dan tulisan jawaban "Roll yang tadi": ringkasan kedatangannya ikut dihitung ulang."""
    from services import receiving_roll_service as RR
    po, (t,), sid, _ = await _po(db, ("Katun di tengah", 100.0))
    _, url = await _mulai(klien, kepala_admin, po, sid, [(t, 100.0, 2, "", [])])
    pindai = lambda **j: _scan(klien, kepala_admin, url, "R-tengah" + po["id"][-6:], 50, "L1", **j)      # noqa: E731
    ukur = lambda **j: _hitung(klien, kepala_admin, url, 1, length=49, **j)                              # noqa: E731
    dulu, nanti = (pindai, ukur) if label_dulu else (ukur, pindai)
    satu, nama = (await _ok(await dulu()))["roll"], "konfirmasi_ukuran" if label_dulu else "lekatkan_label"
    asli = getattr(RR, nama)

    async def sela(*a, **k):
        await _ok(await _selesai(klien, kepala_admin, db, url))
        return await asli(*a, **k)
    monkeypatch.setattr(RR, nama, sela)
    await _ok(await nanti(roll_tadi=satu["id"]))
    g = await db.goods_receipts.find_one({"id": url.rsplit("/", 1)[1]})
    assert g["status"] == "reconcile" and g["lines"][0]["counted"]["qty"] == 49.0 == (await db.wms_tasks.find_one({"id": t}))["received_qty"]
    assert g["lines"][0]["recon"]["diff_qty"] == -51.0


async def test_roll_tertinggal_di_terima_per_po(db, klien, kepala_admin):
    po, (t,), _, _ = await _po(db, ("Katun tertinggal PO", 50.0))
    await _ok(await _label(klien, kepala_admin, f"/api/inbound/tasks/{t}/scan-label", uid("R"), 50, "L1"))
    asal = await db.inventory_rolls.find_one({"grn_task_id": t}, {"_id": 0})
    await db.inventory_rolls.insert_one({**asal, "id": uid("roll"), "roll_no": uid("RL"), "supplier_roll_no": uid("R"), "rfid_tag_id": None, "created_at": "2026-12-01T00:00:00+00:00"})
    await _ok(await klien.post(f"/api/inbound/tasks/{t}/complete", headers=kepala_admin, json={}))
    assert [r["id"] async for r in db.inventory_rolls.find({"grn_task_id": t}, {"_id": 0, "id": 1})] == [asal["id"]]
