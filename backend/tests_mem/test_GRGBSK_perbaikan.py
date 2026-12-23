"""GRG-BSK-FIX — gelombang perbaikan review akhir gabungan GRG (greige keluar per yard) + BSK (BS kiloan)
(`.superpowers/sdd/2026-12-16-retur-greige-bs/review-final-grg-bsk.md`, brief `perbaikan-grg-bsk-brief.md`).

* I1 — roll BS tidak ikut ke langkah makloon berikutnya (pengaturan per PT `makloon.bs_lanjut_langkah`, bawaan mati):
  saran roll menaruh roll BS di "Tidak disarankan" (`GRADE_BS`), target langkah berikutnya tanpa panjang roll BS.
* I2 — penurunan nilai BS yang berhenti sesudah EFEK tampil di Posting Gagal dan bisa diulang (satu jurnal).
* M1 — roll yang dijadikan karung: tag RFID-nya dipensiunkan. M3 — `makloon_issue_plans` terdaftar ber-PT.
* M4 — pratinjau stok POS (`preview-allocation`) tidak menghitung roll BS sebagai stok pesanan reguler.
* M5 — `required_grade` kiriman klien di pesanan reguler dibuang. M8 — akun Penjualan BS ≠ akun Pendapatan penjualan.
* M9 — Turunkan ke BS, Turunkan nilai, Ajukan hapus menolak barang di luar lokasi kerja pengguna (403).

Fixture: `dunia_grg` (gudang + greige GRG), `rantai` (SPK benang → jadi, MK-0), pembantu BSK. Hitungan tangan di
komentar tiap uji.

    python -m pytest backend/tests_mem/test_GRGBSK_perbaikan.py -n 0 -q
"""
from __future__ import annotations

import pytest

from pembantu import AKTOR_UJI
from pembantu_bsk import HARI, produk_dua_grade, pelanggan_bs, roll as roll_bsk, tag_aktif, uid
from pembantu_grg import KSC, dunia_grg, produk_baru, roll, spk  # noqa: F401 — `dunia_grg` = fixture modul
from test_MK0_makloon_cepat import _filter_larik, buat_spk, kirim, rantai  # noqa: F401 — `rantai` = fixture modul

pytestmark = pytest.mark.anyio

K_BS_LANJUT = "makloon.bs_lanjut_langkah"
PANEL = "/api/finance/posting-failures"


async def _bs_lanjut(nilai):
    """Pengaturan `makloon.bs_lanjut_langkah` PT KSC; None = cabut lapisan PT (kembali bawaan mati)."""
    from services import config_resolver as resolver
    if nilai is None:
        await resolver.clear_layer(K_BS_LANJUT, scope_type="entity", scope_id=KSC, reason="pulihkan uji GRG-BSK-FIX",
                                   actor="uji")
    else:
        await resolver.set_value(K_BS_LANJUT, nilai, scope_type="entity", scope_id=KSC,
                                 reason="uji GRG-BSK-FIX roll BS lanjut langkah", actor="uji")


# ═══ I1 — pengaturan, saran roll, daftar kirim ═══════════════════════════════════════════════════════════════════════
async def test_I1_U1_registri_pengaturan():
    import config_registry as reg
    e = reg.require(K_BS_LANJUT)
    assert (e["type"], e["default"], e["group"], e["section"]) == ("bool", False, "pembelian", "makloon-kirim")
    assert (tuple(e["permission"]), e["bertanggal"], tuple(e["scopes"])) == (("makloon", "configure"), False,
                                                                             ("global", "entity"))
    assert e["label"] == "Roll BS ikut ke langkah makloon berikutnya"   # penjaga teks T1: ≤ 45 huruf
    assert e["help"].startswith("Roll BS (barang sortir) ikut dikirim ke langkah makloon berikutnya. Mati = ")
    assert "Pesanan BS" in e["help"]
    assert "services/makloon_roll_saran.py:bs_lanjut_langkah" in e["consumers"]
    assert reg.eksplisit(K_BS_LANJUT) >= {"permission", "scopes", "bertanggal"}


async def test_I1_U2_saran_roll_bs_tidak_disarankan(db, klien, kepala_admin, dunia_grg):
    """SPK 300 yd. Roll A 300 (tertua) dan roll BS 300 (lebih baru), keduanya bertag & terverifikasi.
    Pengaturan mati (bawaan): kandidat hanya A; BS di "Tidak disarankan" ber-kode GRADE_BS. Pengaturan hidup: dua
    kandidat, tanpa "Tidak disarankan"."""
    from services import makloon_roll_saran as saran
    d = await produk_baru(db, dunia_grg)
    a = await roll(db, d, 300, received="2026-11-01")
    bs = await roll(db, d, 300, received="2026-11-02")
    await db.inventory_rolls.update_one({"id": bs["id"]}, {"$set": {"grade": "BS"}})
    o = await spk(klien, kepala_admin, d, 300)
    url = f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion"
    j = (await klien.get(url, headers=kepala_admin)).json()
    assert [x["id"] for x in j["rolls"]] == [a["id"]] and j["status"] == "pas", j
    assert j["kandidat_total"] == 1 and j["tidak_disarankan_total"] == 1, j
    (x,) = j["tidak_disarankan"]
    assert (x["roll_id"], x["kode"], x["length"]) == (bs["id"], "GRADE_BS", 300.0), x
    assert x["alasan"] == saran.ALASAN["GRADE_BS"] == "Grade BS (barang sortir) — dijual lewat Pesanan BS"
    await _bs_lanjut(True)
    try:
        j = (await klien.get(url, headers=kepala_admin)).json()
        assert j["kandidat_total"] == 2 and j["tidak_disarankan_total"] == 0, j
        assert {x["grade"] for x in j["rolls"]} <= {"A", "BS"}
    finally:
        await _bs_lanjut(None)


async def test_I1_U3_roll_bs_boleh_ditambah_manual(db, klien, kepala_admin, dunia_grg):
    """Pengaturan mati: roll BS tidak disarankan, tetapi tetap boleh ditambahkan manual ke daftar kirim — tersimpan
    sebagai "tambahan" dan membawa grade-nya (kolom grade layar)."""
    d = await produk_baru(db, dunia_grg)
    a = await roll(db, d, 300, received="2026-11-01")
    bs = await roll(db, d, 10, received="2026-11-02")
    await db.inventory_rolls.update_one({"id": bs["id"]}, {"$set": {"grade": "BS"}})
    o = await spk(klien, kepala_admin, d, 300)
    r = await klien.post(f"/api/makloon-orders/{o['id']}/steps/1/issue-plan", headers=kepala_admin,
                         json={"warehouse_id": d["wh"], "roll_ids": [a["id"], bs["id"]]})
    assert r.status_code == 200, r.text
    rows = {x["roll_id"]: x for x in r.json()["plan"]["rolls"]}
    assert (rows[a["id"]]["asal"], rows[a["id"]]["grade"]) == ("saran", "A"), rows
    assert (rows[bs["id"]]["asal"], rows[bs["id"]]["grade"]) == ("tambahan", "BS"), rows


async def _terima(db, mko: str, rolls) -> dict:
    """Terima akhir langkah 1 lewat `receive_step` utuh; `rolls` = [(grade, panjang)]."""
    from services.makloon_order_service import receive_step
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    baris = [{"lot": f"LOT-GBF-{mko[-6:]}-{i}", "length": pj, "grade": g} for i, (g, pj) in enumerate(rolls)]
    with _filter_larik():
        await receive_step(mko, 1, {"actual_output_qty": sum(pj for _, pj in rolls),
                                    "output_warehouse_id": order["target_warehouse_id"], "rolls": baris},
                           actor_name="Uji GRG-BSK-FIX")
    return await db.makloon_orders.find_one({"id": mko}, {"_id": 0})


def _dua_langkah(d):
    """Greige → PFD (mitra B) → celup jadi (mitra C)."""
    return [{"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"],
             "output_product_id": d["p"]},
            {"stage_code": "celup", "process_type": "celup", "makloon_id": d["mC"], "contract_id": d["kC"],
             "output_product_id": d["v"]}]


async def test_I1_U4_target_langkah_berikutnya(db, klien, kepala_admin, rantai):
    """Greige 1.000 yd → PFD; hasil langkah 1 = roll A 900 + roll BS 50 = 950 yd.
    Mati (bawaan): bahan langkah 2 = 950 − 50 (BS) = 900 yd, penjelasan menyebut roll BS. Hidup: 950 yd (cara lama)."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["g"], qty=1000, unit="yard", steps=_dua_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    o = await _terima(db, o["id"], [("A", 900), ("BS", 50)])
    s1, s2 = o["steps"]
    assert s1["actual_output_qty"] == 950.0
    assert s2["input_qty"] == 900.0, s2["input_qty"]
    assert any("BS" in ln and "50" in ln for ln in s2["estimate"]["explain"]), s2["estimate"]["explain"]
    await _bs_lanjut(True)
    try:
        o = await buat_spk(klien, kepala_admin, d, material=d["g"], qty=1000, unit="yard", steps=_dua_langkah(d))
        await kirim(klien, kepala_admin, d, o["id"], 1)
        o = await _terima(db, o["id"], [("A", 900), ("BS", 50)])
        assert o["steps"][1]["input_qty"] == 950.0, o["steps"][1]["input_qty"]
    finally:
        await _bs_lanjut(None)


# ═══ I2 — penurunan nilai BS berhenti sesudah EFEK → Posting Gagal ═══════════════════════════════════════════════════
async def test_I2_U1_berhenti_sesudah_efek_tampil_dan_ulang(db, klien, kepala_admin, monkeypatch):
    """Roll BS 40 × 25.000 = 1.000.000. Proses mati di jurnal (sesudah EFEK): roll sudah 0, dokumen `pending`
    ber-`efek_pada`, tanpa jurnal → tampil di Posting Gagal; ulang dari panel → tepat satu jurnal 1.000.000."""
    from services import bs_nilai
    from services import gl_service as gl
    r = await roll_bsk(db, KSC, "BS", 40, 25_000.0)
    asli = gl.post_durable

    async def _mati(coll, *a, **kw):
        if coll == bs_nilai.COLL:
            raise RuntimeError("uji: proses mati sesudah EFEK")
        return await asli(coll, *a, **kw)
    monkeypatch.setattr(gl, "post_durable", _mati)
    ref = {"type": "uji_gbf", "id": uid("i2"), "number": "UJI-GBF-I2"}
    with pytest.raises(RuntimeError):
        await bs_nilai.turunkan_nilai([r["id"]], sumber="manual", ref=ref, actor=AKTOR_UJI, alasan="uji I2",
                                      hari_ini=HARI)
    monkeypatch.setattr(gl, "post_durable", asli)
    did = bs_nilai.id_penurunan(r["id"], "manual", ref["id"])
    doc = await db.bs_penurunan_nilai.find_one({"id": did}, {"_id": 0})
    assert (doc["status"], doc["gl_status"]) == ("pending", "pending") and doc.get("efek_pada"), doc
    assert (await db.inventory_rolls.find_one({"id": r["id"]}))["unit_cost"] == 0.0
    p = await klien.get(PANEL, headers=kepala_admin, params={"kind": "bs_penurunan_nilai"})
    assert p.status_code == 200, p.text
    assert any(x["id"] == did for x in p.json()["items"]), p.json()["items"]
    u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{did}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    js = await db.journal_entries.find({"source_type": "bs_penurunan_mutu", "source_id": did,
                                        "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(js) == 1 and round(sum(ln["debit"] for ln in js[0]["lines"]), 2) == 1_000_000.0
    assert (await db.bs_penurunan_nilai.find_one({"id": did}))["status"] == "done"
    u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{did}/retry", headers=kepala_admin)
    assert u.status_code == 404   # sudah selesai: tidak tampil lagi


# ═══ M1 — roll jadi karung: tag RFID dipensiunkan ════════════════════════════════════════════════════════════════════
async def test_M1_U1_karung_memensiunkan_tag(db):
    from pembantu_bsk import produk
    from services import bs_regrade
    jenis = await produk(db, "BS Kiloan GBF", base_unit="kg", grade="BS", bs_kiloan=True)
    a = await roll_bsk(db, KSC, "A", 60, 10_000.0)
    tid = await tag_aktif(db, a)
    await bs_regrade.turunkan_ke_bs(roll_ids=[a["id"]], hasil="karung", alasan="Belang parah di tengah roll",
                                    actor=AKTOR_UJI, kunci=uid("k"), karung=[{"berat_kg": 20, "product_id": jenis}],
                                    hari_ini=HARI)
    tag = await db.rfid_tags.find_one({"id": tid}, {"_id": 0})
    assert (tag["status"], tag["retire_reason"]) == ("retired", "bs_jadi_kiloan"), tag


# ═══ M3 — daftar kirim makloon terdaftar ber-PT ══════════════════════════════════════════════════════════════════════
def test_M3_U1_daftar_kirim_terdaftar():
    from entity_scope import SCOPED_COLLECTIONS, field_for
    assert "makloon_issue_plans" in SCOPED_COLLECTIONS and field_for("makloon_issue_plans") == "entity_id"


# ═══ M4 — pratinjau stok POS tanpa roll BS ═══════════════════════════════════════════════════════════════════════════
async def test_M4_U1_pratinjau_tanpa_bs(db, klien, kepala_admin):
    """Produk X: roll A 50 + roll BS 50 yd. Pesanan reguler 80 yd → dari stok 50 (roll A), backorder 80 − 50 = 30
    (dulu "tersedia 100, dari stok 80")."""
    from services.roll_service import rebuild_balance
    x = await produk_dua_grade(db, KSC)
    await rebuild_balance(x["product_id"], x["a"]["warehouse_id"], KSC)
    cus = await pelanggan_bs(db, KSC)
    r = await klien.post("/api/sales-orders/preview-allocation", headers={**kepala_admin, "X-Entity-Id": KSC},
                         json={"items": [{"product_id": x["product_id"], "quantity": 80, "unit": "yard"}],
                               "entity_id": KSC, "customer_id": cus["id"]})
    assert r.status_code == 200, r.text
    (ln,) = r.json()["lines"]
    assert (ln["own_available"], ln["breakdown"]["from_stock"], ln["breakdown"]["backorder"]) == (50.0, 50.0, 30.0), ln


# ═══ M5 — `required_grade` kiriman klien dibuang ═════════════════════════════════════════════════════════════════════
async def test_M5_U1_required_grade_klien_dibuang(db, klien, kepala_admin):
    """Pesanan reguler ber-`required_grade: "BS"` dari klien: (a) pilih roll BS → 409 GRADE_DITOLAK (R8 tetap
    berlaku); (b) mode jumlah 30 yd → yang dipesan roll A (30 yd), roll BS tidak tersentuh, baris tanpa
    `required_grade`."""
    h = {**kepala_admin, "X-Entity-Id": KSC}
    cus = await pelanggan_bs(db, KSC)
    x = await produk_dua_grade(db, KSC)
    pid, bs = x["product_id"], x["bs"]
    isi = {"customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC}
    r = await klien.post("/api/sales-orders", headers=h, json={**isi, "items": [{
        "product_id": pid, "quantity": 50, "unit": "yard", "purchase_mode": "roll", "required_grade": "BS",
        "roll_lines": [{"roll_id": bs["id"], "take_qty": 0}]}]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GRADE_DITOLAK", r.text
    r = await klien.post("/api/sales-orders", headers=h, json={**isi, "items": [{
        "product_id": pid, "quantity": 30, "unit": "yard", "required_grade": "BS"}]})
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert "required_grade" not in so["items"][0], so["items"][0]
    rb = await db.inventory_rolls.find_one({"id": bs["id"]}, {"_id": 0})
    assert rb["status"] == "available" and not rb.get("length_reservations") and not rb.get("reserved_ref"), rb
    ra = await db.inventory_rolls.find_one({"id": x["a"]["id"]}, {"_id": 0})
    dipegang = sum(float(z.get("qty") or 0) for z in ra.get("length_reservations") or []
                   if (z.get("ref") or {}).get("id") == so["id"])
    if (ra.get("reserved_ref") or {}).get("id") == so["id"]:
        dipegang += float(ra["length_remaining"])
    assert dipegang == 30.0, ra


# ═══ M8 — akun Penjualan BS terpisah dari Pendapatan penjualan ═══════════════════════════════════════════════════════
async def test_M8_U1_akun_terpisah(aplikasi, db):
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    assert ("penjualan.pendapatan", "penjualan.pendapatan_bs") in reg.AKUN_TERPISAH
    await gl.seed_default_coa()
    ents = [e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1})]
    assert KSC in ents, ents
    for eid in ents:
        assert await glm.account_for("penjualan.pendapatan", eid) != await glm.account_for(
            "penjualan.pendapatan_bs", eid), eid
    for key, kode in (("penjualan.pendapatan_bs", "4-1000"), ("penjualan.pendapatan", "4-1100")):
        with pytest.raises(ValueError) as exc:
            await glm.set_mapping(key, KSC, kode, "uji GRG-BSK-FIX menyatukan", AKTOR_UJI)
        assert "harus di akun berbeda" in str(exc.value)


# ═══ M9 — lokasi kerja pengguna ══════════════════════════════════════════════════════════════════════════════════════
async def test_M9_U1_lokasi_kerja(db, klien, kepala_admin, monkeypatch):
    """Lokasi kerja pengguna = gudang lain (pagar keras aktif) → Turunkan ke BS, Turunkan nilai, Ajukan hapus roll di
    gudang uji BSK = 403 tanpa tulisan; lokasi kerja = gudang roll → lolos (Turunkan nilai 200)."""
    from services import location_scope
    a = await roll_bsk(db, KSC, "A", 30, 10_000.0)
    bs = await roll_bsk(db, KSC, "BS", 30, 10_000.0)
    izin = {"gudang": ["wh_gbf_lain"]}

    async def _lokasi(_user):
        return list(izin["gudang"])
    monkeypatch.setattr(location_scope, "warehouse_ids_for", _lokasi)
    h = {**kepala_admin, "X-Entity-Id": KSC}
    for url, isi in (("/api/bs/turunkan", {"roll_ids": [a["id"]], "hasil": "roll"}),
                     ("/api/bs/turunkan-nilai", {"roll_ids": [bs["id"]]}),
                     ("/api/bs/penghapusan", {"roll_ids": [bs["id"]], "entity_id": KSC})):
        r = await klien.post(url, headers=h, json={**isi, "alasan": "Belang parah di tengah roll", "kunci": uid("k")})
        assert r.status_code == 403 and "di luar lokasi tugas Anda" in r.text, (url, r.text)
    ra, rb = (await db.inventory_rolls.find_one({"id": a["id"]}), await db.inventory_rolls.find_one({"id": bs["id"]}))
    assert (ra["grade"], ra["unit_cost"], rb["unit_cost"]) == ("A", 10_000.0, 10_000.0)
    assert "bs_hapus_id" not in rb
    izin["gudang"] = [bs["warehouse_id"]]
    r = await klien.post("/api/bs/turunkan-nilai", headers=h, json={"roll_ids": [bs["id"]], "kunci": uid("k"),
                                                                    "alasan": "Belang parah di tengah roll"})
    assert r.status_code == 200, r.text
