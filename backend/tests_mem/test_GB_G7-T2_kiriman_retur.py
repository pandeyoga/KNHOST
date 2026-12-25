"""G7-T2 butir 8 — kiriman retur dan klaim ke pemasok yang servernya mati di tengah: isi roll, hapus roll, batal, berangkat, tiba, biaya,
dan "teruskan jadi retur beli". Tiap titik diteruskan penyapu; menekan lagi tidak menggandakan.

Dulu roll yang sempat dikunci ke kiriman tetapi belum tertulis di kirimannya tidak bisa dikirim lewat kiriman mana pun."""
from __future__ import annotations

import importlib
import json
import uuid

import pytest

from pembantu_rqc import (KIRIMAN, KSC, ambil, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai, setujui)
from pembantu_rqc_nasib import terapkan
from pembantu_rqc_klaim import KLAIM, klaim_retur, periksa, sampai_qc

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
mesin = _g7t.mesin
pytestmark = pytest.mark.anyio


class Klien:
    """`_tiap_titik` mengirim POST; jalur berawalan metode lain ("PUT …", "DELETE …") dikirim dengan metodenya."""

    def __init__(self, klien):
        self._k = klien

    async def post(self, jalur, headers, json):  # noqa: A002
        metode, _, sisa = jalur.rpartition(" ")
        return await self._k.request(metode or "POST", sisa, headers=headers, json=json)


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def cetakan(klien, sesi, kepala_admin, db, dunia):
    """Dua retur (1 dan 2 roll) yang barangnya di gudang asal; disalin untuk tiap titik mati."""
    h = await sesi(dunia["sales"])
    ids = {}
    for nama, kode, alasan in (("A", ["R1"], "warna_beda"), ("B", ["B1", "B2"], "salah_pesan")):
        [ret] = await buat_qc2(klien, h, dunia, [{"kode": k} for k in kode], complaint_code=alasan)
        await setujui(klien, kepala_admin, ret["id"])
        nos = [dunia["rolls"][k]["roll_no"] for k in kode]
        await ambil(klien, h, ret["id"], nos)
        await pindai(klien, kepala_admin, ret["id"], "received", nos, dunia["gdj"])
        ids[nama] = ret["id"]
    return ids


async def _salin(db, dokumen):
    """Salin dokumen antar koleksi dengan id dan nomor baru yang saling cocok."""
    t = uuid.uuid4().hex[:8]
    ganti = {x[k]: f"{x[k]}-{t}" for _, docs in dokumen for x in docs for k in ("id", "number", "roll_no") if x.get(k)}
    for koleksi, docs in dokumen:
        for d in docs:
            teks = json.dumps(d, default=str)
            for a in sorted(ganti, key=len, reverse=True):
                teks = teks.replace(f'"{a}"', f'"{ganti[a]}"')
            await db[koleksi].insert_one(json.loads(teks))
    return ganti


async def _set_kiriman(klien, h, db, dunia, cetakan, kode, *langkah):
    """Salinan dua retur + kiriman draf berisi `kode`, lalu langkahnya (jalur, isi)."""
    rets = await db.sales_returns.find({"id": {"$in": list(cetakan.values())}}, {"_id": 0}).to_list(5)
    rolls = await db.inventory_rolls.find({"id": {"$in": [dunia["rolls"][k]["id"] for k in ("R1", "B1", "B2")]}}, {"_id": 0}).to_list(5)
    g = await _salin(db, [("sales_returns", rets), ("inventory_rolls", rolls)])
    m = await buat_kiriman(klien, h, dunia, [])
    c = {"m": m["id"], "ret": [g[x] for x in cetakan.values()], "gdj": dunia["gdj"], "rcm": dunia["rcm"], "no": {
        k: g[dunia["rolls"][k]["roll_no"]] for k in ("R1", "B1", "B2")}, "roll": {k: g[dunia["rolls"][k]["id"]] for k in ("R1", "B1", "B2")}}
    if kode:
        langkah = (("rolls", {"codes": [c["no"][k] for k in kode]}), *langkah)
    for jalur, isi in langkah:
        r = await klien.post(f"{KIRIMAN}/{m['id']}/{jalur}", headers=h, json=isi(c) if callable(isi) else isi)
        assert r.status_code == 200, (jalur, r.text)
    return c


async def _lihat(db, c) -> dict:
    m = await db.return_manifests.find_one({"id": c["m"]}, {"_id": 0})
    rets = [r async for r in db.sales_returns.find({"id": {"$in": c["ret"]}}, {"_id": 0})]
    ids = list(c["roll"].values())
    return {
        "kiriman": (m["status"], "saga_lock" in m, sorted((next(k for k, v in c["roll"].items() if v == r["roll_id"]), bool(r.get("arrived_at")))
                                                         for r in m["rolls"]),
                    (m.get("cost") or {}).get("rev"), len(m.get("cost_history") or []), m.get("gl_status") or "",
                    sorted((a["rolls"], a["amount"]) for a in m.get("allocations") or [])),
        "retur": sorted((sorted(x["stage"] for x in r["roll_locations"].values()), len(r["journey_events"]), r.get("goods_stage"),
                         len(r.get("manifest_rolls") or {}), "saga_lock" in r,
                         [(e["amount"], e["status"]) for e in r.get("ongkir_pelanggan") or []]) for r in rets),
        "roll": sorted([(r["status"], r["warehouse_id"] == c["rcm"], r["length_remaining"]) async for r in db.inventory_rolls.find({"id": {"$in": ids}})]),
        "mutasi": sorted([(x["movement_type"], x["quantity"]) async for x in db.inventory_movements.find({"roll_id": {"$in": ids}})]),
        "jurnal": sorted([(j["source_type"], j["total_debit"]) async for j in db.journal_entries.find({"source_id": {"$regex": f"^{c['m']}"}})]),
    }


def _jalankan(db, klien, h, mesin, siapkan, aksi):
    return _g7t._tiap_titik(db, Klien(klien), h, mesin, siapkan, aksi, lambda c: _lihat(db, c))


async def test_isi_roll_kiriman(klien, kepala_admin, db, dunia, cetakan, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _set_kiriman(klien, kepala_admin, db, dunia, cetakan, []),
                    lambda c: (f"{KIRIMAN}/{c['m']}/rolls", {"codes": list(c["no"].values())}))


async def test_dua_orang_memindai_roll_yang_sama(klien, kepala_admin, db, dunia, cetakan, monkeypatch):
    """Orang kedua memindai roll yang sama, dan selesai, tepat sebelum orang pertama mengunci kirimannya: tiap roll tercatat sekali."""
    from services import return_manifest_service as rms
    c = await _set_kiriman(klien, kepala_admin, db, dunia, cetakan, [])
    asli, kedua = rms._retur_roll, []

    async def di_sela(m, rid, no):
        ret = await asli(m, rid, no)
        if not kedua:
            kedua.append(1)
            kedua.append(await klien.post(f"{KIRIMAN}/{c['m']}/rolls", headers=kepala_admin, json={"codes": [c["no"]["R1"]]}))
        return ret
    monkeypatch.setattr(rms, "_retur_roll", di_sela)
    r = await klien.post(f"{KIRIMAN}/{c['m']}/rolls", headers=kepala_admin, json={"codes": [c["no"]["R1"], c["no"]["B1"]]})
    assert r.status_code == kedua[1].status_code == 200, r.text
    kini = await _lihat(db, c)
    assert kini["kiriman"][:3] == ("draft", False, [("B1", False), ("R1", False)]), kini["kiriman"]


async def test_hapus_roll_kiriman(klien, kepala_admin, db, dunia, cetakan, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _set_kiriman(klien, kepala_admin, db, dunia, cetakan, ["R1", "B1", "B2"]),
                    lambda c: (f"DELETE {KIRIMAN}/{c['m']}/rolls/{c['roll']['B2']}", None))


async def test_batal_kiriman(klien, kepala_admin, db, dunia, cetakan, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _set_kiriman(klien, kepala_admin, db, dunia, cetakan, ["R1", "B1", "B2"]),
                    lambda c: (f"{KIRIMAN}/{c['m']}/cancel", {"reason": "uji batal kiriman"}))


async def test_berangkat(klien, kepala_admin, db, dunia, cetakan, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _set_kiriman(klien, kepala_admin, db, dunia, cetakan, ["R1", "B1", "B2"]),
                    lambda c: (f"{KIRIMAN}/{c['m']}/dispatch", {"carrier": "JNE"}))


async def test_tiba_sebagian(klien, kepala_admin, db, dunia, cetakan, mesin):
    await _jalankan(db, klien, kepala_admin, mesin,
                    lambda: _set_kiriman(klien, kepala_admin, db, dunia, cetakan, ["R1", "B1", "B2"], ("dispatch", {})),
                    lambda c: (f"{KIRIMAN}/{c['m']}/receive", {"codes": [c["no"]["R1"], c["no"]["B1"]], "warehouse_id": c["rcm"]}))


async def test_biaya_kiriman_diubah(klien, kepala_admin, db, dunia, cetakan, mesin):
    """Biaya 300.000 diubah jadi 450.000: jurnal lama dibalik sekali, yang baru terbit sekali, bagian pelanggan mengikuti."""
    async def siapkan():
        c = await _set_kiriman(klien, kepala_admin, db, dunia, cetakan, ["R1", "B1", "B2"], ("dispatch", {}))
        r = await klien.put(f"{KIRIMAN}/{c['m']}/cost", headers=kepala_admin, json={"amount": 300_000, "vat_amount": 0, "pay_account_code": ""})
        assert r.status_code == 200, r.text
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan,
                    lambda c: (f"PUT {KIRIMAN}/{c['m']}/cost", {"amount": 450_000, "vat_amount": 0, "pay_account_code": ""}))


async def test_klaim_diteruskan_jadi_retur_beli(klien, sesi, kepala_admin, db, dunia, mesin):
    """Klaim dan retur jualnya terkunci bersamaan: satu retur beli lahir, klaimnya menunjuk retur beli itu."""
    d2 = await dunia_rqc(db)
    h = await sesi(d2["sales"])
    rid = await sampai_qc(klien, h, kepala_admin, d2, {
        "R1": {"grade": "A", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}})
    r = await terapkan(klien, kepala_admin, rid, d2["rolls"]["R1"]["id"])
    assert r.status_code == 200, r.text
    [k] = await klaim_retur(rid)
    r = await periksa(klien, kepala_admin, k["id"])
    assert r.status_code == 200, r.text
    asal = [("return_supplier_claims", await klaim_retur(rid)), ("sales_returns", [await db.sales_returns.find_one({"id": rid}, {"_id": 0})]),
            ("inventory_rolls", await db.inventory_rolls.find({"return_id": rid}, {"_id": 0}).to_list(9))]

    async def siapkan():
        g = await _salin(db, asal)
        return {"k": g[k["id"]], "ret": g[rid]}

    async def lihat(c):
        x = await db.return_supplier_claims.find_one({"id": c["k"]}, {"_id": 0})
        ret = await db.sales_returns.find_one({"id": c["ret"]}, {"_id": 0})
        beli = await db.purchase_returns.find({"origin_sales_return_id": c["ret"]}, {"_id": 0}).to_list(9)
        ids = [b["id"] for b in beli]
        return (x["status"], x["aktif"], "saga_lock" in x, (x.get("forwarded") or {}).get("purchase_return_ids") == ids, len(x["history"]),
                "saga_lock" in ret, ret.get("linked_purchase_return_id") in ids, [(b["status"], b["total_amount"]) for b in beli])
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, siapkan,
                           lambda c: (f"{KLAIM}/{c['k']}/forward", {"mode": "retur_beli", "reference": "", "warehouse_id": ""}), lihat)
