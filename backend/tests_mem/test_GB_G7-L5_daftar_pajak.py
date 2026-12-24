"""G7-L5 — daftar Faktur Pajak Keluaran & Masukan berhalaman dari server (hanya tampilan).

Yang dijaga: tanpa `page` jawabannya tetap array seperti dulu; dengan `page` isinya sama, jumlah per status (`counts`)
sama dengan isi daftar pada jenis & pencarian yang sama, dan cakupan PT tetap berlaku.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


def _faktur(i: int, status: str, entity: str = KSC, **beda):
    return {"id": f"fkt_gl5_{entity}_{i}", "number": f"FKT-GL5-{i:03d}", "status": status, "entity_id": entity,
            "customer_name": f"Toko {i}", "order_number": f"SO-GL5-{i:03d}", "nsfp": "",
            "created_at": f"2026-11-{i:02d}T00:00:00+00:00", **beda}


async def test_faktur_keluaran_berhalaman(klien, db, kepala_admin):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    await db.tax_invoices.insert_many(
        [_faktur(i, "draf" if i <= 3 else "normal") for i in range(1, 8)]
        + [_faktur(8, "draf", doc_kind="retur"), _faktur(9, "normal", entity=KANDA)])

    polos = (await klien.get("/api/tax-invoices", headers=kepala)).json()
    assert isinstance(polos, list) and len(polos) == 8                      # pemakai lama: array, PT aktif saja

    r = (await klien.get("/api/tax-invoices", headers=kepala, params={"page": 1, "page_size": 5, "doc_kind": "faktur"})).json()
    assert (len(r["items"]), r["total"], r["has_more"]) == (5, 7, True)
    assert r["counts"] == {"draf": 3, "normal": 4}
    assert r["items"][0]["number"] == "FKT-GL5-007"                          # terbaru dulu, sama dengan daftar lama

    r = (await klien.get("/api/tax-invoices", headers=kepala,
                         params={"page": 1, "doc_kind": "faktur", "status": "draf"})).json()
    assert r["total"] == r["counts"]["draf"] == 3                            # angka di pilihan status = isi daftar
    r = (await klien.get("/api/tax-invoices", headers=kepala, params={"page": 1, "q": "toko 5"})).json()
    assert [x["number"] for x in r["items"]] == ["FKT-GL5-005"] and r["counts"] == {"normal": 1}


async def test_faktur_masukan_berhalaman(klien, db, kepala_admin):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    await db.tax_invoices_in.insert_many([
        {"id": f"fpm_gl5_{i}", "number": f"FPM-GL5-{i}", "status": "cancelled" if i == 3 else "recorded", "entity_id": KSC,
         "nsfp": f"010000261234567{i}", "supplier_name": "PT Benang", "period": "2026-11" if i < 3 else "2026-12",
         "ppn_amount": 1000 * i, "created_at": f"2026-11-0{i}T00:00:00+00:00"} for i in (1, 2, 3)])
    polos = (await klien.get("/api/input-tax-invoices", headers=kepala)).json()
    assert isinstance(polos, list) and len(polos) == 3
    r = (await klien.get("/api/input-tax-invoices", headers=kepala, params={"page": 1})).json()
    assert r["total"] == 3 and r["counts"] == {"recorded": 2, "cancelled": 1}
    assert r["items"][0]["nsfp_display"]                                     # bentuk baris sama dengan daftar lama
    r = (await klien.get("/api/input-tax-invoices", headers=kepala, params={"page": 1, "period": "2026-11", "q": "FPM-GL5-2"})).json()
    assert [x["id"] for x in r["items"]] == ["fpm_gl5_2"]
