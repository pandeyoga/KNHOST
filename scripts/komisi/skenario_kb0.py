"""Data uji banding mesin komisi KB-0 (paket G2-B) — satu skenario per butir peta dampak.

Dipakai `banding_mesin_komisi.py skenario`: modul ini HANYA menyisipkan dokumen mentah (pesanan, pembayaran, nota kredit
retur, catatan finalisasi, akun, karyawan) ke basis data TIRUAN yang sudah menyala, lalu mengembalikan daftar hitungan.
Tidak memakai fungsi baru paket KB-0, jadi sama persis untuk pohon kode lama (`a75ae29`) dan baru.

PT `ent_ksc`; tarif kategori `KB0UJI` Rp 500/m tanpa batas margin. Pesanan baku 200 m @ 50.000 = 10.000.000 (komisi
penuh 100.000) atau 1.000 m @ 10.000 = 10.000.000 (komisi penuh 500.000).

Butir (sales sendiri per butir; "beku" = bulan dengan catatan finalisasi `commission_carry_balances` sebelum paket KB-0,
`total` = angka yang difinalkan):
  D26_jenis_uang          Nov · A: kas 9 jt + hapus sisa 1 jt; B: kas 8,5 jt + nota kredit 1 jt + saldo kredit 0,5 jt
  D26_bulan_beku          Okt beku (100.000) · kas 9 jt + hapus sisa 1 jt
  D15_retur_sesudah_final Okt beku (500.000) lunas 1.000 m · retur 200 m 15 Nov (nota jadi saldo kredit)
  D15_retur_sebelum_bayar Nov · retur 200 m 5 Nov (nota 2 jt dialokasikan) + kas 8 jt 20 Nov
  D16_retur_tukar         Okt beku (500.000) lunas 1.000 m · retur tukar 100 m 10 Nov + pengganti 100 m dibayar saldo kredit
  D05_pindah_pelanggan    Nov · pesanan tanpa tim berpotret sales D; pelanggan kini milik sales C
  D09_walkin              Nov · walk-in dibuat sales S (potret S); walk-in dibuat Admin (potret "Tanpa sales")
  D27_bayar_mundur        Sep beku (0, final 2 Okt) · bayar 10 jt bertanggal 28 Sep, dicatat 5 Okt
  D31_akrual              Nov · dua sales lunas 100.000: satu karyawan PT (bisa digaji), satu tanpa karyawan; akrual
                          dibukukan lalu dihitung ULANG (putaran 1, b2-C1)
  D15_retur_per_roll      Okt beku (500.000) lunas 1.000 m · nota per roll 15 Nov: Refund 100 m, Tukar 100 m, Diskon 100 m
  D09_walkin_lintas_versi Okt beku (0) walk-in sales S lunas Okt (aturan lama: S tidak berkomisi) · retur 200 m 15 Nov
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

KSC = "ent_ksc"
KAT = "KB0UJI"
NOV, OKT, SEP = "2026-11", "2026-10", "2026-09"


def _items(qty: float, harga: float) -> List[Dict[str, Any]]:
    return [{"product_id": "prd_kb0uji", "sku": "KB0UJI", "product_name": "Kain Uji KB-0", "category": KAT,
             "quantity": qty, "base_quantity": qty, "unit": "meter", "base_unit": "meter", "price": harga,
             "line_total": qty * harga, "discount_percent": 0, "unit_cost": 0}]


def _bayar(jumlah: float, kind: str, tgl: str, **lain) -> Dict[str, Any]:
    return {"id": f"pay_kb0_{kind}_{int(jumlah)}_{tgl[:10]}_{lain.pop('n', 0)}", "kind": kind, "amount": jumlah,
            "date": tgl, "created_at": tgl, **lain}


def _jam(tgl: str) -> str:
    return f"{tgl}T03:00:00+00:00"


class Pengisi:
    def __init__(self, db):
        self.db = db
        self.hitung: List[Dict[str, Any]] = []
        self.akrual: List[Dict[str, Any]] = []
        self._n = 0

    async def sales(self, kode: str) -> str:
        uid = f"usr_kb0_{kode}"
        await self.db.users.insert_one({"id": uid, "name": f"Sales KB0 {kode}", "email": f"kb0.{kode}@uji.id",
                                        "role": "sales", "status": "active", "home_entity_id": KSC,
                                        "allowed_entity_ids": [KSC], "created_at": _jam("2026-01-01")})
        return uid

    async def pelanggan(self, kode: str, owner: str = "", **lain) -> str:
        cid = f"cus_kb0_{kode}"
        await self.db.customers.insert_one({"id": cid, "name": f"Toko KB0 {kode}", "entity_id": KSC, "status": "active",
                                            "assigned_sales_id": owner, **lain})
        return cid

    async def pesanan(self, kode: str, cid: str, bayar: List[Dict[str, Any]], *, qty: float = 200, harga: float = 50_000,
                      dibuat: str = _jam("2026-11-02"), team: Optional[List[Dict[str, Any]]] = None,
                      potret: Optional[List[Dict[str, Any]]] = None, **lain) -> str:
        so = f"so_kb0_{kode}"
        doc = {"id": so, "number": f"SO/KB0/{kode.upper()}", "entity_id": KSC, "customer_id": cid,
               "status": "completed", "items": _items(qty, harga), "subtotal": qty * harga, "grand_total": qty * harga,
               "payments": bayar, "created_at": dibuat, **lain}
        if team:
            doc["sales_team"] = team
        if potret is not None:
            doc["sales_attribution"] = potret
        await self.db.sales_orders.insert_one(doc)
        return so

    async def beku(self, sid: str, bulan: str, total: float, waktu: str) -> None:
        await self.db.commission_carry_balances.insert_one({
            "id": f"cmsb_kb0_{sid}_{bulan}", "entity_id": KSC, "sales_id": sid, "period": bulan, "carry_out": 0.0,
            "carry_in": 0.0, "commission_raw": total, "total": total, "journal_id": "", "finalized_at": waktu,
            "source": "uji", "recorded_at": waktu, "recorded_by": "uji"})

    async def retur(self, so: str, qty: float, waktu: str, *, jenis: str = "", settlement: str = "store_credit") -> str:
        rid = f"ret_kb0_{so}"
        await self.db.sales_returns.insert_one({"id": rid, "number": f"RT-{so[-6:]}", "order_id": so, "entity_id": KSC,
                                                "status": "credit_settled", "outcome": "store_credit",
                                                "return_type": jenis, "settled_at": waktu,
                                                "items": [{"product_id": "prd_kb0uji", "quantity_returned": qty}]})
        await self.db.credit_notes.insert_one({"id": f"cn_{rid}", "number": f"CN-{so[-6:]}", "order_id": so,
                                               "return_id": rid, "entity_id": KSC, "status": "posted",
                                               "outcome": "store_credit", "settlement": settlement,
                                               "lines": [{"product_id": "prd_kb0uji", "quantity": qty,
                                                          "line_total": qty * 10_000}],
                                               "net_amount": qty * 10_000, "gross_amount": qty * 10_000,
                                               "created_at": waktu})
        return rid

    def baris(self, butir: str, sid: str, period: str, beku: Optional[float] = None) -> None:
        self.hitung.append({"butir": butir, "entity_id": KSC, "sales_id": sid, "period": period, "beku": beku})


async def isi(db) -> Dict[str, List[Dict[str, Any]]]:
    """Sisipkan semua skenario → `{"hitung": [...], "akrual": [...]}`."""
    p = Pengisi(db)
    await db.incentive_rates.insert_one({"id": "rate_kb0uji", "entity_id": KSC, "category": KAT, "per_unit_amount": 500.0,
                                         "margin_cap_pct": 0.0, "status": "active"})
    nov = _jam("2026-11-10")

    s = await p.sales("d26")
    c = await p.pelanggan("d26", s)
    await p.pesanan("d26a", c, [_bayar(9_000_000, "kas", nov), _bayar(1_000_000, "hapus_sisa", nov)])
    await p.pesanan("d26b", c, [_bayar(8_500_000, "kas", nov), _bayar(1_000_000, "nota_kredit", nov),
                                _bayar(500_000, "saldo_kredit", nov)])
    p.baris("D26_jenis_uang", s, NOV)

    s = await p.sales("d26beku")
    c = await p.pelanggan("d26beku", s)
    okt = _jam("2026-10-10")
    await p.pesanan("d26beku", c, [_bayar(9_000_000, "kas", okt), _bayar(1_000_000, "hapus_sisa", okt)],
                    dibuat=_jam("2026-10-02"))
    await p.beku(s, OKT, 100_000.0, _jam("2026-11-01"))
    p.baris("D26_bulan_beku", s, OKT, beku=100_000.0)

    s = await p.sales("d15a")
    c = await p.pelanggan("d15a", s)
    so = await p.pesanan("d15a", c, [_bayar(10_000_000, "kas", okt)], qty=1000, harga=10_000, dibuat=_jam("2026-10-02"))
    await p.beku(s, OKT, 500_000.0, _jam("2026-11-01"))
    await p.retur(so, 200, _jam("2026-11-15"))
    p.baris("D15_retur_sesudah_final", s, OKT, beku=500_000.0)
    p.baris("D15_retur_sesudah_final", s, NOV)

    s = await p.sales("d15b")
    c = await p.pelanggan("d15b", s)
    so = await p.pesanan("d15b", c, [_bayar(2_000_000, "nota_kredit", _jam("2026-11-05")),
                                     _bayar(8_000_000, "kas", _jam("2026-11-20"))],
                         qty=1000, harga=10_000, dibuat=_jam("2026-11-01"))
    await p.retur(so, 200, _jam("2026-11-05"), settlement="ar")
    p.baris("D15_retur_sebelum_bayar", s, NOV)

    s = await p.sales("d16")
    c = await p.pelanggan("d16", s)
    so = await p.pesanan("d16", c, [_bayar(10_000_000, "kas", okt)], qty=1000, harga=10_000, dibuat=_jam("2026-10-02"),
                         team=[{"sales_id": s, "role": "pic", "split_pct": 100.0}],
                         potret=[{"sales_id": s, "split": 1.0}])
    await p.beku(s, OKT, 500_000.0, _jam("2026-11-01"))
    rid = await p.retur(so, 100, _jam("2026-11-10"), jenis="penggantian")
    await p.pesanan("d16ganti", c, [_bayar(1_000_000, "saldo_kredit", nov)], qty=100, harga=10_000,
                    dibuat=_jam("2026-11-12"), team=[{"sales_id": s, "role": "pic", "split_pct": 100.0}],
                    potret=[{"sales_id": s, "split": 1.0}], replacement_for_return={"return_id": rid})
    p.baris("D16_retur_tukar", s, OKT, beku=500_000.0)
    p.baris("D16_retur_tukar", s, NOV)

    s_c, s_d = await p.sales("d05c"), await p.sales("d05d")
    c = await p.pelanggan("d05", s_c)   # pesanan dibuat D; pelanggan sesudahnya dipindah ke C
    await p.pesanan("d05", c, [_bayar(10_000_000, "kas", nov)], potret=[{"sales_id": s_d, "split": 1.0}])
    p.baris("D05_pindah_pelanggan", s_c, NOV)
    p.baris("D05_pindah_pelanggan", s_d, NOV)

    s = await p.sales("d09")
    c = await p.pelanggan("d09walkin", "", shared_walk_in=True)
    await p.pesanan("d09s", c, [_bayar(10_000_000, "kas", nov)], potret=[{"sales_id": s, "split": 1.0}], sales_id=s,
                    created_by=s)
    await p.pesanan("d09adm", c, [_bayar(10_000_000, "kas", nov)], potret=[{"sales_id": "", "split": 1.0}],
                    sales_id=None, created_by="user_admin_01")
    p.baris("D09_walkin", s, NOV)

    s = await p.sales("d27")
    c = await p.pelanggan("d27", s)
    await p.pesanan("d27", c, [_bayar(10_000_000, "kas", _jam("2026-09-28"), recorded_at=_jam("2026-10-05"))],
                    dibuat=_jam("2026-09-01"))
    await p.beku(s, SEP, 0.0, _jam("2026-10-02"))
    p.baris("D27_bayar_mundur", s, SEP, beku=0.0)
    p.baris("D27_bayar_mundur", s, OKT)

    s_gaji, s_tanpa = await p.sales("d31gaji"), await p.sales("d31tanpa")
    for kode, sid in (("d31gaji", s_gaji), ("d31tanpa", s_tanpa)):
        c = await p.pelanggan(kode, sid)
        await p.pesanan(kode, c, [_bayar(10_000_000, "kas", nov)])
    await db.hr_employees.insert_one({
        "id": "emp_kb0_d31gaji", "code": "EMP-KB0-D31", "name": "Sales KB0 d31gaji", "entity_id": KSC,
        "user_id": s_gaji, "status": "active", "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0",
        "bpjs_kes_enabled": False, "bpjs_tk_enabled": False, "join_date": "2025-01-01",
        "created_at": "2025-01-01T00:00:00+00:00"})
    p.akrual.append({"butir": "D31_akrual", "entity_id": KSC, "period": NOV, "sales_ids": [s_gaji, s_tanpa]})

    # putaran 1 (b1-I2) — retur per roll campuran
    s = await p.sales("d15roll")
    c = await p.pelanggan("d15roll", s)
    so = await p.pesanan("d15roll", c, [_bayar(10_000_000, "kas", okt)], qty=1000, harga=10_000,
                         dibuat=_jam("2026-10-02"))
    await p.beku(s, OKT, 500_000.0, _jam("2026-11-01"))
    rid = f"ret_kb0_{so}"
    await db.sales_returns.insert_one({"id": rid, "number": "RT-ROLL", "order_id": so, "entity_id": KSC,
                                       "status": "settled", "return_type": "retur",
                                       "roll_outcomes": {"r1": {"outcome": "refund"}, "r2": {"outcome": "exchange"},
                                                         "r3": {"outcome": "discount"}}})
    await db.credit_notes.insert_one({"id": f"cn_{rid}", "number": "CN-ROLL", "order_id": so, "return_id": rid,
                                      "entity_id": KSC, "status": "posted", "outcome": "per_roll",
                                      "settlement": "per_roll", "settlement_id": "rst_kb0",
                                      "lines": [{"product_id": "prd_kb0uji", "quantity": 100, "line_total": 1_000_000,
                                                 "outcome": "refund"},
                                                {"product_id": "prd_kb0uji", "quantity": 100, "line_total": 1_000_000,
                                                 "outcome": "exchange"},
                                                {"product_id": "prd_kb0uji", "quantity": 100, "line_total": 300_000,
                                                 "outcome": "discount"}],
                                      "gross_amount": 2_300_000, "created_at": _jam("2026-11-15")})
    p.baris("D15_retur_per_roll", s, OKT, beku=500_000.0)
    p.baris("D15_retur_per_roll", s, NOV)

    # putaran 1 (b1-I1) — koreksi lintas versi memakai bobot versi bulan bayar asal
    s = await p.sales("d09lv")
    c = await p.pelanggan("d09lvwalkin", "", shared_walk_in=True)
    so = await p.pesanan("d09lv", c, [_bayar(10_000_000, "kas", okt)], qty=1000, harga=10_000,
                         dibuat=_jam("2026-10-02"), potret=[{"sales_id": s, "split": 1.0}], sales_id=s, created_by=s)
    await p.beku(s, OKT, 0.0, _jam("2026-11-01"))
    await p.retur(so, 200, _jam("2026-11-15"))
    p.baris("D09_walkin_lintas_versi", s, OKT, beku=0.0)
    p.baris("D09_walkin_lintas_versi", s, NOV)
    return {"hitung": p.hitung, "akrual": p.akrual}
