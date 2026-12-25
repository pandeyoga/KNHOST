"""G5-D — dua unduhan yang berjalan bersamaan tidak saling membuang salinan sementaranya."""
import re
import time


async def test_salinan_unduhan_yang_sedang_berjalan_tidak_dibuang(aplikasi, db, klien, kepala_admin, monkeypatch):
    from services import export_engine as eng
    await db.customers.insert_one({"id": "cus_g5du", "name": "Toko Bersamaan", "entity_id": "ent_ksc", "status": "active"})
    asli, ada = eng._write, []

    async def tulis(job, plan, path, per, rows, name, kapan):
        await eng.sweep_snapshots()   # unduhan lain mulai tepat saat yang ini sedang menulis
        ada.append(name in await db.list_collection_names())
        return await asli(job, plan, path, per, rows, name, kapan)

    async def salin(plan, name):   # `$unset`/`$out` tidak dikenal database tiruan; isinya salinan baris yang sama
        rows = await db[plan["ds"]["collection"]].find({"id": "cus_g5du"}, {"_id": 0}).to_list(None)
        await db[name].insert_many(rows)
        return len(rows)
    monkeypatch.setattr(eng, "materialize", salin)
    monkeypatch.setattr(eng, "_write", tulis)
    r = await klien.post("/api/export-center/quick", headers=kepala_admin, json={"dataset": "customers", "format": "csv", "columns": ["name"]})
    assert r.status_code == 200, r.text
    assert ada == [True] and "Toko Bersamaan" in r.text


async def test_salinan_lama_yang_ditinggalkan_tetap_dibuang(aplikasi, db):
    from services import export_engine as eng
    kini = int(time.time())
    lama, baru = f"{eng.SNAP_PREFIX}exq_a_{kini - 7300}", f"{eng.SNAP_PREFIX}exq_b_{kini - 60}"
    tanpa_waktu, selesai = f"{eng.SNAP_PREFIX}exq_c", f"{eng.SNAP_PREFIX}exp_selesai"
    await db.export_jobs.insert_one({"id": "exp_selesai", "status": "done"})
    for n in (lama, baru, tanpa_waktu, selesai):
        await db[n].insert_one({"x": 1})
    await eng.sweep_snapshots()
    sisa = {n for n in await db.list_collection_names() if re.match(eng.SNAP_PREFIX, n)}
    assert sisa == {baru}
    await db[baru].drop()
