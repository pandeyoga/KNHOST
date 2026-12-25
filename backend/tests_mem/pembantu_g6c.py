"""Pembantu uji G6-C — uang retur dari pesanan yang dibayar sebagian (dua roll @ 40 yd = 4.440.000, dibayar 40 %)."""
from typing import Any, Dict, List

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
