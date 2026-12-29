"""P1-G — barang yang sama di dua baris pesanan: Pending, kedatangan, dan nilai kiriman milik BARISNYA (`services/baris_pesanan.py`).

Hitungan tangan (satu barang, dua baris):
  60 + 50 yard dipegang, roll 50 dilepas            → Pending 50, bukan 10; baris pertama tetap memegang 60;
  60 + 40 yard Pending, 40 datang                   → 40 di satu baris, Pending tinggal 60; yang dicadangkan tidak pernah melewati 100;
  60 @ 45.000 + 40 @ 90.000, baris kedua dikirim    → piutang 40 × 90.000 + PPN = 3.996.000, bukan 1.998.000;
  pesanan lama tanpa id baris                       → baris pertama dulu sampai habis.
Pesanan yang tiap barangnya hanya di satu baris: angkanya sama persis dengan rumus sebelumnya (`test_satu_baris_*`).

    python -m pytest "backend/tests_mem/test_GB_P1-G_baris_kembar.py" -n 0 -q
"""
from __future__ import annotations

import copy
import random
from importlib import import_module

import pytest

from core_utils import now_iso
from pembantu_bsk import uid
from test_GB_G1D_lot import _masuk, _pesan

_j = import_module("test_GB_G5-B_janji")                # namanya bertanda hubung: tidak bisa `from ... import`
_rk = import_module("tests_mem.test_GB_G6-B_retur_koreksi")
_da = import_module("tests_mem.test_GB_G6-B_dua_arah")
h, siap, tanpa_qc, dunia, _larik = _j.h, _j.siap, _j.tanpa_qc, _rk.dunia, _rk._larik
pytestmark = pytest.mark.anyio


# ── stok ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _dua_baris(klien, db, h, siap, *jumlah, stok=()):
    for n in stok:
        await _masuk(db, siap["pid"], "L1", n)
    r = await _pesan(klien, h, siap["a"], siap["pid"], 0, items=[{"product_id": siap["pid"], "quantity": q, "unit": "yard"} for q in jumlah],
                     allow_backorder=True, confirm_mixed_lot=True)
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _angka(db, oid) -> tuple:
    """([(dicadangkan, Pending) tiap baris], Σ Pending di daftar, Σ alokasi); ketiganya harus cocok dengan roll yang dipegang."""
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    baris = [(i["reserved_qty"], i["backorder_qty"]) for i in so["items"]]
    buka = [b for b in so.get("backorders") or [] if b.get("status") != "fulfilled"]
    pending, alokasi = round(sum(b["backorder_qty"] for b in buka), 2), round(sum(a["quantity"] for a in so["allocations"]), 2)
    dipegang = sum([float(r["length_remaining"]) async for r in db.inventory_rolls.find({"reserved_ref.id": oid})])
    async for r in db.inventory_rolls.find({"length_reservations.ref.id": oid}):
        dipegang += sum(float(x["qty"]) for x in r["length_reservations"] if x["ref"]["id"] == oid)
    assert round(sum(b[0] for b in baris), 2) == alokasi == round(dipegang, 2), (baris, alokasi, dipegang)
    assert round(sum(b[1] for b in baris), 2) == pending, (baris, buka)
    assert round(alokasi + pending, 2) == sum(i["base_quantity"] for i in so["items"]), (baris, pending)
    for b in buka:
        if b.get("line_id"):
            assert b["backorder_qty"] == baris[int(b["line_id"].endswith("#2"))][1]
    return baris


async def _tanpa_id(db, oid):
    """Pesanan yang dibuat sebelum baris kembar punya id."""
    so = await db.sales_orders.find_one({"id": oid})
    buang = [{k: v for k, v in a.items() if k != "line_id"} for a in so["allocations"]], [{k: v for k, v in b.items() if k != "line_id"} for b in so["backorders"]]
    await db.sales_orders.update_one({"id": oid}, {"$set": dict(zip(("allocations", "backorders"), buang))})


async def _lepas(klien, db, h, siap, oid, panjang):
    r = await db.inventory_rolls.find_one({"reserved_ref.id": oid, "length_remaining": panjang})
    j = await klien.post(f"/api/sales-orders/{oid}/items/{siap['pid']}/release-rolls", headers=h, json={"roll_ids": [r["id"]], "reason": "dibagi ke toko lain"})
    assert j.status_code == 200, j.text


@pytest.mark.parametrize("lama", [False, True], ids=["baru", "tanpa id baris"])
@pytest.mark.parametrize("panjang,mau", [(50, [(60, 0), (0, 50)]), (60, [(0, 60), (50, 0)])])
async def test_lepas_satu_roll_menyisakan_pending_baris_itu(klien, db, h, siap, panjang, mau, lama):
    oid = await _dua_baris(klien, db, h, siap, 60, 50, stok=(60, 50))
    assert await _angka(db, oid) == [(60, 0), (50, 0)]
    if lama:   # tidak ada yang mencatat roll mana milik baris mana: baris pertama diisi dulu
        await _tanpa_id(db, oid)
        mau = {50: [(60, 0), (0, 50)], 60: [(50, 10), (0, 50)]}[panjang]
    await _lepas(klien, db, h, siap, oid, panjang)
    assert await _angka(db, oid) == mau


@pytest.mark.parametrize("lama", [False, True], ids=["baru", "tanpa id baris"])
async def test_kedatangan_mengisi_satu_baris_saja(klien, db, h, siap, tanpa_qc, lama):
    po = await _j._po(db, siap, 100, "2027-01-05")
    oid = await _dua_baris(klien, db, h, siap, 60, 40)
    assert await _angka(db, oid) == [(0, 60), (0, 40)]
    if lama:
        await _tanpa_id(db, oid)
    await _j._tiba(klien, h, db, siap, po, 40)
    assert sorted(await _angka(db, oid)) == sorted([(40, 20), (0, 40)])
    await _j._tiba(klien, h, db, siap, po, 60)
    assert await _angka(db, oid) == [(60, 0), (40, 0)]


async def test_ganti_roll_menyusun_kedua_baris(klien, db, h, siap):
    oid = await _dua_baris(klien, db, h, siap, 60, 50, stok=(60, 50))
    baru = [(await _masuk(db, siap["pid"], "L1", n))["id"] for n in (55, 45)]
    tetap = (await db.inventory_rolls.find_one({"reserved_ref.id": oid, "length_remaining": 50}))["id"]
    r = await klien.post(f"/api/sales-orders/{oid}/items/{siap['pid']}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": baru[1], "take_qty": 45}, {"roll_id": tetap, "take_qty": 50}]})
    assert r.status_code == 200, r.text
    assert await _angka(db, oid) == [(45, 15), (50, 0)]


@pytest.mark.parametrize("panjang,mau", [(50, [(60, 0), (0, 50)]), (60, [(0, 60), (50, 0)])])
async def test_roll_ditolak_mutu_mengurangi_barisnya(klien, db, h, siap, panjang, mau):
    from services import roll_hold_service as rh
    oid = await _dua_baris(klien, db, h, siap, 60, 50, stok=(60, 50))
    r = await db.inventory_rolls.find_one({"reserved_ref.id": oid, "length_remaining": panjang})
    await rh.tulis_mutu(r["id"], {"color_result": "tolak"}, {"held": True, "reason": "Warna turun", "by": "Lestari", "at": now_iso()},
                        {"id": "usr_p1g", "name": "Lestari"})
    assert await _angka(db, oid) == mau


async def test_koreksi_pesanan_tidak_menggandakan_alokasi(klien, db, h, siap):
    """Alamat atau cara kirim berubah: alokasi disusun ulang. Dulu 110 yard yang dipegang tercatat di KEDUA baris (220)."""
    from services import alokasi_pesanan as ap, so_override_service as sov
    oid = await _dua_baris(klien, db, h, siap, 60, 50, 30, stok=(60, 50))
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    items = [dict(i) for i in so["items"]]
    s = await sov._susun_alokasi(await ap.dari_pesanan(so), so, items, {siap["pid"]}, "Uji")
    assert [(i["reserved_qty"], i["backorder_qty"]) for i in items] == [(60, 0), (50, 0), (0, 30)]
    assert (sum(a["quantity"] for a in s["allocations"]), [(b["line_id"], b["backorder_qty"]) for b in s["backorders"]]) == (110, [(f"{siap['pid']}#3", 30)])
    apa_adanya = [{"product_id": siap["pid"], "quantity": q, "price": i["price"]} for q, i in zip((60, 50, 30), so["items"])]
    assert sov._plan_lines(so, apa_adanya)[1:] == ({}, [], [])       # layar mengirim semua baris; dulu terbaca sebagai perubahan jumlah
    for ubah in ({"quantity": 45}, {"remove": True}, {"price": 1.0}):
        with pytest.raises(sov.OverrideError, match="dua baris pesanan ini"):
            sov._plan_lines(so, [apa_adanya[0], {**apa_adanya[1], **ubah}])


async def test_barang_kurang_di_gudang_mengurangi_barisnya(klien, db, h, siap):
    """Tugas milik baris kedua kurang 70 dari 50 + 60: baris kedua habis, 20 sisanya dari baris pertama. Dulu sisanya hilang."""
    from services import kendala_ambil as ka
    oid = await _dua_baris(klien, db, h, siap, 60, 50, stok=(60, 50))
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    alokasi = next(a for a in so["allocations"] if a["line_id"].endswith("#2"))
    tugas = {"product_id": siap["pid"], "allocation_id": alokasi["id"], "warehouse_id": alokasi["warehouse_id"], "scan_log": []}
    for kurang, mau in ((10, [60, 40]), (70, [40, 0])):
        _n, tulis, _o = await ka._susun_pesanan(tugas, so, {"kurang": kurang, "asal": 110, "putusan_id": "p", "waktu": now_iso(), "pelaku": {"name": "U"},
                                                            "minta": {"jumlah": 110 - kurang, "tutup_sisa": True, "catatan": "roll tidak ketemu"}}, 0.0)
        assert [(i["base_quantity"], i["reserved_qty"]) for i in tulis["$set"]["items"]] == [(m, m) for m in mau]


async def test_roll_dialihkan_habis_dibagi_dua_baris_lalu_server_mati(klien, db, h, siap, monkeypatch):
    """Satu roll 100 mengisi baris 60 dan sebagian baris 90. Server mati sebelum kunci pesanan asalnya lepas: pelanjutnya dulu
    mengisikan roll yang sudah habis itu sekali lagi, ditolak, dan pesanan asalnya terkunci terus."""
    from services import backorder_service as bs, lepas_reservasi as lr
    asal = await _dua_baris(klien, db, h, siap, 100, stok=(100,))
    oid = await _dua_baris(klien, db, h, siap, 60, 90)
    roll = (await db.inventory_rolls.find_one({"reserved_ref.id": asal}))["id"]
    so, penerima = [await db.sales_orders.find_one({"id": x}, {"_id": 0}) for x in (asal, oid)]

    class Mati(BaseException):
        pass

    async def mati(*_a):
        raise Mati
    with monkeypatch.context() as m:
        m.setattr(bs, "lepas_sisa_alih", mati)
        with pytest.raises(Mati):
            await lr.lepas(so, siap["pid"], [roll], "dialihkan ke toko lain", {"name": "Uji"}, penerima)
    assert await _angka(db, oid) == [(60, 0), (40, 50)]
    await db.sales_orders.update_one({"id": asal}, {"$set": {"saga_lock.started_at": "2020-01-01T00:00:00+00:00"}})
    await lr.lanjutkan(await db.sales_orders.find_one({"id": asal}, {"_id": 0}), {"name": "Uji"})
    so = await db.sales_orders.find_one({"id": asal})
    assert "saga_lock" not in so and [(i["reserved_qty"], i["backorder_qty"]) for i in so["items"]] == [(0, 100)]
    assert await _angka(db, oid) == [(60, 0), (40, 50)]
    assert not (await db.inventory_rolls.find_one({"id": roll})).get("earmarked_for")


async def test_roll_pilihan_mengisi_kedua_baris(klien, db, h, siap):
    """Admin Sales memilih satu roll 100 untuk 60 + 40: keduanya dari roll itu. Dulu baris kedua mengambil roll lain."""
    from services import backorder_service as bs
    oid = await _dua_baris(klien, db, h, siap, 60, 40)
    lain, pilihan = [(await _masuk(db, siap["pid"], "L1", 100))["id"] for _ in range(2)]
    assert await bs.fulfill_from_stock(oid, siap["pid"], 100, "Uji", [pilihan]) == 100
    assert await _angka(db, oid) == [(60, 0), (40, 0)]
    so = await db.sales_orders.find_one({"id": oid})
    assert {r["roll_id"] for a in so["allocations"] for r in a["rolls"]} == {pilihan}, lain


# ── uang ────────────────────────────────────────────────────────────────────────────────────────────────────────────
class Kembar(_rk.Toko):
    """Satu barang di dua baris: 2 roll @ 10.000 (baris 0) dan 2 roll @ 20.000 (baris 1), satu roll = 50 m."""
    HARGA = (10_000.0, 20_000.0)

    async def buka2(self, tanda=True):
        from services import config_service
        await self.buka(4, 1)
        p = self.pids[0]
        self.lid = (p, f"{p}#2")
        for n, x in enumerate(self.roll.values()):
            x["baris"] = n // 2
        pr = await config_service.compute_order_pricing(
            [{"product_id": p, "product_name": "Rayon", "sku": p, "quantity": 100.0, "base_quantity": 100.0, "unit": "meter", "price": c}
             for c in self.HARGA], entity_id=self.ent)
        await self.db.sales_orders.update_one({"id": self.oid}, {"$set": {
            **{k: pr[k] for k in ("items", "total_amount", "net_subtotal", "dpp", "ppn_amount", "grand_total")},
            "allocations": [{"id": f"alc{n}_{self.oid}", "product_id": p, "warehouse_id": self.d["wid"], "quantity": 100.0,
                             **({"line_id": lid} if tanda else {})} for n, lid in enumerate(self.lid)]}})
        return self

    async def antar(self, *baris, **lain) -> dict:
        """Satu surat jalan berisi satu roll dari tiap `baris` (semuanya dari alokasi baris pertama yang disebut)."""
        from services import gl_service as gl
        isi = []
        for b in baris:
            r = next(r for r, x in self.roll.items() if x["baris"] == b and not x["kirim"])
            self.roll[r]["kirim"] = True
            isi.append(r)
        await self.db.inventory_rolls.update_many({"id": {"$in": isi}}, {"$set": {"status": "delivered", "delivered_at": now_iso()}})
        shp = {"id": uid("shp"), "shipment_no": uid("SJ"), "entity_id": self.ent, "order_id": self.oid, "order_number": "SO",
               "product_id": self.pids[0], "warehouse_id": self.d["wid"], "allocation_id": f"alc{baris[0]}_{self.oid}", "qty": len(isi) * _rk.METER,
               "unit": "meter", "status": "dispatched", "created_at": now_iso(), "gl_status": "pending",
               "rolls": [{"roll_id": r, "lot": "", "length": _rk.METER, "unit": "meter", "unit_cost": _rk.BIAYA,
                          "extended_cost": _rk.METER * _rk.BIAYA} for r in isi], **lain}
        await self.db.shipments.insert_one(dict(shp))
        habis = all(x["kirim"] for x in self.roll.values())
        await self.db.sales_orders.update_one({"id": self.oid}, {"$set": {"status": "shipped" if habis else "partially_shipped"}})
        await gl.post_order_revenue_and_cogs(self.oid)
        self.log.append(("antar", baris))
        return shp

    def nilai(self, *baris) -> float:
        return round(sum(self.HARGA[b] * _rk.METER for b in baris), 2)


async def test_kiriman_baris_kedua_ditagih_harganya_sendiri(klien, db, dunia):
    """Baris kedua (20.000) dikirim dulu: 50 × 20.000 = 1 juta, dulu 500 ribu; laba dan dasbor memakai angka yang sama."""
    from services import credit_note_service as cns
    t = await Kembar(klien, db, dunia, _rk.KSC).buka2()
    await t.antar(1)
    assert await _da.dasbor_sama_buku(t) == 1_000_000
    assert (await t.buku())["piutang"] == round(1_000_000 * t.g, 2)
    assert await cns.outstanding_terkirim(await t.so()) == round(1_000_000 * t.g, 2)
    assert await cns.shipped_share(await t.so()) == pytest.approx(1 / 3)
    for b, total in ((0, 1_500_000), (1, 2_500_000), (0, 3_000_000)):
        await t.antar(b)
        assert await _da.dasbor_sama_buku(t) == total
    assert (await t.buku())["piutang"] == (await t.so())["grand_total"]


async def test_kiriman_menurut_rencana_kirimnya(klien, db, dunia):
    """Rencana kirim menyebut barisnya sendiri: lebih kuat daripada alokasi rollnya."""
    t = await Kembar(klien, db, dunia, _rk.KSC).buka2(tanda=False)
    rencana = [{"id": f"rk{n}", "ke": n, "status": "final", "cara": "kirim", "baris": [{"line_id": lid, "qty": 100.0}]}
               for n, lid in ((1, t.lid[1]), (2, t.lid[0]))]
    await db.sales_orders.update_one({"id": t.oid}, {"$set": {"rencana_kirim": rencana}})
    await t.antar(1, rencana_id="rk1")
    assert await _da.dasbor_sama_buku(t) == 1_000_000
    await t.antar(0, rencana_id="rk2")
    assert await _da.dasbor_sama_buku(t) == 1_500_000


async def test_pesanan_lama_menurut_urutan_baris(klien, db, dunia):
    """Tanpa id baris: 100 m pertama = baris pertama, sesudahnya baris kedua; satu surat jalan boleh melintasi keduanya."""
    t = await Kembar(klien, db, dunia, _rk.KSC).buka2(tanda=False)
    await t.antar(0)
    assert await _da.dasbor_sama_buku(t) == 500_000
    await t.antar(0, 1)
    assert await _da.dasbor_sama_buku(t) == 2_000_000
    await t.antar(1)
    assert await _da.dasbor_sama_buku(t) == 3_000_000


@pytest.mark.parametrize("benih", range(4))
async def test_kiriman_acak_dua_baris(klien, db, dunia, benih):
    R = random.Random(f"p1g-{benih}")
    t = await Kembar(klien, db, dunia, _rk.KANDA if benih % 2 else _rk.KSC).buka2()
    urutan, lewat = [0, 0, 1, 1], []
    R.shuffle(urutan)
    for b in urutan:
        await t.antar(b)
        lewat.append(b)
        assert await _da.dasbor_sama_buku(t) == t.nilai(*lewat)
        assert (await t.buku())["piutang"] == pytest.approx(t.nilai(*lewat) * t.g, abs=0.02)


async def test_faktur_per_surat_jalan_memuat_kedua_harga(klien, db, dunia):
    from services import tax_invoice_service as tis
    t = await Kembar(klien, db, dunia, _rk.KSC).buka2(tanda=False)
    await t.antar(0)
    sj = await t.antar(0, 1)
    b = await tis._baris_surat_jalan(await t.so(), [sj], {sj["id"]: 1_500_000.0})
    assert [(x["quantity"], x["price"], x["line_total"]) for x in b] == [(50, 10_000, 500_000), (50, 20_000, 1_000_000)]


async def test_retur_memakai_harga_baris_yang_dikirim(klien, db, dunia):
    """Hanya baris kedua yang sudah dikirim lalu satu rollnya diretur: dikreditkan 1 juta, dulu 500 ribu."""
    t = await Kembar(klien, db, dunia, _rk.KSC).buka2()
    await t.antar(1)
    await t.antar(1)
    await t.retur(["store_credit"])
    cn = await db.credit_notes.find_one({"order_id": t.oid}, {"_id": 0})
    assert cn["net_amount"] == 1_000_000


async def test_koreksi_harga_barang_di_dua_baris_ditolak(klien, db, dunia):
    """Dulu diam-diam hanya baris terakhir yang berubah."""
    from services import amendment_service as amd
    t = await Kembar(klien, db, dunia, _rk.KSC).buka2()
    with pytest.raises(amd.AmendmentError, match="dua baris pesanan ini"):
        await t.usul(0.8)


# ── satu baris per barang: sama persis dengan rumus sebelumnya ──────────────────────────────────────────────────────
def _porsi_lama(order, shipment):
    from services import gl_service as gl
    total = round(sum(gl._order_line_total(it) for it in order.get("items") or []), 2)
    it = next((i for i in order["items"] if i["product_id"] == shipment.get("product_id", "")), None)
    if total <= gl.EPS or not it:
        return 0.0
    line_qty = float(it.get("base_quantity") or it.get("quantity") or 0)
    if line_qty <= 0:
        return 0.0
    frac = min(1.0, float(shipment.get("qty") or 0) / line_qty)
    return max(0.0, min(1.0, gl._order_line_total(it) * frac / total))


def _pesanan_acak(R):
    items = []
    for n in range(R.randint(1, 5)):
        q, faktor = round(R.uniform(0.5, 400), 2), R.choice((1.0, 0.9144, 10.0))
        harga, diskon = round(R.uniform(500, 90_000), 2), R.choice((0, 0, 5, 12.5))
        base, pegang = round(q * faktor, 2), None
        pegang = round(R.choice((0, base, R.uniform(0, base))), 2)
        items.append({"product_id": f"p{n}", "product_name": f"K{n}", "quantity": q, "base_quantity": base, "price": harga, "unit": "yard",
                      "line_total": round(round(harga * q, 2) * (1 - diskon / 100), 2), "reserved_qty": pegang, "backorder_qty": round(base - pegang, 2)})
    return {"id": "so", "items": items, "allocations": [], "backorders": []}


def test_satu_baris_angkanya_sama_persis():
    """2.000 pesanan acak: porsi kiriman, pengisian Pending, pengurangan, dan pembagian koreksi = rumus sebelum P1-G, tanpa toleransi."""
    from services import baris_pesanan as bp, gl_service as gl, koreksi_sesudah_retur as ksr
    R = random.Random("p1g-satu-baris")
    for _ in range(2000):
        o = _pesanan_acak(R)
        it = R.choice(o["items"])
        pid, n = it["product_id"], round(R.uniform(0.01, it["base_quantity"] * 1.2), 2)
        sj = {"id": "sj", "product_id": pid, "qty": n}
        assert gl.shipment_value_share(o, sj, ()) == _porsi_lama(o, sj)
        # pengisian: dulu `reserved += got`, `backorder = max(0, backorder - got)`
        lama, baru = copy.deepcopy(o), copy.deepcopy(o)
        for x in lama["items"]:
            if x["product_id"] == pid:
                x["reserved_qty"] = round(float(x["reserved_qty"] or 0) + n, 2)
                x["backorder_qty"] = round(max(0.0, float(x["backorder_qty"] or 0) - n), 2)
        bp.terisi(baru, pid, n, None)
        assert baru == lama
        # roll ditolak: kebalikannya
        lama, baru = copy.deepcopy(o), copy.deepcopy(o)
        x = next(i for i in lama["items"] if i["product_id"] == pid)
        x["reserved_qty"], x["backorder_qty"] = round(max(float(x["reserved_qty"]) - n, 0.0), 2), round(float(x["backorder_qty"]) + n, 2)
        assert [(i["product_id"], q) for _l, i, q in bp.keluar(baru["items"], pid, n, "")] == [(pid, n)] and baru == lama
        # lepas sebagian dan ganti roll: jumlah semua rollnya di baris itu
        rolls = [{"id": f"r{k}", "length_remaining": round(R.uniform(1, 90), 2)} for k in range(R.randint(0, 6))]
        [(lid, baris, milik, dipegang)] = bp.bagi_pegang(o, pid, rolls)
        assert (lid, baris is it, milik, dipegang) == (pid, True, rolls, round(sum(r["length_remaining"] for r in rolls), 2))
        assert bp.tanda(o["items"], it) == {}, "dokumennya tidak bertambah isian"
        # koreksi harga: yang belum dikirim
        belum = {i["product_id"]: round(R.uniform(0, i["base_quantity"] * 1.1), 2) for i in o["items"]}
        assert ksr._belakang(o["items"], belum) == ksr._bagi(o["items"], belum)[0]


def _sync_lama(backorders, items):
    left = {it.get("product_id"): float(it.get("backorder_qty") or 0) for it in items if "backorder_qty" in it}
    out = []
    for bo in backorders:
        pid = bo.get("product_id")
        if pid not in left or bo.get("status") == "fulfilled":
            out.append(bo)
            continue
        qty = round(max(left[pid], 0.0), 2)
        left[pid] = 0.0
        out.append({**bo, "backorder_qty": qty, **({"status": "fulfilled"} if qty < 0.01 else {})})
    return out


def test_satu_baris_daftar_pending_sama_persis():
    from services.amendment_service import _sync_backorders
    R = random.Random("p1g-pending")
    for _ in range(1000):
        o = _pesanan_acak(R)
        bos = [{"id": f"b{n}", "product_id": R.choice([*(i["product_id"] for i in o["items"]), "lain"]), "backorder_qty": 5.0,
                "status": R.choice(("waiting_stock", "waiting_stock", "fulfilled"))} for n in range(R.randint(0, 6))]
        for it in o["items"]:
            if R.random() < .1:
                it.pop("backorder_qty")
        baru = [{k: v for k, v in b.items() if k != "updated_at"} for b in _sync_backorders(bos, o["items"])]
        assert baru == _sync_lama(bos, o["items"])


async def test_satu_baris_urutan_keluar_tidak_menyentuh_apa_pun():
    from services import baris_pesanan as bp
    o = _pesanan_acak(random.Random(1))
    assert await bp.urut_keluar(o, o["items"]) is o["items"]
