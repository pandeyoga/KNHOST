"""G5-D T5 — Perkiraan Hasil Jadi: stok · di mitra / SPK berjalan · PO bahan belum datang, terpisah (O12-2) + HPP per
satuan jadi hanya bagi pemegang `nominal.harga_pokok` (O12-4) + izin `makloon_estimate.view`.

Rute Jadi Lurik: tenun (benang kg → greige yd, aturan tahap 3 %) → PFD (kontrak 2 %) → celup (kontrak 4 %); greige, PFD,
jadi GSM 120 × 1,5 m = 0,164592 kg/yd. Faktor ke jadi (hitungan tangan):
  benang: 0,97 ÷ 0,164592 × 0,98 × 0,96 = 5,544512 yd/kg  · greige: 0,98 × 0,96 = 0,9408 · PFD: 0,96 · jadi: 1.
Fixture: stok benang 1.000 kg (Rp 40.000/kg), greige 500 yd (Rp 12.000), jadi 100 yd (Rp 20.000); PO greige 300 yd
terbuka (Rp 11.000/yd); SPK celup 200 yd PFD sudah dikirim ke Pencelup (alur API) → estimasi 192 yd jadi.
  Stok: 1.000 × 5,544512 = 5.544,51 · 500 × 0,9408 = 470,4 · 100 → jumlah 6.114,91 yd.
  Di mitra: 192 yd. PO: 300 × 0,9408 = 282,24 yd.
  HPP greige stok: (6.000.000 + jasa PFD 490 yd × 1.000 + celup 470,4 yd × 1.000) ÷ 470,4 = 14.796,77 per yd.
"""
import pytest

from core_utils import now_iso
from g5d_bantu import KG_YD, KSC, aturan, buat_rantai, buat_spk, dekat, roll, rute_jadi, uid

F_BENANG = 0.97 / KG_YD * 0.98 * 0.96


@pytest.fixture(scope="module")
async def rantai(db, klien, kepala_admin):
    d = await buat_rantai(db)
    await rute_jadi(klien, kepala_admin, d)
    await aturan(klien, kepala_admin, stage_code="tenun", susut_pct=3)
    await roll(db, d, d["y"], 1000, unit_cost=40_000)
    await roll(db, d, d["g"], 500, unit="yard", unit_cost=12_000)
    await roll(db, d, d["v"], 100, unit="yard", unit_cost=20_000)
    d["po"] = uid("po")
    await db.purchase_orders.insert_one({
        "id": d["po"], "po_number": f"KSC/PO-G5D-{d['t']}", "entity_id": KSC, "status": "approved",
        "warehouse_id": d["wh"], "expected_delivery_date": "2026-12-20", "created_at": now_iso(),
        "items": [{"product_id": d["g"], "quantity": 300, "quantity_base": 300, "unit": "yard", "unit_price": 11_000,
                   "received_qty": 0}]})
    spk = await buat_spk(klien, kepala_admin, d, material=d["p"], qty=200, unit="yard", steps=[
        {"stage_code": "celup", "process_type": "celup", "makloon_id": d["mC"], "contract_id": d["kC"],
         "output_product_id": d["v"]}])
    r = await klien.post(f"/api/makloon-orders/{spk['id']}/issue", headers=kepala_admin,
                         json={"step_seq": 1, "from_warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    d["spk"] = spk
    return d


async def test_G5D_T5_U1_tiga_sumber_terpisah_hitungan_tangan(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.get("/api/makloon-perkiraan", headers=kepala_admin, params={"product_id": d["v"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ready"] and j["rute"]["name"] == "Benang sampai jadi G5D"
    fak = {s["product_id"]: s["faktor"] for s in j["simpul"]}
    assert dekat(fak[d["y"]], F_BENANG, 1e-5) and fak[d["g"]] == 0.9408 and fak[d["p"]] == 0.96 and fak[d["v"]] == 1
    stok = {b["product_id"]: b for b in j["sumber"]["stok"]}
    assert set(stok) == {d["y"], d["g"], d["v"]}                  # PFD dikirim ke mitra → tidak tersedia
    assert dekat(stok[d["y"]]["estimasi_jadi"], 1000 * F_BENANG) and stok[d["g"]]["estimasi_jadi"] == 470.4
    assert stok[d["v"]]["estimasi_jadi"] == 100
    mitra = j["sumber"]["di_mitra"]
    assert len(mitra) == 1 and mitra[0]["number"] == d["spk"]["mko_number"] and mitra[0]["estimasi_jadi"] == 192
    assert mitra[0]["di_mitra"] == [{"unit": "yard", "qty": 200.0}] and "Pencelup" in mitra[0]["posisi"]
    po = j["sumber"]["po"]
    assert [(b["number"], b["qty"], b["estimasi_jadi"]) for b in po] == [(f"KSC/PO-G5D-{d['t']}", 300, 282.24)]
    assert dekat(j["total"]["stok"], 1000 * F_BENANG + 470.4 + 100) and j["total"]["di_mitra"] == 192
    assert j["total"]["po"] == 282.24
    # Langkah membawa asal susut (aturan hasil / kontrak) — satu penyelesai dengan SPK.
    assert [lg["sumber_susut"].split(" ")[0] for lg in j["langkah"]] == ["aturan", "kontrak", "kontrak"]


async def test_G5D_T5_U2_hpp_per_satuan_jadi_tersamar_tanpa_harga_pokok(klien, kepala_admin, akun, sesi,
                                                                       peran_tanpa_acuan, rantai):
    d = rantai
    r = await klien.get("/api/makloon-perkiraan", headers=kepala_admin, params={"product_id": d["v"]})
    stok = {b["product_id"]: b for b in r.json()["sumber"]["stok"]}
    assert stok[d["v"]]["hpp_per_unit"] == 20_000
    assert dekat(stok[d["g"]]["hpp_per_unit"], (6_000_000 + 490 * 1000 + 470.4 * 1000) / 470.4)
    assert r.json()["sumber"]["po"][0]["nilai_bahan"] == 3_300_000
    rid = await peran_tanpa_acuan({"makloon_estimate": ["view"]}, label="Perkiraan Tanpa Pokok G5D")
    h = await sesi(await akun(rid))
    r = await klien.get("/api/makloon-perkiraan", headers=h, params={"product_id": d["v"]})
    assert r.status_code == 200, r.text
    j = r.json()
    for b in [x for v in j["sumber"].values() for x in v]:
        assert b["hpp_per_unit"] in ("••••", None) and b["nilai_bahan"] in ("••••", None), b
        assert isinstance(b["estimasi_jadi"], (int, float))                   # qty tetap terlihat (M36 a)
    assert j["hpp"]["semua"]["hpp_rata"] == "••••"
    jadi = next(b for b in j["sumber"]["stok"] if b["product_id"] == d["v"])
    assert jadi["hpp_per_unit"] == jadi["nilai_bahan"] == jadi["hpp_total"] == "••••" and jadi["estimasi_jadi"] == 100
    assert r.headers.get("X-KN-Nominal-Hidden")


async def test_G5D_T5_U3_izin_bukan_nama_peran(klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, rantai):
    d = rantai
    boleh = await peran_tanpa_acuan({"makloon_estimate": ["view"]}, label="Perkiraan G5D")
    tidak = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="SPK Saja G5D")
    for rid, kode in ((boleh, 200), (tidak, 403), (await peran_manajer_kosong(), 403)):
        h = await sesi(await akun(rid))
        r = await klien.get("/api/makloon-perkiraan", headers=h, params={"product_id": d["v"]})
        assert r.status_code == kode, (rid, r.text)
        r = await klien.get("/api/makloon-perkiraan/dari-bahan", headers=h, params={"product_id": d["g"]})
        assert r.status_code == kode, (rid, r.text)


async def test_G5D_T5_U4_dari_bahan_ke_artikel_jadi(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.get("/api/makloon-perkiraan/dari-bahan", headers=kepala_admin, params={"product_id": d["g"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["qty_bahan"] == 500 and j["bahan"]["tahap"] == "Greige"
    assert [(x["product_id"], x["faktor"], x["estimasi_jadi"], x["langkah"]) for x in j["items"]] == [
        (d["v"], 0.9408, 470.4, 2)]
    r = await klien.get("/api/makloon-perkiraan/dari-bahan", headers=kepala_admin,
                        params={"product_id": d["y"], "qty": 100})
    assert dekat(r.json()["items"][0]["estimasi_jadi"], 100 * F_BENANG)


async def test_G5D_T5_U5_artikel_tanpa_rute(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.get("/api/makloon-perkiraan", headers=kepala_admin, params={"product_id": d["g2"]})
    assert r.status_code == 200, r.text
    assert r.json()["ready"] is False and "belum punya rute" in r.json()["reason"]


# ═══ Task 6 — Tanya KN memakai fungsi perkiraan yang sama ═══════════════════════════════════════════════════════════

def _ctx():
    from types import SimpleNamespace
    return SimpleNamespace(allowed_entity_ids=[KSC], active_entity_id=KSC, is_cross_entity=False,
                           can_view_combined=False, view_all=False)


async def test_G5D_T6_U1_tanya_kn_perkiraan_sama_dengan_layar(klien, kepala_admin, db, akun, peran_tanpa_acuan,
                                                              rantai):
    """`list_records(makloon_perkiraan)` = baris layanan perkiraan (sumber, bahan, qty, faktor, perkiraan jadi), tanpa
    kolom Rupiah; tanpa saringan produk → pesan jelas; peran tanpa `makloon_estimate.view` → ditolak."""
    from services import ai_tools
    from services import analytics_engine as engine
    from services import makloon_perkiraan_service as mp
    d = rantai
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    args = {"record_type": "makloon_perkiraan", "period": None, "limit": 50,
            "filters": [{"dimension": "product", "op": "in", "values": [d["v"]]}]}
    out = await ai_tools.list_records(args, admin, _ctx())
    assert not any(c.get("unit") == "idr" for c in out["columns"]), out["columns"]
    layar = await mp.perkiraan_jadi(d["v"], entity_id=KSC)
    harap = [(mp.SUMBER[k], b["name"], b["estimasi_jadi"]) for k in mp.SUMBER for b in layar["sumber"][k]]
    dapat = [(r["source"], r["material"], r["estimate"]) for r in out["rows"] if r["source"] != "Jumlah"]
    assert dapat == harap
    assert [r["estimate"] for r in out["rows"] if r["source"] == "Jumlah"] == [layar["total"]["semua"]]
    with pytest.raises(engine.AnalyticsError) as e:
        await ai_tools.list_records({**args, "filters": []}, admin, _ctx())
    assert "produk" in str(e.value)
    rid = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="SPK Saja Tanya G5D")
    with pytest.raises(engine.AnalyticsError):
        await ai_tools.list_records(args, await akun(rid), _ctx())
