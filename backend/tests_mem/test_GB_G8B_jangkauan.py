"""G8-B — obrolan sebuah dokumen terbuka bagi akun yang bisa membuka dokumennya lewat pintunya sendiri, dan HANYA bagi mereka.

Setiap jenis dokumen × peran × jangkauan akun (PT yang ditugaskan / di luar tugas / PT lain yang sedang tidak dipilih, gudang
tempat kerja / gudang lain, milik sendiri / milik orang lain, kiriman yang ditugaskan) ditanyakan ke obrolan DAN ke pintu
dokumennya, lalu dibandingkan dua arah."""
from __future__ import annotations

import pytest

import doc_status_registry as kamus
from permissions_config import DEFAULT_PERMISSIONS
from services import dokumen_kerja as dk
from services.doc_refs_service import DOC_TYPES

pytestmark = pytest.mark.anyio
A, B, C = "ent_ksc", "ent_kanda", "ent_g8b_c"          # dipilih di layar, ditugaskan tetapi tidak dipilih, di luar tugas
WH, LAIN = "wh_g8j_a", "wh_g8j_b"                      # tempat kerja, gudang lain
SEMUA = sorted(set(kamus.JENIS) | set(DOC_TYPES))
#: ragam dokumen → (PT, gudang, milik akun yang membuka, ditugaskan kepadanya sebagai sopir)
RAGAM = {"dekat": (A, WH, False, False), "milik": (A, WH, True, False), "gudang_lain": (A, LAIN, False, False), "pt_lain": (B, WH, False, False),
         "luar": (C, WH, False, False), "luar_jauh": (C, LAIN, False, False), "luar_milik": (C, LAIN, True, False), "antar": (C, LAIN, False, True)}
PEMILIK = ("created_by_id", "created_by", "requested_by_id", "sales_id", "owner_id", "assigned_to", "user_id")
#: Jenis yang bisa ditugaskan ke sopir.
DIANTAR = {"shipment", "logistics_delivery", "perjalanan_kirim", "biaya_kirim"}
#: Pintu berupa daftar: dokumennya terbuka bila tampil di daftar itu.
DAFTAR = {"grn", "picking_task", "payment_plan", "cash_transaction", "visit_plan"}
SENIN = "2026-12-21"


def _dok(j: str, r: str) -> dict:
    pt, wh, _, _ = RAGAM[r]
    n = f"{{}}_{r}"
    isi = {"id": f"x_{j}_{r}", "number": f"NO-{j}-{r}", "entity_id": pt, "status": "draft", "lines": [{"roll_id": n.format("roll")}],
           "items": [{"roll_id": n.format("roll")}], "warehouse_id": wh, "from_warehouse_id": wh, "source_warehouse_id": wh,
           "pair_id": n.format(f"p_{j}"), "return_pair_id": n.format(f"p_{j}"), "customer_id": n.format("c"), "order_id": n.format("x_sales_order"),
           "created_at": "2026-12-20T00:00:00+00:00", **{k: "orang_lain" for k in PEMILIK}}
    if j in kamus.JENIS:
        isi |= kamus.JENIS[j]["saring"]
    return isi | {
        "sales_return": {"status": "approved"}, "doc_amendment": {"doc_type": "sales_order", "doc_id": n.format("x_sales_order")},
        "grn": {"po_id": n.format("x_purchase_order"), "status": "created"}, "picking_task": {"status": "created"},
        "inspection": {"task_id": n.format("x_grn")}, "logistics_delivery": {"shipment_ids": [n.format("x_shipment")], "mode": "own_fleet"},
        "visit_plan": {"date": SENIN, "status": "rencana"}, "cash_transaction": {"status": "posted"},
        "interco_transaction": {"role": "seller"}, "interco_return": {"role": "returner"}, "interco_loan": {"role": "lender"},
        "cash_settlement": {"cash_advance_id": n.format("x_cash_advance")},
        "warehouse_transfer": {"source_entity_id": pt, "dest_entity_id": pt},
        "perjalanan_kirim": {"entity_id": "", "entity_ids": [pt], "muatan": [{"id": "m", "order_id": n.format("x_sales_order")}], "photos": [], "jemput": []},
        "biaya_kirim": {"rincian": [{"order_id": n.format("x_sales_order"), "amount": 1, "ditanggung": "kn"}], "sumber": {"number": "JLN-1"}, "amount": 1,
                        "status": "dicatat"},
    }.get(j, {})


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    await db.business_entities.insert_one({"id": C, "code": "C8B", "name": "PT Uji C", "short_name": "Uji C", "legal_name": "PT Uji C", "status": "active"})
    await db.warehouses.insert_many([{"id": w, "name": f"Gudang {w[-1]}", "site_id": f"site_{w}", "is_active": True} for w in (WH, LAIN)])
    for r, (pt, wh, _, _) in RAGAM.items():
        await db.customers.insert_one({"id": f"c_{r}", "name": f"Toko {r}", "entity_id": pt, "assigned_sales_id": "orang_lain"})
        await db.inventory_rolls.insert_one({"id": f"roll_{r}", "warehouse_id": wh, "owner_entity_id": pt, "status": "available", "return_id": f"x_sales_return_{r}"})
        for j in SEMUA:
            d = _dok(j, r)
            await db[dk.koleksi(j)].insert_one(dict(d))
            if j.startswith("interco_") and "role" in d:   # pasangannya di PT ketiga yang tidak dikenal akun mana pun
                lawan = {"seller": "buyer", "returner": "receiver", "lender": "borrower"}[d["role"]]
                await db[dk.koleksi(j)].insert_one({**d, "id": f"l_{d['id']}", "number": f"L-{d['number']}", "role": lawan, "entity_id": "ent_g8b_z"})
    orang = {}
    for p in DEFAULT_PERMISSIONS:
        if p == "admin":
            continue
        u = await akun(p, entitas=(A, B))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [WH], "location_site_ids": []}})
        orang[p] = (u["id"], await sesi(u))
    return orang


@pytest.fixture(params=[False, True], ids=["semua-lokasi", "lokasinya-saja"])
async def lokasi(request):
    from services import location_scope
    from services.config_resolver import set_value
    await set_value("wms.location_scope_enforced", request.param, scope_type="global", actor="Uji", reason="uji G8-B")
    location_scope.invalidate()
    yield request.param
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji G8-B")
    location_scope.invalidate()


async def _miliki(db, uid: str) -> None:
    """Dokumen ragam "milik" menjadi milik akun ini, dan yang "antar" ditugaskan kepadanya."""
    for r, (_, _, milik, sopir) in RAGAM.items():
        if milik:
            await db.customers.update_one({"id": f"c_{r}"}, {"$set": {"assigned_sales_id": uid}})
        for j in SEMUA:
            if milik or sopir:
                await db[dk.koleksi(j)].update_one({"id": f"x_{j}_{r}"}, {"$set": {k: uid for k in (PEMILIK if milik else ("driver_user_id",))}})


async def _terbuka(klien, h, alamat, cari="", **params) -> bool:
    try:
        r = await klien.get(alamat, headers=h, params=params)
    except Exception:  # noqa: BLE001 — pagarnya sudah lolos, isinya memang tidak lengkap untuk digambar
        return True
    return f'"{cari}"' in r.text if cari else r.status_code not in (401, 403, 404)


def _bisa(peran: str, jenis: str) -> bool:
    return any(a in DEFAULT_PERMISSIONS[peran].get(r, ()) for r, a in dk.izin(jenis))


async def _sapu(klien, db, o, lokasi: bool) -> tuple:
    """(obrolannya terbuka padahal dokumennya tertutup, sebaliknya, banyak yang dibandingkan)"""
    from entity_scope import penugasan_pt
    from services.lingkup_gudang import bekerja_per_gudang
    lebih, kurang, dihitung = [], [], 0
    for peran, (uid, h) in o.items():
        if lokasi and not bekerja_per_gudang(peran):
            continue                      # pembatas lokasi hanya menyentuh peran gudang
        await _miliki(db, uid)
        ditugaskan = await penugasan_pt(await db.users.find_one({"id": uid}, {"_id": 0}))
        for j in SEMUA:
            alamat = dk.PINTU[j][1] if j in dk.PINTU else ""
            for r, (pt, wh, milik, sopir) in RAGAM.items():
                if not _bisa(peran, j) and r != "milik":
                    continue              # tanpa izinnya: cukup dibuktikan sekali
                if (sopir and j not in DIANTAR) or (wh == LAIN and not sopir and not bekerja_per_gudang(peran)):
                    continue              # sama dengan ragam lain: jenisnya tidak bersopir, atau perannya tidak bekerja per gudang
                for pilih in (A, "all") if pt == B else (A,):
                    did, hh = f"x_{j}_{r}", {**h, "X-Entity-Id": pilih, "X-Location-Scope": "all"}   # daftar gudang selebar yang boleh ia lihat
                    obrolan = await _terbuka(klien, hh, f"/api/kerja/obrolan/{j}/{did}")
                    if j in DAFTAR:
                        pintu = await _terbuka(klien, hh, alamat, did, **({"week": SENIN, "sales_id": uid if milik else "orang_lain"} if j == "visit_plan" else {}))
                    elif alamat:
                        pintu = await _terbuka(klien, hh, alamat.replace("{id}", did))
                    else:                 # tanpa pintu sendiri: tidak pernah di luar PT yang ditugaskan
                        pintu = obrolan and pt in ditugaskan
                    dihitung += 1
                    if obrolan and not pintu:
                        lebih.append(f"{j} · {r} · {peran} · {pilih}")
                    if pintu and not obrolan:
                        kurang.append(f"{j} · {r} · {peran} · {pilih}")
    return lebih, kurang, dihitung


async def test_obrolan_sama_dengan_pintunya_untuk_setiap_jangkauan_akun(klien, db, o, lokasi):
    lebih, kurang, dihitung = await _sapu(klien, db, o, lokasi)
    assert dihitung > 300
    assert lebih == [], "obrolannya terbuka padahal dokumennya tertutup"
    assert kurang == [], "dokumennya terbuka tetapi obrolannya tertutup"
