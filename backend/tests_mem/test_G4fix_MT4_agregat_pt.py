"""Perbaikan tinjauan akhir G4 — Makloon M-2: antarmuka `agregat_posisi` untuk rekonsiliasi per PT (MK-1, G6-A).

Dulu docstring/rencana menyatakan Σ `nilai_di_mitra` agregat "SAMA dengan Σ saldo 1-1350 per PT" dan `KUNCI_AGREGAT` tanpa
kunci PT. Kenyataannya baris posisi hanya memuat roll `subcon` yang TERIKAT langkah berjalan (`steps.status = issued`, SPK
berstatus `STATUS_SPK_DI_MITRA`), sedangkan `buku_besar_wip` menghitung SEMUA roll `subcon` milik PT + jasa murni tertunda.
G6-A yang mengikuti kontrak lama akan melaporkan selisih palsu sebesar jasa tertunda dan tidak melihat roll yatim.

Kontrak sekarang (dikunci uji ini):
  U1  kunci `pt` (= `entity_id` baris) mengelompokkan per PT; Σ per PT = Σ baris; kunci `spk` (pemakai G5-D) tetap.
  U2  hubungan yang dinyatakan: `buku_besar_wip.nilai_di_mitra + jasa_murni_tertunda − Σ agregat pt.nilai_di_mitra`
      = nilai roll `subcon` yatim (tidak terikat langkah berjalan) + jasa murni tertunda — itu bahan rekonsiliasi MK-1.

Hitung tangan (PT uji khusus `ent_g4mt4` supaya roll modul lain tidak ikut): SPK A di mitra 300 kg × Rp 1.000 = 300.000;
SPK B (batal, bahan masih di mitra) 100 kg = 100.000; roll `subcon` yatim 50 kg × 1.000 = 50.000; jasa murni tertunda
20.000 → buku besar nilai di mitra 450.000 + 20.000; agregat PT 400.000; selisih 70.000 = 50.000 + 20.000.
"""
import pytest

pytestmark = pytest.mark.anyio

from core_utils import now_iso  # noqa: E402
from test_G2F_stok_wip_mitra import rantai  # noqa: F401,E402
from test_G4D_pemantauan_makloon import spk_fix  # noqa: E402

PT = "ent_g4mt4"


async def test_MT4_U1_kunci_pt_dan_spk(db, rantai):  # noqa: F811
    from services.makloon_wip_service import KUNCI_AGREGAT, agregat_posisi
    assert "pt" in KUNCI_AGREGAT and "spk" in KUNCI_AGREGAT
    baris = [{"mko_id": "a", "mko_number": "A", "entity_id": "ent_ksc", "input_unit": "kg", "sisa_qty": 3, "sisa_roll": 1,
              "nilai_di_mitra": 30.0},
             {"mko_id": "b", "mko_number": "B", "entity_id": "ent_ksc", "input_unit": "kg", "sisa_qty": 2, "sisa_roll": 1,
              "nilai_di_mitra": 20.0},
             {"mko_id": "c", "mko_number": "C", "entity_id": "ent_kanda", "input_unit": "kg", "sisa_qty": 5, "sisa_roll": 2,
              "nilai_di_mitra": 70.0, "status_tenggat": "lewat"}]
    pt = {p["kunci_id"]: p for p in agregat_posisi(baris, "pt")}
    assert set(pt) == {"ent_ksc", "ent_kanda"}
    assert (pt["ent_ksc"]["spk"], pt["ent_ksc"]["nilai_di_mitra"], pt["ent_ksc"]["sisa"]) == (2, 50.0, [{"unit": "kg", "qty": 5.0}])
    assert (pt["ent_kanda"]["spk"], pt["ent_kanda"]["lewat"], pt["ent_kanda"]["entity_id"]) == (1, 1, "ent_kanda")
    assert sum(p["nilai_di_mitra"] for p in pt.values()) == sum(r["nilai_di_mitra"] for r in baris)
    assert [p["kunci_id"] for p in agregat_posisi(baris, "spk")] == ["c", "a", "b"]   # pemakai G5-D tetap


async def test_MT4_U2_hubungan_dengan_buku_besar_wip(db, rantai):  # noqa: F811
    from services.makloon_wip_service import agregat_posisi, buku_besar_wip, posisi_di_mitra
    d = rantai
    t = d["t"]
    await spk_fix(db, d, nomor=f"G4MT4A-{t}", mitra=f"mX_g4mt4_{t}", nama_mitra="Mitra X", artikel=d["v"],
                  nama_artikel="Artikel V", produk_bahan=d["y"], qty=300.0, entity=PT)
    await spk_fix(db, d, nomor=f"G4MT4B-{t}", mitra=f"mX_g4mt4_{t}", nama_mitra="Mitra X", artikel=d["v"],
                  nama_artikel="Artikel V", produk_bahan=d["y"], qty=100.0, entity=PT, status="cancelled")
    await db.inventory_rolls.insert_one({   # roll yatim: bucket langkah yang tidak (lagi) berjalan
        "id": f"roll_g4mt4_yatim_{t}", "roll_no": "RY-1", "product_id": d["y"], "warehouse_id": d["wh"],
        "owner_entity_id": PT, "entity_id": PT, "unit": "kg", "status": "subcon", "length_initial": 50.0,
        "length_remaining": 50.0, "unit_cost": 1000.0, "lot": "LY-1", "created_at": now_iso(),
        "bucket_ref": {"type": "subcon", "id": "mko_tidak_ada:1", "mko_id": "mko_tidak_ada", "step": 1}})
    await db.makloon_orders.insert_one({"id": f"mko_g4mt4_jasa_{t}", "mko_number": f"G4MT4J-{t}", "entity_id": PT,
                                        "status": "completed", "service_absorption_pending": 20_000.0, "steps": [],
                                        "timeline": [], "created_at": now_iso()})
    j = await posisi_di_mitra({"entity_id": PT}, nilai_terlihat=True)
    (pt,) = agregat_posisi(j["items"], "pt")
    (bb,) = await buku_besar_wip([PT])
    assert (pt["kunci_id"], pt["spk"], pt["nilai_di_mitra"]) == (PT, 2, 400_000.0)
    assert (bb["nilai_di_mitra"], bb["jasa_murni_tertunda"]) == (450_000.0, 20_000.0)
    yatim_dan_tertunda = 50_000.0 + 20_000.0
    assert round(bb["nilai_di_mitra"] + bb["jasa_murni_tertunda"] - pt["nilai_di_mitra"], 2) == yatim_dan_tertunda


async def test_MT4_U3_pernyataan_docstring_tidak_lagi_menyamakan_dengan_saldo():
    from services import makloon_wip_service as wip
    teks = wip.agregat_posisi.__doc__
    assert "SAMA dengan Σ saldo" not in teks and "buku_besar_wip" in teks and "yatim" in teks
