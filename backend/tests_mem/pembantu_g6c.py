"""Pembantu uji G6-C — uang retur dari pesanan yang dibayar sebagian (dua roll @ 40 yd = 4.440.000, dibayar 40 %)."""
from typing import Any, Dict, List

from core_utils import now_iso
from pembantu_rqc import KSC, _so_terkirim, buat_qc2, proses_uang, setujui, uid
from pembantu_rqc_klaim import _w

NILAI, SISA = 2_220_000.0, 2_664_000.0      # nilai satu roll (dengan PPN) · sisa tagihan pesanan


async def pesanan(db, dunia, bayar: float = 0.4, panjang=(40.0, 40.0)) -> Dict[str, Any]:
    kode = [uid("X")[-6:].upper() for _ in panjang]
    so = await _so_terkirim(db, _w(dunia), dunia["sari"], [(k, p, {}) for k, p in zip(kode, panjang)], bayar=bayar)
    dunia["rolls"].update(so["rolls"])
    return {**so, "kode": kode, "roll": [so["rolls"][k]["id"] for k in kode]}


async def retur_dua(klien, h_sales, h, db, dunia, **kw) -> Dict[str, Any]:
    """Pesanan dibayar sebagian + satu retur disetujui per roll."""
    so = await pesanan(db, dunia, **kw)
    so["retur"] = []
    for k in so["kode"]:
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k}])
        await setujui(klien, h, r["id"])
        so["retur"].append(r["id"])
    return so


async def uang(klien, h, so, i: int, hasil: str = "refund", **kw):
    kw.setdefault("refund_account_id", so["rekening"])
    return await proses_uang(klien, h, so["retur"][i], {so["roll"][i]: hasil}, **kw)


async def buku(db, so, retur: List[str]) -> Dict[str, float]:
    o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    akun: Dict[str, float] = {}
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            akun[ln["account_code"]] = akun.get(ln["account_code"], 0) + float(ln.get("debit") or 0) - float(ln.get("credit") or 0)
    milik = [r for r in retur]
    for r in await db.sales_returns.find({"id": {"$in": retur}}, {"_id": 0, "id": 1, "settlements.id": 1}).to_list(20):
        milik += [f"{r['id']}:{e['id']}" for e in r.get("settlements") or []]
    hidup = {"ref_id": {"$in": milik}, "status": {"$ne": "void"}}
    cn = await db.credit_notes.find({"return_id": {"$in": retur}, "status": {"$ne": "void"}}, {"_id": 0}).to_list(20)
    from services import billing_schedule_service as bss
    jadwal = (await bss.lines_for_orders([o]))
    return {"sisa": round(o["grand_total"] - sum(p["amount"] for p in o["payments"]), 2), "piutang": round(akun.get("1-1200", 0), 2),
            "jadwal": round(sum(x["outstanding"] for x in jadwal[so["id"]]["rows"]), 2),
            "nota": round(sum(c["gross_amount"] for c in cn), 2), "potong": round(sum(c.get("ar_applied") or 0 for c in cn), 2),
            "tunai": round(sum([c["amount"] async for c in db.cash_transactions.find(hidup)]), 2),
            "saldo": round(sum([c["amount"] async for c in db.store_credit_ledger.find({**hidup, "type": "issue"})]), 2),
            "akun_saldo": round(-akun.get("2-1450", 0), 2), "ongkir": round(-akun.get("4-9000", 0), 2), "n": len(cn)}


async def cocok(db, so, awal: Dict[str, float], retur=None, **harap: float) -> Dict[str, float]:
    b = await buku(db, so, retur or so["retur"])
    assert b["sisa"] == b["jadwal"] >= 0, b
    assert round(b["sisa"] - awal["sisa"], 2) == round(b["piutang"] - awal["piutang"], 2) == -b["potong"], (awal, b)
    ongkir = round(b["ongkir"] - awal["ongkir"], 2)
    assert round(b["potong"] + b["tunai"] + b["saldo"] + ongkir, 2) == b["nota"], b
    assert round(b["akun_saldo"] - awal["akun_saldo"], 2) == b["saldo"], b
    assert {k: b[k] for k in harap} == harap, b
    return b


# ═══ Pesanan terkirim sebagian (putaran 4) ════════════════════════════════════════════════════════════════════════════
async def akun(db) -> Dict[str, float]:
    """Saldo debit akun uang pelanggan seluruh PT (uji membandingkan selisihnya)."""
    out: Dict[str, float] = {"kas": 0.0, "1-1200": 0.0, "2-1400": 0.0, "2-1450": 0.0}
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            k = "kas" if ln["account_code"].startswith("1-11") else ln["account_code"]
            if k in out:
                out[k] += float(ln.get("debit") or 0) - float(ln.get("credit") or 0)
    return out


class Alur:
    def __init__(self, klien, h, h_sales, db, dunia):
        self.klien, self.h, self.h_sales, self.db, self.dunia = klien, h, h_sales, db, dunia

    async def buka(self, bayar: float, terkirim: int = 2) -> "Alur":
        """`terkirim` roll @ 40 yd sudah dikirim, 80 yd lagi dipesan tetapi belum dikirim."""
        self.awal = await akun(self.db)
        self.titip0 = await self.titipan()
        self.kode = [uid("U")[-6:].upper() for _ in range(terkirim)]
        self.so = await _so_terkirim(self.db, _w(self.dunia), self.dunia["sari"], [(k, 40.0, {}) for k in self.kode],
                                     bayar=bayar, belum_kirim=80.0)
        self.dunia["rolls"].update(self.so["rolls"])
        await self.db.wms_tasks.insert_one({
            "id": uid("wt"), "flow_type": "outbound", "source_type": "sales_order", "status": "dispatched", "quantity": 40.0 * terkirim,
            "picked_qty": 40.0 * terkirim, "shipped_qty": 40.0 * terkirim, "order_id": self.so["id"], "order_number": self.so["number"],
            "product_id": self.dunia["produk"], "warehouse_id": self.dunia["gdj"], "entity_id": KSC, "unit": "yard",
            "created_at": now_iso()})
        return self

    async def pesanan(self) -> Dict[str, Any]:
        return await self.db.sales_orders.find_one({"id": self.so["id"]}, {"_id": 0})

    async def titipan(self) -> float:
        c = await self.db.customers.find_one({"id": self.dunia["sari"]["id"]}, {"_id": 0, "deposit_balance": 1})
        return round(float(c.get("deposit_balance") or 0), 2)

    async def bayar(self, jumlah: float) -> None:
        r = await self.klien.post("/api/ar-receipts", headers=self.h, json={
            "customer_id": self.dunia["sari"]["id"], "amount": jumlah, "method": "transfer", "entity_id": KSC,
            "account_id": self.dunia["rekening"], "reference_no": uid("TRF"),
            "allocations": [{"order_id": self.so["id"], "amount": jumlah}]})
        assert r.status_code == 200, r.text

    async def retur(self, hasil: str = "refund", kode: str = "") -> str:
        kode = kode or self.kode[0]
        [r] = await buat_qc2(self.klien, self.h_sales, self.dunia, [{"kode": kode}])
        await setujui(self.klien, self.h, r["id"])
        u = await proses_uang(self.klien, self.h, r["id"], {self.so["rolls"][kode]["id"]: hasil},
                              refund_account_id=self.dunia["rekening"])
        assert u.status_code == 200, u.text
        return r["id"]

    async def tutup_sisa(self) -> None:
        r = await self.klien.post(f"/api/sales-orders/{self.so['id']}/close-remaining", headers=self.h,
                                  json={"reason": "toko tidak jadi mengambil sisanya"})
        assert r.status_code == 200, r.text

    async def cocok(self, *, dipegang: int, uang_muka: float = 0.0, saldo: float = 0.0, titipan: float = 0.0) -> None:
        """Yang ditanggung pelanggan (uangnya di kas + piutangnya − yang masih jadi miliknya) = barang yang dipegangnya."""
        b = {k: round(v - self.awal[k], 2) + 0.0 for k, v in (await akun(self.db)).items()}
        assert round(sum(b.values()), 2) == dipegang * NILAI, (b, dipegang)
        assert (b["1-1200"], -b["2-1450"], -b["2-1400"]) == (0.0, saldo, round(uang_muka + titipan, 2)), b
        assert round(await self.titipan() - self.titip0, 2) == titipan, b
