"""G7-T (UANG-12) — invarian PROSES TERHENTI (lapisan `terhenti` di `verify_data_integrity.py`): sisa proses yang mati di
tengah transaksi, yang tidak ditangkap invarian lain.

INV-HENTI-01  tidak ada proses terhenti lebih dari 10 menit: dokumen berstatus antara (`posting_registry.terhenti`), kunci
              dokumen (`saga_lock`), belahan roll yang belum lahir. Jalan keluarnya: Keuangan › Posting Gagal, tombol
              Lanjutkan, dan Pengaturan › Kunci Saga.
INV-HENTI-02  kas batal: jurnalnya dibalik tepat satu kali.
INV-HENTI-03  saldo kredit toko tidak minus.
INV-HENTI-04  retur beli dari tolak QC tidak meminta barang lebih banyak daripada yang keluar lewat retur itu.
INV-HENTI-05  roll yang sudah diambil untuk pesanan yang masih berjalan tidak berstatus bebas.
INV-HENTI-06  transaksi antar-PT yang batal: jurnal konfirmasinya dibalik di KEDUA PT.
INV-HENTI-07  satu sumber eliminasi antar-PT = satu entri per bulan.
INV-HENTI-08  (WARN) buku saldo kredit per PT = saldo akun 2-1450.

`periksa_terhenti(db)` murni (dipakai uji dan `scripts/periksa_data_putus.py`)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

EPS = 0.01
KETERANGAN = {
    "INV-HENTI-01": ("proses terhenti lebih dari 10 menit", "→ buka Keuangan › Posting Gagal atau Pengaturan › Kunci Saga, tekan Lanjutkan"),
    "INV-HENTI-02": ("kas batal yang jurnalnya tidak dibalik tepat sekali", "→ Keuangan › Posting Gagal, lalu periksa jurnal pembaliknya"),
    "INV-HENTI-03": ("saldo kredit toko minus", "→ `scripts/periksa_data_putus.py`; penutupannya keputusan Finance"),
    "INV-HENTI-04": ("retur tolak-QC tanpa barang keluar yang cukup", "→ tolak returnya, atau lanjutkan keputusan QC tugas itu"),
    "INV-HENTI-05": ("roll terambil untuk pesanan berjalan tetapi berstatus bebas", "→ periksa fisik lalu cadangkan ulang lewat Ganti Roll"),
    "INV-HENTI-06": ("transaksi antar-PT batal, jurnalnya dibalik di satu PT saja", "→ Keuangan › Posting Gagal (Batal Transaksi Antar-PT)"),
    "INV-HENTI-07": ("eliminasi antar-PT kembar", "→ buka laporan konsolidasi bulan itu; sinkron berikutnya menyisakan satu"),
    "INV-HENTI-08": ("buku saldo kredit ≠ saldo akun 2-1450", "→ telusuri jurnal 2-1450 yang bukan dari buku saldo kredit"),
}


async def _terhenti(db) -> List[str]:
    from routers.saga_locks import LOCKED_COLLECTIONS
    from services import posting_registry as reg
    from services.niat import batas_basi
    out: List[str] = []
    for kind, spec in reg.KINDS.items():
        async for d in db[spec["collection"]].find(reg.terhenti(kind), {"_id": 0}):
            out += [f"{spec['label']} {b['number']}" for b in reg.rows_of(kind, d) if b.get("terhenti")]
    for coll in LOCKED_COLLECTIONS:
        async for d in db[coll].find({"saga_lock.started_at": {"$lt": batas_basi()}}, {"_id": 0, "id": 1, "number": 1, "saga_lock.action": 1}):
            out.append(f"kunci {d['saga_lock'].get('action')} pada {coll} {d.get('number') or d['id']}")
    async for r in db.inventory_rolls.find({"belah_tertunda.at": {"$lt": batas_basi()}}, {"_id": 0, "id": 1, "roll_no": 1}):
        out.append(f"belahan roll {r.get('roll_no') or r['id']}")
    return out


async def _kas_batal(db) -> List[str]:
    batal = {k["id"]: k.get("number") or k["id"] async for k in db.cash_transactions.find(
        {"status": "void"}, {"_id": 0, "id": 1, "number": 1})}
    asli, balik = {}, {}   # id kas → jumlah jurnal
    async for j in db.journal_entries.find({"source_type": {"$in": ["cash_transaction", "cash_transaction_void"]},
                                            "source_id": {"$in": list(batal)}, "status": {"$ne": "void"}},
                                           {"_id": 0, "source_type": 1, "source_id": 1}):
        wadah = asli if j["source_type"] == "cash_transaction" else balik
        wadah[j["source_id"]] = wadah.get(j["source_id"], 0) + 1
    return [f"{batal[i]}: {n} jurnal, {balik.get(i, 0)} pembalik" for i, n in sorted(asli.items()) if balik.get(i, 0) != n]


async def saldo_kredit(db) -> Dict[tuple, float]:
    """{(PT, pelanggan): saldo} dari buku saldo pelanggan; baris batal tidak dihitung, sama dengan `store_credit_service.balance`."""
    out: Dict[tuple, float] = {}
    async for g in db.store_credit_ledger.aggregate([{"$match": {"status": {"$ne": "void"}}}, {"$group": {
            "_id": {"e": "$entity_id", "c": "$customer_id"}, "s": {"$sum": "$amount"}}}]):
        out[(g["_id"].get("e") or "", g["_id"].get("c") or "")] = round(float(g["s"] or 0), 2)
    return out


async def _retur_qc(db) -> List[str]:
    from services.purchase_return_service import _barang_retur_qc_ada
    out = []
    async for r in db.purchase_returns.find({"source": "qc_reject", "status": {"$nin": ["rejected", "cancelled"]}}, {"_id": 0}):
        try:
            await _barang_retur_qc_ada(r)
        except ValueError:
            out.append(f"{r.get('number') or r['id']} ({r.get('status')})")
    return out


async def _roll_bebas(db) -> List[str]:
    diambil: Dict[str, str] = {}
    async for t in db.wms_tasks.find({"flow_type": "outbound", "source_type": "sales_order",
                                      "status": {"$nin": ["dispatched", "cancelled", "completed"]}},
                                     {"_id": 0, "order_id": 1, "order_number": 1, "scan_log": 1}):
        for s in t.get("scan_log") or []:
            if s.get("scan_type") == "pick" and s.get("roll_id"):
                diambil[s["roll_id"]] = t.get("order_number") or t.get("order_id") or ""
    return [f"{r.get('roll_no') or r['id']} ({diambil[r['id']]})" async for r in db.inventory_rolls.find(
        {"id": {"$in": list(diambil)}, "status": "available", "reserved_ref": None, "length_reserved": {"$in": [None, 0]}},
        {"_id": 0, "id": 1, "roll_no": 1})]


async def antar_pt_satu_sisi(db) -> List[Dict[str, Any]]:
    """Pasangan antar-PT batal yang sebagian jurnal terbitnya belum punya pembalik."""
    out = []
    async for d in db.interco_transactions.find({"status": "cancelled", "role": "seller"},
                                                {"_id": 0, "pair_id": 1, "number": 1, "cancelled_at": 1, "grand_total": 1}):
        awal = [f"{d['pair_id']}:{s}" for s in ("seller", "buyer", "cogs", "receipt")]
        ada = {j["source_id"]: j async for j in db.journal_entries.find(
            {"source_type": "interco_transaction", "source_id": {"$in": awal + [f"{a}:reversal" for a in awal]},
             "status": {"$ne": "void"}}, {"_id": 0, "source_id": 1, "entity_id": 1, "total_debit": 1})}
        kurang = [ada[a] for a in awal if a in ada and f"{a}:reversal" not in ada]
        if kurang:
            out.append({**d, "kurang": [{"entity_id": k.get("entity_id"), "nilai": k.get("total_debit")} for k in kurang],
                        "terbalik": sum(1 for a in awal if f"{a}:reversal" in ada)})
    return out


async def _eliminasi_kembar(db) -> List[str]:
    return [f"{g['_id']} ×{g['n']}" async for g in db.intercompany_eliminations.aggregate([
        {"$match": {"source_non_trade_key": {"$nin": [None, ""]}}},
        {"$group": {"_id": "$source_non_trade_key", "n": {"$sum": 1}}}, {"$match": {"n": {"$gt": 1}}}])]


async def _akun_saldo_kredit(db, saldo: Dict[tuple, float]) -> List[str]:
    buku: Dict[str, float] = {}
    for (ent, _), s in saldo.items():
        buku[ent] = round(buku.get(ent, 0) + s, 2)
    akun = {g["_id"]: round(float(g["s"] or 0), 2) async for g in db.journal_entries.aggregate([
        {"$match": {"status": "posted", "lines.account_code": "2-1450"}}, {"$unwind": "$lines"},
        {"$match": {"lines.account_code": "2-1450"}},
        {"$group": {"_id": "$entity_id", "s": {"$sum": {"$subtract": ["$lines.credit", "$lines.debit"]}}}}])}
    return [f"{e}: buku {buku.get(e, 0):,.0f}, akun {akun.get(e, 0):,.0f}" for e in sorted({*buku, *akun})
            if abs(buku.get(e, 0) - akun.get(e, 0)) > 1]


async def periksa_terhenti(db) -> Dict[str, List[str]]:
    """→ {kode invarian: [teks]}; daftar kosong = bersih."""
    saldo = await saldo_kredit(db)
    return {
        "INV-HENTI-01": await _terhenti(db),
        "INV-HENTI-02": await _kas_batal(db),
        "INV-HENTI-03": [f"{c} di {e}: {s:,.0f}" for (e, c), s in sorted(saldo.items()) if s < -EPS],
        "INV-HENTI-04": await _retur_qc(db),
        "INV-HENTI-05": await _roll_bebas(db),
        "INV-HENTI-06": [f"{d.get('number')}: {len(d['kurang'])} jurnal belum dibalik" for d in await antar_pt_satu_sisi(db)],
        "INV-HENTI-07": await _eliminasi_kembar(db),
        "INV-HENTI-08": await _akun_saldo_kredit(db, saldo),
    }


def _tuan():
    for nama in ("verify_data_integrity", "__main__"):
        m = sys.modules.get(nama)
        if m is not None and hasattr(m, "line") and hasattr(m, "results"):
            return m
    raise RuntimeError("dipakai lewat verify_data_integrity.py")


async def layer_terhenti_invariants(db):
    m = _tuan()
    print(f"\n{m.C}{m.B}HENTI — proses yang mati di tengah transaksi (G7-T){m.X}")
    backend = str(Path(__file__).resolve().parents[1] / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    try:
        hasil = await periksa_terhenti(db)
    except Exception as exc:  # noqa: BLE001 — penjaga tidak boleh buta diam-diam
        m.results["fail"] += 1
        m.line("FAIL", m.R, f"INV-HENTI: tidak bisa diperiksa ({exc.__class__.__name__}: {exc})")
        return
    for kode, temuan in hasil.items():
        ket, jalan = KETERANGAN[kode]
        if not temuan:
            m.results["pass"] += 1
            m.line("PASS", m.G, f"{kode}: tidak ada {ket}")
            continue
        lunak = kode == "INV-HENTI-08"
        m.results["warn" if lunak else "fail"] += 1
        m.line("WARN" if lunak else "FAIL", m.Y if lunak else m.R, f"{kode}: {len(temuan)} {ket}: {temuan[:5]}", jalan)
