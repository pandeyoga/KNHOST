"""G4-C (VB-2, rancangan vendor biaya §5.4; keputusan F1, F3, F6, M7 a, O0-1) — TAGIHAN BIAYA tanpa PO.

Satu koleksi `vendor_bills` (`bill_type="expense"`), bukan koleksi baru: bayar (`ap_payment_service`), kontrabon, Posting
Gagal (`vendor_bills` sudah terdaftar), kartu & umur hutang sudah berbasis tagihan. Potret `ap_ledger="biaya"` saat
dibuat → jurnal Cr Hutang Biaya (`gl_service.akun_hutang_dokumen`), bayar Dr akun yang sama.

Alur: draf → **Ajukan** → (≤ batas) diposting pengaju, atau (> batas / jumlah orang 2) `pending_approval` → **Setujui**
(diposting) / **Tolak** (kembali ke draf beralasan). **Batalkan**: draf, menunggu, atau terposting yang belum dibayar.
PT = PT aktif sesi (N1). Baris: uraian ≥ 3 huruf, akun beban aktif & boleh diposting di PT, nominal > 0; server
menurunkan `items`, total (Σ baris dalam sen, D5), DPP, PPN, total akhir. PPN sesuai faktur dan ≤ ⌈DPP × tarif PPN PT
pada TANGGAL TAGIHAN⌉ (G3-B, `tax_config_service.tax_settings`; PT bukan PKP → tarif 0 → PPN ditolak, masuk nilai baris).
Sakelar `tagihan_biaya.aktif` per PT bawaan mati (H5). Lampiran mengikuti pola LPJ PK-24 (unggah/hapus saat draf).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah, safe_doc, timeline_entry
from db import db

BILL_TYPE = "expense"
K_AKTIF = "tagihan_biaya.aktif"
K_LAMPIRAN = "tagihan_biaya.wajib_lampiran"
TAX_MODES = ("non_ppn", "ppn")
UBAH_DIBOLEHKAN = ("draft",)   # draf (termasuk yang ditolak: kembali ke draf beralasan)
PESAN_MATI = ("Tagihan biaya belum dipakai di PT ini. Pemegang izin kelola pengaturan bisa menyalakannya di "
              "Pengaturan › Pembelian, makloon & tagihan pemasok › Tagihan biaya (pemasok non-produk).")


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def _sen(v: Any) -> int:
    return int(round(float(v or 0) * 100))


async def aktif(entity_id: str) -> bool:
    from services.config_resolver import value_of
    return bool(await value_of(K_AKTIF, {"entity_id": entity_id or ""}))


async def periksa_aktif(entity_id: str) -> None:
    """Tagihan biaya BARU (buat, ajukan) hanya di PT yang menyalakan `tagihan_biaya.aktif` (409, tanpa tulisan)."""
    if not await aktif(entity_id):
        raise HTTPException(status_code=409, detail=PESAN_MATI)


def lampiran_aktif(bill: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [a for a in bill.get("attachments") or [] if not a.get("is_deleted")]


async def periksa_lampiran(bill: Dict[str, Any]) -> None:
    """`tagihan_biaya.wajib_lampiran` PT tagihan → tanpa lampiran ditolak saat diajukan (409)."""
    from services.config_resolver import value_of
    if await value_of(K_LAMPIRAN, {"entity_id": bill.get("entity_id") or ""}) and not lampiran_aktif(bill):
        raise HTTPException(status_code=409, detail=("Lampirkan bukti tagihan (faktur, nota, atau foto) dulu — di PT ini "
                                                     "tagihan biaya wajib berlampiran."))


def entitas_tulis(ctx) -> str:
    """PT dokumen = PT aktif sesi; mode "Semua PT" / tingkat grup ditolak (N1, kas & hutang wajib satu pemilik)."""
    from services.cash_entity_service import assert_owned
    return assert_owned(getattr(ctx, "active_entity_id", "") or "", what="Tagihan biaya")


async def _vendor(vendor_id: str) -> Dict[str, Any]:
    from services import vendor_kind as vk
    sup = await db.suppliers.find_one({"id": vendor_id or ""}, {"_id": 0})
    if not sup:
        raise HTTPException(status_code=400, detail="Pilih pemasok non-produk yang terdaftar.")
    if not vk.non_produk(sup):
        raise HTTPException(status_code=400, detail=(f"“{sup.get('name', '')}” adalah pemasok produk. Tagihan barang "
                                                     "dibuat dari PO (Hutang › Tagihan › Buat dari PO)."))
    if sup.get("status") == "inactive":
        raise HTTPException(status_code=400, detail=f"Pemasok “{sup.get('name', '')}” sudah dinonaktifkan.")
    return sup


#: G6-C (AT-2) — jenis baris tagihan biaya: beban (G4-C), aset tetap, aset dalam penyelesaian.
JENIS_BARIS = ("biaya", "aset", "aset_dp")


async def _akun_aset_baris(entity_id: str, d: Dict[str, Any], i: int) -> Dict[str, Any]:
    from services import fixed_asset_service as fa
    try:
        return await fa.akun_baris_tagihan(entity_id, d)
    except fa.AssetError as exc:
        raise HTTPException(status_code=exc.status_code, detail=f"Baris {i}: {exc}") from exc


async def _baris(lines: List[Any], entity_id: str) -> List[Dict[str, Any]]:
    from services import gl_service as gl
    from services.expense_vendor_service import akun_beban
    if not lines:
        raise HTTPException(status_code=400, detail="Isi minimal satu baris biaya.")
    nama = {}
    out: List[Dict[str, Any]] = []
    for i, ln in enumerate(lines, 1):
        d = ln if isinstance(ln, dict) else ln.model_dump()
        desc = str(d.get("description") or "").strip()
        amt = _r(d.get("amount"))
        if len(desc) < 3:
            raise HTTPException(status_code=400, detail=f"Baris {i}: uraian wajib diisi (min. 3 karakter).")
        if amt <= 0:
            raise HTTPException(status_code=400, detail=f"Baris {i}: nominal harus lebih dari 0.")
        jenis = str(d.get("jenis") or "biaya").strip() or "biaya"
        if jenis not in JENIS_BARIS:
            raise HTTPException(status_code=400, detail=f"Baris {i}: jenis baris tidak dikenal.")
        tambahan: Dict[str, Any] = {}
        if jenis == "biaya":
            code = await akun_beban(str(d.get("expense_account_code") or ""), entity_id)
        else:   # G6-C (AT-2) — akun debit baris aset = akun aset kelompok kategori / akun aset dalam penyelesaian
            info = await _akun_aset_baris(entity_id, {**d, "jenis": jenis, "description": desc}, i)
            code = info["account_code"]
            tambahan = {"jenis_baris": jenis, "aset": info["aset"]}
        if not code:
            raise HTTPException(status_code=400, detail=f"Baris {i}: pilih akun beban.")
        if code not in nama:
            nama[code] = ((await gl.effective_accounts([code], entity_id)).get(code) or {}).get("name", "")
        out.append({"line_no": i, "product_id": "", "product_name": desc, "description": desc,
                    "expense_account_code": code, "expense_account_name": nama[code], "quantity": 1, "billed_qty": 1,
                    "unit": "jasa", "price": amt, "subtotal": amt, "line_total": amt, **tambahan})
    return out


async def _pajak(entity_id: str, bill_date: str, tax_mode: str, ppn_amount: Any, harga_sen: int) -> Dict[str, Any]:
    """Pajak tagihan biaya dari aturan pajak PT pada TANGGAL TAGIHAN, rumus yang SAMA dengan tagihan ber-PO
    (`config_service.compute_tax` → `ppn_breakdown`, harga belum termasuk PPN): DPP (nilai lain bila aturan PT
    memakainya), tarif, mode, potret aturan (`tax_snapshot`, TX-T1 D3).

    G4-C R1 (T5) — `non_ppn` → PPN 0 (DPP = harga); `ppn` → nominal faktur, > 0 dan ≤ ⌈harga × tarif efektif⌉ (tarif ×
    DPP nilai lain; dulu ⌈harga × tarif⌉ menerima 12 % dari harga padahal PPN sah 11 %)."""
    from services import tax_config_service as tcs
    from services.config_resolver import saat_tanggal
    from services.config_service import ppn_breakdown
    if tax_mode not in TAX_MODES:
        raise HTTPException(status_code=400, detail="Jenis pajak tagihan harus tanpa PPN atau dengan PPN.")
    aturan = tcs.potret(await tcs.tax_settings(entity_id, saat_tanggal(bill_date)))
    aturan["ppn_mode"] = "excluded"   # R2 (C3-P4) — potret = mode yang DIPAKAI (tagihan biaya: harga belum termasuk PPN)
    harga = round(harga_sen / 100, 2)
    pajak = {"tax_snapshot": aturan, "ppn_mode": "excluded"}
    if tax_mode == "non_ppn":
        # R2 (C3-P4) — sama dengan `compute_order_pricing` non_ppn: tanpa Faktur Pajak Masukan, potret bukan PKP.
        aturan.update({"ppn_rate": 0.0, "is_pkp": False})
        return {**pajak, "dpp": harga, "ppn_rate": 0.0, "dpp_nilai_lain": False, "is_pkp": False, "ppn_amount": 0.0}
    tarif = float(aturan.get("ppn_rate") or 0)
    if tarif <= 0 or not aturan.get("is_pkp", True):
        raise HTTPException(status_code=400, detail=(f"Tarif PPN PT ini pada {bill_date} adalah 0 (PT bukan PKP): PPN "
                                                     "masukan tidak bisa dikreditkan — masukkan PPN ke nominal baris."))
    hit = ppn_breakdown(harga, tarif, "excluded", True, bool(aturan.get("dpp_nilai_lain")), aturan=aturan)
    ppn_sen = _sen(ppn_amount)
    if ppn_sen <= 0:
        raise HTTPException(status_code=400, detail="Isi nominal PPN sesuai faktur, atau pilih tanpa PPN.")
    batas = math.ceil(harga_sen * float(hit["effective_rate"]) / 100)
    if ppn_sen > batas:
        dasar = (f"{tarif:g}% × DPP nilai lain {rupiah(hit['dpp'])}" if hit["dpp_nilai_lain"]
                 else f"{tarif:g}% × DPP {rupiah(hit['dpp'])}")
        raise HTTPException(status_code=400, detail=(f"PPN {rupiah(ppn_sen / 100)} melebihi PPN faktur yang sah ({dasar} = "
                                                     f"paling banyak {rupiah(batas / 100)}, aturan pajak pada {bill_date})."))
    return {**pajak, "dpp": hit["dpp"], "ppn_rate": tarif, "dpp_nilai_lain": bool(hit["dpp_nilai_lain"]),
            "is_pkp": True, "ppn_amount": round(ppn_sen / 100, 2)}


def _tanggal(nilai: str, *, wajib: bool, label: str) -> str:
    from services.book_date import tanggal_buku
    if not (nilai or "").strip():
        return tanggal_buku() if wajib else ""
    try:
        return tanggal_buku(nilai)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{label} tidak dikenali (YYYY-MM-DD).") from exc


def _pesan_invoice_ganda(inv_no: str) -> str:
    return f"No. invoice pemasok “{inv_no}” sudah pernah ditagihkan."


async def _invoice_ganda(supplier_id: str, inv_no: str, kecuali: str = "") -> None:
    from services.vendor_bill_service import ACTIVE_BILL_STATUSES
    if not inv_no:
        return
    q: Dict[str, Any] = {"supplier_id": supplier_id, "supplier_invoice_no": inv_no,
                         "status": {"$in": sorted(ACTIVE_BILL_STATUSES)}}
    if kecuali:
        q["id"] = {"$ne": kecuali}
    if await db.vendor_bills.find_one(q, {"_id": 1}):
        raise HTTPException(status_code=409, detail=_pesan_invoice_ganda(inv_no))


def _tolak_kembar(inv_no: str) -> HTTPException:
    """Perbaikan G4 (M-2) — `DuplicateKeyError` dari indeks unik `uq_supplier_invoice` (dua pembuat bersamaan lolos
    `_invoice_ganda` yang sama; yang kalah ditolak indeks) → 409 berkalimat, bukan 500. Pola `POST /vendor-bills`."""
    return HTTPException(status_code=409, detail=_pesan_invoice_ganda(inv_no) if inv_no else
                         "Tagihan ini bertabrakan dengan tagihan lain yang baru disimpan. Muat ulang lalu ulangi.")


async def _isi(data: Dict[str, Any], entity_id: str, kecuali: str = "") -> Dict[str, Any]:
    """PERIKSA + hitung isi tagihan dari permintaan (tanpa tulisan)."""
    sup = await _vendor(data.get("vendor_id") or "")
    inv_no = str(data.get("supplier_invoice_no") or "").strip()
    await _invoice_ganda(sup["id"], inv_no, kecuali)
    bill_date = _tanggal(data.get("bill_date") or "", wajib=True, label="Tanggal tagihan")
    due_date = _tanggal(data.get("due_date") or "", wajib=False, label="Jatuh tempo")
    if due_date and due_date < bill_date:
        raise HTTPException(status_code=400, detail="Jatuh tempo tidak boleh sebelum tanggal tagihan.")
    items = await _baris(list(data.get("lines") or []), entity_id)
    harga_sen = sum(_sen(it["line_total"]) for it in items)
    tax_mode = str(data.get("tax_mode") or "non_ppn")
    pajak = await _pajak(entity_id, bill_date, tax_mode, data.get("ppn_amount"), harga_sen)
    harga = round(harga_sen / 100, 2)
    grand = round((harga_sen + _sen(pajak["ppn_amount"])) / 100, 2)
    return {"supplier_id": sup["id"], "supplier_name": sup.get("name", ""), "supplier_npwp": sup.get("npwp", ""),
            "supplier_invoice_no": inv_no, "bill_date": bill_date, "due_date": due_date, "items": items,
            "total_amount": harga, "net_subtotal": harga, **pajak, "grand_total": grand,
            "outstanding": grand, "tax_mode": tax_mode, "notes": str(data.get("notes") or "").strip()}


def bill_id_dari_mutasi(entity_id: str, kunci: str) -> str:
    """G6-C (RB-2) — id tetap tagihan biaya dari baris mutasi (`02` §1 langkah 2): kunci = `kunci_dokumen` baris
    (id baris + jenis + generasi), jadi kirim ulang memakai tagihan yang sama."""
    import hashlib
    return "vbill_" + hashlib.sha1(f"{entity_id}|{kunci}".encode("utf-8")).hexdigest()[:20]


async def _draf_baru(isi: Dict[str, Any], entity_id: str, *, bill_id: str, pembuat: Dict[str, Any],
                     editors: List[str], jejak: Dict[str, Any]) -> Dict[str, Any]:
    """Dokumen draf tagihan biaya (satu bentuk untuk buat manual, dari mutasi, & terbit dari templat berulang)."""
    from services.vendor_bill_service import next_bill_number
    now = now_iso()
    return {"id": bill_id, "bill_number": await next_bill_number(entity_id), "bill_type": BILL_TYPE,
            "ap_ledger": "biaya", "po_id": "", "po_number": "", "entity_id": entity_id, **isi,
            "discount_total": 0.0, "match_status": "not_applicable", "match_exceptions": [], "status": "draft",
            "approval_required": False, "approval_status": "", "amount_paid": 0.0, "payment_status": "unpaid",
            "payments": [], "attachments": [], "created_by": pembuat.get("name", ""),
            "created_by_id": pembuat.get("id", ""), "editors": [e for e in dict.fromkeys(editors) if e],
            "timeline": [jejak], "created_at": now, "updated_at": now}


async def buat(data: Dict[str, Any], actor: Dict[str, Any], entity_id: str, *, bill_id: str = "",
               dari_mutasi: Optional[Dict[str, Any]] = None, isi: Optional[Dict[str, Any]] = None,
               lampiran: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Draf tagihan biaya. G6-C (RB-2) — `bill_id` tetap + `dari_mutasi` {line_id, bank_account_id, generasi} bila lahir
    dari baris mutasi (`bank_line_booking_service`); `isi` = hasil `_isi` yang sudah diperiksa pemanggil; `lampiran` =
    lampiran yang sudah disalin ke penyimpanan tagihan. Id tetap yang sudah ada → dokumen itu dikembalikan (ulang)."""
    from dependencies import audit
    await periksa_aktif(entity_id)
    if bill_id:
        lama = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0})
        if lama:
            return safe_doc(lama)
    isi = isi or await _isi(data, entity_id)
    bill = await _draf_baru(isi, entity_id, bill_id=bill_id or new_id("vbill"), pembuat=actor,
                            editors=[actor.get("id", "")],
                            jejak=timeline_entry("created", "Tagihan biaya dibuat (draf)", actor.get("name", ""),
                                                 f"{isi['supplier_name']} · {rupiah(isi['grand_total'])}"))
    bill["attachments"] = list(lampiran or [])
    if dari_mutasi:
        bill["dari_mutasi"] = dict(dari_mutasi)
    from pymongo.errors import DuplicateKeyError
    try:
        await db.vendor_bills.insert_one(dict(bill))
    except DuplicateKeyError as exc:   # M-2 — balapan cek-lalu-sisip nomor invoice
        raise _tolak_kembar(isi["supplier_invoice_no"]) from exc
    await audit(actor.get("name", ""), "expense_bill_created", "vendor_bill", bill["id"],
                {"bill_number": bill["bill_number"], "grand_total": bill["grand_total"], "supplier_id": bill["supplier_id"]})
    return safe_doc(bill)


async def terbit_dari_templat(t: Dict[str, Any], period: str, tanggal: str, *, bill_id: str, recurring_key: str,
                              dipindah_dari: str = "") -> Dict[str, Any]:
    """G6-A T8 (VB-3; rancangan vendor biaya §5.7) — titik terbit DRAF tagihan biaya dari templat berulang.

    Isi dihitung `_isi` yang SAMA dengan buat manual (pemasok non-produk aktif, akun beban aktif, PPN pada tanggal
    tagihan); status `draft` — tidak ada jurnal sampai seseorang mengajukan/menyetujui lewat pintu biasa (F2/F7).
    Pembuat = pembuat templat; `editors` = pembuat + pengubah templat (pembanding orang kedua, F6). Id tetap dari
    pemanggil (`recurring_template_service`): sudah ada → dokumen itu dikembalikan (draf yang dibatalkan tidak lahir
    ulang). Galat isi (pemasok nonaktif, akun nonaktif, PPN di luar tarif) dilempar ke pemanggil (`HTTPException`)."""
    from dependencies import audit
    from indexes import is_duplicate_on
    from pymongo.errors import DuplicateKeyError
    from services.periodic_posting import label_periode
    ada = await db.vendor_bills.find_one({"$or": [{"id": bill_id}, {"recurring_key": recurring_key}]}, {"_id": 0})
    if ada:
        return safe_doc(ada)
    hari = int(t.get("jatuh_tempo_hari") or 0)
    from datetime import date, timedelta
    jatuh = (date.fromisoformat(tanggal) + timedelta(days=hari)).isoformat() if hari else ""
    isi = await _isi({"vendor_id": t.get("vendor_id"), "supplier_invoice_no": "", "bill_date": tanggal,
                      "due_date": jatuh, "lines": t.get("lines") or [], "tax_mode": t.get("tax_mode") or "non_ppn",
                      "ppn_amount": t.get("ppn_amount") or 0,
                      "notes": f"Berulang · {label_periode(period)} · {t.get('name') or ''}"}, t["entity_id"])
    pembuat = {"id": t.get("created_by_id", ""), "name": t.get("created_by_name", "")}
    catatan = f"{t.get('name') or ''} · {label_periode(period)} · {rupiah(isi['grand_total'])}"
    if dipindah_dari:
        catatan += f" · tanggal dipindah dari {dipindah_dari} (periode itu sudah ditutup)"
    bill = await _draf_baru(isi, t["entity_id"], bill_id=bill_id, pembuat=pembuat,
                            editors=[t.get("created_by_id", ""), *(t.get("editors") or [])],
                            jejak=timeline_entry("created", "Draf lahir dari templat berulang", "Sistem", catatan))
    bill.update({"recurring_template_id": t["id"], "recurring_key": recurring_key, "recurring_name": t.get("name", ""),
                 "period": period, "nominal_mode": t.get("nominal_mode") or "tetap", "dipindah_dari": dipindah_dari})
    try:
        await db.vendor_bills.insert_one(dict(bill))
    except DuplicateKeyError as exc:
        # Hanya duplikat kunci draf ini (pemanggil serentak: `uq_recurring_key` / id tetap) = sudah lahir → dokumen
        # pemenang. Duplikat indeks lain (mis. nomor tagihan kembar) dilempar: templat tidak maju, gagalnya tercatat
        # (putaran perbaikan 1, T8 I-1). Pemenang tidak ditemukan → galat, bukan dokumen yang tidak pernah tersimpan.
        if not (is_duplicate_on(exc, "recurring_key") or is_duplicate_on(exc, "id")):
            raise
        menang = await db.vendor_bills.find_one({"$or": [{"id": bill_id}, {"recurring_key": recurring_key}]},
                                                {"_id": 0})
        if not menang:
            raise
        return safe_doc(menang)
    await audit("Sistem", "expense_bill_recurring_born", "vendor_bill", bill["id"],
                {"bill_number": bill["bill_number"], "grand_total": bill["grand_total"], "template_id": t["id"],
                 "period": period, "dipindah_dari": dipindah_dari})
    return safe_doc(bill)


async def ambil(bill_id: str) -> Dict[str, Any]:
    bill = await db.vendor_bills.find_one({"id": bill_id, "bill_type": BILL_TYPE}, {"_id": 0})
    if not bill:
        raise HTTPException(status_code=404, detail="Tagihan biaya tidak ditemukan.")
    return safe_doc(bill)


def _harus_draf(bill: Dict[str, Any]) -> None:
    if bill.get("status") not in UBAH_DIBOLEHKAN:
        raise HTTPException(status_code=409, detail=("Tagihan ini sudah diajukan — hanya draf yang bisa diubah. Tolak "
                                                     "atau batalkan dulu bila perlu dikoreksi."))


async def _periksa_dari_mutasi(bill: Dict[str, Any], isi: Dict[str, Any]) -> None:
    """G6-C (RB-2) — tagihan yang lahir dari baris mutasi dibayar PENUH dari mutasi itu: total tetap = nominal mutasi dan
    tanggal tagihan tidak sesudah tanggal mutasi (400, tanpa tulisan)."""
    dm = bill.get("dari_mutasi") or {}
    if not dm.get("line_id"):
        return
    ln = await db.bank_statement_lines.find_one({"id": dm["line_id"]}, {"_id": 0, "amount": 1, "stmt_date": 1}) or {}
    if ln and _sen(isi["grand_total"]) != _sen(ln.get("amount")):
        raise HTTPException(status_code=400, detail=(
            f"Tagihan ini dibuat dari mutasi bank {rupiah(_r(ln.get('amount')))}: totalnya harus tetap sama dengan "
            "nominal mutasi. Untuk nominal lain, batalkan tagihan ini lalu catat lagi dari mutasinya."))
    tgl = ln.get("stmt_date") or dm.get("stmt_date") or ""
    if tgl and isi.get("bill_date") and isi["bill_date"] > tgl:
        raise HTTPException(status_code=400, detail=(f"Tanggal tagihan {isi['bill_date']} tidak boleh sesudah tanggal "
                                                     f"mutasi bank {tgl} yang membayarnya."))


def punya_baris_aset(bill: Dict[str, Any]) -> bool:
    return any((it.get("jenis_baris") or "") in ("aset", "aset_dp") for it in bill.get("items") or [])


def _tanda_aset(bill: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan berbaris aset: `aset_status: pending` ditulis bersama tulisan `posted` — proses yang mati sebelum aset
    lahir tetap terlihat di Posting Gagal (`vendor_bill_aset`)."""
    return {"aset_status": "pending"} if punya_baris_aset(bill) else {}


async def _lahirkan_aset(bill_id: str, actor: Dict[str, Any], *, ulang: bool = False) -> List[str]:
    """G6-C (AT-2) — aset/ADP dari baris tagihan terposting (`fixed_asset_service.lahirkan_dari_tagihan`, idempoten).
    Putaran perbaikan 1 (T6) — gagal → `aset_status: failed` + galat + linimasa (sekali, bukan tiap ulang) lalu
    melempar; berhasil → `aset_status: done`."""
    import logging
    from services import fixed_asset_service as fa
    bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0}) or {}
    try:
        ids = await fa.lahirkan_dari_tagihan(bill, actor or {})
    except Exception as exc:
        logging.getLogger(__name__).warning("[G6-C] aset dari tagihan %s gagal: %s", bill_id, exc)
        upd: Dict[str, Any] = {"$set": {"aset_status": "failed", "aset_error": str(exc)[:300],
                                        "aset_failed_at": now_iso()}}
        if not ulang:
            upd["$push"] = {"timeline": timeline_entry(
                "asset_failed", "Aset dari tagihan belum tercatat", (actor or {}).get("name", ""),
                f"{str(exc)[:200]} — ulangi dari Keuangan › Posting Gagal (Aset dari Tagihan Biaya).")}
        await db.vendor_bills.update_one({"id": bill_id}, upd)
        raise
    await db.vendor_bills.update_one({"id": bill_id}, {"$set": {"aset_status": "done"},
                                                       "$unset": {"aset_error": "", "aset_failed_at": ""}})
    return ids


async def ulang_aset(bill_id: str, actor: Dict[str, Any]) -> None:
    """Jalur ulang Posting Gagal `vendor_bill_aset`: aset dari tagihan terposting dilahirkan lagi (idempoten — aset
    yang sudah lahir dipakai ulang). Masih gagal → melempar (panel: 409)."""
    bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0, "status": 1, "bill_number": 1}) or {}
    if bill.get("status") not in ("posted", "partial", "paid"):
        raise ValueError(f"Tagihan {bill.get('bill_number') or ''} tidak terposting — aset tidak dilahirkan.")
    ids = await _lahirkan_aset(bill_id, actor, ulang=True)
    await db.vendor_bills.update_one({"id": bill_id}, {"$push": {"timeline": timeline_entry(
        "asset_created", "Aset dari tagihan tercatat (ulang Posting Gagal)", (actor or {}).get("name", ""),
        f"{len(ids)} aset/ADP")}})


async def _sesudah_posting(hasil: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """G6-C — kait SESUDAH tagihan biaya terposting (ajukan jalur langsung, setujui): (RB-2) tagihan dari baris mutasi
    dibayar dari baris itu dan barisnya ditautkan (`bank_line_booking_service.tautkan_dokumen`; baris yang sedang
    dipegang alur "Catat dari mutasi" dilewati — alur itu sendiri yang membayar). Galat kait tidak membatalkan posting:
    penanda baris memuat pesannya dan "Catat dari mutasi" di baris itu meneruskan.
    (AT-2) baris aset / aset dalam penyelesaian → aset lahir (`fixed_asset_service.lahirkan_dari_tagihan`, idempoten)."""
    if punya_baris_aset(hasil):
        try:
            hasil["aset_ids"] = await _lahirkan_aset(hasil["id"], actor or {})
        except Exception:  # noqa: BLE001 — tagihan sudah sah; tercatat di tagihan + Posting Gagal (diulang dari sana)
            pass
    if not (hasil.get("dari_mutasi") or {}).get("line_id"):
        return hasil
    from services import bank_line_booking_service as cdm
    await cdm.tautkan_dokumen("vendor_bill", hasil["id"])
    fresh = await db.vendor_bills.find_one({"id": hasil["id"]}, {"_id": 0})
    if not fresh:
        return hasil
    from routers.vendor_bills import _hydrate
    return _hydrate(safe_doc(fresh))


async def ubah(bill: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ubah draf (isi lengkap seperti saat dibuat). Pengubah dicatat (`editors`) — pembanding orang kedua (F6)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from pymongo.errors import DuplicateKeyError
    _harus_draf(bill)
    isi = await _isi(data, bill["entity_id"], kecuali=bill["id"])
    await _periksa_dari_mutasi(bill, isi)
    sebelum = {k: bill.get(k) for k in ("grand_total", "ppn_amount", "bill_date", "supplier_id")}
    try:
        baru = await db.vendor_bills.find_one_and_update(
            {"id": bill["id"], "status": {"$in": list(UBAH_DIBOLEHKAN)}},
            {"$set": {**isi, "updated_at": now_iso()}, "$addToSet": {"editors": actor.get("id", "")},
             "$push": {"timeline": timeline_entry("edited", "Draf tagihan biaya diubah", actor.get("name", ""),
                                                  f"{rupiah(sebelum['grand_total'] or 0)} → "
                                                  f"{rupiah(isi['grand_total'])}")}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError as exc:   # M-2 — balapan nomor invoice dengan tagihan lain
        raise _tolak_kembar(isi["supplier_invoice_no"]) from exc
    if not baru:
        raise HTTPException(status_code=409, detail="Tagihan baru saja diajukan orang lain. Muat ulang.")
    await audit(actor.get("name", ""), "expense_bill_updated", "vendor_bill", bill["id"],
                {k: isi[k] for k in sebelum}, before=sebelum)
    return safe_doc(baru)


# ─── Lampiran (pola PK-24: unggah & hapus hanya saat draf) ─────────────────────────────────────────────────────────────
async def tambah_lampiran(bill: Dict[str, Any], filename: str, content_type: str, data: bytes,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import storage_service as storage
    _harus_draf(bill)
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    att_id = new_id("att")
    path = f"vendor_bills/{bill['id']}/{att_id}.{storage.ext_of(filename)}"
    await storage.put_object(path, data, ct)
    att = {"id": att_id, "filename": filename or "lampiran", "content_type": ct, "size": len(data), "path": path,
           "uploaded_by": actor.get("name", ""), "uploaded_by_id": actor.get("id", ""), "uploaded_at": now_iso()}
    res = await db.vendor_bills.update_one({"id": bill["id"], "status": {"$in": list(UBAH_DIBOLEHKAN)}},
                                           {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()},
                                            "$addToSet": {"editors": actor.get("id", "")}})   # R1 M6-3 — pengubah draf
    if not res.modified_count:
        try:
            await storage.delete_object(path)
        except Exception:  # noqa: BLE001
            pass
        raise HTTPException(status_code=409, detail="Tagihan baru saja diajukan — lampiran tidak disimpan.")
    await audit(actor.get("name", ""), "expense_bill_attachment_added", "vendor_bill", bill["id"],
                {"attachment_id": att_id, "filename": att["filename"]})
    return att


async def ambil_lampiran(bill: Dict[str, Any], att_id: str):
    from services import storage_service as storage
    att = next((a for a in lampiran_aktif(bill) if a.get("id") == att_id), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus_lampiran(bill: Dict[str, Any], att_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import storage_service as storage
    _harus_draf(bill)
    att = next((a for a in lampiran_aktif(bill) if a.get("id") == att_id), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    res = await db.vendor_bills.update_one({"id": bill["id"], "status": {"$in": list(UBAH_DIBOLEHKAN)}},
                                           {"$pull": {"attachments": {"id": att_id}}, "$set": {"updated_at": now_iso()},
                                            "$addToSet": {"editors": actor.get("id", "")}})   # R1 M6-3 — pengubah draf
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Tagihan baru saja diajukan — lampiran tidak dihapus.")
    try:
        await storage.delete_object(att["path"])
    except Exception:  # noqa: BLE001 — berkas yatim tidak menggagalkan penghapusan dari dokumen
        pass
    await audit(actor.get("name", ""), "expense_bill_attachment_deleted", "vendor_bill", bill["id"],
                {"attachment_id": att_id})
    return {"deleted": att_id}


# ─── Ajukan · Setujui · Tolak · Batalkan (kontrak posting `02` §1; kontrol dua orang `kontrol.tagihan_biaya.*`) ─────────
AKSI_KONTROL = "tagihan_biaya"
JENIS_SETUJU = "vendor_bill.biaya"


def pengaju(bill: Dict[str, Any]) -> List[str]:
    """Pembanding orang kedua (F6): pembuat, setiap pengubah draf (termasuk pengunggah & penghapus lampiran, R1 M6-3),
    dan pengaju (id akun)."""
    out: List[str] = []
    for x in [bill.get("created_by_id"), *(bill.get("editors") or []), bill.get("submitted_by_id")]:
        if x and x not in out:
            out.append(str(x))
    return out


async def _periksa_posting(bill: Dict[str, Any], actor: Dict[str, Any], when: str) -> Dict[str, Any]:
    """PERIKSA sebelum tulisan apa pun: akun beban tiap baris masih aktif di PT, baris jurnal (akun hutang, PPN,
    periode TANGGAL TAGIHAN) lolos `preflight_entry`, anggaran per akun baris (`budget.mode` PT). → hasil anggaran."""
    from services import budget_service as bs
    from services import gl_service as gl
    from services.expense_vendor_service import akun_beban
    ent = bill.get("entity_id") or ""
    for i, it in enumerate(bill.get("items") or [], 1):
        if (it.get("jenis_baris") or "biaya") == "biaya":
            await akun_beban(it.get("expense_account_code") or "", ent)
        else:   # G6-C (AT-2) — kategori/ADP masih sah (mis. ADP belum diselesaikan orang lain)
            await _akun_aset_baris(ent, {**(it.get("aset") or {}), "jenis": it["jenis_baris"],
                                         "description": it.get("description") or ""}, i)
    try:
        await gl.preflight_tagihan_biaya(bill)
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except gl.JournalValidationError as exc:
        raise HTTPException(status_code=409, detail=f"Tagihan belum bisa dibukukan: {exc}. Tidak ada yang berubah.") from exc
    try:
        return await bs.enforce_budget(ent, await bs.bill_budget_targets(bill), when=when,
                                       date=bill.get("bill_date") or "", actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def versi(bill: Dict[str, Any]) -> Dict[str, Any]:
    """G4-C R1 (C6-1) — syarat VERSI bacaan untuk tulisan perpindahan status: setiap tulisan isi/status tagihan biaya
    (ubah, lampiran, ajukan, tolak) memperbarui `updated_at`, jadi tulisan bersyarat versi ini gagal bila isi yang dinilai
    (potret kontrol, PERIKSA jurnal & anggaran) sudah berubah."""
    return {"updated_at": bill.get("updated_at")}


async def ajukan(bill: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Draf → (≤ batas, jumlah orang 1) diposting pengajunya, atau → `pending_approval` dengan potret keputusan.
    G4-C R1 (C6-1, M6-1) — satu tulisan bersyarat `status=draft` + versi bacaan; jalur langsung menulis potret & pengaju
    di tulisan `posted` yang sama (`_post_bill(match=…, tambahan=…)`)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from services import dual_control as dc
    _harus_draf(bill)
    ent = bill.get("entity_id") or ""
    await periksa_aktif(ent)
    await _vendor(bill.get("supplier_id") or "")
    await _invoice_ganda(bill.get("supplier_id") or "", bill.get("supplier_invoice_no") or "", bill["id"])
    await periksa_lampiran(bill)
    grand = _r(bill.get("grand_total"))
    potret = await dc.potret_keputusan(AKSI_KONTROL, ent, grand)
    langsung = not potret["dua_orang"]
    budget = await _periksa_posting(bill, actor, "bill_approve" if langsung else "bill_submit")
    sets = {"kontrol_potret": potret, "submitted_by": actor.get("name", ""), "submitted_by_id": actor.get("id", ""),
            "submitted_at": now_iso(), "budget_check": budget}
    if langsung:
        from routers.vendor_bills import _post_bill
        return await _sesudah_posting(await _post_bill(
            bill["id"], actor, note="diposting pengaju (di bawah batas dua orang)",
            match={"status": "draft", **versi(bill)}, tambahan={**sets, **_tanda_aset(bill)}), actor)
    baru = await db.vendor_bills.find_one_and_update(
        {"id": bill["id"], "status": "draft", **versi(bill)},
        {"$set": {**sets, "updated_at": now_iso(), "status": "pending_approval", "approval_required": True, "approval_status": "pending",
                  "rejection_reason": ""},
         "$push": {"timeline": timeline_entry("submitted_for_approval", "Menunggu persetujuan", actor.get("name", ""),
                                              "di atas batas dua orang — disetujui orang selain pembuat & pengajunya")}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail=("Tagihan berubah sejak diperiksa (diubah atau diajukan orang lain) — "
                                                     "tidak ada yang diajukan. Muat ulang lalu ajukan lagi."))
    await audit(actor.get("name", ""), "expense_bill_submitted", "vendor_bill", bill["id"],
                {"bill_number": bill.get("bill_number"), "to": "pending_approval", "grand_total": grand})
    return safe_doc(baru)


async def setujui(bill: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan menunggu → diposting. Izin `expense_bill.approve` + Aturan Persetujuan `vendor_bill.biaya`; pembuat,
    pengubah, dan pengaju ditolak kecuali izin putus sendiri / satu-satunya pemegang izin (G2-C1, O0-1) — memakai
    keputusan yang DIPOTRET saat diajukan (G2-D)."""
    from services import approval_policy_service as aps
    from services import dual_control as dc
    ent = bill.get("entity_id") or ""
    grand = _r(bill.get("grand_total"))
    await aps.assert_can_decide(JENIS_SETUJU, ent, grand, actor)
    if bill.get("status") != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Tagihan berstatus '{bill.get('status')}', tidak menunggu persetujuan.")
    await dc.tolak_bila_pelaku_sama("tagihan_biaya", bill, actor, ent, nominal=grand, pengaju=pengaju(bill),
                                    dua_orang=dc.dua_orang_dari(bill.get("kontrol_potret")))
    budget = await _periksa_posting(bill, actor, "bill_approve")
    # G4-C R1 (C6-1, M6-2) — setuju + posting dalam SATU tulisan bersyarat `pending_approval` + versi bacaan: tolak (→ draf)
    # lalu ubah di sela membuat tulisan ini gagal (409) — tanpa kolom setuju basi.
    from routers.vendor_bills import _post_bill
    return await _sesudah_posting(await _post_bill(
        bill["id"], actor, note=f"disetujui oleh {actor.get('name', '')}",
        match={"status": "pending_approval", **versi(bill)},
        tambahan={"approved_by": actor.get("name", ""), "approved_by_id": actor.get("id", ""),
                  "approved_at": now_iso(), "budget_check": budget, **_tanda_aset(bill)}), actor)


async def tolak(bill: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan menunggu → kembali ke DRAF beralasan (bisa diperbaiki lalu diajukan lagi; keputusan builder §11.7)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from services import approval_policy_service as aps
    await aps.assert_can_decide(JENIS_SETUJU, bill.get("entity_id"), _r(bill.get("grand_total")), actor, action="reject")
    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise HTTPException(status_code=400, detail="Alasan penolakan wajib diisi (min. 5 karakter).")
    baru = await db.vendor_bills.find_one_and_update(
        {"id": bill["id"], "status": "pending_approval"},
        {"$set": {"status": "draft", "approval_required": False, "approval_status": "rejected",
                  "rejection_reason": alasan, "rejected_by": actor.get("name", ""), "rejected_at": now_iso(),
                  "updated_at": now_iso()},
         "$unset": {"kontrol_potret": "", "approved_by": "", "approved_by_id": "", "approved_at": ""},
         "$push": {"timeline": timeline_entry("rejected", "Tagihan ditolak — kembali ke draf", actor.get("name", ""),
                                              alasan)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Tagihan tidak menunggu persetujuan (sudah diproses). Muat ulang.")
    await audit(actor.get("name", ""), "expense_bill_rejected", "vendor_bill", bill["id"],
                {"bill_number": bill.get("bill_number")}, reason=alasan)
    return safe_doc(baru)


async def _periksa_pembalik(bill: Dict[str, Any]) -> None:
    """G4-C R1 (I6-1) — PERIKSA (P2) baris jurnal pembalik SEBELUM klaim saga: Dr↔Cr jurnal asal tagihan, tanggal pembalik
    (`gl_service.tanggal_pembalik_tagihan`, sama dengan `reverse_vendor_bill`), lewat periode dokumen + `preflight_entry`
    (pemetaan, akun aktif, periode). Gagal → 409 berkalimat, tanpa tulisan. Tagihan tanpa jurnal asal (Posting Gagal)
    tidak punya pembalik: hanya periode hari ini yang diperiksa.

    Perbaikan G4 (I-2) — tanggal tagihan biaya boleh maju (jurnal asal bertanggal tagihan); pembalik tidak boleh
    mendahului jurnal asalnya, jadi periode yang diperiksa = periode tanggal pembalik itu, bukan selalu hari ini."""
    from services import gl_service as gl
    from services.book_date import periksa_periode_dokumen_409
    je = await gl.jurnal_tagihan_aktif(bill["id"])
    tgl = gl.tanggal_pembalik_tagihan(je)
    await periksa_periode_dokumen_409(bill.get("entity_id") or "", tgl, jenis="pembatalan tagihan")
    if not je:
        return
    lines = [{"account_code": ln.get("account_code"), "debit": float(ln.get("credit") or 0),
              "credit": float(ln.get("debit") or 0), "description": ln.get("description", "")}
             for ln in je.get("lines") or []]
    try:
        await gl.preflight_entry(lines=lines, entity_id=bill.get("entity_id") or "", date=tgl,
                                 source_type="vendor_bill_reversal")
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=f"{exc} Tidak ada yang berubah.") from exc
    except ValueError as exc:   # JournalValidationError dkk. (mis. akun beban nonaktif sesudah tagihan dibukukan)
        raise HTTPException(status_code=409, detail=(f"Jurnal pembalik tagihan {bill.get('bill_number') or ''} belum bisa "
                                                     f"diterbitkan: {exc}. Tidak ada yang berubah.")) from exc


def _dipegang(holder: Dict[str, Any]) -> HTTPException:
    return HTTPException(status_code=409, detail=f"Tagihan ini dipegang kontrabon {holder.get('number')} — keluarkan "
                                                  "dulu dari kontrabon.")


async def periksa_batal(bill: Dict[str, Any], alasan: str, *, bayar_dari_mutasi: float = 0.0) -> None:
    """PERIKSA tanpa tulisan SEMUA penolakan pembatalan tagihan biaya (satu sumber untuk Batalkan di layar Hutang dan
    "Batalkan pencatatan" dari mutasi — G6-C putaran perbaikan 1, ruling pemimpin): alasan ≥ 5 karakter, status, tanpa
    pembayaran lain (`bayar_dari_mutasi` = pembayaran dari baris mutasi asal yang ikut dibatalkan), tidak dipegang
    kontrabon, dan untuk tagihan terposting: aset/ADP dari tagihan belum dipakai (G6-C AT-2) + periode & baris jurnal
    pembalik tagihan (I-2)."""
    from services import contra_bon_service as cbs
    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise HTTPException(status_code=400, detail="Alasan pembatalan wajib diisi (min. 5 karakter).")
    status = bill.get("status")
    boleh = ("draft", "pending_approval", "posted") + (("partial", "paid") if bayar_dari_mutasi > 0 else ())
    if status not in boleh:
        raise HTTPException(status_code=409, detail=f"Tagihan berstatus '{status}' tidak bisa dibatalkan.")
    if _r(bill.get("amount_paid")) - _r(bayar_dari_mutasi) > 0.01:
        raise HTTPException(status_code=400, detail="Tagihan yang sudah ada pembayaran tidak bisa dibatalkan.")
    if holder := await cbs.active_holder_of(bill["id"]):
        raise _dipegang(holder)
    if status in ("posted", "partial", "paid"):
        from services import fixed_asset_service as fa
        try:   # G6-C (AT-2) — aset dari tagihan ini belum disusutkan/dilepas & ADP-nya belum diselesaikan
            await fa.periksa_batal_tagihan(bill)
        except fa.AssetError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        await _periksa_pembalik(bill)   # periode tanggal pembalik + baris jurnal pembalik (I-2)


async def _batalkan_terposting(bill: Dict[str, Any], alasan: str, actor: Dict[str, Any], *,
                               syarat: Dict[str, Any], sebelum_pembalik=None, lanjut: bool = False) -> Dict[str, Any]:
    """EFEK batal tagihan terposting (PERIKSA sudah lolos): KLAIM saga `vendor_bill_cancel` (`syarat`) → pemegang
    kontrabon dibaca ulang (M-5) → aset dari tagihan diklaim (`cancelling`) → `sebelum_pembalik(token)` (mis. batal
    pembayaran dari mutasi di bawah klaim yang SAMA) → jurnal pembalik tahan-gagal → selesai → aset batal dan baris mutasi
    asalnya bebas → kunci dilepas. `lanjut` = diteruskan sesudah prosesnya mati (`lanjutkan_batal`)."""
    from pymongo import ReturnDocument
    from services import atomic_claim as _saga
    from services import contra_bon_service as cbs
    from services import fixed_asset_service as fa
    from services import gl_service as gl
    from services import niat
    klaim = await _saga.claim("vendor_bills", bill["id"], "vendor_bill_cancel", precondition=syarat,
                              actor=actor.get("name", ""),
                              niat={"jenis": "biaya", "alasan": alasan, "pelaku": niat.pelaku(actor)})
    token = ((klaim or {}).get("saga_lock") or {}).get("token", "")
    # Perbaikan G4 (M-5) — pemegang kontrabon diperiksa SESUDAH klaim: kontrabon yang lahir di sela pemeriksaan dan
    # klaim terlihat di sini; kontrabon yang lahir sesudah klaim melihat kunci `vendor_bill_cancel` dan mundur
    # (`contra_bon_service.create` / `_mundur_bila_bentrok`). Paling banyak satu yang bertahan.
    if holder := await cbs.active_holder_of(bill["id"]):
        await _saga.release("vendor_bills", bill["id"], token)
        raise _dipegang(holder)
    if not await fa.tahan_aset_tagihan(bill, lanjut=lanjut):   # G6-C — aset disusutkan di sela pemeriksaan dan klaim
        await _saga.release("vendor_bills", bill["id"], token)
        raise HTTPException(status_code=409, detail=("Aset dari tagihan ini baru saja disusutkan atau diproses — "
                                                     "tagihannya tidak bisa dibatalkan. Muat ulang."))
    if sebelum_pembalik is not None:
        try:
            await sebelum_pembalik(token)
        except BaseException:
            await fa.lepas_tahan_aset_tagihan(bill)
            await _saga.release("vendor_bills", bill["id"], token)
            raise
    kini = await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0}) or bill
    try:
        await gl.post_durable(
            "vendor_bills", bill["id"],
            lambda: gl.reverse_vendor_bill(kini, reason=alasan, actor_name=actor.get("name", "")),
            source_type="vendor_bill_reversal", source_id=bill["id"], field="void_gl_status", raise_on_fail=True)
    except Exception as exc:  # noqa: BLE001 — `void_gl_status=failed` sudah tertulis; kunci dilepas, batal bisa diulang
        await fa.lepas_tahan_aset_tagihan(bill)
        await _saga.release("vendor_bills", bill["id"], token)
        sudah = " Pembayaran dari mutasinya sudah dibatalkan;" if sebelum_pembalik is not None else ""
        raise HTTPException(status_code=409, detail=(
            f"Jurnal pembalik tagihan {bill.get('bill_number') or ''} gagal diterbitkan: {str(exc)[:200]}.{sudah} Tagihan "
            "tetap terposting; perbaiki penyebabnya lalu batalkan lagi.")) from exc
    akhir = {"status": "cancelled", "cancelled_by": actor.get("name", ""), "cancel_reason": alasan,
             "cancelled_at": now_iso(), "updated_at": now_iso()}
    if (await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0, "gl_status": 1}) or {}).get("gl_status") \
            == "failed":
        akhir = {**akhir, "gl_status": "not_required", "gl_error": ""}   # M6-4 — jurnal asal tak pernah terbit
    baru = await db.vendor_bills.find_one_and_update(
        {"id": bill["id"]}, {"$set": akhir, "$push": {"timeline": timeline_entry(
            "cancelled", "Tagihan biaya dibatalkan", actor.get("name", ""), alasan)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await _turunan_batal(bill, actor)
    await _saga.release("vendor_bills", bill["id"], token)
    baru.pop(_saga.LOCK, None)
    return baru


async def _turunan_batal(bill: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import fixed_asset_service as fa
    await fa.batalkan_dari_tagihan(bill, actor)   # G6-C (AT-2) — aset batal, kontribusi ADP dicabut
    if (bill.get("dari_mutasi") or {}).get("line_id"):   # G6-C (RB-2) — baris mutasi asalnya bebas lagi
        from services import bank_line_booking_service as cdm
        await cdm.lepas_tanda_dokumen("vendor_bill", bill["id"])


async def lanjutkan_batal(bill: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Any:
    """G7-T3 — batal tagihan biaya yang prosesnya mati (`routers.vendor_bills.lanjutkan_batal`). Pemeriksaannya sudah lolos
    sebelum kuncinya dipasang; yang sudah tertulis (pembayaran batal, pembalik, aset tertahan) tidak diulang."""
    if bill.get("status") == "cancelled":
        return await _turunan_batal(bill, actor)
    return await _batalkan_terposting(bill, alasan, actor, syarat={"status": bill["status"]}, lanjut=True,
                                      sebelum_pembalik=await _batal_bayar_baris(bill, alasan, actor))


async def _batal_bayar_baris(bill: Dict[str, Any], alasan: str, actor: Dict[str, Any],
                             rencana: Optional[Dict[str, Any]] = None):
    """Langkah `sebelum_pembalik`: pembayaran dari baris mutasi asal dibatalkan di bawah klaim tagihannya. None = tidak ada."""
    from services import bill_payment_void_service as bpv
    line_id = (bill.get("dari_mutasi") or {}).get("line_id") or ""
    if not rencana:
        pay = _bayar_dari_baris(bill) if line_id else None
        if not pay:
            return None
        rencana = await bpv.periksa(bill, pay["id"], alasan, tautan_baris=line_id)

    async def langkah(token: str) -> None:
        await bpv.jalankan(bill, rencana, alasan, actor, token=token, tautan_baris=line_id,
                           label="Pembayaran dari mutasi dibatalkan")
    return langkah


async def batalkan(bill: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batal: draf / menunggu (tanpa jurnal) atau terposting yang BELUM dibayar dan tidak dipegang kontrabon (jurnal
    pembalik `reverse_vendor_bill`, P7; periode tanggal pembalik diperiksa dulu). Alasan wajib.

    G4-C R1 (I6-1) — terposting: PERIKSA baris pembalik dulu (`_periksa_pembalik`), lalu klaim saga, lalu pembalik lewat
    pintu tahan-gagal `post_durable(field="void_gl_status", raise_on_fail=True)`. Pembalik gagal → `void_gl_status=failed`,
    kunci dilepas, tagihan tetap terposting, 409 (batal bisa diulang). M6-4 — tagihan yang jurnal asalnya gagal (tanpa
    jurnal) → `gl_status`/`void_gl_status = not_required` (keluar dari Posting Gagal: tagihan batal tidak dibukukan).
    G6-C putaran perbaikan 1 — semua penolakan = `periksa_batal` (dipakai juga batal dari mutasi)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    await periksa_batal(bill, alasan)
    alasan = (alasan or "").strip()
    status = bill.get("status")
    if status != "posted":
        akhir = {"status": "cancelled", "cancelled_by": actor.get("name", ""), "cancel_reason": alasan,
                 "cancelled_at": now_iso(), "updated_at": now_iso()}
        baru = await db.vendor_bills.find_one_and_update(
            {"id": bill["id"], "status": status},
            {"$set": akhir, "$push": {"timeline": timeline_entry("cancelled", "Tagihan biaya dibatalkan",
                                                                 actor.get("name", ""), alasan)}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not baru:
            raise HTTPException(status_code=409, detail="Tagihan baru saja berubah. Muat ulang.")
    else:
        baru = await _batalkan_terposting(bill, alasan, actor,
                                          syarat={"status": "posted", "amount_paid": {"$not": {"$gt": 0.01}}})
    await audit(actor.get("name", ""), "expense_bill_cancelled", "vendor_bill", bill["id"],
                {"bill_number": bill.get("bill_number"), "from": status}, reason=alasan)
    if status != "posted" and (bill.get("dari_mutasi") or {}).get("line_id"):   # G6-C (RB-2) — baris mutasi asalnya bebas lagi
        from services import bank_line_booking_service as cdm
        await cdm.lepas_tanda_dokumen("vendor_bill", bill["id"])
    return safe_doc(baru)


def _bayar_dari_baris(bill: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services import bank_line_booking_service as cdm
    dm = bill.get("dari_mutasi") or {}
    return cdm.pembayaran_dari_baris(bill, {"id": dm.get("line_id") or "", "catat_generasi": dm.get("generasi") or 0})


async def periksa_batal_dari_mutasi(bill: Dict[str, Any], alasan: str) -> Optional[Dict[str, Any]]:
    """PERIKSA tanpa tulisan "Batalkan pencatatan" tagihan dari mutasi — dipanggil `bank_line_booking_service.
    batal_catat` SEBELUM tautan baris dilepas (dan lagi di `batal_dari_mutasi`): semua penolakan batal tagihan
    (`periksa_batal`) + semua penolakan batal pembayaran dari baris itu (`bill_payment_void_service.periksa`, kas yang
    tertaut ke baris asalnya sendiri tidak menahan). → rencana batal bayar, atau None bila belum ada pembayaran."""
    from services import bill_payment_void_service as bpv
    pay = _bayar_dari_baris(bill)
    await periksa_batal(bill, alasan, bayar_dari_mutasi=_r((pay or {}).get("amount")))
    if not pay:
        return None
    return await bpv.periksa(bill, pay["id"], alasan, tautan_baris=(bill.get("dari_mutasi") or {}).get("line_id") or "")


async def batal_dari_mutasi(bill: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """G6-C (RB-2) — "Batalkan pencatatan" tagihan biaya dari mutasi (dipanggil `bank_line_booking_service.batal_catat`
    SESUDAH tautan baris dilepas). G6-C putaran perbaikan 1 (ruling pemimpin): PERIKSA semua penolakan batal tagihan DAN
    batal pembayaran sebelum apa pun → KLAIM saga tagihan → pembayaran dari baris dibatalkan lewat inti bersama
    `bill_payment_void_service` (di bawah klaim yang sama) → jurnal pembalik tagihan → aset batal."""
    from dependencies import audit
    alasan = (alasan or "").strip()
    rencana = await periksa_batal_dari_mutasi(bill, alasan)
    if rencana is None:
        return await batalkan(bill, alasan, actor)
    pay = rencana["pay"]
    baru = await _batalkan_terposting(
        bill, alasan, actor, sebelum_pembalik=await _batal_bayar_baris(bill, alasan, actor, rencana),
        syarat={"status": {"$in": ["posted", "partial", "paid"]},
                "payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}})
    await audit(actor.get("name", ""), "expense_bill_cancelled", "vendor_bill", bill["id"],
                {"bill_number": bill.get("bill_number"), "from": bill.get("status"), "dari_mutasi": True}, reason=alasan)
    return safe_doc(baru)


_KOLOM_PEMASOK = ("id", "code", "name", "default_expense_account_code", "payment_term_code")


async def _tarif_efektif(entity_id: str) -> float:
    """Tarif PPN efektif hari ini atas harga (rumus `ppn_breakdown`): layar menghitung saran & batas PPN yang sama."""
    from services import tax_config_service as tcs
    from services.config_service import ppn_breakdown
    a = tcs.potret(await tcs.tax_settings(entity_id))
    if float(a.get("ppn_rate") or 0) <= 0 or not a.get("is_pkp", True):
        return 0.0
    return float(ppn_breakdown(100.0, float(a["ppn_rate"]), "excluded", True, bool(a.get("dpp_nilai_lain")),
                               aturan=a)["effective_rate"])


async def meta(entity_id: str) -> Dict[str, Any]:
    """Isian form: sakelar & lampiran PT, akun beban PT (kode & nama), tarif PPN hari ini (layar menghitung saran).
    G4-C T10 — `pemasok`: pilihan pemasok non-produk AKTIF (id, kode, nama, akun beban bawaan, termin) supaya pembuat
    tagihan biaya tidak butuh izin master `vendor_biaya.view`."""
    from services import vendor_kind as vk
    from services.config_resolver import value_of
    from services.expense_vendor_service import pilihan_akun_beban
    from services.tax_config_service import tax_settings
    pt = entity_id if entity_id and entity_id != "all" else ""
    from services import dual_control as dc
    return {"entity_id": pt, "aktif": await aktif(pt) if pt else False,
            "wajib_lampiran": bool(await value_of(K_LAMPIRAN, {"entity_id": pt})),
            "kontrol": await dc.nilai_aksi(AKSI_KONTROL, pt),   # "Di atas Rp … perlu disetujui orang lain"
            "akun_beban": await pilihan_akun_beban(pt or None),
            "pemasok": [{k: v.get(k) or "" for k in _KOLOM_PEMASOK} async for v in db.suppliers.find(
                {**vk.Q_NON_PRODUK, "status": {"$ne": "inactive"}}, {"_id": 0, **{k: 1 for k in _KOLOM_PEMASOK}}
            ).sort("name", 1)],
            "ppn_rate": float((await tax_settings(pt))["ppn_rate"] or 0) if pt else 0.0,
            # R1 (T5) — tarif EFEKTIF atas harga (tarif × DPP nilai lain bila dipakai PT) = dasar batas PPN server
            "ppn_efektif": await _tarif_efektif(pt) if pt else 0.0,
            **(await _opsi_aset(pt))}


async def _opsi_aset(pt: str) -> Dict[str, Any]:
    """G6-C (AT-2) — isian baris aset form tagihan biaya: kategori aset PT, ADP yang masih dalam penyelesaian, akun ADP
    sudah dipetakan atau belum (H4), dan lokasi kerja."""
    from services import fixed_asset_service as fa
    from services import gl_mapping_service as glm
    if not pt:
        return {"kategori_aset": [], "adp": [], "adp_siap": False, "lokasi": []}
    adp = [{"id": a["id"], "number": a.get("number", ""), "name": a.get("name", "")} async for a in db.fin_fixed_assets.find(
        {"entity_id": pt, "status": fa.STATUS_ADP}, {"_id": 0, "id": 1, "number": 1, "name": 1}).sort("number", 1)]
    r = await glm.resolve(fa.KUNCI_ADP, pt)
    return {"kategori_aset": [{"name": c["nama"]} for c in await fa.categories(pt)], "adp": adp,
            "adp_siap": r["source"] in ("entity", "global") and bool(r.get("account_code")),
            "lokasi": await fa.lokasi_options()}
