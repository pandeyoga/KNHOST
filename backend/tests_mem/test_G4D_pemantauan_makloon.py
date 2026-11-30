"""G4-D — pemantauan makloon + stok WIP di mitra (docs/superpowers/plans/2026-11-29-g4-d-pemantauan-makloon.md).

Sisa MK-4 sesudah G2-F: posisi per ARTIKEL lewat satu fungsi agregat (`agregat_posisi`, dipakai nanti MK-1/MK-5), riwayat
catatan progres + lampiran opsional, rantai artikel dengan posisi tiap mata rantai, dan kolom posisi/tenggat Tanya KN.
PT uji `ent_ksc`, admin seed. Fixture = disisipkan langsung (SPK di mitra + roll `subcon`, master produk/template); alur
= lewat API.
"""
import uuid

import pytest

from core_utils import now_iso
from test_G2F_stok_wip_mitra import (KANDA, KSC, hari_ini, posisi, rantai, tambah_hari)  # noqa: F401


def uid(awalan: str) -> str:
    return f"{awalan}_g4d_{uuid.uuid4().hex[:8]}"


async def spk_fix(db, d, *, nomor, mitra, nama_mitra, artikel, nama_artikel, produk_bahan, qty=300.0, tenggat="",
                  unit="kg", entity=KSC, kirim_hari_lalu=3, output_produk="", status="in_process"):
    """Fixture: SPK satu langkah di mitra + satu roll `subcon` (qty × Rp 1.000)."""
    import datetime as _dt
    mko = uid("mko")
    kirim = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=kirim_hari_lalu)).isoformat()
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": nomor, "entity_id": entity, "status": status, "line_code": "",
        "final_output_product_id": artikel, "final_output_name": nama_artikel, "timeline": [], "created_at": now_iso(),
        "steps": [{
            "seq": 1, "status": "issued", "issue_ref": f"{mko}:1", "issued_at": kirim, "makloon_id": mitra,
            "makloon_name": nama_mitra, "stage_label": "Tenun", "input_product_id": produk_bahan,
            "output_product_id": output_produk or artikel, "input_name": "Bahan uji", "input_unit": unit,
            "input_qty": qty, "output_unit": "yard", "expected_output_qty": qty * 5, "due_date": tenggat,
            "due_basis": "kontrak" if tenggat else ""}]})
    await db.inventory_rolls.insert_one({
        "id": uid("roll"), "roll_no": f"RS-{mko[-6:]}", "product_id": produk_bahan, "warehouse_id": d["wh"],
        "owner_entity_id": entity, "entity_id": entity, "unit": unit, "status": "subcon", "length_initial": qty,
        "length_remaining": qty, "unit_cost": 1000.0, "lot": f"LS-{mko[-6:]}", "created_at": now_iso(),
        "bucket_ref": {"type": "subcon", "id": f"{mko}:1", "mko_id": mko, "step": 1}})
    return mko


# ═══ Task 1 — posisi per artikel + fungsi agregat bersama ═════════════════════════════════════════════

async def test_G4D_T1_U1_per_artikel_menjumlah_sama_dengan_per_mitra_dan_baris(klien, kepala_admin, db, rantai):
    """Tiga SPK di mitra: artikel V (300 + 200 kg; satu lewat tenggat) dan artikel G (100 kg), dua mitra. Per artikel:
    V = 2 SPK, 500 kg, 2 roll, Rp 500.000, 1 lewat; G = 1 SPK, 100 kg, Rp 100.000. Σ per_artikel = Σ per_mitra = Σ baris."""
    d = rantai
    t = d["t"]
    mx, my = f"mX_g4d_{t}", f"mY_g4d_{t}"
    a = await spk_fix(db, d, nomor=f"G4DU1A-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", artikel=d["v"],
                      nama_artikel="Artikel V", produk_bahan=d["y"], tenggat=tambah_hari(hari_ini(), -1))
    b = await spk_fix(db, d, nomor=f"G4DU1B-{t}", mitra=my, nama_mitra=f"Mitra Y {t}", artikel=d["v"],
                      nama_artikel="Artikel V", produk_bahan=d["y"], qty=200.0)
    c = await spk_fix(db, d, nomor=f"G4DU1C-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", artikel=d["g"],
                      nama_artikel="Artikel G", produk_bahan=d["y"], qty=100.0)
    j = await posisi(klien, kepala_admin, q="G4DU1")
    assert {x["mko_id"] for x in j["items"]} == {a, b, c}
    per = {p["artikel_id"]: p for p in j["per_artikel"]}
    assert set(per) == {d["v"], d["g"]}
    pv, pg = per[d["v"]], per[d["g"]]
    assert (pv["artikel_nama"], pv["spk"], pv["sisa"], pv["sisa_roll"], pv["nilai_di_mitra"], pv["lewat"]) == (
        "Artikel V", 2, [{"unit": "kg", "qty": 500.0}], 2, 500_000.0, 1), pv
    assert (pg["spk"], pg["sisa"], pg["sisa_roll"], pg["nilai_di_mitra"], pg["lewat"]) == (
        1, [{"unit": "kg", "qty": 100.0}], 1, 100_000.0, 0), pg
    # nilai tertinggi dulu (izin nilai ada) — V sebelum G
    assert [p["artikel_id"] for p in j["per_artikel"]] == [d["v"], d["g"]]
    for kolom in ("spk", "sisa_roll", "nilai_di_mitra", "lewat"):
        assert round(sum(p[kolom] for p in j["per_artikel"]), 2) == round(sum(m[kolom] for m in j["per_mitra"]), 2), kolom
    assert sum(p["baris"] for p in j["per_artikel"]) == j["total"] == 3
    # baris membawa artikel & produk keluaran (bahan MK-1/MK-5)
    (rb,) = [x for x in j["items"] if x["mko_id"] == c]
    assert (rb["artikel_id"], rb["artikel_nama"], rb["output_product_id"], rb["input_product_id"]) == (
        d["g"], "Artikel G", d["g"], d["y"])


async def test_G4D_T1_U2_saring_per_artikel(klien, kepala_admin, db, rantai):
    d = rantai
    t = d["t"]
    a = await spk_fix(db, d, nomor=f"G4DU2A-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["v"],
                      nama_artikel="Artikel V", produk_bahan=d["y"])
    b = await spk_fix(db, d, nomor=f"G4DU2B-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["g"],
                      nama_artikel="Artikel G", produk_bahan=d["y"])
    j = await posisi(klien, kepala_admin, q="G4DU2", artikel=d["g"])
    assert [x["mko_id"] for x in j["items"]] == [b] and j["ringkasan"]["baris"] == 1
    assert [p["artikel_id"] for p in j["per_artikel"]] == [d["g"]]
    assert a not in [x["mko_id"] for x in j["items"]]
    kosong = await posisi(klien, kepala_admin, q="G4DU2", artikel="tidak-ada")
    assert kosong["items"] == [] and kosong["per_artikel"] == []


async def test_G4D_T1_U3_tanpa_izin_nilai_dan_agregat_murni(klien, kepala_admin, db, rantai, akun, sesi,
                                                           peran_tanpa_acuan):
    """Tanpa `costing.view`: nilai per artikel `None`, urutan kelompok = nama (tidak membocorkan peringkat nilai).
    `agregat_posisi` murni: kunci asing → ValueError; kunci `tahap` mengelompokkan per label tahap; baris tanpa artikel
    → kelompok "Tanpa artikel"."""
    d = rantai
    t = d["t"]
    await spk_fix(db, d, nomor=f"G4DU3A-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["v"],
                  nama_artikel="Zeta", produk_bahan=d["y"], qty=900.0)
    await spk_fix(db, d, nomor=f"G4DU3B-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["g"],
                  nama_artikel="Alfa", produk_bahan=d["y"], qty=10.0)
    lihat = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau Artikel G4D")
    h = await sesi(await akun(lihat))
    j = await posisi(klien, h, q="G4DU3")
    assert j["nilai_terlihat"] is False
    assert [p["artikel_nama"] for p in j["per_artikel"]] == ["Alfa", "Zeta"]
    assert all(p["nilai_di_mitra"] is None for p in j["per_artikel"])
    assert {p["sisa"][0]["qty"] for p in j["per_artikel"]} == {900.0, 10.0}   # qty tetap terlihat

    from services.makloon_wip_service import agregat_posisi
    baris = [{"mko_id": "a", "artikel_id": "", "artikel_nama": "", "stage_label": "Tenun", "makloon_id": "m",
              "makloon_name": "M", "input_unit": "kg", "sisa_qty": 5.0, "sisa_roll": 1, "nilai_di_mitra": 50.0,
              "status_tenggat": "lewat"},
             {"mko_id": "b", "artikel_id": "x", "artikel_nama": "X", "stage_label": "Celup", "makloon_id": "m",
              "makloon_name": "M", "input_unit": "yard", "sisa_qty": 7.0, "sisa_roll": 2, "nilai_di_mitra": 70.0,
              "status_tenggat": "aman"}]
    with pytest.raises(ValueError):
        agregat_posisi(baris, "bukan-kunci")
    art = {p["kunci_nama"]: p for p in agregat_posisi(baris, "artikel")}
    assert set(art) == {"Tanpa artikel", "X"} and art["Tanpa artikel"]["lewat"] == 1
    tahap = {p["kunci_nama"]: p["sisa_roll"] for p in agregat_posisi(baris, "tahap")}
    assert tahap == {"Tenun": 1, "Celup": 2}
    mitra = agregat_posisi(baris, "mitra")
    assert len(mitra) == 1 and mitra[0]["sisa"] == [{"unit": "kg", "qty": 5.0}, {"unit": "yard", "qty": 7.0}] \
        and mitra[0]["nilai_di_mitra"] == 120.0 and mitra[0]["spk"] == 2
