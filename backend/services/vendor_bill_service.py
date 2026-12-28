"""Vendor Bill service (Fase 5.2 — P0-2) — 3-Way Matching PO ↔ GR ↔ Bill.

Koleksi kanonik: `vendor_bills` (prefix vbill_). Nomor dokumen: VB-NNNNN.

Prinsip:
- AP (hutang) berbasis Vendor Bill yang sudah *posted*. PO tetap menyimpan
  ringkasan billed/unbilled (informasional) tanpa mengubah invarian PO lama.
- 3-way matching: PO (ordered) ↔ GR (received_qty per item) ↔ Bill (billed_qty),
  dengan toleransi qty & harga yang configurable di settings.purchasing.
- INVARIAN-SAFE: item.subtotal = price × billed_qty (GROSS); total_amount = Σ subtotal.
  Diskon & PPN disimpan di field terpisah (mengikuti pola PO P0-1).
"""
import re
from typing import Any, Dict, List, Optional
from db import db
from core_utils import now_iso, rupiah, total_dokumen
from services.isi_tagihan import bagi_per_po, baris_po, po_tagihan, saringan_po, tagihan_dibukukan, ukuran_beda

# Status bill yang dipakai dedupe nomor invoice supplier (semua yang belum batal).
ACTIVE_BILL_STATUSES = {"draft", "pending_approval", "posted", "paid"}
# Status bill yang "menahan"/me-reserve qty tagih (cegah over-billing lintas bill).
# DRAFT TIDAK me-reserve (work-in-progress) agar draft terbengkalai tak memblokir
# penagihan sah; integritas dijaga via re-evaluasi match saat submit.
BILLED_RESERVE_STATUSES = {"pending_approval", "posted", "paid"}
# Status bill yang menimbulkan hutang (AP) — sudah resmi diakui.
AP_BILL_STATUSES = {"posted", "paid"}
TERMINAL_BILL_STATUSES = {"cancelled", "paid"}


def po_line_id(it: Dict[str, Any], idx: int) -> str:
    """FN-02 — identitas BARIS PO. `line_code` di item PO adalah LINI produk (printing/woven),
    bukan id baris, jadi tidak boleh dipakai sebagai kunci 3-way match."""
    return it.get("line_id") or f"L{idx + 1}"


def po_line_index(po: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {po_line_id(it, i): it for i, it in enumerate(po.get("items", []))}


def line_key(po: Dict[str, Any], item: Dict[str, Any]) -> str:
    """FN-02 — kunci baris PO untuk 3-way match: `po_line_id` eksplisit, else baris tunggal produk itu.
    Tagihan iterasi 2026-10-04 menyimpan `po_line_code` (= lini) → dipakai hanya bila unik per produk."""
    if item.get("po_line_id"):
        return item["po_line_id"]
    pid = item.get("product_id")
    cands = [(i, it) for i, it in enumerate(po.get("items", [])) if it.get("product_id") == pid]
    code = item.get("po_line_code")
    if code and len(cands) > 1:
        narrowed = [c for c in cands if c[1].get("line_code") == code]
        if len(narrowed) == 1:
            cands = narrowed
    if len(cands) == 1:
        return po_line_id(cands[0][1], cands[0][0])
    return pid


async def ensure_line_ids(po: Dict[str, Any]) -> Dict[str, Any]:
    """Simpan `line_id` permanen di item PO (sekali) agar kunci baris tidak bergeser bila urutan berubah."""
    items = po.get("items", [])
    if all(it.get("line_id") for it in items):
        return po
    used = {it["line_id"] for it in items if it.get("line_id")}
    upd: Dict[str, str] = {}
    for i, it in enumerate(items):
        if it.get("line_id"):
            continue
        n = i + 1
        while f"L{n}" in used:
            n += 1
        it["line_id"] = f"L{n}"
        used.add(it["line_id"])
        upd[f"items.{i}.line_id"] = it["line_id"]
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": upd})
    return po


async def already_billed_map(po_id: str, exclude_bill_id: Optional[str] = None, *, dibukukan: bool = False) -> Dict[str, float]:
    """Σ billed_qty per product_id dari bill yang me-RESERVE qty (pending/posted/paid)
    pada satu PO. Dipakai untuk mencegah over-billing lintas beberapa tagihan.
    PP-12 — satu tagihan boleh memuat beberapa PO: hanya baris PO ini yang dihitung. `dibukukan` = hanya yang sudah menjadi hutang."""
    q: Dict[str, Any] = tagihan_dibukukan([po_id]) if dibukukan else {**saringan_po([po_id]), "status": {"$in": list(BILLED_RESERVE_STATUSES)}}
    if exclude_bill_id:
        q["id"] = {"$ne": exclude_bill_id}
    out: Dict[str, float] = {}
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "items": 1}) or {}
    async for b in db.vendor_bills.find(q, {"_id": 0, "items": 1, "po_id": 1}):
        for it in baris_po(b, po_id):
            k = line_key(po, it)  # FN-02 — per baris PO
            out[k] = out.get(k, 0.0) + float(it.get("billed_qty", 0) or 0)
    return {k: round(v, 4) for k, v in out.items()}


async def already_billed_many(pos: List[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    """G5-D — `already_billed_map` untuk banyak PO sekaligus → `{po_id: {baris: qty ditagih}}` (`pos` membawa `id` & `items`)."""
    per_po = {p["id"]: p for p in pos}
    out: Dict[str, Dict[str, float]] = {}
    ids = list(per_po)
    for i in range(0, len(ids), 1000):
        async for b in db.vendor_bills.find({**saringan_po(ids[i:i + 1000]), "status": {"$in": list(BILLED_RESERVE_STATUSES)}},
                                            {"_id": 0, "po_id": 1, "items": 1}):
            for pid in po_tagihan(b):
                if pid not in per_po:
                    continue
                peta = out.setdefault(pid, {})
                for it in baris_po(b, pid):
                    k = line_key(per_po[pid], it)
                    peta[k] = peta.get(k, 0.0) + float(it.get("billed_qty", 0) or 0)
    return {pid: {k: round(v, 4) for k, v in peta.items()} for pid, peta in out.items()}


def _n(x: float) -> str:
    """Angka pesan 3-way match gaya Indonesia: 1.000 · 7,14 (bukan 1000 · 7.14)."""
    v = round(float(x or 0), 2)
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def _variance_pct(actual: float, base: float) -> float:
    if base <= 0:
        return 0.0
    return round((actual - base) / base * 100.0, 2)


def harga_pembanding(po: Dict[str, Any], *, product_id: str = "", line_id: str = "") -> float:
    """PP-12 (PG-517) — harga PO per satuan sesudah diskon dan SEBELUM PPN, pembanding harga di faktur. PO lama yang harganya termasuk PPN
    dinilai termasuk PPN saat barangnya diterima (`po_pricing.barang_termasuk_ppn`): PPN-nya dikeluarkan di sini saja, nilai barangnya
    tidak berubah."""
    from services.po_pricing import po_line_net_unit_price
    return po_line_net_unit_price({**po, "nilai_tanpa_ppn": True}, product_id=product_id, line_id=line_id)


def faktor_dasar_po(po: Dict[str, Any]) -> float:
    """Pengali harga baris (sesudah diskon barisnya) menjadi harga pembanding, bila barisnya ditulis dengan dasar yang sama dengan PO-nya."""
    from services.po_pricing import tanpa_ppn
    return (1 - float(po.get("order_discount_percent") or 0) / 100.0) * tanpa_ppn(po)


def selisih_harga(po: Dict[str, Any], it: Dict[str, Any], lk: str, faktor: float, faktor_po: float = 1.0) -> tuple:
    """(harga di faktur, harga di PO, selisih rupiahnya) satu baris tagihan, per satuan PO, sesudah diskon dan sebelum PPN. `faktor_po`: PO yang
    tidak mencatat dasar PPN-nya (`isi_tagihan.faktor_po`)."""
    billed = float(it.get("billed_qty", it.get("quantity", 0)) or 0)
    if billed <= 0 or not any(x.get("product_id") == it.get("product_id") for x in po.get("items") or []):
        return 0.0, 0.0, 0.0
    if it.get("line_total") is not None:
        neto = float(it["line_total"]) / billed * faktor
    else:
        neto = harga_per_satuan_po(it) * (1 - float(it.get("discount_percent") or 0) / 100.0) * faktor
    po_neto = harga_pembanding(po, product_id=it.get("product_id") or "", line_id=lk) * faktor_po
    return neto, po_neto, round(abs(neto - po_neto) * billed, 2)


def harga_per_satuan_po(it: Dict[str, Any]) -> float:
    """Harga faktur per satuan PO: fakturnya boleh memakai satuan lain (Rp 10.000 per meter = Rp 9.144 per yard)."""
    billed, qty = float(it.get("billed_qty", it.get("quantity", 0)) or 0), float(it.get("quantity") or 0)
    harga = float(it.get("price") or 0)
    return harga * qty / billed if billed > 0 and qty > 0 else harga


def pembulatan_satuan(it: Dict[str, Any]) -> float:
    """Kelebihan yang hanya lahir dari pembulatan: jumlah di faktur bersatuan lain ditulis sampai sekian angka di belakang koma, jadi setengah
    angka terakhirnya (dalam satuan PO) bukan barang. Satuan yang sama: 0."""
    billed, qty = float(it.get("billed_qty") or 0), round(float(it.get("quantity") or 0), 4)
    if billed <= 0 or qty <= 0 or not it.get("po_unit") or (it.get("unit") or "") == it["po_unit"]:
        return 0.0
    angka = len(f"{qty:.4f}".rstrip("0").split(".")[1])
    return round(0.5 * 10 ** -angka * billed / qty, 6)


def evaluate_match(
    po: Dict[str, Any],
    priced_items: List[Dict[str, Any]],
    match_mode: str,
    billed_so_far: Dict[str, float],
    qty_tol: float,
    price_tol: float,
    value_tol: float = 0.0,
    returned_unbilled: Optional[Dict[str, float]] = None,
    faktor_neto: Optional[float] = None,
    faktor_po: float = 1.0,
) -> Dict[str, Any]:
    """Hitung 3-way match per item + agregat. PURE (tak menyentuh DB). Pemanggilnya `isi_tagihan.cocokkan_po` (PP-12): dibuat, dikirim,
    dan diperiksa lagi di kontrabon memakai hitungan ini.

    `priced_items` = hasil compute_order_pricing (punya `quantity`==billed_qty,
    `price`, `subtotal`, dll) + field `billed_qty`. Mengembalikan dict:
      { items: [...enriched dgn `match`], match_status, exceptions, notes, within_tolerance, selisih_rp, dasar_rp }

    Aturan:
      - base_qty = received_qty (mode 'received', 3-way ketat) atau ordered (mode 'ordered', hanya simulator lama), dikurangi qty yang
        diretur sebelum ditagih (`returned_unbilled`, per baris PO — PK-28; dasar retur GR/IR) di kedua mode.
      - remaining = base_qty − already_billed. Kelebihan di luar persen DAN rupiah → OVER_BILLED (blocked).
      - Harga dibandingkan SESUDAH diskon dan SEBELUM PPN (PP-12), baik di faktur (`faktor_neto` = diskon pesanan dan PPN yang sudah
        termasuk; tidak disebut = harganya ditulis dengan dasar yang sama dengan PO-nya) maupun di PO (`harga_pembanding`). Beda besar (`isi_tagihan.ukuran_beda`) → PRICE_VARIANCE (warning, butuh persetujuan);
        beda kecil dicatat di `notes`.
    """
    a = {"harga_pct": price_tol, "abaikan_rp": value_tol, "paling_besar_rp": 0.0}
    faktor_neto = faktor_dasar_po(po) if faktor_neto is None else faktor_neto
    po_items = po_line_index(po)
    enriched: List[Dict[str, Any]] = []
    exceptions: List[Dict[str, Any]] = []
    notes: List[str] = []
    blocked = False
    warning = False
    selisih_rp = dasar_rp = 0.0
    in_bill: Dict[str, float] = {}  # FN-02 — baris sebelumnya pada tagihan INI ikut mengurangi sisa
    for bi in priced_items:
        pid = bi.get("product_id")
        lk = line_key(po, bi)  # FN-02 — cocokkan per BARIS PO, bukan per produk
        po_it = po_items.get(lk) or next((it for it in po.get("items", []) if it.get("product_id") == pid), {})
        ordered = float(po_it.get("quantity", 0) or 0)
        # R0 (integrasi FIX-6, 15 Nov) — qty retur "potong tagihan" dikurangi SATU kali lewat `returned_unbilled` (PK-28,
        # retur ber-dasar GR/IR); `returned_qty` baris PO (FIX-6) hanya keterangan, tidak dikurangi lagi di sini.
        received = float(po_it.get("received_qty", 0) or 0)
        prior = float(billed_so_far.get(lk, 0) or 0) + in_bill.get(lk, 0.0)
        in_bill[lk] = in_bill.get(lk, 0.0) + float(bi.get("billed_qty", bi.get("quantity", 0)) or 0)
        billed = float(bi.get("billed_qty", bi.get("quantity", 0)) or 0)
        po_price = float(po_it.get("price", 0) or 0)
        price = float(bi.get("price", po_price) or 0)
        returned = float((returned_unbilled or {}).get(lk, 0) or 0)
        base_qty = (received if match_mode == "received" else ordered) - returned
        remaining = round(base_qty - prior, 4)
        nama = {"product_id": pid, "sku": po_it.get("sku", ""), "product_name": po_it.get("product_name", ""), "po_line_id": lk}

        messages: List[str] = []
        # ── qty match ──
        qty_status = "ok"
        bulat = pembulatan_satuan(bi) + 1e-6
        tol_qty = abs(remaining) * (qty_tol / 100.0)
        # KN-D16 — ambang RUPIAH bersama (kontrabon): selisih kecil bernilai ≤ value_tol bukan pengecualian. Kelebihannya dalam satuan PO.
        over_value = max(0.0, billed - remaining) * harga_per_satuan_po({"price": po_price, **bi})
        if billed > remaining + tol_qty + bulat and over_value > value_tol + 0.01:
            qty_status = "over_billed"
            blocked = True
            msg = (f"Tagih {_n(billed)} melebihi sisa yang boleh ditagih {_n(remaining)} "
                   f"({'diterima' if match_mode == 'received' else 'dipesan'}) + toleransi {_n(qty_tol)}%")
            messages.append(msg)
            exceptions.append({**nama, "type": "qty_over_billed", "detail": msg, "belum_diterima": received <= 1e-6,
                               "billed_qty": billed, "received_qty": received, "qty_diff": round(billed - remaining, 4),
                               "variance_percent": _variance_pct(billed, remaining) if remaining > 0 else 100.0,
                               "amount": round(over_value, 2)})
        elif billed > remaining + bulat:   # S2 (pelatihan 18 Nov) — menagih lebih dari yang diterima, sekecil apa pun, dilihat orang lain
            qty_status = "within_tolerance"
            warning = True
            msg = f"Tagih {_n(billed)} sedikit di atas sisa {_n(remaining)} namun dalam toleransi {_n(qty_tol)}%"
            messages.append(msg)
            exceptions.append({**nama, "type": "qty_within_tolerance", "detail": msg, "amount": round(over_value, 2)})

        # ── price match ──
        price_status = "ok"
        neto, po_neto, beda = selisih_harga(po, {"price": po_price, **bi}, lk, faktor_neto, faktor_po)
        ukuran = ukuran_beda(beda, po_neto * billed, a)   # PO gratis (harga 0 atau diskon 100 %) ikut dinilai: berapa pun harganya adalah selisih
        dasar_rp += po_neto * billed
        selisih_rp += beda
        pvar = _variance_pct(neto, po_neto)
        if ukuran:
            # S2 (pelatihan 18 Nov) — angka gaya Indonesia (dulu "Harga 15000 menyimpang +7.14% dari harga PO 14000").
            bersih = " bersih" if abs(neto - price) > 0.005 or abs(po_neto - po_price) > 0.005 else ""
            persen = f"menyimpang {'+' if pvar > 0 else ''}{_n(pvar)}% dari harga PO" if po_neto > 0 else "padahal di PO"
            msg = f"Harga{bersih} {rupiah(neto)} {persen} {rupiah(po_neto)}"
            if ukuran == "besar":
                price_status = "price_variance"
                warning = True
                msg += f" (toleransi ±{_n(price_tol)}%)"
                exceptions.append({**nama, "type": "price_variance", "detail": msg, "bill_price": round(neto, 2),
                                   "po_price": round(po_neto, 2), "variance_percent": abs(pvar), "amount": beda})
            else:
                notes.append(f"{nama['product_name'] or nama['sku']}: {msg}".strip(": "))
            messages.append(msg)

        item = dict(bi)
        item.update({
            "sku": bi.get("sku") or po_it.get("sku", ""),
            "product_name": bi.get("product_name") or po_it.get("product_name", ""),
            "ordered_qty": ordered,
            "received_qty": received,
            "already_billed_qty": prior,
            "returned_unbilled_qty": round(returned, 4),
            "remaining_qty": remaining,
            "po_price": po_price,
            "po_net_price": po_neto,
            "match": {
                "qty_status": qty_status,
                "price_status": price_status,
                "qty_remaining": remaining,
                "price_variance_pct": pvar,
                "messages": messages,
            },
        })
        enriched.append(item)

    match_status = "blocked" if blocked else ("warning" if warning else "matched")
    return {
        "items": enriched,
        "match_status": match_status,
        "exceptions": exceptions,
        "notes": notes,
        "within_tolerance": not blocked,
        "selisih_rp": round(selisih_rp, 2), "dasar_rp": round(dasar_rp, 2),
    }


def bill_financials(bill: Dict[str, Any]) -> Dict[str, Any]:
    """Hitung AP per bill: grand_total (incl PPN) − amount_paid − ap_variance_closed = outstanding.

    PK-19 (FX-07) — sisa yang DITUTUP keputusan selisih bayar ("Tutup sisa hutang", `ap_variance_closed`, berjurnal
    Dr 2-1100 / Cr 4-9000) bukan hutang lagi; dibatalkan → kembali jadi sisa (field dikosongkan)."""
    grand = total_dokumen(bill)   # PP-12 — nol = barang gratis, bukan "tidak terisi"
    paid = float(bill.get("amount_paid", 0) or 0)
    closed = float(bill.get("ap_variance_closed", 0) or 0)
    outstanding = round(max(grand - paid - closed, 0.0), 2)
    if outstanding <= 0.01:
        pay_status = "paid"
    elif paid <= 0.01 and closed <= 0.01:
        pay_status = "unpaid"
    else:
        pay_status = "partial"
    return {
        "grand_total": round(grand, 2),
        "amount_paid": round(paid, 2),
        "outstanding": outstanding,
        "payment_status": pay_status,
    }


#: Status tagihan yang berhutang (dibaca ringkasan hutang dan kartu pemasok).
PAYABLE_BILL_STATUSES = ("posted", "paid")

#: PK-41 (RP-07) — kelompok umur hutang (hari lewat jatuh tempo) dan judul kolomnya. S5 (pelatihan 18 Nov) — dipindah
#: dari `routers/vendor_bills.py` supaya ringkasan Hutang › Tagihan dan Hutang per Pemasok (`ap_party_service`) memakai
#: satu definisi.
#: G2-D (4a; audit 05-A2-1, 08-NL-07, 09-NL-01) — id kolom TETAP (layar, ekspor, uji lama); batas harinya dari
#: pengaturan `ap.aging_buckets` (bawaan 30/60/90 = perilaku sebelum G2-D) dan judulnya dikirim server
#: (`ap_aging_labels`). Dengan batas lain id kolom tidak lagi sama dengan judulnya — layar wajib memakai judul server.
AP_AGING_KEYS = ("not_due", "1-30", "31-60", "61-90", ">90")
#: Judul kolom untuk batas bawaan (cadangan pembaca lama); judul yang berlaku = `ap_aging_labels(batas)`.
AP_AGING_LABELS = {"not_due": "Belum jatuh tempo", "1-30": "1–30 hari", "31-60": "31–60 hari",
                   "61-90": "61–90 hari", ">90": "> 90 hari"}
K_UMUR_HUTANG = "ap.aging_buckets"


async def batas_umur_hutang(entity_id: str = "") -> List[int]:
    """Batas hari kolom umur hutang (≤ 3) untuk PT `entity_id` (`""` = grup); dibaca juga GR/IR & Menara Keuangan."""
    from services import report_basis as rb
    return await rb.batas_pengaturan(K_UMUR_HUTANG, entity_id, len(AP_AGING_KEYS) - 2)


def ap_aging_bucket(days_past_due: int, batas: Optional[List[int]] = None) -> str:
    """≤ 0 → belum jatuh tempo; lalu per batas `ap.aging_buckets` (bawaan 1–30, 31–60, 61–90, > 90 hari lewat jatuh
    tempo). `batas` = hasil `batas_umur_hutang` (None = bawaan registry)."""
    from services import report_basis as rb
    if days_past_due <= 0:
        return "not_due"
    e = batas if batas else rb.batas_kelompok(None, K_UMUR_HUTANG, len(AP_AGING_KEYS) - 2)
    return rb.kelompok_hari(days_past_due, e, AP_AGING_KEYS[1:])


def ap_aging_labels(batas: Optional[List[int]] = None) -> List[Dict[str, str]]:
    """Judul kolom umur hutang yang bisa terisi untuk `batas` (None = bawaan): "Belum jatuh tempo", lalu per batas."""
    from services import report_basis as rb
    e = batas if batas else rb.batas_kelompok(None, K_UMUR_HUTANG, len(AP_AGING_KEYS) - 2)
    return [{"key": "not_due", "label": AP_AGING_LABELS["not_due"]}] + rb.judul_kelompok(e, AP_AGING_KEYS[1:])


#: Status kontrabon yang jadwal bayarnya sudah disepakati: selama dipegangnya, tagihannya jatuh tempo menurut jadwal itu.
KONTRABON_TERJADWAL = ("approved", "scheduled_payment")


async def pemegang_kontrabon(bill_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """{id tagihan: {id, number, status, jadwal}} kontrabon aktif yang memegangnya (`contra_bon_service.active_holder_of`). `jadwal` =
    tanggal bayar yang disepakati, kosong selama kontrabonnya masih draf, diajukan, atau disengketakan."""
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(bill_ids), 1000):
        potong = bill_ids[i:i + 1000]
        async for cb in db.contra_bons.find({"bills.bill_id": {"$in": potong}, "status": {"$nin": ["paid", "cancelled"]}},
                                            {"_id": 0, "id": 1, "number": 1, "status": 1, "due_date": 1, "schedule.planned_payment_date": 1, "bills.bill_id": 1}):
            jadwal = str((cb.get("schedule") or {}).get("planned_payment_date") or cb.get("due_date") or "")[:10] if cb.get("status") in KONTRABON_TERJADWAL else ""
            for b in cb.get("bills") or []:
                out[b.get("bill_id") or ""] = {"id": cb.get("id") or "", "number": cb.get("number") or "", "status": cb.get("status") or "", "jadwal": jadwal}
    return out


async def open_payables(scope_q: Optional[Dict[str, Any]] = None, *, biaya_masuk: bool = True) -> List[Dict[str, Any]]:
    """PP-22 — SATU daftar hutang terbuka ke pihak luar. Semua pembaca memakainya: Hutang › Tagihan, Hutang per Pemasok, kartu pemasok dan mitra,
    calon kontrabon, Posisi Keuangan, arus kas, meja, lonceng, cek buku pembantu, dan Tanya KN (penjaga `verify_hutang_terbuka.py`).

    `scope_q` = saringan PT/pemasok/jenis dari pemanggil (sudah lewat `resolve_list_scope`). Tiap butir: `bill`, `fin` (`bill_financials`), `due`
    (jatuh tempo `YYYY-MM-DD` atau None), `basis`, `days` (hari lewat jatuh tempo, WIB), `jenis` (`tagihan` | `biaya_masuk`), `kontrabon`.

    * Hanya yang sudah menjadi hutang (`PAYABLE_BILL_STATUSES`) dan masih bersisa: tagihan bernilai nol, yang belum disetujui, yang menunggu
      faktur, dan sisa yang ditutup keputusan selisih bukan hutang. Dibayar dengan giro = dibayar, sejak gironya dicatat keluar.
    * Jatuh tempo = jadwal kontrabon yang memegangnya (`basis: "kontrabon"`), atau yang tertulis di tagihan, atau tanggal tagihan + termin.
    * Voucher biaya masuk yang disetujui ikut (`biaya_masuk`): hutang ke ekspedisi dan bea cukai menambah akun yang sama. Bentuknya disamakan
      dengan tagihan (`bill_type: "landed_cost"`); bayarnya di Biaya Masuk."""
    from services import report_basis as rb
    q: Dict[str, Any] = {"status": {"$in": sorted(PAYABLE_BILL_STATUSES)}, "payment_status": {"$ne": "paid"}, **(scope_q or {})}
    baris = [(b, bill_financials(b), "tagihan") async for b in db.vendor_bills.find(q, {"_id": 0})]
    if biaya_masuk:
        from services.landed_cost_service import voucher_berhutang
        baris += [(v, fin, "biaya_masuk") for v, fin in await voucher_berhutang(scope_q or {})]
    baris = [x for x in baris if x[1]["outstanding"] > 0.01]
    pemegang = await pemegang_kontrabon([b.get("id") or "" for b, _fin, jenis in baris if jenis == "tagihan"])
    today, term_cache, out = rb.tanggal_buku(), {}, []
    for b, fin, jenis in baris:
        kontrabon = pemegang.get(b.get("id") or "") if jenis == "tagihan" else None
        due, basis = (kontrabon["jadwal"], "kontrabon") if kontrabon and kontrabon["jadwal"] else await rb.jatuh_tempo_tagihan(b, term_cache)
        out.append({"bill": b, "fin": fin, "due": due, "basis": basis, "days": rb.hari_antara(due, today) if due else 0, "jenis": jenis,
                    "kontrabon": kontrabon})
    return out


async def next_bill_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("vendor_bills", "bill_number", "VB-", width=5,
                                 entity_id=entity_id or None, scheme="shared", kind="vb")


async def sync_po_billing(po_id: str) -> Dict[str, Any]:
    """Hitung ulang ringkasan billed PO dari bill yang sudah AP (posted/paid).
    Tidak mengubah invarian PO; hanya menambah field ringkasan informasional."""
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    if not po:
        return {}
    billed_total = 0.0
    bill_count = 0
    billed_qty: Dict[str, float] = {}
    async for b in db.vendor_bills.find(
        {**saringan_po([po_id]), "status": {"$in": list(AP_BILL_STATUSES)}}, {"_id": 0}
    ):
        billed_total += bagi_per_po(b)[po_id]["grand_total"]
        bill_count += 1
        for it in baris_po(b, po_id):
            pid = it.get("product_id")
            billed_qty[pid] = billed_qty.get(pid, 0.0) + float(it.get("billed_qty", 0) or 0)
    grand = total_dokumen(po)
    if po.get("status") == "closed_short":   # L02 LN-023-T02 — sisa yang dibatalkan tidak akan ditagih
        ordered = sum(float(i.get("quantity") or 0) * float(i.get("price") or 0) for i in po.get("items") or [])
        received = sum(float(i.get("received_qty") or 0) * float(i.get("price") or 0) for i in po.get("items") or [])
        grand = round(received * grand / ordered, 2) if ordered > 0 else grand
    summary = {
        "billed_total": round(billed_total, 2),
        "bill_count": bill_count,
        "unbilled_total": round(max(grand - billed_total, 0.0), 2),
    }
    await db.purchase_orders.update_one(
        {"id": po_id},
        {"$set": {**summary, "billed_qty_map": billed_qty, "updated_at": now_iso()}},
    )
    return summary


async def build_billing_context(po: Dict[str, Any]) -> Dict[str, Any]:
    """Susun konteks penagihan PO untuk pre-fill form Vendor Bill (per item:
    ordered / received / already_billed / billable)."""
    from services.harga_beli import dasar_ppn
    po = await ensure_line_ids(po)
    billed = await already_billed_map(po["id"])
    returned = await returned_unbilled_map(po["id"])   # PK-28 — retur sebelum ditagih tidak boleh ditagih lagi
    po_items = po.get("items", [])
    items = []
    for idx, it in enumerate(po_items):
        pid = it.get("product_id")
        ordered = float(it.get("quantity", 0) or 0)
        # R0 — retur sebelum ditagih dikurangi sekali lewat `returned_unbilled_map` (PK-28), bukan `returned_qty` FIX-6.
        received = float(it.get("received_qty", 0) or 0)
        # FN-02 — sudah-ditagih dibaca per BARIS PO (kunci sama dengan already_billed_map)
        lid = po_line_id(it, idx)
        prior = float(billed.get(lid, 0) or 0)
        ret_q = float(returned.get(lid, 0) or 0)
        items.append({
            "po_line_id": lid,
            "line_code": it.get("line_code") or "",
            "line_no": idx + 1,
            "same_product_lines": sum(1 for x in po_items if x.get("product_id") == pid),
            "product_id": pid,
            "sku": it.get("sku", ""),
            "product_name": it.get("product_name", ""),
            "unit": it.get("unit", "meter"),
            "ordered_qty": ordered,
            "received_qty": received,
            "already_billed_qty": round(prior, 4),
            "returned_unbilled_qty": round(ret_q, 4),
            "billable_received": round(max(received - prior - ret_q, 0.0), 4),
            "billable_ordered": round(max(ordered - prior - ret_q, 0.0), 4),
            "po_price": float(it.get("price", 0) or 0),
            "discount_percent": float(it.get("discount_percent", 0) or 0),
            "po_net_price": harga_pembanding(po, line_id=lid),
        })
    return {
        # PP-12 — yang disepakati di PO ikut ke tagihannya: diskon pesanan, harga sudah/belum termasuk PPN, termin.
        "order_discount_percent": float(po.get("order_discount_percent") or 0),
        "price_includes_ppn": dasar_ppn(po),
        "payment_term": po.get("payment_term") or {},
        "po_id": po["id"],
        "po_number": po.get("po_number", ""),
        "supplier_id": po.get("supplier_id", ""),
        "supplier_name": po.get("supplier_name", ""),
        "supplier_npwp": po.get("supplier_npwp", ""),
        "warehouse_id": po.get("warehouse_id", ""),
        "warehouse_name": po.get("warehouse_name", ""),
        "entity_id": po.get("entity_id", ""),
        "po_status": po.get("status", ""),
        "tax_mode": po.get("tax_mode", ""),
        "ppn_rate": float(po.get("ppn_rate", 0) or 0),
        # FASE SL — catatan selisih penerimaan (gudang) dibaca finance sebelum menagih.
        "receipt_variances": po.get("receipt_variances") or [],
        "items": items,
    }


# ═════════════════════════════════════════════════════════════════════════════
#  PK-28 (IV-03) — retur sebelum ditagih, nilai GR/IR faktur, sisa GR/IR per PO
# ═════════════════════════════════════════════════════════════════════════════
async def _qty_in_po_unit(po_line: Dict[str, Any], item: Dict[str, Any], po_id: str) -> float:
    """Qty baris retur (satuan dasar produk) → satuan baris PO: `quantity_input` bila `unit_input` = satuan PO, qty
    apa adanya bila satuannya sama, selain itu konversi master satuan (`uom_service.convert`)."""
    from services import uom_service as _u
    po_unit = _u._norm(po_line.get("unit") or "")
    qty = float(item.get("quantity") or 0)
    if item.get("unit_input") and _u._norm(item["unit_input"]) == po_unit and item.get("quantity_input") is not None:
        return float(item["quantity_input"] or 0)
    unit = _u._norm(item.get("unit") or "")
    if not po_unit or not unit or unit == po_unit:
        return qty
    prod = await db.products.find_one({"id": item.get("product_id")}, {"_id": 0}) or {}
    return float(_u.convert(_u.menurut_baris(prod, await _u.berpatokan(po_line, prod, po_id)), qty, unit, po_unit, await _u.load_fixed_factors(), precision=4))


async def retur_sebelum_ditagih(rets: List[Dict[str, Any]]) -> set:
    """Id retur beli ber-PO yang terjadi SEBELUM barangnya ditagih (dasar GR/IR, PK-28). Nilainya sudah mengurangi jumlah yang boleh
    ditagih, jadi tidak pernah menjadi potongan hutang lagi (P2-A). Satu aturan untuk faktur (`returned_unbilled_map`), tawaran potongan
    kontrabon, dan pemeriksanya. Retur lama tanpa `ap_basis`: dasar GR/IR bila jurnal `purchase_return`-nya mendebit akun GR/IR. Tiap isi
    `rets` memuat `id`, `po_id`, `ap_basis`."""
    ber_po = [r for r in rets if r.get("po_id")]
    out = {r["id"] for r in ber_po if r.get("ap_basis") == "gr_ir"}
    lama = [r["id"] for r in ber_po if not r.get("ap_basis")]
    if lama:
        from services.gl_mapping_service import known_codes
        codes = [c for c in await known_codes("pembelian.gr_ir") if c]
        async for je in db.journal_entries.find(
                {"source_type": "purchase_return", "source_id": {"$in": lama}, "status": {"$ne": "void"},
                 "lines": {"$elemMatch": {"account_code": {"$in": codes}, "debit": {"$gt": 0}}}},
                {"_id": 0, "source_id": 1}):
            out.add(je["source_id"])
    return out


async def returned_unbilled_map(po_id: str) -> Dict[str, float]:
    """Σ qty per baris PO (kunci `line_key`, satuan baris PO) dari retur beli PO itu yang sudah dibukukan (`purchase_return_doc_state.
    DIBUKUKAN`) dan berdasar GR/IR (`ap_basis == "gr_ir"` — retur SEBELUM ada faktur). Retur lama tanpa `ap_basis`: dianggap GR/IR bila
    jurnal `purchase_return`-nya mendebit akun GR/IR."""
    from services.purchase_return_doc_state import DIBUKUKAN
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "items": 1}) or {}
    rets = [r async for r in db.purchase_returns.find({"po_id": po_id, **DIBUKUKAN}, {"_id": 0, "id": 1, "po_id": 1, "ap_basis": 1, "items": 1, "remedy": 1})]
    # R0 (FIX-6 D2) — "ganti barang" tidak mengurangi qty tertagih: `received_qty` PO sudah diturunkan saat retur dan naik
    # lagi oleh penerimaan pengganti; tagihan supplier tetap untuk qty penuh.
    rets = [r for r in rets if (r.get("remedy") or {}).get("choice") != "replace"]
    belum = await retur_sebelum_ditagih(rets)
    lines = po_line_index(po)
    out: Dict[str, float] = {}
    for r in rets:
        for it in r.get("items") or []:
            it = {**it, "product_id": it.get("produk_po") or it.get("product_id")}   # roll yang mutunya turun: barang PO-nya
            bagian = 1.0
            if r["id"] not in belum:   # PP-12 — nota debit yang sebagian barangnya belum ditagih: bagian itu tidak bisa ditagih lagi
                qty = float(it.get("qty_base") or it.get("quantity") or 0)
                bagian = float(it.get("qty_belum_ditagih") or 0) / qty if qty else 0.0
            if bagian > 0:
                k = line_key(po, it)
                out[k] = out.get(k, 0.0) + await _qty_in_po_unit(lines.get(k) or {}, it, po_id) * bagian
    return {k: round(v, 4) for k, v in out.items()}


async def grir_fields(bill: Dict[str, Any]) -> Dict[str, Any]:
    """`grir_amount` (Σ `billed_qty` × nilai barangnya saat diterima), `price_variance_amount` (neto faktur − nilai itu tanpa PPN) dan
    `price_variance_posted` awal untuk faktur ber-PO; ditulis SEKALI pada tulisan `posted` (`routers/vendor_bills._post_bill`).
    Faktur kampanye, jasa makloon, dan tanpa PO → `{}` (jurnalnya tidak berubah).

    PP-12 — PO lama yang harganya termasuk PPN: barangnya dulu diterima beserta PPN-nya, jadi faktur ber-PPN menghapus Barang Belum Ditagihnya
    beserta PPN itu (`ppn_di_barang`), bukan menyisakannya seolah selisih harga."""
    if not bill.get("po_id") or bill.get("bill_type") in ("campaign_expense", "makloon_service"):
        return {}
    from services.po_persetujuan import po_berlaku
    from services.po_pricing import KOLOM, barang_termasuk_ppn, po_line_net_unit_price, tanpa_ppn
    bagi, per_po = bagi_per_po(bill), []
    for pid in po_tagihan(bill):
        po = await db.purchase_orders.find_one({"id": pid}, {**KOLOM, "grand_total": 1})
        if not po:
            return {}
        po = po_berlaku(po)
        nilai = round(sum(float(it.get("billed_qty", it.get("quantity", 0)) or 0)
                          * po_line_net_unit_price(po, product_id=it.get("product_id") or "", line_id=it.get("po_line_id") or "")
                          for it in baris_po(bill, pid)), 2)
        ppn = round(nilai * (1 - tanpa_ppn(po)), 2) if barang_termasuk_ppn(po) and float(bill.get("ppn_amount") or 0) > 0 else 0.0
        per_po.append({"po_id": pid, "grir_amount": nilai, "net_amount": bagi[pid]["neto"], "price_variance_amount": round(bagi[pid]["neto"] - nilai + ppn, 2),
                       **({"ppn_di_barang": ppn} if ppn else {})})

    def jumlah(k: str) -> float:
        return round(sum(x.get(k, 0.0) for x in per_po), 2)
    out = {"grir_amount": jumlah("grir_amount"), "price_variance_amount": jumlah("price_variance_amount"),
           "price_variance_posted": all(abs(x["price_variance_amount"]) <= 0.005 for x in per_po)}
    if len(per_po) > 1:   # satu faktur untuk beberapa PO: tiap PO melunasi Barang Belum Ditagihnya sendiri, selisihnya tidak saling menutup
        out["grir_per_po"] = per_po
    elif per_po and per_po[0].get("ppn_di_barang"):
        out["ppn_di_barang"] = per_po[0]["ppn_di_barang"]
    return out


# ── Sisa GR/IR per PO ────────────────────────────────────────────────────────
#: Jenis jurnal yang menyentuh GR/IR → (koleksi dokumen sumber, kategori nilai). Jurnal lama tanpa `ref.po_id`
#: dihubungkan ke PO lewat dokumen sumbernya; sumber berakhiran `_reversal` mengikuti dokumen asalnya.
GRIR_SOURCES: Dict[str, tuple] = {
    "goods_receipt": ("wms_tasks", "received"),
    "vendor_bill": ("vendor_bills", "billed"),
    "purchase_return": ("purchase_returns", "returned"),
    "grir_clearing": ("", "cleared"),
}
_REV = "_reversal"
#: MP-T4b (K-82) — jurnal makloon yang menyentuh GR/IR (jasa diterima belum difakturkan), dikelompokkan per SPK
#: dengan kunci `mko:<id>` (dari `ref.grir_mko_id`; jurnal tanpa ref dicari lewat tagihan/sumbernya).
MAKLOON_GRIR_SOURCES: Dict[str, str] = {"subcon_service": "received", "subcon_service_invoice": "billed",
                                        "makloon_claim": "returned", "makloon_material_loss": "returned",
                                        # P1-A — ongkos perbaikan di mitra, kunci `mko:<id perbaikan>`
                                        "repair_order": "received", "repair_order_reklas": "received"}
MKO_KEY = "mko:"


def grir_base_source(source_type: str) -> str:
    st = source_type or ""
    return st[:-len(_REV)] if st.endswith(_REV) else st


async def _grir_groups(entity_id: str, codes: List[str], po_id: str = "") -> List[Dict[str, Any]]:
    """Satu agregasi: baris jurnal GR/IR PT itu per (source_type, source_id, ref.po_id). Tanpa batas `to_list`
    (`02` D4) — kursor dibaca habis. `po_id` → hanya jurnal yang ber-`ref.po_id` itu atau bersumber dokumen PO itu."""
    match: Dict[str, Any] = {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": codes}}
    if po_id:
        src_ids = [po_id]
        for coll in ("wms_tasks", "vendor_bills", "purchase_returns"):
            src_ids += [d["id"] async for d in db[coll].find(saringan_po([po_id]) if coll == "vendor_bills" else {"po_id": po_id},
                                                             {"_id": 0, "id": 1})]
        match["$or"] = [{"ref.po_id": po_id}, {"lines.po_id": po_id}, {"source_id": {"$in": src_ids}},
                        {"source_id": {"$regex": f"^{re.escape(po_id)}:"}}]
    pipeline = [
        {"$match": match},
        {"$unwind": "$lines"},
        {"$match": {"lines.account_code": {"$in": codes}}},
        # PP-12 — jurnal tagihan beberapa PO menulis PO-nya di tiap baris; jurnal lain di `ref.po_id`
        {"$group": {"_id": {"st": "$source_type", "sid": "$source_id", "po": {"$ifNull": ["$lines.po_id", "$ref.po_id"]},
                            "mko": "$ref.grir_mko_id"},
                    "debit": {"$sum": "$lines.debit"}, "credit": {"$sum": "$lines.credit"},
                    "last_date": {"$max": "$date"}}},
    ]
    return [g async for g in db.journal_entries.aggregate(pipeline)]


async def _makloon_links(groups: List[Dict[str, Any]]) -> Dict[tuple, str]:
    """(source_type dasar, source_id) → SPK untuk jurnal makloon GR/IR tanpa `ref.grir_mko_id`."""
    out: Dict[tuple, str] = {}
    bills: set = set()
    for g in groups:
        k = g["_id"] or {}
        base, sid = grir_base_source(k.get("st") or ""), k.get("sid") or ""
        if base not in MAKLOON_GRIR_SOURCES or k.get("mko") or not sid:
            continue
        if base in ("subcon_service", "subcon_service_invoice"):
            bills.add(sid)
        else:   # makloon_claim "<mko>:<seq>" · makloon_material_loss "<mko>:<seq>:<catatan>"
            out[(base, sid)] = sid.split(":", 1)[0]
    if bills:
        async for d in db.vendor_bills.find({"id": {"$in": sorted(bills)}}, {"_id": 0, "id": 1, "makloon_order_id": 1, "repair_order_id": 1}):
            for base in ("subcon_service", "subcon_service_invoice"):
                out[(base, d["id"])] = d.get("makloon_order_id") or d.get("repair_order_id") or ""
    return out


async def _legacy_po_links(groups: List[Dict[str, Any]]) -> Dict[tuple, str]:
    """(source_type dasar, source_id) → po_id untuk kelompok tanpa `ref.po_id` (jurnal lama)."""
    want: Dict[str, set] = {}
    for g in groups:
        k = g["_id"] or {}
        if k.get("po"):
            continue
        base = grir_base_source(k.get("st") or "")
        coll = (GRIR_SOURCES.get(base) or ("", ""))[0]
        if coll and k.get("sid"):
            want.setdefault(coll, set()).add(k["sid"])
    out: Dict[tuple, str] = {}
    for coll, ids in want.items():
        base = next(b for b, v in GRIR_SOURCES.items() if v[0] == coll)
        async for d in db[coll].find({"id": {"$in": sorted(ids)}}, {"_id": 0, "id": 1, "po_id": 1}):
            if d.get("po_id"):
                out[(base, d["id"])] = d["po_id"]
    return out


async def grir_by_po(entity_id: str, po_id: str = "") -> Dict[str, dict]:
    """Sisa akun GR/IR (`pembelian.gr_ir`, semua kode yang pernah dipakai) PT `entity_id` per PO.

    → `{po_id: {received_value, billed_value, returned_value, cleared_value, other_value, balance, last_receipt_at,
    last_activity_at}}`; `balance` = kredit − debit (positif = barang diterima belum ditagih). Kunci `""` = baris yang
    tidak bisa dihubungkan ke PO (jurnal manual, potongan kontrabon, jurnal lama yang dokumen sumbernya hilang).
    Kunci `mko:<id>` (MP-T4b) = jasa makloon diterima belum difakturkan per SPK (`returned_value` = potongan klaim/susut).
    `po_id` diisi → hanya PO itu (dipakai rekonsiliasi tutup-kurang)."""
    from services.gl_mapping_service import known_codes
    codes = [c for c in await known_codes("pembelian.gr_ir") if c]
    groups = await _grir_groups(entity_id, codes, po_id)
    legacy = await _legacy_po_links(groups)
    mko_links = await _makloon_links(groups)
    out: Dict[str, dict] = {}
    for g in groups:
        k = g["_id"] or {}
        st, sid = k.get("st") or "", k.get("sid") or ""
        base = grir_base_source(st)
        if base in MAKLOON_GRIR_SOURCES:   # MP-T4b — GR/IR jasa makloon per SPK
            mko = k.get("mko") or mko_links.get((base, sid)) or ""
            pid, cat = (f"{MKO_KEY}{mko}" if mko else ""), MAKLOON_GRIR_SOURCES[base]
        else:
            pid = k.get("po") or legacy.get((base, sid)) or ""
            if not pid and base == "grir_clearing" and ":" in sid:
                pid = sid.rsplit(":", 1)[0]
            cat = (GRIR_SOURCES.get(base) or ("", "other"))[1]
        if po_id and pid != po_id:
            continue
        row = out.setdefault(pid, {"received_value": 0.0, "billed_value": 0.0, "returned_value": 0.0,
                                   "cleared_value": 0.0, "other_value": 0.0, "balance": 0.0,
                                   "last_receipt_at": "", "last_activity_at": ""})
        d, c = float(g.get("debit") or 0), float(g.get("credit") or 0)
        if cat == "received":
            row["received_value"] += c - d
            if st in ("goods_receipt", "subcon_service", "repair_order", "repair_order_reklas"):
                row["last_receipt_at"] = max(row["last_receipt_at"], str(g.get("last_date") or ""))
        else:
            row[f"{cat}_value"] += d - c if cat != "other" else c - d
        row["balance"] += c - d
        row["last_activity_at"] = max(row["last_activity_at"], str(g.get("last_date") or ""))
    for row in out.values():
        for f in ("received_value", "billed_value", "returned_value", "cleared_value", "other_value", "balance"):
            row[f] = round(row[f], 2)
    return out


async def grir_ledger_balance(entity_id: str) -> float:
    """Saldo kredit akun GR/IR PT itu di buku besar (kredit − debit, semua jurnal tidak-void) — dihitung TERPISAH dari
    pengelompokan per PO supaya `Σ sisa per PO + tak terhubung = saldo buku besar` benar-benar diperiksa."""
    from services.gl_mapping_service import known_codes
    codes = [c for c in await known_codes("pembelian.gr_ir") if c]
    pipeline = [
        {"$match": {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": codes}}},
        {"$unwind": "$lines"},
        {"$match": {"lines.account_code": {"$in": codes}}},
        {"$group": {"_id": None, "debit": {"$sum": "$lines.debit"}, "credit": {"$sum": "$lines.credit"}}},
    ]
    res = [g async for g in db.journal_entries.aggregate(pipeline)]
    return round(float(res[0]["credit"] or 0) - float(res[0]["debit"] or 0), 2) if res else 0.0
