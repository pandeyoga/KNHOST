"""KODE-GRADE-A (P-14, keputusan pemilik 24 Des 2026) — grade A juga masuk kode varian: `…-002-A`.

    python -m pytest backend/tests_mem/test_KODE_GRADE_A_akhiran.py -n 0 -q

(a) penyusun `kode_varian` grade A/kosong → `-A`; (b) varian baru lewat layar (generate, POST /products) → `-A`;
(c) kode perkiraan impor BMM → `-A` (diuji di `test_BMMIMPOR_impor_excel.py`); (d) ganti grade A→B lalu B→A kembali ke
varian A yang SAMA, juga saat varian A masih berkode lama tanpa akhiran — tanpa varian ganda; (e) kode lama tanpa akhiran
tetap dibaca grade A; (f) mencari dengan kode lama tanpa akhiran tetap menemukan produk sesudah migrasi; skrip
`scripts/kode_grade_a_akhiran.py`: uji coba tidak menulis, terapkan (sku, kode_lama, salinan rfid_tags/lot/harga, audit,
label tidak ditandai), grade B tanpa akhiran & bentrok dilaporkan, idempoten, lanjut sesudah terhenti, jalan lewat stdin.
"""
import uuid
from pathlib import Path
from typing import Any, Dict

import pytest

from services import kode_produk_service as kps
from services.book_date import tanggal_buku

KSC = "ent_ksc"
SUP = "sup_kga_ksa"
KAT = "KGA Kain"
YY = tanggal_buku()[2:4]
ALASAN = "uji grade A berakhiran"
LAMA_ART = "ST-GA20000001-L-KGA"     # artikel "data lama" (sebelum P-14) untuk skrip migrasi
LAMA_ART2 = "ST-GA20000002-L-KGA"


@pytest.fixture(scope="module")
async def master(db):
    await db.product_categories.insert_one({"id": "cat_kga", "code": "KGA KAIN", "name": KAT, "kode2": "GA",
                                            "base_unit": "meter", "status": "active", "sort_order": 96})
    await db.suppliers.insert_one({"id": SUP, "code": "SUP-KGA01", "name": "Pemasok KGA", "kode_singkat": "KGA",
                                   "status": "active"})
    return True


def _warna(*labels):
    return {"key": "color", "label": "Warna", "options": [{"label": x} for x in labels]}


def _grade(*labels):
    return {"key": "grade", "label": "Grade", "options": [{"label": x, "code": x} for x in labels]}


async def _induk(klien, h, axes, generate=True) -> Dict[str, Any]:
    body = {"name": f"Kain KGA {uuid.uuid4().hex[:4]}", "category": KAT, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": KSC,
            "asal": "lokal", "supplier_id": SUP, "axes": axes}
    r = await klien.post("/api/product-templates", headers=h, json=body)
    assert r.status_code == 200, r.text
    tpl = r.json()
    if not generate:
        return {**tpl, "variants": {}}
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=h, json={})
    assert r.status_code == 200, r.text
    return {**tpl, "variants": {v["sku"]: v for v in r.json()["variants"]}}


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_kga_{t}_{k}" for k in ("A", "B")}
    await db.warehouses.insert_one({
        "id": f"wh_kga_{t}", "code": f"GA-{t}", "name": f"Gudang Uji KGA {t}", "roles": ["storage"],
        "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
        "zones": [{"id": f"zone_kga_{t}", "name": "Zona Z", "code": "Z", "racks": [
            {"id": f"rack_kga_{t}", "name": "Rak R", "code": "R",
             "bins": [{"id": bid, "code": f"{k}-{t}", "name": k} for k, bid in bins.items()]}]}]})
    return {"id": f"wh_kga_{t}", "bins": bins}


async def _roll(db, pid: str) -> Dict[str, Any]:
    """Roll ber-tag RFID yang labelnya SUDAH dicetak dengan kode produk saat ini."""
    from services import rfid_print_service as rps
    from services.roll_service import create_inbound_roll
    wh = await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], KSC, 55.0, lot="LOT GA", dye_lot="LOT GA", unit_cost=10000.0,
                                     bin_id=wh["bins"]["A"])
    p = await db.products.find_one({"id": pid}, {"_id": 0})
    tid = f"rtag_kga_{uuid.uuid4().hex[:8]}"
    await db.rfid_tags.insert_one({"id": tid, "epc": f"E2A0GA{uuid.uuid4().hex[:18]}".upper(), "status": "active",
                                   "roll_id": roll["id"], "product_id": pid, "sku": p["sku"],
                                   "product_name": p["name"], "owner_entity_id": KSC})
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"rfid_tag_id": tid}})
    await rps.record_label_prints([{"roll_id": roll["id"], "qty": 55.0, "unit": "meter"}], kind="rfid_tag",
                                  channel="print_queue", actor_name="uji")
    return await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})


async def _override(klien, h, roll, grade):
    r = await klien.post(f"/api/inventory/rolls/{roll['id']}/grade-override", headers=h,
                         json={"grade": grade, "reason": ALASAN})
    assert r.status_code == 200, r.text
    return r.json()["varian"]


# ═══ (a) penyusun & (e) pembacaan kode lama ═════════════════════════════════════════════════════════════════════════
async def test_a_kode_varian_grade_a_berakhiran():
    art = "KF-WV26000001-L-ABC"
    assert kps.kode_varian(art, 2, "A") == f"{art}-002-A"
    assert kps.kode_varian(art, 2) == f"{art}-002-A"
    assert kps.kode_varian(art, 2, "") == f"{art}-002-A"
    assert kps.kode_varian(art, 2, " a ") == f"{art}-002-A"
    assert kps.kode_varian(art, 2, "B") == f"{art}-002-B"
    assert kps.kode_varian(art, 2, "bs") == f"{art}-002-BS"
    # bentuk lama hanya untuk MENCARI data lama
    assert kps.calon_kode_varian(art, 2, "A") == [f"{art}-002-A", f"{art}-002"]
    assert kps.calon_kode_varian(art, 2, "") == [f"{art}-002-A", f"{art}-002"]
    assert kps.calon_kode_varian(art, 2, "B") == [f"{art}-002-B"]
    assert kps.kode_varian_lama_a(f"{art}-002-A") == f"{art}-002"
    assert kps.kode_varian_lama_a(f"{art}-002") == f"{art}-002"
    assert kps.kode_varian_lama_a(f"{art}-002-B") == "" and kps.kode_varian_lama_a(art) == ""
    assert kps.kode_varian_lama_a("KNWVN0012-L-NVYX-XA-XX-XX") == ""


async def test_e_kode_lama_tanpa_akhiran_dibaca_grade_a():
    from services import field_visibility as fv
    from services import grade_variant_service as gvs
    from services import rfid_label_template as lbl
    lama, baru = "ST-KT26000001-L-KSA-001", "ST-KT26000001-L-KSA-001-A"
    assert kps.urai_kode(lama)["grade"] == "" and kps.urai_kode(baru)["grade"] == "A"
    assert gvs.grade_dalam_kode({"sku": lama}) == "A" and gvs.grade_dalam_kode({"sku": baru}) == "A"
    assert fv._grade_sku(lama) == "A" and fv._grade_sku(baru) == "A" and fv._grade_sku(f"{lama}-B") == "B"
    assert fv._grade_of({"sku": lama}) == "A"
    # label: kode yang membawa grade roll → grade tidak ditulis; kode lama tanpa akhiran = A
    assert lbl.grade_tertulis({"grade": "A", "sku": lama}) == ""
    assert lbl.grade_tertulis({"grade": "B", "sku": lama}) == "B"
    assert lbl.grade_tertulis({"grade": "B", "sku": f"{lama}-B"}) == ""
    assert lbl.ekor_kode(lama) == "-001" and lbl.ekor_kode(baru) == "-001-A"
    # kesetaraan: kode lama tanpa akhiran = kode berakhiran -A; kode lain apa adanya
    assert kps.kode_setara(lama) == baru == kps.kode_setara(baru) == kps.kode_setara(f" {lama.lower()} ")
    assert kps.kode_setara(f"{lama}-B") == f"{lama}-B"
    assert kps.kode_setara("ST-KT26000001-L-KSA") == "ST-KT26000001-L-KSA"
    assert kps.kode_setara("KNWVN0012-L-NVYX-XA-XX-XX") == "KNWVN0012-L-NVYX-XA-XX-XX"
    # penyamaran tetap sama untuk kedua bentuk (ada/tidaknya akhiran tidak bocor)
    assert kps.samarkan_kode(lama, {"grade"}) == kps.samarkan_kode(baru, {"grade"}) == "ST-KT26000001-L-KSA-001-••"


# ═══ (b) varian baru lewat layar ════════════════════════════════════════════════════════════════════════════════════
async def test_b_varian_baru_lewat_layar_berakhiran_a(klien, kepala_admin, db, master):
    ind = await _induk(klien, kepala_admin, [_warna("Merah", "Biru", "Hijau")], generate=False)
    art = ind["sku_prefix"]
    assert art.startswith(f"ST-GA{YY}") and art.endswith("-L-KGA"), art
    # generator (layar Induk & Varian › Tambah varian)
    r = await klien.post(f"/api/product-templates/{ind['id']}/generate-variants", headers=kepala_admin,
                         json={"axes": [_warna("Merah", "Biru")]})
    assert r.status_code == 200, r.text
    assert sorted(v["sku"] for v in r.json()["variants"]) == [f"{art}-001-A", f"{art}-002-A"], r.json()
    # satu varian (layar SKU baru → POST /products, tanpa isian SKU) — warna berikutnya, tetap berakhiran -A
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "name": "Kain KGA Hijau", "template_id": ind["id"], "variant_options": {"color": "HIJAU"}, "fabric_type": "woven",
        "stage": "finished", "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "category": KAT})
    assert r.status_code == 200, r.text
    assert (r.json()["sku"], r.json()["nomor_warna"]) == (f"{art}-003-A", 3), r.text
    # induk bersumbu grade: A → -A, B → -B
    g = await _induk(klien, kepala_admin, [_warna("Hitam"), _grade("A", "B")])
    assert sorted(g["variants"]) == [f"{g['sku_prefix']}-001-A", f"{g['sku_prefix']}-001-B"], g["variants"]
    p = await db.products.find_one({"sku": f"{g['sku_prefix']}-001-A"}, {"_id": 0})
    assert (p["grade"], p["nomor_warna"]) == ("A", 1)


# ═══ (d) ganti grade A→B→A: varian A yang sama, juga varian A berkode lama ═════════════════════════════════════════
async def test_d_b_ke_a_kembali_ke_varian_a_berkode_lama(klien, kepala_admin, db, master):
    """Varian A masih berkode LAMA tanpa akhiran (dibuat sebelum P-14): A→B membuat `…-001-B`; B→A kembali ke varian A
    lama itu (bukan varian `…-001-A` kedua); label yang tercetak `…-001` = kode varian itu → tanda cetak ulang padam."""
    ind = await _induk(klien, kepala_admin, [_warna("Ungu")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    # data lama: kode tanpa akhiran dan (seperti varian hasil alat ganti kode tanpa sumbu grade) tanpa field grade —
    # varian A hanya dikenali dari kodenya
    await db.products.update_one({"id": a["id"]}, {"$set": {"sku": f"{art}-001"}, "$unset": {"grade": ""}})
    roll = await _roll(db, a["id"])
    v = await _override(klien, kepala_admin, roll, "B")
    assert (v["kode_lama"], v["kode_baru"], v["varian_dibuat"], v["label_perlu_cetak_ulang"]) == (
        f"{art}-001", f"{art}-001-B", True, True), v
    rr = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert (rr["label_cetak_ulang"]["kode_lama"], rr["label_cetak_ulang"]["kode_baru"]) == (f"{art}-001", f"{art}-001-B")
    v = await _override(klien, kepala_admin, roll, "A")
    assert (v["kode_baru"], v["varian_dibuat"], v["label_perlu_cetak_ulang"]) == (f"{art}-001", False, False), v
    rr = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert rr["product_id"] == a["id"] and "label_cetak_ulang" not in rr
    anak = await db.products.find({"template_id": ind["id"]}, {"_id": 0, "sku": 1, "grade": 1}).to_list(None)
    assert sorted(p["sku"] for p in anak) == [f"{art}-001", f"{art}-001-B"], anak   # tidak ada varian A kedua
    assert not await db.products.find_one({"sku": f"{art}-001-A"})
    # A→B→A sekali lagi: varian B yang ada dipakai, kembali lagi ke varian A lama — tetap dua varian
    await _override(klien, kepala_admin, roll, "B")
    v = await _override(klien, kepala_admin, roll, "A")
    assert v["kode_baru"] == f"{art}-001" and not v["varian_dibuat"]
    assert await db.products.count_documents({"template_id": ind["id"]}) == 2


async def test_d_b_ke_a_sesudah_migrasi_label_lama_setara(klien, kepala_admin, db, master):
    """Roll berlabel kode lama `…-001` pindah ke B; varian A lalu dimigrasi ke `…-001-A` (skrip); B→A kembali ke varian
    A yang sama (`product_id` tetap) dan label `…-001` dianggap setara `…-001-A` → tanda cetak ulang padam."""
    from scripts import kode_grade_a_akhiran as skrip
    ind = await _induk(klien, kepala_admin, [_warna("Jingga")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    await db.products.update_one({"id": a["id"]}, {"$set": {"sku": f"{art}-001"}})
    roll = await _roll(db, a["id"])
    await _override(klien, kepala_admin, roll, "B")
    lap = await skrip.jalankan(terapkan=True)
    assert any(x["product_id"] == a["id"] and x["kode_baru"] == f"{art}-001-A" for x in lap["diubah"]), lap["diubah"]
    v = await _override(klien, kepala_admin, roll, "A")
    assert (v["product_id"], v["kode_baru"], v["varian_dibuat"], v["label_perlu_cetak_ulang"]) == (
        a["id"], f"{art}-001-A", False, False), v
    rr = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert rr["product_id"] == a["id"] and "label_cetak_ulang" not in rr
    assert await db.products.count_documents({"template_id": ind["id"]}) == 2


async def test_padam_tanda_label_kode_setara(db):
    """Label tercetak `…-001-A` memadamkan tanda yang masih menunjuk `…-001` (dan sebaliknya); grade lain tidak."""
    from services import rfid_print_service as rps
    art = "ST-GA19000009-L-KGA"
    rows = [("roll_kga_p1", f"{art}-001", f"{art}-001-A"), ("roll_kga_p2", f"{art}-001-A", f"{art}-001"),
            ("roll_kga_p3", f"{art}-001-B", f"{art}-001")]
    for rid, kode_baru, _ in rows:
        await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid.upper(), "label_cetak_ulang": {
            "sebab": "uji", "kode_lama": "LAMA", "kode_baru": kode_baru}})
    n = await rps.padam_tanda_kode_lama([{"roll_id": rid, "label": {"sku": tercetak}} for rid, _, tercetak in rows])
    assert n == 2
    sisa = {r["id"]: r.get("label_cetak_ulang") async for r in db.inventory_rolls.find(
        {"id": {"$in": [x[0] for x in rows]}}, {"_id": 0})}
    assert sisa["roll_kga_p1"] is None and sisa["roll_kga_p2"] is None
    assert sisa["roll_kga_p3"]["kode_baru"] == f"{art}-001-B"


# ═══ skrip migrasi `scripts/kode_grade_a_akhiran.py` ════════════════════════════════════════════════════════════════
@pytest.fixture(scope="module")
async def data_lama(db, master):
    """Data produksi sebelum P-14: varian kode baru grade A tanpa akhiran + salinan operasional + dokumen historis."""
    await db.product_templates.insert_many([
        {"id": "ptpl_kga_lama", "name": "Kain Lama KGA", "sku_prefix": LAMA_ART, "status": "active"},
        {"id": "ptpl_kga_lama2", "name": "Kain Lama KGA 2", "sku_prefix": LAMA_ART2, "status": "active"}])
    lama = "2026-12-20T00:00:00+00:00"
    p = {"template_id": "ptpl_kga_lama", "status": "active", "updated_at": lama, "created_at": lama}
    await db.products.insert_many([
        {**p, "id": "prod_kga_a", "sku": f"{LAMA_ART}-001", "name": "Lama A", "grade": "A", "nomor_warna": 1,
         "variant_attrs": {"color": "Merah", "grade": "A"}},
        {**p, "id": "prod_kga_kosong", "sku": f"{LAMA_ART}-002", "name": "Lama tanpa grade", "nomor_warna": 2},
        {**p, "id": "prod_kga_b", "sku": f"{LAMA_ART}-003", "name": "Lama grade B salah kode", "grade": "B",
         "nomor_warna": 3},
        {**p, "id": "prod_kga_sudah", "sku": f"{LAMA_ART}-004-A", "name": "Sudah berakhiran", "grade": "A"},
        {**p, "id": "prod_kga_bb", "sku": f"{LAMA_ART}-001-B", "name": "Lama B", "grade": "B"},
        {**p, "template_id": "ptpl_kga_lama2", "id": "prod_kga_bentrok", "sku": f"{LAMA_ART2}-001", "name": "Bentrok",
         "grade": "A"},
        {**p, "template_id": "ptpl_lain", "id": "prod_kga_pemilik", "sku": f"{LAMA_ART2}-001-A", "name": "Pemilik kode",
         "grade": "A"},
        {**p, "template_id": "", "id": "prod_kga_format_lama", "sku": "KNWVN0099-L-NVYX-XA-XX-XX", "name": "Format lama"},
    ])
    await db.rfid_tags.insert_one({"id": "rtag_kga_a", "epc": "E2A0GA0000000000000001", "status": "active",
                                   "roll_id": "roll_kga_a", "product_id": "prod_kga_a", "sku": f"{LAMA_ART}-001"})
    await db.inventory_lots.insert_one({"id": "lot_kga_a", "lot_number": "LOT GA", "product_id": "prod_kga_a",
                                        "sku": f"{LAMA_ART}-001"})
    await db.entity_prices.insert_one({"id": "epr_kga_a", "entity_id": KSC, "product_id": "prod_kga_a",
                                       "sku": f"{LAMA_ART}-001", "sell_price": 50000})
    await db.inventory_rolls.insert_many([
        {"id": "roll_kga_a", "roll_no": "RL-KGA-A", "product_id": "prod_kga_a", "status": "available",
         "length_remaining": 50.0, "rfid_tag_id": "rtag_kga_a", "owner_entity_id": KSC},
        {"id": "roll_kga_tanda", "roll_no": "RL-KGA-T", "product_id": "prod_kga_a", "status": "available",
         "length_remaining": 20.0, "owner_entity_id": KSC,
         "label_cetak_ulang": {"sebab": "kode_produk_diganti", "kode_lama": "KNWVN0001-NVY", "kode_baru": f"{LAMA_ART}-001",
                               "batch": "b0", "at": lama}}])
    await db.roll_label_prints.insert_one({"id": "rlp_kga_a", "roll_id": "roll_kga_a", "qty": 50.0, "kind": "rfid_tag",
                                           "at": lama})
    await db.rfid_print_jobs.insert_one({"id": "rpj_kga", "job_number": "PJ-KGA", "items": [
        {"roll_id": "roll_kga_a", "sku": f"{LAMA_ART}-001", "label": {"sku": f"{LAMA_ART}-001"}}]})
    await db.sales_orders.insert_one({"id": "so_kga", "items": [{"product_id": "prod_kga_a", "sku": f"{LAMA_ART}-001"}]})
    return True


_KOLEKSI = ("products", "rfid_tags", "inventory_lots", "entity_prices", "inventory_rolls", "audit_logs",
            "rfid_print_jobs", "sales_orders", "roll_label_prints")


async def _potret(db) -> Dict[str, Any]:
    out = {}
    for k in _KOLEKSI:
        out[k] = sorted([d async for d in db[k].find({}, {"_id": 0})], key=lambda d: str(d.get("id")))
    return out


async def _p(db, pid):
    return await db.products.find_one({"id": pid}, {"_id": 0})


async def test_skrip_uji_coba_tidak_menulis(db, data_lama, capsys):
    from scripts import kode_grade_a_akhiran as skrip
    sebelum = await _potret(db)
    lap = await skrip.jalankan()
    assert await _potret(db) == sebelum, "uji coba tidak boleh menulis apa pun"
    assert lap["mode"] == "uji_coba" and lap["diubah"] == []
    ubah = {b["product_id"]: b["kode_baru"] for b in lap["rencana"]}
    assert ubah["prod_kga_a"] == f"{LAMA_ART}-001-A" and ubah["prod_kga_kosong"] == f"{LAMA_ART}-002-A"
    assert not {"prod_kga_b", "prod_kga_sudah", "prod_kga_bb", "prod_kga_bentrok", "prod_kga_format_lama"} & set(ubah)
    hal = {m["product_id"]: m["masalah"] for m in lap["masalah"]}
    assert hal["prod_kga_b"] == "GRADE_BUKAN_A" and hal["prod_kga_bentrok"] == "BENTROK", hal
    st = next(r for r in lap["per_pt"] if r["pt"] == "ST")
    assert st["kandidat"] >= 4 and st["masalah"] >= 2 and st["diubah"] == 0
    assert len(lap["contoh"]) <= 3 and " → " in lap["contoh"][0]
    sisa = {s["product_id"] for s in lap["sisa"]}
    assert {"prod_kga_a", "prod_kga_kosong", "prod_kga_b", "prod_kga_bentrok"} <= sisa
    skrip.cetak(lap)
    teks = capsys.readouterr().out
    assert "UJI COBA" in teks and "GRADE_BUKAN_A" in teks and "--terapkan" in teks


async def test_skrip_terapkan(db, data_lama, capsys):
    from scripts import kode_grade_a_akhiran as skrip
    audit0 = await db.audit_logs.count_documents({"action": "ganti_kode_produk"})
    lap = await skrip.jalankan(terapkan=True)
    diubah = {b["product_id"]: b for b in lap["diubah"]}
    assert set(diubah) >= {"prod_kga_a", "prod_kga_kosong"} and not {"prod_kga_b", "prod_kga_bentrok"} & set(diubah)
    a = await _p(db, "prod_kga_a")
    assert (a["sku"], a["kode_lama"], a["kode_grade_a"]["selesai"]) == (f"{LAMA_ART}-001-A", [f"{LAMA_ART}-001"], True)
    assert a["updated_at"] != "2026-12-20T00:00:00+00:00"
    assert (await _p(db, "prod_kga_kosong"))["sku"] == f"{LAMA_ART}-002-A"
    # salinan operasional ikut
    assert (await db.rfid_tags.find_one({"id": "rtag_kga_a"}, {"_id": 0}))["sku"] == f"{LAMA_ART}-001-A"
    assert (await db.inventory_lots.find_one({"id": "lot_kga_a"}, {"_id": 0}))["sku"] == f"{LAMA_ART}-001-A"
    assert (await db.entity_prices.find_one({"id": "epr_kga_a"}, {"_id": 0}))["sku"] == f"{LAMA_ART}-001-A"
    # label fisik TIDAK ditandai cetak ulang; tanda yang sudah ada diarahkan ke kode baru (padam saat label baru tercetak)
    assert "label_cetak_ulang" not in await db.inventory_rolls.find_one({"id": "roll_kga_a"}, {"_id": 0})
    t = (await db.inventory_rolls.find_one({"id": "roll_kga_tanda"}, {"_id": 0}))["label_cetak_ulang"]
    assert (t["kode_lama"], t["kode_baru"]) == ("KNWVN0001-NVY", f"{LAMA_ART}-001-A")
    # dokumen historis tidak diubah
    job = await db.rfid_print_jobs.find_one({"id": "rpj_kga"}, {"_id": 0})
    assert job["items"][0]["sku"] == job["items"][0]["label"]["sku"] == f"{LAMA_ART}-001"
    assert (await db.sales_orders.find_one({"id": "so_kga"}, {"_id": 0}))["items"][0]["sku"] == f"{LAMA_ART}-001"
    # satu audit per produk
    aud = await db.audit_logs.find({"action": "ganti_kode_produk", "entity_id": "prod_kga_a"}, {"_id": 0}).to_list(5)
    assert len(aud) == 1 and aud[0]["source"] == "script" and aud[0]["actor"] == skrip.AKTOR_BAWAAN
    assert "24 Des" in aud[0]["reason"] and aud[0]["after"]["kode_baru"] == f"{LAMA_ART}-001-A"
    assert await db.audit_logs.count_documents({"action": "ganti_kode_produk"}) == audit0 + len(diubah)
    # grade B tanpa akhiran & bentrok: tidak diubah, dilaporkan
    assert (await _p(db, "prod_kga_b"))["sku"] == f"{LAMA_ART}-003"
    assert (await _p(db, "prod_kga_bentrok"))["sku"] == f"{LAMA_ART2}-001"
    assert {m["product_id"]: m["masalah"] for m in lap["masalah"]}["prod_kga_b"] == "GRADE_BUKAN_A"
    assert {s["product_id"] for s in lap["sisa"]} == {"prod_kga_b", "prod_kga_bentrok"}
    skrip.cetak(lap)
    assert "TERAPKAN" in capsys.readouterr().out


async def test_skrip_idempoten(db, data_lama):
    from scripts import kode_grade_a_akhiran as skrip
    sebelum = await _potret(db)
    lap = await skrip.jalankan(terapkan=True)
    assert (lap["ringkasan"]["diubah"], lap["ringkasan"]["dilanjutkan"], lap["ringkasan"]["akan_diubah"]) == (0, 0, 0)
    assert await _potret(db) == sebelum, "jalan ulang tidak mengubah apa pun"


async def test_f_cari_dengan_kode_lama_sesudah_migrasi(klien, kepala_admin, db, data_lama):
    lama, baru = f"{LAMA_ART}-001", f"{LAMA_ART}-001-A"
    assert (await _p(db, "prod_kga_a"))["sku"] == baru
    lewat = await kps.produk_lewat_kode(lama.lower())
    assert lewat == {"produk": {"id": "prod_kga_a", "sku": baru, "name": "Lama A"}, "ditemukan_lewat": "kode_lama"}
    assert (await kps.produk_lewat_kode(baru))["ditemukan_lewat"] == "sku"
    r = await klien.get("/api/products", headers=kepala_admin, params={"q": lama})
    assert r.status_code == 200, r.text
    hit = {p["id"]: p for p in r.json()}
    assert hit["prod_kga_a"]["sku"] == baru and hit["prod_kga_a"].get("ditemukan_lewat") == "kode_lama", r.json()
    # SKU baru tidak boleh lahir dengan kode lama produk ini
    assert (await kps.pemilik_kode_lama(lama))["id"] == "prod_kga_a"


async def test_skrip_lanjut_sesudah_terhenti(db, data_lama, monkeypatch):
    from scripts import kode_grade_a_akhiran as skrip
    from services import kode_migrasi_service as kms
    await db.products.insert_one({"id": "prod_kga_c", "sku": f"{LAMA_ART}-005", "name": "Lama C", "grade": "A",
                                  "template_id": "ptpl_kga_lama", "status": "active"})
    await db.rfid_tags.insert_one({"id": "rtag_kga_c", "epc": "E2A0GA0000000000000005", "status": "active",
                                   "product_id": "prod_kga_c", "sku": f"{LAMA_ART}-005"})
    asli = kms._perbarui_salinan

    async def mati(pid, baru):
        raise RuntimeError("listrik padam (uji)")
    monkeypatch.setattr(kms, "_perbarui_salinan", mati)
    with pytest.raises(RuntimeError, match="listrik padam"):
        await skrip.jalankan(terapkan=True)
    c = await _p(db, "prod_kga_c")
    assert c["sku"] == f"{LAMA_ART}-005-A" and c["kode_grade_a"]["selesai"] is False
    assert (await db.rfid_tags.find_one({"id": "rtag_kga_c"}, {"_id": 0}))["sku"] == f"{LAMA_ART}-005"
    uji = await skrip.jalankan()   # uji coba menampilkan yang tertunda tanpa menulis
    assert [b["product_id"] for b in uji["dilanjutkan"]] == ["prod_kga_c"]
    assert (await db.rfid_tags.find_one({"id": "rtag_kga_c"}, {"_id": 0}))["sku"] == f"{LAMA_ART}-005"
    monkeypatch.setattr(kms, "_perbarui_salinan", asli)
    lap = await skrip.jalankan(terapkan=True)
    assert [b["product_id"] for b in lap["dilanjutkan"]] == ["prod_kga_c"] and lap["diubah"] == []
    assert (await db.rfid_tags.find_one({"id": "rtag_kga_c"}, {"_id": 0}))["sku"] == f"{LAMA_ART}-005-A"
    c = await _p(db, "prod_kga_c")
    assert c["kode_grade_a"]["selesai"] is True and c["kode_lama"] == [f"{LAMA_ART}-005"]
    assert await db.audit_logs.count_documents({"action": "ganti_kode_produk", "entity_id": "prod_kga_c"}) == 1
    lagi = await skrip.jalankan(terapkan=True)
    assert lagi["dilanjutkan"] == [] and lagi["diubah"] == []


async def test_skrip_kode_lama_ganda_dilaporkan(db, data_lama):
    """`products.kode_lama` unik: kode lama yang sudah tercatat di produk lain → tidak diubah, dilaporkan."""
    from scripts import kode_grade_a_akhiran as skrip
    await db.products.insert_many([
        {"id": "prod_kga_g", "sku": f"{LAMA_ART}-006", "name": "Lama G", "grade": "A", "template_id": "ptpl_kga_lama"},
        {"id": "prod_kga_g2", "sku": "ST-GA20000099-L-KGA-001-A", "name": "Pemegang kode lama", "grade": "A",
         "kode_lama": [f"{LAMA_ART}-006"]}])
    lap = await skrip.jalankan(terapkan=True)
    assert {m["product_id"]: m["masalah"] for m in lap["masalah"]}["prod_kga_g"] == "KODE_LAMA_GANDA"
    assert (await _p(db, "prod_kga_g"))["sku"] == f"{LAMA_ART}-006"


async def test_skrip_jalan_lewat_stdin_tanpa_file():
    """`python - < scripts/kode_grade_a_akhiran.py` — tanpa `__file__`, modul tetap termuat (folder kerja = backend)."""
    sumber = (Path(__file__).resolve().parents[1] / "scripts" / "kode_grade_a_akhiran.py").read_text(encoding="utf-8")
    ruang: Dict[str, Any] = {"__name__": "kode_grade_a_stdin"}
    exec(compile(sumber, "<stdin>", "exec"), ruang)
    assert callable(ruang["jalankan"]) and callable(ruang["main"]) and ruang["AKTOR_BAWAAN"].startswith("Claude")


async def test_kode_lama_tersimpan_tetap_sah_di_impor_harga(db, data_lama):
    """Impor harga berbasis kode: kode lama tanpa akhiran (berkas lama) tetap menunjuk produk yang sudah dimigrasi."""
    from services import pricelist_service
    hasil = await pricelist_service.import_rows(KSC, [{"sku": f"{LAMA_ART}-001", "sell_price": 61000}], "Uji KGA")
    assert (hasil["applied"], hasil["errors"]) == (1, []), hasil
    ep = await db.entity_prices.find_one({"product_id": "prod_kga_a", "sell_price": 61000.0}, {"_id": 0})
    assert ep and ep["sku"] == f"{LAMA_ART}-001-A", ep
