"""G6-B perbaikan susulan — nota koreksi sesudah barang mulai terkirim: pelanggan menerima nilai notanya tepat sekali.

Dulu pesanan ber-uang-muka yang baru sebagian terkirim lalu harganya turun mendapat dua potongan: sisa tagihannya dikurangi
penuh DAN kredit toko terbit, sedangkan piutang di buku dan jadwal tagihan tertinggal.

Aturan yang diperiksa sesudah SETIAP langkah (`Toko.cocok`), dengan
  V = nilai pesanan − nota kredit + nota debit      R = pendapatan + PPN yang sudah dibukukan (yang sudah terkirim)
      + ongkos kirim yang ditagihkan                    + ongkos kirim (diakui penuh begitu ditagih)
  U = uang yang diterima dari pelanggan             K = kredit toko yang terbit dari nota
    piutang buku 1-1200 = sisa jadwal tagihan = max(0, R + K − U)
    uang muka 2-1400    = max(0, U − R − K)
    sisa di pesanan     = max(0, V + K − U)
Jadi begitu semua terkirim (R = V): sisa pesanan = piutang buku = jadwal.

Pesanan disisipkan langsung (100 m, harga bulat); surat jalan = FIXTURE yang dijurnal lewat fungsi yang dipakai tombol kirim;
uang masuk dan batalnya lewat API; nota lewat `credit_note_service.issue` + `settle` (mesin yang dipakai koreksi pesanan).
PT `ent_ksc` = PKP 11 %, `ent_kanda` = bukan PKP.
"""
from __future__ import annotations

import itertools
import random
import uuid

import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI, saldo_akun

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
TARIF = {KSC: 0.11, KANDA: 0.0}
_n = itertools.count(1)


def uid(awal: str) -> str:
    return f"{awal}_g6bs_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def dunia(klien, db, kepala_admin):
    wid, pid = uid("wh"), uid("prd")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Susulan", "entity_id": KSC, "is_active": True,
                                    "created_at": now_iso()})
    await db.products.insert_one({"id": pid, "name": "Kain Susulan", "sku": pid.upper(), "base_unit": "meter",
                                  "harga_pokok": 4000, "price": 10_000, "is_active": True})
    rek = {}
    for ent in (KSC, KANDA):
        rek[ent] = uid("rek")
        await db.bank_accounts.insert_one({"id": rek[ent], "name": f"BCA {ent} G6BS", "entity_id": ent, "account_type": "bank",
                                           "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    return {"wid": wid, "pid": pid, "rek": rek, "adm": kepala_admin}


class Toko:
    """Satu pelanggan baru dengan satu pesanan 100 m; semua langkahnya dicatat di `log` supaya uji acak bisa dibaca."""

    AKUN = {"piutang": "1-1200", "uang_muka": "2-1400", "kredit": "2-1450", "jual": "4-1000", "ppn": "2-1200"}

    def __init__(self, klien, db, d, ent: str):
        self.klien, self.db, self.d, self.ent, self.log, self.kwitansi = klien, db, d, ent, [], []
        self.kirim_m = self.ongkir_net = 0.0

    async def buka(self, harga: float = 10_000) -> "Toko":
        from services import config_service
        self.awal = {k: await saldo_akun(a, self.ent) for k, a in self.AKUN.items()}
        self.cus = uid("cus")
        await self.db.customers.insert_one({"id": self.cus, "name": f"Toko {self.cus}", "entity_id": self.ent, "status": "active",
                                            "deposit_balance": 0.0, "created_at": now_iso()})
        pr = await config_service.compute_order_pricing(
            [{"product_id": self.d["pid"], "product_name": "Kain Susulan", "sku": "S", "quantity": 100, "base_quantity": 100,
              "unit": "meter", "price": harga}], entity_id=self.ent)
        assert pr["ppn_amount"] == pytest.approx(harga * 100 * TARIF[self.ent]), pr
        self.oid = uid("so")
        await self.db.sales_orders.insert_one({
            "id": self.oid, "number": f"SO/G6BS/{next(_n):04d}", "entity_id": self.ent, "customer_id": self.cus,
            "customer_name": "Toko Susulan", "status": "confirmed", "payment_term_code": "NET30", "payment_method": "kredit",
            "allocations": [], "payments": [], "paid_total": 0.0, "payment_status": "unpaid", "created_at": now_iso(),
            "confirmed_at": now_iso(),
            **{k: pr[k] for k in ("items", "total_amount", "net_subtotal", "dpp", "ppn_rate", "ppn_mode", "ppn_amount",
                                  "grand_total", "order_discount_percent", "tax_snapshot")}})
        return self

    async def so(self) -> dict:
        return await self.db.sales_orders.find_one({"id": self.oid}, {"_id": 0})

    async def sisa(self) -> float:
        from services.customer_service import _order_grand_total, _order_paid
        o = await self.so()
        return round(_order_grand_total(o) - _order_paid(o), 2)

    async def bayar(self, jumlah: float) -> None:
        jumlah = round(jumlah, 2)
        r = await self.klien.post("/api/ar-receipts", headers=self.d["adm"], json={
            "customer_id": self.cus, "amount": jumlah, "method": "transfer", "entity_id": self.ent, "reference_no": uid("TRF"),
            "account_id": self.d["rek"][self.ent], "allocations": [{"order_id": self.oid, "amount": jumlah}]})
        assert r.status_code == 200, r.text
        self.kwitansi.append(r.json()["id"])
        self.log.append(("bayar", jumlah))

    async def batal_bayar(self, ke: int = -1) -> None:
        rid = self.kwitansi.pop(ke)
        r = await self.klien.post(f"/api/ar-receipts/{rid}/void", headers={**self.d["adm"], "X-Entity-Id": self.ent}, json={"reason": "salah catat"})
        assert r.status_code == 200, r.text
        self.log.append(("batal bayar", rid))

    async def kirim(self, meter: float) -> None:
        from services import billing_schedule_service as bss, gl_service as gl
        self.kirim_m += meter
        shp = {"id": uid("shp"), "shipment_no": uid("SJ"), "entity_id": self.ent, "order_id": self.oid, "order_number": "SO",
               "product_id": self.d["pid"], "warehouse_id": self.d["wid"], "qty": meter, "unit": "meter", "status": "dispatched",
               "rolls": [{"roll_id": uid("r"), "length": meter, "unit_cost": 4000, "extended_cost": meter * 4000}],
               "created_at": now_iso(), "gl_status": "pending"}
        await self.db.shipments.insert_one(dict(shp))
        await self.db.sales_orders.update_one({"id": self.oid}, {"$set": {
            "status": "shipped" if self.kirim_m >= 100 else "partially_shipped"}})
        await gl.post_order_revenue_and_cogs(self.oid)
        await bss.after_shipment_journal(shp)
        self.log.append(("kirim", meter))

    async def nota(self, net: float, sela=None) -> dict:
        """`net` < 0 = nota kredit (harga turun), > 0 = nota debit (harga naik). `sela` = yang terjadi di antara notanya tercatat dan
        potongannya: servernya mati di situ, lalu pekerjaannya diteruskan."""
        from services import credit_note_service as cns
        jenis, net = ("credit_note", -net) if net < 0 else ("debit_note", net)
        n = await cns.issue(kind=jenis, source="amendment", order=await self.so(), number=uid("CN"), net=net,
                            ppn=round(net * TARIF[self.ent], 2), actor=AKTOR_UJI, lines=[])
        if sela:
            await sela()
        n = await cns.settle(n["id"], AKTOR_UJI)
        assert n["status"] == "posted", n
        self.log.append((jenis, n["gross_amount"], {k: n.get(k) for k in ("ar_part", "store_credit_part", "excess_payment",
                                                                         "allocation_amount", "allocation_deferred")}))
        return n

    async def ongkir(self, net: float) -> None:
        """Ongkos kirim ditagihkan ke toko, langkah yang sama dengan `ongkir_nota.tagih`."""
        from services import credit_note_service as cns, gl_service as gl
        n = await cns.issue(kind="debit_note", source=cns.SUMBER_ONGKIR, order=await self.so(), number=uid("DN"), net=net,
                            ppn=round(net * TARIF[self.ent], 2), actor=AKTOR_UJI, lines=[])
        n = await cns.settle(n["id"], AKTOR_UJI)
        assert n["status"] == "posted", n
        await gl.post_advance_reclass(await self.so())
        self.ongkir_net += net
        self.log.append(("ongkir", net))

    async def buku(self) -> dict:
        return {k: round(await saldo_akun(a, self.ent) - self.awal[k], 2) + 0.0 for k, a in self.AKUN.items()}   # sisi normalnya

    async def cocok(self) -> dict:
        from services import gl_service as gl, payment_plan_service as plans
        o, b = await self.so(), await self.buku()
        V = round((await gl.order_effective_totals(o))["grand"] + self.ongkir_net * (1 + TARIF[self.ent]), 2)
        U = round(sum(p["amount"] for p in o["payments"] if p.get("kind") != "nota_kredit"), 2)
        K = round(sum([float(n.get("store_credit_part") or 0) async for n in self.db.credit_notes.find({"order_id": self.oid})]), 2)
        R = round(b["jual"] + b["ppn"] + self.ongkir_net, 2)
        await plans.recompute_for_doc("sales_order", self.oid)
        plan = await plans.get_active("sales_order", self.oid) or {}
        jadwal = round(sum(float(x["amount"]) - float(x.get("paid_amount") or 0) for x in plan.get("lines") or []), 2)
        ledger = round(sum([float(e["amount"]) async for e in self.db.store_credit_ledger.find({"customer_id": self.cus})]), 2)
        nyata = {"piutang": b["piutang"], "jadwal": jadwal, "uang_muka": b["uang_muka"], "kredit": b["kredit"], "kartu_kredit": ledger,
                 "sisa": await self.sisa(), "tertahan": await gl.order_advance_unrecognized(o)}
        harap = {"piutang": max(0, R + K - U), "jadwal": max(0, R + K - U), "uang_muka": max(0, U - R - K), "kredit": K,
                 "kartu_kredit": K, "sisa": max(0, V + K - U), "tertahan": max(0, U - R - K)}
        beda = {k: (nyata[k], round(harap[k], 2)) for k in harap if abs(nyata[k] - harap[k]) > 0.05}
        assert not beda, {"beda (nyata, seharusnya)": beda, "V": V, "R": R, "U": U, "K": K, "log": self.log}
        if self.kirim_m >= 100:
            assert abs(R - V) <= 0.05, {"R": R, "V": V, "log": self.log}
            terbayar = sum(p["amount"] for p in o["payments"])   # uang yang semuanya dibatalkan = belum dibayar lagi
            assert o["payment_status"] == ("paid" if U >= V + K - 0.05 else "partial" if terbayar > 0.05 else "unpaid"), self.log
        return nyata


async def _toko(klien, db, dunia, ent, harga: float = 10_000) -> Toko:
    return await Toko(klien, db, dunia, ent).buka(harga)


# ── pesanan ber-uang-muka, sebagian terkirim, harga turun 10 % ──────────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_N1_uang_muka_separuh_lalu_harga_turun(klien, db, dunia, ent):
    """Nilai 1.000.000 (+PPN); uang muka separuh; 50 m terkirim; turun 100.000. Yang tersisa ditagih 400.000 (+PPN), tanpa
    kredit toko. Dulu: sisa tagihan 400.000 DAN kredit toko 50.000."""
    g = 1 + TARIF[ent]
    t = await _toko(klien, db, dunia, ent)
    await t.bayar(500_000 * g)
    await t.kirim(50)
    await t.cocok()
    n = await t.nota(-100_000)
    assert (n["store_credit_part"], n["excess_payment"]) == (0, 0), n
    k = await t.cocok()
    assert k["sisa"] == pytest.approx(400_000 * g) and k["uang_muka"] == pytest.approx(50_000 * g), k
    await t.kirim(50)
    k = await t.cocok()
    assert k["sisa"] == k["piutang"] == k["jadwal"] == pytest.approx(400_000 * g), k
    await t.bayar(400_000 * g)
    k = await t.cocok()
    assert k["sisa"] == k["piutang"] == k["uang_muka"] == k["kredit"] == 0, k


@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_N2_lunas_di_muka_lalu_harga_turun(klien, db, dunia, ent):
    """Sudah lunas, 50 m terkirim, turun 100.000: seluruhnya kelebihan bayar yang tetap uang muka, sekali saja."""
    g = 1 + TARIF[ent]
    t = await _toko(klien, db, dunia, ent)
    await t.bayar(1_000_000 * g)
    await t.kirim(50)
    n = await t.nota(-100_000)
    assert (n["store_credit_part"], n["excess_payment"]) == (0, pytest.approx(100_000 * g)), n
    await t.cocok()
    await t.kirim(50)
    k = await t.cocok()
    assert (k["uang_muka"], k["kredit"], k["sisa"]) == (pytest.approx(100_000 * g), 0, 0), k


@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_N3_terkirim_semua_dan_lunas_lalu_harga_turun(klien, db, dunia, ent):
    """Sudah terkirim semua dan lunas: nilainya menjadi kredit toko (perilaku lama), sekali saja."""
    g = 1 + TARIF[ent]
    t = await _toko(klien, db, dunia, ent)
    await t.bayar(600_000 * g)
    await t.kirim(100)
    await t.bayar(400_000 * g)
    n = await t.nota(-100_000)
    assert (n["store_credit_part"], n["excess_payment"]) == (pytest.approx(100_000 * g), 0), n
    k = await t.cocok()
    assert (k["uang_muka"], k["sisa"], k["piutang"]) == (0, 0, 0), k


async def test_N4_bayar_langsung_sesudah_kirim_sebagian_lalu_harga_turun(klien, db, dunia):
    """Uangnya melunasi piutang (bukan uang muka): bagian yang jadi lebih kembali menjadi uang muka pesanan, lalu dipakai
    kiriman berikutnya."""
    t = await _toko(klien, db, dunia, KANDA)
    await t.kirim(50)
    await t.bayar(500_000)
    await t.nota(-100_000)
    k = await t.cocok()
    assert (k["uang_muka"], k["piutang"], k["sisa"], k["kredit"]) == (50_000, 0, 400_000, 0), k
    await t.kirim(50)
    k = await t.cocok()
    assert (k["uang_muka"], k["piutang"], k["sisa"]) == (0, 400_000, 400_000), k


async def test_N5_uang_muka_kedua_sesudah_sebagian_terkirim(klien, db, dunia):
    """Uang muka pertama sudah menutup piutang kiriman pertama: uang berikutnya bukan pelunasan piutang itu lagi."""
    t = await _toko(klien, db, dunia, KANDA)
    await t.bayar(500_000)
    await t.kirim(50)
    await t.bayar(300_000)
    k = await t.cocok()
    assert (k["piutang"], k["uang_muka"], k["sisa"]) == (0, 300_000, 200_000), k


@pytest.mark.parametrize("terkirim", [0, 50])
async def test_N6_harga_naik_lagi_memakai_kelebihan_nota_lama(klien, db, dunia, terkirim):
    """Lunas, turun 200.000 (kelebihan 200.000), lalu naik 300.000: yang ditagih hanya 100.000."""
    t = await _toko(klien, db, dunia, KANDA)
    await t.bayar(1_000_000)
    if terkirim:
        await t.kirim(terkirim)
    await t.nota(-200_000)
    await t.cocok()
    await t.nota(300_000)
    k = await t.cocok()
    assert k["sisa"] == 100_000, k
    await t.kirim(100 - terkirim)
    k = await t.cocok()
    assert k["piutang"] == k["jadwal"] == k["sisa"] == 100_000, k


@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_N7_kwitansi_dibatalkan_sesudah_nota(klien, db, dunia, ent):
    """Kelebihan nota ikut mengurangi tagihan yang terbuka lagi begitu uangnya dibatalkan."""
    g = 1 + TARIF[ent]
    t = await _toko(klien, db, dunia, ent)
    await t.bayar(500_000 * g)
    await t.bayar(500_000 * g)
    await t.kirim(50)
    await t.nota(-200_000)
    await t.cocok()
    await t.batal_bayar()
    k = await t.cocok()
    assert k["sisa"] == pytest.approx(300_000 * g), k
    await t.batal_bayar()
    k = await t.cocok()
    assert k["sisa"] == pytest.approx(800_000 * g) and k["piutang"] == pytest.approx(400_000 * g), k


@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_N8_ongkos_kirim_ditagih_sesudah_nota(klien, db, dunia, ent):
    """Lunas, sebagian terkirim, turun 100.000, lalu ongkir 60.000 ditagihkan: kelebihannya menutup ongkir itu sekali."""
    g = 1 + TARIF[ent]
    t = await _toko(klien, db, dunia, ent)
    await t.bayar(1_000_000 * g)
    await t.kirim(50)
    await t.nota(-100_000)
    await t.ongkir(60_000)
    k = await t.cocok()
    assert k["sisa"] == 0, k
    await t.kirim(50)
    k = await t.cocok()
    assert (k["sisa"], k["piutang"], k["uang_muka"]) == (0, 0, pytest.approx(40_000 * g)), k


# ── server mati sesudah notanya tercatat, dan uangnya berubah sebelum diteruskan ────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("terkirim", [50, 100])
@pytest.mark.parametrize("sela", ["bayar", "batal"])
async def test_N10_uang_berubah_di_sela_nota(klien, db, dunia, ent, terkirim, sela):
    """Rencana notanya dibuat dengan sisa tagihan saat itu. Pelanggan membayar (atau uangnya dibatalkan) sebelum potongannya jadi:
    pembagiannya dihitung ulang, supaya nilainya tetap diterima tepat sekali. Dulu uang yang masuk di sela itu tertinggal sebagai
    uang muka pesanan yang sudah selesai, tanpa ada yang diberi tahu."""
    g = 1 + TARIF[ent]
    t = await _toko(klien, db, dunia, ent)
    await t.bayar(500_000 * g)
    await t.bayar(350_000 * g)
    await t.kirim(terkirim)
    n = await t.nota(-300_000, sela=(lambda: t.bayar(100_000 * g)) if sela == "bayar" else t.batal_bayar)
    await t.cocok()
    diterima = n["ar_applied"] + n["store_credit_part"] + n["excess_payment"]
    assert diterima == pytest.approx(n["gross_amount"]), n
    if terkirim == 100:
        assert n["store_credit_part"] == pytest.approx((250_000 if sela == "bayar" else 0) * g), n
        return
    await t.kirim(50)
    await t.cocok()


async def test_N10_uang_masuk_di_antara_dua_potongan(klien, db, dunia, monkeypatch):
    """Sebagian terkirim: potongannya dua baris (yang sudah dan yang belum dikirim). Mati di antaranya, lalu pelanggan melunasi."""
    from services import ar_allocation_service as aas
    t = await _toko(klien, db, dunia, KSC)
    await t.kirim(50)
    asli, n = aas.allocate, []

    async def mati(**kw):
        n.append(kw)
        if len(n) == 2:
            raise RuntimeError("server mati")
        return await asli(**kw)

    async def sela():
        from services import credit_note_service as cns
        nota = await db.credit_notes.find_one({"order_id": t.oid})
        with monkeypatch.context() as m, pytest.raises(RuntimeError):
            m.setattr(aas, "allocate", mati)
            await cns.settle(nota["id"], AKTOR_UJI)
        await t.bayar(await t.sisa())
    n_ = await t.nota(-300_000, sela)
    assert n_["ar_applied"] + n_["store_credit_part"] + n_["excess_payment"] == pytest.approx(n_["gross_amount"]) and n_["excess_payment"] > 0, n_
    await t.cocok()
    await t.nota(100_000)   # harganya naik lagi: kelebihannya dipakai dulu
    k = await t.cocok()
    assert k["sisa"] == 0, k
    await t.kirim(50)
    await t.cocok()


# ── rangkaian acak ──────────────────────────────────────────────────────────────────────────────────────────────────
def _sela(t: Toko, benih: int, ke: int, sisa: float):
    """Sepertiga nota diselingi uang masuk atau uang batal. Acaknya sendiri, jadi rangkaian lamanya tidak bergeser."""
    R = random.Random(f"sela-{t.ent}-{benih}-{ke}")
    if R.random() > 1 / 3:
        return None
    if t.kwitansi and R.random() < .5:
        return t.batal_bayar
    return (lambda: t.bayar(round(sisa * R.choice((.4, .9, 1)), 0))) if sisa > 1000 else None


@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("kelompok", range(4))
async def test_N9_rangkaian_acak(klien, db, dunia, ent, kelompok):
    """12 rangkaian per kelompok: uang muka, lunas, kirim sebagian, harga turun/naik, ongkir, batal uang masuk; diperiksa tiap langkah."""
    for benih in range(kelompok * 12, kelompok * 12 + 12):
        R = random.Random(f"{ent}-{benih}")
        t = await _toko(klien, db, dunia, ent, harga=10_000 + 1000 * R.randint(0, 6))
        t.log.append(("benih", benih))
        for _ke in range(R.randint(6, 9)):
            sisa = await t.sisa()
            pilih = R.choice(["bayar", "bayar", "lunas", "kirim", "kirim", "turun", "turun", "naik", "batal", "ongkir"])
            if pilih == "bayar" and sisa > 1000:
                await t.bayar(round(sisa * R.choice((.2, .3, .5)), 0))
            elif pilih == "lunas" and sisa > 1:
                await t.bayar(sisa)
            elif pilih == "kirim" and t.kirim_m < 100:
                await t.kirim(min(100 - t.kirim_m, R.choice((20, 30, 50))))
            elif pilih == "turun":
                await t.nota(-round(1_000_000 * R.choice((.03, .05, .08)), 0), _sela(t, benih, _ke, sisa))
            elif pilih == "naik":
                await t.nota(round(1_000_000 * R.choice((.04, .1)), 0))
            elif pilih == "ongkir":
                await t.ongkir(R.choice((25_000, 60_000)))
            elif pilih == "batal" and t.kwitansi:
                await t.batal_bayar(R.randrange(len(t.kwitansi)))
            else:
                continue
            await t.cocok()
        if t.kirim_m < 100:
            await t.kirim(100 - t.kirim_m)
            await t.cocok()
        sisa = await t.sisa()
        if sisa > 1:
            await t.bayar(sisa)
        k = await t.cocok()
        assert k["piutang"] == pytest.approx(0, abs=.05), (k, t.log)
