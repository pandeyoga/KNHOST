"""Perbaikan tinjauan akhir G4 — Makloon M-3: Tanya KN (`makloon_status` → daftar `makloon_orders`) menyertakan SPK BATAL
yang bahannya masih di mitra, sama dengan layar Stok di Mitra (`makloon_wip_service.STATUS_SPK_DI_MITRA` + langkah
`issued`). Dulu `$nin: [completed, cancelled]` → pertanyaan "barang apa saja di mitra?" melewatkan stok itu.

Fixture: SPK berjalan, SPK batal dengan langkah masih `issued` (+ roll subcon), SPK batal yang bahannya sudah kembali
(langkah `returned`), SPK selesai. Hanya dua yang pertama ikut; posisi SPK batal = "Dibatalkan — bahan masih di mitra".
"""
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.anyio

from test_G2F_stok_wip_mitra import KSC, rantai  # noqa: F401,E402
from test_G4D_pemantauan_makloon import spk_fix  # noqa: E402


async def test_MT5_U1_spk_batal_bahan_di_mitra_ikut(db, rantai):  # noqa: F811
    from services import ai_tools
    d = rantai
    t = d["t"]
    umum = dict(mitra=f"mT5_{t}", nama_mitra=f"Penenun T5 {t}", artikel=d["g"], nama_artikel="Greige T5",
                produk_bahan=d["y"])
    await spk_fix(db, d, nomor=f"G4MT5A-{t}", **umum)
    await spk_fix(db, d, nomor=f"G4MT5B-{t}", status="cancelled", **umum)
    kembali = await spk_fix(db, d, nomor=f"G4MT5R-{t}", status="cancelled", **umum)
    await db.makloon_orders.update_one({"id": kembali}, {"$set": {"steps.0.status": "returned",
                                                                  "material_at_partner": False}})
    await spk_fix(db, d, nomor=f"G4MT5S-{t}", status="completed", **umum)
    user = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    ctx = SimpleNamespace(allowed_entity_ids=[KSC], active_entity_id=KSC, is_cross_entity=False,
                          can_view_combined=False, view_all=False)
    out = await ai_tools.list_records({"record_type": "makloon_orders", "period": None, "filters": [], "limit": 200},
                                      user, ctx)
    baris = {r["number"]: r for r in out["rows"] if r["number"].startswith("G4MT5")}
    assert set(baris) == {f"G4MT5A-{t}", f"G4MT5B-{t}"}, sorted(baris)
    assert baris[f"G4MT5B-{t}"]["posisi"] == "Dibatalkan — bahan masih di mitra"
    assert baris[f"G4MT5B-{t}"]["status"] == "cancelled"
    assert "mitra" in out["title"].lower()
