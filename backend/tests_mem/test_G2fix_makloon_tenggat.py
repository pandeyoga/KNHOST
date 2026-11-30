"""G2-fix (tinjauan akhir G2, makloon I2) — tenggat langkah tidak boleh memutus saga kirim bahan ke mitra.

G2-F memasang tenggat (`makloon_wip_service.pasang_tenggat` → `makloon_order_service.lead_time_maps`, dua kueri) SESUDAH
roll pindah ke mitra dan SEBELUM tulisan CAS SPK. Bacaan lead time gagal (galat DB sesaat, data kontrak rusak) → 500
dengan roll sudah `subcon`, langkah tetap `pending`, kunci saga tertinggal, tanpa jurnal — kelas cacat stok ↔ buku yang
ditutup PK-18. Kini peta lead time dibaca SEBELUM klaim saga dan kegagalannya hanya mengosongkan tenggat (+ catatan di
Riwayat SPK); saga selesai utuh: roll di mitra, langkah `issued`, kunci dilepas, jurnal kirim terbit.

Fixture & alur = `test_G2F_stok_wip_mitra` (SPK benang 100 kg @ Rp40.000 → tiga langkah, kirim lewat API).
"""
import pytest

from tests_mem.test_G2F_stok_wip_mitra import (  # noqa: F401 — fixture modul ikut terdaftar di sini
    KSC, buat_spk, langkah_ke, rantai, tiga_langkah)


async def test_G2fix_M_I2_galat_bacaan_tenggat_tidak_memutus_saga(klien, kepala_admin, db, rantai, monkeypatch):
    from services import makloon_order_service as mos
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100.0, steps=tiga_langkah(d))

    async def rusak(_orders):
        raise RuntimeError("galat DB sesaat (uji)")
    monkeypatch.setattr(mos, "lead_time_maps", rusak)
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin,
                         json={"step_seq": 1, "from_warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    doc = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    s1 = langkah_ke(doc, 1)
    assert s1["status"] == "issued" and not doc.get("saga_lock"), (s1["status"], doc.get("saga_lock"))
    assert (s1.get("due_date"), s1.get("due_basis")) == ("", ""), s1
    assert s1["gl_status"] == "posted" and s1.get("journal_entry_id"), s1
    rolls = await db.inventory_rolls.find({"bucket_ref.mko_id": o["id"]}, {"_id": 0, "status": 1}).to_list(None)
    assert rolls and all(x["status"] == "subcon" for x in rolls), rolls
    assert any(t.get("event") == "due_unread" and "tenggat" in (t.get("note") or "").lower()
               for t in doc.get("timeline") or []), doc.get("timeline")
    assert round(float(s1["material_value"]), 2) == 4_000_000.0   # 100 kg × Rp40.000 = Dr 1-1350 kirim
