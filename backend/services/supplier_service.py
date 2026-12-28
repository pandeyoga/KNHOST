"""Depth #3 — Supplier Intelligence: Price-List resolution + Scorecard.

Modul ini menambahkan kecerdasan pemasok di atas master `suppliers`:

- Price-List (koleksi `supplier_price_lists`, prefix `spl_`): harga beli per
  (supplier, product) lengkap dengan UOM, MOQ (`min_qty`), lead-time per produk,
  dan masa berlaku (`valid_from`/`valid_until`).
- `resolve_price()` — cari harga aktif & masih berlaku TERBAIK untuk auto-isi
  PO / konversi PR. Fallback ke `harga_pokok`/`price` produk bila tak ada entri.
  Unit mengikuti UOM entri price-list (default = base_unit produk) sehingga
  pembelian konsisten dengan UOM engine yang sudah ada (Sub-fase 1.13).
- `compute_scorecard()` — metrik dari data NYATA (tanpa input manual):
  `purchase_orders` (+ penerimaan via `wms_tasks`/`last_received_at`) dan
  `purchase_returns` (reject). Menghasilkan on-time rate, avg lead-time,
  fill-rate, reject/quality rate, total spend, dan rating komposit 0-5.

Fungsi murni-orchestration (async I/O ke DB), tanpa JSX/HTTP — mudah diuji.
"""
from typing import Any, Dict, List, Optional, Sequence
from datetime import datetime, timezone

from fastapi import HTTPException

from db import db
from core_utils import now_iso, safe_doc
from services.book_date import tanggal_buku

# Status PO yang TIDAK dihitung dalam scorecard (tak jadi transaksi).
NON_COUNTED_PO = {"cancelled", "rejected"}
# Status PO yang sudah/sedang menerima barang (punya data penerimaan).
RECEIVED_PO_STATUS = {"receiving", "partial", "completed", "closed_short"}
# Status retur yang dihitung sebagai reject nyata.
COUNTED_RETURN_STATUS_EXCLUDE = {"cancelled", "rejected", "draft"}


async def kode_pemasok_baru() -> str:
    """Nomor pemasok `SUP-…` berikutnya yang belum dipakai — satu pembuat untuk semua pintu (pemasok, vendor biaya, impor,
    PT grup). Deretnya atomik, tetapi disemai sekali: kode yang datang bersama data (impor, benih) bisa sudah lebih tinggi.
    Bila bertemu kode terpakai, deret dinaikkan ke nomor tertinggi lalu diambil lagi."""
    import re
    from core_utils import next_doc_number
    from services.doc_numbering_service import naikkan_deret
    for _ in range(5):
        kode = await next_doc_number("suppliers", "code", "SUP-", scheme="shared")
        if not await db.suppliers.find_one({"code": kode}, {"_id": 1}):
            return kode
        awalan = re.sub(r"\d+$", "", kode)
        angka = [re.fullmatch(re.escape(awalan) + r"(\d+)", str(c or "")) for c in await db.suppliers.distinct("code")]
        await naikkan_deret("suppliers", "code", "SUP-", max((int(m.group(1)) for m in angka if m), default=0), scheme="shared")
    raise ValueError("Nomor pemasok belum bisa dibuat. Coba simpan sekali lagi.")


# ─── PB-01 — termin & PPN kontrak → turun ke PO ─────────────────────────────
def ppn_mode_of(price_includes_ppn: Any) -> Optional[str]:
    """True → 'included' (harga sudah termasuk PPN), False → 'excluded', None → ikut config."""
    if price_includes_ppn is None:
        return None
    return "included" if bool(price_includes_ppn) else "excluded"


#: Status pajak pemasok di datanya. Kosong = belum diisi.
STATUS_PKP = ("", "pkp", "non_pkp")


async def pajak_pemasok(supplier_id: str, entity_id: str = "", *, pemasok: Optional[Dict[str, Any]] = None, kecuali_po: str = "") -> Dict[str, Any]:
    """PP-07 — PPN PO ke pemasok ini selama orangnya tidak memilih sendiri: {tax_mode: "non_ppn" | "", note, tercatat}. Tercatat bukan PKP =
    tanpa PPN. Statusnya belum diisi = ikut PO sah terakhir ke pemasok itu bila PO-nya tanpa PPN, selain itu pengaturan PT seperti biasa, dan
    `note` menyebutnya. `tercatat` = dari data pemasoknya, bukan dari PO terakhir."""
    out = {"tax_mode": "", "note": "", "tercatat": False}
    if not supplier_id:
        return out
    if pemasok is None or "status_pkp" not in pemasok:
        pemasok = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "status_pkp": 1}) or {}
    status = pemasok.get("status_pkp") or ""
    if status == "non_pkp":
        return {"tax_mode": "non_ppn", "note": "Pemasok ini tercatat bukan PKP, jadi PO-nya tanpa PPN.", "tercatat": True}
    if status == "pkp":
        return out
    from services.hpp_perkiraan import SARING_PO, URUT_PO
    akhir = await db.purchase_orders.find_one({**SARING_PO, "supplier_id": supplier_id, **({"entity_id": entity_id} if entity_id else {}), **({"id": {"$ne": kecuali_po}} if kecuali_po else {})},
                                              {"_id": 0, "po_number": 1, "tax_mode": 1}, sort=URUT_PO) or {}
    if str(akhir.get("tax_mode") or "").lower() == "non_ppn":
        return {**out, "tax_mode": "non_ppn", "note": f"Tanpa PPN, sama dengan {akhir.get('po_number')}. Status PKP pemasok ini belum diisi di datanya."}
    return {**out, "note": "Status PKP pemasok ini belum diisi di datanya, jadi PPN-nya mengikuti pengaturan."}


async def resolve_payment_term(code: str, entity_id: str = "") -> Dict[str, Any]:
    """Snapshot termin dari master `payment_terms` (lapisan efektif badan usaha)."""
    code = (code or "").strip().upper()
    if not code:
        return {}
    from services import entity_master_service as ems
    rows = await ems.effective_rows("payment-terms", entity_id or "")
    row = next((r for r in rows if str(r.get("code") or "").upper() == code), None)
    if not row:
        row = await db.payment_terms.find_one({"code": code}, {"_id": 0})
    if not row:
        return {}
    return {"code": row.get("code", code), "name": row.get("name", ""), "type": row.get("type", "credit"),
            "net_days": int(row.get("net_days") or 0), "dp_percent": float(row.get("dp_percent") or 0),
            "installment_count": int(row.get("installment_count") or 0)}


async def tolak_termin_nonaktif(code: str, entity_id: str = "") -> None:
    """G2-D — termin nonaktif tidak bisa DIPILIH untuk PO atau kontrak baru. Yang terbawa dari kontrak atau data pemasok
    tidak lewat sini: dokumen lanjutannya memakai termin yang sudah disepakati."""
    code = (code or "").strip().upper()
    if not code:
        return
    from services import entity_master_service as ems
    if await ems.resolve_row("payment-terms", code, entity_id or ""):
        return
    lama = await ems.resolve_row("payment-terms", code, entity_id or "", include_inactive=True)
    if lama:
        raise HTTPException(status_code=400, detail=f"Termin “{lama.get('name') or code}” sudah tidak dipakai. Pilih termin lain.")


def payment_due_date(term: Dict[str, Any], anchor_date: str = "") -> str:
    """Jatuh tempo bayar (YYYY-MM-DD) = tanggal acuan (ETA kirim / hari ini) + net_days."""
    from datetime import timedelta
    if not term:
        return ""
    # Acuan = tanggal buku WIB (tanggal ETA isian apa adanya; kosong = hari ini WIB). Dulu hari ini = tanggal UTC: PO
    # tanpa ETA yang dibuat pukul 00.00–07.00 WIB jatuh tempo bayarnya sehari lebih awal.
    from datetime import date as _date
    try:
        base = _date.fromisoformat(tanggal_buku(anchor_date or None))
    except ValueError:
        base = _date.fromisoformat(tanggal_buku())
    return (base + timedelta(days=int(term.get("net_days") or 0))).isoformat()



def _tanggal(value: Any) -> str:
    """Tanggal buku WIB sebuah isian tanggal atau stempel; kosong/rusak → ''."""
    try:
        return tanggal_buku(value) if value else ""
    except ValueError:
        return ""


def _parse_dt(value: Any) -> Optional[datetime]:
    """Parse ISO string → datetime tz-aware (UTC). None bila gagal/kosong."""
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except (ValueError, TypeError):
        return None


def periksa_mata_uang(mata_uang: Any) -> str:
    """PP-07 — harga beli hanya rupiah: PO, tagihan, dan pembayaran belum mengenal mata uang asing maupun kurs. ValueError bila lain."""
    kode = str(mata_uang or "IDR").strip().upper() or "IDR"
    if kode != "IDR":
        raise ValueError(f"Harga beli hanya bisa dicatat dalam rupiah. Hitung dulu harga {kode}-nya ke rupiah, lalu tulis kursnya di catatan.")
    return kode


# ─── Price-List resolution ───────────────────────────────────────────────────

async def resolve_price(supplier_id: str, product_id: str, qty: float = 0.0, *,
                        muat: Optional[Dict[str, Any]] = None, qty_unit: str = "") -> Dict[str, Any]:
    """Resolusi DAFTAR HARGA pemasok untuk (supplier, product, qty). PP-07: ini satu dari beberapa sumber harga beli; yang
    memutuskan harga sebuah pembelian hanya `harga_beli.cari`.

    Aturan pilih: entri `active`, masih dalam masa berlaku, `min_qty <= qty`
    (MOQ tercapai; qty=0 mengabaikan filter MOQ). Bila beberapa cocok →
    pilih tier `min_qty` terbesar yang <= qty, lalu harga termurah.

    Fallback: bila tak ada entri → harga pokok produk (source=product_fallback, `found` tetap False). Harga jual tidak pernah dipakai,
    dan entri bermata uang asing dilewati karena PO hanya mengenal rupiah (PP-07). `qty_unit` = satuan `qty`; tiap entri dibandingkan
    di satuannya sendiri.

    `muat` (G5-D) — data yang sudah dibaca pemanggil massal: `{"produk": …, "entri": […], "pemasok": …}`.
    """
    product = muat["produk"] if muat else await db.products.find_one({"id": product_id}, {"_id": 0})
    base_unit = (product or {}).get("base_unit", "meter")
    result: Dict[str, Any] = {
        "found": False, "supplier_id": supplier_id, "product_id": product_id,
        "price": 0.0, "unit": base_unit, "lead_time_days": 0,
        "min_qty": 0.0, "valid_until": "", "currency": "IDR",
        "entry_id": "", "source": "none",
    }

    if supplier_id and product_id:
        hari = tanggal_buku()   # G2-D — masa berlaku = hari WIB, hari pertama dan terakhirnya ikut
        entries = muat["entri"] if muat else await db.supplier_price_lists.find(
            {"supplier_id": supplier_id, "product_id": product_id, "status": "active"},
            {"_id": 0}).to_list(100)
        valid: List[Dict[str, Any]] = []
        date_ok: List[Dict[str, Any]] = []
        from services.harga_beli import _jumlah_di
        for e in entries:
            if (e.get("currency") or "IDR") != "IDR":
                continue
            vf, vu = _tanggal(e.get("valid_from")), _tanggal(e.get("valid_until"))
            if vf and hari < vf:              # belum berlaku
                continue
            if vu and hari > vu:              # kadaluarsa
                continue
            date_ok.append(e)
            mq = float(e.get("min_qty", 0) or 0)
            jumlah = await _jumlah_di(product or {}, float(qty or 0), qty_unit, e.get("unit") or base_unit) if mq > 0 and qty_unit else float(qty or 0)
            if mq > jumlah:           # MOQ belum tercapai (qty=0 → hanya tier MOQ 0)
                continue
            valid.append(e)
        # Bila qty di bawah semua MOQ tier → pakai tier MOQ TERKECIL sbg harga acuan.
        if not valid and date_ok:
            date_ok.sort(key=lambda x: float(x.get("min_qty", 0) or 0))
            valid = [date_ok[0]]
        if valid:
            # Tier MOQ terbesar yang memenuhi qty (diskon terbaik), lalu harga termurah.
            valid.sort(key=lambda x: (-float(x.get("min_qty", 0) or 0),
                                      float(x.get("price", 0) or 0)))
            best = valid[0]
            lead = int(best.get("lead_time_days", 0) or 0)
            if lead <= 0:
                sup = muat["pemasok"] if muat else await db.suppliers.find_one(
                    {"id": supplier_id}, {"_id": 0, "lead_time_days": 1})
                lead = int((sup or {}).get("lead_time_days", 0) or 0)
            result.update({
                "found": True,
                "price": float(best.get("price", 0) or 0),
                "unit": best.get("unit") or base_unit,
                "lead_time_days": lead,
                "min_qty": float(best.get("min_qty", 0) or 0),
                "valid_until": best.get("valid_until", "") or "",
                "currency": best.get("currency", "IDR") or "IDR",
                "entry_id": best.get("id", ""), "price_includes_ppn": best.get("price_includes_ppn"),
                "entered_at": max(str(best.get("updated_at") or best.get("created_at") or ""), str(best.get("valid_from") or "")),
                "source": "price_list",
            })
            return result

    # Fallback ke produk (+ lead-time default supplier bila ada).
    if product:
        fallback_price = float(product.get("harga_pokok", 0) or 0)
        lead = 0
        if supplier_id:
            sup = muat["pemasok"] if muat else await db.suppliers.find_one(
                {"id": supplier_id}, {"_id": 0, "lead_time_days": 1})
            lead = int((sup or {}).get("lead_time_days", 0) or 0)
        result.update({
            "price": round(fallback_price, 2), "unit": base_unit,
            "lead_time_days": lead, "source": "product_fallback",
        })
    return result


# ─── Scorecard (computed from real PO + receiving + returns) ─────────────────

async def _po_receipt_date(po: Dict[str, Any]) -> Optional[datetime]:
    """Tanggal penerimaan aktual sebuah PO.

    Prioritas: `last_received_at` → task inbound terbaru yang sudah diterima
    (`completed`/`qc_pending`/`put_away`) → `updated_at` PO.
    """
    rd = _parse_dt(po.get("last_received_at"))
    if rd:
        return rd
    task = await db.wms_tasks.find_one(
        {"po_id": po.get("id"), "flow_type": "inbound",
         "status": {"$in": ["completed", "qc_pending", "put_away"]}},
        {"_id": 0, "updated_at": 1}, sort=[("updated_at", -1)])
    if task and task.get("updated_at"):
        return _parse_dt(task["updated_at"])
    return _parse_dt(po.get("updated_at"))


async def compute_scorecard(supplier_id: str) -> Optional[Dict[str, Any]]:
    """Hitung scorecard supplier dari data transaksi nyata. G4-C R1 (U7, rancangan §5.13) — pemasok non-produk tidak
    punya PO/penerimaan: tidak dinilai (None)."""
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not sup:
        return None
    from services import vendor_kind as _vk
    if _vk.non_produk(sup):
        return None

    pos = await db.purchase_orders.find(
        {"supplier_id": supplier_id, "status": {"$nin": list(NON_COUNTED_PO)}},
        {"_id": 0}).sort("created_at", -1).to_list(1000)

    total_spend = 0.0
    ordered_qty = 0.0
    received_qty = 0.0
    on_time = 0
    delivered_pos = 0          # PO dengan tanggal terima + expected (basis on-time)
    lead_times: List[int] = []
    rows: List[Dict[str, Any]] = []

    for po in pos:
        total_spend += float(po.get("total_amount", 0) or 0)
        po_ordered = sum(float(it.get("quantity", 0) or 0) for it in po.get("items", []))
        po_received = sum(float(it.get("received_qty", 0) or 0) for it in po.get("items", []))
        is_received_stage = po.get("status") in RECEIVED_PO_STATUS
        # Fill metrics hanya dari PO yang SUDAH masuk tahap penerimaan (adil:
        # PO pending/waiting belum berkesempatan diterima → tidak menurunkan fill-rate).
        if is_received_stage:
            ordered_qty += po_ordered
            received_qty += po_received

        row = {
            "po_id": po.get("id"), "po_number": po.get("po_number"),
            "status": po.get("status"),
            "total_amount": round(float(po.get("total_amount", 0) or 0), 2),
            "ordered_qty": round(po_ordered, 2), "received_qty": round(po_received, 2),
            "expected_delivery_date": po.get("expected_delivery_date", "") or "",
            "on_time": None, "lead_time_days": None,
        }
        if is_received_stage and po_received > 0:
            rdate = await _po_receipt_date(po)
            cdate = _parse_dt(po.get("created_at"))
            edate = _tanggal(po.get("expected_delivery_date"))
            if rdate and cdate:
                lt = (rdate - cdate).days
                if lt >= 0:
                    lead_times.append(lt)
                    row["lead_time_days"] = lt
            if rdate and edate:
                delivered_pos += 1
                is_on_time = _tanggal(rdate) <= edate   # G2-D — hari WIB
                row["on_time"] = is_on_time
                if is_on_time:
                    on_time += 1
        rows.append(row)

    # Reject nyata dari retur beli (Nota Debit).
    rets = await db.purchase_returns.find(
        {"supplier_id": supplier_id,
         "status": {"$nin": list(COUNTED_RETURN_STATUS_EXCLUDE)}},
        {"_id": 0}).to_list(1000)
    rejected_qty = 0.0
    for r in rets:
        rejected_qty += sum(float(it.get("quantity", 0) or 0) for it in r.get("items", []))

    on_time_rate = round(on_time / delivered_pos, 4) if delivered_pos else None
    avg_lead = round(sum(lead_times) / len(lead_times), 1) if lead_times else None
    fill_rate = round(min(received_qty / ordered_qty, 1.0), 4) if ordered_qty else None
    reject_rate = round(rejected_qty / received_qty, 4) if received_qty else None
    quality_rate = round(max(1 - reject_rate, 0.0), 4) if reject_rate is not None else None

    # Rating komposit (0-5) — hanya dari metrik yang tersedia (bobot dinormalisasi).
    comps: List[float] = []
    weights: List[float] = []
    if on_time_rate is not None:
        comps.append(on_time_rate); weights.append(0.40)
    if quality_rate is not None:
        comps.append(quality_rate); weights.append(0.35)
    if fill_rate is not None:
        comps.append(fill_rate); weights.append(0.25)
    rating = None
    if comps:
        rating = round(sum(c * w for c, w in zip(comps, weights)) / sum(weights) * 5, 1)

    return {
        "supplier_id": supplier_id,
        "supplier_name": sup.get("name", ""),
        "supplier_code": sup.get("code", ""),
        "lead_time_days_default": int(sup.get("lead_time_days", 0) or 0),
        "has_data": len(pos) > 0,
        "metrics": {
            "total_pos": len(pos),
            "delivered_pos": delivered_pos,
            "total_spend": round(total_spend, 2),
            "ordered_qty": round(ordered_qty, 2),
            "received_qty": round(received_qty, 2),
            "rejected_qty": round(rejected_qty, 2),
            "return_count": len(rets),
            "on_time_rate": on_time_rate,
            "avg_lead_time_days": avg_lead,
            "fill_rate": fill_rate,
            "reject_rate": reject_rate,
            "quality_rate": quality_rate,
            "rating": rating,
        },
        "purchase_orders": rows,
        "generated_at": now_iso(),
    }


# ─── Supplier 360 (profil + PO + Tagihan + Retur + Scorecard) ────────────────

# Status PO TERTUTUP (tidak lagi terbuka / menimbulkan komitmen) — PO biasa (`TERMINAL_PO_STATUSES` router PO) + Blanket PO
# yang ditutup (`closed`, `blanket_po_service.close_blanket`). G4-C R2 — `PO_SELESAI` publik: penahan ubah jenis pemasok.
_PO_CLOSED = {"completed", "closed", "closed_short", "cancelled", "rejected"}
PO_SELESAI = frozenset(_PO_CLOSED)


async def supplier_360(supplier_id: str, ledgers: Optional[Sequence[str]] = None) -> Optional[Dict[str, Any]]:
    """Agregasi 'Supplier 360': profil + PO + tagihan + retur + scorecard +
    ringkasan keuangan (AP/hutang), daftar dokumen, daftar harga & riwayat harga.

    G4-C susulan gabung (M25) — `ledgers` = jenis hutang yang terlihat pelaku (`vendor_kind.jenis_terlihat`): tagihan,
    ringkasan keuangan hutang, dan dokumen tagihan hanya jenis itu. `None` = semua jenis (pemanggil sistem)."""
    from services.vendor_bill_service import bill_financials  # hindari import melingkar
    from services import vendor_kind as _vk

    sup = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}))
    if not sup:
        return None
    pos = await db.purchase_orders.find(
        {"supplier_id": supplier_id}, {"_id": 0}).sort("created_at", -1).to_list(200)
    bill_q: Dict[str, Any] = {"supplier_id": supplier_id}
    bills = await db.vendor_bills.find(
        bill_q if ledgers is None else _vk.saring_tagihan(bill_q, tuple(ledgers)),
        {"_id": 0}).sort("created_at", -1).to_list(200)
    rets = await db.purchase_returns.find(
        {"supplier_id": supplier_id}, {"_id": 0}).sort("created_at", -1).to_list(200)
    price_list = await db.supplier_price_lists.find(
        {"supplier_id": supplier_id}, {"_id": 0}).sort("created_at", -1).to_list(500)
    scorecard = await compute_scorecard(supplier_id)

    from services.book_date import hari_ini, umur_hari
    cur_year = str(hari_ini().year)   # tahun berjalan di WIB

    # ── Ringkasan keuangan (AP / hutang) dari vendor bills ──
    ap_outstanding = 0.0
    overdue_amount = 0.0
    overdue_days = 0
    paid_total = 0.0
    for b in bills:
        fin = bill_financials(b)
        out = float(fin.get("outstanding", 0) or 0)
        b["outstanding"] = out
        b["pay_status"] = fin.get("pay_status")
        b["grand_total"] = fin.get("grand_total", b.get("grand_total", 0))
        paid_total += float(b.get("amount_paid", 0) or 0)
        status = (b.get("status") or "").lower()
        if status in {"posted", "paid"} and out > 0.01:
            ap_outstanding += out
            lewat = umur_hari(b.get("due_date"))   # G2-D — hari WIB sesudah jatuh tempo; hari jatuh temponya belum lewat
            if lewat > 0:
                overdue_amount += out
                overdue_days = max(overdue_days, lewat)

    po_total_value = round(sum(float(p.get("total_amount", 0) or 0) for p in pos), 2)
    open_po_value = round(sum(
        float(p.get("total_amount", 0) or 0) for p in pos
        if (p.get("status") or "").lower() not in _PO_CLOSED), 2)
    purchase_ytd = round(sum(
        float(p.get("total_amount", 0) or 0) for p in pos
        if _tanggal(p.get("created_at")).startswith(cur_year)), 2)

    sc_metrics = (scorecard or {}).get("metrics", {}) if scorecard else {}
    sup["finance"] = {
        "ap_outstanding": round(ap_outstanding, 2),
        "overdue_amount": round(overdue_amount, 2),
        "overdue_days": overdue_days,
        "open_po_value": open_po_value,
        "po_total_value": po_total_value,
        "purchase_ytd": purchase_ytd,
        "paid_total": round(paid_total, 2),
        "bill_total": round(sum(float(b.get("grand_total", 0) or 0) for b in bills), 2),
        "payment_term_code": sup.get("payment_term_code") or "",
        "lead_time_days": sup.get("lead_time_days") or 0,
        "avg_lead_time_days": sc_metrics.get("avg_lead_time_days"),
        "open_po_count": sum(1 for p in pos if (p.get("status") or "").lower() not in _PO_CLOSED),
        "rating": sc_metrics.get("rating"),
    }

    # ── Daftar harga (pricelist) + riwayat harga per produk (dari item PO) ──
    price_history: Dict[str, Dict[str, Any]] = {}
    from services.po_persetujuan import MENUNGGU
    for p in pos:
        # PP-07 — hanya PO yang sah, sama dengan "harga terakhir" di form PO: yang batal, ditolak, atau belum disetujui bukan harga beli.
        sah = p if (p.get("status") or "").lower() not in ("cancelled", "rejected", "draft", MENUNGGU) else (p.get("isi_berlaku") or {}) if p.get("status") == MENUNGGU else {}
        for it in (sah.get("items") or []):
            pid = it.get("product_id")
            if not pid:
                continue
            price = float(it.get("price", 0) or 0)
            if price <= 0:
                continue
            bucket = price_history.setdefault(pid, {
                "product_id": pid,
                "product_name": it.get("product_name") or it.get("sku") or pid,
                "sku": it.get("sku"),
                "unit": it.get("unit"),
                "entries": [],
            })
            bucket["entries"].append({
                "po_number": p.get("po_number") or p.get("id"),
                "po_id": p.get("id"),
                "date": p.get("created_at"),
                "price": round(price, 2),
                "qty": float(it.get("quantity", 0) or 0),
                "unit": it.get("unit"),
            })
    # ringkas: harga terakhir + jumlah titik histori
    price_history_list = []
    for pid, bucket in price_history.items():
        entries = sorted(bucket["entries"], key=lambda e: str(e.get("date") or ""), reverse=True)
        prices = [e["price"] for e in entries]
        price_history_list.append({
            **bucket,
            "entries": entries,
            "last_price": entries[0]["price"] if entries else None,
            "last_price_unit": entries[0]["unit"] if entries else None,
            "min_price": min(prices) if prices else None,
            "max_price": max(prices) if prices else None,
            "points": len(entries),
        })
    price_history_list.sort(key=lambda x: (x.get("product_name") or "").lower())

    # ── Daftar dokumen gabungan (untuk tab Dokumen) ──
    documents: List[Dict[str, Any]] = []
    for p in pos:
        documents.append({
            "doc_type": "purchase_order", "label": "Pesanan Pembelian",
            "source_id": p.get("id"), "number": p.get("po_number") or p.get("id"),
            "date": p.get("created_at"), "status": p.get("status"),
            "amount": float(p.get("total_amount", 0) or 0), "entity_id": p.get("entity_id"),
        })
    for b in bills:
        documents.append({
            "doc_type": "vendor_bill", "label": "Vendor Bill",
            "source_id": b.get("id"), "number": b.get("bill_number") or b.get("id"),
            "date": b.get("created_at"), "status": b.get("status"),
            "amount": float(b.get("grand_total", 0) or 0), "entity_id": b.get("entity_id"),
        })
    from services.retur_tanpa_harga import untuk_layar
    rets = await untuk_layar(rets)   # PP-07 — yang menunggu harga tampil kosong, bukan Rp 0
    for r in rets:
        documents.append({
            "doc_type": "purchase_return", "label": "Retur Beli",
            "source_id": r.get("id"), "number": r.get("debit_note_number") or r.get("number") or r.get("id"),
            "date": r.get("created_at"), "status": r.get("status"),
            "amount": None if r.get("harga_belum_diisi") else float(r.get("total_amount", 0) or 0), "entity_id": r.get("entity_id"),
            **({"harga_belum_diisi": True} if r.get("harga_belum_diisi") else {}),
        })
    documents.sort(key=lambda d: str(d.get("date") or ""), reverse=True)

    sup["purchase_orders"] = pos
    sup["po_count"] = len(pos)
    sup["po_total_value"] = po_total_value
    sup["vendor_bills"] = bills
    sup["bill_count"] = len(bills)
    sup["bill_total"] = sup["finance"]["bill_total"]
    sup["returns"] = rets
    sup["return_count"] = len(rets)
    sup["price_list"] = price_list
    sup["price_list_count"] = len(price_list)
    sup["price_history"] = price_history_list
    sup["documents"] = documents
    sup["scorecard"] = scorecard
    return sup


# ─── Price-deviation guard (Depth #3 — approval bila harga PO > price-list) ────

async def assess_price_deviation(supplier_id: str, items: List[Dict[str, Any]],
                                 threshold_pct: float = 10.0, *, entity_id: str = "", termasuk_ppn: Optional[bool] = None) -> Dict[str, Any]:
    """Bandingkan harga item PO terhadap harga price-list supplier (acuan).

    `items` = list {product_id, sku?, product_name?, price, quantity}.
    Hanya entri price-list (source=price_list) yang dianggap acuan; bila produk
    tak punya price-list supplier, item dilewati (tak bisa dinilai menyimpang).
    Flag bila ada item dengan kenaikan harga > `threshold_pct`%.
    PP-07 — yang dibandingkan nilainya: sesudah diskon barang, di satuan dan dasar PPN yang sama (`termasuk_ppn` = dasar harga di `items`).
    """
    from services import harga_beli
    at = await harga_beli.aturan(entity_id)
    dasar = at["termasuk_ppn"] if termasuk_ppn is None else termasuk_ppn
    flagged_items: List[Dict[str, Any]] = []
    max_pct = 0.0
    for it in items:
        price = round(float(it.get("price", 0) or 0) * (1 - float(it.get("discount_percent") or 0) / 100), 2)
        qty = float(it.get("quantity", 0) or 0)
        if price <= 0:
            continue
        resolved = await resolve_price(supplier_id, it.get("product_id", ""), qty, qty_unit=it.get("unit") or "")
        if resolved.get("source") != "price_list":
            continue  # tak ada acuan price-list → tak dinilai
        # PP-07 — dibandingkan di satuan yang sama (dulu Rp54.864/yard dibandingkan mentah dengan Rp60.000/meter).
        from services.uom_rules_service import UomRuleError
        satuan = it.get("unit") or resolved.get("unit") or ""
        try:
            ref = await harga_beli.ke_satuan(await db.products.find_one({"id": it.get("product_id", "")}, {"_id": 0}) or {},
                                             float(resolved.get("price", 0) or 0), resolved.get("unit") or satuan, satuan)
            asal = harga_beli.dasar_ppn(resolved)
            ref = harga_beli.ubah_ppn(ref, at["termasuk_ppn"] if asal is None else asal, dasar, at["faktor"])
        except UomRuleError:
            continue
        if ref <= 0:
            continue
        pct = round((price - ref) / ref * 100, 2)
        if pct > float(threshold_pct):
            max_pct = max(max_pct, pct)
            flagged_items.append({
                "product_id": it.get("product_id", ""),
                "sku": it.get("sku", ""),
                "product_name": it.get("product_name", ""),
                "price": round(price, 2),
                "ref_price": round(ref, 2),
                "unit": satuan,
                "deviation_pct": pct,
            })
    return {
        "flagged": bool(flagged_items),
        "threshold_pct": round(float(threshold_pct), 2),
        "max_deviation_pct": round(max_pct, 2),
        "items": flagged_items,
    }
