"""FINANCE — Laporan Arus Kas (Cash Flow Statement). FN-04: klasifikasi per jurnal kas
(bukan selisih saldo per prefix akun) — lihat cash_flow_statement.

Diturunkan sepenuhnya dari `journal_entries` (SSOT double-entry), konsisten dgn
Laba-Rugi & Neraca. Prinsip identitas kas:

    ΔKas = -Δ(Aset non-kas) + Δ(Kewajiban) + Δ(Ekuitas + Laba/Rugi P&L)

Karena setiap jurnal seimbang (Σdebit = Σkredit), untuk SETIAP akun non-kas
kontribusi kas = -(Δ(debit−credit)) dan totalnya PASTI = Δ saldo kas. Jurnal
penutup (source_type="closing") DIKECUALIKAN (tak menyentuh kas; menjaga label
Laba bersih tetap operasional & ekuitas hanya gerakan modal riil).

Klasifikasi:
- Operasi   : Laba bersih (akun P&L) + perubahan modal kerja (aset lancar
              non-kas 1-1xxx & kewajiban lancar 2-1xxx).
- Investasi : perubahan aset tetap/non-lancar (1-2xxx dst).
- Pendanaan : perubahan ekuitas (3-xxxx) + kewajiban jangka panjang (2-2xxx+).

PK-41 (RP-06) — metode langsung, digolongkan per JENIS TRANSAKSI: tiap jurnal kas lebih dulu ditanya ke
`report_basis.golongan_arus_kas` (saldo awal rekening → kas awal, bukan arus periode; aset tetap / akun aset tidak lancar →
seluruh kasnya investasi; pinjaman antar-PT → pendanaan bagi peminjam, investasi bagi pemberi pinjaman); jurnal lain
memakai aturan akun lawan di atas. Akun kas dari `report_basis.kode_kas` (pemetaan akun + tanda di bagan akun).
"""
import asyncio
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from services import financial_statement_service as fs

EPS = 0.005
# Kas Besar/Bank + Kas Kecil — dua akun kas BAWAAN (selalu tampil sebagai baris posisi kas). Kumpulan akun kas yang
# dijumlah semua pembaca saldo kas (Arus Kas, posisi kas Rekening, Dasbor Keuangan, Proyeksi) = `report_basis.kode_kas`
# (bawaan ∪ pemetaan ∪ riwayat ∪ tanda `is_cash`, termasuk sub-akun rekening — Kas & Bank 1).
CASH_CODES = {"1-1100", "1-1110"}
METHOD_LABEL = "Metode langsung: tiap jurnal kas digolongkan menurut jenis transaksinya."


def _is_cash(code: str) -> bool:
    return code in CASH_CODES


def _raw(agg: Dict[str, Dict[str, float]], code: str) -> float:
    v = agg.get(code, {"debit": 0.0, "credit": 0.0})
    return float(v.get("debit", 0) or 0) - float(v.get("credit", 0) or 0)


def _section(atype: str, code: str) -> str:
    if atype in ("income", "expense"):
        return "pnl"
    if atype == "asset":
        return "investing" if code.startswith("1-2") else "operating"
    if atype == "liability":
        return "operating" if code.startswith("2-1") else "financing"
    if atype == "equity":
        return "financing"
    return "operating"


def split_journal_cash(lines: List[Dict[str, Any]], cash: set) -> List[tuple]:
    """G3 V3-CF-01 — pecah tiap lawan akun jadi (porsi kas, porsi nonkas).

    Kas bersih jurnal C = Σ(debit−kredit) akun kas. Hanya lawan akun yang searah dengan C
    (sisi yang dibayar/diterima tunai) yang menerima porsi kas, pro-rata nilainya; sisanya
    + lawan akun berlawanan arah (mis. AP/AR yang menampung sisa) = nonkas. Σ porsi kas = C.
    """
    c = sum(float(ln.get("debit", 0) or 0) - float(ln.get("credit", 0) or 0)
            for ln in lines if ln["account_code"] in cash)
    eff: Dict[str, float] = {}
    for ln in lines:
        if ln["account_code"] in cash:
            continue
        code = ln["account_code"]
        eff[code] = eff.get(code, 0.0) - (float(ln.get("debit", 0) or 0) - float(ln.get("credit", 0) or 0))
    same = sum(v for v in eff.values() if v * c > 0)
    ratio = (c / same) if abs(c) > EPS and abs(same) > EPS else 0.0
    out = []
    for code, v in eff.items():
        cash_amt = v * ratio if v * c > 0 else 0.0
        out.append((code, cash_amt, v - cash_amt))
    return out


def _paksa_golongan(lines: List[Dict[str, Any]], cash: set, section: str,
                    amap: Dict[str, Dict[str, Any]]) -> List[tuple]:
    """PK-41 — SELURUH kas jurnal masuk golongan `section`: dibagi pro-rata ke akun lawan searah kas yang golongan
    akunnya `section` (mis. aset tetap untuk hasil pelepasan), atau — bila tidak ada — ke semua akun lawan searah kas.
    Σ porsi = kas bersih jurnal; laba/rugi pelepasan tidak lagi dipecah ke operasi."""
    rows = split_journal_cash(lines, cash)
    c = sum(float(ln.get("debit", 0) or 0) - float(ln.get("credit", 0) or 0)
            for ln in lines if ln["account_code"] in cash)
    eff = {code: cash_amt + noncash for code, cash_amt, noncash in rows}
    same = {code: v for code, v in eff.items() if v * c > 0}
    pilih = {code: v for code, v in same.items() if _section(amap.get(code, {}).get("type", ""), code) == section} \
        or same or ({max(eff, key=lambda k: abs(eff[k])): 1.0} if eff else {})
    base = sum(pilih.values())
    if not pilih or abs(base) <= 1e-12:
        return []
    return [(code, c * v / base) for code, v in pilih.items()]


async def _jurnal_kas(q: Dict[str, Any], cash: set, kas_inv: set) -> List[Dict[str, Any]]:
    """G5-D — jurnal yang menyentuh akun kas, siap digolongkan. Jurnal dua baris yang seimbang (hampir semuanya: satu kas, satu
    lawan) dijumlah di database per jenis dan pasangan akun, karena seluruh kasnya jatuh ke lawan yang sama; sisanya (lebih dari
    dua baris, tidak seimbang, atau dari transaksi kas investasi) dibaca satu per satu."""
    from db import db
    kolom = {"_id": 0, "lines": 1, "source_type": 1, "source_id": 1}
    q = {"$and": [q, {"lines.account_code": {"$in": sorted(cash)}}]}
    biasa = {"source_id": {"$nin": sorted(kas_inv)}}

    def bersih(i: int) -> Dict[str, Any]:
        return {"$subtract": [{"$ifNull": [f"$l{i}.debit", 0]}, {"$ifNull": [f"$l{i}.credit", 0]}]}
    jumlah = {"$add": ["$a", "$b"]}
    pas = {"$and": [{"$eq": ["$n", 2]}, {"$lt": [jumlah, 1e-9]}, {"$gt": [jumlah, -1e-9]},
                    {"$or": [{"$gt": ["$a", EPS]}, {"$lt": ["$a", -EPS]}]}]}
    out: List[Dict[str, Any]] = []
    async for g in db.journal_entries.aggregate([
            {"$match": {"$and": [q, biasa]}},
            {"$project": {"_id": 0, "s": "$source_type", "akun": "$lines.account_code", "n": {"$size": "$lines"},
                          "l0": {"$arrayElemAt": ["$lines", 0]}, "l1": {"$arrayElemAt": ["$lines", 1]}}},
            {"$project": {"s": 1, "akun": 1, "n": 1, "a": bersih(0), "b": bersih(1)}},
            {"$group": {"_id": {"s": "$s", "akun": "$akun", "pas": pas}, "a": {"$sum": "$a"}, "b": {"$sum": "$b"}}}]):
        k, akun = g["_id"], list(g["_id"].get("akun") or [])
        if k["pas"] and len(akun) == 2 and all(akun):
            out.append({"source_type": k.get("s"), "lines": [{"account_code": akun[0], "debit": g["a"], "credit": 0},
                                                             {"account_code": akun[1], "debit": g["b"], "credit": 0}]})
            continue
        async for je in db.journal_entries.find({"$and": [q, biasa, {"source_type": k.get("s"), "lines.account_code": {"$all": akun}}]}, kolom):
            net = [float(ln.get("debit") or 0) - float(ln.get("credit") or 0) for ln in je["lines"]]
            seimbang = len(net) == 2 and abs(sum(net)) < 1e-9 and abs(net[0]) > EPS
            if [ln["account_code"] for ln in je["lines"] if "account_code" in ln] == akun and seimbang == bool(k["pas"]):
                out.append(je)
    if kas_inv:
        out += [je async for je in db.journal_entries.find({"$and": [q, {"source_id": {"$in": sorted(kas_inv)}}]}, kolom)]
    return out


async def cash_flow_statement(start: Optional[str] = None, end: Optional[str] = None,
                              scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """FN-04 — klasifikasi PER JURNAL: hanya jurnal yang menyentuh akun kas yang menghasilkan
    arus kas; lawan akunnya menentukan aktivitas. Jurnal nonkas (penyusutan, reclass, beli aset
    kredit, akrual) = 0 dan diungkapkan terpisah bila menyentuh akun investasi/pendanaan.

    PK-41 (RP-06) — tiap jurnal kas lebih dulu ditanya ke `report_basis.golongan_arus_kas`; kas jurnal saldo awal
    rekening yang bertanggal di periode ini = `opening_balance_additions` (menambah kas awal: `begin_cash_adjusted`),
    bukan arus pendanaan; `net_change` tidak memuatnya."""
    from services import report_basis as rb
    amap = await fs._accounts_map(scope)
    cash = await rb.kode_kas(scope)
    kas_inv = await rb.kas_investasi(scope)   # G6-C putaran perbaikan 1 — pelunasan piutang pelepasan aset

    q: Dict[str, Any] = {"status": {"$ne": "void"}, "source_type": {"$ne": "closing"}, **(scope or {})}
    df: Dict[str, str] = {}
    if start:
        df["$gte"] = fs._day_start(start)
    if end:
        df["$lte"] = fs._day_end(end)
    if df:
        q["date"] = df

    async def _kosong() -> Dict[str, Dict[str, float]]:
        return {}
    begin_agg, end_agg, jurnal = await asyncio.gather(
        fs._aggregate(scope, {"$lt": fs._day_start(start)}, include_closing=False) if start else _kosong(),
        fs._aggregate(scope, {"$lte": fs._day_end(end)} if end else None, include_closing=False),
        _jurnal_kas(q, cash, kas_inv))
    begin_cash = sum(_raw(begin_agg, c) for c in cash)
    end_cash = sum(_raw(end_agg, c) for c in cash)
    buckets: Dict[str, Dict[str, float]] = {"pnl": {}, "operating": {}, "investing": {}, "financing": {}}
    # G5-D — jurnal tanpa akun kas hanya menyumbang pengungkapan nonkas: gerak akun investasi & pendanaan seluruh periode
    # (dari dua penjumlahan di atas) dikurangi gerak yang berasal dari jurnal kas.
    noncash: Dict[str, float] = {
        c: _raw(begin_agg, c) - _raw(end_agg, c) for c in {*begin_agg, *end_agg} - cash
        if _section(amap.get(c, {}).get("type", ""), c) in ("investing", "financing")}
    opening_add = 0.0
    for je in jurnal:
        lines = [ln for ln in je.get("lines", []) if ln.get("account_code")]
        for ln in lines:
            if ln["account_code"] in noncash:
                noncash[ln["account_code"]] += float(ln.get("debit", 0) or 0) - float(ln.get("credit", 0) or 0)
        kas_jurnal = sum(float(ln.get("debit", 0) or 0) - float(ln.get("credit", 0) or 0)
                         for ln in lines if ln["account_code"] in cash)
        gol = rb.golongan_arus_kas({**je, "lines": lines}, cash, amap, kas_inv) if abs(kas_jurnal) > EPS else None
        if gol == "saldo_awal":
            opening_add += kas_jurnal
            continue
        if gol in ("investing", "financing"):
            for code, amt in _paksa_golongan(lines, cash, gol, amap):
                buckets[gol][code] = buckets[gol].get(code, 0.0) + amt
            continue
        for code, cash_amt, noncash_amt in split_journal_cash(lines, cash):
            sec = _section(amap.get(code, {}).get("type", ""), code)
            if abs(cash_amt) > 1e-9:
                buckets[sec][code] = buckets[sec].get(code, 0.0) + cash_amt
            if abs(noncash_amt) > 1e-9 and sec in ("investing", "financing"):
                noncash[code] = noncash.get(code, 0.0) + noncash_amt

    def _lines(d: Dict[str, float]) -> List[Dict[str, Any]]:
        return sorted(({"code": c, "name": amap.get(c, {}).get("name", c), "amount": round(v, 2)}
                       for c, v in d.items() if abs(v) > EPS), key=lambda x: x["code"])

    operating_wc = _lines(buckets["operating"])
    investing = _lines(buckets["investing"])
    financing = _lines(buckets["financing"])
    net_income = round(sum(buckets["pnl"].values()), 2)
    wc_total = round(sum(l["amount"] for l in operating_wc), 2)
    operating_total = round(net_income + wc_total, 2)
    investing_total = round(sum(l["amount"] for l in investing), 2)
    financing_total = round(sum(l["amount"] for l in financing), 2)
    net_change = round(operating_total + investing_total + financing_total, 2)
    end_cash_r = round(end_cash, 2)
    begin_cash_r = round(begin_cash, 2)
    opening_add_r = round(opening_add, 2)
    begin_adj = round(begin_cash_r + opening_add_r, 2)
    computed_end = round(begin_adj + net_change, 2)

    return {
        "period": {"start": start or "", "end": end or ""},
        "method": "direct_by_source",
        "method_label": METHOD_LABEL,
        "allocation": "pro_rata_cash_side",
        "cash_accounts": sorted(cash),
        "operating": {
            "label": "Arus Kas dari Aktivitas Operasi",
            "net_income": net_income,
            "net_income_label": "Penerimaan/pengeluaran kas atas pendapatan & beban",
            "working_capital": operating_wc,
            "total": operating_total,
        },
        "investing": {"label": "Arus Kas dari Aktivitas Investasi", "lines": investing, "total": investing_total},
        "financing": {"label": "Arus Kas dari Aktivitas Pendanaan", "lines": financing, "total": financing_total},
        "noncash_disclosure": {
            "label": "Transaksi investasi/pendanaan nonkas (tidak memengaruhi kas)",
            "lines": _lines(noncash)},
        "net_change": net_change,
        "begin_cash": begin_cash_r,
        "opening_balance_additions": opening_add_r,
        "opening_balance_label": "Saldo awal rekening yang didaftarkan periode ini",
        "begin_cash_adjusted": begin_adj,
        "end_cash": computed_end,
        "end_cash_actual": end_cash_r,
        "reconciled": abs(computed_end - end_cash_r) < 0.5,
        "generated_at": now_iso(),
    }
