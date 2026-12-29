"""PP-41 — aturan batal per dokumen untuk pintu `pembatalan.py`: apa yang dibalik, kapan ditolak, dan bagaimana dokumennya terbuka lagi.

Tiap `siapkan` membaca saja; penolakannya menyebut yang harus dibereskan DULU dan di mana, tidak menunjuk ke dokumen yang menunjuk balik ke sini.
Tiap `tulis` bersyarat tanda peristiwanya, jadi pembatalan yang diteruskan tidak menurunkan angka dua kali."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from core_utils import now_iso, timeline_entry
from db import db
from services.pembatalan import Jenis, Tolak, jejak, uang

EPS = 0.005


def _r(x: Any) -> float:
    return round(float(x or 0), 2)


def _butir(rows: List[Dict[str, Any]], bid: str, kunci: str = "id") -> Dict[str, Any]:
    b = next((x for x in rows or [] if str(x.get(kunci)) == str(bid)), None)
    if not b or b.get("voided"):
        raise Tolak("Pembayaran ini tidak ditemukan atau sudah dibatalkan.", "Muat ulang untuk melihat keadaannya.")
    return b


def _baris(n: Dict[str, Any], judul: str) -> Dict[str, Any]:
    return timeline_entry("payment_voided", judul, n["pelaku"].get("name") or "", f"{uang(n['nominal'])} · {n['alasan']}")


# ═══ Biaya masuk ════════════════════════════════════════════════════════════════════════════════════════════════════
async def _siap_bayar_biaya_masuk(v: Dict[str, Any], butir: str) -> Dict[str, Any]:
    p = _butir(v.get("payments"), butir)
    return {"kas": [p.get("cash_txn_id")], "nominal": p["amount"], "pencatat": [p.get("paid_by_id"), p.get("paid_by")], "kunci_hari": butir,
            "syarat": {"status": {"$in": ["applied", "paid"]}, "payments": {"$elemMatch": {"id": butir, "voided": {"$ne": True}}}},
            "akibat": f"{uang(p['amount'])} kembali ke rekening asalnya di pembukuan, dan hutang biaya masuk {v.get('voucher_number')} terbuka lagi sebesar itu."}


async def _tulis_bayar_biaya_masuk(v: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services.landed_cost_service import voucher_financials
    p = next(x for x in v["payments"] if x["id"] == n["butir"])
    sisa = {**v, "status": "applied", "amount_paid": _r(_r(v.get("amount_paid")) - _r(p["amount"]))}
    await db.landed_cost_vouchers.update_one({"id": v["id"], "payments": {"$elemMatch": {"id": n["butir"], "voided": {"$ne": True}}}}, {
        "$set": {"payments.$.voided": True, "payments.$.batal": jejak(n), "status": "applied", "payment_status": voucher_financials(sisa)["payment_status"], "updated_at": now_iso()},
        "$inc": {"amount_paid": -_r(p["amount"])}, "$push": {"timeline": _baris(n, "Pembayaran dibatalkan")}})


async def _siap_biaya_masuk(v: Dict[str, Any], _b: str) -> Dict[str, Any]:
    nomor = v.get("voucher_number") or ""
    if v.get("status") == "cancelled":
        raise Tolak(f"Biaya masuk {nomor} sudah dibatalkan.")
    if v.get("status") not in ("applied", "paid"):
        raise Tolak(f"Biaya masuk {nomor} belum dibebankan ke barang.", "Batalkan dari tombol Batalkan di daftarnya.")
    if hidup := [p for p in v.get("payments") or [] if not p.get("voided")]:
        raise Tolak(f"Biaya masuk {nomor} sudah dibayar {uang(sum(_r(p['amount']) for p in hidup))}.", "Tekan Batalkan pembayaran di rincian ini dulu.")
    if f := await db.tax_invoices_in.find_one({"active_key": f"lc:{v['id']}"}, {"_id": 0, "nsfp": 1, "number": 1}):
        raise Tolak(f"Faktur pajak masukan {f.get('nsfp') or f.get('number') or ''} biaya masuk ini sudah direkam.",
                    "Batalkan dulu di Akuntansi & Pajak › Pajak › Faktur Masukan, lalu batalkan biaya masuk ini.")
    from services.landed_cost_service import total_hutang
    return {"kas": [], "jurnal_asal": [("landed_cost", v["id"])], "nominal": total_hutang(v), "pencatat": [v.get("approved_by_id"), v.get("approved_by")], "syarat": {"status": {"$in": ["applied", "paid"]}, "amount_paid": v.get("amount_paid")},
            "akibat": f"Harga pokok {len(v.get('allocations') or [])} roll turun lagi sebesar bagian biaya {nomor}, dan hutangnya {uang(total_hutang(v))} hapus. Bagian roll "
                      "yang sudah terjual mengurangi HPP hari ini. Untuk mencatat angka yang benar, buat biaya masuk baru."}


async def _jurnal_biaya_masuk(v: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Nilai rollnya diturunkan dulu (sekali per roll), lalu jurnalnya sebesar penurunan yang benar-benar terjadi."""
    from services import gl_service as gl
    from services import landed_cost_service as lcs
    turun = await lcs.lepas_dari_roll(v, n["pelaku"].get("name") or "")
    await gl.post_durable("landed_cost_vouchers", v["id"], lambda: gl.balik_landed_cost(v, turun, alasan=n["alasan"], oleh=n["pelaku"].get("name") or "system", date=n["tgl"]),
                          source_type="landed_cost_reversal", source_id=v["id"], field="batal_gl_status", raise_on_fail=True)


async def _mulai_biaya_masuk(v: Dict[str, Any]) -> bool:
    return bool(await db.inventory_rolls.find_one({"landed_cost_batal.nomor": v["voucher_number"]}, {"_id": 1}))


async def _tulis_biaya_masuk(v: Dict[str, Any], n: Dict[str, Any]) -> None:
    await db.landed_cost_vouchers.update_one({"id": v["id"], "status": {"$ne": "cancelled"}}, {
        "$set": {"status": "cancelled", "payment_status": "n/a", "cancelled_by": n["pelaku"].get("name") or "", "cancel_reason": n["alasan"], "cancelled_at": now_iso(), "batal": jejak(n),
                 "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("cancelled", "Biaya masuk dibatalkan, harga pokok roll turun lagi", n["pelaku"].get("name") or "", n["alasan"])}})


# ═══ Uang muka pemasok ══════════════════════════════════════════════════════════════════════════════════════════════
def _izin_uang_muka(d: Dict[str, Any]) -> Tuple[Tuple[str, str], ...]:
    from services.supplier_prepayment_service import ledger
    return (("expense_bill" if ledger(d) == "biaya" else "supplier_prepayment", "pay"),)


async def _siap_bayar_uang_muka(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    from services import supplier_prepayment_service as sps
    p = d.get("pembayaran") or {}
    if d.get("status") != "paid" or not p.get("cash_txn_id"):
        raise Tolak(f"Uang muka {d.get('number') or ''} belum dibayar atau pembayarannya sudah dibatalkan.")
    if (await sps.sisa_dokumen(d))["sisa"] < _r(d["amount"]) - EPS:
        pakai = [x async for x in db.uang_muka_pemakaian.find({"sumber.id": d["id"], "status": {"$in": ["dipesan", "diterapkan"]}}, {"_id": 0, "pintu": 1, "dokumen_nomor": 1})]
        kembali, di = any(x["pintu"] == "kembali" for x in pakai), sorted({x.get("dokumen_nomor") or "" for x in pakai if x["pintu"] != "kembali"} - {""})
        cbs = [c["number"] async for c in db.contra_bons.find({"deductions.ref_id": d["id"], "status": {"$nin": ["cancelled", "draft"]}}, {"_id": 0, "number": 1})]
        raise Tolak(f"Uang muka {d.get('number') or ''} sudah dipakai" + (f" di {', '.join([*di, *cbs][:3])}" if di or cbs else (" (sebagian sudah dikembalikan pemasok)" if kembali else "")) + ".",
                    "Batalkan dulu pengembaliannya di rincian ini, lalu batalkan pembayarannya." if kembali and not (di or cbs) else
                    "Tarik dulu potongannya di dokumen itu, lalu batalkan pembayaran ini." if di or cbs else "Lepas dulu pemakaiannya di Keuangan › Hutang › Per Pemasok.")
    return {"kas": [p["cash_txn_id"]], "nominal": d["amount"], "pencatat": [p.get("paid_by_id"), p.get("paid_by")], "kunci_hari": d["id"], "syarat": {"status": "paid", "version": d.get("version", 1)},
            "akibat": f"{uang(d['amount'])} kembali ke rekening asalnya di pembukuan. Uang muka {d.get('number') or ''} kembali menunggu dibayar."}


def _pid_uang_muka(d: Dict[str, Any], n: Dict[str, Any]) -> str:
    import hashlib
    return "umb_" + hashlib.sha1(f"{d['id']}|{n['kas'][0]}|{n['pelaku'].get('id')}|{n['alasan']}".encode()).hexdigest()[:24]


async def _pesan_uang_muka(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Seluruh sisanya dipesan untuk pembatalan ini, di bawah kunci kolam yang sama dengan pemakainya: potongan tagihan yang datang bersamaan
    tepat satu yang menang."""
    from services import supplier_prepayment_service as sps
    from services import uang_muka_pemakaian_service as ump
    pid = _pid_uang_muka(d, n)
    if (await ump.ambil(pid) or {}).get("status") == "dipesan":
        return
    s = await sps.sisa_dokumen(d)
    if s["sisa"] < _r(d["amount"]) - EPS:
        raise ValueError(f"Uang muka {d.get('number') or ''} baru saja dipakai dokumen lain. Muat ulang untuk melihat di mana.")
    await ump.pesan(pid=pid, entity_id=d["entity_id"], pihak_id=d["pihak_id"], pihak_nama=d.get("pihak_nama", ""), ledger=sps.ledger(d), pintu="batal_bayar",
                    dokumen_jenis="supplier_prepayment", dokumen_id=d["id"], dokumen_nomor=d.get("number", ""), nominal=_r(d["amount"]),
                    sumber=[{"jenis": "ump", "id": d["id"], "nomor": d.get("number", ""), "nominal": _r(d["amount"])}], versi=s["versi"], actor=n["pelaku"], extra={"gl_status": "not_required"})


async def _lepas_uang_muka(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import uang_muka_pemakaian_service as ump
    await ump.batal(_pid_uang_muka(d, n), "pembatalan pembayaran selesai atau tidak jadi")


async def _tulis_bayar_uang_muka(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services.supplier_prepayment_service import _keterangan_pemasok
    await db.supplier_prepayments.update_one({"id": d["id"], "status": "paid", "pembayaran.cash_txn_id": n["kas"][0]}, {
        "$set": {"status": "approved", "gl_status": "", "gl_error": "", "updated_at": now_iso()}, "$unset": {"pembayaran": "", "akun_kode": ""}, "$inc": {"version": 1},
        "$push": {"pembayaran_batal": {**(d.get("pembayaran") or {}), "batal": jejak(n)}, "timeline": _baris(n, "Pembayaran dibatalkan")}})
    await _keterangan_pemasok(d, -_r(d["amount"]), f"{d['id']}:batal:{n['kas'][0]}")
    await _lepas_uang_muka(d, n)


async def _siap_kembali_uang_muka(d: Dict[str, Any], butir: str) -> Dict[str, Any]:
    p = await db.uang_muka_pemakaian.find_one({"id": butir, "dokumen_id": d["id"], "pintu": "kembali", "status": "diterapkan"}, {"_id": 0})
    if not p or d.get("status") != "paid":
        raise Tolak("Pengembalian ini tidak ditemukan atau sudah dibatalkan.", "Muat ulang untuk melihat keadaannya.")
    return {"kas": [p.get("kas_id")], "nominal": p["nominal"], "syarat": {"status": "paid"},
            "akibat": f"{uang(p['nominal'])} keluar lagi dari rekening penerimanya di pembukuan, dan uang muka {d.get('number') or ''} kembali bersisa sebesar itu."}


async def _tulis_kembali_uang_muka(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import supplier_advance_service as sas
    from services.supplier_prepayment_service import _keterangan_pemasok, ledger
    res = await db.uang_muka_pemakaian.update_one({"id": n["butir"], "status": "diterapkan"}, {"$set": {"status": "batal", "batal_alasan": n["alasan"], "batal": jejak(n), "updated_at": now_iso()}})
    await _keterangan_pemasok(d, n["nominal"], f"{n['butir']}:batal")
    if res.modified_count:
        await sas.naikkan_versi(d["entity_id"], d["pihak_id"], ledger(d), await sas.versi_kolam(d["entity_id"], d["pihak_id"], ledger(d)))
        await db.supplier_prepayments.update_one({"id": d["id"]}, {"$set": {"updated_at": now_iso()}, "$push": {"timeline": _baris(n, "Pengembalian dibatalkan")}})


# ═══ Reimbursement ══════════════════════════════════════════════════════════════════════════════════════════════════
async def _siap_bayar_reimbursement(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    h = d.get("hutang") or {}
    if d.get("status") != "disetujui" or h.get("status") != "paid" or not h.get("cash_id"):
        raise Tolak(f"Klaim {d.get('number') or ''} belum dibayar Finance, atau pembayarannya sudah dibatalkan.", "Klaim yang dibayar lewat gaji dibatalkan dari penggajiannya.")
    return {"kas": [h["cash_id"]], "nominal": h["amount"], "pencatat": [h.get("paid_by_id"), h.get("paid_by")], "syarat": {"status": "disetujui", "hutang.status": "paid", "hutang.cash_id": h["cash_id"]},
            "akibat": f"{uang(h['amount'])} kembali ke rekening asalnya di pembukuan, dan klaim {d.get('number') or ''} kembali menunggu dibayar."}


async def _tulis_bayar_reimbursement(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    h = d.get("hutang") or {}
    lama = h.get("status_sebelum_bayar") or ("lewat_gaji" if h.get("dialihkan_finance") and h.get("pay_input_id") else "open")
    kosong = {f"hutang.{k}": "" for k in ("cash_id", "cash_number", "account_id", "paid_at", "paid_by", "paid_by_id", "dialihkan_finance", "saldo_peringatan", "status_sebelum_bayar")}
    await db.reimbursement_claims.update_one({"id": d["id"], "hutang.cash_id": n["kas"][0]}, {
        "$set": {"hutang.status": lama, "updated_at": now_iso()}, "$unset": kosong,
        "$push": {"jejak": {"aksi": "batal_bayar", "oleh": n["pelaku"].get("name") or "", "oleh_id": n["pelaku"].get("id") or "", "pada": now_iso(), "catatan": f"{uang(n['nominal'])}. {n['alasan']}"}}})


# ═══ Setoran sales ══════════════════════════════════════════════════════════════════════════════════════════════════
async def _siap_terima_setoran(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    if d.get("status") != "diterima":
        raise Tolak(f"Setoran {d.get('number') or ''} belum diterima atau sudah dibatalkan.")
    return {"kas": [d.get("cash_txn_id")], "nominal": d["amount"], "syarat": {"status": "diterima"},
            "akibat": f"{uang(d['amount'])} kembali tercatat dipegang {d.get('holder_name') or 'sales'}, dan bisa disetor lagi. Kwitansinya jadi bisa dibatalkan. "
                      "Pesanan yang sudah dilepas ke gudang tidak ditarik."}


async def _tulis_terima_setoran(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import cash_holding_service as chs
    for al in d.get("allocations") or []:
        amt = _r(al.get("amount"))
        await db.cash_holdings.update_one({"id": al["holding_id"], "deposit_ids": d["id"]}, {"$inc": {"deposited_amount": -amt}, "$pull": {"deposit_ids": d["id"]}, "$set": {"updated_at": now_iso()}})
        h = await db.cash_holdings.find_one({"id": al["holding_id"]}, {"_id": 0}) or {}
        if h.get("status") in (*chs.TERBUKA, chs.DISETOR):
            await db.cash_holdings.update_one({"id": h["id"], "status": h["status"], "deposited_amount": h.get("deposited_amount")},
                                              {"$set": {"status": chs.SEBAGIAN if _r(h.get("deposited_amount")) > EPS else chs.DIPEGANG}})
    await db.cash_deposits.update_one({"id": d["id"], "status": "diterima"}, {"$set": {"status": chs.DIBATALKAN, "batal": jejak(n), "decision_reason": n["alasan"], "updated_at": now_iso()}})


async def _sesudah_setoran(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Titipan pelanggan yang dulu menjadi pasti karena setoran ini menunggu lagi, dan pemegangnya dikabari."""
    from services import customer_deposit_service as cds
    from services import notification_service as ns
    await ns.notify_setoran_dibatalkan(d, oleh=n["pelaku"].get("name") or "", alasan=n["alasan"])
    from services import dispatch_payment_gate as dpg
    from services import pay_hold_service as phs
    ids = [a.get("holding_id") for a in d.get("allocations") or []]
    async for h in db.cash_holdings.find({"id": {"$in": ids}}, {"_id": 0, "receipt_id": 1}):
        rc = await db.ar_receipts.find_one({"id": h.get("receipt_id") or "__none__", "status": {"$ne": "void"}}, {"_id": 0})
        if not rc:
            continue
        await cds.kunci_ulang(rc["id"], karena=f"setoran {d.get('number') or d['id']} dibatalkan")
        for oid in sorted({a["order_id"] for a in rc.get("allocations") or [] if a.get("order_id")}):   # PP-28 — sama dengan batal kwitansi
            await phs.mulai_lagi_sesudah_batal(oid, rc, n["pelaku"])
            await dpg.kabari_izin_gugur(oid, rc)


# ═══ Uang muka karyawan (PD) dan LPJ ════════════════════════════════════════════════════════════════════════════════
async def _lpj_hidup(pd_id: str) -> Dict[str, Any]:
    from services.cash_advance_service import STL_ACTIVE_STATUSES
    return await db.cash_advance_settlements.find_one({"cash_advance_id": pd_id, "status": {"$in": STL_ACTIVE_STATUSES}}, {"_id": 0}) or {}


async def _siap_cair_pd(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    dis, nomor = d.get("disbursement") or {}, d.get("number") or ""
    if d.get("kembali_utuh"):
        raise Tolak(f"Uang muka {nomor} sudah dikembalikan utuh.", "Tekan Batalkan pengembalian di rincian ini dulu.")
    if d.get("status") not in ("disbursed", "settled") or not dis.get("cash_txn_id"):
        raise Tolak(f"Uang muka {nomor} belum dicairkan, atau pencairannya sudah dibatalkan.")
    if s := await _lpj_hidup(d["id"]):
        raise Tolak(f"Uang muka {nomor} sudah punya LPJ {s.get('number') or ''}.", "Batalkan LPJ-nya dulu (LPJ yang belum disetujui: tolak), lalu batalkan pencairannya.")
    return {"kas": [dis["cash_txn_id"]], "nominal": dis.get("amount") or d["total_amount"], "pencatat": [dis.get("disbursed_by_id"), dis.get("disbursed_by")],
            "syarat": {"status": "disbursed", "settling_stl_id": {"$exists": False}}, "akibat": f"{uang(dis.get('amount'))} kembali ke rekening asalnya di pembukuan, dan uang muka "
            f"{nomor} kembali menunggu dicairkan. Pakai ini bila uangnya salah rekening atau tidak jadi keluar; bila uangnya dikembalikan karyawan, pakai Terima uang kembali utuh."}


async def _tanpa_lpj(d: Dict[str, Any], _n: Dict[str, Any]) -> None:
    """Diperiksa lagi sesudah uang mukanya dikunci: LPJ bisa dibuat orang lain di sela pemeriksaannya."""
    if s := await _lpj_hidup(d["id"]):
        raise ValueError(f"Uang muka {d.get('number') or ''} baru saja dibuatkan LPJ {s.get('number') or ''}. Tolak LPJ itu dulu, lalu batalkan pencairannya.")


async def _tulis_cair_pd(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    await db.cash_advances.update_one({"id": d["id"], "status": "disbursed", "disbursement.cash_txn_id": n["kas"][0]}, {
        "$set": {"status": "approved", "updated_at": now_iso()}, "$push": {"pencairan_batal": {**(d.get("disbursement") or {}), "batal": jejak(n)}},
        "$unset": {"disbursement": "", "disbursement_attempt": "", "disbursed_by_id": "", "lpj_jatuh_tempo": "", "lpj_tenggat_hari": ""}})


async def _siap_pd_kembali(d: Dict[str, Any], _b: str) -> Dict[str, Any]:
    k = d.get("kembali_utuh") or {}
    if d.get("status") != "settled" or not k.get("cash_txn_id"):
        raise Tolak(f"Uang muka {d.get('number') or ''} tidak punya pengembalian yang bisa dibatalkan.")
    return {"kas": [k["cash_txn_id"]], "nominal": k["amount"], "syarat": {"status": "settled", "kembali_utuh.cash_txn_id": k["cash_txn_id"]},
            "akibat": f"Uang muka {d.get('number') or ''} kembali tercatat dipegang karyawannya sebesar {uang(k['amount'])}."}


async def _tulis_pd_kembali(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    await db.cash_advances.update_one({"id": d["id"], "kembali_utuh.cash_txn_id": n["kas"][0]}, {
        "$set": {"status": "disbursed", "updated_at": now_iso()}, "$unset": {"kembali_utuh": ""}, "$push": {"kembali_utuh_batal": {**(d.get("kembali_utuh") or {}), "batal": jejak(n)}}})


async def _siap_lpj(s: Dict[str, Any], _b: str) -> Dict[str, Any]:
    nomor, hr, sr = s.get("number") or "", s.get("hutang_reimburse") or {}, s.get("sisa_dikembalikan") or {}
    if s.get("status") != "posted_to_gl":
        raise Tolak(f"LPJ {nomor} belum disetujui, atau sudah dibatalkan.", "LPJ yang masih menunggu ditolak lewat tombol Tolak.")
    if hr.get("status") == "paid":
        raise Tolak(f"Kelebihan LPJ {nomor} sudah dibayar ke karyawan ({hr.get('cash_txn_number') or ''}).", "Tekan Batalkan bayar kelebihan di rincian ini dulu.")
    if sr.get("status") in ("returned", "returning"):
        raise Tolak(f"Sisa uang muka LPJ {nomor} sudah diterima kembali ({sr.get('cash_txn_number') or ''}).", "Tekan Batalkan terima sisa di rincian ini dulu.")
    return {"kas": [], "jurnal": [("petty_cash_settlement", s["id"], s["entity_id"])], "nominal": s.get("total_pengeluaran"), "tanggal": s.get("journal_date") or "",
            "pencatat": [s.get("approved_by_id")], "syarat": {"status": "posted_to_gl", "hutang_reimburse.status": hr.get("status"), "sisa_dikembalikan.status": sr.get("status")},
            "akibat": f"Beban {uang(s.get('total_pengeluaran'))} dibalik, dan uang muka {s.get('cash_advance_number') or ''} kembali menunggu pertanggungjawaban. Buat LPJ baru dengan angka yang benar."}


async def _tulis_lpj(s: Dict[str, Any], n: Dict[str, Any]) -> None:
    # PD-nya dibuka dulu: LPJ yang masih "disetujui" bisa diteruskan bila prosesnya mati di sini.
    await db.cash_advances.update_one({"id": s["cash_advance_id"], "settling_stl_id": s["id"]}, {
        "$set": {"status": "disbursed", "updated_at": now_iso()}, "$unset": {"settling_stl_id": "", "settling_token": "", "settled_by_stl_id": ""}})
    await db.cash_advance_settlements.update_one({"id": s["id"], "status": "posted_to_gl"}, {
        "$set": {"status": "cancelled", "batal": jejak(n), "hutang_reimburse.status": "none", "sisa_dikembalikan.status": "none", "updated_at": now_iso()}})


async def _siap_bayar_lebih_lpj(s: Dict[str, Any], _b: str) -> Dict[str, Any]:
    h = s.get("hutang_reimburse") or {}
    if h.get("status") != "paid" or not h.get("cash_txn_id"):
        raise Tolak(f"Kelebihan LPJ {s.get('number') or ''} belum dibayar, atau sudah dibatalkan.")
    return {"kas": [h["cash_txn_id"]], "nominal": h["amount"], "pencatat": [h.get("paid_by_id"), h.get("paid_by")], "syarat": {"hutang_reimburse.status": "paid"},
            "akibat": f"{uang(h['amount'])} kembali ke rekening asalnya di pembukuan, dan hutang ke karyawan dari LPJ {s.get('number') or ''} terbuka lagi."}


async def _tulis_bayar_lebih_lpj(s: Dict[str, Any], n: Dict[str, Any]) -> None:
    h = s.get("hutang_reimburse") or {}
    await db.cash_advance_settlements.update_one({"id": s["id"], "hutang_reimburse.status": "paid", "hutang_reimburse.cash_txn_id": n["kas"][0]}, {
        "$set": {"hutang_reimburse": {"amount": h["amount"], "status": "open", "cash_txn_id": "", "paid_at": ""}, "updated_at": now_iso()},
        "$push": {"uang_batal": {"jenis": "bayar_lebih_lpj", **h, "batal": jejak(n)}}})


async def _siap_terima_sisa(s: Dict[str, Any], _b: str) -> Dict[str, Any]:
    r = s.get("sisa_dikembalikan") or {}
    if r.get("status") != "returned" or not r.get("cash_txn_id"):
        raise Tolak(f"Sisa uang muka LPJ {s.get('number') or ''} belum diterima kembali, atau sudah dibatalkan.")
    return {"kas": [r["cash_txn_id"]], "nominal": r["amount"], "syarat": {"sisa_dikembalikan.status": "returned"},
            "akibat": f"Sisa {uang(r['amount'])} kembali tercatat dipegang karyawannya."}


async def _tulis_terima_sisa(s: Dict[str, Any], n: Dict[str, Any]) -> None:
    r = s.get("sisa_dikembalikan") or {}
    await db.cash_advance_settlements.update_one({"id": s["id"], "sisa_dikembalikan.status": "returned", "sisa_dikembalikan.cash_txn_id": n["kas"][0]}, {
        "$set": {"sisa_dikembalikan": {"amount": r["amount"], "status": "open", "cash_txn_id": "", "cash_txn_number": "", "journal_entry_number": "", "returned_at": "", "returned_by": ""},
                 "updated_at": now_iso()}, "$push": {"uang_batal": {"jenis": "terima_sisa_lpj", **r, "batal": jejak(n)}}})


# ═══ Denda ══════════════════════════════════════════════════════════════════════════════════════════════════════════
async def _siap_bayar_denda(p: Dict[str, Any], butir: str) -> Dict[str, Any]:
    b = _butir(p.get("payments"), butir)
    if b.get("status") not in ("applied", "done"):
        raise Tolak("Pembayaran denda ini masih diproses.", "Tunggu sebentar, muat ulang, lalu coba lagi.")
    if p.get("status") == "waived":
        raise Tolak(f"Sisa nota denda {p.get('number') or ''} sudah dibebaskan sesudah pembayaran ini.", "Pembebasan harus dibuka dulu oleh yang membebaskannya.")
    return {"kas": [b.get("cash_txn_id")], "nominal": b["amount"], "syarat": {"status": p["status"], "payments": {"$elemMatch": {"id": butir, "voided": {"$ne": True}}}, "payments.status": {"$ne": "pending"}},
            "akibat": f"{uang(b['amount'])} keluar lagi dari rekening penerimanya di pembukuan, dan nota denda {p.get('number') or ''} kembali terhutang sebesar itu."}


async def _tulis_bayar_denda(p: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import penalty_service as ps
    await ps.mundurkan_bayar(p, n["butir"], jejak(n))


# ═══ Aset tetap ═════════════════════════════════════════════════════════════════════════════════════════════════════
async def _siap_aset(a: Dict[str, Any], _b: str) -> Dict[str, Any]:
    nama, sumber = f"{a.get('number') or ''} {a.get('name') or ''}".strip(), a.get("funding_source") or ""
    if a.get("status") == "cancelled":
        raise Tolak(f"Aset {nama} sudah dibatalkan.")
    if sumber == "tagihan":
        raise Tolak(f"Aset {nama} lahir dari tagihan {(a.get('acquisition_bill') or {}).get('bill_number') or ''}.", "Batalkan tagihannya di Keuangan › Hutang › Tagihan; asetnya ikut batal.")
    if sumber not in ("kas", "saldo_awal", "hutang"):
        raise Tolak(f"Aset {nama} berasal dari pindah antar-PT atau aset dalam penyelesaian, jadi tidak dibatalkan sendiri.", "Batalkan atau betulkan dari dokumen asalnya.")
    if a.get("status") != "active" or int(a.get("depreciated_months") or 0) or await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "status": {"$ne": "void"}}, {"_id": 1}):
        raise Tolak(f"Aset {nama} sudah disusutkan, dilepas, atau dipindah.", "Balik dulu penyusutannya di Akuntansi & Pajak › Aset Tetap, atau pakai Lepas aset bila barangnya memang sudah tidak ada.")
    return {"kas": [a["acquisition_cash_txn_id"]] if a.get("acquisition_cash_txn_id") else [], "jurnal": [("fixed_asset_acquisition", a["id"], a["entity_id"])], "nominal": a["acquisition_cost"],
            "tanggal": a.get("acquisition_date"), "pencatat": [a.get("created_by_id"), a.get("created_by")], "syarat": {"status": "active", "depreciated_months": {"$in": [0, None]}},
            "akibat": f"Aset {nama} senilai {uang(a['acquisition_cost'])} keluar dari daftar aset, jurnalnya dibalik" + (", dan uangnya kembali ke rekening asalnya di pembukuan." if sumber == "kas" else ".")}


async def _tahan_aset(a: Dict[str, Any], _n: Dict[str, Any]) -> None:
    """Penyusutan, pelepasan, dan pindah aset menilai status: selama dibatalkan asetnya bukan `active`."""
    r = await db.fin_fixed_assets.update_one({"id": a["id"], "status": {"$in": ["active", "cancelling"]}, "depreciated_months": {"$in": [0, None]}}, {"$set": {"status": "cancelling", "updated_at": now_iso()}})
    if not r.matched_count or await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "status": {"$ne": "void"}}, {"_id": 1}):
        raise ValueError("Aset ini baru saja disusutkan atau dilepas. Muat ulang untuk melihat keadaannya.")


async def _lepas_aset(a: Dict[str, Any], _n: Dict[str, Any]) -> None:
    await db.fin_fixed_assets.update_one({"id": a["id"], "status": "cancelling"}, {"$set": {"status": "active", "updated_at": now_iso()}})


async def _tulis_aset(a: Dict[str, Any], n: Dict[str, Any]) -> None:
    await db.fin_fixed_assets.update_one({"id": a["id"], "status": {"$in": ["active", "cancelling"]}}, {
        "$set": {"status": "cancelled", "book_value": 0.0, "cancelled_at": now_iso(), "cancel_reason": n["alasan"], "cancelled_by": n["pelaku"].get("name") or "", "batal": jejak(n), "updated_at": now_iso()}})


# ═══ Gaji ═══════════════════════════════════════════════════════════════════════════════════════════════════════════
async def _siap_bayar_gaji(r: Dict[str, Any], _b: str) -> Dict[str, Any]:
    if r.get("status") != "paid":
        raise Tolak(f"Penggajian {r.get('number') or ''} belum dibayar, atau pembayarannya sudah dibatalkan.")
    kas = await db.cash_transactions.find_one({"id": r.get("cash_txn_id") or "__none__"}, {"_id": 0}) or {}
    if not kas or kas.get("gl_posted") is True:
        raise Tolak(f"Pembayaran penggajian {r.get('number') or ''} dicatat cara lama, tanpa kas sendiri.", "Betulkan lewat jurnal manual di Akuntansi & Pajak › Buku Besar.")
    return {"kas": [kas["id"]], "nominal": kas["amount"], "pencatat": [r.get("paid_by_id"), r.get("paid_by")], "syarat": {"status": "paid", "cash_txn_id": kas["id"]},
            "akibat": f"{uang(kas['amount'])} kembali ke rekening {r.get('pay_account_name') or 'asalnya'} di pembukuan, dan hutang gaji {r.get('number') or ''} terbuka lagi untuk dibayar ulang."}


async def _tulis_bayar_gaji(r: Dict[str, Any], n: Dict[str, Any]) -> None:
    kunci = ("cash_txn_id", "cash_txn_number", "paid_at", "paid_date", "paid_by", "paid_by_id", "pay_account_id", "pay_account_name", "transfer_total", "transfer_count", "paid_journal_id",
             "paid_journal_number", "pay_gl_status", "pay_gl_error")
    await db.hr_payslips.update_many({"run_id": r["id"], "status": "paid"}, {"$set": {"status": "posted", "updated_at": now_iso()}})
    await db.hr_payroll_runs.update_one({"id": r["id"], "status": "paid", "cash_txn_id": n["kas"][0]}, {
        "$set": {"status": "posted", "updated_at": now_iso()}, "$unset": {k: "" for k in kunci}, "$push": {"pembayaran_batal": {**{k: r[k] for k in kunci if k in r}, "batal": jejak(n)}}})


# ═══ Kurang kas yang ditanggung karyawan ════════════════════════════════════════════════════════════════════════════
async def _siap_kurang_kas(d: Dict[str, Any], butir: str) -> Dict[str, Any]:
    p = _butir(d.get("pelunasan"), butir)
    return {"kas": [p.get("cash_txn_id")], "nominal": p["amount"], "syarat": {"pelunasan": {"$elemMatch": {"id": butir, "voided": {"$ne": True}}}},
            "akibat": f"{uang(p['amount'])} keluar lagi dari rekening penerimanya di pembukuan, dan piutang {d.get('karyawan_nama') or 'karyawan'} dari opname {d.get('number') or ''} terbuka lagi."}


async def _tulis_kurang_kas(d: Dict[str, Any], n: Dict[str, Any]) -> None:
    await db.cash_counts.update_one({"id": d["id"], "pelunasan": {"$elemMatch": {"id": n["butir"], "voided": {"$ne": True}}}}, {
        "$set": {"pelunasan.$.voided": True, "pelunasan.$.batal": jejak(n), "updated_at": now_iso()}, "$inc": {"piutang_dibayar": -_r(n["nominal"])}})


def _izin(modul: str, aksi: str):
    return lambda _d: ((modul, aksi),)


from services.pembatalan_antar_pt import JENIS_ANTAR_PT  # noqa: E402

#: Gaji tanpa `kontrol`: aturan orang keduanya ditanya saat prosesnya disahkan, bukan saat dibayar (`uang_keluar.PINTU`), jadi pembayarnya juga
#: boleh membatalkan catatannya sendiri.
JENIS: Dict[str, Jenis] = {
    "bayar_biaya_masuk": Jenis("landed_cost_vouchers", "pembayaran biaya masuk", "Batalkan pembayaran", _izin("landed_cost", "pay"), _siap_bayar_biaya_masuk, _tulis_bayar_biaya_masuk, "bayar_hutang"),
    "biaya_masuk": Jenis("landed_cost_vouchers", "biaya masuk", "Batalkan biaya masuk", _izin("landed_cost", "approve"), _siap_biaya_masuk, _tulis_biaya_masuk, "biaya_masuk", jurnal_sendiri=_jurnal_biaya_masuk,
                         mulai=_mulai_biaya_masuk),
    "bayar_uang_muka": Jenis("supplier_prepayments", "pembayaran uang muka pemasok", "Batalkan pembayaran", _izin_uang_muka, _siap_bayar_uang_muka, _tulis_bayar_uang_muka, "bayar_hutang",
                             pesan=_pesan_uang_muka, batal_pesan=_lepas_uang_muka),
    "kembali_uang_muka": Jenis("supplier_prepayments", "pengembalian uang muka pemasok", "Batalkan pengembalian", _izin_uang_muka, _siap_kembali_uang_muka, _tulis_kembali_uang_muka),
    "bayar_reimbursement": Jenis("reimbursement_claims", "pembayaran reimbursement", "Batalkan pembayaran", _izin("reimbursement", "pay"), _siap_bayar_reimbursement, _tulis_bayar_reimbursement,
                                 "reimbursement"),
    "terima_setoran": Jenis("cash_deposits", "penerimaan setoran", "Batalkan penerimaan", _izin("cash_holding", "approve"), _siap_terima_setoran, _tulis_terima_setoran, sesudah=_sesudah_setoran),
    "cair_pd": Jenis("cash_advances", "pencairan uang muka", "Batalkan pencairan", _izin("cash_advance", "disburse"), _siap_cair_pd, _tulis_cair_pd, "cairkan_uang_muka",
                    pesan=_tanpa_lpj),
    "pd_kembali_utuh": Jenis("cash_advances", "pengembalian uang muka", "Batalkan pengembalian", _izin("cash_advance", "disburse"), _siap_pd_kembali, _tulis_pd_kembali),
    "lpj": Jenis("cash_advance_settlements", "LPJ", "Batalkan LPJ", _izin("cash_settlement", "approve"), _siap_lpj, _tulis_lpj, "lpj_uang_muka"),
    "bayar_lebih_lpj": Jenis("cash_advance_settlements", "bayar kelebihan LPJ", "Batalkan bayar kelebihan", _izin("cash_settlement", "pay"), _siap_bayar_lebih_lpj, _tulis_bayar_lebih_lpj,
                             "lpj_uang_muka"),
    "terima_sisa_lpj": Jenis("cash_advance_settlements", "terima sisa uang muka", "Batalkan terima sisa", _izin("cash_settlement", "pay"), _siap_terima_sisa, _tulis_terima_sisa),
    "bayar_denda": Jenis("penalties", "pembayaran denda", "Batalkan pembayaran", _izin("penalty", "pay"), _siap_bayar_denda, _tulis_bayar_denda),
    "perolehan_aset": Jenis("fin_fixed_assets", "aset", "Batalkan aset", _izin("fixed_asset", "create"), _siap_aset, _tulis_aset, "uang_keluar_langsung", pesan=_tahan_aset, batal_pesan=_lepas_aset),
    "bayar_gaji": Jenis("hr_payroll_runs", "pembayaran gaji", "Batalkan pembayaran", _izin("payroll", "pay"), _siap_bayar_gaji, _tulis_bayar_gaji),
    "pelunasan_kurang_kas": Jenis("cash_counts", "pelunasan kurang kas", "Batalkan pelunasan", _izin("cash", "approve"), _siap_kurang_kas, _tulis_kurang_kas),
    **JENIS_ANTAR_PT,
}
