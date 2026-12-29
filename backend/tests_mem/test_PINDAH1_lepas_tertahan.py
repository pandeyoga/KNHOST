"""PINDAH-1, lapis yang menunggu jawaban pemilik — roll yang tertahan tanpa pindahan dilepas orang yang berwenang, dengan alasan.

Mati di tiap tulisan diuji di MongoDB asli: `scripts/uji_mati/pindah_gudang.py mati lepas_tertahan lepas_di_jalan`."""
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from test_PINDAH1_pindah_gudang import KSC, _matikan, _nyala, s  # noqa: F401 — `s` = perlengkapan uji

pytestmark = pytest.mark.anyio


async def test_roll_tertahan_dilepas_orang_dengan_alasan(klien, db, s, sesi):
    yatim, selesai, jalan = s["ids"]
    so = await s["pesanan"](1, 2)
    lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.warehouse_transfers.insert_one({"id": "trn_beres", "code": "TRF-BERES", "status": "completed", "items": [], "entity_id": KSC})
    await db.inventory_rolls.update_one({"id": yatim}, {"$set": {"status": "reserved", "reserved_ref": {"type": "wh_transfer", "id": "trn_tidak_ada"}, "updated_at": now_iso()}})
    await db.inventory_rolls.update_one({"id": selesai}, {"$set": {"transfer_ref": {"type": "wh_transfer", "id": "trn_beres", "so_id": so}}})
    await db.inventory_rolls.update_one({"id": jalan}, {"$set": {"status": "in_transit_transfer", "transfer_ref": {"type": "wh_transfer", "id": "trn_tidak_ada", "so_id": so},
                                                                 "transfer_prior_status": "committed", "updated_at": lama}})

    async def daftar():
        d = (await klien.get("/api/transfers/roll-tertahan", headers=s["h"])).json()
        return d["boleh_lepas"], {r["id"]: (r["menahan"], r["di_jalan"]) for r in d["items"] if r["id"] in s["ids"]}
    assert yatim not in (await daftar())[1], "baru saja ditahan: pindahannya mungkin sedang dibuat"
    await db.inventory_rolls.update_one({"id": yatim}, {"$set": {"updated_at": lama}})
    assert await daftar() == (True, {yatim: (True, False), selesai: (False, False), jalan: (False, True)})
    kirim = lambda ids, alasan="barangnya masih di rak", h=s["h"]: klien.post("/api/transfers/roll-tertahan/lepas", headers=h, json={"roll_ids": ids, "reason": alasan})    # noqa: E731
    assert (await kirim([yatim], "")).status_code == 400
    assert (await kirim([yatim], h=await sesi("sales@kainnusantara.id"))).status_code == 403
    r = await kirim([yatim, selesai, jalan])
    assert r.status_code == 200 and len(r.json()["dilepas"]) == 3, r.text
    assert [y[1:4] for y in await s["roll"]()] == [("available", "", False), ("committed", "sales_order", False), ("committed", "sales_order", False)], "roll pesanan kembali ke pesanannya"
    assert await s["saldo"]() == 30 and (await kirim([yatim])).status_code == 409, "sudah lepas"
    j = await db.audit_logs.find_one({"action": "roll_tertahan_dilepas"}, {"_id": 0})
    assert j and "barangnya masih di rak" in str(j)


async def test_mati_saat_melepas_saldonya_tetap_dihitung(klien, db, s, monkeypatch):
    from services import niat, roll_service
    lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.inventory_rolls.update_one({"id": s["ids"][0]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "wh_transfer", "id": "trn_tidak_ada"}, "updated_at": lama}})
    r = await db.inventory_rolls.find_one({"id": s["ids"][0]})
    await roll_service.rebuild_balance(r["product_id"], r["warehouse_id"], r["owner_entity_id"])
    assert await s["saldo"]() == 60
    await _matikan(monkeypatch, roll_service, "rebuild_balance", lambda: klien.post("/api/transfers/roll-tertahan/lepas", headers=s["h"], json={"roll_ids": [s["ids"][0]], "reason": "masih di rak"}))
    assert (await s["roll"]())[0][1] == "available" and await s["saldo"]() == 60
    await _nyala(db)
    await niat.sapu()
    assert await s["saldo"]() == 90 and await db.audit_logs.count_documents({"action": "roll_tertahan_dilepas"}) >= 1


async def test_melepas_roll_di_jalan_bermutasi_balik(klien, db, s):
    t = (await s["buat"]()).json()
    await s["status"](t["id"], "approved", "picking", "staging", "dispatched")
    await db.warehouse_transfers.update_one({"id": t["id"]}, {"$set": {"status": "completed"}})
    r = await klien.post("/api/transfers/roll-tertahan/lepas", headers=s["h"], json={"roll_ids": s["ids"][:2], "reason": "terlihat di rak asal"})
    assert r.status_code == 200, r.text
    m = await db.inventory_movements.find({"product_id": s["pid"], "movement_type": {"$regex": "^transfer_"}}, {"_id": 0}).to_list(None)
    assert sorted((x["movement_type"], x["quantity"]) for x in m) == [("transfer_cancelled", 30), ("transfer_cancelled", 30), ("transfer_out", -30), ("transfer_out", -30)]
