"""KODE Task 6 — keputusan pemilik lanjutan 22 Des (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`
§2.1 P-9/P-10, §6.3 R-15/R-16):

* P-10 / R-15 — kode singkat pemasok unik PER IDENTITAS (`identitas_pemasok`: `grp:<PT mitra>` untuk salinan pemasok grup
  `sup_grp_<tuan>_<mitra>`, selain itu id baris). Salinan beridentitas sama berkode sama (mengisi satu → semua ikut);
  identitas lain → 409; klaim atomik (`klaim_kode_pemasok`, `_id` = kode); kunci sesudah dipakai per identitas; salinan baru
  dari sinkron pemasok grup mewarisi kode; pembanding R-9 (`PEMASOK_BEDA`) membandingkan identitas; alat ganti kode
  menganggap kode bersama / nama sama = satu pemasok; migrasi start idempoten.
* P-9 / R-16 — rencana & terapkan ganti kode melewati induk diarsip, induk yang semua variannya nonaktif, varian nonaktif.
* Tambahan pemilik (transfer antar-PT): induk buatan sendiri KF menunjuk salinan "Kanda Fabric" di buku PT lain — pemasok
  tampil untuk pemegang visibilitas `supplier` di sesi PT mana pun, tersembunyi untuk sales; transaksi antar-PT untuk produk
  berkode baru & produk yang diganti kodenya memotret kode yang sama di kedua sisi, harga kontrak internal per
  `product_id`, tanpa peringatan pemasok.

Data PT dari seed: Kanda Fabric (KF), Sukacita (ST), Cipta Sandang (CS) — tiap PT punya salinan pemasok grup untuk dua PT
lainnya. Kode Kanda (`KFB`) diisi sekali di fixture `kanda` (mengisi satu salinan → semua salinan Kanda ikut).
"""
import asyncio
import json
import uuid

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from services import catalog_rules
from services import kode_migrasi_service as kms
from services import kode_produk_service as kps
from services.book_date import tanggal_buku

KANDA, KSC = "ent_kanda", "ent_ksc"
YY = tanggal_buku()[2:4]
SUP_ABC, SUP_LAIN, SUP_R1, SUP_R2, SUP_R3 = "sup_k6_abc", "sup_k6_lain", "sup_k6_r1", "sup_k6_r2", "sup_k6_r3"
#: nama kategori → kode2 (satu ruang nomor per uji)
KATEGORI = {"K6 Tampil": "TP", "K6 Interco": "IC", "K6 Ganti": "GT", "K6 Rencana": "RC", "K6 Arsip": "AR",
            "K6 Kunci": "KU"}
WH = "wh_k6"
HARGA = 25_000


def _sg(host: str, grp: str) -> str:
    return f"sup_grp_{host.replace('ent_', '')}_{grp.replace('ent_', '')}"


def _galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


def _kunci(o, out=None):
    out = set() if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(k)
            _kunci(v, out)
    elif isinstance(o, list):
        for v in o:
            _kunci(v, out)
    return out


@pytest.fixture(scope="module")
async def siap(db):
    for i, (nama, kode) in enumerate(KATEGORI.items()):
        await db.product_categories.insert_one({"id": f"cat_k6_{i}", "code": nama.upper(), "name": nama, "kode2": kode,
                                                "base_unit": "meter", "status": "active", "sort_order": 80 + i})
    await db.suppliers.insert_many([
        {"id": SUP_ABC, "code": "SUP-K6001", "name": "Pemasok ABC K6", "kode_singkat": "ABC", "status": "active",
         "entity_id": KSC},
        {"id": SUP_LAIN, "code": "SUP-K6002", "name": "Pemasok Lain K6", "status": "active", "entity_id": KSC},
        {"id": SUP_R1, "code": "SUP-K6003", "name": "Pemasok Balap Satu K6", "status": "active", "entity_id": KSC},
        {"id": SUP_R2, "code": "SUP-K6004", "name": "Pemasok Balap Dua K6", "status": "active", "entity_id": KSC},
        {"id": SUP_R3, "code": "SUP-K6005", "name": "Pemasok Balap Tiga K6", "status": "active", "entity_id": KSC},
    ])
    cst = (await db.business_entities.find_one({"doc_prefix": "CST"}, {"_id": 0, "id": 1}))["id"]
    pt = {e["id"]: e.get("kode_produk") async for e in db.business_entities.find({}, {"_id": 0})}
    assert (pt[KANDA], pt[KSC], pt[cst]) == ("KF", "ST", "CS"), pt
    return {"cst": cst, "kanda_st": _sg(KSC, KANDA), "kanda_cs": _sg(cst, KANDA), "ksc_kf": _sg(KANDA, KSC),
            "ksc_cs": _sg(cst, KSC), "cs_st": _sg(KSC, cst), "cs_kf": _sg(KANDA, cst)}


async def _kode(db, *ids):
    return [(await db.suppliers.find_one({"id": i}, {"_id": 0, "kode_singkat": 1}) or {}).get("kode_singkat", "")
            for i in ids]


@pytest.fixture(scope="module")
async def kanda(klien, kepala_admin, db, siap):
    """Kode singkat bersama Kanda Fabric `KFB` diisi lewat SATU salinan (buku ST) → salinan di buku CS ikut."""
    r = await klien.patch(f"/api/suppliers/{siap['kanda_st']}", headers=kepala_admin, json={"data": {"kode_singkat": "kfb"}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "KFB", r.text
    assert await _kode(db, siap["kanda_st"], siap["kanda_cs"]) == ["KFB", "KFB"]
    return "KFB"


# ─── P-10: kode bersama per identitas ─────────────────────────────────────────────────────────────────────────────────

def test_identitas_pemasok():
    assert kps.identitas_pemasok({"id": "sup_grp_ksc_kanda", "partner_kind": "entity", "group_entity_id": KANDA}) == \
        "grp:ent_kanda"
    assert kps.identitas_pemasok({"id": "sup_x", "group_entity_id": KANDA}) == "grp:ent_kanda"
    assert kps.identitas_pemasok({"id": "sup_x", "partner_kind": "supplier"}) == "sup_x"
    assert kps.identitas_pemasok({"id": "sup_x", "partner_kind": "entity"}) == "sup_x"   # tanpa PT mitra: baris sendiri
    rows = [{"id": "sup_grp_b", "entity_id": KSC}, {"id": "sup_grp_a", "entity_id": "ent_cs"}]
    assert kps.pilih_salinan(rows, KSC)["id"] == "sup_grp_b" and kps.pilih_salinan(rows, KANDA)["id"] == "sup_grp_a"


async def test_salinan_grup_kode_sama_dan_ikut(klien, kepala_admin, db, siap):
    """Dua salinan Cipta Sandang (buku ST & KF): mengisi satu → keduanya terisi; kode sama di salinan lain diterima;
    mengganti dari salinan lain → semua ikut, klaim kode lama dilepas."""
    st, kf = siap["cs_st"], siap["cs_kf"]
    r = await klien.patch(f"/api/suppliers/{st}", headers=kepala_admin, json={"data": {"kode_singkat": "CSX"}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "CSX", r.text
    assert await _kode(db, st, kf) == ["CSX", "CSX"]
    klaim = await db.klaim_kode_pemasok.find_one({"_id": "CSX"})
    assert klaim and klaim["identitas"] == f"grp:{siap['cst']}", klaim
    r = await klien.patch(f"/api/suppliers/{kf}", headers=kepala_admin, json={"data": {"kode_singkat": "CSX"}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "CSX", r.text
    r = await klien.patch(f"/api/suppliers/{kf}", headers=kepala_admin, json={"data": {"kode_singkat": "CSY"}})
    assert r.status_code == 200, r.text
    assert await _kode(db, st, kf) == ["CSY", "CSY"]
    assert not await db.klaim_kode_pemasok.find_one({"_id": "CSX"}), "klaim kode lama dilepas"
    assert (await db.klaim_kode_pemasok.find_one({"_id": "CSY"}))["identitas"] == f"grp:{siap['cst']}"
    log = await db.audit_logs.find_one({"action": "supplier_updated", "entity_id": kf, "after.kode_singkat": "CSY"},
                                       {"_id": 0})
    assert log and log["after"]["kode_singkat_salinan_ikut"] == [st], log
    # Kode lama sudah bebas: pemasok lain boleh memakainya.
    r = await klien.patch(f"/api/suppliers/{SUP_R3}", headers=kepala_admin, json={"data": {"kode_singkat": "CSX"}})
    assert r.status_code == 200, r.text
    # Baris grup: identitas tetap dari Profil PT (nama/NPWP/PT ditolak), kode singkat boleh.
    r = await klien.patch(f"/api/suppliers/{st}", headers=kepala_admin, json={"data": {"name": "Nama Lain"}})
    assert r.status_code == 409 and "Profil PT" in r.json()["detail"], r.text


async def test_identitas_lain_409(klien, kepala_admin, db, siap, kanda):
    for sid in (SUP_LAIN, siap["ksc_kf"]):
        r = await klien.patch(f"/api/suppliers/{sid}", headers=kepala_admin, json={"data": {"kode_singkat": kanda}})
        assert r.status_code == 409 and "Kanda Fabric" in r.json()["detail"], (sid, r.text)
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": "Pemasok Baru K6", "kode_singkat": "KFB"})
    assert r.status_code == 409, r.text
    r = await klien.patch(f"/api/suppliers/{siap['kanda_cs']}", headers=kepala_admin, json={"data": {"kode_singkat": "ABC"}})
    assert r.status_code == 409 and "Pemasok ABC K6" in r.json()["detail"], r.text
    assert await _kode(db, SUP_LAIN, siap["ksc_kf"], siap["kanda_cs"], siap["kanda_st"]) == ["", "", "KFB", "KFB"]
    # Pemasok baru dengan kode bebas → diklaim untuk barisnya sendiri.
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": "Pemasok Baru K6", "kode_singkat": "q6b"})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "Q6B", r.text
    assert (await db.klaim_kode_pemasok.find_one({"_id": "Q6B"}))["identitas"] == r.json()["id"]


async def test_klaim_serentak_tepat_satu(klien, kepala_admin, db, siap, monkeypatch):
    """Dua identitas mengklaim kode sama bersamaan → tepat satu berhasil (klaim atomik `_id`), juga tanpa pemeriksaan awal
    (pemeriksaan baca-lalu-tulis tidak atomik; yang menegakkan keunikan adalah klaim)."""
    hasil = await asyncio.gather(kps.klaim_kode_pemasok("SRV", "sup_k6_a"), kps.klaim_kode_pemasok("SRV", "sup_k6_b"),
                                 return_exceptions=True)
    menang = [h for h in hasil if h is True]
    kalah = [h for h in hasil if isinstance(h, HTTPException)]
    assert len(menang) == 1 and len(kalah) == 1 and kalah[0].status_code == 409, hasil
    assert await db.klaim_kode_pemasok.count_documents({"_id": "SRV"}) == 1

    r = await asyncio.gather(*(klien.patch(f"/api/suppliers/{s}", headers=kepala_admin, json={"data": {"kode_singkat": "SRT"}})
                               for s in (SUP_R1, SUP_R2)))
    assert sorted(x.status_code for x in r) == [200, 409], [x.text for x in r]
    pemakai = [s["id"] async for s in db.suppliers.find({"kode_singkat": "SRT"}, {"_id": 0, "id": 1})]
    assert len(pemakai) == 1 and (await db.klaim_kode_pemasok.find_one({"_id": "SRT"}))["identitas"] == pemakai[0]

    async def tanpa_periksa(kode, identitas):
        return None
    monkeypatch.setattr(kps, "tolak_kode_pemasok_ganda", tanpa_periksa)
    kalah_id = SUP_R2 if pemakai[0] == SUP_R1 else SUP_R1
    r = await klien.patch(f"/api/suppliers/{kalah_id}", headers=kepala_admin, json={"data": {"kode_singkat": "SRT"}})
    assert r.status_code == 409, r.text
    assert await _kode(db, kalah_id) == [""]


async def test_kunci_sesudah_dipakai_semua_salinan(klien, kepala_admin, sesi, db, siap, kanda):
    await db.product_templates.insert_one({"id": "ptpl_k6_kunci", "name": "Induk Kunci K6", "status": "active",
                                           "sku_prefix": f"KF-KU{YY}000001-L-KFB", "supplier_id": siap["kanda_cs"]})
    for sid in (siap["kanda_st"], siap["kanda_cs"]):
        r = await klien.patch(f"/api/suppliers/{sid}", headers=kepala_admin, json={"data": {"kode_singkat": "KFC"}})
        assert r.status_code == 409 and _galat(r) == "KODE_SUDAH_DIPAKAI", (sid, r.text)
    assert await _kode(db, siap["kanda_st"], siap["kanda_cs"]) == ["KFB", "KFB"]
    for sid, pt in ((siap["kanda_st"], KSC), (siap["kanda_cs"], siap["cst"])):
        r = await klien.get(f"/api/suppliers/{sid}", headers=await sesi("admin@kainnusantara.id", entitas=pt))
        assert r.status_code == 200 and r.json()["kode_singkat_kunci"]["terkunci"] is True, (sid, r.text)


async def test_sinkron_salinan_baru_mewarisi_kode(db, siap, kanda):
    from services import group_partner_service as grp
    await db.suppliers.update_one({"id": siap["kanda_cs"]}, {"$set": {"kode_singkat": ""}})   # salinan kosong → diisi
    await db.business_entities.insert_one({"id": "ent_k6baru", "legal_name": "PT Uji K6 Baru", "short_name": "K6 Baru",
                                           "doc_prefix": "K6B", "status": "active", "created_at": now_iso()})
    try:
        await grp.sync_group_entity_suppliers(actor_name="uji K6")
        assert await _kode(db, _sg("ent_k6baru", KANDA), siap["kanda_cs"], siap["kanda_st"]) == ["KFB"] * 3
        assert await _kode(db, _sg(KSC, "ent_k6baru")) == [""], "PT baru belum punya kode"
        # salinan baru ikut terkunci (kode sudah dipakai kode artikel)
        assert (await kps.info_kunci("pemasok", _sg("ent_k6baru", KANDA)))["terkunci"] is True
    finally:
        await db.business_entities.delete_one({"id": "ent_k6baru"})
        await db.suppliers.delete_many({"$or": [{"entity_id": "ent_k6baru"}, {"group_entity_id": "ent_k6baru"}]})


# ─── R-9 dengan identitas ─────────────────────────────────────────────────────────────────────────────────────────────

async def test_pemasok_beda_bandingkan_identitas(db, siap, kanda):
    await db.product_templates.insert_one({"id": "ptpl_k6_beda", "name": "Induk Beda K6", "status": "active",
                                           "sku_prefix": f"KF-KU{YY}000002-L-KFB", "supplier_id": siap["kanda_cs"],
                                           "supplier": "Kanda Fabric"})
    await db.products.insert_one({"id": "prod_k6_beda", "sku": f"KF-KU{YY}000002-L-KFB-001", "name": "Beda K6",
                                  "template_id": "ptpl_k6_beda", "status": "active"})
    baris = [{"product_id": "prod_k6_beda"}]
    assert await kps.peringatan_pemasok_beda(siap["kanda_st"], baris) == [], "salinan identitas sama → tanpa peringatan"
    assert await kps.peringatan_pemasok_beda(siap["kanda_cs"], baris) == []
    out = await kps.peringatan_pemasok_beda(SUP_ABC, baris)
    assert [(w["kode"], w["pemasok_artikel"], w["pemasok_artikel_id"]) for w in out] == \
        [("PEMASOK_BEDA", "Kanda Fabric", siap["kanda_cs"])]
    out = await kps.peringatan_pemasok_beda(siap["ksc_kf"], baris)   # salinan grup PT LAIN → identitas lain
    assert [w["kode"] for w in out] == ["PEMASOK_BEDA"]


# ─── alat ganti kode: kode bersama & arsip ────────────────────────────────────────────────────────────────────────────

async def _induk_lama(db, kategori, *, tahun="2025", supplier="Internal", supplier_id="", entity_ids=(KANDA,),
                      status="active"):
    tid = f"ptpl_k6_{uuid.uuid4().hex[:8]}"
    doc = {"id": tid, "name": f"Kain {kategori} {tid[-4:]}", "category": kategori, "fabric_type": "woven",
           "stage": "finished", "motif": "Polos", "base_unit": "meter", "base_price": 20000, "status": status,
           "sku_prefix": f"KNK6{uuid.uuid4().hex[:5].upper()}", "supplier": supplier, "origin": "lokal",
           "axes": catalog_rules.normalize_axes([{"key": "color", "label": "Warna", "options": [
               {"code": w, "label": n, "value": f"K{w}"} for w, n in (("NVY", "Navy"), ("MRH", "Merah"), ("HJU", "Hijau"))]}]),
           "entity_ids": list(entity_ids), "created_at": f"{tahun}-03-01T02:00:00+00:00", "updated_at": now_iso()}
    if supplier_id:
        doc["supplier_id"] = supplier_id
    await db.product_templates.insert_one(dict(doc))
    return doc


async def _varian(db, tpl, warna, *, status="active", menit=0):
    p = {"id": f"prod_k6_{uuid.uuid4().hex[:10]}", "sku": f"{tpl['sku_prefix']}-{warna}", "name": f"{tpl['name']} {warna}",
         "category": tpl["category"], "template_id": tpl["id"], "variant_options": {"color": warna}, "variant_attrs": {},
         "catalog_version": 2, "status": status, "base_unit": "meter", "stage": "finished", "supplier": tpl["supplier"],
         "price": 20000, "lifecycle": "produksi", "entity_ids": tpl["entity_ids"],
         "created_at": f"{tpl['created_at'][:10]}T03:{menit:02d}:00+00:00", "updated_at": now_iso()}
    catalog_rules.combination(tpl, p)
    await db.products.insert_one(dict(p))
    return p


def _baris(r, id_):
    return next((b for b in r["baris"] if b["id"] == id_), None)


async def test_rencana_kode_bersama_satu_pemasok(db, siap, kanda):
    """Kolom pemasok = kode bersama `KFB` (atau nama "Kanda Fabric") → SATU pemasok, tanpa "cocok ke 2 pemasok"; wakil =
    salinan di buku PT pendaftar bila ada (ST), selain itu id terkecil (KF tidak punya baris pemasok untuk dirinya)."""
    kf = await _induk_lama(db, "K6 Rencana")
    await _varian(db, kf, "NVY")
    st = await _induk_lama(db, "K6 Rencana", entity_ids=(KSC,))
    await _varian(db, st, "NVY")
    nama = await _induk_lama(db, "K6 Rencana", supplier="Kanda Fabric", tahun="2024")
    await _varian(db, nama, "NVY")
    isian = {"induk": {kf["id"]: {"pt": "KF", "asal": "L", "pemasok": "KFB"},
                       st["id"]: {"pt": "ST", "asal": "L", "pemasok": "kfb"}, nama["id"]: {}}, "varian": {}}
    r = await kms.susun_rencana(isian=isian, induk_ids={kf["id"], st["id"], nama["id"]})
    terkecil = min(siap["kanda_st"], siap["kanda_cs"])
    for tpl, pt, pemasok_id, art in ((kf, "KF", terkecil, "KF-RC25000001-L-KFB"),
                                     (st, "ST", siap["kanda_st"], "ST-RC25000001-L-KFB"),
                                     (nama, "KF", terkecil, "KF-RC24000001-L-KFB")):
        b = _baris(r, tpl["id"])
        assert (b["masalah"], b["pt"], b["pemasok"], b["pemasok_id"], b["pemasok_nama"], b["kode_usulan"]) == \
            ("", pt, "KFB", pemasok_id, "Kanda Fabric", art), b


async def test_rencana_terapkan_lewati_arsip_dan_nonaktif(db, siap, tmp_path):
    arsip = await _induk_lama(db, "K6 Arsip", supplier_id=SUP_ABC, status="archived", tahun="2023")
    pa = await _varian(db, arsip, "NVY")
    mati = await _induk_lama(db, "K6 Arsip", supplier_id=SUP_ABC, tahun="2023")
    pm = await _varian(db, mati, "NVY", status="inactive")
    hidup = await _induk_lama(db, "K6 Arsip", supplier_id=SUP_ABC, tahun="2023")
    ph = await _varian(db, hidup, "NVY", menit=1)
    pn = await _varian(db, hidup, "MRH", status="inactive", menit=2)
    hapus = await _varian(db, hidup, "HJU", menit=3)
    await db.products.update_one({"id": hapus["id"]}, {"$set": {"deleted_at": now_iso()}})
    r = await kms.susun_rencana()
    ids = {b["id"] for b in r["baris"]}
    assert not ids & {arsip["id"], pa["id"], mati["id"], pm["id"], pn["id"], hapus["id"]}, ids
    assert {hidup["id"], ph["id"]} <= ids
    lewat = {(x["jenis"], x["id"]) for x in r["nonaktif"]}
    assert {("induk", arsip["id"]), ("induk", mati["id"]), ("varian", pn["id"]), ("varian", hapus["id"])} <= lewat
    assert r["ringkasan"]["nonaktif_dilewati"] >= 2 and r["ringkasan"]["varian_nonaktif_dilewati"] >= 4, r["ringkasan"]
    assert _baris(r, ph["id"])["kode_usulan"] == "KF-AR23000001-L-ABC-001"

    f = tmp_path / "rencana_arsip.json"
    f.write_text(json.dumps({"baris": [{"jenis": "induk", "id": t["id"]} for t in (arsip, mati, hidup)]}), encoding="utf-8")
    h = await kms.terapkan(f, backup_ok=True)
    assert [x["induk_id"] for x in h["diterapkan"]] == [hidup["id"]], h
    assert {x["id"] for x in h["nonaktif_dilewati"]} == {arsip["id"], mati["id"]}, h
    assert (h["ringkasan"]["nonaktif_dilewati"], h["ringkasan"]["varian_nonaktif_dilewati"]) == (2, 4), h["ringkasan"]
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": [pa["id"], pm["id"], ph["id"], pn["id"],
                                                                         hapus["id"]]}}, {"_id": 0})}
    assert produk[ph["id"]]["sku"] == "KF-AR23000001-L-ABC-001"
    for p in (pa, pm, pn, hapus):
        assert produk[p["id"]]["sku"] == p["sku"] and not produk[p["id"]].get("kode_lama"), p["id"]
    assert (await db.product_templates.find_one({"id": arsip["id"]}))["sku_prefix"] == arsip["sku_prefix"]
    assert (await db.product_templates.find_one({"id": mati["id"]}))["sku_prefix"] == mati["sku_prefix"]


# ─── migrasi start ────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_migrasi_start_idempoten(db, siap):
    import bootstrap
    await db.suppliers.update_one({"id": siap["ksc_kf"]}, {"$set": {"kode_singkat": "MGK"}})   # salinan lain KSC kosong
    await db.suppliers.insert_many([
        {"id": "sup_k6_m1", "code": "SUP-K6011", "name": "Pemasok Migrasi K6", "kode_singkat": "MGA", "status": "active"},
        {"id": "sup_k6_h1", "code": "SUP-K6012", "name": "Hantu Satu", "partner_kind": "entity",
         "group_entity_id": "ent_k6_hantu", "kode_singkat": "MH1", "entity_id": KSC},
        {"id": "sup_k6_h2", "code": "SUP-K6013", "name": "Hantu Dua", "partner_kind": "entity",
         "group_entity_id": "ent_k6_hantu", "kode_singkat": "MH2", "entity_id": KANDA},
    ])
    await db.klaim_kode_pemasok.insert_many([
        {"_id": "MGZ", "kode": "MGZ", "identitas": "sup_k6_tiada", "created_at": "2026-01-01T00:00:00+00:00"},
        {"_id": "MGF", "kode": "MGF", "identitas": "sup_k6_tiada", "created_at": now_iso()},   # baru: bisa sedang ditulis
    ])
    await db.suppliers.create_index([("kode_singkat", 1), ("id", 1)], name=kps.INDEKS_KODE_LAMA)   # indeks lama tiruan
    await db.migrations.delete_one({"id": kps.MIGRASI_GRUP_ID})
    await bootstrap.migrate_kode_singkat_pemasok_grup_2026_12_22()

    assert await _kode(db, siap["ksc_kf"], siap["ksc_cs"]) == ["MGK", "MGK"]
    assert await _kode(db, "sup_k6_h1", "sup_k6_h2") == ["MH1", "MH2"], "identitas berkode beda-beda tidak disamakan"
    klaim = {c["_id"]: c["identitas"] async for c in db.klaim_kode_pemasok.find({})}
    assert klaim["MGK"] == f"grp:{KSC}" and klaim["MGA"] == "sup_k6_m1"
    assert klaim["MH1"] == klaim["MH2"] == "grp:ent_k6_hantu"
    assert "MGZ" not in klaim and klaim["MGF"] == "sup_k6_tiada"
    assert kps.INDEKS_KODE_LAMA not in await db.suppliers.index_information()
    mig = await db.migrations.find_one({"id": kps.MIGRASI_GRUP_ID}, {"_id": 0})
    assert siap["ksc_cs"] in mig["diisi"] and "MGZ" in mig["klaim_basi"] and mig["indeks_dibuang"] is True
    assert any(x.get("identitas") == "grp:ent_k6_hantu" for x in mig["ragu"]), mig["ragu"]

    async def keadaan():
        sups = sorted([json.dumps(s, sort_keys=True, default=str) async for s in db.suppliers.find({}, {"_id": 0})])
        kl = sorted([json.dumps(c, sort_keys=True, default=str) async for c in db.klaim_kode_pemasok.find({})])
        return sups, kl
    sebelum = await keadaan()
    hasil = await kps.migrasi_kode_pemasok_grup()
    assert (hasil["diisi"], hasil["klaim_dibuat"], hasil["klaim_basi"], hasil["indeks_dibuang"]) == ([], [], [], False)
    assert await keadaan() == sebelum
    await bootstrap.migrate_kode_singkat_pemasok_grup_2026_12_22()
    assert await keadaan() == sebelum and await db.migrations.count_documents({"id": kps.MIGRASI_GRUP_ID}) == 1


# ─── tambahan pemilik: induk buatan sendiri lintas cakupan PT, transfer antar-PT ──────────────────────────────────────

async def _buat_induk(klien, hdr, kategori, supplier_id, *, warna=("Merah",)):
    body = {"name": f"Kain {kategori}", "category": kategori, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": KANDA,
            "asal": "lokal", "supplier_id": supplier_id,
            "axes": [{"key": "color", "label": "Warna", "options": [{"label": w} for w in warna]}]}
    r = await klien.post("/api/product-templates", headers=hdr, json=body)
    assert r.status_code == 200, r.text
    tpl = r.json()
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=hdr, json={})
    assert r.status_code == 200, r.text
    return tpl


async def test_induk_buatan_sendiri_tampil_lintas_pt(klien, kepala_admin, akun, sesi, db, siap, kanda):
    """Induk KF buatan sendiri menunjuk salinan "Kanda Fabric" di buku ST (KF tidak punya baris pemasok untuk dirinya):
    admin melihat pemasok & kode bersama di sesi PT KF maupun ST; sales tidak (kode tersamar)."""
    tpl = await _buat_induk(klien, kepala_admin, "K6 Tampil", siap["kanda_st"])
    assert tpl["sku_prefix"] == f"KF-TP{YY}000001-L-KFB", tpl
    varian = await db.products.find_one({"template_id": tpl["id"]}, {"_id": 0, "id": 1, "sku": 1})
    assert varian["sku"] == f"KF-TP{YY}000001-L-KFB-001"
    for pt in (KANDA, KSC):
        h = await sesi("admin@kainnusantara.id", entitas=pt)
        r = await klien.get(f"/api/product-templates/{tpl['id']}", headers=h)
        assert r.status_code == 200, r.text
        j = r.json()
        assert (j["supplier"], j["supplier_id"], j["sku_prefix"]) == ("Kanda Fabric", siap["kanda_st"],
                                                                     f"KF-TP{YY}000001-L-KFB"), (pt, j)
        r = await klien.get(f"/api/products/{varian['id']}", headers=h)
        assert r.status_code == 200 and r.json()["supplier"] == "Kanda Fabric", (pt, r.text)
        # penyaring induk per pemasok: salinan Kanda di buku CS juga menemukan induk ini (identitas sama)
        r = await klien.get("/api/product-templates", headers=h, params={"supplier_id": siap["kanda_cs"]})
        assert r.status_code == 200 and tpl["id"] in {t["id"] for t in r.json()}, (pt, r.text)
    sales = await akun("sales", entitas=(KANDA, KSC))
    for pt in (KANDA, KSC):
        h = await sesi(sales, entitas=pt)
        r = await klien.get(f"/api/product-templates/{tpl['id']}", headers=h)
        assert r.status_code == 200, r.text
        assert not {"supplier", "supplier_id"} & _kunci(r.json()), r.json()
        assert r.json()["sku_prefix"] == f"KF-TP{YY}000001-•-•••" and "Kanda Fabric" not in r.text and "KFB" not in r.text
        r = await klien.get(f"/api/products/{varian['id']}", headers=h)
        assert r.status_code == 200 and not {"supplier", "supplier_id"} & _kunci(r.json()), r.text
        assert r.json()["sku"] == f"KF-TP{YY}000001-•-•••-001-••"


async def test_transaksi_antar_pt_kode_baru_dan_diganti(klien, kepala_admin, akun, sesi, db, siap, kanda, tmp_path):
    """Produk berkode baru (dibuat lewat induk) dan produk yang DIGANTI kodenya (alat ganti kode; kontrak internal dibuat
    sebelum diganti) → transaksi antar-PT KSC→Kanda dibuat, dikonfirmasi, dikirim lewat tugas gudang, diterima: baris kedua
    sisi memotret kode yang sama (kode sekarang), harga kontrak internal ditemukan per `product_id`, tanpa PEMASOK_BEDA."""
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "antar_entitas.ppn_mode", "value": "tanpa_ppn", "scope_type": "entity", "scope_id": KSC,
        "reason": "uji KODE6 antar-PT"}]})
    assert r.status_code == 200, r.text
    baru = await _buat_induk(klien, kepala_admin, "K6 Interco", siap["kanda_st"])
    pa = await db.products.find_one({"template_id": baru["id"]}, {"_id": 0})
    lama = await _induk_lama(db, "K6 Ganti", supplier_id=siap["kanda_cs"], supplier="Kanda Fabric", entity_ids=(KSC,))
    pb = await _varian(db, lama, "NVY")
    for i, p in enumerate((pa, pb)):
        await db.supplier_contracts.insert_one({
            "id": f"ctr_k6_{i}", "contract_number": f"KTR-K6-{i}", "entity_id": KSC, "partner_kind": "entity",
            "partner_id": KANDA, "product_id": p["id"], "product_sku": p["sku"], "status": "active",
            "tariff_rate": HARGA, "valid_from": "2026-01-01", "created_at": now_iso()})
    f = tmp_path / "rencana_ganti.json"
    f.write_text(json.dumps({"baris": [{"jenis": "induk", "id": lama["id"], "pt": "ST", "asal": "L", "pemasok": "KFB"}]}),
                 encoding="utf-8")
    h = await kms.terapkan(f, backup_ok=True)
    assert [x["induk_id"] for x in h["diterapkan"]] == [lama["id"]], h
    pb = await db.products.find_one({"id": pb["id"]}, {"_id": 0})
    assert pb["sku"] == "ST-GT25000001-L-KFB-001" and lama["sku_prefix"] + "-NVY" in pb["kode_lama"], pb

    await db.warehouses.insert_one({"id": WH, "code": "WH-K6", "name": "Gudang Bersama K6", "is_active": True,
                                    "status": "active", "created_at": now_iso()})
    rolls = []
    for p in (pa, pb):
        rid = f"roll_k6_{uuid.uuid4().hex[:8]}"
        await db.inventory_rolls.insert_one({
            "id": rid, "roll_no": f"R-{rid[-6:]}", "product_id": p["id"], "warehouse_id": WH, "owner_entity_id": KSC,
            "status": "available", "reserved_ref": None, "length_initial": 10.0, "length_remaining": 10.0,
            "unit": "meter", "unit_cost": 18_000, "base_unit_cost": 18_000, "lot": "LOT-K6", "active_movement": None,
            "created_at": now_iso()})
        rolls.append(rid)
    mgr = await sesi(await akun("manager", entitas=(KSC, KANDA)))
    gdg = await sesi(await akun("warehouse_admin", entitas=(KSC, KANDA)))
    teks = []
    r = await klien.post("/api/interco/transactions", headers=mgr, json={
        "seller_entity_id": KSC, "buyer_entity_id": KANDA,
        "items": [{"product_id": pa["id"], "quantity": 10}, {"product_id": pb["id"], "quantity": 10}]})
    assert r.status_code == 200, r.text
    teks.append(r.text)
    pair = r.json()
    pid, sid = pair["pair_id"], pair["seller"]["id"]
    await db.interco_transactions.update_many({"pair_id": pid}, {"$set": {"items.0.preferred_roll_ids": [rolls[0]],
                                                                          "items.1.preferred_roll_ids": [rolls[1]]}})
    r = await klien.post(f"/api/interco/transactions/{sid}/confirm", headers=mgr, json={"note": ""})
    assert r.status_code == 200 and not r.json().get("warning"), r.text
    teks.append(r.text)
    r = await klien.post(f"/api/interco/transactions/{sid}/warehouse-task", headers=mgr, json={"note": ""})
    assert r.status_code == 200, r.text
    teks.append(r.text)
    r = await klien.post(f"/api/transfers/{r.json()['id']}/approve", headers=gdg, json={"approved_by": "Admin Gudang"})
    assert r.status_code == 200, r.text
    teks.append(r.text)
    docs = {d["role"]: d async for d in db.interco_transactions.find({"pair_id": pid}, {"_id": 0})}
    assert set(docs) == {"seller", "buyer"}
    for d in docs.values():
        assert d["status"] == "received", (d["role"], d["status"])
        assert [(it["product_id"], it["sku"], it["unit_price"], it["contract_id"]) for it in d["items"]] == \
            [(pa["id"], pa["sku"], HARGA, "ctr_k6_0"), (pb["id"], "ST-GT25000001-L-KFB-001", HARGA, "ctr_k6_1")], d["items"]
    for rid in rolls:
        assert (await db.inventory_rolls.find_one({"id": rid}))["owner_entity_id"] == KANDA
    assert not any("PEMASOK_BEDA" in t or "PEMASOK_MAKLOON_BEDA" in t for t in teks)
