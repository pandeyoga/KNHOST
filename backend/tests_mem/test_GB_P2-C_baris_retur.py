"""P2-C — barang yang sama di dua baris pesanan dengan harga berbeda: retur dikreditkan dengan harga BARIS tempat rollnya dikirim, dan
harga khusus dipasang di baris yang memintanya (`services/baris_pesanan.py`, INV-BARIS-01).

Satu barang: 2 roll @ 10.000 (baris 1) dan 2 roll @ 20.000 (baris 2), satu roll 50 m. Uang, piutang, saldo, dan jadwal dihitung ulang
dari roll yang masih dipegang pelanggan (`Toko.cocok`) sesudah tiap langkah."""
from __future__ import annotations

import random
from importlib import import_module

import pytest

_rk = import_module("tests_mem.test_GB_G6-B_retur_koreksi")
_pg = import_module("tests_mem.test_GB_P1-G_baris_kembar")
h, siap, tanpa_qc, dunia, _larik = _pg.h, _pg.siap, _pg.tanpa_qc, _pg.dunia, _pg._larik
pytestmark = pytest.mark.anyio
MURAH, MAHAL = 500_000, 1_000_000   # nilai satu roll tanpa PPN


class Kembar(_pg.Kembar):
    def nilai_dipegang(self, terkirim_saja: bool = False) -> float:
        return round(sum((x["m"] - x["balik"]) * self.HARGA[x["baris"]] for x in self.roll.values() if x["kirim"] or not terkirim_saja)
                     * (1 - self.diskon / 100) * self.g, 2)

    async def antar(self, *baris, **lain):
        from services import billing_schedule_service as bss
        shp = await super().antar(*baris, **lain)
        await bss.after_shipment_journal(shp)
        return shp

    async def siap(self, *antar, lunas=True):
        await self.buka2()
        for b in antar or ((0, 0), (1, 1)):
            await self.antar(*b)
        if lunas:
            await self.bayar()
        return self

    async def kembali(self, *baris, hasil="refund", uang=True):
        """Retur satu roll dari tiap `baris`."""
        asli, dipilih = self.dipegang, []
        for b in baris:
            dipilih.append(next(r for r in asli() if self.roll[r]["baris"] == b and r not in dipilih))
        self.dipegang = lambda pid="": dipilih
        try:
            return await self.retur([hasil] * len(baris), uang=uang)
        finally:
            self.dipegang = asli

    async def nota(self, ret):
        return await self.db.credit_notes.find_one({"return_id": ret["id"], "status": {"$ne": "void"}}, {"_id": 0})


async def test_2_tiap_roll_dikreditkan_dengan_harga_barisnya(klien, db, dunia):
    """Dulu roll 20.000 dikreditkan 10.000, dan roll 10.000 yang menyusul 20.000."""
    t = await Kembar(klien, db, dunia, _rk.KSC).siap()
    mahal = await t.kembali(1)
    assert (await t.nota(mahal))["net_amount"] == MAHAL
    await t.cocok()
    murah = await t.kembali(0, hasil="store_credit")
    n = await t.nota(murah)
    assert (n["net_amount"], n["lines"][0]["baris"]) == (MURAH, [{"line_id": t.lid[0], "qty": 50.0}])
    await t.cocok()
    await t.balik(mahal)                       # yang dibatalkan kembali ke barisnya sendiri
    await t.cocok()
    lagi = await t.kembali(1, 1)
    assert (await t.nota(lagi))["net_amount"] == 2 * MAHAL
    await t.cocok()
    await t.kembali(0)
    assert t.nilai_dipegang() == 0
    await t.cocok()


async def test_2_baris_mahal_dikirim_dan_diretur_lebih_dulu(klien, db, dunia):
    """Yang murah menyusul dikirim lalu diretur: dulu "melebihi nilai pesanan"."""
    t = await Kembar(klien, db, dunia, _rk.KSC).siap((1, 1), lunas=False)
    await t.kembali(1, 1)
    await t.cocok()
    await t.antar(0, 0)
    await t.kembali(0, 0)
    assert t.nilai_dipegang() == 0
    await t.cocok()


async def test_2_satu_surat_jalan_berisi_kedua_baris(klien, db, dunia):
    t = await Kembar(klien, db, dunia, _rk.KSC).siap((1,), (1, 0), (0,))
    for b, nilai in ((1, MAHAL), (0, MURAH), (0, MURAH), (1, MAHAL)):
        assert (await t.nota(await t.kembali(b)))["net_amount"] == nilai
        await t.cocok()


async def test_2_layar_pratinjau_dan_nota_menyebut_angka_yang_sama(klien, db, dunia):
    from services.return_compensation_service import sisipkan_perkiraan_nilai
    from services.work_desk_service import return_claim_values
    t = await Kembar(klien, db, dunia, _rk.KSC).siap()
    ret = await t.kembali(1, uang=False)
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    kepala = {**dunia["adm"], "X-Entity-Id": t.ent}
    r = await klien.get(f"/api/sales-returns/{ret['id']}", headers=kepala)
    assert (r.json()["estimated_value"], r.json()["items"][0]["unit_price_est"]) == (MAHAL, 20_000), r.text[:300]
    assert (await sisipkan_perkiraan_nilai([dict(doc)]))[0]["estimated_value"] == (await return_claim_values([doc]))[doc["id"]] == MAHAL
    p = await klien.post(f"/api/sales-returns/{ret['id']}/roll-settlement/preview", headers=kepala, json={
        "rolls": [{"roll_id": ret["roll"][0], "outcome": "refund"}], "payout": ""})
    assert p.status_code == 200 and p.json()["net_amount"] == MAHAL, p.text[:300]
    await t.proses(ret)
    assert (await t.nota(ret))["net_amount"] == MAHAL


async def test_2_barang_pengganti_senilai_barisnya(klien, db, dunia):
    from services.return_replacement_service import obligation
    t = await Kembar(klien, db, dunia, _rk.KSC).siap()
    for b, nilai in ((1, MAHAL), (0, MURAH)):
        ret = await t.kembali(b, hasil="exchange")
        [o] = await obligation(await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}))
        assert o["value"] == nilai


async def test_2_diskon_pesanan_sesudah_retur_melewati_baris_yang_benar(klien, db, dunia):
    """Roll 20.000 sudah diretur; diskon 10 % hanya untuk 2 × 10.000 dan 1 × 20.000 yang masih dipegang."""
    t = await Kembar(klien, db, dunia, _rk.KSC).siap()
    await t.kembali(1)
    await _rk._nyalakan_diskon(True)
    try:
        await t.koreksi(diskon=10)
        n = await db.credit_notes.find_one({"order_id": t.oid, "source": "amendment"})
        assert n["net_amount"] == pytest.approx(0.1 * (2 * MURAH + MAHAL))
        await t.cocok()
    finally:
        await _rk._nyalakan_diskon(False)


async def test_2_nota_lama_tanpa_catatan_baris(klien, db, dunia):
    """Nota sebelum perbaikan dikreditkan menurut urutan (roll 20.000 dinilai 10.000). Nilainya tidak diubah; sisa barangnya memakai
    baris yang masih tersisa, jadi bila semuanya kembali jumlahnya tetap sama dengan nilai pesanan."""
    t = await Kembar(klien, db, dunia, _rk.KSC).siap()
    n = await t.nota(await t.kembali(0))
    await db.credit_notes.update_one({"id": n["id"]}, {"$unset": {"lines.0.baris": ""}, "$set": {"lines.0.roll_id": next(
        r for r, x in t.roll.items() if x["baris"] == 1)}})
    nilai = [(await t.nota(await t.kembali(b)))["net_amount"] for b in (1, 1, 0)]
    assert sum(nilai) == MURAH + 2 * MAHAL and nilai == [MAHAL, MAHAL, MURAH]


@pytest.mark.parametrize("benih", range(4))
async def test_2_acak_kirim_retur_balik(klien, db, dunia, benih):
    R = random.Random(benih)
    t = await Kembar(klien, db, dunia, _rk.KSC if benih % 2 else _rk.KANDA).siap((R.randint(0, 1),), lunas=False)
    for _ in range(9):
        belum = [x["baris"] for x in t.roll.values() if not x["kirim"]]
        pegang, hidup = t.dipegang(), [r for r in t.retur_ if r["aktif"]]
        pilih = R.choice([*(["kirim"] * bool(belum)), *(["retur"] * 2 * bool(pegang)), *(["balik"] * bool(hidup)), "bayar"])
        if pilih == "kirim":
            await t.antar(R.choice(belum))
        elif pilih == "retur":
            await t.kembali(t.roll[R.choice(pegang)]["baris"], hasil=R.choice(("refund", "store_credit")))
        elif pilih == "balik":
            await t.balik(R.choice(hidup))
        elif await t.sisa() > 1:
            await t.bayar()
        await t.cocok()


# ═══ 3. Harga khusus ═════════════════════════════════════════════════════════════════════════════════════════════════
async def _checkout(klien, h, siap, *harga):  # noqa: F811
    """Satu barang di beberapa baris (40 yard, 50 yard, …), `harga` = harga khusus yang diminta baris itu."""
    r = await _pg._pesan(klien, h, siap["a"], siap["pid"], 0, allow_backorder=True, confirm_mixed_lot=True, items=[
        {"product_id": siap["pid"], "quantity": 40 + 10 * n, "unit": "yard", **({"requested_price": x, "special_price_reason": "langganan"} if x else {})}
        for n, x in enumerate(harga)])
    assert r.status_code == 200, r.text
    return r.json()


async def _putus(klien, h, oid, entri, keputusan="approve"):  # noqa: F811
    return await klien.post(f"/api/sales-orders/{oid}/approvals/{entri['id']}/decide", headers=h, json={"decision": keputusan, "notes": "uji"})


def _khusus(so, status="pending"):
    return [p for p in so["pending_approvals"] if p["type"] == "special_price" and p["status"] == status]


@pytest.mark.parametrize("harga", [(0, 7_000), (6_000, 7_000), (6_000, 0, 7_000)])
async def test_3_harga_khusus_di_baris_yang_memintanya(klien, db, h, siap, tanpa_qc, harga):
    so = await _checkout(klien, h, siap, *harga)
    normal = so["items"][0]["normal_price"] if so["items"][0].get("normal_price") else so["items"][0]["price"]
    entri = _khusus(so)
    assert [(p["requested_price"], p["item_index"]) for p in entri] == [(x, n) for n, x in enumerate(harga) if x], entri
    assert len({p["product_name"] for p in entri}) == len(entri)   # yang memutuskan bisa membedakan barisnya
    for p in reversed(entri):
        r = await _putus(klien, h, so["id"], p)
        assert r.status_code == 200, r.text
    kini = await db.sales_orders.find_one({"id": so["id"]})
    assert [i["price"] for i in kini["items"]] == [x or normal for x in harga]
    assert kini["total_amount"] == sum((40 + 10 * n) * (x or normal) for n, x in enumerate(harga))


async def test_3_ajukan_lagi_hanya_menggantikan_baris_yang_sama(klien, db, h, siap, tanpa_qc):
    so = await _checkout(klien, h, siap, 6_000, 7_000)
    satu, dua = _khusus(so)
    assert (await _putus(klien, h, so["id"], satu, "reject")).status_code == 200
    url = f"/api/sales-orders/{so['id']}/request-special-price"
    r = await klien.post(url, headers=h, json={"product_id": siap["pid"], "requested_price": 6_500, "reason": "nego"})
    assert r.status_code == 400 and "Pilih dulu barisnya" in r.text, r.text      # barisnya tidak ditebak
    r = await klien.post(url, headers=h, json={"item_index": 1, "requested_price": 7_500, "reason": "nego"})
    assert r.status_code == 200, r.text
    kini = await db.sales_orders.find_one({"id": so["id"]})
    assert [p["requested_price"] for p in _khusus(kini)] == [7_500] and [p["id"] for p in _khusus(kini, "rejected")] == [satu["id"]]
    r = await klien.post(url, headers=h, json={"item_index": 0, "requested_price": 6_500, "reason": "nego"})
    kini = await db.sales_orders.find_one({"id": so["id"]})
    assert {p["requested_price"] for p in _khusus(kini)} == {6_500, 7_500} and not _khusus(kini, "rejected")


async def test_3_server_mati_sebelum_pengajuannya_dipasang(klien, db, h, siap, tanpa_qc, monkeypatch):
    """Pelanjut menyusulkan keduanya, masing-masing di barisnya. Niat lama tanpa `baris`: baris pertama, seperti dulu."""
    from services import sales_order_niat as sn, so_special_price_service as sps
    asli = sps.attach_checkout_requests

    class Mati(BaseException):
        pass

    async def mati(*_a, **_k):
        raise Mati
    monkeypatch.setattr(sps, "attach_checkout_requests", mati)
    with pytest.raises(BaseException):
        await _checkout(klien, h, siap, 6_000, 7_000)
    monkeypatch.setattr(sps, "attach_checkout_requests", asli)
    n = await db["niat_transaksi"].find_one({"jenis": "sales_order", "gl_status": "pending"}, sort=[("created_at", -1)])
    for _ in range(2):   # ditekan dua kali tidak menggandakan
        await sn.lanjutkan_pesanan(n, {"id": "u", "name": "Penyapu"})
    so = await db.sales_orders.find_one({"id": n["doc_id"]})
    assert [(p["requested_price"], p["item_index"]) for p in _khusus(so)] == [(6_000, 0), (7_000, 1)]
