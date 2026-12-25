"""G3-A putaran 4 — opname per roll dari pindai sampai kertas: roll temuan tidak pernah hilang diam-diam, dan "Hasil per PT"
sesudah disetujui sama dengan stok dan jurnal yang benar-benar berubah.

Hitung tangan: tiap PT punya satu roll 50 m bermodal Rp10.000 per meter.
"""
from __future__ import annotations

from importlib import import_module

import pytest

from core_utils import now_iso

p2 = import_module("test_GB_G3-A_p2_opname")
op, barang, _ok = p2.op, p2.barang, p2._ok
peran = import_module("test_GB_G3-A_p3_cetak").peran   # penghitung dua PT yang boleh mencetak
KSC, KANDA, CST, PTS, WH, BIN, MODAL = p2.KSC, p2.KANDA, p2.CST, p2.PTS, p2.WH, p2.BIN, p2.MODAL
pytestmark = pytest.mark.anyio
SETUJU = {"reason": "Selisih opname bulanan"}


def _u(sid: str, aksi: str = "") -> str:
    return f"/api/cycle-count/sessions/{sid}" + (f"/{aksi}" if aksi else "")


async def _sesi(klien, op, barang, ukur: dict, dicari=()) -> str:
    """Sesi terbuka: PT di `ukur` dipindai, `dicari` sudah dicari ulang, sisanya belum ketemu."""
    h = op["petugas"]
    sid = (await _ok(await klien.post(_u("")[:-1], headers=h, json={"warehouse_id": WH, "name": f"Opname {barang['prod']}"})))["id"]
    await _ok(await klien.post(_u(sid, "roll-scope"), headers=h, json={"node_id": ""}))
    for e, q in ukur.items():
        await _ok(await klien.post(_u(sid, "roll-scans"), headers=h, json={"code": barang["no"][e], "bin_id": BIN, "measured_qty": q}))
    for e in dicari:
        await _ok(await klien.post(_u(sid, "roll-missing-recount"), headers=h, json={"roll_id": barang["roll"][e]}))
    return sid


async def _asing(klien, h, sid: str, kode: str, ukur=None) -> str:
    r = await _ok(await klien.post(_u(sid, "roll-scans"), headers=h, json={"code": kode, "bin_id": BIN, "measured_qty": ukur}))
    assert "unknown" in r["scan"]["kinds"]
    return r["scan"]["id"]


async def _isi(klien, h, sid: str, scan: str, **isi):
    return await klien.post(_u(sid, f"roll-scans/{scan}/temuan"), headers=h, json=isi)


async def _putus(klien, op, sid: str, **isi) -> dict:
    await _ok(await klien.post(_u(sid, "submit"), headers=op["petugas"], json={}))
    return await _ok(await klien.post(_u(sid, "approve"), headers=op["kepala"], json={**SETUJU, **isi}))


async def _per_pt(klien, h, sid: str) -> dict:
    return {x["entity_id"]: x for x in (await _ok(await klien.get(_u(sid), headers=h)))["per_pt"]}


async def _cocok_dengan_stok(db, klien, op, sid: str, barang: dict, per: dict) -> None:
    """Lebih − kurang tiap PT = mutasi stoknya; jumlah jurnal = jurnal di buku PT itu."""
    for e in PTS:
        mut = await db.inventory_movements.find({"product_id": barang["prod"], "owner_entity_id": e}, {"_id": 0}).to_list(None)
        assert round(per[e]["lebih"] - per[e]["kurang"], 2) == round(sum(x["quantity"] for x in mut), 2), (e, per[e], mut)
        je = await db.journal_entries.distinct("id", {"source_type": "cycle_count_variance", "entity_id": e, "source_id": {"$regex": f"^{sid}"}})
        assert sorted(per[e]["journal_ids"]) == sorted(je), (e, per[e], je)


# ─── 2. Roll temuan ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_roll_temuan_diisi_petugas_lalu_masuk_stok(klien, db, op, barang):
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, op["petugas"], sid, f"LBL-{barang['prod']}", 12)
    rec = await _ok(await _isi(klien, op["petugas"], sid, scan, product_id=barang["prod"], owner_entity_id=CST))
    ln = next(x for x in rec["lines"] if x["id"] == scan)
    assert (ln["temuan"]["owner_entity_id"], ln["temuan"]["qty"], ln["temuan"]["sku"]) == (CST, 12, barang["prod"].upper())
    assert {x["entity_id"]: x["temuan"] for x in rec["per_pt"]} == {KSC: 0, KANDA: 0, CST: 1}
    j = await _putus(klien, op, sid)
    assert j["status"] == "approved" and not j.get("followup_session"), j.get("message")
    baru = await db.inventory_rolls.find_one({"opname_found_code": f"LBL-{barang['prod']}"}, {"_id": 0})
    assert baru and (baru["owner_entity_id"], baru["length_remaining"], baru["warehouse_id"], baru["status"]) == (CST, 12, WH, "available")
    per = await _per_pt(klien, op["petugas"], sid)
    assert (per[CST]["temuan"], per[CST]["lebih"], per[CST]["selisih"], len(per[CST]["journal_ids"])) == (1, 12, 1, 1), per[CST]
    await _cocok_dengan_stok(db, klien, op, sid, barang, per)


async def test_kode_yang_belum_diisi_tetap_menjadi_pekerjaan(klien, db, op, barang):
    """Belum diisi saat disetujui: sisa opname tetap diterapkan, kodenya masuk opname lanjutan yang terbuka dan bisa
    dituntaskan di sana."""
    kode = f"LBL-{barang['prod']}"
    sid = await _sesi(klien, op, barang, {KSC: 48, CST: 50})   # roll Kanda belum ketemu dan belum dicari ulang
    await _asing(klien, op["petugas"], sid, kode)
    j = await _ok(await klien.get(_u(sid), headers=op["petugas"]))
    assert (j["tindak_lanjut"]["belum_ketemu"], j["tindak_lanjut"]["kode"]) == (1, 1)
    j = await _putus(klien, op, sid)
    assert j["status"] == "approved_with_exceptions"
    assert "1 roll belum ketemu" in j["message"] and "1 kode" in j["message"] and j["followup_session"]["name"] in j["message"], j["message"]
    asal = await _ok(await klien.get(_u(sid), headers=op["petugas"]))
    assert asal["tindak_lanjut"]["kode"] == 1 and asal["lanjutan"]["id"] == j["followup_session"]["id"] and asal["lanjutan"]["status"] == "open"
    lanjut = asal["lanjutan"]["id"]
    assert lanjut in {s["id"] for s in await _ok(await klien.get("/api/cycle-count/sessions", headers=op["petugas"], params={"status": "open"}))}
    rec = await _ok(await klien.get(_u(lanjut, "roll-reconcile"), headers=op["petugas"]))
    assert [x["code"] for x in rec["lines"]] == [kode] and [x["roll_id"] for x in rec["missing"]] == [barang["roll"][KANDA]]
    await _ok(await _isi(klien, op["petugas"], lanjut, rec["lines"][0]["id"], product_id=barang["prod"], owner_entity_id=KANDA, qty=7.5))
    await _ok(await klien.post(_u(lanjut, "roll-missing-recount"), headers=op["petugas"], json={"roll_id": barang["roll"][KANDA]}))
    j = await _putus(klien, op, lanjut)
    assert j["status"] == "approved" and not j.get("followup_session")
    roll = await db.inventory_rolls.find({"product_id": barang["prod"], "owner_entity_id": KANDA, "status": "available"}, {"_id": 0}).to_list(None)
    assert [r["length_remaining"] for r in roll] == [7.5]
    assert (await _ok(await klien.get(_u(sid), headers=op["petugas"])))["lanjutan"]["status"] == "approved"


async def test_salah_pindai_ditutup_dengan_alasan(klien, db, op, barang):
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, op["petugas"], sid, "8991234567890")
    r = await _isi(klien, op["petugas"], sid, scan, bukan_roll=True, alasan="ya")
    assert r.status_code in (400, 422), r.text[:300]
    rec = await _ok(await _isi(klien, op["petugas"], sid, scan, bukan_roll=True, alasan="Kode kardus, bukan roll"))
    assert next(x for x in rec["lines"] if x["id"] == scan)["temuan"]["bukan_roll"] is True and rec["tindak_lanjut"]["kode"] == 0
    j = await _putus(klien, op, sid)
    assert j["status"] == "approved" and not j.get("followup_session") and not j.get("roll_exceptions")
    s = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})
    assert s["roll_count"]["scans"][-1]["temuan"]["alasan"] == "Kode kardus, bukan roll", "alasannya tetap tercatat"


async def test_isian_roll_temuan_dijaga(klien, db, op, barang):
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, op["petugas"], sid, f"LBL-{barang['prod']}")
    pas = {"product_id": barang["prod"], "owner_entity_id": KSC, "qty": 5}
    for ubah, kata in (({"product_id": ""}, "produk"), ({"product_id": "prod_tidak_ada"}, "roduk"), ({"owner_entity_id": ""}, "PT"),
                       ({"qty": None}, "anjang"), ({"qty": 0}, "anjang")):
        r = await _isi(klien, op["petugas"], sid, scan, **{**pas, **ubah})
        assert r.status_code == 400 and kata in r.text, (ubah, r.status_code, r.text[:300])
    await db.warehouses.update_one({"id": WH}, {"$set": {"sharing_mode": "dedicated", "entity_ids": [KANDA, CST]}})
    try:
        r = await _isi(klien, op["petugas"], sid, scan, **pas)
        assert r.status_code in (400, 403, 409) and "Gudang Opname Dua" in r.text, "gudang ini tidak melayani PT itu: " + r.text[:300]
    finally:
        await db.warehouses.update_one({"id": WH}, {"$set": {"sharing_mode": "shared", "entity_ids": []}})
    roll_biasa = (await db.cycle_count_sessions.find_one({"id": sid}))["roll_count"]["scans"][0]["id"]
    assert (await _isi(klien, op["petugas"], sid, roll_biasa, **pas)).status_code == 404, "hanya untuk kode tak dikenal"
    await _ok(await klien.post(_u(sid, "submit"), headers=op["petugas"], json={}))
    assert (await _isi(klien, op["petugas"], sid, scan, **pas)).status_code == 403, "sudah dikirim: penyetuju yang melengkapi"
    await _ok(await _isi(klien, op["kepala"], sid, scan, **pas))
    await _ok(await klien.post(_u(sid, "approve"), headers=op["kepala"], json=SETUJU))
    assert (await _isi(klien, op["kepala"], sid, scan, **pas)).status_code in (400, 409)
    assert await db.inventory_rolls.count_documents({"opname_found_code": f"LBL-{barang['prod']}"}) == 1


async def test_isian_pt_lain_tidak_tampil_untuk_peran_per_pt(klien, op, barang):
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, op["petugas"], sid, "KODE-RAHASIA-CST", 9)
    await _ok(await _isi(klien, op["petugas"], sid, scan, product_id=barang["prod"], owner_entity_id=CST))
    for tahap in ("terbuka", "disetujui"):
        for jalur in ("", "roll-reconcile"):
            j = await _ok(await klien.get(_u(sid, jalur), headers=op["dua_pt"]))
            assert CST not in str(j) and "KODE-RAHASIA-CST" not in str(j), (tahap, jalur, str(j)[:400])
        if tahap == "terbuka":
            await _putus(klien, op, sid)


async def test_roll_temuan_tanpa_harga_pokok(klien, db, op, barang):
    """Barang tanpa biaya acuan: persetujuan meminta alasannya dengan tanda yang dikenali layar, lalu bisa diteruskan."""
    prod = barang["prod"] + "_nol"
    await db.products.insert_one({"id": prod, "sku": prod.upper(), "name": "Kain tanpa modal", "base_unit": "meter", "unit": "meter",
                                  "active": True, "status": "active", "created_at": now_iso()})
    sid = await _sesi(klien, op, barang, {e: 50 for e in PTS})
    scan = await _asing(klien, op["petugas"], sid, f"NOL-{prod}", 4)
    await _ok(await _isi(klien, op["petugas"], sid, scan, product_id=prod, owner_entity_id=KSC))
    await _ok(await klien.post(_u(sid, "submit"), headers=op["petugas"], json={}))
    r = await klien.post(_u(sid, "approve"), headers=op["kepala"], json=SETUJU)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "alasan_biaya_nol", r.text[:300]
    j = await _ok(await klien.post(_u(sid, "approve"), headers=op["kepala"], json={**SETUJU, "zero_cost_reason": "Contoh hibah pemasok"}))
    assert j["status"] == "approved"
    assert (await _per_pt(klien, op["petugas"], sid))[KSC]["lebih"] == 4


# ─── 3. Hasil per PT = yang diterapkan ──────────────────────────────────────────────────────────────────────────────
async def test_hasil_per_pt_sesudah_disetujui(klien, db, op, barang):
    sid = await _sesi(klien, op, barang, {KSC: 48}, dicari=(CST,))   # KSC kurang 2; Kanda belum dicari ulang; CST dihapus
    scan = await _asing(klien, op["petugas"], sid, f"LBL-{barang['prod']}", 12)
    await _ok(await _isi(klien, op["petugas"], sid, scan, product_id=barang["prod"], owner_entity_id=KANDA))
    sebelum = await _per_pt(klien, op["petugas"], sid)
    j = await _putus(klien, op, sid)
    assert j["status"] == "approved_with_exceptions"
    per = await _per_pt(klien, op["petugas"], sid)
    ambil = ("lebih", "kurang", "selisih", "hilang", "belum_ketemu", "temuan")
    harus = {KSC: (0, 2, 1, 0, 0, 0), KANDA: (12, 0, 1, 0, 1, 1), CST: (0, 50, 1, 1, 0, 0)}
    assert {e: tuple(per[e][k] for k in ambil) for e in PTS} == harus
    assert {e: len(per[e]["journal_ids"]) for e in PTS} == {KSC: 1, KANDA: 1, CST: 1}
    await _cocok_dengan_stok(db, klien, op, sid, barang, per)
    assert {x["entity_id"]: x for x in j["per_pt"]} == per, "jawaban persetujuan = rinciannya"
    assert {e: tuple(sebelum[e][k] for k in ambil) for e in PTS} == harus, "sebelum disetujui: yang akan diterapkan"


async def test_yang_tertahan_tidak_dihitung_sebagai_potongan(klien, db, op, barang):
    """Roll hilang yang masih dipesan tidak dihapus: tertulis belum diterapkan, bukan kurang."""
    await db.inventory_rolls.update_one({"id": barang["roll"][CST]}, {"$set": {"length_reserved": 5.0}})
    sid = await _sesi(klien, op, barang, {KSC: 50, KANDA: 50}, dicari=(CST,))
    await _putus(klien, op, sid)
    per = await _per_pt(klien, op["petugas"], sid)
    assert (per[CST]["kurang"], per[CST]["tertahan"], per[CST]["journal_ids"]) == (0, 1, []), per[CST]
    assert (await _ok(await klien.get(_u(sid), headers=op["petugas"])))["tindak_lanjut"]["tertahan"] == 1


def test_ringkasan_opname_per_barang_memakai_yang_diterapkan():
    from services import opname_per_pt as opt
    dasar = {"status": "counted", "product_id": "p", "expected_qty": 50, "actual_qty": 40}
    sesi = {"entity_id": KSC, "items": [
        {**dasar, "id": "a", "owner_entity_id": KSC, "adjustment": {"status": "exception", "requested": -10, "applied": -4, "unresolved": -6, "journal_id": "j1"}},
        {**dasar, "id": "b", "owner_entity_id": KANDA, "adjustment": {"status": "applied", "requested": -10, "applied": -10, "journal_id": "j2"}}]}
    ambil = lambda s: {x["entity_id"]: (x["kurang"], x["selisih"], x["tertahan"]) for x in opt.ringkas({**sesi, "status": s})}  # noqa: E731
    assert ambil("approved_with_exceptions") == {KSC: (4, 1, 1), KANDA: (10, 1, 0)}
    assert ambil("submitted")[KANDA] == (10, 1, 0)


# ─── 5. Cetakan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def _cetak(klien, h, sid: str) -> str:
    r = await klien.get(f"/api/pdf/render/cycle_count/{sid}", headers=h, params={"format": "html"})
    assert r.status_code == 200, r.text[:300]
    return r.text


def _sel(html: str, kunci: str) -> list:
    """Isi sel baris tabel yang memuat `kunci`."""
    import re
    baris = next(b for b in re.findall(r"<tr>(.*?)</tr>", html, re.S) if kunci in b)
    return [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", baris, re.S)]


async def test_cetakan_memuat_daftar_roll(klien, db, op, barang, peran):
    sid = await _sesi(klien, op, barang, {KSC: 48}, dicari=(CST,))
    kode = f"LBL-{barang['prod']}"
    scan = await _asing(klien, op["petugas"], sid, kode, 12)
    await _asing(klien, op["petugas"], sid, "KODE-LAIN")
    await _ok(await _isi(klien, op["petugas"], sid, scan, product_id=barang["prod"], owner_entity_id=KANDA))
    nama = {e["id"]: e.get("short_name") or e.get("legal_name") async for e in db.business_entities.find({"id": {"$in": list(PTS)}})}
    produk = (await db.products.find_one({"id": barang["prod"]}))["name"]
    for tahap in ("terbuka", "disetujui"):
        html = await _cetak(klien, op["petugas"], sid)
        for e, sistem, fisik, beda in ((KSC, "50 meter", "48 meter", "-2"), (KANDA, "50 meter", "-", "-"), (CST, "50 meter", "0 meter", "-50")):
            sel = _sel(html, barang["no"][e])
            assert nama[e] in sel and produk in sel, (tahap, sel)
            assert [sistem, fisik, beda] == sel[-4:-1], (tahap, e, sel)
        sel = _sel(html, kode)
        assert nama[KANDA] in sel and sel[-3:-1] == ["12 meter", "+12"], (tahap, sel)
        assert "belum dikenali" in _sel(html, "KODE-LAIN")[-1], _sel(html, "KODE-LAIN")
        assert "Rp" not in html.split("<body>")[1], "kertas petugas tanpa rupiah"
        if tahap == "terbuka":
            await _putus(klien, op, sid)
    assert "RL-" in " ".join(_sel(html, kode)) or "roll baru" in " ".join(_sel(html, kode)).lower(), "nomor roll barunya disebut"
    satu = await _cetak(klien, peran["dua"], sid)
    assert barang["no"][CST] not in satu and barang["no"][KSC] in satu


async def test_cetakan_panjang_lengkap(klien, db, op, barang):
    """Ratusan roll: semuanya tercetak, urut PT lalu nomor roll, kepala tabel berulang tiap halaman."""
    dasar = await db.inventory_rolls.find_one({"id": barang["roll"][KSC]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**dasar, "id": f"{dasar['id']}_{i}", "roll_no": f"PJG-{i:03d}", "owner_entity_id": PTS[i % 3], "entity_id": PTS[i % 3]}
                                          for i in range(180)])
    sid = await _sesi(klien, op, barang, {KSC: 50})
    html = await _cetak(klien, op["petugas"], sid)
    letak = [html.index(f"PJG-{i:03d}") for i in range(180)]
    assert len(set(letak)) == 180
    for sisa in range(3):
        satu_pt = letak[sisa::3]
        assert satu_pt == sorted(satu_pt)
    assert "<thead>" in html


async def test_cetakan_ribuan_roll_mendahulukan_yang_perlu_dilihat(klien, db, op, barang, monkeypatch):
    """Gudang berisi ribuan roll: kertasnya dibatasi, yang selisih selalu dirinci, dan sisanya disebut jumlahnya."""
    from services import pdf_resolvers
    monkeypatch.setattr(pdf_resolvers, "_OPNAME_MAKS_BARIS", 5)
    dasar = await db.inventory_rolls.find_one({"id": barang["roll"][KSC]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**dasar, "id": f"{dasar['id']}_{i}", "roll_no": f"RBN-{i:03d}"} for i in range(20)])
    sid = await _sesi(klien, op, barang, {CST: 48})
    html = await _cetak(klien, op["petugas"], sid)
    assert _sel(html, barang["no"][CST])[-2] == "-2", "yang selisih tidak pernah terpotong"
    assert html.count("Belum ketemu</td>") == 4 and "18 roll lain tidak dirinci" in html
