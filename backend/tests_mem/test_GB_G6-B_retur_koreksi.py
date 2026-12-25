"""G6-B putaran 4 — harga atau diskon dikoreksi SESUDAH sebagian barangnya diretur.

Aturannya: koreksi hanya berlaku untuk barang yang masih di tangan pelanggan atau belum dikirim. Barang yang uang returnya
sudah dihitung tetap memakai harga saat diretur. Dulu koreksinya menghitung seluruh jumlah pesanan: 4 roll Rp 2 juta lunas, 2
roll diretur (tunai 1 juta), harga turun separuh → saldo pelanggan 1 juta, padahal hanya 2 roll yang masih dipegangnya.

Retur yang barangnya sudah kembali tetapi uangnya BELUM diproses ikut dikoreksi, karena pesanannya masih menagih roll itu
penuh; uang returnya nanti dihitung dari harga baru. Jadi urutan mana pun berakhir sama, dan tidak ada yang dihitung dua kali.

PEMERIKSA MANDIRI (`Toko.cocok`): nilai yang akhirnya ditanggung pelanggan = Σ (barang yang dipegangnya × harga berlaku) + PPN.
Ruas kanan dihitung dari roll (yang dikirim dikurangi yang diretur), tidak dari nota mana pun; ruas kirinya dari uang (masuk,
keluar, saldo, sisa tagihan) dan dari buku besar.

Pesanan, roll, surat jalan, dan retur yang sudah diperiksa gudang = FIXTURE; uang masuk, koreksi, putusan, uang retur, dan
pembalikannya lewat API atau layanan aslinya. `ent_ksc` = PKP 11 %, `ent_kanda` = bukan PKP.
"""
from __future__ import annotations

import itertools
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

import pytest

from core_utils import now_iso
from pembantu import jurnal, saldo_akun
from pembantu_rqc import larik_bertapis, matikan_qc2
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
TARIF = {KSC: 0.11, KANDA: 0.0}
METER, HARGA, BIAYA = 50.0, 10_000.0, 4_000.0      # satu roll = Rp 500.000
_n = itertools.count(1)


def uid(awal: str) -> str:
    return f"{awal}_g6br_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(klien, db, kepala_admin, akun, sesi):
    pengusul, pemutus = [await akun("admin", entitas=(KSC, KANDA)) for _ in range(2)]
    wid, rek, barang = uid("wh"), {}, []
    await db.warehouses.insert_one({"id": wid, "code": wid[-6:], "name": "Gudang Koreksi Retur", "entity_id": KSC, "roles": ["storage"],
                                    "entity_ids": [KSC, KANDA], "sharing_mode": "shared", "active": True, "is_active": True, "zones": [],
                                    "created_at": now_iso()})
    for nama in ("Rayon", "Katun"):
        pid = uid("prd")
        await db.products.insert_one({"id": pid, "name": f"Kain {nama}", "sku": pid.upper()[-10:], "base_unit": "meter",
                                      "harga_pokok": BIAYA, "price": HARGA, "status": "active", "is_active": True})
        barang.append(pid)
    for ent in (KSC, KANDA):
        await matikan_qc2(ent)
        rek[ent] = uid("rek")
        await db.bank_accounts.insert_one({"id": rek[ent], "name": f"BCA {ent} G6BR", "entity_id": ent, "account_type": "bank",
                                           "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    return {"wid": wid, "barang": barang, "rek": rek, "adm": kepala_admin, "pengusul": pengusul, "pemutus": pemutus,
            "h1": {e: await sesi(pengusul, entitas=e) for e in (KSC, KANDA)},
            "h2": {e: await sesi(pemutus, entitas=e) for e in (KSC, KANDA)}}


class Toko:
    """Satu pelanggan, satu pesanan `roll` roll per barang @ 50 m. Yang dipegang pelanggan dicatat per roll di sini."""

    AKUN = {"piutang": "1-1200", "uang_muka": "2-1400", "saldo": "2-1450"}

    def __init__(self, klien, db, d, ent: str):
        self.klien, self.db, self.d, self.ent, self.log = klien, db, d, ent, []
        self.g = 1 + TARIF[ent]
        self.retur_: List[Dict[str, Any]] = []

    async def buka(self, roll: int = 4, barang: int = 1, satuan: float = 1.0) -> "Toko":
        """`satuan` = isi satu satuan jual dalam meter (mis. dijual per 10 m)."""
        from services import config_service
        self.awal = {k: await saldo_akun(a, self.ent) for k, a in self.AKUN.items()}
        self.cus, self.oid = uid("cus"), uid("so")
        self.pids = self.d["barang"][:barang]
        self.harga, self.diskon, self.satuan = {p: HARGA for p in self.pids}, 0.0, satuan
        self.roll = {uid("roll"): {"pid": p, "m": METER, "kirim": False, "balik": 0.0} for p in self.pids for _ in range(roll)}
        await self.db.customers.insert_one({"id": self.cus, "name": f"Toko {self.cus}", "entity_id": self.ent, "status": "active",
                                            "deposit_balance": 0.0, "created_at": now_iso()})
        await self.db.inventory_rolls.insert_many([{
            "id": r, "roll_no": f"R-{next(_n):04d}", "product_id": x["pid"], "warehouse_id": self.d["wid"], "owner_entity_id": self.ent,
            "entity_id": self.ent, "unit": "meter", "status": "reserved", "length": METER, "length_initial": METER,
            "length_remaining": METER, "unit_cost": BIAYA, "base_unit_cost": BIAYA, "grade": "A", "lot": "",
            "reserved_ref": {"type": "sales_order", "id": self.oid}, "created_at": now_iso()} for r, x in self.roll.items()])
        nilai = METER * len(self.roll) * BIAYA
        await jurnal(self.ent, tanggal_buku(), [("1-1300", nilai, 0), ("3-2900", 0, nilai)], "saldo awal roll uji", uid("sa"))
        pr = await config_service.compute_order_pricing(
            [{"product_id": p, "product_name": f"Kain {n}", "sku": p, "quantity": roll * METER / satuan, "base_quantity": roll * METER,
              "unit": "meter" if satuan == 1 else "gulung", "price": HARGA * satuan}
             for p, n in zip(self.pids, ("Rayon", "Katun"))], entity_id=self.ent)
        await self.db.sales_orders.insert_one({
            "id": self.oid, "number": f"SO/G6BR/{next(_n):04d}", "entity_id": self.ent, "customer_id": self.cus,
            "customer_name": "Toko Koreksi", "status": "confirmed", "payment_term_code": "NET30", "payment_method": "kredit",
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

    async def bayar(self, jumlah: Optional[float] = None) -> None:
        jumlah = round(await self.sisa() if jumlah is None else jumlah, 2)
        r = await self.klien.post("/api/ar-receipts", headers={**self.d["adm"], "X-Entity-Id": self.ent}, json={
            "customer_id": self.cus, "amount": jumlah, "method": "transfer", "entity_id": self.ent, "reference_no": uid("TRF"),
            "account_id": self.d["rek"][self.ent], "allocations": [{"order_id": self.oid, "amount": jumlah}]})
        assert r.status_code == 200, r.text
        self.log.append(("bayar", jumlah))

    async def kirim(self, n: Optional[int] = None) -> None:
        """Satu surat jalan per barang berisi `n` roll berikutnya (bawaan: semuanya)."""
        from services import billing_schedule_service as bss, gl_service as gl
        keluar = [r for r, x in self.roll.items() if not x["kirim"]][:n]
        for r in keluar:
            self.roll[r]["kirim"] = True
        habis = all(x["kirim"] for x in self.roll.values())
        await self.db.inventory_rolls.update_many({"id": {"$in": keluar}}, {"$set": {"status": "delivered", "delivered_at": now_iso()}})
        for pid in self.pids:
            isi = [r for r in keluar if self.roll[r]["pid"] == pid]
            if not isi:
                continue
            shp = {"id": uid("shp"), "shipment_no": uid("SJ"), "entity_id": self.ent, "order_id": self.oid, "order_number": "SO",
                   "product_id": pid, "warehouse_id": self.d["wid"], "qty": len(isi) * METER, "unit": "meter", "status": "dispatched",
                   "rolls": [{"roll_id": r, "lot": "", "length": METER, "unit": "meter", "unit_cost": BIAYA,
                              "extended_cost": METER * BIAYA} for r in isi], "created_at": now_iso(), "gl_status": "pending"}
            await self.db.shipments.insert_one(dict(shp))
            await self.db.sales_orders.update_one({"id": self.oid}, {"$set": {"status": "partially_shipped"}})
            if habis and pid == [p for p in self.pids if any(self.roll[r]["pid"] == p for r in keluar)][-1]:
                await self.db.sales_orders.update_one({"id": self.oid}, {"$set": {"status": "shipped"}})
            await gl.post_order_revenue_and_cogs(self.oid)
            await bss.after_shipment_journal(shp)
        self.log.append(("kirim", len(keluar)))

    def _isi(self, faktor: float, pid: str, diskon: Optional[float]) -> tuple:
        ubah = [] if diskon is not None else [{"product_id": pid, "field": "price", "to": round(self.harga[pid] * faktor * self.satuan, 2)}]
        return ubah, diskon

    async def usul(self, faktor: float = 1.0, *, pid: str = "", diskon: Optional[float] = None) -> dict:
        from services import amendment_service as amd
        ubah, d = self._isi(faktor, pid or self.pids[0], diskon)
        return await amd.propose("sales_order", self.oid, "price_correction", ubah, self.d["pengusul"], "uji", order_discount_percent=d)

    async def putus(self, a: dict) -> dict:
        from services import amendment_service as amd
        return a if a["status"] != "pending_approval" else await amd.decide(a["id"], "approve", self.d["pemutus"], "uji")

    async def koreksi(self, faktor: float = 1.0, *, pid: str = "", diskon: Optional[float] = None) -> dict:
        a = await self.putus(await self.usul(faktor, pid=pid, diskon=diskon))
        assert a["status"] in ("applied", "auto_applied"), a
        self.catat(faktor, pid=pid, diskon=diskon)
        return a

    def catat(self, faktor: float = 1.0, *, pid: str = "", diskon: Optional[float] = None) -> None:
        if diskon is None:
            self.harga[pid or self.pids[0]] = round(self.harga[pid or self.pids[0]] * faktor * self.satuan, 2) / self.satuan
        else:
            self.diskon = diskon
        self.log.append(("koreksi", pid, faktor, diskon))

    def dipegang(self, pid: str = "") -> List[str]:
        return [r for r, x in self.roll.items() if x["kirim"] and x["balik"] < x["m"] and (not pid or x["pid"] == pid)]

    async def retur(self, hasil: Sequence[str], *, uang: bool = True, pid: str = "") -> dict:
        """Roll dipegang pelanggan yang pertama diretur: satu hasil per roll. `uang=False`: barangnya sudah diperiksa gudang,
        uangnya belum diproses."""
        roll = self.dipegang(pid)[:len(hasil)]
        assert len(roll) == len(hasil), self.log
        so = await self.so()
        sr = {"id": uid("sr"), "number": f"RJ/G6BR/{next(_n):04d}", "entity_id": self.ent, "status": "inspected", "order_id": self.oid,
              "order_number": so["number"], "customer_id": self.cus, "customer_name": "Toko Koreksi", "created_at": now_iso(),
              "attachments": [{"id": "att_g6br", "name": "foto.jpg"}],
              "roll_locations": {r: {"stage": "received", "warehouse_id": self.d["wid"]} for r in roll},
              "items": [{"product_id": self.roll[r]["pid"], "product_name": "Kain", "quantity_returned": METER, "unit": "meter",
                         "condition": "ok", "reason": "salah warna", "roll_ids": [r], "roll_qtys": {r: METER},
                         "inspection": {"grade": "A", "roll_results": {r: {"grade": "A", "actual_qty": METER, "condition": "ok"}}}}
                        for r in roll]}
        await self.db.sales_returns.insert_one(dict(sr))
        out = {"id": sr["id"], "roll": roll, "hasil": list(hasil), "aktif": False}
        self.retur_.append(out)
        if uang:
            await self.proses(out)
        return out

    async def proses(self, ret: dict) -> None:
        r = await self.klien.post(f"/api/sales-returns/{ret['id']}/roll-settlement", headers={**self.d["adm"], "X-Entity-Id": self.ent}, json={
            "rolls": [{"roll_id": x, "outcome": h} for x, h in zip(ret["roll"], ret["hasil"])], "payout": "",
            "refund_account_id": self.d["rek"][self.ent]})
        assert r.status_code == 200, (r.text, self.log)
        for x in ret["roll"]:
            self.roll[x]["balik"] = self.roll[x]["m"]
        ret["aktif"] = True
        self.log.append(("retur", ret["hasil"]))

    async def balik(self, ret: dict) -> None:
        r = await self.klien.post(f"/api/sales-returns/{ret['id']}/reverse", headers={**self.d["adm"], "X-Entity-Id": self.ent},
                                  json={"notes": "salah roll"})
        assert r.status_code == 200, (r.text, self.log)
        for x in ret["roll"]:
            self.roll[x]["balik"] = 0.0
        ret["aktif"] = False
        self.log.append(("retur dibatalkan", len(ret["roll"])))

    async def buku(self) -> dict:
        return {k: round(await saldo_akun(a, self.ent) - self.awal[k], 2) + 0.0 for k, a in self.AKUN.items()}

    def nilai_dipegang(self, terkirim_saja: bool = False) -> float:
        """Dari ROLL: yang dikirim dikurangi yang diretur (ditambah yang belum dikirim) × harga berlaku + PPN."""
        return round(sum((x["m"] - x["balik"]) * self.harga[x["pid"]] for x in self.roll.values() if x["kirim"] or not terkirim_saja)
                     * (1 - self.diskon / 100) * self.g, 2)

    async def cocok(self) -> dict:
        from services import payment_plan_service as plans
        o, b, sisa = await self.so(), await self.buku(), await self.sisa()
        masuk = sum(p["amount"] for p in o["payments"] if p.get("kind") != "nota_kredit")
        milik = [f"{r['id']}:{e['id']}" for r in await self.db.sales_returns.find({"order_id": self.oid}).to_list(50)
                 for e in r.get("settlements") or []]
        keluar = sum([c["amount"] async for c in self.db.cash_transactions.find({"ref_id": {"$in": milik}, "status": {"$ne": "void"}})])
        saldo = sum([float(e["amount"]) async for e in self.db.store_credit_ledger.find({"customer_id": self.cus, "status": {"$ne": "void"}})])
        lebih = 0.0     # kelebihan bayar dari nota yang masih uang muka pesanan
        async for n in self.db.credit_notes.find({"order_id": self.oid, "source": "amendment", "excess_payment": {"$gt": 0}}):
            lebih += n["excess_payment"] - sum(p["amount"] for p in o["payments"] if p.get("receipt_id") == n["id"] and p.get("susulan"))
        seharusnya = self.nilai_dipegang()
        nyata = {"ditanggung (uang)": masuk - keluar - saldo - lebih + sisa}
        harap = {"ditanggung (uang)": seharusnya}
        diakui = self.nilai_dipegang(terkirim_saja=True)
        # P1-F (R1-5) — nilai pesanan turun atau sisanya ditutup: kelebihannya titipan pelanggan. Uangnya sudah keluar dari
        # pesanan ini, tetapi akunnya sama (2-1400), jadi dikeluarkan dari uang muka pesanannya.
        titipan = float((await self.db.customers.find_one({"id": self.cus})).get("deposit_balance") or 0)
        nyata["titipan"], harap["titipan"] = titipan, -sum(p["amount"] for p in o["payments"] if p.get("moved_to_deposit"))
        b["uang_muka"] = round(b["uang_muka"] - titipan, 2) + 0.0
        nyata["ditanggung (buku)"] = masuk - keluar - b["saldo"] + b["piutang"] - b["uang_muka"]
        harap["ditanggung (buku)"] = diakui
        await plans.recompute_for_doc("sales_order", self.oid)
        plan = await plans.get_active("sales_order", self.oid) or {}
        nyata["jadwal"] = sum(float(x["amount"]) - float(x.get("paid_amount") or 0) for x in plan.get("lines") or [])
        harap["jadwal"] = b["piutang"]
        nyata["saldo"], harap["saldo"] = b["saldo"], saldo
        beda = {k: (round(nyata[k], 2), round(harap[k], 2)) for k in harap if abs(nyata[k] - harap[k]) > 0.05 + 0.01 * len(self.log)}
        assert not beda, {"beda (nyata, seharusnya)": beda, "log": self.log, "buku": b, "sisa": sisa}
        return {"sisa": sisa, "saldo": round(saldo, 2), "tunai": round(keluar, 2), "lebih": round(lebih, 2), **{k: b[k] for k in ("piutang", "uang_muka")}}


async def _toko(klien, db, dunia, ent, *, roll: int = 4, barang: int = 1, kirim: bool = True, lunas: bool = True, satuan: float = 1.0) -> Toko:
    t = await Toko(klien, db, dunia, ent).buka(roll, barang, satuan)
    if kirim:
        await t.kirim()
    if lunas:
        await t.bayar()
    await t.cocok()
    return t


# ── dua contoh peninjau ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_R1_dua_roll_diretur_lalu_harga_turun_separuh(klien, db, dunia, ent):
    """4 roll Rp 2 juta lunas, 2 diretur tunai 1 juta, harga turun separuh → saldo 500 ribu (dulu 1 juta)."""
    t = await _toko(klien, db, dunia, ent)
    await t.retur(["refund", "refund"])
    a = await t.koreksi(0.5)
    k = await t.cocok()
    assert (k["saldo"], k["tunai"], k["sisa"]) == (pytest.approx(500_000 * t.g), pytest.approx(1_000_000 * t.g), 0), k
    [n] = await db.credit_notes.find({"order_id": t.oid, "source": "amendment"}).to_list(5)
    assert (n["net_amount"], n["ppn_amount"]) == (500_000, 500_000 * TARIF[ent])          # PPN ikut jumlah yang sama
    assert a["impact"]["delta"] == pytest.approx(-500_000 * t.g)


@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_R2_satu_roll_diretur_lalu_harga_naik(klien, db, dunia, ent):
    """Harga naik 10 % sesudah 1 dari 4 roll diretur menagih 150 ribu (dulu 200 ribu)."""
    t = await _toko(klien, db, dunia, ent)
    await t.retur(["refund"])
    await t.koreksi(1.1)
    k = await t.cocok()
    assert k["sisa"] == k["piutang"] == pytest.approx(150_000 * t.g), k
    await t.bayar()
    assert (await t.cocok())["sisa"] == 0


# ── semua cara mengoreksi memakai jumlah yang sama ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("hasil", ["refund", "store_credit"])
async def test_R3_diskon_pesanan_sesudah_retur(klien, db, dunia, hasil):
    t = await _toko(klien, db, dunia, KSC, barang=2)
    await _nyalakan_diskon(True)
    try:
        await t.retur([hasil, hasil], pid=t.pids[1])
        await t.koreksi(diskon=10)
        await t.cocok()
        await t.koreksi(0.8)                       # koreksi kedua, barang yang tidak pernah diretur
        await t.cocok()
        await t.koreksi(1.25, pid=t.pids[1])       # koreksi ketiga, barang yang separuhnya sudah diretur
        await t.cocok()
    finally:
        await _nyalakan_diskon(False)


async def _nyalakan_diskon(ya: bool) -> None:
    from services import config_resolver
    for k in ("sales.allow_order_discount", "sales.allow_item_discount"):
        await config_resolver.set_value(k, ya, scope_type="entity", scope_id=KSC, reason="uji G6-B")


async def test_R4_dijual_per_gulung_dihitung_dalam_meter(klien, db, dunia):
    """Pesanan 20 gulung @ 10 m, retur dicatat dalam meter."""
    t = await _toko(klien, db, dunia, KANDA, satuan=10.0)
    await t.retur(["refund"])
    await t.koreksi(0.5)
    k = await t.cocok()
    assert k["saldo"] == 750_000, k


async def test_R5_semua_sudah_diretur_tidak_ada_yang_dikoreksi(klien, db, dunia):
    from services.amendment_service import AmendmentError
    t = await _toko(klien, db, dunia, KSC, roll=2)
    await t.retur(["refund", "store_credit"])
    with pytest.raises(AmendmentError) as e:
        await t.usul(0.5)
    assert "sudah diretur semua" in str(e.value), e.value
    await t.cocok()


async def test_R6_jumlah_dan_barang_tidak_bisa_diubah_sesudah_retur(klien, db, dunia):
    """Tambah, kurangi, atau ganti barang pada pesanan yang barangnya sudah diretur tetap tertutup dengan jalan keluarnya."""
    t = await _toko(klien, db, dunia, KANDA)
    await t.retur(["refund"])
    for isi in ({"lines": [{"product_id": t.pids[0], "quantity": 300}]}, {"lines": [{"product_id": t.pids[0], "quantity": 160}]},
                {"lines": [{"product_id": t.pids[0], "replace_with": t.d["barang"][1]}]}):
        r = await klien.post(f"/api/sales-orders/{t.oid}/changes", headers=dunia["h1"][KANDA], json={**isi, "note": "uji"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "sudah_disiapkan", r.text
        assert "retur" in r.json()["detail"]["message"]
    await t.cocok()


# ── retur yang uangnya belum diproses: kedua urutan berakhir sama ───────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("faktor", [0.5, 1.1])
async def test_R7_urutan_uang_retur_dan_koreksi(klien, db, dunia, ent, faktor):
    akhir = []
    for uang_dulu in (True, False):
        t = await _toko(klien, db, dunia, ent)
        ret = await t.retur(["store_credit"], uang=uang_dulu)
        await t.koreksi(faktor)
        if not uang_dulu:
            await t.cocok()                # rollnya masih ditagih, jadi ikut dikoreksi
            await t.proses(ret)            # uang returnya memakai harga baru
        k = await t.cocok()
        akhir.append(round(k["sisa"] - k["saldo"], 2))
        assert k["tunai"] == 0
    # yang ditanggung pelanggan sama: 3 roll × harga baru
    assert akhir[0] == pytest.approx(akhir[1], abs=0.05), akhir
    assert akhir[0] == pytest.approx(1_500_000 * faktor * t.g - 2_000_000 * t.g, abs=0.05)


# ── yang dilihat orang ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_R8_pratinjau_menyebut_yang_tidak_ikut(klien, db, dunia):
    t = await _toko(klien, db, dunia, KANDA)
    url, isi = f"/api/sales-orders/{t.oid}/change-preview", {"lines": [{"product_id": t.pids[0], "price": 5_000}]}
    r = await klien.post(url, headers=dunia["h1"][KANDA], json=isi)
    assert r.status_code == 200 and r.json()["returned_notes"] == [], r.text
    await t.retur(["refund", "refund"])
    ret = await t.retur(["refund"], uang=False)
    j = (await klien.post(url, headers=dunia["h1"][KANDA], json=isi)).json()
    assert j["returned_notes"] == [
        "2 dari 4 roll sudah diretur dan tidak ikut dikoreksi.",
        "1 roll sedang diretur tetapi uangnya belum diproses: ikut dikoreksi, dan uang returnya nanti memakai harga baru."], j
    assert (j["before"]["grand_total"], j["after"]["grand_total"], j["impact"]["delta"]) == (2_000_000, 1_500_000, -500_000)
    r = await klien.post(f"/api/sales-orders/{t.oid}/changes", headers=dunia["h1"][KANDA], json={**isi, "note": "uji"})
    assert r.status_code == 200, r.text
    a = await db.doc_amendments.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert a["returned_notes"] == j["returned_notes"] and a["impact"]["delta"] == -500_000
    d = await klien.post(f"/api/amendments/{a['id']}/decision", headers=dunia["h2"][KANDA], json={"action": "approve", "note": "ok"})
    assert d.status_code == 200, d.text
    t.catat(0.5)
    await t.cocok()
    await t.proses(ret)
    await t.cocok()


async def test_R8b_kalimat_kiriman_sebagian_dan_beberapa_barang(klien, db, dunia):
    from services import amendment_service as amd
    t = await _toko(klien, db, dunia, KANDA, barang=2, kirim=False, lunas=False)
    await t.kirim(2)                                                # 2 roll Rayon saja
    await t.retur(["refund"])
    pv = await amd.preview("sales_order", t.oid, [{"product_id": t.pids[0], "field": "price", "to": 9_000}])
    assert pv["returned_notes"] == ["Kain Rayon: 1 dari 2 roll yang terkirim sudah diretur dan tidak ikut dikoreksi."]
    assert pv["impact"]["delta"] == -150_000
    pv = await amd.preview("sales_order", t.oid, [{"product_id": t.pids[1], "field": "price", "to": 9_000}])
    assert pv["returned_notes"] == [] and pv["impact"]["delta"] == -200_000


# ── usulan yang diajukan sebelum retur ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
async def test_R9_usulan_sebelum_retur_dilihat_lagi(klien, db, dunia, ent):
    """Angkanya berubah karena retur masuk selagi menunggu: penyetuju mendapat angka baru dulu, baru bisa menyetujui."""
    t = await _toko(klien, db, dunia, ent)
    a = await t.usul(0.5)
    assert a["status"] == "pending_approval" and a["impact"]["delta"] == pytest.approx(-1_000_000 * t.g)
    await t.retur(["refund", "refund"])
    url = f"/api/amendments/{a['id']}/decision"
    r = await klien.post(url, headers=dunia["h2"][ent], json={"action": "approve", "note": "ok"})
    d = r.json()["detail"]
    assert r.status_code == 409 and d["code"] == "angka_berubah", r.text
    rp = lambda x: f"{x * t.g:,.0f}".replace(",", ".")
    assert rp(1_000_000) in d["message"] and rp(500_000) in d["message"] and "2 dari 4 roll" in d["message"], d
    kini = await db.doc_amendments.find_one({"id": a["id"]}, {"_id": 0})
    assert kini["status"] == "pending_approval" and kini["impact"]["delta"] == pytest.approx(-500_000 * t.g)
    assert "saga_lock" not in kini and not await db.credit_notes.count_documents({"order_id": t.oid, "source": "amendment"})
    await t.cocok()                                                  # belum ada yang berlaku
    # layar orang lain yang masih memperlihatkan angka lama juga ditolak
    r = await klien.post(url, headers=dunia["h2"][ent], json={"action": "approve", "note": "ok", "seen_delta": a["impact"]["delta"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "angka_berubah", r.text
    r = await klien.post(url, headers=dunia["h2"][ent], json={"action": "approve", "note": "ok", "seen_delta": kini["impact"]["delta"]})
    assert r.status_code == 200, r.text
    t.catat(0.5)
    assert (await t.cocok())["saldo"] == pytest.approx(500_000 * t.g)


# ── retur dibatalkan sesudah koreksi: barangnya dipegang pelanggan lagi, koreksinya menyusul ────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("faktor", [0.5, 1.1])
async def test_R10_retur_dibatalkan_sesudah_koreksi(klien, db, dunia, ent, faktor):
    t = await _toko(klien, db, dunia, ent)
    ret = await t.retur(["refund", "refund"])
    a = await t.koreksi(faktor)
    await t.cocok()
    await t.balik(ret)
    k = await t.cocok()                                              # 4 roll × harga baru
    nota = await db.credit_notes.find({"order_id": t.oid, "source": "amendment"}).to_list(9)
    assert len(nota) == 2 and all(n["amendment_id"] == a["id"] and n["status"] == "posted" for n in nota), nota
    from services import koreksi_sesudah_retur as ksr
    await ksr.susulkan(t.oid, dunia["pemutus"])                      # diulang: tidak menulis apa pun
    assert await db.credit_notes.count_documents({"order_id": t.oid, "source": "amendment"}) == 2 and await t.cocok() == k
    ret = await t.retur(["refund", "refund"])                        # diretur lagi: memakai harga baru
    await t.cocok()
    await t.koreksi(1.2)                                             # koreksi berikutnya melewati nota retur yang baru
    await t.cocok()
    await t.balik(ret)
    await t.cocok()


async def test_R11_susulan_yang_gagal_tampil_dan_bisa_diulang(klien, db, dunia, monkeypatch):
    """Server mati tepat sesudah returnya batal, sebelum koreksinya menyusul: tampil di Posting Gagal dan diteruskan sendiri."""
    from services import koreksi_sesudah_retur as ksr, niat
    from pembantu_rqc import baris_panel
    t = await _toko(klien, db, dunia, KSC)
    ret = await t.retur(["refund"])
    await t.koreksi(0.5)

    async def mati(*a, **k):
        raise RuntimeError("server mati di tengah")
    with monkeypatch.context() as m:
        m.setattr(ksr, "susulkan", mati)
        await t.balik(ret)
    [cn] = await db.credit_notes.find({"return_id": ret["id"]}).to_list(5)
    h = {**dunia["adm"], "X-Entity-Id": KSC}
    baris = await baris_panel(klien, h, "koreksi_retur_batal", cn["id"])
    assert baris and baris["number"] == cn["number"], baris
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    await db.credit_notes.update_one({"id": cn["id"]}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    await niat.sapu()
    await t.cocok()
    assert await baris_panel(klien, h, "koreksi_retur_batal", cn["id"]) is None


# ── sebagian terkirim ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("lunas", [True, False])
@pytest.mark.parametrize("faktor", [0.5, 1.1])
async def test_R12_sebagian_terkirim(klien, db, dunia, ent, lunas, faktor):
    """2 dari 4 roll terkirim, 1 diretur, harga dikoreksi: berlaku untuk 1 yang dipegang dan 2 yang belum dikirim. Pendapatan
    tiap kiriman berikutnya memakai harga berlaku, bukan rata-rata sisa pesanan."""
    t = await _toko(klien, db, dunia, ent, kirim=False, lunas=lunas)
    await t.kirim(2)
    await t.retur(["store_credit"])
    await t.cocok()
    a = await t.koreksi(faktor)
    assert a["impact"]["delta"] == pytest.approx(1_500_000 * (faktor - 1) * t.g)
    await t.cocok()
    await t.kirim(1)
    await t.cocok()
    await t.kirim()
    k = await t.cocok()
    if k["sisa"] > 0:
        await t.bayar()
        await t.cocok()


# ── potongan sebagian roll dan diskon di tempat ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jenis", ["cutloss", "discount"])
async def test_R13_cutloss_mengurangi_diskon_tidak(klien, db, dunia, jenis):
    """Cutloss 10 m: yang masih dipegang 190 m. Diskon di tempat: rollnya tetap dipegang, jadi 200 m tetap dikoreksi."""
    from services.credit_note_service import barang_diretur
    t = await _toko(klien, db, dunia, KANDA, lunas=False)          # kompensasi memotong sisa tagihan
    [roll] = t.dipegang()[:1]
    nilai = 100_000 if jenis == "cutloss" else 60_000
    ret = await t.retur([jenis], uang=False)
    await db.sales_returns.update_one({"id": ret["id"]}, {"$set": {
        "cutloss": [{"id": uid("cl"), "roll_id": roll, "product_id": t.pids[0], "qty_base": 10, "treatment": "dibuang"}] if jenis == "cutloss" else [],
        "compensation": {"status": "decided", "lines": [{"kind": jenis, "product_id": t.pids[0], "product_name": "Kain", "unit": "meter",
                                                         "qty": 10, "amount": nilai, "evidence_ids": ["a"]}]}}})
    await t.proses(ret)
    t.roll[roll]["balik"] = 10.0 if jenis == "cutloss" else 0.0
    assert sum(x["qty"] for x in await barang_diretur(t.oid)) == (10 if jenis == "cutloss" else 0)
    a = await t.koreksi(0.5)
    assert a["impact"]["delta"] == (-950_000 if jenis == "cutloss" else -1_000_000), a["impact"]
    if jenis == "cutloss":
        await t.cocok()
        assert a["returned_notes"] == ["10 dari 200 meter sudah diretur dan tidak ikut dikoreksi."]


# ── komisi ikut nilai yang sama ─────────────────────────────────────────────────────────────────────────────────────
async def test_R14_nilai_penjualan_bersih_ikut(klien, db, dunia):
    """Penjualan bersih (dasar komisi dan laporan) sesudah 2 roll diretur dan harga turun separuh = 2 roll × harga baru."""
    from services import gl_service as gl
    t = await _toko(klien, db, dunia, KSC)
    await t.retur(["refund", "refund"])
    await t.koreksi(0.5)
    o = await t.so()
    retur = sum([n["net_amount"] async for n in db.credit_notes.find({"order_id": t.oid, "source": "sales_return_roll", "status": {"$ne": "void"}})])
    assert (await gl.order_effective_totals(o))["net"] - retur == pytest.approx(500_000)
    ledger = {k: round(await saldo_akun(a, KSC), 2) for k, a in (("ppn", "2-1200"),)}
    assert ledger["ppn"] >= 0


# ── rangkaian acak dengan pemeriksa mandiri ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("kelompok", range(3))
async def test_R15_rangkaian_acak(klien, db, dunia, ent, kelompok):
    """8 rangkaian per kelompok: kirim, bayar, retur (tunai/saldo, uangnya langsung atau menyusul), retur dibatalkan, harga naik
    dan turun; sesudah SETIAP langkah yang ditanggung pelanggan = barang yang dipegangnya × harga berlaku + PPN."""
    from services.amendment_service import AmendmentError
    for benih in range(kelompok * 8, kelompok * 8 + 8):
        R = random.Random(f"r4-{ent}-{benih}")
        t = await _toko(klien, db, dunia, ent, barang=R.choice((1, 1, 2)), kirim=R.random() < .5, lunas=R.random() < .5)
        t.log.append(("benih", benih))
        menunggu: List[dict] = []
        for _ke in range(R.randint(6, 9)):
            pilih = R.choice(["bayar", "lunas", "kirim", "retur", "retur", "retur_nanti", "proses", "balik", "turun", "turun", "naik", "naik"])
            dipegang = [r for r in t.dipegang() if not any(r in m["roll"] for m in menunggu)]
            aktif = [r for r in t.retur_ if r["aktif"]]
            sisa = await t.sisa()
            if pilih == "bayar" and sisa > 1000:
                await t.bayar(round(sisa * R.choice((.3, .5)), 0))
            elif pilih == "lunas" and sisa > 1:
                await t.bayar()
            elif pilih == "kirim" and not all(x["kirim"] for x in t.roll.values()):
                await t.kirim(R.choice((1, 2, None)))
            elif pilih in ("retur", "retur_nanti") and len(dipegang) > 1 and not menunggu:
                ret = await t.retur([R.choice(("refund", "store_credit")) for _ in range(R.choice((1, 1, 2)) if len(dipegang) > 2 else 1)],
                                    uang=pilih == "retur")
                if pilih == "retur_nanti":
                    menunggu.append(ret)
            elif pilih == "proses" and menunggu:
                await t.proses(menunggu.pop())
            elif pilih == "balik" and aktif and not menunggu:
                await t.balik(R.choice(aktif))
            elif pilih in ("turun", "naik"):
                f = R.choice((.5, .8, .9)) if pilih == "turun" else R.choice((1.05, 1.25))
                try:
                    await t.koreksi(f, pid=R.choice(t.pids))
                except AmendmentError as e:
                    assert "sudah diretur semua" in str(e), (e, t.log)
            else:
                continue
            await t.cocok()
        for m in menunggu:
            await t.proses(m)
        if not all(x["kirim"] for x in t.roll.values()):
            await t.kirim()
        if await t.sisa() > 1:
            await t.bayar()
        k = await t.cocok()   # tidak ada tagihan tersisa; lebih bayar pesanan yang harganya turun sebelum dikirim tetap uang mukanya
        assert k["piutang"] == pytest.approx(0, abs=.05) and k["sisa"] <= .05 and k["uang_muka"] == pytest.approx(max(0, -k["sisa"]) + k["lebih"], abs=.2), (k, t.log)
