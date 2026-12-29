"""KODE Task 4 — alat ganti kode produk lama (rencana → tinjau → terapkan) di tempat (spec
`docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.6; R-3, R-4, R-5, R-6, R-7, R-13, R-14).

* Rencana HANYA membaca (tanpa nomor dipesan), Excel ber-Petunjuk, kolom masalah (Internal, bentrok pelanggan/lot, …).
* Terapkan: product_id tetap (roll & saldo tertaut), salinan SKU diperbarui, kode lama bisa dicari, label roll masuk daftar
  Cetak & Verifikasi, idempoten & bisa dilanjutkan sesudah berhenti di tengah, baris bermasalah dilewati, wajib --backup-ok.
* Bawaan: kode lama tidak bisa lahir lagi sebagai SKU produk lain; GANTI_KODE lama ditolak untuk produk biasa.

Data uji ditanam langsung meniru impor master KN (induk `KN…` bersumbu asal/warna/grade/pelanggan/lot). Ruang nomor artikel
dipisah per uji lewat kategori uji ber-`kode2` berbeda + tahun induk dibuat.
"""
import hashlib
import json
import uuid

import openpyxl
import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis
from services import catalog_rules
from services import kode_migrasi_service as kms
from services import kode_produk_service as kps

KANDA, KSC = "ent_kanda", "ent_ksc"
SUP_ABC, SUP_NOK, SUP_KDF = "sup_k4_abc", "sup_k4_nok", "sup_k4_kdf"
WH = "wh_k4"
NAMA_WARNA = {"NVY": "Navy", "MRH": "Merah", "HJU": "Hijau"}
#: nama kategori → kode2 (satu ruang nomor per uji); "" = kategori tanpa kode
KATEGORI = {"K4 Rencana": "QR", "K4 Masalah": "QM", "K4 Terapkan": "QT", "K4 Salinan": "QS", "K4 Cari": "QC",
            "K4 Label": "QL", "K4 Dua Kali": "QD", "K4 Tengah": "QH", "K4 Lewati": "QW", "K4 Excel": "QX",
            "K4 Tolak": "QK", "K4 Backup": "QB", "K4 Lanjut": "QJ", "K4 Batal": "QV", "K4 Ganda": "QG",
            "K4 Indeks": "QI", "K4 Harga": "QP", "K4 Izin": "QZ", "K4 Halang": "QU", "K4 Tanpa Kode": ""}
#: koleksi yang isinya dibandingkan utuh (rencana tidak boleh menulis); koleksi lain dibandingkan jumlahnya
DOMAIN = ("products", "product_templates", "number_sequences", "inventory_rolls", "inventory_lots", "rfid_tags",
          "entity_prices", "customer_prices", "supplier_items", "supplier_price_lists", "special_orders", "md_specs",
          "audit_logs", "roll_label_prints", "suppliers", "product_categories", "business_entities", "inventory_balances",
          "rfid_print_jobs", "md_samples", "supplier_contracts", "mfg_boms", "incentive_rates")


@pytest.fixture(autouse=True, scope="module")
def _indeks_cetak_per_modul():
    """`rfid_print_service._IDX_DONE` = penanda proses (uji ini membuat job cetak): dilepas di awal & akhir modul supaya modul
    lain yang memeriksa indeks cetak membuat indeksnya sendiri (pola `test_RFID_AB_cetak`)."""
    from services import rfid_print_service as rps
    rps._IDX_DONE = False
    yield
    rps._IDX_DONE = False


@pytest.fixture(scope="module")
async def master(db):
    for i, (nama, kode) in enumerate(KATEGORI.items()):
        await db.product_categories.insert_one({"id": f"cat_k4_{i}", "code": nama.upper(), "name": nama, "kode2": kode,
                                                "base_unit": "meter", "status": "active", "sort_order": 95 + i})
    await db.suppliers.insert_many([
        {"id": SUP_ABC, "code": "SUP-K4001", "name": "Pemasok ABC K4", "kode_singkat": "ABC", "status": "active"},
        {"id": SUP_NOK, "code": "SUP-K4002", "name": "Pemasok Tanpa Kode K4", "status": "active"},
        {"id": SUP_KDF, "code": "SUP-K4003", "name": "Kanda Fabric K4", "kode_singkat": "KDF", "status": "active"},
    ])
    if not await db.business_entities.find_one({"kode_produk": "ST"}, {"_id": 1}):
        await db.business_entities.update_one({"id": KSC}, {"$set": {"kode_produk": "ST"}})
    await db.warehouses.insert_one({"id": WH, "code": "WK4", "name": "Gudang Uji K4", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "entity_id": KSC, "active": True,
                                    "is_active": True, "zones": [], "created_at": now_iso()})
    pt = {e["id"]: e.get("kode_produk") async for e in db.business_entities.find({}, {"_id": 0})}
    assert pt[KANDA] == "KF" and pt[KSC], pt
    return pt


def _axes(warna=("NVY", "MRH"), grade=("A", "B"), cust=("XX",), lot=("XX",), asal=("L",), lain=None):
    nama_asal, nilai_asal = {"L": "Lokal", "I": "Impor", "X": "Belum diketahui"}, {"L": "lokal", "I": "impor", "X": ""}
    ax = [{"key": "origin", "label": "Asal", "options": [{"code": a, "label": nama_asal[a], "value": nilai_asal[a]}
                                                         for a in asal]},
          {"key": "color", "label": "Warna", "options": [{"code": w, "label": NAMA_WARNA.get(w, w), "value": f"K{w}"}
                                                         for w in warna]},
          {"key": "grade", "label": "Grade", "options": [{"code": f"X{g}", "label": g, "value": g} for g in grade]},
          {"key": "customer", "label": "Kode Customer",
           "options": [{"code": c, "label": "Tidak ada" if c == "XX" else c, "value": "" if c == "XX" else c} for c in cust]},
          {"key": "lot", "label": "Lot",
           "options": [{"code": x, "label": "Tidak ada" if x == "XX" else f"LOT {x}", "value": "" if x == "XX" else x}
                       for x in lot]}]
    if lain:
        ax.append(lain)
    return catalog_rules.normalize_axes(ax)


async def _induk_lama(db, kategori, *, tahun="2025", supplier="Internal", supplier_id="", origin="lokal",
                      entity_ids=(KANDA,), axes=None):
    tid = f"ptpl_k4_{uuid.uuid4().hex[:8]}"
    doc = {"id": tid, "name": f"Kain {kategori} {tid[-4:]}", "category": kategori, "fabric_type": "woven",
           "stage": "finished", "motif": "Polos", "base_unit": "meter", "base_price": 20000, "harga_pokok": 0,
           "gramasi": 120, "lebar": 1.5, "line_code": "", "exclusivity": "umum", "owner_sales_ids": [],
           "status": "active", "sku_prefix": f"KNK4{uuid.uuid4().hex[:5].upper()}", "supplier": supplier,
           "origin": origin, "axes": axes or _axes(), "entity_ids": list(entity_ids),
           "created_at": f"{tahun}-03-01T02:00:00+00:00", "updated_at": now_iso(), "import_batch": "UJI_K4"}
    if supplier_id:
        doc["supplier_id"] = supplier_id
    await db.product_templates.insert_one(dict(doc))
    return doc


async def _varian(db, tpl, warna, grade="A", *, asal="L", cust="XX", lot="XX", menit=0, lain=None):
    opsi = {"origin": asal, "color": warna, "grade": f"X{grade}", "customer": cust, "lot": lot, **(lain or {})}
    sku = "-".join([tpl["sku_prefix"], asal, warna, f"X{grade}", cust, lot] + list((lain or {}).values()))
    p = {"id": f"prod_k4_{uuid.uuid4().hex[:10]}", "sku": sku, "name": f"{tpl['name']} {warna} {grade}",
         "category": tpl["category"], "template_id": tpl["id"], "template_name": tpl["name"], "variant_options": opsi,
         "variant_attrs": {}, "catalog_version": 2, "status": "active", "base_unit": "meter", "stage": "finished",
         "fabric_type": "woven", "motif": "Polos", "gramasi": 120, "lebar": 1.5, "supplier": tpl.get("supplier"),
         "price": 20000, "lifecycle": "produksi", "entity_ids": tpl.get("entity_ids", []),
         "customer_code": "" if cust == "XX" else cust, "lot_code": "" if lot == "XX" else lot,
         "created_at": f"{tpl['created_at'][:10]}T03:{menit:02d}:00+00:00", "updated_at": now_iso()}
    catalog_rules.combination(tpl, p)
    await db.products.insert_one(dict(p))
    return p


async def _berkas(tmp_path, *tpls, nama="rencana.json"):
    """Berkas rencana (JSON) yang hanya memuat artikel uji ini (baris induk lain = dihapus pemilik = ditunda)."""
    r = await kms.susun_rencana()
    ids = {t["id"] for t in tpls}
    baris = [b for b in r["baris"] if b["induk_id"] in ids]
    f = tmp_path / nama
    f.write_text(json.dumps({"baris": baris}, ensure_ascii=False), encoding="utf-8")
    return f, baris


def _baris_dari(baris, id_):
    return next(b for b in baris if b["id"] == id_)


async def _potret(db):
    out = {}
    for nama in sorted(await db.list_collection_names()):
        if nama in DOMAIN:
            docs = sorted([json.dumps(d, sort_keys=True, default=str) async for d in db[nama].find({})])
            out[nama] = hashlib.sha256("\n".join(docs).encode()).hexdigest()
        else:
            out[nama] = await db[nama].count_documents({})
    return out


async def _produk(db, pid):
    return await db.products.find_one({"id": pid}, {"_id": 0})


def _skrip(nama):
    """Muat `backend/scripts/<nama>.py` dari pohon ini (bukan paket `scripts` lain yang mungkin sudah termuat)."""
    import importlib.util
    from pathlib import Path
    path = Path(kms.__file__).resolve().parents[1] / "scripts" / f"{nama}.py"
    spec = importlib.util.spec_from_file_location(f"_uji_k4_{nama}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ─── rencana ──────────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_rencana_tidak_menulis(db, master, tmp_path):
    tpl = await _induk_lama(db, "K4 Rencana", supplier_id=SUP_ABC, supplier="Pemasok ABC K4")
    a = await _varian(db, tpl, "NVY", menit=1)
    b = await _varian(db, tpl, "NVY", "B", menit=2)
    c = await _varian(db, tpl, "MRH", menit=3)
    bad = await _induk_lama(db, "K4 Rencana")
    await _varian(db, bad, "NVY")
    sebelum = await _potret(db)
    hasil = await kms.tulis_rencana(tmp_path / "keluar")
    assert await _potret(db) == sebelum, "rencana menulis ke database"
    assert not await db.number_sequences.find_one({"doc_type": "ARTIKEL:QR25"})
    doc = json.loads((tmp_path / "keluar" / "rencana.json").read_text(encoding="utf-8"))
    assert doc["kolom"] == list(kms.KOLOM) and doc["database"] == db.name and hasil["ringkasan"] == doc["ringkasan"]
    baris = doc["baris"]
    induk = _baris_dari(baris, tpl["id"])
    art = "KF-QR25000001-L-ABC"
    assert (induk["jenis"], induk["kode_lama"], induk["kode_usulan"], induk["pt"], induk["asal"], induk["pemasok"],
            induk["pemasok_id"], induk["tahun"], induk["kode_kategori"], induk["masalah"]) == \
        ("induk", tpl["sku_prefix"], art, "KF", "L", "ABC", SUP_ABC, "25", "QR", ""), induk
    assert [(_baris_dari(baris, p["id"])["kode_lama"], _baris_dari(baris, p["id"])["kode_usulan"],
             _baris_dari(baris, p["id"])["nomor_warna"]) for p in (a, b, c)] == \
        [(a["sku"], f"{art}-001-A", "001"), (b["sku"], f"{art}-001-B", "001"), (c["sku"], f"{art}-002-A", "002")]
    rb = _baris_dari(baris, bad["id"])   # bermasalah: bentuk kode tetap terlihat, nomor sesudah artikel tanpa masalah
    assert "PEMASOK_BELUM" in rb["masalah"] and rb["kode_usulan"] == "KF-QR25000002-L-???", rb
    assert "belum lengkap" in rb["keterangan"], rb
    # Excel: Arial, kepala dibekukan, saringan, lebar kolom, kolom edit kuning, lembar Petunjuk
    wb = openpyxl.load_workbook(tmp_path / "keluar" / "rencana.xlsx")
    assert wb.sheetnames == ["Rencana", "Petunjuk"]
    ws = wb["Rencana"]
    assert [c.value for c in ws[1]] == list(kms.KOLOM)
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref and ws.auto_filter.ref.startswith("A1:")
    assert ws["A1"].font.name == "Arial" and ws["A1"].font.bold and ws["D2"].font.name == "Arial"
    assert ws.column_dimensions["D"].width == kms.LEBAR_KOLOM["nama"]
    for kol in kms.EDIT:
        assert ws.cell(row=1, column=kms.KOLOM.index(kol) + 1).fill.fgColor.rgb.endswith("FFF4C2"), kol
    teks = " ".join(str(c.value or "") for r in wb["Petunjuk"].iter_rows() for c in r)
    for kode in kms.MASALAH:
        assert kode in teks, kode
    assert "USULAN" in teks and "pemasok" in teks and "Internal" in teks and wb["Petunjuk"]["A1"].font.name == "Arial"


async def test_rencana_masalah_internal_dan_bentrok(db, master):
    await db.business_entities.insert_one({"id": "ent_k4_tanpa", "legal_name": "PT Uji Tanpa Kode K4",
                                           "short_name": "UTK", "status": "active"})
    internal = await _induk_lama(db, "K4 Masalah")
    await _varian(db, internal, "NVY")
    bentrok = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_ABC, axes=_axes(cust=("XX", "C01")))
    b1 = await _varian(db, bentrok, "NVY", menit=1)
    b2 = await _varian(db, bentrok, "NVY", cust="C01", menit=2)
    b3 = await _varian(db, bentrok, "MRH", menit=3)
    lot = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_ABC, axes=_axes(lot=("XX", "L7")))
    await _varian(db, lot, "NVY", menit=1)
    await _varian(db, lot, "NVY", lot="L7", menit=2)
    nok = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_NOK)
    await _varian(db, nok, "NVY")
    kat = await _induk_lama(db, "K4 Tanpa Kode", supplier_id=SUP_ABC)
    await _varian(db, kat, "NVY")
    ragu = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_ABC, entity_ids=(KANDA, KSC))
    await _varian(db, ragu, "NVY")
    tanpa_pt = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_ABC, entity_ids=("ent_k4_tanpa",))
    await _varian(db, tanpa_pt, "NVY")
    asal = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_ABC, origin="", axes=_axes(asal=("X",)))
    await _varian(db, asal, "NVY", asal="X")
    lebar = {"key": "lebar", "label": "Lebar", "options": [{"code": "150", "label": "150 cm", "value": "150"},
                                                           {"code": "160", "label": "160 cm", "value": "160"}]}
    sumbu = await _induk_lama(db, "K4 Masalah", supplier_id=SUP_ABC, axes=_axes(lain=lebar))
    await _varian(db, sumbu, "NVY", lain={"lebar": "150"}, menit=1)
    await _varian(db, sumbu, "MRH", lain={"lebar": "160"}, menit=2)
    bersih = await _induk_lama(db, "k4  masalah", supplier_id=SUP_ABC)   # teks kategori beda ejaan dengan master
    p_bersih = await _varian(db, bersih, "NVY")
    r = await kms.susun_rencana()
    baris = r["baris"]

    def masalah(t):
        return set(filter(None, _baris_dari(baris, t["id"])["masalah"].split(", ")))
    assert masalah(internal) == {"PEMASOK_BELUM"} and "Internal" in _baris_dari(baris, internal["id"])["keterangan"]
    assert masalah(bentrok) == {"BENTROK_CUSTOMER_LOT"}
    assert [_baris_dari(baris, p["id"])["masalah"] for p in (b1, b2, b3)] == \
        ["BENTROK_CUSTOMER_LOT", "BENTROK_CUSTOMER_LOT", ""], "varian ber-warna lain tidak ikut bentrok"
    assert b1["sku"] in _baris_dari(baris, b2["id"])["keterangan"]
    assert "ikut ditunda" in _baris_dari(baris, b3["id"])["keterangan"]
    assert masalah(lot) == {"BENTROK_CUSTOMER_LOT"}
    assert masalah(nok) == {"KODE_PEMASOK_BELUM"}
    assert masalah(kat) == {"KODE_KATEGORI_BELUM"}
    assert masalah(ragu) == {"PT_RAGU"} and _baris_dari(baris, ragu["id"])["pt"] == ""
    assert masalah(tanpa_pt) == {"KODE_PT_BELUM"}
    assert masalah(asal) == {"ASAL_X"} and _baris_dari(baris, asal["id"])["asal"] == ""
    assert masalah(sumbu) == {"SUMBU_LAIN"}
    assert masalah(bersih) == set()
    ib, vb = _baris_dari(baris, bersih["id"]), _baris_dari(baris, p_bersih["id"])   # perubahan selain kode: eksplisit
    assert 'kategori "k4  masalah" → "K4 Masalah"' in ib["perubahan"], ib
    assert 'pemasok "Internal" → "Pemasok ABC K4"' in ib["perubahan"], ib
    assert "jenis atribut dibuang dari induk: origin, customer, lot" in ib["perubahan"], ib
    assert 'kategori "k4  masalah" → "K4 Masalah"' in vb["perubahan"], vb
    assert "pilihan varian dibuang: customer, lot, origin" in vb["perubahan"], vb
    assert r["ringkasan"]["masalah_per_kode"]["BENTROK_CUSTOMER_LOT"] >= 2


# ─── terapkan ─────────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_terapkan_di_tempat_product_id_tetap(db, master, tmp_path, klien, kepala_admin):
    tpl = await _induk_lama(db, "K4 Terapkan", tahun="2024", supplier_id=SUP_ABC, supplier="Pemasok ABC K4",
                            axes=_axes(warna=("NVY", "MRH", "HJU")))
    a = await _varian(db, tpl, "NVY", menit=1)
    b = await _varian(db, tpl, "NVY", "B", menit=2)
    c = await _varian(db, tpl, "MRH", menit=3)
    await db.inventory_rolls.insert_one({"id": "roll_k4_t1", "roll_no": "RL-K4-T1", "product_id": a["id"],
                                         "warehouse_id": WH, "owner_entity_id": KSC, "status": "available",
                                         "length_initial": 30.0, "length_remaining": 30.0, "unit": "meter"})
    await db.inventory_balances.insert_one({"id": "bal_k4_t1", "product_id": a["id"], "warehouse_id": WH,
                                            "owner_entity_id": KSC, "on_hand_qty": 30.0, "on_hand_roll_count": 1})
    await db.sales_orders.insert_one({"id": "so_k4_t", "number": "SO-K4-T", "status": "draft", "entity_id": KSC,
                                      "items": [{"product_id": a["id"], "sku": a["sku"], "quantity": 5}]})
    saldo = await db.inventory_balances.find_one({"id": "bal_k4_t1"}, {"_id": 0})
    f, baris = await _berkas(tmp_path, tpl)
    assert "SO-K4-T" in _baris_dari(baris, a["id"])["dokumen_terbuka"] and _baris_dari(baris, a["id"])["masalah"] == "", \
        "dokumen terbuka hanya info (R-13)"
    assert _baris_dari(baris, a["id"])["jumlah_roll"] == 1
    hasil = await kms.terapkan(f, backup_ok=True, aktor="Uji K4")
    assert not hasil["gagal"] and [x["induk_id"] for x in hasil["diterapkan"]] == [tpl["id"]], hasil
    art = "KF-QT24000001-L-ABC"
    induk = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert (induk["sku_prefix"], induk["pt_pendaftar"], induk["origin"], induk["supplier_id"], induk["supplier"],
            induk["category"], [x["key"] for x in induk["axes"]], induk["nomor_warna_terakhir"], induk["kode_lama"]) == \
        (art, KANDA, "lokal", SUP_ABC, "Pemasok ABC K4", "K4 Terapkan", ["color", "grade"], 2, [tpl["sku_prefix"]])
    for p, kode, nomor in ((a, f"{art}-001-A", 1), (b, f"{art}-001-B", 1), (c, f"{art}-002-A", 2)):
        cur = await _produk(db, p["id"])
        assert (cur["sku"], cur["nomor_warna"], cur["kode_lama"], cur["supplier_id"], cur["origin"]) == \
            (kode, nomor, [p["sku"]], SUP_ABC, "lokal"), cur
        assert set(cur["variant_options"]) == {"color", "grade"} and cur["template_id"] == tpl["id"], cur
    roll = await db.inventory_rolls.find_one({"id": "roll_k4_t1"}, {"_id": 0})
    assert roll["product_id"] == a["id"]
    assert await db.inventory_balances.find_one({"id": "bal_k4_t1"}, {"_id": 0}) == saldo
    so = await db.sales_orders.find_one({"id": "so_k4_t"}, {"_id": 0})
    assert so["items"][0]["sku"] == a["sku"], "dokumen historis tidak diubah"
    seq = await db.number_sequences.find_one({"entity_id": KANDA, "doc_type": "ARTIKEL:QT24"}, {"_id": 0})
    assert seq["last_no"] == 1
    assert await db.audit_logs.count_documents({"action": "ganti_kode_produk",
                                                "entity_id": {"$in": [a["id"], b["id"], c["id"], tpl["id"]]}}) == 4
    # induk hasil ganti kode berperilaku seperti induk berkode baru: generate varian melanjutkan nomor warna
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    assert sorted(v["sku"] for v in r.json()["variants"]) == [f"{art}-002-B", f"{art}-003-A", f"{art}-003-B"], r.json()
    r = await klien.get(f"/api/product-templates/{tpl['id']}", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["sku_prefix"] == art, r.text


async def test_salinan_diperbarui(db, master, tmp_path):
    tpl = await _induk_lama(db, "K4 Salinan", tahun="2023", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    lama, pid = a["sku"], a["id"]
    await db.rfid_tags.insert_one({"id": "rtag_k4_s", "epc": "E2K4S", "product_id": pid, "sku": lama, "status": "active"})
    await db.inventory_lots.insert_one({"id": "lot_k4_s", "lot_number": "LOT-K4-S", "product_id": pid, "sku": lama})
    await db.entity_prices.insert_one({"id": "epr_k4_s", "entity_id": KANDA, "product_id": pid, "sku": lama,
                                       "sell_price": 21000, "status": "active"})
    await db.customer_prices.insert_one({"id": "cpr_k4_s", "customer_id": "cust_x", "product_id": pid, "sku": lama,
                                         "price": 20500})
    await db.supplier_items.insert_one({"id": "si_k4_s", "supplier_id": SUP_ABC, "supplier_sku": "ABC-1",
                                        "product_id": pid, "sku": lama, "status": "active"})
    await db.supplier_price_lists.insert_one({"id": "spl_k4_s", "supplier_id": SUP_ABC, "product_id": pid, "sku": lama,
                                              "price": 15000})
    await db.special_orders.insert_one({"id": "sord_k4_s", "number": "SORD-K4", "linked_product_id": pid,
                                        "linked_product_sku": lama, "status": "approved"})
    await db.md_specs.insert_one({"id": "spec_k4_s", "number": "SPEC-K4", "product_id": pid, "product_sku": lama,
                                  "status": "approved", "color_target": {"color_id": "col_k4_s"}})
    await db.md_samples.insert_one({"id": "smp_k4_s", "number": "SMP-K4", "status": "decided",
                                    "decision": {"product_id": pid, "product_sku": lama}})
    await db.color_library.insert_one({"id": "col_k4_s", "code": "K4S", "name": "Navy K4", "status": "active",
                                       "supplier_variants": [{"supplier_id": SUP_ABC, "sample_id": "smp_k4_s",
                                                              "at": now_iso()}]})
    await db.supplier_contracts.insert_one({"id": "sct_k4_s", "contract_number": "KTR-K4", "product_id": pid,
                                            "product_sku": lama, "status": "active"})
    await db.mfg_boms.insert_one({"id": "bom_k4_s", "code": f"{lama}-V1", "output_product_id": pid, "output_sku": lama,
                                  "components": [{"material_product_id": pid, "sku": lama, "qty_per_unit": 1},
                                                 {"material_product_id": "prod_lain", "sku": "LAIN-1", "qty_per_unit": 2}]})
    await db.incentive_rates.insert_many([
        {"id": "irt_k4_v", "entity_id": KANDA, "product_id": pid, "template_id": "", "target_code": lama,
         "rate_key": f"varian:{pid}"},
        {"id": "irt_k4_a", "entity_id": KANDA, "product_id": "", "template_id": tpl["id"], "target_code": tpl["sku_prefix"],
         "rate_key": f"artikel:{tpl['id']}"}])
    await db.product_templates.insert_one({
        "id": "ptpl_k4_print", "name": "Print K4", "sku_prefix": "KNK4PRINT", "category": "K4 Salinan",
        "status": "active", "axes": [], "base_fabric_template_id": tpl["id"], "base_fabric_sku_prefix": tpl["sku_prefix"],
        "base_fabric_alts": [{"template_id": tpl["id"], "name": tpl["name"], "sku_prefix": tpl["sku_prefix"]},
                             {"template_id": "ptpl_lain", "name": "Lain", "sku_prefix": "LAIN"}],
        "created_at": "2023-05-01T00:00:00+00:00"})
    await db.products.insert_one({"id": "prod_k4_print", "sku": "KNK4PRINT-1", "name": "Print K4 1",
                                  "template_id": "ptpl_k4_print", "base_fabric_template_id": tpl["id"],
                                  "base_fabric_sku_prefix": tpl["sku_prefix"], "status": "active"})
    f, _ = await _berkas(tmp_path, tpl)
    hasil = await kms.terapkan(f, backup_ok=True)
    assert not hasil["gagal"], hasil
    art = "KF-QS23000001-L-ABC"
    baru = f"{art}-001-A"
    for coll, field, kunci in kms.SALINAN:
        d = await db[coll].find_one({kunci: pid}, {"_id": 0})
        assert kms._ambil(d, field) == baru, (coll, d)
    cetak = await db.product_templates.find_one({"id": "ptpl_k4_print"}, {"_id": 0})
    assert cetak["base_fabric_sku_prefix"] == art
    assert [x["sku_prefix"] for x in cetak["base_fabric_alts"]] == [art, "LAIN"]
    assert cetak["sku_prefix"] == "KNK4PRINT", "induk lain di luar berkas tidak diganti kodenya"
    assert (await _produk(db, "prod_k4_print"))["base_fabric_sku_prefix"] == art
    salin = hasil["diterapkan"][0]["varian"][0]["salinan"]
    assert all(n == 1 for n in salin.values()), salin
    bom = await db.mfg_boms.find_one({"id": "bom_k4_s"}, {"_id": 0})
    assert [c["sku"] for c in bom["components"]] == [baru, "LAIN-1"] and bom["code"] == f"{lama}-V1", bom
    assert (await db.incentive_rates.find_one({"id": "irt_k4_v"}, {"_id": 0}))["target_code"] == baru
    assert (await db.incentive_rates.find_one({"id": "irt_k4_a"}, {"_id": 0}))["target_code"] == art
    # pustaka warna: versi warna pemasok tetap menemukan produknya (join lewat teks SKU sample pemenang)
    from services import color_service
    versi = [x for x in await color_service.list_supplier_variants() if x.get("sample_id") == "smp_k4_s"]
    assert [[q["id"] for q in x["products"]] for x in versi] == [[pid]], versi


async def test_kode_lama_bisa_dicari(db, master, tmp_path, klien, kepala_admin):
    tpl = await _induk_lama(db, "K4 Cari", tahun="2022", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    f, _ = await _berkas(tmp_path, tpl)
    await kms.terapkan(f, backup_ok=True)
    baru = "KF-QC22000001-L-ABC-001-A"
    cur = await _produk(db, a["id"])
    assert cur["sku"] == baru and cur["kode_lama"] == [a["sku"].upper()]
    assert (await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0}))["kode_lama"] == [tpl["sku_prefix"]]
    for q in (a["sku"], a["sku"].lower(), f"  {a['sku']} "):
        r = await klien.get("/api/products", headers=kepala_admin, params={"q": q})
        assert r.status_code == 200, r.text
        assert [(p["id"], p["sku"], p.get("ditemukan_lewat")) for p in r.json()] == [(a["id"], baru, "kode_lama")], q
    lewat = await kps.produk_lewat_kode(a["sku"].lower())
    assert lewat == {"produk": {"id": a["id"], "sku": baru, "name": a["name"]}, "ditemukan_lewat": "kode_lama"}


async def test_label_ditandai_cetak_ulang(db, master, tmp_path, klien, kepala_admin):
    from services import rfid_print_service as rps
    from services import rfid_service
    tpl = await _induk_lama(db, "K4 Label", tahun="2021", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    epc = rfid_service.generate_epc()
    rolls = [{"id": rid, "roll_no": f"RL-{rid[-8:].upper()}", "product_id": a["id"], "warehouse_id": WH,
              "owner_entity_id": KSC, "status": "available", "length_initial": 25.0, "length_remaining": 25.0,
              "unit": "meter", "lot": "L1", "grade": "A"} for rid in ("roll_k4_lbl1", "roll_k4_lbl2", "roll_k4_lbl3")]
    rolls[0].update(rfid_tag_id="rtag_k4_lbl1", rfid_epc=epc, tracking_mode="rfid")
    rolls[2]["status"] = "delivered"
    await db.inventory_rolls.insert_many([dict(r) for r in rolls])
    await db.rfid_tags.insert_one({"id": "rtag_k4_lbl1", "epc": epc, "status": "active", "roll_id": "roll_k4_lbl1",
                                   "product_id": a["id"], "sku": a["sku"], "owner_entity_id": KSC, "warehouse_id": WH,
                                   "epc_source": "system", "activated_at": now_iso(), "encoded_at": now_iso()})
    await db.roll_label_prints.insert_one({"id": "rlp_k4_1", "roll_id": "roll_k4_lbl1", "qty": 25.0, "at": now_iso(),
                                           "kind": "rfid_tag", "lot_text": "", "grade": ""})
    f, _ = await _berkas(tmp_path, tpl)
    hasil = await kms.terapkan(f, backup_ok=True)
    baru = "KF-QL21000001-L-ABC-001-A"
    assert hasil["diterapkan"][0]["varian"][0]["label_ditandai"] == 1
    r1 = await db.inventory_rolls.find_one({"id": "roll_k4_lbl1"}, {"_id": 0})
    assert (r1["label_cetak_ulang"]["kode_lama"], r1["label_cetak_ulang"]["kode_baru"]) == (a["sku"], baru)
    for rid in ("roll_k4_lbl2", "roll_k4_lbl3"):   # tanpa label / bukan stok fisik
        assert "label_cetak_ulang" not in await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
    hist = await rps.roll_print_history(r1)
    assert hist["label_outdated"] and "kode" in hist["label_outdated_fields"], hist
    # masuk daftar "Cetak & Verifikasi"
    r = await klien.get("/api/rfid/print-candidates", headers=kepala_admin)
    assert r.status_code == 200, r.text
    row = next((x for x in r.json()["rolls"] if x["id"] == "roll_k4_lbl1"), None)
    assert row and (row["print_state"], row["sku"], row["kode_lama"], row["epc"]) == \
        ("kode_berubah", baru, a["sku"], epc), r.json()
    # pratinjau dialog cetak: bisa dibuat (bukan "chip sudah terbukti — dilewati"). KODE Task 8 (R-T8a): label RFID
    # berkode lama = GANTI TAG (EPC baru ditulis ke chip), bukan label teks di stok berchip (chip tak tertulis).
    r = await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin, json={"roll_ids": ["roll_k4_lbl1"]})
    assert r.status_code == 200, r.text
    pv = r.json()
    assert (pv["can_create"], pv["print_count"], pv["retag"], pv["rows"][0]["action"], pv["skipped"]) == \
        (True, 1, 1, "retag", []), pv
    # cetak dari daftar (bersama roll tanpa tag) → job tag RFID untuk roll tanpa tag + job GANTI TAG berkode baru
    # (EPC baru, tag lama pensiun) untuk roll berlabel kode lama
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": ["roll_k4_lbl2", "roll_k4_lbl1"]})
    assert r.status_code == 200, r.text
    rfid = r.json()
    assert rfid["kind"] == "rfid_tag" and [i["roll_id"] for i in rfid["items"]] == ["roll_k4_lbl2"], rfid
    assert rfid["items"][0]["sku"] == baru and rfid["retag_job"]["item_count"] == 1, rfid
    job = await db.rfid_print_jobs.find_one({"id": rfid["retag_job"]["id"]}, {"_id": 0})
    it = job["items"][0]
    assert (job["kind"], job["source"], job["reason_code"], it["roll_id"], it["label"]["sku"]) == \
        ("rfid_tag", "retag", "kode_berubah", "roll_k4_lbl1", baru), job
    assert it["epc"] != epc and it["tag_born"] is True
    tag = await db.rfid_tags.find_one({"id": "rtag_k4_lbl1"}, {"_id": 0})
    assert (tag["status"], tag["sku"]) == ("active", baru)                # G1-B — berlaku sampai label barunya tercetak
    r = await klien.get("/api/rfid/print-candidates", headers=kepala_admin)
    assert "roll_k4_lbl1" not in {x["id"] for x in r.json()["rolls"]}, "roll di antrean tidak ditawarkan lagi"
    # label berkode baru terkonfirmasi tercetak (efek item antrean) → tanda padam; label berkode LAMA tidak memadamkan
    assert await rps.padam_tanda_kode_lama([{**it, "label": {**it["label"], "sku": a["sku"]}}]) == 0
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"items.0.status": "confirmed",
                                                                     "items.0.effects": "pending"}})
    with larik_tapis():   # array_filters (mongomock) — pola uji cetak RFID
        assert (await rps.apply_item_effects(job["id"]))["applied"] == 1
    tag = await db.rfid_tags.find_one({"id": "rtag_k4_lbl1"}, {"_id": 0})
    assert (tag["status"], tag["retire_reason"]) == ("retired", "replaced:kode_berubah")
    r1 = await db.inventory_rolls.find_one({"id": "roll_k4_lbl1"}, {"_id": 0})
    assert "label_cetak_ulang" not in r1 and not (await rps.roll_print_history(r1))["label_outdated"]


async def test_terapkan_dua_kali_aman(db, master, tmp_path):
    tpl = await _induk_lama(db, "K4 Dua Kali", tahun="2020", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY", menit=1)
    b = await _varian(db, tpl, "MRH", "B", menit=2)
    f, _ = await _berkas(tmp_path, tpl)
    satu = await kms.terapkan(f, backup_ok=True)
    assert len(satu["diterapkan"]) == 1
    potret = await _potret(db)
    dua = await kms.terapkan(f, backup_ok=True)
    assert dua["diterapkan"] == [] and dua["gagal"] == [] and dua["dilewati"] == [], dua
    assert await _potret(db) == potret, "jalan kedua tidak mengubah apa pun"
    art = "KF-QD20000001-L-ABC"
    assert [(await _produk(db, p["id"]))["sku"] for p in (a, b)] == [f"{art}-001-A", f"{art}-002-B"]
    assert [(await _produk(db, p["id"]))["kode_lama"] for p in (a, b)] == [[a["sku"]], [b["sku"]]]
    seq = await db.number_sequences.find_one({"entity_id": KANDA, "doc_type": "ARTIKEL:QD20"}, {"_id": 0})
    assert seq["last_no"] == 1


async def test_berhenti_di_tengah_dilanjutkan(db, master, tmp_path, monkeypatch):
    tpl = await _induk_lama(db, "K4 Tengah", tahun="2019", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY", menit=1)
    b = await _varian(db, tpl, "NVY", "B", menit=2)
    c = await _varian(db, tpl, "MRH", menit=3)
    await db.entity_prices.insert_one({"id": "epr_k4_h", "entity_id": KANDA, "product_id": a["id"], "sku": a["sku"]})
    f, _ = await _berkas(tmp_path, tpl)
    asli = kms._perbarui_salinan

    async def mati(pid, baru):
        raise RuntimeError("listrik padam (uji)")
    monkeypatch.setattr(kms, "_perbarui_salinan", mati)
    satu = await kms.terapkan(f, backup_ok=True)
    assert [g["induk_id"] for g in satu["gagal"]] == [tpl["id"]] and "listrik padam" in satu["gagal"][0]["alasan"]
    art = "KF-QH19000001-L-ABC"
    induk = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert induk["sku_prefix"] == art and induk["ganti_kode"]["selesai"] is False and "saga_lock" not in induk
    assert (await _produk(db, a["id"]))["sku"] == f"{art}-001-A" and (await _produk(db, b["id"]))["sku"] == b["sku"]
    # rencana ulang menampilkan artikel yang berhenti di tengah (dilanjutkan, bukan nomor baru)
    r = await kms.susun_rencana()
    ib = _baris_dari(r["baris"], tpl["id"])
    assert (ib["kode_lama"], ib["kode_usulan"], ib["masalah"]) == (tpl["sku_prefix"], art, ""), ib
    assert "melanjutkan" in ib["keterangan"]
    monkeypatch.setattr(kms, "_perbarui_salinan", asli)
    dua = await kms.terapkan(f, backup_ok=True)
    assert not dua["gagal"] and len(dua["diterapkan"]) == 1, dua
    assert [(await _produk(db, p["id"]))["sku"] for p in (a, b, c)] == [f"{art}-001-A", f"{art}-001-B", f"{art}-002-A"]
    assert [(await _produk(db, p["id"]))["kode_lama"] for p in (a, b, c)] == [[a["sku"]], [b["sku"]], [c["sku"]]]
    assert (await db.entity_prices.find_one({"id": "epr_k4_h"}, {"_id": 0}))["sku"] == f"{art}-001-A"
    seq = await db.number_sequences.find_one({"entity_id": KANDA, "doc_type": "ARTIKEL:QH19"}, {"_id": 0})
    assert seq["last_no"] == 1, "nomor artikel tidak dipesan dua kali"
    induk = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert induk["ganti_kode"]["selesai"] is True and induk["kode_lama"] == [tpl["sku_prefix"]]
    for p in (a, b, c):
        assert await db.audit_logs.count_documents({"action": "ganti_kode_produk", "entity_id": p["id"]}) == 1
    assert (await kms.terapkan(f, backup_ok=True))["diterapkan"] == []


async def test_baris_bermasalah_dilewati(db, master, tmp_path):
    bersih = await _induk_lama(db, "K4 Lewati", tahun="2018", supplier_id=SUP_ABC)
    p_bersih = await _varian(db, bersih, "NVY")
    internal = await _induk_lama(db, "K4 Lewati", tahun="2018")
    p_internal = await _varian(db, internal, "NVY")
    bentrok = await _induk_lama(db, "K4 Lewati", tahun="2018", supplier_id=SUP_ABC, axes=_axes(cust=("XX", "C01")))
    b1 = await _varian(db, bentrok, "NVY", menit=1)
    b2 = await _varian(db, bentrok, "NVY", cust="C01", menit=2)
    f, _ = await _berkas(tmp_path, bersih, internal, bentrok)
    hasil = await kms.terapkan(f, backup_ok=True)
    assert [x["induk_id"] for x in hasil["diterapkan"]] == [bersih["id"]]
    lewat = {x["induk_id"]: x["masalah"] for x in hasil["dilewati"]}
    assert lewat == {internal["id"]: ["PEMASOK_BELUM"], bentrok["id"]: ["BENTROK_CUSTOMER_LOT"]}, hasil["dilewati"]
    assert (await _produk(db, p_bersih["id"]))["sku"] == "KF-QW18000001-L-ABC-001-A"
    for t in (internal, bentrok):
        assert (await db.product_templates.find_one({"id": t["id"]}, {"_id": 0}))["sku_prefix"] == t["sku_prefix"]
    for p in (p_internal, b1, b2):
        cur = await _produk(db, p["id"])
        assert cur["sku"] == p["sku"] and "kode_lama" not in cur and "ganti_kode" not in cur, "varian tidak digabung"


async def test_excel_diedit_dibaca_terapkan(db, master, tmp_path):
    internal = await _induk_lama(db, "K4 Excel", tahun="2017")
    p_internal = await _varian(db, internal, "NVY")
    ragu = await _induk_lama(db, "K4 Excel", tahun="2017", supplier_id=SUP_ABC, entity_ids=(KANDA, KSC))
    p_ragu = await _varian(db, ragu, "NVY")
    asal = await _induk_lama(db, "K4 Excel", tahun="2017", supplier_id=SUP_ABC, origin="", axes=_axes(asal=("X",)))
    p_asal = await _varian(db, asal, "NVY", asal="X")
    beda = await _induk_lama(db, "K4 Excel", tahun="2017", supplier_id=SUP_ABC)
    p_beda = await _varian(db, beda, "NVY")
    tunda = await _induk_lama(db, "K4 Excel", tahun="2017", supplier_id=SUP_ABC)
    p_tunda = await _varian(db, tunda, "NVY")
    await kms.tulis_rencana(tmp_path / "x")
    path = tmp_path / "x" / "rencana.xlsx"
    wb = openpyxl.load_workbook(path)
    ws = wb["Rencana"]
    kol = {c.value: c.column for c in ws[1]}
    milik = {t["id"] for t in (internal, ragu, asal, beda)}   # baris induk `tunda` dihapus pemilik = ditunda
    for i in range(ws.max_row, 1, -1):
        if ws.cell(row=i, column=kol["induk_id"]).value not in milik:
            ws.delete_rows(i)
    edit = {(internal["id"], "pemasok"): "abc", (ragu["id"], "pt"): "KF", (asal["id"], "asal"): "I",
            (p_beda["id"], "pt"): master[KSC]}
    for i in range(2, ws.max_row + 1):
        for (rid, k), v in edit.items():
            if ws.cell(row=i, column=kol["id"]).value == rid:
                ws.cell(row=i, column=kol[k]).value = v
    wb.save(path)
    isian = kms.baca_rencana(path)
    assert isian["induk"][internal["id"]]["pemasok"] == "abc" and isian["varian"][p_beda["id"]]["pt"] == master[KSC]
    hasil = await kms.terapkan(path, backup_ok=True)
    assert not hasil["gagal"], hasil
    assert sorted(x["induk_id"] for x in hasil["diterapkan"]) == sorted([internal["id"], ragu["id"], asal["id"]])
    assert {x["induk_id"]: x["masalah"] for x in hasil["dilewati"]} == {beda["id"]: ["ISIAN_BEDA_INDUK"]}
    t_int = await db.product_templates.find_one({"id": internal["id"]}, {"_id": 0})
    assert (t_int["supplier_id"], t_int["supplier"]) == (SUP_ABC, "Pemasok ABC K4")
    assert (await db.product_templates.find_one({"id": ragu["id"]}, {"_id": 0}))["pt_pendaftar"] == KANDA
    t_asal = await db.product_templates.find_one({"id": asal["id"]}, {"_id": 0})
    assert t_asal["origin"] == "impor" and kps.urai_kode(t_asal["sku_prefix"])["asal"] == "I"
    assert (await _produk(db, p_asal["id"]))["sku"].endswith("-I-ABC-001-A")
    for p in (p_internal, p_ragu):
        assert kps.urai_kode((await _produk(db, p["id"]))["sku"]) is not None
    for p in (p_beda, p_tunda):
        assert (await _produk(db, p["id"]))["sku"] == p["sku"]


async def test_tanpa_backup_ok_ditolak(db, master, tmp_path):
    skrip = _skrip("ganti_kode_produk")
    tpl = await _induk_lama(db, "K4 Backup", tahun="2016", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    f, _ = await _berkas(tmp_path, tpl)
    sebelum = await _potret(db)
    with pytest.raises(ValueError, match="backup-ok"):
        await kms.terapkan(f, backup_ok=False)
    assert skrip.main(["--terapkan", "--rencana", str(f)]) == 2
    assert skrip.main(["--terapkan", "--backup-ok"]) == 2
    assert skrip.main(["--terapkan", "--backup-ok", "--rencana", str(tmp_path / "tidak_ada.json")]) == 2
    assert skrip.main(["--batalkan", tpl["id"]]) == 2   # batalkan juga wajib --backup-ok
    with pytest.raises(SystemExit):
        skrip.main(["--batalkan", tpl["id"], "--terapkan", "--backup-ok"])
    with pytest.raises(SystemExit):
        skrip.main([])
    with pytest.raises(SystemExit):
        skrip.main(["--rencana", str(f)])   # berkas hanya bersama --terapkan
    assert await _potret(db) == sebelum
    assert (await _produk(db, a["id"]))["sku"] == a["sku"]


# ─── bawaan: kode lama bukan SKU baru · GANTI_KODE lama ditolak untuk produk biasa ───────────────────────────────────

async def test_sku_baru_tolak_kode_lama(db, master, tmp_path, klien, kepala_admin):
    from indexes import KODE_INDEXES
    from services import master_cleanup_validate as mv
    from services import product_template_service as pts
    spec = next(s for s in KODE_INDEXES if s["name"] == "uq_kode_lama")
    assert (spec["collection"], spec["keys"], spec["unique"]) == ("products", [("kode_lama", 1)], True), spec
    assert spec["partial"] == {"kode_lama": {"$type": "string", "$gt": ""}}
    tpl = await _induk_lama(db, "K4 Tolak", tahun="2015", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    f, _ = await _berkas(tmp_path, tpl)
    await kms.terapkan(f, backup_ok=True)
    lama = a["sku"]
    assert not await db.products.find_one({"sku": lama}), "SKU lama bebas di indeks uniq_sku"
    await db.product_templates.insert_one({"id": "ptpl_k4_bebas", "name": "Induk Lama K4", "sku_prefix": "TMP-K4X",
                                           "category": "K4 Tolak", "stage": "finished", "fabric_type": "woven",
                                           "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "status": "active",
                                           "axes": [], "created_at": "2026-01-01T00:00:00+00:00"})
    # POST /products (induk format lama, SKU diketik) → 409
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "sku": lama.lower(), "name": "Coba kode lama", "template_id": "ptpl_k4_bebas", "fabric_type": "woven",
        "stage": "finished", "gramasi": 120, "lebar": 1.5, "base_unit": "meter"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SKU_KODE_LAMA", r.text
    assert "kode lama" in r.json()["detail"]["message"]
    assert not await db.products.find_one({"sku": {"$in": [lama, lama.lower()]}})
    # R&D: ACC spesifikasi ber-induk format lama dengan SKU = kode lama → ditolak
    sid = "spec_k4_tolak"
    await db.md_specs.insert_one({
        "id": sid, "number": "KSC/SPEC-K4-T", "entity_id": KSC, "title": "Kain R&D K4", "status": "review",
        "lifecycle": "konsep", "category": "K4 Tolak", "base_unit": "meter", "sku_hint": "", "line_code": "",
        "target": {"stage": "finished", "fabric_type": "woven", "gramasi": 120, "lebar": 150, "grade": ""},
        "color_target": {"color_id": "", "code": "", "name": "", "hex": ""}, "design_id": "", "design_version": 0,
        "customer_id": "", "exclusive_customer_id": "", "so_id": "", "target_price": 0, "notes": "", "product_id": "",
        "sample_ids": [], "template_id": "ptpl_k4_bebas", "target_product_id": "", "variant_attrs": {},
        "variant_options": {}, "new_axis_values": {}, "attachments": [], "refs": [], "timeline": [],
        "created_by": "Uji K4", "submitted_by": "Uji K4", "created_at": now_iso(), "updated_at": now_iso()})
    r = await klien.post(f"/api/rnd/specs/{sid}/approve", headers=kepala_admin, json={
        "sku": lama, "name": "", "price": 0, "note": "", "override_reason": "Uji wajib menyusul — uji KODE Task 4"})
    assert r.status_code == 400 and "kode lama" in r.text, r.text
    assert (await db.md_specs.find_one({"id": sid}, {"_id": 0}))["status"] == "review"
    # generate varian induk format lama yang menyusun kode lama produk lain → ditolak
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    await db.product_templates.insert_one({**{k: v for k, v in tpl.items() if k != "_id"}, "id": "ptpl_k4_kembar",
                                           "name": "Kembar K4", "updated_at": now_iso()})
    with pytest.raises(ValueError, match="kode lama"):
        await pts.generate_variants("ptpl_k4_kembar", {}, actor=admin)
    assert not await db.products.find_one({"template_id": "ptpl_k4_kembar"})
    # GANTI_KODE produk khusus ke kode lama produk lain → "sudah dipakai"
    await db.products.insert_one({"id": "prod_k4_mto0", "sku": "MTO-K4-0000", "name": "Custom K4 0", "status": "active",
                                  "template_id": "", "base_unit": "meter"})
    pv = await mv.validate(admin, [{"id": "prod_k4_mto0", "sku": "MTO-K4-0000", "tindakan": "GANTI_KODE",
                                    "kode_benar": lama}])
    assert any("sudah dipakai" in e for e in pv["rows"][0]["errors"]), pv["rows"]


async def test_ganti_kode_lama_ditolak_produk_biasa(db, master):
    from services import master_cleanup_service as mc
    from services import master_cleanup_validate as mv
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    tpl = await _induk_lama(db, "K4 Tolak", tahun="2014", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    await db.products.insert_many([
        {"id": "prod_k4_mto1", "sku": "MTO-K4-0001", "name": "Custom K4 1", "status": "active", "template_id": "",
         "base_unit": "meter"},
        {"id": "prod_k4_mto2", "sku": "MTO-K4-0002", "name": "Custom K4 2", "status": "active", "template_id": "",
         "base_unit": "meter"}])
    pv = await mv.validate(admin, [
        {"id": a["id"], "sku": a["sku"], "tindakan": "GANTI_KODE", "kode_benar": "KNK4-BENAR-1"},
        {"id": "prod_k4_mto1", "sku": "MTO-K4-0001", "tindakan": "GANTI_KODE", "kode_benar": "MTO-K4-0001B"},
        {"id": "prod_k4_mto2", "sku": "MTO-K4-0002", "tindakan": "GANTI_KODE", "kode_benar": "KF-WV26000009-L-ABC-001"}])
    rows = {(x["sku"], x["tindakan"]): x for x in pv["rows"]}
    biasa = rows[(a["sku"], "GANTI_KODE")]["errors"]
    assert mv.GANTI_KODE_BIASA in biasa and "ganti_kode_produk.py" in mv.GANTI_KODE_BIASA, biasa
    assert rows[("MTO-K4-0001", "GANTI_KODE")]["errors"] == [], rows[("MTO-K4-0001", "GANTI_KODE")]
    assert any("format kode produk baru" in e for e in rows[("MTO-K4-0002", "GANTI_KODE")]["errors"])
    with pytest.raises(mc.CleanupRowError, match="GANTI_KODE tidak dipakai lagi"):
        await mc._recode({"sku": a["sku"], "product_id": a["id"], "kode_benar": "KNK4-BENAR-1"}, "mcb_x", admin, "uji")
    assert await db.products.count_documents({"sku": "KNK4-BENAR-1"}) == 0


# ─── ujung ke ujung: bentuk data impor master KN (sumber 30 induk produksi) ───────────────────────────────────────────

async def test_impor_master_kn_ujung_ke_ujung(db, master, tmp_path, klien, kepala_admin):
    """Berkas uji impor yang di-commit (`backend/data/import/TEST_MIGRASI_MASTER_PRODUK.xlsx`, skrip impor asli): semua induk
    ber-pemasok "Internal" → rencana menandai PEMASOK_BELUM; pemilik mengisi pemasok/PT/asal di Excel → semua artikel
    diganti kodenya kecuali yang variannya bentrok pelanggan/lot; kode unik, harga PT ikut, jalan kedua tidak mengubah apa pun."""
    from pathlib import Path
    impor = _skrip("import_master_produk_kn")
    sumber = Path(kms.__file__).resolve().parents[1] / "data" / "import" / "TEST_MIGRASI_MASTER_PRODUK.xlsx"
    await impor.main(sumber, False)
    await kps.isi_awal_master()   # kategori impor (Knitting/Woven/Printing) lahir sesudah migrasi start → KN/WV/PR
    tids = {t["id"] async for t in db.product_templates.find({"import_batch": impor.BATCH}, {"_id": 0, "id": 1})}
    assert len(tids) == 30
    await kms.tulis_rencana(tmp_path / "impor")
    path = tmp_path / "impor" / "rencana.xlsx"
    wb = openpyxl.load_workbook(path)
    ws = wb["Rencana"]
    kol = {c.value: c.column for c in ws[1]}
    for i in range(ws.max_row, 1, -1):
        if ws.cell(row=i, column=kol["induk_id"]).value not in tids:
            ws.delete_rows(i)
    induk_rows = [i for i in range(2, ws.max_row + 1) if ws.cell(row=i, column=kol["jenis"]).value == "induk"]
    assert len(induk_rows) == 30
    masalah = {ws.cell(row=i, column=kol["id"]).value: str(ws.cell(row=i, column=kol["masalah"]).value or "")
               for i in induk_rows}
    assert all("PEMASOK_BELUM" in m for m in masalah.values()), masalah   # R-7: "Internal" = belum
    bentrok = {t for t, m in masalah.items() if "BENTROK_CUSTOMER_LOT" in m}
    assert len(bentrok) == 1, masalah
    for i in induk_rows:   # pemilik mengisi pemasok (barang sendiri = pemasok milik PT), PT pendaftar, asal
        ws.cell(row=i, column=kol["pemasok"]).value = "KDF"
        if not ws.cell(row=i, column=kol["pt"]).value:
            ws.cell(row=i, column=kol["pt"]).value = "KF"
        if not ws.cell(row=i, column=kol["asal"]).value:
            ws.cell(row=i, column=kol["asal"]).value = "L"
    wb.save(path)
    hasil = await kms.terapkan(path, backup_ok=True)
    assert not hasil["gagal"], hasil["gagal"]
    assert len(hasil["diterapkan"]) == 29 and [x["induk_id"] for x in hasil["dilewati"]] == list(bentrok)
    skus = [p["sku"] async for p in db.products.find({"template_id": {"$in": sorted(tids - bentrok)}}, {"_id": 0})]
    assert skus and len(skus) == len(set(skus)) and all(kps.urai_kode(s) and kps.urai_kode(s)["sup"] == "KDF"
                                                        for s in skus), skus[:5]
    async for p in db.products.find({"template_id": {"$in": sorted(tids - bentrok)}}, {"_id": 0}):
        assert len(p["kode_lama"]) == 1 and p["kode_lama"][0] != p["sku"]
        async for ep in db.entity_prices.find({"product_id": p["id"]}, {"_id": 0, "sku": 1}):
            assert ep["sku"] == p["sku"], (p["sku"], ep)
    async for p in db.products.find({"template_id": {"$in": sorted(bentrok)}}, {"_id": 0}):
        assert "kode_lama" not in p and kps.urai_kode(p["sku"]) is None
    potret = await _potret(db)
    assert (await kms.terapkan(path, backup_ok=True))["diterapkan"] == []
    assert await _potret(db) == potret
    tid = sorted(tids - bentrok)[0]
    r = await klien.post(f"/api/product-templates/{tid}/generate-variants", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text   # kombinasi yang ada dikenali (dilewati), tidak 400 SUMBU_TIDAK_DIDUKUNG



# ─── perbaikan tinjauan Task 4 ────────────────────────────────────────────────────────────────────────────────────────

async def test_lanjut_pakai_isian_induk_dan_asal_campur(db, master, tmp_path, monkeypatch):
    """Berhenti di tengah sesudah langkah induk: jalan berikutnya memakai identitas yang SUDAH ditulis ke induk (pemasok
    hasil isian pemilik, asal pilihan pemilik), tidak menilai ulang berkas/varian yang belum diganti → artikel tuntas."""
    internal = await _induk_lama(db, "K4 Lanjut", tahun="2013")                     # pemasok "Internal"
    i1 = await _varian(db, internal, "NVY", menit=1)
    i2 = await _varian(db, internal, "MRH", menit=2)
    campur = await _induk_lama(db, "K4 Lanjut", tahun="2013", supplier_id=SUP_ABC, origin="", axes=_axes(asal=("L", "I")))
    c1 = await _varian(db, campur, "NVY", asal="L", menit=1)
    c2 = await _varian(db, campur, "MRH", asal="I", menit=2)
    f, baris = await _berkas(tmp_path, internal, campur)
    assert "PEMASOK_BELUM" in _baris_dari(baris, internal["id"])["masalah"]
    assert "ASAL_X" in _baris_dari(baris, campur["id"])["masalah"]
    for b in baris:   # pemilik hanya mengisi baris INDUK
        if b["id"] == internal["id"]:
            b["pemasok"] = "ABC"
        if b["id"] == campur["id"]:
            b["asal"] = "L"
    f.write_text(json.dumps({"baris": baris}, ensure_ascii=False), encoding="utf-8")
    asli = kms._perbarui_salinan

    async def mati(pid, baru):
        raise RuntimeError("listrik padam (uji)")
    monkeypatch.setattr(kms, "_perbarui_salinan", mati)
    satu = await kms.terapkan(f, backup_ok=True)
    assert sorted(g["induk_id"] for g in satu["gagal"]) == sorted([internal["id"], campur["id"]]), satu
    # keadaan setengah jalan: induk & varian pertama berkode baru, varian kedua masih kode lama (asal lama "impor")
    assert kps.urai_kode((await _produk(db, c1["id"]))["sku"]) and (await _produk(db, c2["id"]))["origin"] == "impor"
    for r in (await kms.susun_rencana(isian=kms.baca_rencana(f), induk_ids={internal["id"], campur["id"]}),
              await kms.susun_rencana()):   # rencana ulang dengan berkas pemilik (= jalan terapkan) dan rencana baru
        for t in (internal, campur):
            ib = _baris_dari(r["baris"], t["id"])
            assert ib["masalah"] == "" and "melanjutkan" in ib["keterangan"], ib
    monkeypatch.setattr(kms, "_perbarui_salinan", asli)
    dua = await kms.terapkan(f, backup_ok=True)
    assert not dua["gagal"] and not dua["dilewati"] and len(dua["diterapkan"]) == 2, dua
    a_int, a_cmp = [(await db.product_templates.find_one({"id": t["id"]}, {"_id": 0}))["sku_prefix"]
                    for t in (internal, campur)]
    assert sorted([a_int, a_cmp]) == ["KF-QJ13000001-L-ABC", "KF-QJ13000002-L-ABC"]   # tanpa nomor ganda saat lanjut
    assert [(await _produk(db, p["id"]))["sku"] for p in (i1, i2, c1, c2)] == \
        [f"{a_int}-001-A", f"{a_int}-002-A", f"{a_cmp}-001-A", f"{a_cmp}-002-A"]
    assert (await _produk(db, c2["id"]))["origin"] == "lokal" and (await _produk(db, i2["id"]))["supplier_id"] == SUP_ABC
    for t in (internal, campur):
        cur = await db.product_templates.find_one({"id": t["id"]}, {"_id": 0})
        assert cur["ganti_kode"]["selesai"] is True and "saga_lock" not in cur
        assert await db.audit_logs.count_documents({"action": "ganti_kode_produk", "entity_id": t["id"]}) == 1
    for p in (i1, i2, c1, c2):
        assert await db.audit_logs.count_documents({"action": "ganti_kode_produk", "entity_id": p["id"]}) == 1


async def test_potret_sebelum_dan_batalkan_satu_artikel(db, master, tmp_path):
    tpl = await _induk_lama(db, "K4 Batal", tahun="2012", supplier_id=SUP_ABC, supplier="teks pemasok lama")
    a = await _varian(db, tpl, "NVY", menit=1)
    b = await _varian(db, tpl, "MRH", "B", menit=2)
    await db.entity_prices.insert_one({"id": "epr_k4_b", "entity_id": KANDA, "product_id": a["id"], "sku": a["sku"]})
    await db.mfg_boms.insert_one({"id": "bom_k4_b", "output_product_id": b["id"], "output_sku": b["sku"],
                                  "components": [{"material_product_id": a["id"], "sku": a["sku"]}]})
    await db.incentive_rates.insert_one({"id": "irt_k4_b", "template_id": tpl["id"], "product_id": "",
                                         "target_code": tpl["sku_prefix"]})
    await db.inventory_rolls.insert_one({"id": "roll_k4_b", "roll_no": "RL-K4-B", "product_id": a["id"], "warehouse_id": WH,
                                         "owner_entity_id": KSC, "status": "available", "length_remaining": 10.0,
                                         "rfid_tag_id": "rtag_k4_b"})
    asli = {p["id"]: await _produk(db, p["id"]) for p in (a, b)}
    asli_tpl = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    f, _ = await _berkas(tmp_path, tpl)
    await kms.terapkan(f, backup_ok=True)
    for pid, o in asli.items():   # potret SEMUA field yang ditulis ulang, juga di audit `before`
        sb = (await _produk(db, pid))["ganti_kode"]["sebelum"]
        assert sb["nilai"] == {k: o[k] for k in kms.SEBELUM_PRODUK if k in o}, sb
        assert sb["tidak_ada"] == [k for k in kms.SEBELUM_PRODUK if k not in o]
        au = await db.audit_logs.find_one({"action": "ganti_kode_produk", "entity_id": pid}, {"_id": 0})
        assert au["before"]["nilai"]["sku"] == o["sku"] and au["before"]["nilai"]["variant_options"] == o["variant_options"]
    sbi = (await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0}))["ganti_kode"]["sebelum"]
    assert sbi["nilai"] == {k: asli_tpl[k] for k in kms.SEBELUM_INDUK if k in asli_tpl}
    assert sbi["salinan"]["incentive_rates:target_code"] == [{"id": "irt_k4_b", "nilai": tpl["sku_prefix"]}]
    sa = (await _produk(db, a["id"]))["ganti_kode"]["sebelum"]["salinan"]
    assert sa["entity_prices:sku"] == [{"id": "epr_k4_b", "nilai": a["sku"]}]
    assert sa["mfg_boms:components/sku"] == [{"id": "bom_k4_b", "nilai": [a["sku"]]}]
    assert (await db.inventory_rolls.find_one({"id": "roll_k4_b"}, {"_id": 0})).get("label_cetak_ulang")
    with pytest.raises(ValueError, match="backup-ok"):
        await kms.batalkan_artikel(tpl["id"], backup_ok=False)
    baru_a = (await _produk(db, a["id"]))["sku"]
    hasil = await kms.batalkan_artikel(tpl["id"], backup_ok=True)
    assert sorted(x["kode_dikembalikan"] for x in hasil["varian"]) == sorted([a["sku"], b["sku"]])
    assert tpl["id"] in hasil["pengingat"] and "hapus baris induk" in hasil["pengingat"]
    au = await db.audit_logs.find_one({"action": "ganti_kode_produk_batal", "entity_id": a["id"]}, {"_id": 0})
    assert au["before"]["dokumen"]["sku"] == baru_a and au["before"]["dokumen"]["ganti_kode"]["sebelum"]
    assert au["before"]["salinan"]["entity_prices:sku"] == [{"id": "epr_k4_b", "nilai": baru_a}]   # citra utuh pra-batal
    for pid, o in asli.items():
        cur = await _produk(db, pid)
        assert {k: cur.get(k) for k in kms.SEBELUM_PRODUK} == {k: o.get(k) for k in kms.SEBELUM_PRODUK}, cur
        assert "ganti_kode" not in cur and "kode_lama" not in cur
    cur_tpl = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert {k: cur_tpl.get(k) for k in kms.SEBELUM_INDUK} == {k: asli_tpl.get(k) for k in kms.SEBELUM_INDUK}
    assert "ganti_kode" not in cur_tpl and "saga_lock" not in cur_tpl
    assert (await db.entity_prices.find_one({"id": "epr_k4_b"}, {"_id": 0}))["sku"] == a["sku"]
    bom = await db.mfg_boms.find_one({"id": "bom_k4_b"}, {"_id": 0})
    assert (bom["output_sku"], bom["components"][0]["sku"]) == (b["sku"], a["sku"])
    assert (await db.incentive_rates.find_one({"id": "irt_k4_b"}, {"_id": 0}))["target_code"] == tpl["sku_prefix"]
    assert "label_cetak_ulang" not in await db.inventory_rolls.find_one({"id": "roll_k4_b"}, {"_id": 0})
    assert await db.audit_logs.count_documents({"action": "ganti_kode_produk_batal",
                                                "entity_id": {"$in": [a["id"], b["id"], tpl["id"]]}}) == 3
    with pytest.raises(ValueError, match="potret sebelum"):
        await kms.batalkan_artikel(tpl["id"], backup_ok=True)
    r = await kms.susun_rencana()   # artikel kembali direncanakan; nomor yang sudah terbit tidak dipakai ulang
    assert _baris_dari(r["baris"], tpl["id"])["kode_usulan"] == "KF-QV12000002-L-ABC"


async def test_rencana_kunci_unik_ganda(db, master):
    """Kunci unik yang akan dikenai saat diterapkan tampil sebagai masalah di rencana: kode lama kembar beda huruf besar
    (indeks `uq_kode_lama`) dan kombinasi varian sama dengan produk digantikan (indeks `catalog_combination_v2`)."""
    t1 = await _induk_lama(db, "K4 Ganda", tahun="2011", supplier_id=SUP_ABC)
    p1 = await _varian(db, t1, "NVY")
    t2 = await _induk_lama(db, "K4 Ganda", tahun="2011", supplier_id=SUP_ABC)
    p2 = await _varian(db, t2, "NVY")
    await db.products.update_one({"id": p2["id"]}, {"$set": {"sku": p1["sku"].lower()}})   # beda huruf besar saja
    t3 = await _induk_lama(db, "K4 Ganda", tahun="2011", supplier_id=SUP_ABC)
    p3 = await _varian(db, t3, "NVY")
    await db.products.insert_one({"id": "prod_k4_punya", "sku": "KF-QG11009999-L-ABC-001", "name": "Sudah diganti",
                                  "kode_lama": [p3["sku"].upper()], "template_id": "ptpl_lain"})
    t4 = await _induk_lama(db, "K4 Ganda", tahun="2011", supplier_id=SUP_ABC)
    p4 = await _varian(db, t4, "NVY", menit=1)
    lama = {**p4, "id": "prod_k4_digantikan", "sku": f"{t4['sku_prefix']}-LAMA", "superseded_by": p4["id"],
            "status": "inactive", "variant_options": {"color": "NVY", "grade": "XA"}, "variant_attrs": {}}
    catalog_rules.combination({**t4, "axes": [a for a in t4["axes"] if a["key"] in ("color", "grade")]}, lama)
    lama.pop("_id", None)
    await db.products.insert_one(dict(lama))
    bersih = await _induk_lama(db, "K4 Ganda", tahun="2011", supplier_id=SUP_ABC)
    await _varian(db, bersih, "NVY")
    r = await kms.susun_rencana()

    def masalah(id_):
        return set(filter(None, _baris_dari(r["baris"], id_)["masalah"].split(", ")))
    assert masalah(p1["id"]) == masalah(p2["id"]) == {"KODE_LAMA_GANDA"}
    assert masalah(t1["id"]) == masalah(t2["id"]) == {"KODE_LAMA_GANDA"}
    assert masalah(p3["id"]) == {"KODE_LAMA_GANDA"} and "sudah dimiliki" in _baris_dari(r["baris"], p3["id"])["keterangan"]
    assert masalah(p4["id"]) == masalah(t4["id"]) == {"BENTROK_DIGANTIKAN"}
    assert "prod_k4_digantikan" not in {b["id"] for b in r["baris"]}
    assert lama["sku"] in _baris_dari(r["baris"], p4["id"])["keterangan"]
    assert masalah(bersih["id"]) == set()


async def test_indeks_kode_lama_wajib_terapkan_dibatalkan(db, master, tmp_path, monkeypatch):
    tpl = await _induk_lama(db, "K4 Indeks", tahun="2010", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    f, _ = await _berkas(tmp_path, tpl)
    sebelum = await _potret(db)
    monkeypatch.setenv("KN_REQUIRED_INDEX_MODE", "enforce")   # database tiruan tidak bisa membuat indeks unik parsial
    with pytest.raises(RuntimeError, match="uq_kode_lama") as e:
        await kms.terapkan(f, backup_ok=True)
    assert "tidak ada yang diubah" in str(e.value)
    assert await _potret(db) == sebelum and (await _produk(db, a["id"]))["sku"] == a["sku"]


async def test_impor_harga_lewat_kode_lama(db, master, tmp_path):
    from services import pricelist_service
    tpl = await _induk_lama(db, "K4 Harga", tahun="2009", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    f, _ = await _berkas(tmp_path, tpl)
    await kms.terapkan(f, backup_ok=True)
    hasil = await pricelist_service.import_rows(KANDA, [{"sku": a["sku"].lower(), "sell_price": 31000}], "Uji K4", tetap_lanjut=True)   # PP-08: jauh dari harga umumnya
    assert (hasil["applied"], hasil["errors"]) == (1, []), hasil
    ep = await db.entity_prices.find_one({"product_id": a["id"], "sell_price": 31000.0}, {"_id": 0})
    assert ep and ep["sku"] == "KF-QP09000001-L-ABC-001-A", ep
    hasil = await pricelist_service.import_rows(KANDA, [{"sku": "TIDAK-ADA-K4", "sell_price": 1}], "Uji K4")
    assert hasil["applied"] == 0 and "TIDAK-ADA-K4" in hasil["errors"][0]


async def test_kode_berubah_ganti_tag_butuh_izin_dan_diaudit(db, master, tmp_path, klien, kepala_admin, peran_tanpa_acuan,
                                                             akun, sesi):
    """KODE Task 8 (R-T8a) — label RFID berkode lama = ganti tag: izin wms.approve (sama dengan "Ganti tag"), dulu
    cetak ulang teks wms.print. Satu audit per job: job tag biasa `rfid_print_job_created`, job ganti tag
    `rfid_tags_replaced` + daftar roll."""
    from services import rfid_service
    tpl = await _induk_lama(db, "K4 Izin", tahun="2008", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY")
    epc = rfid_service.generate_epc()
    for rid, tag in (("roll_k4_iz1", "rtag_k4_iz1"), ("roll_k4_iz2", None)):
        await db.inventory_rolls.insert_one({"id": rid, "roll_no": f"RL-{rid[-8:].upper()}", "product_id": a["id"],
                                             "warehouse_id": WH, "owner_entity_id": KSC, "status": "available",
                                             "length_initial": 20.0, "length_remaining": 20.0, "unit": "meter",
                                             "grade": "A", **({"rfid_tag_id": tag, "rfid_epc": epc} if tag else {})})
    await db.rfid_tags.insert_one({"id": "rtag_k4_iz1", "epc": epc, "status": "active", "roll_id": "roll_k4_iz1",
                                   "product_id": a["id"], "sku": a["sku"], "owner_entity_id": KSC, "warehouse_id": WH,
                                   "epc_source": "system", "activated_at": now_iso(), "encoded_at": now_iso()})
    f, _ = await _berkas(tmp_path, tpl)
    await kms.terapkan(f, backup_ok=True)
    rid = await peran_tanpa_acuan({"wms": ["view", "scan"]}, label="Gudang Tanpa Cetak K4")
    hdr = await sesi(await akun(rid))
    r = await klien.post("/api/rfid/print-jobs/preview", headers=hdr, json={"roll_ids": ["roll_k4_iz1"]})
    assert r.status_code == 200, r.text
    pv = r.json()
    assert (pv["can_create"], pv["rows"][0]["action"], pv["rows"][0]["code"]) == (False, "skip", "butuh_izin_ganti_tag"), pv
    r = await klien.post("/api/rfid/print-jobs", headers=hdr, json={"roll_ids": ["roll_k4_iz1"]})
    assert r.status_code == 400 and "wms.approve" in r.text, r.text
    assert await db.rfid_print_jobs.count_documents({"items.roll_id": "roll_k4_iz1"}) == 0
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": ["roll_k4_iz2", "roll_k4_iz1"]})
    assert r.status_code == 200, r.text
    j = r.json()
    ids = [j["id"], j["retag_job"]["id"]]
    au = {x["entity_id"]: x async for x in db.audit_logs.find(
        {"action": {"$in": ["rfid_print_job_created", "rfid_tags_replaced"]}, "entity_id": {"$in": ids}}, {"_id": 0})}
    assert set(au) == set(ids) and au[ids[0]]["action"] == "rfid_print_job_created"
    assert au[ids[1]]["action"] == "rfid_tags_replaced" and au[ids[1]]["after"]["reason_code"] == "kode_berubah"
    assert [x["roll_id"] for x in au[ids[1]]["after"]["rolls"]] == ["roll_k4_iz1"]



async def test_batalkan_ditolak_bila_ada_yang_terjadi_sesudahnya(db, master, tmp_path, monkeypatch):
    """Batal = "tidak ada yang terjadi sejak ganti kode". Tiap penghalang menolak batal (pesan menyebut penyebabnya) tanpa
    menulis apa pun; sesudah semua penghalang hilang batal berhasil. CAS produk lebih dulu: CAS gagal → salinan tak disentuh."""
    tpl = await _induk_lama(db, "K4 Halang", tahun="2007", supplier_id=SUP_ABC)
    a = await _varian(db, tpl, "NVY", menit=1)
    b = await _varian(db, tpl, "MRH", menit=2)
    await db.entity_prices.insert_one({"id": "epr_k4_h1", "entity_id": KANDA, "product_id": a["id"], "sku": a["sku"]})
    await db.product_templates.insert_one({"id": "ptpl_k4_halang_print", "name": "Print Halang", "sku_prefix": "KNK4HP",
                                           "status": "active", "axes": [], "category": "K4 Halang",
                                           "base_fabric_alts": [{"template_id": tpl["id"], "sku_prefix": tpl["sku_prefix"]}],
                                           "created_at": "2007-05-01T00:00:00+00:00"})
    await db.inventory_rolls.insert_one({"id": "roll_k4_h1", "roll_no": "RL-K4-H1", "product_id": a["id"], "warehouse_id": WH,
                                         "owner_entity_id": KSC, "status": "available", "length_remaining": 9.0,
                                         "rfid_tag_id": "rtag_k4_h1", "created_at": "2007-06-01T00:00:00+00:00"})
    f, _ = await _berkas(tmp_path, tpl)
    await kms.terapkan(f, backup_ok=True)
    art = (await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0}))["sku_prefix"]
    pa = await _produk(db, a["id"])
    kode_a = pa["sku"]

    async def tolak(cocok):
        potret = await _potret(db)
        with pytest.raises(ValueError, match=cocok):
            await kms.batalkan_artikel(tpl["id"], backup_ok=True)
        assert await _potret(db) == potret, "penolakan batal tidak boleh menulis"

    # 1. job cetak berkode baru (antre) & label sudah dicetak sesudah ganti kode
    await db.rfid_print_jobs.insert_one({"id": "rpj_k4_h", "job_number": "PJ-K4-H", "kind": "text_reprint",
                                         "items": [{"roll_id": "roll_k4_h1", "status": "pending", "label": {"sku": kode_a}}]})
    await tolak("PJ-K4-H")
    await db.rfid_print_jobs.update_one({"id": "rpj_k4_h"}, {"$set": {"items.0.status": "cancelled"}})
    await db.roll_label_prints.insert_one({"id": "rlp_k4_h", "roll_id": "roll_k4_h1", "roll_no": "RL-K4-H1", "at": now_iso()})
    await tolak("sudah dicetak sesudah ganti kode")
    await db.roll_label_prints.delete_one({"id": "rlp_k4_h"})
    # 2. salinan berkode baru yang lahir sesudahnya (harga, komponen BOM, tarif artikel)
    await db.entity_prices.insert_one({"id": "epr_k4_h2", "entity_id": KSC, "product_id": a["id"], "sku": kode_a})
    await tolak("entity_prices:sku id epr_k4_h2")
    await db.entity_prices.delete_one({"id": "epr_k4_h2"})
    await db.mfg_boms.insert_one({"id": "bom_k4_h", "components": [{"material_product_id": a["id"], "sku": kode_a}]})
    await tolak("komponen BOM bom_k4_h")
    await db.mfg_boms.delete_one({"id": "bom_k4_h"})
    await db.incentive_rates.insert_one({"id": "irt_k4_h", "template_id": tpl["id"], "product_id": "", "target_code": art})
    await tolak("incentive_rates:target_code id irt_k4_h")
    await db.incentive_rates.delete_one({"id": "irt_k4_h"})
    # 3. field yang ditulis alat ini sudah diubah lagi (produk, induk, salinan di potret, kain dasar pengganti induk lain)
    await db.products.update_one({"id": a["id"]}, {"$set": {"category": "Diubah K4"}})
    await tolak("category sudah diubah")
    await db.products.update_one({"id": a["id"]}, {"$set": {"category": pa["category"]}})
    t_ok = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"axes": t_ok["axes"][:1]}})
    await tolak("axes sudah diubah")
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"axes": t_ok["axes"]}})
    await db.entity_prices.update_one({"id": "epr_k4_h1"}, {"$set": {"sku": "KETIK-LAIN"}})
    await tolak("epr_k4_h1 sudah diubah lagi")
    await db.entity_prices.update_one({"id": "epr_k4_h1"}, {"$set": {"sku": kode_a}})
    alts = (await db.product_templates.find_one({"id": "ptpl_k4_halang_print"}, {"_id": 0}))["base_fabric_alts"]
    await db.product_templates.update_one({"id": "ptpl_k4_halang_print"},
                                          {"$set": {"base_fabric_alts": alts + [{"template_id": "lain", "sku_prefix": "X"}]}})
    await tolak("kain dasar pengganti")
    await db.product_templates.update_one({"id": "ptpl_k4_halang_print"}, {"$set": {"base_fabric_alts": alts}})
    # 4. roll yang lahir sesudah ganti kode
    await db.inventory_rolls.insert_one({"id": "roll_k4_h2", "roll_no": "RL-K4-H2", "product_id": a["id"], "warehouse_id": WH,
                                         "owner_entity_id": KSC, "status": "available", "length_remaining": 5.0,
                                         "created_at": now_iso()})
    await tolak("RL-K4-H2 lahir sesudah ganti kode")
    await db.inventory_rolls.delete_one({"id": "roll_k4_h2"})
    # CAS produk lebih dulu: produk berubah di sela (tepat sebelum CAS) → gagal, salinan TIDAK disentuh
    asli = kms._salinan_sekarang

    async def ubah_di_sela(salinan):
        await db.products.update_one({"id": a["id"]}, {"$set": {"updated_at": now_iso() + "x"}})
        return await asli(salinan)
    monkeypatch.setattr(kms, "_salinan_sekarang", ubah_di_sela)
    with pytest.raises(RuntimeError, match="salinannya tidak disentuh"):
        await kms.batalkan_artikel(tpl["id"], backup_ok=True)
    monkeypatch.setattr(kms, "_salinan_sekarang", asli)
    assert (await db.entity_prices.find_one({"id": "epr_k4_h1"}, {"_id": 0}))["sku"] == kode_a
    assert "saga_lock" not in await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    # potret salinan tanpa id → dilewati & dilaporkan; tanpa penghalang → batal berhasil
    await db.products.update_one({"id": a["id"]}, {"$push": {"ganti_kode.sebelum.salinan.entity_prices:sku":
                                                             {"id": None, "nilai": "TANPA-ID"}}})
    hasil = await kms.batalkan_artikel(tpl["id"], backup_ok=True)
    assert hasil["salinan_dilewati"] == ["entity_prices:sku"], hasil
    assert (await _produk(db, a["id"]))["sku"] == a["sku"] and (await _produk(db, b["id"]))["sku"] == b["sku"]
    assert (await db.entity_prices.find_one({"id": "epr_k4_h1"}, {"_id": 0}))["sku"] == a["sku"]
    alts = (await db.product_templates.find_one({"id": "ptpl_k4_halang_print"}, {"_id": 0}))["base_fabric_alts"]
    assert alts == [{"template_id": tpl["id"], "sku_prefix": tpl["sku_prefix"]}]


async def test_artikel_lama_langsung_berkode_pendek_bila_sakelarnya_menyala(db, master, tmp_path):
    """VP-2 (§1.6d) — di PT yang artikelnya boleh dari beberapa pemasok, ganti kode menghasilkan bentuk barunya: artikel pendek, pemasok di varian. Rencana dan
    alat batal lama tetap aman terhadap artikel yang sudah dipindahkan."""
    from services import varian_pemasok_service as vps
    await db.system_settings.update_one({"scope": KANDA}, {"$set": {"katalog.pemasok_kedua": True}}, upsert=True)
    try:
        tpl = await _induk_lama(db, "K4 Backup", supplier="Pemasok ABC K4", supplier_id=SUP_ABC)
        p = await _varian(db, tpl, "NVY")
        f, _ = await _berkas(tmp_path, tpl)
        r = await kms.terapkan(f, backup_ok=True)
        assert r["ringkasan"]["induk_gagal"] == 0 and r["diterapkan"], r
        t = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
        assert vps.kode_pendek(t) and r["diterapkan"][0]["kode_pendek"] == t["sku_prefix"] and t["pemasok"][0]["identitas"] == SUP_ABC
        assert tpl["sku_prefix"] in t["kode_lama"] and r["diterapkan"][0]["kode_baru"] in t["kode_lama"], "semua kode sebelumnya tetap dicari"
        v = await db.products.find_one({"id": p["id"]}, {"_id": 0})
        assert v["sku"].startswith(f"{t['sku_prefix']}-L-") and v["variant_options"]["supplier"] == SUP_ABC
        assert await vps.periksa_data() == []
        assert not [b for b in (await kms.susun_rencana())["baris"] if b["induk_id"] == tpl["id"]], "sudah selesai, tidak direncanakan lagi"
        with pytest.raises(ValueError, match="sku_prefix"):
            await kms.batalkan_artikel(tpl["id"], backup_ok=True)
        # Dibalik ke kode panjang dulu, baru ke kode lama.
        from services import varian_pemasok_migrasi as vpm
        await vpm.balikkan(tpl["id"], backup_ok=True)
        await kms.batalkan_artikel(tpl["id"], backup_ok=True)
        assert (await db.products.find_one({"id": p["id"]}))["sku"] == p["sku"]
    finally:
        await db.system_settings.update_one({"scope": KANDA}, {"$unset": {"katalog": ""}})
