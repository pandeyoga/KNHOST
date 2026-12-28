"""BMM-IMPOR (pemilik 23 Des 2026) — impor Excel Barang Masuk Manual format opname
(kontrak `.superpowers/sdd/2026-12-22-kode-produk-baru/bmm-impor-kontrak.md`, `services/bmm_import_service.py`).

Berkas uji dibangun dari `data/bmm_impor_opname_woven_4.json` = isi bermakna berkas pemilik `Opname_Woven_4.xlsx`
(judul kolom asli "Yard Roll 1..46" + kolom TANPA JUDUL sesudahnya — baris SURITEX 137 roll; lembar "Woven Print" bernol).
Urutan uji = keadaan produksi: batch 1 (5 baris, 2 pemasok, 2 induk) diimpor + diposting lebih dulu, lalu berkas penuh
(35 baris) → 5 dilewati, 30 masuk (SURITEX + GISTEX, 350 roll, 20.042 yd).

    python -m pytest backend/tests_mem/test_BMMIMPOR_impor_excel.py -n 0 -q
    KN_SAMPEL_OPNAME=/tmp/Opname_Woven_4.xlsx python -m pytest … -k sampel_asli   # berkas pemilik utuh (bila ada)
"""
import io
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
import pytest

from pembantu import hari_ini_tetap

PT = ""   # PT Cipta Sandang (CST, kode produk CS) — dibuat bootstrap (`NEW_ENTITY_CST`); id diisi fixture `siap`
WH = "wh_bmmi_woven"
URL = "/api/inventory/manual-receipts"
IMP = f"{URL}/import"
DATA = Path(__file__).resolve().parent / "data" / "bmm_impor_opname_woven_4.json"
BATCH1 = ("SNOWY SILKY", "CERUTY UL")
KODE_B1 = {"MR. JAE HYUN": "JHY", "PT. BUDI AGUNG": "BAG"}
KODE_B2 = {"SURITEX": "SRT", "GISTEX": "GST"}


def _sumber() -> Dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _xlsx(lembar: List[Dict[str, Any]]) -> bytes:
    """[{nama, judul, baris: [{baris, sel}]}] → .xlsx (baris di nomor aslinya)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for lb in lembar:
        ws = wb.create_sheet(lb["nama"])
        for j, h in enumerate(lb["judul"], start=1):
            ws.cell(row=1, column=j, value=h)
        for r in lb["baris"]:
            for j, v in enumerate(r["sel"], start=1):
                if v is not None:
                    ws.cell(row=r["baris"], column=j, value=v)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _berkas_opname(saring=None) -> bytes:
    src = _sumber()
    if saring:
        for lb in src["lembar"]:
            lb["baris"] = [r for r in lb["baris"] if saring(lb["nama"], r)]
    return _xlsx(src["lembar"])


def _judul_woven() -> List[str]:
    return _sumber()["lembar"][0]["judul"]


def _baris(nama: str, warna: Any, pemasok: str, yards: List[float], *, pt: str = "CST", asal: str = "Lokal",
           grade: str = "A", kelompok: Optional[str] = None, total_roll: Any = None, total_yard: Any = None,
           kode: Optional[str] = None) -> List[Any]:
    """Satu baris format lembar Woven asli (14 kolom kepala + yard)."""
    n = len(yards) if total_roll is None else total_roll
    t = sum(yards) if total_yard is None else total_yard
    return [pt, kode, kelompok, asal, grade, nama, None, None, warna, "YARD", None, pemasok, n, t, *yards]


def _berkas_woven(rows: List[List[Any]], nama: str = "Woven") -> bytes:
    return _xlsx([{"nama": nama, "judul": _judul_woven(),
                   "baris": [{"baris": i, "sel": r} for i, r in enumerate(rows, start=2)]}])


async def _pratinjau(klien, h, isi: bytes, *, gudang: str = WH, nama: str = "Opname_Woven_4.xlsx"):
    return await klien.post(f"{IMP}/preview", headers=h, data={"warehouse_id": gudang},
                            files={"file": (nama, isi, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


async def _ok(klien, h, isi: bytes, **kw) -> Dict[str, Any]:
    r = await _pratinjau(klien, h, isi, **kw)
    assert r.status_code == 200, r.text
    return r.json()


async def _konfirmasi(klien, h, token: str, kode: Optional[Dict[str, str]] = None):
    return await klien.post(f"{IMP}/confirm", headers=h, json={"token": token, "kode_pemasok": kode or {}})


def _kode(r) -> str:
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else str(d)


async def _mode(klien, kepala_admin, aktif: bool) -> None:
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": aktif, "scope_type": "entity", "scope_id": PT,
        "reason": "uji impor BMM"}]})
    assert r.status_code == 200, r.text


async def _hitung(db) -> Dict[str, int]:
    return {k: await db[k].count_documents({}) for k in ("suppliers", "product_templates", "products", "manual_receipts",
                                                         "inventory_rolls", "klaim_kode_pemasok")}


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    """Kode artikel memuat dua angka tahun WIB saat induk disimpan (`CT-WV26…`): tahun dibekukan ke tahun berkas uji."""
    with hari_ini_tetap("2026-12-23"):
        yield


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    global PT
    ent = await db.business_entities.find_one({"doc_prefix": "CST"}, {"_id": 0})
    assert ent and ent.get("kode_produk") == "CT" and ent.get("status") == "active", ent
    PT = ent["id"]
    # Produksi 23 Des 2026: kode produk PT Cipta Sandang CS → CT; kode lama dicatat supaya berkas opname lama terbaca.
    await db.business_entities.update_one({"id": PT}, {"$set": {"kode_produk_lama": ["CS"]}})
    for nama, kode2 in (("Woven", "WV"), ("Printing", "PR")):
        ada = await db.product_categories.find_one({"name": {"$regex": f"^{nama}$", "$options": "i"}}, {"_id": 0})
        if ada:
            await db.product_categories.update_one({"id": ada["id"]}, {"$set": {"kode2": kode2, "status": "active"}})
        else:
            await db.product_categories.insert_one({"id": f"cat_bmmi_{kode2}", "code": nama.upper(), "name": nama,
                                                    "kode2": kode2, "base_unit": "yard", "status": "active"})
    await db.warehouses.insert_one({"id": WH, "code": "RCM-WV", "name": "Rancamalang · Gudang Woven",
                                    "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [], "active": True,
                                    "is_active": True, "zones": []})
    await _mode(klien, kepala_admin, True)
    return True


@pytest.fixture(scope="module")
async def h(sesi, siap):
    return await sesi("admin@kainnusantara.id", entitas=PT)


# ── templat & galat berkas ───────────────────────────────────────────────────────────────────────────────────────
async def test_templat_xlsx_sah_dan_contoh_tidak_diimpor(klien, h):
    r = await klien.get(f"{IMP}/template", headers=h)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Woven", "Petunjuk"]
    judul = [c.value for c in wb["Woven"][1]]
    for kol in ("PT", "Kode Barang", "Kelompok", "Import / Lokal", "Grade", "Nama Barang", "LOT", "Warna", "SUPLIER",
                "Lebar (m)", "Gramasi (g/m²)", "Total Qty Roll", "Total Yard", "Yard Roll 1"):
        assert kol in judul, kol
    assert judul.index("Gramasi (g/m²)") < judul.index("Total Qty Roll")   # kolom opsional tidak di wilayah yard
    assert not [k for k in judul if "HPP" in str(k)]   # GUDANG-1 (U08) — harga pokok diisi Keuangan, bukan di berkas gudang
    contoh = [c.value for c in wb["Woven"][2]]
    assert contoh[judul.index("Status")] == "CONTOH" and contoh[judul.index("LOT")] == "000000"
    j = await _ok(klien, h, r.content, nama="templat.xlsx")   # baris CONTOH tidak diimpor
    assert j["ringkasan"]["baris"] == 0 and j["berkas"]["lembar"] == ["Woven"]


async def test_galat_berkas_dan_gudang(klien, h):
    r = await _pratinjau(klien, h, b"bukan excel sama sekali")
    assert r.status_code == 400 and _kode(r) == "BUKAN_XLSX", r.text
    wb = openpyxl.Workbook()
    wb.active.append(["PT", "Nama Barang", "Total Yard"])
    buf = io.BytesIO()
    wb.save(buf)
    r = await _pratinjau(klien, h, buf.getvalue())
    assert r.status_code == 400 and _kode(r) == "KOLOM_WAJIB_KURANG", r.text
    assert "Warna" in r.json()["detail"]["message"]
    r = await _pratinjau(klien, h, _berkas_opname(), gudang="")
    assert r.status_code == 400 and _kode(r) == "GUDANG_WAJIB", r.text
    r = await _pratinjau(klien, h, _berkas_opname(), gudang="wh_tidak_ada")
    assert r.status_code == 404, r.text


# ── batch 1 (keadaan produksi 22 Des) lewat impor, lalu diposting ────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def batch1(klien, db, h):
    isi = _berkas_opname(lambda lembar, r: lembar == "Woven" and len(r["sel"]) > 5 and r["sel"][5] in BATCH1)
    j = await _ok(klien, h, isi)
    r = await _konfirmasi(klien, h, j["token"], KODE_B1)
    assert r.status_code == 200, r.text
    hasil = r.json()
    for b in hasil["bmm"]:
        rp = await klien.post(f"{URL}/{b['id']}/post", headers=h)
        assert rp.status_code == 200, rp.text
    return {"pratinjau": j, "hasil": hasil}


async def test_batch1_kode_usulan_dan_posting(db, batch1):
    j, hasil = batch1["pratinjau"], batch1["hasil"]
    rk = j["ringkasan"]
    assert (rk["baris"], rk["masuk"], rk["dilewati"], rk["ditolak"]) == (5, 5, 0, 0), j["baris"]
    assert (rk["roll"], rk["yard"], rk["pemasok_baru"], rk["induk_baru"], rk["varian_baru"], rk["dokumen"]) == \
        (134, 10235.0, 2, 2, 5, 2)
    assert {p["nama"]: p["kode_usulan"] for p in j["pemasok"]} == KODE_B1   # usulan dari nama = keputusan pemilik
    assert [a["kode_perkiraan"] for a in j["artikel"]] == ["CT-WV26000001-L-???", "CT-WV26000002-L-???"]
    assert hasil["dibuat"] == {"pemasok": 2, "induk": 2, "varian": 5} and hasil["dilewati"] == 0
    rolls = await db.inventory_rolls.count_documents({"acquired.ref_id": {"$in": [b["id"] for b in hasil["bmm"]]}})
    assert rolls == 134


# ── pratinjau berkas penuh ───────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def penuh(klien, db, h, batch1):
    sebelum = await _hitung(db)
    j = await _ok(klien, h, _berkas_opname())
    return {"j": j, "sebelum": sebelum, "sesudah": await _hitung(db)}


async def test_pratinjau_berkas_opname_hitungan(penuh, batch1):
    j = penuh["j"]
    assert penuh["sebelum"] == penuh["sesudah"]   # pratinjau tidak menulis apa pun (selain token)
    assert j["token"].startswith("imp_") and len(j["berkas"]["sha256"]) == 64
    assert j["berkas"]["lembar"] == ["Woven", "Woven Print"]
    assert j["gudang"] == {"id": WH, "nama": "Rancamalang · Gudang Woven"}
    assert j["ringkasan"] == {"baris": 35, "masuk": 30, "dilewati": 5, "ditolak": 0, "roll": 350, "yard": 20042.0,
                              "pemasok_baru": 2, "induk_baru": 2, "varian_baru": 30, "dokumen": 2}
    nomor = {b["number"] for b in batch1["hasil"]["bmm"]}
    lewat = [b for b in j["baris"] if b["status"] == "dilewati"]
    assert [b["artikel"] for b in lewat] == ["SNOWY SILKY"] * 3 + ["CERUTY UL"] * 2
    assert all(b["alasan"] in {f"sudah terdaftar ({n})" for n in nomor} for b in lewat), lewat
    suri = next(b for b in j["baris"] if b["artikel"] == "CERUTY ULTRAFINE L")
    assert (suri["lembar"], suri["baris"], suri["roll"], suri["yard"], suri["lot"], suri["status"]) == \
        ("Woven", 8, 137, 8202.0, "000000", "masuk")   # 137 roll: "Yard Roll 1..46" + kolom tanpa judul
    p = {x["nama"]: x for x in j["pemasok"]}
    assert set(p) == {"SURITEX", "GISTEX"}
    assert all(x["status"] == "baru" and x["supplier_id"] is None and x["butuh_izin"] is False for x in p.values())
    assert (p["SURITEX"]["kode_usulan"], p["GISTEX"]["kode_usulan"]) == ("SRT", "GST")
    a = {x["nama"]: x for x in j["artikel"]}
    assert a["CERUTY ULTRAFINE L"]["kode_perkiraan"] == "CT-WV26000003-L-???"
    assert a["CERUTY"]["kode_perkiraan"] == "CT-WV26000004-L-???"
    assert a["CERUTY"]["lebar_perkiraan"] is True and a["CERUTY"]["gramasi_perkiraan"] is True
    assert a["CERUTY"]["kategori"] == "Woven"
    warna = [v["warna"] for v in a["CERUTY"]["varian"]]
    assert len(warna) == 29 and warna[:3] == ["39", "42C", "33C"] and "3/DUSTY PINK" in warna   # warna apa adanya
    # P-14 (24 Des) — kode perkiraan varian grade A berakhiran -A, sama dengan kode yang dibuat saat konfirmasi
    assert a["CERUTY"]["varian"][0]["kode_perkiraan"] == "CT-WV26000004-L-???-001-A"
    assert [d["roll"] for d in j["dokumen"]] == [137, 213]
    assert all(x["pt"] == PT and x["pt_kode"] == "CT" for x in j["pemasok"] + j["dokumen"])


async def test_kode_pemasok_wajib_sah_dan_belum_dipakai(klien, db, h, penuh):
    tok = penuh["j"]["token"]
    sebelum = await _hitung(db)
    r = await _konfirmasi(klien, h, tok, {"SURITEX": "SRT"})
    assert r.status_code == 400 and _kode(r) == "KODE_PEMASOK_WAJIB" and r.json()["detail"]["pemasok"] == "GISTEX"
    r = await _konfirmasi(klien, h, tok, {"SURITEX": "S-1", "GISTEX": "GST"})
    assert r.status_code == 400 and _kode(r) == "KODE_PEMASOK_TIDAK_SAH", r.text
    assert r.json()["detail"]["pemasok"] == "SURITEX" and r.json()["detail"]["message"]
    r = await _konfirmasi(klien, h, tok, {"SURITEX": "GST", "GISTEX": "GST"})
    assert r.status_code == 400 and _kode(r) == "KODE_PEMASOK_TIDAK_SAH", r.text
    assert r.json()["detail"]["pemasok"] == "GISTEX"
    r = await _konfirmasi(klien, h, tok, {"SURITEX": "jhy", "GISTEX": "GST"})   # dipakai MR. JAE HYUN (batch 1)
    assert r.status_code == 409 and _kode(r) == "KODE_SUDAH_DIPAKAI", r.text
    assert r.json()["detail"]["pemasok"] == "SURITEX"
    assert await _hitung(db) == sebelum


@pytest.fixture(scope="module")
async def konfirmasi_penuh(klien, h, penuh):
    r = await _konfirmasi(klien, h, penuh["j"]["token"], {"suritex": "srt", "GISTEX": "GST"})   # kunci & kode longgar
    assert r.status_code == 200, r.text
    return r.json()


async def test_konfirmasi_membuat_draf_dan_master(klien, db, h, penuh, konfirmasi_penuh):
    hasil = konfirmasi_penuh
    assert hasil["dibuat"] == {"pemasok": 2, "induk": 2, "varian": 30} and hasil["dilewati"] == 5
    assert [(b["pemasok"], b["status"], b["roll"], b["yard"]) for b in hasil["bmm"]] == \
        [("Suritex", "draft", 137, 8202.0), ("Gistex", "draft", 213, 11840.0)]
    ids = [b["id"] for b in hasil["bmm"]]
    docs = {d["id"]: d async for d in db.manual_receipts.find({"id": {"$in": ids}}, {"_id": 0})}
    assert all(d["status"] == "draft" and d["entity_id"] == PT and d["warehouse_id"] == WH for d in docs.values())
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": {"$in": ids}}) == 0   # roll lahir saat posting
    sups = {s["kode_singkat"]: s async for s in db.suppliers.find({"kode_singkat": {"$in": ["SRT", "GST"]}}, {"_id": 0})}
    assert set(sups) == {"SRT", "GST"} and all(s["entity_id"] == PT for s in sups.values())
    assert {k["_id"] async for k in db.klaim_kode_pemasok.find({"_id": {"$in": ["SRT", "GST"]}})} == {"SRT", "GST"}
    tpl = {t["sku_prefix"]: t async for t in db.product_templates.find({"pt_pendaftar": PT}, {"_id": 0})}
    assert {"CT-WV26000003-L-SRT", "CT-WV26000004-L-GST"} <= set(tpl)
    gst = tpl["CT-WV26000004-L-GST"]
    assert (gst["name"], gst["category"], gst["origin"], gst["supplier_id"]) == \
        ("CERUTY", "Woven", "lokal", sups["GST"]["id"])
    assert gst["lebar"] == 1.48 and gst["gramasi"] == 160.0 and gst["perkiraan"] == {"gramasi": 160.0, "lebar": 1.48}
    assert "PERKIRAAN" in gst["catatan_kerja"] and gst["description"] == ""   # PRODUK-1: catatan kerja bukan keterangan untuk pelanggan
    var = {p["sku"]: p async for p in db.products.find({"template_id": gst["id"]}, {"_id": 0})}
    assert len(var) == 29 and var["CT-WV26000004-L-GST-001-A"]["color"] == "39"
    assert any(p["color"] == "3/DUSTY PINK" for p in var.values())
    gis = docs[ids[1]]
    assert len(gis["lines"]) == 29 and all(ln["lot"] == "000000" and ln["unit"] == "yard" for ln in gis["lines"])
    by_pid = {p["id"]: p for p in var.values()}
    l43 = next(ln for ln in gis["lines"] if by_pid[ln["product_id"]]["color"] == "43")
    assert len(l43["lengths"]) == 61 and l43["lengths"][:3] == [57.0, 46.0, 60.0]   # urut berkas
    # idempoten: token sama → jawaban sama, tanpa dokumen ganda
    jumlah = await db.manual_receipts.count_documents({})
    r = await _konfirmasi(klien, h, penuh["j"]["token"], KODE_B2)
    assert r.status_code == 200 and r.json() == hasil, r.text
    assert await db.manual_receipts.count_documents({}) == jumlah


async def test_pratinjau_ulang_melewati_draf_dan_posted(klien, db, h, konfirmasi_penuh):
    j = await _ok(klien, h, _berkas_opname())
    assert (j["ringkasan"]["masuk"], j["ringkasan"]["dilewati"]) == (0, 35)
    draf = [b for b in j["baris"] if "draf" in b["alasan"]]
    assert len(draf) == 30 and draf[0]["alasan"].endswith("(belum diposting)")
    r = await _konfirmasi(klien, h, j["token"])
    assert r.status_code == 400 and _kode(r) == "TIDAK_ADA_BARIS", r.text
    # draf diposting dari rincian BMM → roll lahir; pratinjau berikutnya: "sudah terdaftar"
    suri = konfirmasi_penuh["bmm"][0]
    rp = await klien.post(f"{URL}/{suri['id']}/post", headers=h)
    assert rp.status_code == 200, rp.text
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": suri["id"], "dye_lot": "000000"}) == 137
    j = await _ok(klien, h, _berkas_opname())
    b = next(x for x in j["baris"] if x["artikel"] == "CERUTY ULTRAFINE L")
    assert b["status"] == "dilewati" and b["alasan"] == f"sudah terdaftar ({suri['number']})"


async def test_induk_ada_varian_ada_dan_warna_baru(klien, db, h, konfirmasi_penuh):
    """Yard beda satu roll → bukan dobel (masuk ke varian yang ada); warna baru di induk yang ada → varian baru nomor
    berikutnya; grade B baru → pilihan grade ditambahkan."""
    src = _sumber()["lembar"][0]["baris"]
    hitam = next(r["sel"] for r in src if len(r["sel"]) > 8 and r["sel"][5] == "SNOWY SILKY" and r["sel"][8] == "HITAM")
    yards = list(hitam[14:])
    yards[0] += 1
    isi = _berkas_woven([_baris("SNOWY SILKY", "HITAM", "MR. JAE HYUN", yards),
                         _baris("SNOWY SILKY", "MERAH MUDA", "MR. JAE HYUN", [50, 51]),
                         _baris("SNOWY SILKY", "HITAM", "MR. JAE HYUN", [40], grade="B")])
    j = await _ok(klien, h, isi)
    assert j["ringkasan"]["masuk"] == 3 and j["ringkasan"]["induk_baru"] == 0 and j["ringkasan"]["varian_baru"] == 2
    a = j["artikel"][0]
    assert a["status"] == "ada" and a["kode"] == "CT-WV26000001-L-JHY" and a["template_id"]
    v = {(x["warna"], x["grade"]): x for x in a["varian"]}
    assert v[("HITAM", "A")]["status"] == "ada" and v[("HITAM", "A")]["kode"] == "CT-WV26000001-L-JHY-001-A"
    assert v[("MERAH MUDA", "A")]["kode_perkiraan"] == "CT-WV26000001-L-JHY-004-A"
    assert v[("HITAM", "B")]["kode_perkiraan"] == "CT-WV26000001-L-JHY-001-B"
    assert j["pemasok"][0]["status"] == "ada" and j["pemasok"][0]["kode_singkat"] == "JHY"
    r = await _konfirmasi(klien, h, j["token"])
    assert r.status_code == 200, r.text
    assert r.json()["dibuat"] == {"pemasok": 0, "induk": 0, "varian": 2}
    skus = {p["sku"] async for p in db.products.find({"template_id": a["template_id"]}, {"_id": 0, "sku": 1})}
    assert {"CT-WV26000001-L-JHY-004-A", "CT-WV26000001-L-JHY-001-B"} <= skus
    tpl = await db.product_templates.find_one({"id": a["template_id"]}, {"_id": 0})
    assert "MERAH MUDA" in [o["label"] for x in tpl["axes"] if x["key"] == "color" for o in x["options"]]


async def test_alasan_ditolak_dan_kategori_print(klien, db, h, konfirmasi_penuh):
    rows = [
        _baris("KAIN A", "HITAM", "PEMASOK UJI", [50], pt="XYZ"),
        _baris("KAIN B", "HITAM", "PEMASOK UJI", [50], kelompok="BATIK TIDAK ADA"),
        _baris("KAIN C", "HITAM", "PEMASOK UJI", [50], asal=None),
        _baris("KAIN D", "HITAM", "PEMASOK UJI", [50, 40], total_yard=91),
        _baris("KAIN E", "HITAM", "PEMASOK UJI", [50, 40], total_roll=3),
        _baris("KAIN F", "HITAM", "PEMASOK UJI", [50, "rusak"], total_yard=50, total_roll=2),
        _baris("KAIN G", "HITAM", "PEMASOK UJI", [50], grade="Z"),
        _baris("KAIN H", "HITAM", "", [50]),
        _baris("KAIN I", "HITAM", "PEMASOK UJI", [50], kode="KODE-TIDAK-ADA"),
        _baris("KAIN J", "MERAH", "PEMASOK UJI", [50, 60], kelompok="WOVEN PRINT", pt="CS"),   # kode PT LAMA Cipta Sandang (sebelum 23 Des) tetap dikenali
    ]
    j = await _ok(klien, h, _berkas_woven(rows))
    alasan = {b["artikel"]: (b["status"], b["alasan"]) for b in j["baris"]}
    assert alasan["KAIN A"][1].startswith("PT “XYZ” tidak dikenal")
    assert alasan["KAIN B"][1].startswith("Kategori “BATIK TIDAK ADA” tidak dikenal")
    assert alasan["KAIN C"][1].startswith("Kolom Import / Lokal kosong")
    assert alasan["KAIN D"][1].startswith("Jumlah yard per roll 90 ≠ Total Yard 91")
    assert alasan["KAIN E"][1].startswith("Jumlah roll 2 (sel yard terisi) ≠ Total Qty Roll 3")
    assert alasan["KAIN F"][1].startswith("Yard tidak valid di kolom P")
    assert alasan["KAIN G"][1].startswith("Grade “Z” tidak sah")
    assert alasan["KAIN H"][1].startswith("Pemasok kosong")
    assert alasan["KAIN I"][1].startswith("Kode Barang “KODE-TIDAK-ADA” tidak ditemukan")
    assert alasan["KAIN J"] == ("masuk", "")
    assert j["ringkasan"]["ditolak"] == 9 and j["ringkasan"]["masuk"] == 1
    art = j["artikel"][0]
    assert (art["kategori"], art["pt_kode"], art["kode_perkiraan"]) == ("Printing", "CT", "CT-PR26000001-L-???")


async def test_izin_cakupan_dan_mode(klien, db, h, kepala_admin, akun, sesi, peran_tanpa_acuan, konfirmasi_penuh):
    isi = _berkas_woven([_baris("KAIN IZIN", "BIRU", "PEMASOK IZIN", [30, 31])])
    lihat = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view"]}), entitas=(PT,)), entitas=PT)
    assert (await _pratinjau(klien, lihat, isi)).status_code == 403
    assert (await klien.get(f"{IMP}/template", headers=lihat)).status_code == 403
    assert (await _konfirmasi(klien, lihat, "imp_apa_saja")).status_code == 403
    gudang = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view", "manual_in"]}), entitas=(PT,)),
                        entitas=PT)
    j = await _ok(klien, gudang, isi)
    assert j["ringkasan"]["masuk"] == 1 and j["pemasok"][0]["butuh_izin"] is True and j["artikel"][0]["butuh_izin"]
    sebelum = await _hitung(db)
    r = await _konfirmasi(klien, gudang, j["token"], {"PEMASOK IZIN": "PZN"})
    assert r.status_code == 403 and "supplier.create" in r.headers.get("x-permission-denied", ""), r.text
    assert await _hitung(db) == sebelum
    # token terikat pengguna: akun lain → TOKEN_KEDALUWARSA
    r = await _konfirmasi(klien, h, j["token"], {"PEMASOK IZIN": "PZN"})
    assert r.status_code == 409 and _kode(r) == "TOKEN_KEDALUWARSA", r.text
    # berkas lama yang masih berkolom HPP: tanpa `costing.set` barisnya ditolak
    rows = [_baris("KAIN HPP", "BIRU", "PEMASOK IZIN", [30])]
    judul = _judul_woven()[:14] + ["HPP per satuan"] + _judul_woven()[14:]
    rows[0] = rows[0][:14] + [25000] + rows[0][14:]
    isi_hpp = _xlsx([{"nama": "Woven", "judul": judul, "baris": [{"baris": 2, "sel": rows[0]}]}])
    j = await _ok(klien, gudang, isi_hpp)
    assert j["baris"][0]["status"] == "ditolak" and j["baris"][0]["alasan"].startswith("Harga pokok diisi bagian Keuangan")
    j = await _ok(klien, h, isi_hpp)   # admin boleh menetapkan harga pokok → masuk (HPP bukan yard roll)
    assert j["baris"][0]["status"] == "masuk" and j["baris"][0]["roll"] == 1
    # PT di luar penugasan
    lain = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view", "manual_in"]}), entitas=("ent_kanda",)),
                      entitas="ent_kanda")
    j = await _ok(klien, lain, isi)
    assert j["baris"][0]["status"] == "ditolak" and "di luar PT yang ditugaskan" in j["baris"][0]["alasan"]
    # mode adaptasi mati: pratinjau menolak baris; konfirmasi token lama → DATA_BERUBAH
    j = await _ok(klien, h, isi)
    assert j["ringkasan"]["masuk"] == 1
    await _mode(klien, kepala_admin, False)
    try:
        j2 = await _ok(klien, h, isi)
        assert j2["baris"][0]["status"] == "ditolak" and j2["baris"][0]["alasan"].startswith("Mode adaptasi PT Cipta Sandang mati")
        r = await _konfirmasi(klien, h, j["token"], {"PEMASOK IZIN": "PZN"})
        assert r.status_code == 409 and _kode(r) == "DATA_BERUBAH", r.text
    finally:
        await _mode(klien, kepala_admin, True)
    assert await _hitung(db) == sebelum


async def test_data_berubah_dan_kedaluwarsa(klien, db, h, konfirmasi_penuh):
    isi = _berkas_woven([_baris("KAIN UBAH", "HIJAU", "PEMASOK UBAH", [20, 21])])
    j = await _ok(klien, h, isi)
    # master berubah: pemasok bernama sama dibuat orang lain sesudah pratinjau
    r = await klien.post("/api/suppliers", headers=h, json={"name": "PEMASOK UBAH", "kode_singkat": "PUB",
                                                            "entity_id": PT})
    assert r.status_code == 200, r.text
    r = await _konfirmasi(klien, h, j["token"], {"PEMASOK UBAH": "PUX"})
    assert r.status_code == 409 and _kode(r) == "DATA_BERUBAH", r.text
    j = await _ok(klien, h, isi)
    assert j["pemasok"][0]["status"] == "ada" and j["pemasok"][0]["kode_singkat"] == "PUB"
    await db.bmm_import_tokens.update_one({"_id": j["token"]}, {"$set": {"kedaluwarsa": "2026-01-01T00:00:00+00:00"}})
    r = await _konfirmasi(klien, h, j["token"])
    assert r.status_code == 409 and _kode(r) == "TOKEN_KEDALUWARSA", r.text
    r = await _konfirmasi(klien, h, "imp_tidak_ada")
    assert r.status_code == 409 and _kode(r) == "TOKEN_KEDALUWARSA", r.text


async def test_sampel_asli_pemilik():
    """Berkas pemilik utuh (1,9 MB, 31 ribu baris kosong/nol) — dibaca sama dengan berkas uji ringkas."""
    path = os.environ.get("KN_SAMPEL_OPNAME", "")
    if not path or not Path(path).is_file():
        pytest.skip("KN_SAMPEL_OPNAME tidak diisi (berkas pemilik Opname_Woven_4.xlsx)")
    from services import bmm_import_service as svc
    b = svc.baca_berkas(Path(path).read_bytes(), "Opname_Woven_4.xlsx")
    assert b["lembar"] == ["Woven", "Woven Print"] and len(b["baris"]) == 35
    suri = next(x for x in b["baris"] if x["nama"] == "CERUTY ULTRAFINE L")
    assert len(suri["yards"]) == 137 and sum(suri["yards"]) == 8202
    assert sum(len(x["yards"]) for x in b["baris"]) == 484
    ringkas = svc.baca_berkas(_berkas_opname(), "ringkas.xlsx")
    assert [(x["lembar"], x["baris"], x["warna"], x["yards"]) for x in ringkas["baris"]] == \
        [(x["lembar"], x["baris"], x["warna"], x["yards"]) for x in b["baris"]]
