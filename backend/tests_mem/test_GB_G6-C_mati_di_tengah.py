"""G6-C putaran 3 — server mati di tengah uang retur, di SETIAP tulisan (versi `kill -9` + MongoDB asli:
`scripts/uji_mati/retur.py`).

Tiap alur dijalankan sekali utuh untuk menghitung tulisannya, lalu diulang dengan proses mati tepat sebelum tulisan ke-k
(tulisan sesudahnya ikut gagal, jadi kompensasi pun tidak sempat jalan). Sesudah dilanjutkan, keadaannya wajib sama dengan
yang utuh ATAU belum terjadi sama sekali; mengulang tombolnya tidak menggandakan apa pun."""
import pytest

from pembantu_g6c import pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_g6c_mati import disapu, jalankan, lihat, nyala_lagi, tiap_titik
from pembantu_rqc import buat_qc2, proses_uang, setujui

pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


# ═══ Penyelesaian per roll, retur dua tahap ══════════════════════════════════════════════════════════════════════════
@pytest.fixture
def per_roll(klien, h_sales, kepala_admin, db, dunia):
    async def siapkan():
        so = await pesanan(db, dunia)
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in so["kode"]])
        await setujui(klien, kepala_admin, r["id"])
        return {"id": r["id"], "roll": so["roll"], "so": so["id"]}

    async def aksi(c):
        return await proses_uang(klien, kepala_admin, c["id"], dict(zip(c["roll"], ("refund", "store_credit"))),
                                 refund_account_id=dunia["rekening"])
    return siapkan, aksi


async def test_G6C3_mati_uang_per_roll_diteruskan_penyapu(db, mesin, per_roll):
    await tiap_titik(db, mesin, *per_roll, disapu)


async def test_G6C3_mati_uang_per_roll_tombol_lengkapi(klien, kepala_admin, db, mesin, per_roll):
    """Tidak perlu menunggu penyapu: begitu server menyala lagi, "Lengkapi" (atau kirim ulang) menuntaskannya."""
    async def lengkapi(c):
        for e in (await db.sales_returns.find_one({"id": c["id"]})).get("settlements") or []:
            if e["status"] != "done":
                r = await klien.post(f"/api/sales-returns/{c['id']}/roll-settlement/{e['id']}/complete", headers=kepala_admin)
                assert r.status_code == 200, r.text
        lock = (await db.sales_returns.find_one({"id": c["id"]})).get("saga_lock")
        if lock:   # klaimnya baru semenit: yang tersisa hanya pekerjaan akhir, dirapikan penyapu
            await disapu(c)
    siapkan, aksi = per_roll
    await tiap_titik(db, mesin, siapkan, aksi, lengkapi, tiap=2)


async def test_G6C3_mati_pembalikan_per_roll(klien, kepala_admin, db, mesin, per_roll):
    buat, bayar = per_roll

    async def siapkan():
        c = await buat()
        assert (await bayar(c)).status_code == 200
        return c
    await tiap_titik(db, mesin, siapkan, lambda c: klien.post(
        f"/api/sales-returns/{c['id']}/reverse", headers=kepala_admin, json={"notes": "salah"}), disapu, tiap=2)


async def test_G6C3_mati_saat_dipindai_diterima_gudang(klien, kepala_admin, db, mesin, dunia, per_roll):
    """Uangnya sudah diproses; barang yang tiba memindahkan nilainya ke persediaan: roll, mutasi, saldo gudang, jurnal."""
    from pembantu_rqc import ambil
    buat, bayar = per_roll

    async def siapkan():
        c = await buat()
        assert (await bayar(c)).status_code == 200
        await ambil(klien, kepala_admin, c["id"], c["roll"])
        return c

    async def aksi(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/journey/scan", headers=kepala_admin,
                                json={"stage": "received", "codes": c["roll"], "warehouse_id": dunia["rcm"]})
    await tiap_titik(db, mesin, siapkan, aksi, disapu, tiap=2)


@pytest.mark.parametrize("arah", ["tiba di gudang lain", "ditolak", "dikembalikan ke pelanggan"])
async def test_G6C4_mati_saat_pindai_berikutnya(klien, kepala_admin, db, mesin, dunia, per_roll, arah):
    """Pindai atau penolakannya sudah tercatat, rollnya belum ikut: dulu tidak ada yang meneruskan dan mengulangnya ditolak."""
    from pembantu_rqc import ambil
    buat, bayar = per_roll
    tiba, kembali = arah.startswith("tiba"), arah.startswith("dikembalikan")

    async def pindai(c, stage, **kw):
        return await klien.post(f"/api/sales-returns/{c['id']}/journey/scan", headers=kepala_admin,
                                json={"stage": stage, "codes": c["roll"], "warehouse_id": dunia["rcm"], **kw})

    async def siapkan():
        c = await buat()
        if tiba:
            assert (await bayar(c)).status_code == 200
        await ambil(klien, kepala_admin, c["id"], c["roll"])
        for stage, kw in [("received", {})] + ([("dispatched", {"to_warehouse_id": dunia["gdj"], "carrier": "Uji"})] if tiba else []):
            r = await pindai(c, stage, **kw)
            assert r.status_code == 200, r.text
        if kembali:   # data lama: servernya dulu mati sebelum karantinanya dibalik, tanpa niat yang mencatatnya
            for k in range(2, 16):   # titik pertama sesudah penolakannya tercatat (giliran pesanan ikut terhitung sebagai tulisan)
                await jalankan(mesin, lambda: tolak(c), k)
                await nyala_lagi(db)
                if (await db.sales_returns.find_one({"id": c["id"]}))["status"] == "rejected":
                    break
            else:
                raise AssertionError("penolakannya tidak pernah tercatat")
            assert await db.inventory_rolls.count_documents({"return_intake.return_id": c["id"], "status": "quarantine"}) == 2
            await db.niat_transaksi.delete_many({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}})
        return c

    async def tolak(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/reject", headers=kepala_admin, json={"notes": "ditolak untuk uji"})

    async def aksi(c):
        return await (pindai(c, "arrived", warehouse_id=dunia["gdj"]) if tiba else pindai(c, "returned", note="ditolak")
                      if kembali else tolak(c))

    async def lihat_pindai(db, rid):
        d = await db.sales_returns.find_one({"id": rid})
        ids = [r for it in d["items"] for r in it["roll_ids"]]
        di = {r["warehouse_id"] async for r in db.inventory_rolls.find({"$or": [{"id": {"$in": ids}}, {"return_intake.return_id": rid}]})}
        return {**await lihat(db, rid), "lokasi": sorted(x["stage"] for x in d["roll_locations"].values()),
                "di": {dunia["gdj"]: "gudang lain", dunia["rcm"]: "gudang retur"}.get(*di, "?") if len(di) == 1 else "terpisah",
                "niat": await db.niat_transaksi.count_documents({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}})}
    await tiap_titik(db, mesin, siapkan, aksi, disapu, lihat=lihat_pindai)
