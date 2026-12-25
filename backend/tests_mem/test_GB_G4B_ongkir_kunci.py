"""G4-B — ongkir satu retur disimpan satu orang pada satu waktu.

Tombol Simpan yang tertekan dua kali (atau dua orang yang menyimpan bersamaan) dulu menulis dua jurnal ongkir untuk biaya yang
sama. Balapannya dibuktikan di MongoDB asli (`docs/gelombang-besar/hasil/G4-B.md`); di sini jedanya dipaksa di penulisan jurnal.
"""
import asyncio

import pytest

from pembantu_rqc import buat_qc2, dunia_rqc, nyalakan_qc2, setujui

BAG = {}
JENIS = "replacement_shipping"


@pytest.fixture(scope="module", autouse=True)
async def _siap(db, klien, sesi, kepala_admin):
    await nyalakan_qc2()
    BAG["dunia"] = d = await dunia_rqc(db)
    h = await sesi(d["sales"]["email"])
    for k in ("R1", "R2", "B1"):
        ret = (await buat_qc2(klien, h, d, [{"kode": k}]))[0]
        await setujui(klien, kepala_admin, ret["id"])
        BAG[k] = ret["id"]


@pytest.fixture
def jurnal_lambat(monkeypatch):
    """Menulis jurnal memakan waktu: permintaan kedua sempat membaca sebelum yang pertama selesai."""
    from services import gl_service
    asli = gl_service._insert_entry

    async def lambat(*a, **kw):
        if kw.get("source_type") == "return_logistics":
            await asyncio.sleep(0.15)
        return await asli(*a, **kw)
    monkeypatch.setattr(gl_service, "_insert_entry", lambat)


@pytest.fixture
def pembaca_kedua_tertinggal(monkeypatch, db):
    """Dua permintaan sama-sama membaca "belum ada jurnal"; yang kedua baru menulis sesudah jurnal yang pertama tersimpan
    (urutan yang terjadi di MongoDB asli). Tanpa kunci hasilnya dua jurnal bernomor beda."""
    from services import gl_mapping_service as glm
    asli, tiba = glm.remap_lines, []

    async def sampai(syarat, detik):
        for _ in range(int(detik / 0.05)):
            if await syarat():
                return
            await asyncio.sleep(0.05)

    async def berdua():
        return len(tiba) >= 2

    async def lambat(lines, entity_id, source, *a, **kw):
        if source == "return_logistics" and len(tiba) < 2:
            tiba.append(1)
            nomor = len(tiba)
            await sampai(berdua, 1)
            if nomor == 2:
                await sampai(lambda: db.journal_entries.find_one({"source_type": source}), 2)
        return await asli(lines, entity_id, source, *a, **kw)
    monkeypatch.setattr(glm, "remap_lines", lambat)


def _isi(nominal):
    return {"costs": [{"type": JENIS, "mode": "third_party", "bearer": "company", "amount": nominal}]}


async def _berlaku(db, rid):
    return await db.journal_entries.find({"source_type": "return_logistics", "ref.return_id": rid, "ref.cost_type": JENIS,
                                          "status": {"$ne": "void"}, "reversed_by_entry_id": {"$exists": False}},
                                         {"_id": 0}).to_list(None)


async def _simpan(klien, h, rid, nominal):
    return await klien.put(f"/api/sales-returns/{rid}/logistics", headers=h, json=_isi(nominal))


async def test_simpan_yang_sama_dua_kali_bersamaan_satu_jurnal(klien, db, kepala_admin, pembaca_kedua_tertinggal):
    rid = BAG["R1"]
    r = await asyncio.gather(*(_simpan(klien, kepala_admin, rid, 150_000) for _ in range(2)))
    assert [x.status_code for x in r] == [200, 200], [x.text for x in r]
    je = await _berlaku(db, rid)
    assert len(je) == 1, [x["number"] for x in je]
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert ret["logistics_costs"]["costs"][0]["journal_entry_number"] == je[0]["number"]


async def test_dua_nominal_bersamaan_yang_terakhir_berlaku(klien, db, kepala_admin, jurnal_lambat):
    rid = BAG["R2"]
    r = await asyncio.gather(_simpan(klien, kepala_admin, rid, 100_000), _simpan(klien, kepala_admin, rid, 175_000))
    assert [x.status_code for x in r] == [200, 200], [x.text for x in r]
    je = await _berlaku(db, rid)
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert len(je) == 1 and je[0]["total_debit"] == ret["logistics_costs"]["costs"][0]["amount"], (je, ret["logistics_costs"])


async def test_ditolak_selagi_ongkirnya_disimpan_tidak_meninggalkan_jurnal(klien, db, kepala_admin, jurnal_lambat):
    rid = BAG["B1"]
    await _simpan(klien, kepala_admin, rid, 90_000)
    simpan, tolak = await asyncio.gather(
        _simpan(klien, kepala_admin, rid, 120_000),
        klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "barang tidak jadi diretur"}))
    assert tolak.status_code == 200, tolak.text
    assert simpan.status_code in (200, 400), simpan.text
    assert await _berlaku(db, rid) == []
    lagi = await _simpan(klien, kepala_admin, rid, 120_000)
    assert lagi.status_code == 400 and await _berlaku(db, rid) == [], lagi.text


async def test_jurnal_ganda_lama_dirapikan_saat_ongkirnya_disimpan_lagi(klien, db, kepala_admin):
    """Data yang telanjur ganda: simpan berikutnya menyisakan satu jurnal, kelebihannya dibalik (bukan dihapus)."""
    rid = BAG["R1"]
    await _simpan(klien, kepala_admin, rid, 80_000)
    asli = (await _berlaku(db, rid))[0]
    await db.journal_entries.insert_one({**asli, "id": "je_kembar_g4b", "number": "JE-KEMBAR", "source_id": f"{rid}:{JENIS}:99"})
    assert (await _simpan(klien, kepala_admin, rid, 80_000)).status_code == 200
    sisa = await _berlaku(db, rid)
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert len(sisa) == 1 and ret["logistics_costs"]["costs"][0]["journal_entry_number"] == sisa[0]["number"]
    assert (await db.journal_entries.find_one({"id": "je_kembar_g4b"}))["reversed_by_entry_id"]
