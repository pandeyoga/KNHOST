"""PP-41 (PG-577) — uang antar-PT yang salah catat dibatalkan di DUA buku sekaligus: kas kembar, jurnal kembar, dan sisa utangnya.

Aturan umumnya di `pembatalan.py`. Izin dan orang keduanya sama dengan saat uangnya dicatat (`interco.settle` / `interco.approve`,
`kontrol.uang_antar_pt`), dan pelakunya wajib berwenang di PT pembayar (`pt[0]`)."""
from __future__ import annotations

from typing import Any, Dict

from core_utils import now_iso, timeline_entry
from db import db
from services.pembatalan import Jenis, Tolak, jejak, uang

EPS = 0.01
KONTROL = "uang_antar_pt"


def _r(x: Any) -> float:
    return round(float(x or 0), 2)


async def _kas_kembar(tipe: str, ref_id: str):
    return [k["id"] async for k in db.cash_transactions.find({"ref_type": tipe, "ref_id": ref_id, "status": {"$ne": "void"}}, {"_id": 0, "id": 1})]


# ── pelunasan dan pengembalian dana jual beli ────────────────────────────────────────────────────────────────────────
async def _siap_pelunasan(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    nomor, kembali = d.get("number") or "", d.get("kind") == "refund"
    if d.get("status") != "posted":
        raise Tolak(f"Pelunasan {nomor} belum selesai dicatat, atau sudah dibatalkan.", "Muat ulang untuk melihat keadaannya.")
    if not kembali:   # uang yang dikembalikan lahir dari pelunasan ini: mundurnya berurutan
        ids = [r["interco_id"] for r in d.get("applied") or []]
        async for t in db.interco_transactions.find({"id": {"$in": ids}, "refund_paid": {"$gt": EPS}}, {"_id": 0, "number": 1}):
            raise Tolak(f"Dana transaksi {t.get('number') or ''} sudah dikembalikan sebagian.", "Batalkan pengembalian dananya di Keuangan › Antar-PT › Pelunasan dulu.")
    a, b, total = d["payer_entity_id"], d["payee_entity_id"], _r(d.get("total_applied"))
    kas = [] if d.get("method") == "netting" else [x for x in (d.get("cash_out_id"), d.get("cash_in_id")) if x]
    return {"kas": kas, "jurnal": [("interco_settlement", f"{d['id']}:payer", a), ("interco_settlement", f"{d['id']}:payee", b)], "pt": [a, b], "nominal": total,
            "tanggal": d.get("settle_date"), "pencatat": [d.get("created_by")], "syarat": {"status": "posted"},
            "akibat": f"{'Pengembalian dana' if kembali else 'Pelunasan'} {nomor} {uang(total)} dibalik di {d.get('payer_entity_name')} dan {d.get('payee_entity_name')}; "
                      f"{'sisa pengembaliannya' if kembali else 'utangnya'} terbuka lagi."}


async def _tahan_pelunasan(d: Dict[str, Any], _n: Dict[str, Any]) -> None:
    from services import interco_service as ics
    if d.get("kind") != "refund" and not await ics.tahan_dari_pengembalian(d):
        raise ValueError("Dana transaksinya baru saja dikembalikan. Batalkan pengembalian dananya di Keuangan › Antar-PT › Pelunasan dulu.")


async def _lepas_pelunasan(d: Dict[str, Any], _n: Dict[str, Any]) -> None:
    from services import interco_service as ics
    await ics.lepas_dari_pengembalian(d)


async def _tulis_pelunasan(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import interco_service as ics
    per = await ics.mundurkan_pelunasan(d)
    await db.interco_settlements.update_one({"id": d["id"], "status": "posted"}, {"$set": {"status": "cancelled", "cancel_reason": n["alasan"], "batal": jejak(n), "updated_at": now_iso()}})
    a, b = d["payer_entity_id"], d["payee_entity_id"]
    await ics._update_account_balance(b, a)   # noqa: SLF001
    await ics._update_account_balance(a, b)   # noqa: SLF001
    for pair in per:
        await ics._sync_group_elimination(pair)   # noqa: SLF001


# ── pinjaman ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pemberi(d: Dict[str, Any]) -> None:
    if d.get("role") != "lender":
        raise Tolak("Buka pinjaman ini dari PT pemberinya untuk membatalkannya.")


async def _siap_cair_pinjaman(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    await _pemberi(d)
    if d.get("kind") == "salah_transfer":   # PG-1092 — uangnya masuk lewat kasus keuangan, bukan pencairan
        raise Tolak(f"Pinjaman {d.get('number') or ''} lahir dari pelanggan yang membayar ke PT yang salah, jadi tidak punya pencairan yang bisa dibatalkan.",
                    "Lunasi lewat Angsur, atau betulkan kasusnya di Keuangan › Kasus.")
    if d.get("status") not in ("disbursed", "partially_repaid", "repaid"):
        raise Tolak(f"Pinjaman {d.get('number') or ''} belum dicairkan, atau sudah dibatalkan.")
    if hidup := [r for r in d.get("repayments") or [] if not r.get("voided")]:
        raise Tolak(f"Pinjaman {d.get('number') or ''} sudah diangsur {len(hidup)} kali.", "Batalkan angsurannya di rincian ini dulu, dari yang terakhir.")
    a, b, p = d["lender_entity_id"], d["borrower_entity_id"], d["pair_id"]
    return {"kas": await _kas_kembar("interco_loan", p), "jurnal": [("interco_loan", f"{p}:disburse:a", a), ("interco_loan", f"{p}:disburse:b", b)], "pt": [a, b], "nominal": d["principal"],
            "tanggal": d.get("disbursed_at"), "pencatat": [d.get("disbursed_by")], "syarat": {"status": d["status"], "outstanding": d.get("outstanding")},
            "akibat": f"Pencairan {uang(d['principal'])} dari {d.get('lender_entity_name')} ke {d.get('borrower_entity_name')} dibalik di dua buku, dan pinjaman ini batal. Bila tetap meminjam, buat pinjaman baru."}


async def _tulis_pinjaman(d: Dict[str, Any], n: Dict[str, Any], ubah: Dict[str, Any], belum: Dict[str, Any]) -> None:
    """Dokumen penerima dulu; yang sudah tertulis dilewati."""
    for peran in ("borrower", "lender"):
        await db.interco_loans.update_one({"pair_id": d["pair_id"], "role": peran, **belum}, ubah)
    from services.interco_loan_service import _after_change
    await _after_change(d["pair_id"])


async def _tulis_cair_pinjaman(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    await _tulis_pinjaman(d, n, {"$set": {"status": "cancelled", "outstanding": 0.0, "batal": jejak(n), "updated_at": now_iso()},
                                 "$push": {"timeline": timeline_entry("cancelled", "Pencairan dibatalkan", n["pelaku"].get("name") or "", n["alasan"])}}, {"status": {"$ne": "cancelled"}})


async def _siap_angsur(d: Dict[str, Any], butir: str) -> Dict[str, Any]:
    await _pemberi(d)
    r = next((x for x in d.get("repayments") or [] if str(x.get("seq")) == str(butir)), None)
    if not r or r.get("voided"):
        raise Tolak("Angsuran ini tidak ditemukan atau sudah dibatalkan.", "Muat ulang untuk melihat keadaannya.")
    a, b, ref = d["borrower_entity_id"], d["lender_entity_id"], f"{d['pair_id']}:rp{r['seq']}"
    return {"kas": await _kas_kembar("interco_loan_repayment", ref), "jurnal": [("interco_loan_repayment", f"{ref}:a", a), ("interco_loan_repayment", f"{ref}:b", b)], "pt": [a, b],
            "nominal": r["amount"], "tanggal": r.get("at"), "pencatat": [r.get("by")], "syarat": {"repayments": {"$elemMatch": {"seq": r["seq"], "voided": {"$ne": True}}}},
            "akibat": f"Angsuran #{r['seq']} {uang(r['amount'])} dibalik di dua buku, dan sisa pinjaman {d.get('number') or ''} naik lagi sebesar itu."}


async def _tulis_angsur(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    r = next(x for x in d["repayments"] if str(x.get("seq")) == str(n["butir"]))
    lunas = _r(_r(d.get("repaid_amount")) - _r(r["amount"])) if not r.get("voided") else _r(d.get("repaid_amount"))
    await _tulis_pinjaman(d, n, {
        "$set": {"repayments.$.voided": True, "repayments.$.batal": jejak(n), "status": "partially_repaid" if lunas > EPS else "disbursed", "updated_at": now_iso()},
        "$inc": {"outstanding": _r(r["amount"]), "repaid_amount": -_r(r["amount"])},
        "$push": {"timeline": timeline_entry("payment_voided", f"Angsuran #{r['seq']} dibatalkan", n["pelaku"].get("name") or "", f"{uang(r['amount'])} · {n['alasan']}")}},
        {"repayments": {"$elemMatch": {"seq": r["seq"], "voided": {"$ne": True}}}})


# ── tagihan insentif ────────────────────────────────────────────────────────────────────────────────────────────────
async def _siap_insentif(d: Dict[str, Any], butir: str) -> Dict[str, Any]:
    from services.interco_charge_service import SETTLE_SOURCE
    s = next((x for x in d.get("settlements") or [] if str(x.get("seq")) == str(butir)), None)
    if not s or s.get("voided"):
        raise Tolak("Pelunasan ini tidak ditemukan atau sudah dibatalkan.", "Muat ulang untuk melihat keadaannya.")
    if d.get("settle_status") == "settling":
        raise Tolak(f"Tagihan {d.get('number') or ''} sedang dilunasi.", "Tunggu selesai atau tuntaskan di Posting Gagal, lalu coba lagi.")
    a, b, ref = d["to_entity_id"], d["from_entity_id"], f"{d['id']}:st{s['seq']}"
    return {"kas": list(s.get("cash_ids") or []), "jurnal": [(SETTLE_SOURCE, f"{ref}:a", a), (SETTLE_SOURCE, f"{ref}:b", b)], "pt": [a, b], "nominal": s["amount"], "tanggal": s.get("date"),
            "pencatat": [s.get("by_id"), s.get("by")], "syarat": {"settlements": {"$elemMatch": {"seq": s["seq"], "voided": {"$ne": True}}}, "settle_status": {"$ne": "settling"}},
            "akibat": f"Pelunasan #{s['seq']} {uang(s['amount'])} dibalik di dua buku, dan sisa tagihan {d.get('number') or ''} naik lagi sebesar itu."}


async def _tulis_insentif(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import interco_charge_service as icc
    s = next(x for x in d["settlements"] if str(x.get("seq")) == str(n["butir"]))
    await db.interco_charges.update_one({"id": d["id"], "settlements": {"$elemMatch": {"seq": s["seq"], "voided": {"$ne": True}}}}, {
        "$set": {"settlements.$.voided": True, "settlements.$.batal": jejak(n), "status": "open", "updated_at": now_iso()}, "$unset": {"settled_at": ""}, "$inc": {"outstanding": _r(s["amount"])},
        "$push": {"history": {"action": "settle_void", "at": now_iso(), "by": n["pelaku"].get("name") or "", "note": f"Pelunasan #{s['seq']} {uang(s['amount'])} dibatalkan. {n['alasan']}"}}})
    await icc._sync(await icc.get_charge(d["id"]))   # noqa: SLF001


# ── pindah aset ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def _siap_pindah_aset(a: Dict[str, Any], _b: str) -> Dict[str, Any]:
    from services.fixed_asset_transfer_service import SETTLE_SOURCE, kunci_pelunasan
    t = a.get("transfer") or {}
    if t.get("settle_status") != "settled":
        raise Tolak(f"Pembayaran pindah aset {a.get('number') or ''} belum dicatat, atau sudah dibatalkan.")
    bayar, terima, base = t["to_entity_id"], t["from_entity_id"], kunci_pelunasan(a)
    return {"kas": list(t.get("cash_txn_ids") or []), "jurnal": [(SETTLE_SOURCE, f"{base}:a", bayar), (SETTLE_SOURCE, f"{base}:b", terima)], "pt": [bayar, terima], "nominal": t.get("price"),
            "tanggal": t.get("settled_at"), "pencatat": [t.get("settled_by")], "syarat": {"transfer.settle_status": "settled"},
            "akibat": f"Pembayaran {uang(t.get('price'))} dari {t.get('to_entity_name')} ke {t.get('from_entity_name')} dibalik di dua buku, dan utangnya terbuka lagi. Asetnya tidak ikut kembali."}


async def _tulis_pindah_aset(a: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import interco_money_service as money
    t = a["transfer"]
    await db.fin_fixed_assets.update_one({"id": a["id"], "transfer.settle_status": "settled"}, {
        "$set": {"transfer.settled": False, "transfer.settle_status": "none", "transfer.settled_at": "", "transfer.settled_by": "", "transfer.cash_txn_ids": [], "updated_at": now_iso()},
        "$inc": {"transfer.settle_ke": 1}, "$push": {"transfer.pelunasan_batal": {"kas": t.get("cash_txn_ids"), "batal": jejak(n)}}})
    await money.refresh_pair_exposure(t["from_entity_id"], t["to_entity_id"])
    await money.sync_non_trade_elimination(source_key=f"asset:{a['id']}", pair_id=a["id"], from_entity=t["from_entity_id"], to_entity=t["to_entity_id"], outstanding=_r(t.get("price")),
                                           label=f"pindah aset {a.get('number')}")


def _interco(aksi: str):
    return lambda _d: (("interco", aksi),)


def _pinjaman(aksi: str):
    return lambda _d: (("interco_finance", "view"), ("interco", aksi))


JENIS_ANTAR_PT: Dict[str, Jenis] = {
    "pelunasan_antar_pt": Jenis("interco_settlements", "pelunasan antar-PT", "Batalkan pelunasan", _interco("settle"), _siap_pelunasan, _tulis_pelunasan, KONTROL,
                                pesan=_tahan_pelunasan, batal_pesan=_lepas_pelunasan,
                                pembayar=lambda d: d.get("payer_entity_id") or ""),
    "cair_pinjaman": Jenis("interco_loans", "pencairan pinjaman", "Batalkan pencairan", _pinjaman("approve"), _siap_cair_pinjaman, _tulis_cair_pinjaman, KONTROL,
                           pembayar=lambda d: d.get("lender_entity_id") or ""),
    "angsur_pinjaman": Jenis("interco_loans", "angsuran pinjaman", "Batalkan angsuran", _pinjaman("settle"), _siap_angsur, _tulis_angsur, KONTROL,
                             pembayar=lambda d: d.get("borrower_entity_id") or ""),
    "bayar_tagihan_insentif": Jenis("interco_charges", "pelunasan tagihan insentif", "Batalkan pelunasan", _interco("settle"), _siap_insentif, _tulis_insentif, KONTROL,
                                    pembayar=lambda d: d.get("to_entity_id") or ""),
    "bayar_pindah_aset": Jenis("fin_fixed_assets", "pembayaran pindah aset", "Batalkan pembayaran", lambda _d: (("fixed_asset", "update"),), _siap_pindah_aset, _tulis_pindah_aset, KONTROL,
                              pembayar=lambda a: (a.get("transfer") or {}).get("to_entity_id") or ""),
}
