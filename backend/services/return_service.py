"""
Sub-fase 1.11 — Returns & Barang Sisa
Service: buat return, proses penyesuaian stok saat approved.

Alur:
  Sales/Admin buat Return (draft/pending) → attach bukti foto →
  Manager/Admin approve → stock_adjusted (rolls baru + rebuild_balance).
Jenis return: retur | bs (Barang Sisa) | penggantian
"""
import functools
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import baris_pesanan, pintu_status
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from core_utils import now_iso, new_id, rupiah, next_doc_number
from services.book_date import tanggal_buku
from services.roll_service import rebuild_balance
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
from services import gl_service
from services import costing_service
from services import return_policy_service as rps
from services import return_state as st
from services import sales_return_transition as _srt   # FIX-6 — CAS + status_history status retur
from services import return_journey_service as _journey   # L08 LN-081 / F-12 — gerbang penerimaan QC
from services import qc_inspection_service as qc
from services.kunci_uang_retur import kas_retur_ditahan, klaim_uang, terputus, uang_retur_terkunci
from services import grade_service   # Fase A · PS-09 — SSOT perubahan grade roll
from services import movement_label_service as _mlabel   # E5.3/E-9 — nama singkat badan usaha
import domain_registry as _dr        # Fase A · PS-02 — snapshot domain roll
from services.customer_service import order_payment_method, NON_AR_METHODS

_log = logging.getLogger(__name__)


def _tanggal_masa_depan(stamp: str) -> bool:
    """Tanggal buku WIB `stamp` sesudah hari ini WIB. Dulu `stamp[:10] > now_iso()[:10]` (tanggal UTC): pukul
    00.00–07.00 WIB tanggal hari ini yang diisi pengguna ditolak "tidak boleh di masa depan"."""
    try:
        return tanggal_buku(stamp) > tanggal_buku()
    except ValueError:
        return str(stamp)[:10] > tanggal_buku()



# R2 — rekomendasi outcome dari grade 4-point (A baik → refund; B turun mutu →
#   store_credit/regrade; C rusak → nego/reject). Kondisi 'damaged' menajamkan ke reject.
GRADE_TO_OUTCOME = {"A": st.OUTCOME_REFUND, "B": st.OUTCOME_STORE_CREDIT, "C": st.OUTCOME_NEGO}


def _recommend_outcome(grade: str, condition: str = "ok") -> str:
    if condition == "damaged" and grade in ("C", ""):
        return st.OUTCOME_REJECT
    return GRADE_TO_OUTCOME.get(grade, st.OUTCOME_REFUND)

# F3 — jenis retur/RMA yang valid (berbasis SO). komplain/garansi = aftersales.
VALID_RETURN_TYPES = {"retur", "bs", "penggantian", "komplain", "garansi"}

# R1-06 — status retur yang qty-nya DIHITUNG terhadap batas retur (barang benar-benar
#   keluar dari sisi customer / dalam proses). rejected & cancelled TIDAK dihitung.
RETURN_ACTIVE_STATUSES = {
    "draft", "pending_approval", "approved", "inspecting", "inspected",
    "refund_settled", "credit_settled", "nego_settled", "settled",
}
_RET_EPS = 0.01


# ─── R1-06: batas kuantitas retur (tak boleh > terkirim/terjual, akumulatif) ──

async def _returnable_by_product(order_id: str) -> Dict[str, float]:
    """Kuantitas maksimum yang boleh diretur per produk untuk sebuah order.
    Basis = qty TERKIRIM (Σ outbound wms_tasks.shipped_qty) bila ada tracking
    pengiriman; bila belum ada (0), fallback ke qty TERJUAL (Σ order line quantity).
    Mencegah retur > yang benar-benar keluar/terjual (R1-06)."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "items": 1}) or {}
    sold: Dict[str, float] = {}
    for it in order.get("items", []):
        pid = it.get("product_id")
        if pid:   # KN-B22 — batas dalam SATUAN DASAR (base_quantity bila ada)
            sold[pid] = sold.get(pid, 0.0) + float(it.get("base_quantity") or it.get("quantity", 0) or 0)
    shipped: Dict[str, float] = {}
    async for t in db.wms_tasks.find(
            {"order_id": order_id, "flow_type": "outbound"},
            {"_id": 0, "product_id": 1, "shipped_qty": 1}):
        pid = t.get("product_id")
        if pid:
            shipped[pid] = shipped.get(pid, 0.0) + float(t.get("shipped_qty", 0) or 0)
    returnable: Dict[str, float] = {}
    for pid, sq in sold.items():
        s = round(shipped.get(pid, 0.0), 2)
        returnable[pid] = s if s > 0 else round(sq, 2)
    # Edge: produk yang terkirim tapi tak ada di baris order → batasi ke terkirim.
    for pid, s in shipped.items():
        if pid not in returnable and s > 0:
            returnable[pid] = round(s, 2)
    return returnable


async def _normalize_return_items_to_base(items: List[Dict]) -> List[Dict]:
    """KN-B22 — konversi `quantity_returned` tiap item ke satuan dasar produk; simpan jejak
    kuantitas & unit asli (`quantity_returned_input`, `unit_input`)."""
    from services.roll_service import to_base_qty
    out: List[Dict] = []
    for it in items or []:
        it = dict(it)
        pid = it.get("product_id")
        prod = await db.products.find_one({"id": pid}, {"_id": 0}) if pid else None
        base = (prod or {}).get("base_unit") or "meter"
        unit = (it.get("unit") or base)
        qty = float(it.get("quantity_returned", 0) or 0)
        if prod and unit.lower() != base.lower() and qty > 0:
            it["quantity_returned_input"], it["unit_input"] = qty, unit
            it["quantity_returned"] = round(await to_base_qty(prod, qty, unit), 2)
        it["unit"] = base
        out.append(it)
    return out


async def _already_returned_by_product(order_id: str, exclude_id: str = "") -> Dict[str, float]:
    """Σ quantity_returned per produk dari retur AKTIF (non-rejected) untuk order,
    kecuali dokumen `exclude_id` (dipakai saat re-check approve dokumen itu sendiri)."""
    agg: Dict[str, float] = {}
    async for r in db.sales_returns.find(
            {"order_id": order_id, "status": {"$in": list(RETURN_ACTIVE_STATUSES)}},
            {"_id": 0, "id": 1, "items": 1}):
        if exclude_id and r.get("id") == exclude_id:
            continue
        for it in r.get("items", []):
            pid = it.get("product_id")
            if pid:
                agg[pid] = agg.get(pid, 0.0) + float(it.get("quantity_returned", 0) or 0)
    return agg


async def assert_return_within_limits(order_id: str, items: List[Dict],
                                      exclude_id: str = "") -> None:
    """R1-06 — pastikan (retur sebelumnya + retur ini) per produk TIDAK melebihi
    batas (terkirim bila ada, else terjual). Raise ValueError bila dilanggar."""
    returnable = await _returnable_by_product(order_id)
    already = await _already_returned_by_product(order_id, exclude_id)
    for it in items:
        pid = it.get("product_id")
        req = float(it.get("quantity_returned", 0) or 0)
        if not pid or req <= 0:
            continue
        cap = returnable.get(pid, 0.0)
        prev = already.get(pid, 0.0)
        if prev + req > cap + _RET_EPS:
            name = it.get("product_name", pid)
            remaining = max(round(cap - prev, 2), 0.0)
            raise ValueError(
                f"Retur melebihi batas untuk '{name}': diminta {req:g}, sudah diretur {prev:g}, "
                f"maksimum (terkirim/terjual) {cap:g}. Sisa yang bisa diretur: {remaining:g}."
            )


# ─── ID generator ───────────────────────────────────────────────────────────

async def next_return_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("sales_returns", "number", "SRET-", width=5,
                                 entity_id=entity_id or None, scheme="shared", kind="sret")


async def next_credit_note_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("credit_notes", "number", "CN-", width=5,
                                 entity_id=entity_id or None, scheme="shared", kind="cn_retur")


def _consume_lines(lines: List[List[Any]], qty: float, milik: Iterable[Tuple[str, float]] = ()) -> Tuple[float, Dict[str, Any]]:
    """CX-11 — ambil `qty` dari baris SO produk ini: baris asal rollnya (`milik`) dulu, lalu berurutan. → (nilai neto yang terpakai,
    {"baris": [{line_id, qty}]} untuk barang yang ada di beberapa baris). Qty melebihi sisa baris dinilai dengan harga baris
    asalnya, atau baris terakhir (retur > jual ditolak di hulu)."""
    milik = list(milik)
    value, per = 0.0, {}
    ambil = baris_pesanan.urai([(ln[2], ln[0]) for ln in lines], qty, milik)
    for ln, take in zip(lines, ambil):
        value += take * ln[1]
        ln[0] -= take
        if ln[2] and take > 1e-9:
            per[ln[2]] = round(per.get(ln[2], 0.0) + take, 4)
    left = qty - sum(ambil)
    if left > 1e-9 and lines:
        value += left * next((ln[1] for ln in lines for lid, _q in milik[-1:] if ln[2] == lid), lines[-1][1])
    return value, {"baris": [{"line_id": k, "qty": v} for k, v in per.items()]} if per else {}


async def _post_cn_gl(ret: Dict[str, Any], cn: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """P20 APAR-05 — jurnal nota kredit; gagal → gl_status 'failed' TERLIHAT, settle ulang melanjutkan.
    PK-18 — lewat pintu tahan-gagal `post_durable` (hasil di nota kredit, dicerminkan ke retur); dipakai juga Ulang
    Posting panel (`raise_on_fail=True`)."""
    is_cash = cn.get("settlement") == "cash"
    kas_acc = ""
    if is_cash:   # Kas & Bank 1 — akun kas jurnal refund dari rekening penerima (sub-akun bila PT aktif)
        from services import cash_ledger as _cl
        kas_acc = (await _cl.akun_refund(ret.get("entity_id", ""), cn.get("refund_account_id", ""),
                                         cn.get("refund_account_code", "")))["account_code"]
    jr = await gl_service.post_durable(
        "credit_notes", cn["id"],
        lambda: gl_service.post_sales_return(
            ret, return_net=cn["net_amount"], return_ppn=cn["ppn_amount"], return_cogs=cn["cogs_amount"],
            is_cash=is_cash, settlement=cn.get("settlement", ""),
            cash_account_code=kas_acc,
            ar_part=float(cn.get("ar_applied") or 0) if cn.get("settlement") in ("cash", "store_credit") else 0.0,
            credit_note_number=cn["number"]),
        source_type="sales_return", source_id=ret["id"], raise_on_fail=raise_on_fail)
    if jr["gl_status"] == "failed":
        _log.error("jurnal nota kredit %s gagal: %s", cn.get("number"), jr["gl_error"])
    upd = {"gl_status": jr["gl_status"], "gl_error": jr["gl_error"], "journal_entry_id": jr["journal_entry_id"]}
    await db.sales_returns.update_one({"id": ret["id"]}, {"$set": upd})
    if upd.get("journal_entry_id"):
        await db.cash_transactions.update_many({"ref_type": "sales_return", "ref_id": ret["id"], "journal_entry_id": {"$in": ["", None]}},
                                               {"$set": {"journal_entry_id": upd["journal_entry_id"]}})
    cn.update(upd)
    return cn


#: PK-27 (IV-08) — sumber biaya barang retur pelanggan, dari yang paling tepat ke cadangan.
COST_SOURCES = ("surat_jalan", "rata_surat_jalan", "wac")


async def _shipment_cost_rows(order_id: str, product_id: str) -> List[Dict[str, Any]]:
    """Baris potret biaya `shipments.rolls[]` surat jalan TIDAK batal milik pesanan × produk, urut terbit (lama → baru)."""
    if not order_id:
        return []
    q = {"order_id": order_id, "product_id": product_id, "status": {"$nin": list(gl_service.SHIPMENT_DEAD)}}
    out: List[Dict[str, Any]] = []
    async for sh in db.shipments.find(q, {"_id": 0, "rolls": 1, "created_at": 1}).sort([("created_at", 1)]):
        for r in sh.get("rolls") or []:
            ln = float(r.get("length") or 0)
            uc = r.get("unit_cost")
            ext = r.get("extended_cost")
            if uc is None and ext is not None and ln > 0:
                uc = float(ext) / ln
            ext = float(ext) if ext is not None else float(uc or 0) * ln
            out.append({"roll_id": r.get("roll_id", ""), "length": ln, "unit_cost": float(uc or 0), "extended": ext})
    return out


async def return_unit_cost(ret: Dict[str, Any], item: Dict[str, Any], roll_id: str = "") -> Tuple[float, float, str]:
    """PK-27 (IV-08) — biaya per satuan barang retur pelanggan yang masuk lagi: `(biaya, biaya_dasar, sumber)`.

    1. `surat_jalan` — SEMUA roll yang dikembalikan (`roll_id`, atau `item["roll_ids"]`) ada di potret biaya surat jalan
       tidak batal pesanan itu → rata-rata potret `unit_cost` tertimbang panjang yang dikembalikan (`item["roll_qtys"]`,
       atau panjang potret). Potret terbaru menang bila roll yang sama pernah dikirim dua kali.
    2. `rata_surat_jalan` — baris tanpa `roll_ids`, pesanan punya potret produk itu → Σ `extended_cost` ÷ Σ panjang.
    3. `wac` — selain itu: rata-rata tertimbang produk saat ini (perilaku lama; biaya dasar = `wac_base`).

    `biaya_dasar` (1–2) = `base_unit_cost` dokumen roll asal bila ada dan ≤ biaya roll itu, selain itu = biaya roll itu
    (ditimbang sama dengan biaya). Kondisi `damaged` → biaya 0 (sumber tetap dilaporkan). Roll yang menerima landed cost
    sesudah terkirim tetap dinilai pada potret saat kirim (tambahan itu sudah dibebankan lewat PK-26)."""
    pid = item.get("product_id", "")
    rows = await _shipment_cost_rows(ret.get("order_id", ""), pid)
    rids = [roll_id] if roll_id else [r for r in (item.get("roll_ids") or []) if r]
    pairs: List[Tuple[str, float, float]] = []   # (roll_id, bobot, biaya)
    source = ""
    if rids and rows:
        latest = {r["roll_id"]: r for r in rows if r["roll_id"]}
        if all(r in latest for r in rids):
            qtys = item.get("roll_qtys") or {}
            pairs = [(r, float(qtys.get(r) or 0) or latest[r]["length"], latest[r]["unit_cost"]) for r in rids]
            source = "surat_jalan"
    elif not rids and rows:
        pairs = [(r["roll_id"], r["length"], r["extended"] / r["length"]) for r in rows if r["length"] > 0]
        source = "rata_surat_jalan" if pairs else ""
    tot_w = sum(w for _, w, _ in pairs)
    if source and tot_w > 0:
        docs = {d["id"]: d async for d in db.inventory_rolls.find(
            {"id": {"$in": list({r for r, _, _ in pairs if r})}}, {"_id": 0, "id": 1, "base_unit_cost": 1})}
        cost_sum = base_sum = 0.0
        for rid, w, c in pairs:
            b = float((docs.get(rid) or {}).get("base_unit_cost") or 0)
            cost_sum += w * c
            base_sum += w * (b if 0 < b <= c else c)
        cost, base = round(cost_sum / tot_w, 4), round(base_sum / tot_w, 4)
    else:
        source = "wac"
        w = await costing_service.wac_for_product(pid, entity_id=ret.get("entity_id") or None)
        cost = float(w.get("wac") or 0)
        base = min(float(w.get("wac_base") or cost), cost)
    if item.get("condition", "ok") == "damaged":
        return 0.0, 0.0, source
    return cost, base, source


def cogs_source_of(sources: List[str]) -> str:
    """Sumber HPP balik satu nota kredit: sumber PALING KASAR di antara barisnya (satu baris memakai cadangan →
    nota itu tidak lagi seluruhnya dari potret surat jalan). Kosong bila tidak ada baris yang masuk stok."""
    known = [s for s in sources if s in COST_SOURCES]
    return max(known, key=COST_SOURCES.index) if known else ""


async def _cn_figures(ret: Dict[str, Any], items: List[Dict] = None, post_stock: bool = True) -> Dict[str, Any]:
    """Angka Nota Kredit retur — baris (harga transaksi neto SO asal / nilai diputus Finance), DPP, PPN (rasio efektif
    SO asal), HPP balik ke stok. SATU hitungan untuk penerbitan dan pratinjau keputusan (23 Okt).

    PK-32 (FX-12) — harga per baris dan rasio PPN dari NILAI EFEKTIF pesanan (`amendment_service.effective_order`:
    baris asal + koreksi nota yang sudah terbit), bukan harga asal. `fig["order"]` tetap dokumen pesanan apa adanya
    (sisa tagihan, metode bayar)."""
    from services import harga_berlaku as hb   # G6-C — harga yang sama dengan perkiraan di layar dan pesanan pengganti
    raw_order = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {}
    order = await hb.pesanan_berlaku(raw_order)
    lines_by_pid = hb.baris_berlaku(order)   # CX-11 — [qty_dasar, harga neto, id baris] per BARIS SO
    per_roll = await baris_pesanan.baris_roll(raw_order)   # P2-C — roll dikreditkan dengan harga barisnya sendiri
    # CX-11 — barang yang sudah dikreditkan nota retur lain mengurangi barisnya lebih dulu.
    from services.credit_note_service import barang_diretur
    for ln in await barang_diretur(ret["order_id"]):
        _consume_lines(lines_by_pid.get(ln["product_id"], []), ln["qty"], ln["baris"])

    src_items = items if items is not None else ret.get("items", [])
    lines: List[Dict[str, Any]] = []
    net = 0.0
    cogs = 0.0
    sources: List[str] = []   # PK-27 — sumber biaya baris yang masuk stok
    for item in src_items:
        pid = item.get("product_id")
        qty = float(item.get("quantity_returned", 0) or 0)
        if qty <= 0:
            continue
        isi, tetap = lines_by_pid.get(pid, []), item.get("credit_amount")
        nilai, asal = _consume_lines(isi if tetap is None else [list(b) for b in isi], qty, baris_pesanan.milik_retur(item, per_roll))
        if tetap is not None:   # LN-092 — nilai kompensasi diputus Finance; barang lain di nota ini tetap mendapat barisnya
            nilai = float(tetap)
        line_net = round(nilai, 2)   # barang di luar pesanan asal tidak punya harga: 0
        unit_price = round(line_net / qty, 4)
        net += line_net
        # COGS reversal hanya bila barang benar-benar masuk stok (post_stock) & kondisi bukan rusak.
        if post_stock and item.get("condition", "ok") != "damaged":
            # PK-27 (IV-08) — HPP balik = biaya saat dijual (potret surat jalan), bukan rata-rata produk saat ini.
            unit_cost, _base, src = await return_unit_cost(ret, item)
            cogs += qty * unit_cost
            sources.append(src)
        lines.append({"product_id": pid, "product_name": item.get("product_name", ""),
                      "quantity": round(qty, 2), "unit": item.get("unit") or "",   # satuan dasar (dinormalisasi)
                      "unit_price": unit_price, "line_total": line_net, **asal,
                      "reason": item.get("reason", ""), "condition": item.get("condition", "ok")})

    net = round(net, 2)
    cogs = round(cogs, 2)
    ppn_rate = float(order.get("ppn_rate", 0) or 0)
    eff_frac = hb.rasio_ppn(order)
    has_ppn = eff_frac > 0 and net > 0
    ppn = round(net * eff_frac, 2) if has_ppn else 0.0
    gross = round(net + ppn, 2)

    return {"order": raw_order, "lines": lines, "net": net, "cogs": cogs, "ppn_rate": ppn_rate, "ppn": ppn,
            "gross": gross, "cogs_source": cogs_source_of(sources)}


async def nilai_retur(ret: Dict[str, Any]) -> float:
    """RT-03 (G1-F) — nilai retur yang akan dikembalikan ke pelanggan: nilai Nota Kredit termasuk PPN, dihitung
    `_cn_figures` (rumus yang sama dengan penerbitan dan pratinjau keputusan). Baris retur hanya menyimpan jumlah barang,
    bukan harga. Tidak menulis apa pun. Dokumen tanpa pesanan asal tidak punya harga acuan (dan tidak bisa terbit Nota
    Kredit), jadi nilainya 0 — jangan sampai satu dokumen seperti itu menjatuhkan Meja Kerja."""
    if not ret.get("order_id"):
        return 0.0
    return (await _cn_figures(ret, post_stock=False))["gross"]


def _default_settlement(order: Dict[str, Any]) -> str:
    """Penyelesaian bawaan Nota Kredit: SO tunai → refund kas, SO kredit → pengurang piutang."""
    return "cash" if order_payment_method(order) in NON_AR_METHODS else "ar"


async def _source_bill_split(ret: Dict[str, Any], order: Dict[str, Any], settlement: str, gross: float) -> Tuple[bool, float]:
    """LN-091 / KLR-10 — (berlaku?, nominal) bagian Nota Kredit yang memotong sisa tagihan SO ASAL lebih dulu.
    Hanya SO asal; utang SO lain tidak ikut dipotong — kelebihannya refund/saldo sesuai pilihan customer.
    UAT 23 Okt — Nego "kurangi piutang SO asal" (settlement `nego`) dulu hanya mengkredit GL 1-1200: sisa tagihan SO
    tidak turun, pelanggan tetap ditagih penuh. Kini ikut dipotong seperti `ar`."""
    bill_first = False
    if settlement in ("cash", "store_credit") and gross > 0 and order:
        from services.return_policy_service import return_assumptions
        bill_first = bool((await return_assumptions(ret.get("entity_id", ""))).get("bill_first", True))
    if (settlement in ("ar", "nego") or bill_first) and gross > 0 and order:
        from services.credit_note_service import outstanding_terkirim   # barang yang belum dikirim belum menjadi tagihan
        return True, round(min(gross, await outstanding_terkirim(order)), 2)
    return False, 0.0


def _pesan_galat(exc: Exception, bawaan: str) -> str:
    """Sebab yang bisa dibaca orang: galat aplikasi apa adanya; galat tak terduga (rinciannya di log) → `bawaan`."""
    d = getattr(exc, "detail", "")
    d = d.get("message") if isinstance(d, dict) else d
    return f"{str(d or bawaan).rstrip('. ')}."


async def _nota_retur_utuh(ret: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Nota Kredit hidup penyelesaian per barang retur ini — juga yang terbit tetapi belum sempat dicatat di returnya."""
    if ret.get("credit_note_id"):
        cn = await db.credit_notes.find_one({"id": ret["credit_note_id"], "status": {"$ne": "void"}}, {"_id": 0})
        if cn:
            return cn
    return await db.credit_notes.find_one({"return_id": ret["id"], "settlement_id": {"$exists": False},
                                           "status": {"$ne": "void"}}, {"_id": 0})


async def _tuntaskan_nota(ret: Dict[str, Any], cn: Dict[str, Any], actor: Any, refund_account_id: str = "") -> Dict[str, Any]:
    """G6-C — `credit_note_service.settle`; bila sisa tagihannya sudah lebih kecil dari rencana nota, pembagiannya dihitung
    ulang dulu: kelebihannya mengikuti pilihan nota (tunai / saldo); nota "kurangi piutang" → saldo pelanggan."""
    from services import credit_note_service as cns
    for sisa_coba in (2, 1, 0):
        try:
            return await cns.settle(cn["id"], actor)
        except cns.SisaTagihanBerubah as exc:
            if not sisa_coba:
                raise
            gross = round(float(cn.get("gross_amount") or 0), 2)
            ubah: Dict[str, Any] = {"excess_amount": round(gross - exc.sisa, 2), "bill_scope": "source_order"}
            if cn.get("settlement") in ("ar", "nego"):
                ubah["settlement"] = "store_credit"
            elif cn.get("settlement") == "cash":   # tunai baru muncul: rekeningnya harus sah sebelum apa pun ditulis
                from services import cash_ledger as _cl
                ubah["refund_account_id"] = (await _cl.periksa_rekening(
                    ret.get("entity_id", ""), cn.get("refund_account_id") or refund_account_id,
                    _cl.cash_type_for(cn.get("refund_account_code") or "")))["account_id"]
            cn = await cns.ubah_potongan_retur(cn["id"], exc.sisa, ubah)
    return cn


async def _create_credit_note_and_post_gl(
    ret: Dict[str, Any],
    items: List[Dict] = None,
    post_stock: bool = True,
    settlement_type: str = None,
    refund_account_code: str = "",
    refund_account_id: str = "",
) -> Dict[str, Any]:
    """F3/R1 — buat Credit Note dari sales_return + posting GL reversal (idempotent).

    Parameter (R1):
      items          : subset item yang diselesaikan (partial/reject) — default semua item.
      post_stock     : True → barang kembali ke stok (COGS reversal + roll masuk); False → nego (tanpa gerak stok).
      settlement_type: "cash" (refund tunai) | "ar" (pengurang piutang) | "store_credit" | "nego".
                       None → deteksi dari metode bayar order.

    Nilai retur dari harga efektif baris SO (PK-32: harga asal + koreksi nota yang sudah terbit); HPP dari potret biaya
    surat jalan (PK-27). Retur yang sudah punya nota → langkah nota itu yang belum tuntas diteruskan (aman diulang)."""
    existing = await _nota_retur_utuh(ret)
    if existing:   # G6-C — nota yang terputus di percobaan sebelumnya dituntaskan, bukan hanya dikembalikan
        return await _tuntaskan_nota(ret, existing, ret.get("settled_by") or existing.get("created_by") or "system",
                                     refund_account_id)

    from services import credit_note_service as cns
    fig = await _cn_figures(ret, items, post_stock)
    order, lines, net, cogs = fig["order"], fig["lines"], fig["net"], fig["cogs"]
    ppn_rate, ppn, gross = fig["ppn_rate"], fig["ppn"], fig["gross"]
    eid = ret.get("entity_id", "")

    # Tentukan penyelesaian & flag kas.
    settlement = settlement_type or _default_settlement(order)
    # P20 SALE-05 — nota kredit pengurang piutang juga mengurangi sisa tagihan SO (subledger = GL 1-1200).
    # LN-091 — refund/saldo: tagihan SO asal dipotong DULU (disepakati); kelebihan saja yang direfund/jadi saldo.
    # KLR-10 (owner 2026-10-19): hanya SO asal; utang SO lain TIDAK dipotong — kelebihan = pilihan customer refund/saldo.
    applies, ar_amt = await _source_bill_split(ret, order, settlement, gross)
    extra: Dict[str, Any] = {
        "ppn_rate": ppn_rate, "cogs_source": fig.get("cogs_source", ""),   # PK-27 — surat_jalan | rata_surat_jalan | wac
        "settlement": settlement,   # cash | ar | store_credit | nego
        "refund_account_code": "",
        "outcome": ret.get("outcome", ""), "created_by": ret.get("settled_by") or ret.get("approved_by", "system"),
        "allocation_amount": ar_amt if applies else 0.0}
    if settlement == "cash":
        # Kas & Bank 1 — kode pemilih (jenis kas) + rekening penerima disimpan; akun jurnal ditentukan `_post_cn_gl`
        # lewat `cash_ledger.akun_refund` (sub-akun rekening bila PT sudah memakai akun per rekening).
        from services import cash_ledger as _cl
        ak = await _cl.akun_refund(eid, refund_account_id, refund_account_code)
        extra["refund_account_code"] = ak["kode_pilihan"]
        if refund_account_id:
            extra["refund_account_id"] = refund_account_id
    if applies:
        extra.update({"excess_amount": round(gross - ar_amt, 2), "bill_scope": "source_order", "ar_applied": 0})
    cn_number = await next_credit_note_number(eid)   # KP-T5 — PT dokumen (N1)
    # PK-32 — SATU pembuat nota (`credit_note_service.issue`: batas total nota kredit pesanan, periode) lalu `settle`:
    # alokasi ke pesanan asal (PK-19, `allocate(kind="nota_kredit")`), jurnal retur lewat `_post_cn_gl` (PK-18).
    cn = await cns.issue(
        kind="credit_note", source="sales_return", order=order or {"id": ret["order_id"]}, number=cn_number,
        net=net, ppn=ppn, lines=lines, actor=extra["created_by"], cogs=cogs,
        refs={"return_id": ret["id"], "return_number": ret.get("number", ""),
              "return_type": ret.get("return_type", "retur")}, extra=extra)
    await db.sales_returns.update_one(
        {"id": ret["id"]},
        {"$set": {"credit_note_id": cn["id"], "credit_note_number": cn_number,
                  "credit_note_amount": gross, "updated_at": now_iso()}})
    cn = await _tuntaskan_nota(ret, cn, extra["created_by"], refund_account_id)
    # FASE G-4 / E-9 — TAUTAN DI TITIK LAHIR. Nota kredit retur dulu hanya tertaut
    # lewat backfill `doc_refs_service.backfill()` yang jalan saat seed, jadi nota
    # kredit yang lahir di produksi menjadi **dokumen yatim** sampai seed berikutnya
    # (terbukti memerah INV-REF-01: "credit_note CN-00001 tanpa induk hidup").
    # Nota kredit adalah bagian rantai retur; jejaknya harus hidup sejak detik ia terbit.
    try:
        from services import doc_refs_service as _refs
        if ret.get("order_id"):
            await _refs.safe_link(("credit_note", cn["id"]),
                                  ("sales_order", ret["order_id"]), "corrects",
                                  note="Nota kredit atas retur pesanan ini")
        await _refs.safe_link(("credit_note", cn["id"]),
                              ("sales_return", ret["id"]), "issued_by",
                              note="Diterbitkan oleh retur pelanggan")
    except Exception as exc:  # noqa: BLE001 — jejak, bukan syarat sahnya nota kredit
        _log.warning("tautan nota kredit %s gagal: %s", cn_number, exc)
    return cn


# ─── CREATE ─────────────────────────────────────────────────────────────────

# ─── FASE I — SEBAB KELUHAN (satu validator, dipakai create & ubah) ─────────
async def _resolve_complaint(code: str, entity_id: str) -> Tuple[str, str, Dict[str, Any]]:
    """Validasi kode keluhan ke MASTER, bukan ke daftar di dalam kode.

    Pemilik boleh menambah kode keluhan lewat layar Master Data, jadi kode yang tidak
    dikenal harus ditolak DENGAN kalimat menuntun — bukan tersimpan diam-diam lalu
    muncul mentah di laporan "keluhan tersering". Kosong tetap boleh: sebab keluhan
    sering baru jelas sesudah barang dilihat (lihat `set_complaint`).

    Satu fungsi dipakai DUA pintu (`create_return` & `set_complaint`) dengan sengaja:
    validator yang disalin akan menyimpang, dan pintu yang lebih longgar selalu yang
    dipakai orang.
    """
    want = str(code or "").strip().lower()
    if not want:
        return "", "", {}
    from services import master_registry as _mr
    meta = await _mr.complaint_reason_meta(want, entity_id)
    if not meta:
        aktif = [r["value"] for r in await _mr.active_complaint_reasons(entity_id)]
        raise ValueError(
            f"Alasan keluhan “{want}” tidak dikenal. Pilihan yang berlaku: "
            f"{', '.join(aktif) or '(belum ada — isi Master Data → Alasan Keluhan Retur)'}.")
    if meta.get("active") is False:
        raise ValueError(
            f"Alasan keluhan “{meta.get('label') or want}” sudah dinonaktifkan "
            f"pemilik — pilih alasan yang masih berlaku.")
    return want, str(meta.get("label") or want), meta


async def set_complaint(return_id: str, code: str, note: str,
                        actor: str) -> Dict[str, Any]:
    """Isi/ubah sebab keluhan pada retur yang sudah ada (ber-jejak audit di router)."""
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    want, label, meta = await _resolve_complaint(code, ret.get("entity_id", "") or "")
    from services import return_qc2_ongkir as _ong   # RQC-T6 — penanggung ongkir dipotret ulang selama belum dikunci
    ongkir = await _ong.bearer_patch(ret, want)
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$set": {**ongkir, "complaint_code": want, "complaint_label": label,
                  "complaint_note": str(note or "").strip(),
                  "complaint_needs_inspection": bool(meta.get("needs_inspection")),
                  "complaint_claimable": bool(meta.get("claimable")),
                  "complaint_set_by": actor, "complaint_set_at": now_iso(),
                  "updated_at": now_iso()}})
    await _ong.after_bearer_patch(ret, ongkir)   # RQC-T6 — penanggung berubah → ongkir kiriman berbiaya disesuaikan
    out = await db.sales_returns.find_one({"id": return_id})
    out.pop("_id", None)
    return out


async def create_return(
    order_id: str,
    return_type: str,
    items: List[Dict],
    notes: str,
    entity_id: str,
    created_by: str,
    submit_now: bool = False,
    complaint_code: str = "",
    complaint_note: str = "",
    hangtag_missing: bool = False,
    cut_by_customer: bool = False,
    replacement_proof: bool = False,
    extra: Optional[Dict[str, Any]] = None,
    tanpa_roll: bool = False,
) -> Dict[str, Any]:
    """
    Buat dokumen sales_return.
    items: [{product_id, product_name, quantity_returned, unit, reason, condition}]
    RQC — `flow` dipotret dari `returns.alur_dua_tahap` PT ini; `extra` digabung ke dokumen (mis. `precheck`).
    G6-C — `tanpa_roll`: ada barang lama tanpa nomor roll; perjalanannya tidak bisa dilacak per roll, jadi memakai alur
    lama (uang sesudah QC) walau sakelar dua tahap menyala.
    """
    order = await db.sales_orders.find_one({"id": order_id})
    if not order:
        raise ValueError(f"Pesanan {order_id} tidak ditemukan")

    # F3 — validasi jenis retur (RMA): retur | bs | penggantian | komplain | garansi
    if return_type not in VALID_RETURN_TYPES:
        raise ValueError(
            f"Jenis retur '{return_type}' tidak valid. Pilihan: {', '.join(sorted(VALID_RETURN_TYPES))}")

    # Resolve entity from order bila tidak diberikan
    if not entity_id:
        entity_id = order.get("entity_id", "")
    from services import return_qc2_flow as _qc2, return_qc2_precheck as _rqp   # RQC — penanda alur (pemasangan)
    flow = "" if tanpa_roll else await _qc2.flow_for_new(entity_id)
    if flow:
        _qc2.wajib_roll(items)

    # KN-B22 — SATU satuan untuk retur: kuantitas retur disimpan dalam SATUAN DASAR produk
    # (stok/roll/COGS memakai basis), dan harga nota kredit dihitung per satuan dasar.
    # Item berunit pesanan (yard/roll) dikonversi lewat master UoM — bukan dipakai mentah.
    items = await _normalize_return_items_to_base(items)

    # L08 LN-080 — hanya barang/roll yang benar-benar terkirim lewat SJ; kumulatif ≤ terkirim.
    from services.return_rolls_service import assert_shipped_items, condition_flags_of, normalize_roll_details
    await assert_shipped_items(order_id, items)
    # Detail PER ROLL (alasan/kondisi/checklist) — checklist dokumen = kepala ATAU salah satu roll.
    for it in items:
        normalize_roll_details(it)
    if flow:   # RQC — tanda per roll (form web = dipilih manual); langsung diajukan = gerbang yang sama dengan /submit
        await _rqp.tandai_roll(order_id, items, dari_pemeriksaan=bool((extra or {}).get("precheck")))
        if submit_now:
            await _qc2.gerbang_ajukan({"flow": flow, "entity_id": entity_id, "items": items,
                                        "attachments": (extra or {}).get("attachments") or []})
    _flags = condition_flags_of(items, {"hangtag_missing": hangtag_missing, "cut_by_customer": cut_by_customer,
                                        "replacement_proof": replacement_proof})
    hangtag_missing, cut_by_customer = _flags["hangtag_missing"], _flags["cut_by_customer"]

    number = await next_return_number(entity_id)   # KP-T5 — PT dokumen (N1)
    now = now_iso()
    status = "pending_approval" if submit_now else "draft"

    # ── FASE I — SEBAB keluhan (master `complaint_reasons`) ───────────────────
    complaint, complaint_label, complaint_meta = await _resolve_complaint(
        complaint_code, entity_id)
    from services import return_qc2_ongkir as _ong   # RQC-T6 — penanggung ongkir dipotret dari master alasan (qc2)
    ongkir = {"ongkir_bearer": await _ong.bearer_for(complaint, entity_id)} if flow else {}

    # R0 — snapshot kebijakan retur jual + deadline (auditable; best-effort, tak menggagalkan create).
    policy_snapshot: Dict[str, Any] = {}
    return_deadline = ""
    policy_eligibility: Dict[str, Any] = {}
    try:
        elig = await rps.check_sales_return_eligibility(order, return_type=return_type, on_date=now,
                                                        hangtag_missing=hangtag_missing,
                                                        cut_by_customer=cut_by_customer,
                                                        replacement_proof=replacement_proof, items=items)
        policy_snapshot = elig.get("policy", {}) or {}
        return_deadline = elig.get("deadline", "") or ""
        policy_eligibility = {
            "eligible": elig.get("eligible"),
            "within_window": elig.get("within_window"),
            "blocked": elig.get("blocked"),
            "reference_date": elig.get("reference_date"),
            "window_days": elig.get("window_days"),
            "days_remaining": elig.get("days_remaining"),
            "require_inspection": elig.get("require_inspection"),
            "supplier_linked": elig.get("supplier_linked"),
            "warnings": elig.get("warnings", []),
            # LN-083 — sumber tanggal & keputusan yang belum final ikut tersimpan (auditable).
            "decision": elig.get("decision"),
            "reference_source": elig.get("reference_source"),
            "pending_decisions": elig.get("pending_decisions", []),
            "assumptions": elig.get("assumptions"),
            "evaluated_on": "request_date", "request_date": now,
            "condition_review_required": elig.get("condition_review_required", False),
        }
    except Exception:  # noqa: BLE001 — resolusi policy tak boleh menggagalkan pembuatan retur
        policy_snapshot, return_deadline, policy_eligibility = {}, "", {}

    # R1 — inisialisasi field lifecycle per item (outcome & inspeksi diisi kemudian).
    norm_items: List[Dict[str, Any]] = []
    for it in items:
        d = dict(it)
        d.setdefault("condition", "ok")
        d["settle_outcome"] = ""           # refund|store_credit|nego|reject (diisi saat settle)
        d["settled_qty"] = 0.0
        d["replacement_qty"] = 0.0          # sisa kirim-ulang (penggantian)
        d["inspection"] = {}                # grade/kondisi/disposisi (diisi R2)
        # FASE U — dua satuan: jumlah roll DIHITUNG dari roll yang benar-benar
        # dikembalikan (`roll_ids`), bukan diketik ulang; kalau kosong → None ("—").
        _rolls = await _dual.rolls_of_ids(d.get("roll_ids"))
        d["qty_rolls"] = _rolls if _rolls is not None else (
            None if d.get("qty_rolls") in (None, "") else int(d["qty_rolls"]))
        norm_items.append(d)
    # FASE L — snapshot lini kerja MD di setiap baris + turunan kepala dokumen.
    # Diambil dari baris SO bila ada (retur adalah pembalik dokumen itu), kalau tidak
    # dari master produk. Retur harus jatuh ke papan lini yang sama dengan penjualannya.
    _so_lines = {str((i or {}).get("product_id") or ""): str((i or {}).get("line_code") or "")
                 for i in (order.get("items") or [])}
    for d in norm_items:
        snap = str(_so_lines.get(str(d.get("product_id") or "")) or "").strip().lower()
        if snap:
            d["line_code"] = snap
    from services import line_scope as _lines
    _missing = [d for d in norm_items if not str(d.get("line_code") or "").strip()]
    if _missing:
        await _lines.stamp_items_from_db(db, _missing)
    line_codes = _lines.codes_from_items(norm_items)

    doc = {
        "id":           new_id("sret"),
        "number":       number,
        "order_id":     order_id,
        "order_number": order.get("number", order_id),
        "customer_id":  order.get("customer_id"),
        "customer_name":order.get("customer_name", ""),
        "entity_id":    entity_id,
        "return_type":  return_type,    # retur | bs | penggantian | komplain | garansi
        "status":       status,
        **({"flow": flow} if flow else {}),   # RQC — retur lama: tanpa field (M1)
        # Cek UI UAT v3 (S14) — "langsung ajukan" dulu tanpa jejak pengajuan: riwayat memakai updated_at yang berubah tiap aksi.
        **({"submitted_at": now_iso(), "submitted_by": created_by} if submit_now else {}),
        "items":        norm_items,
        "line_codes":   line_codes,     # FASE L — turunan baris (chip penyaring lini)
        "notes":        notes,
        "attachments":  [],
        "stock_adjusted": False,
        # ── R0 — Return Policy snapshot & deadline ──
        "policy_snapshot":    policy_snapshot,
        "return_deadline":    return_deadline,
        "policy_eligibility": policy_eligibility,
        "condition_flags": {"hangtag_missing": bool(hangtag_missing), "cut_by_customer": bool(cut_by_customer),
                            "replacement_proof": bool(replacement_proof)},
        # ── R1 — State machine + outcome ──
        "outcome":            "",         # refund|store_credit|nego|reject (final saat settle)
        "inspection_status":  "pending",  # pending|in_progress|done
        "inspection":         {},         # ringkasan hasil inspeksi (R2)
        "settlement":         {},         # ringkasan finansial saat settle
        # ── FASE I — SEBAB keluhan + PERJALANAN retur (lembar pemilik) ──────
        # Label ikut di-snapshot supaya dokumen tetap terbaca kalau kelak baris
        # master diganti nama — sama seperti snapshot lini & satuan di FASE L/U.
        "complaint_code":  complaint,
        "complaint_label": complaint_label,
        "complaint_note":  str(complaint_note or "").strip(),
        "complaint_needs_inspection": bool(complaint_meta.get("needs_inspection")),
        "complaint_claimable":        bool(complaint_meta.get("claimable")),
        # Milestone: kosong = BELUM terjadi (bukan nol/tanggal palsu). Layar
        # menampilkan garis waktu dari empat field ini + `inspect_done_at`.
        "shipped_to_store_at":    "",
        "shipped_to_customer_at": "",
        "goods_arrived_at":       "",
        "milestones":             [],     # jejak siapa menandai apa, kapan
        # SPK Inspeksi (`inspections`) yang memeriksa retur ini — satu dokumen,
        # ditulis `inspection_service` supaya jejaknya dua arah.
        "inspection_id":     "",
        "inspection_number": "",
        "inspect_done_at":   "",
        "created_by":   created_by,
        "approved_by":  None,
        "approved_at":  None,
        "inspected_by": None,
        "inspected_at": None,
        "settled_by":   None,
        "settled_at":   None,
        "rejected_by":  None,
        "rejected_at":  None,
        "reject_reason":None,
        "created_at":   now,
        "updated_at":   now,
        **ongkir,          # RQC-T6
        **(extra or {}),   # RQC
    }
    await db.sales_returns.insert_one(doc)
    doc.pop("_id", None)
    if flow:   # RQC-T3 — tahap barang awal ditulis penulis tunggalnya (invarian INV-RQC-01 berlaku sejak lahir)
        doc["goods_stage"] = await _qc2.refresh_goods_stage(doc["id"])
    # FASE G-4 — retur menaut ke pesanan yang dibaliknya (dua arah).
    from services import doc_refs_service as _refs
    if doc.get("order_id"):
        await _refs.safe_link(("sales_return", doc["id"]), ("sales_order", doc["order_id"]),
                              "reverses", note="retur atas pesanan")
    return doc


# ─── FASE I — PERJALANAN RETUR (milestone lembar pemilik) ────────────────────
# Lembar kerja pemilik menandai empat saat: SJ Kirim Toko → Kirim ke Cust →
# Barang Sampai → Inspect selesai. Tiga yang pertama ditandai manusia (di sini),
# yang keempat DITURUNKAN dari dokumen inspeksi (`attach_inspection`/`mark_inspected`)
# supaya tidak ada dua tanggal "inspeksi selesai" yang bisa berbeda.
RETURN_MILESTONES: Dict[str, Tuple[str, str]] = {
    # 23 Okt — label dibuat jelas (dulu "SJ Kirim Toko"): saat barang retur dikirim/dijemput dari pelanggan.
    "shipped_to_store":    ("shipped_to_store_at",    "Barang dikirim/dijemput dari pelanggan"),
    "shipped_to_customer": ("shipped_to_customer_at", "Kirim ke pelanggan"),
    "goods_arrived":       ("goods_arrived_at",       "Barang sampai"),
}


async def mark_milestone(return_id: str, milestone: str, actor: str,
                         at: str = "", note: str = "") -> Dict[str, Any]:
    """Tandai satu saat perjalanan retur. Idempotent-aman & selalu ber-jejak.

    Aturan yang dijaga di sini (bukan di layar):
      * kode milestone harus dikenal — salah ketik tidak boleh menciptakan field baru
        yang tak pernah dibaca layar mana pun;
      * **tanggal masa depan ditolak** — penanda perjalanan adalah catatan, bukan
        rencana. Ini yang membuat "Barang Sampai" bisa dipercaya sebagai bukti;
      * "Barang sampai" menuntut salah satu pengiriman sudah ditandai — barang tidak
        bisa sampai sebelum pernah dikirim, dan urutan itulah yang membuat garis
        waktu bisa dibaca sebagai cerita;
      * menandai ULANG diperbolehkan (koreksi salah tanggal itu wajar) tetapi
        tanggal lama TIDAK hilang: setiap penandaan menambah baris `milestones[]`.
    """
    key = str(milestone or "").strip().lower()
    if key not in RETURN_MILESTONES:
        raise ValueError(
            f"Penanda perjalanan “{milestone}” tidak dikenal. Pilihan: "
            f"{', '.join(RETURN_MILESTONES)}.")
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")

    field, label = RETURN_MILESTONES[key]
    stamp = str(at or "").strip() or now_iso()
    if _tanggal_masa_depan(stamp):
        raise ValueError(
            f"Tanggal “{label}” tidak boleh di masa depan — penanda perjalanan adalah "
            f"catatan kejadian, bukan rencana.")
    # L08 LN-081 — kedatangan retur hanya dari jalur MASUK; "Kirim ke pelanggan" adalah
    # pengiriman pengganti (jalur keluar) dan tidak bisa menjadi bukti barang retur sampai.
    if key == "goods_arrived" and not (ret.get("shipped_to_store_at") or ret.get("journey_events")):
        raise ValueError(
            "Catat barang dikirim/dijemput atau scan terima barang dulu — barang retur tidak bisa "
            "“sampai” sebelum pernah dikirim balik. Pengiriman pengganti ke pelanggan tidak dihitung.")

    # L09 LN-090-T01 — pengganti tidak boleh dikirim final sebelum barang retur selesai QC.
    if key == "shipped_to_customer" and ret.get("status") not in (
            "inspected", "refund_settled", "credit_settled", "nego_settled", "settled"):
        raise ValueError(
            "Pengganti belum boleh dikirim ke pelanggan — barang retur harus diterima dan "
            "selesai QC lebih dulu (retur ditolak/batal tidak punya pengganti).")

    entry = {"id": new_id("rmst"), "milestone": key, "label": label, "at": stamp,
             "by": actor, "note": str(note or "").strip(),
             "replaced": str(ret.get(field) or ""), "recorded_at": now_iso()}
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$set": {field: stamp, "updated_at": now_iso()},
         "$push": {"milestones": entry}})
    out = await db.sales_returns.find_one({"id": return_id})
    out.pop("_id", None)
    return out


# 23 Okt (permintaan pemilik) — tahap "PENGEMBALIAN BARANG" antara ACC dan QC: BAGAIMANA barang kembali (dijemput
# armada KN / dikirim pelanggan via ekspedisi + resi / diantar pelanggan) dan KAPAN. Penerimaan per roll tetap lewat
# scan gudang (`return_journey_service.scan`) — tanggal "Barang sampai" diisi oleh scan itu.
RETURN_SHIPMENT_METHODS: Dict[str, str] = {
    "pickup_fleet": "Dijemput armada KN",
    "customer_courier": "Dikirim pelanggan via ekspedisi",
    "customer_dropoff": "Diantar sendiri oleh pelanggan",
}


async def record_return_shipment(return_id: str, payload: Dict[str, Any], actor: str) -> Dict[str, Any]:
    """Catat cara & waktu barang retur kembali. `shipped` = barang SUDAH dikirim/dijemput (menandai tonggak
    "dikirim/dijemput"); tanpa itu = rencana (mis. jadwal jemput)."""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    if ret.get("status") not in (st.APPROVED, st.INSPECTING):
        raise ValueError("Pengembalian barang dicatat sesudah retur disetujui dan sebelum QC selesai.")
    method = str(payload.get("method") or "").strip()
    if method not in RETURN_SHIPMENT_METHODS:
        raise ValueError("Pilih cara barang kembali: " + ", ".join(RETURN_SHIPMENT_METHODS.values()) + ".")
    clean = lambda k, n=120: str(payload.get(k) or "").strip()[:n]  # noqa: E731
    courier, tracking = clean("courier"), clean("tracking_no", 60)
    if method == "customer_courier" and not (courier and tracking):
        raise ValueError("Ekspedisi pelanggan: isi nama ekspedisi & nomor resi supaya gudang bisa melacak barangnya.")
    shipped = bool(payload.get("shipped"))
    when = clean("shipped_at", 40) or (now_iso() if shipped else "")
    if shipped and _tanggal_masa_depan(when):
        raise ValueError("Tanggal dikirim/dijemput tidak boleh di masa depan — isi jadwal jemput sebagai rencana.")
    rec = {"method": method, "method_label": RETURN_SHIPMENT_METHODS[method], "courier": courier,
           "tracking_no": tracking, "driver": clean("driver"), "vehicle": clean("vehicle", 40),
           "scheduled_at": clean("scheduled_at", 40), "shipped": shipped, "shipped_at": when if shipped else "",
           "note": clean("note", 300), "recorded_by": actor, "recorded_at": now_iso()}
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$set": {"return_shipment": rec, "updated_at": now_iso()},
         "$push": {"return_shipment_history": rec}})
    if shipped:
        detail = " · ".join(x for x in (rec["method_label"], courier, tracking and f"resi {tracking}",
                                         rec["driver"], rec["vehicle"]) if x)
        return await mark_milestone(return_id, "shipped_to_store", actor, at=when, note=detail)
    out = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    return out


async def attach_inspection(return_id: str, inspection_id: str,
                            inspection_number: str) -> None:
    """Catat SPK Inspeksi yang memeriksa retur ini (dipanggil `inspection_service`).

    Ditulis dari SATU sisi saja (service inspeksi) supaya tidak ada dua penulis untuk
    fakta yang sama. Jejak dokumen dua arah tetap ada lewat `doc_refs_service`.
    """
    if not (return_id and inspection_id):
        return
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$set": {"inspection_id": inspection_id,
                  "inspection_number": inspection_number,
                  "updated_at": now_iso()}})


async def mark_inspected_by_document(return_id: str, at: str = "") -> None:
    """`inspect_done_at` DITURUNKAN dari dokumen inspeksi yang ditutup.

    Sengaja tidak ada endpoint manual untuk field ini: dua tanggal "inspeksi selesai"
    yang bisa berbeda adalah kelas bug yang paling sering menipu di repo ini.
    """
    if not return_id:
        return
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$set": {"inspect_done_at": str(at or "") or now_iso(),
                  "updated_at": now_iso()}})


async def unmark_inspected_by_document(return_id: str, reason: str = "") -> None:
    """IX-09 — dokumen inspeksi dibuka kembali: tonggak selesai dikosongkan, riwayat lama disimpan."""
    if not return_id:
        return
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "inspect_done_at": 1})
    if not ret or not ret.get("inspect_done_at"):
        return
    await db.sales_returns.update_one(
        {"id": return_id},
        {"$set": {"inspect_done_at": "", "updated_at": now_iso()},
         "$push": {"inspect_reopen_history": {"previous_done_at": ret["inspect_done_at"],
                                              "reason": reason, "at": now_iso()}}})


# ─── R1 — APPROVE (manager) : pending_approval → approved ───────────────────

async def approve_return(return_id: str, approved_by: str, notes: str = "") -> Dict[str, Any]:
    """Manager approve retur jual (R1). TIDAK menyesuaikan stok/finance di sini —
    stok & Credit Note dilakukan saat **settle** setelah inspeksi (R2/R5).
    Transisi: pending_approval → approved."""
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    st.assert_transition(ret["status"], st.APPROVED)
    # R1-06 — re-check batas saat approve (defense-in-depth).
    await assert_return_within_limits(ret["order_id"], ret.get("items", []), exclude_id=ret["id"])
    now = now_iso()
    # FIX-6 — CAS status asal + jejak status_history (dulu tulis `{id}` saja).
    ret = await _srt.transition(return_id, ret["status"], st.APPROVED, actor_name=approved_by, note=notes,
                                action="approve", set_fields={"approved_by": approved_by, "approved_at": now,
                                                              "approval_notes": notes})
    if not ret:
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang lalu ulangi.")
    return ret


# ─── R1 — INSPECT : approved → inspecting → inspected ────────────────────────

async def start_inspection(return_id: str, actor: str) -> Dict[str, Any]:
    """Mulai inspeksi (WAJIB — keputusan #3). Transisi: approved → inspecting.
    Detail grading 4-point diisi di R2 via complete_inspection."""
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    st.assert_transition(ret["status"], st.INSPECTING)
    _journey.assert_ready_for_qc(ret)          # F-12 — QC tidak mendahului penerimaan barang
    now = now_iso()
    ret = await _srt.transition(return_id, ret["status"], st.INSPECTING, actor_name=actor, action="inspect_start",
                                set_fields={"inspection_status": "in_progress", "inspection_started_by": actor,
                                            "inspection_started_at": now})
    if not ret:
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang lalu ulangi.")
    return ret


async def complete_inspection(return_id: str, actor: str,
                              inspections: List[Dict] = None, notes: str = "") -> Dict[str, Any]:
    """Selesaikan inspeksi (R2 — unified 4-point). Transisi: inspecting → inspected.

    `inspections`: [{index|product_id, defects[{point_value,count}], grade?, condition,
                     disposition, recommended_outcome?, accepted_qty, gsm_actual, width_actual}].
    Bila `defects` diisi → grade dihitung via engine 4-point (reuse qc_inspection_service);
    kalau tidak, pakai `grade` manual. `recommended_outcome` diturunkan dari grade (bisa dioverride)."""
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    st.assert_transition(ret["status"], st.INSPECTED)
    _journey.assert_ready_for_qc(ret)          # F-12 — roll dikirim ulang di tengah QC ditolak juga
    inspections = inspections or []
    th = await qc.grade_thresholds(ret.get("entity_id"))
    by_idx: Dict[int, Dict] = {}
    by_pid: Dict[str, Dict] = {}
    for insp in inspections:
        if insp.get("index", -1) is not None and int(insp.get("index", -1)) >= 0:
            by_idx[int(insp["index"])] = insp
        if insp.get("product_id"):
            by_pid[insp["product_id"]] = insp

    items = ret.get("items", [])
    grades: List[str] = []
    total_points = 0.0
    for i, it in enumerate(items):
        insp = by_idx.get(i) or by_pid.get(it.get("product_id")) or {}
        if not insp:
            continue
        defects = insp.get("defects") or []
        norm_defects = [{"point_value": int(d.get("point_value", 0) or 0),
                         "count": int(d.get("count", 0) or 0), "note": d.get("note", "")}
                        for d in defects if int(d.get("point_value", 0) or 0) in qc.VALID_POINTS
                        and int(d.get("count", 0) or 0) > 0]
        points = qc.compute_points(norm_defects) if norm_defects else 0.0
        # Trial 22 Okt (F5, keputusan pemilik) — grade diisi petugas QC dari total poin; sistem hanya mengisi bila
        # `qc.grade_from_points` dinyalakan. Dulu grade selalu dihitung otomatis dari poin.
        user_grade = str(insp.get("grade") or "").strip()
        if user_grade:
            from services import grade_service as _gs
            grade = _gs.normalize_or_raise(user_grade, "Grade QC retur")
        elif await qc.grade_auto(ret.get("entity_id")):
            grade = qc.grade_from_points(points, th) if norm_defects else "A"
        else:
            raise ValueError(f"Pilih grade untuk {it.get('product_name') or it.get('product_id')} — grade ditentukan "
                             f"petugas QC dari total poin ({points:g} poin); sistem tidak mengisi grade otomatis.")
        condition = insp.get("condition", it.get("condition", "ok"))
        rec = insp.get("recommended_outcome") or _recommend_outcome(grade, condition)
        it["condition"] = condition
        it["inspection"] = {
            "points": points, "grade": grade, "defects": norm_defects,
            "condition": condition, "disposition": insp.get("disposition", ""),
            "recommended_outcome": rec,
            "accepted_qty": round(float(insp.get("accepted_qty", it.get("quantity_returned", 0)) or 0), 2),
            "gsm_actual": insp.get("gsm_actual"), "width_actual": insp.get("width_actual"),
            # L08 LN-082 — qty aktual hasil ukur per roll (hanya roll yang diklaim item ini).
            "roll_actuals": {k: round(float(v), 2) for k, v in (insp.get("roll_actuals") or {}).items()
                             if k in (it.get("roll_ids") or []) and float(v or 0) >= 0},
            # 23 Okt — hasil QC PER ROLL dari SPK (grade, poin, cacat, kondisi) — dipakai restock karantina.
            "roll_results": {k: v for k, v in (insp.get("roll_results") or {}).items() if k in (it.get("roll_ids") or [])},
            "source": insp.get("source", "form"), "inspection_number": insp.get("inspection_number", ""),
            "thresholds": th, "notes": insp.get("note", insp.get("notes", "")),
            "inspected_by": actor, "inspected_at": now_iso(),
        }
        grades.append(grade)
        total_points += points

    now = now_iso()
    # Grade & rekomendasi ringkas dokumen = terburuk (paling berisiko) dari semua item.
    worst_grade = "C" if "C" in grades else ("B" if "B" in grades else ("A" if grades else ""))
    worst_cond = "damaged" if any((it.get("condition") == "damaged") for it in items) else "ok"
    summary = {
        "grades": grades, "worst_grade": worst_grade, "total_points": round(total_points, 2),
        "recommended_outcome": _recommend_outcome(worst_grade, worst_cond) if grades else "",
        "thresholds": th, "notes": notes, "inspected_by": actor, "inspected_at": now,
    }
    if not await _srt.transition(return_id, ret["status"], st.INSPECTED, actor_name=actor, action="inspect_complete",
                                 set_fields={"inspection_status": "done", "items": items, "inspection": summary,
                                             "inspected_by": actor, "inspected_at": now}):
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang lalu ulangi.")
    # FIX-3a (B2a FLW-IN-09) — inspeksi retur lewat FORM retur: SPK QC retur yang lahir otomatis (belum diisi) ditutup,
    # tidak menggantung `draft` sesudah retur selesai (dua jalur inspeksi retur tidak lagi tidak sinkron).
    await _close_return_spk(return_id, actor, "Retur sudah diinspeksi lewat form retur")
    ret = await db.sales_returns.find_one({"id": return_id})
    ret.pop("_id", None)
    return ret


async def _close_return_spk(return_id: str, actor: str, reason: str) -> None:
    """Best-effort: SPK QC retur yang belum ada baris diperiksa → ditutup ber-alasan (jejak di SPK)."""
    try:
        from services import inspection_service as _ins
        await _ins.close_unneeded_return_spk(return_id, {"name": actor or "Sistem"}, reason)
    except Exception as exc:  # noqa: BLE001 — penutupan SPK tidak boleh menggagalkan dokumen retur
        _log.warning("[return] SPK retur %s tidak ditutup: %s", return_id, exc)


async def route_released_return_rolls(roll_ids: List[str], ret: Dict[str, Any], actor: str) -> Dict[str, Any]:
    """FIX-3a (B2a FLW-IN-09, keputusan koordinator D6) — roll retur yang LEPAS karantina diarahkan sesuai GRADE:
    grade B/BS/C yang diterima aturan gudang retur tetap di Gedung Retur (tahap `stored`); grade lain (A) atau yang
    ditolak aturan gudang tempatnya → DRAF Putaway Order otomatis ke gudang simpan di lokasi yang sama.
    Dulu roll grade A tertinggal di Gedung Retur (aturan grade B/BS/C tidak dicek) dan tanpa draf PA."""
    from services import placement_rules as _pr
    from services import warehouse_profile_service as _whp
    from services.rfid_print_service import set_journey
    stay, move = [], []
    rolls = await db.inventory_rolls.find({"id": {"$in": [r for r in roll_ids if r]}, "status": "available"},
                                          {"_id": 0}).to_list(500)
    whs: Dict[str, Dict[str, Any]] = {}
    for r in rolls:
        wid = r.get("warehouse_id") or ""
        if wid not in whs:
            whs[wid] = await db.warehouses.find_one({"id": wid}, {"_id": 0}) or {}
        wh = whs[wid]
        prod = await db.products.find_one({"id": r.get("product_id")}, {"_id": 0}) or {}
        ok_here = not await _pr.warehouse_violations(wh, r, prod)
        grade = str(r.get("grade") or "A").upper()
        if ok_here and (_whp.has_role(wh, *_whp.STORAGE_ROLES)
                        or (_whp.has_role(wh, "return") and grade in ("B", "BS", "C"))):
            stay.append(r["id"])
        else:
            move.append(r["id"])
    if stay:
        await set_journey(stay, "stored", {"return_routed": "stay"}, only_from=["received_transit", "label_verified",
                                                                                 "tag_printed", "tag_verified"])
    draft: Dict[str, Any] = {}
    if move:
        from services import inbound_qc_common as _iqc
        await set_journey(move, "received_transit", {"return_routed": "putaway"},
                          only_from=["received_transit", "label_verified", "tag_printed", "tag_verified", "stored"])
        draft = await _iqc.auto_draft_after_release(
            move, {"type": "return_release", "id": ret.get("id", ""), "number": ret.get("number", "")}, actor)
    return {"stay": len(stay), "putaway": len(move), "putaway_draft": draft}


_COND_RANK = {"ok": 0, "minor": 1, "damaged": 2}


async def mark_inspecting(return_id: str, actor: str) -> None:
    """23 Okt — SPK QC per roll: retur masuk `inspecting` saat roll PERTAMA diperiksa. Gerbang penerimaan dicek
    PER ROLL di SPK (`return_journey_service.roll_not_ready_for_qc`); penutupan (`complete_inspection`) tetap
    menuntut SEMUA roll sudah diterima (F-12)."""
    now = now_iso()
    await _srt.transition(return_id, st.APPROVED, st.INSPECTING, actor_name=actor, action="inspect_start",
                          set_fields={"inspection_status": "in_progress", "inspection_started_by": actor,
                                      "inspection_started_at": now})


async def complete_inspection_from_spk(return_id: str, lines: List[Dict[str, Any]], actor: str,
                                       notes: str = "") -> Dict[str, Any]:
    """23 Okt (permintaan pemilik) — QC retur lewat SPK `return_customer`: baris SPK per roll → hasil retur.

    Per barang: grade = grade TERBURUK roll-nya (urutan master grade), kondisi terburuk, cacat digabung, qty aktual per
    roll (`roll_actuals`) & hasil lengkap per roll (`roll_results`, dipakai restock agar grade roll sesuai QC-nya).
    Transisi lewat jalur resmi (`start_inspection` bila masih disetujui → `complete_inspection`)."""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    if ret["status"] == st.APPROVED:
        await mark_inspecting(return_id, actor)
    rank = {g["value"]: i for i, g in enumerate(_dr.GRADES)}
    by_roll = {ln["roll_id"]: ln for ln in lines if ln.get("roll_id")}
    by_idx = {int(ln["return_item_index"]): ln for ln in lines
              if not ln.get("roll_id") and ln.get("return_item_index") is not None}
    inspections: List[Dict[str, Any]] = []
    for i, it in enumerate(ret.get("items") or []):
        rids = it.get("roll_ids") or []
        if not rids:
            ln = by_idx.get(i)
            if not ln or not ln.get("grade_after"):
                raise ValueError(f"Baris {it.get('product_name') or i + 1} belum diperiksa di SPK.")
            inspections.append({"index": i, "grade": ln["grade_after"], "defects": ln.get("defects") or [],
                                "condition": ln.get("condition") or it.get("condition", "ok"),
                                "accepted_qty": ln.get("actual_qty", it.get("quantity_returned", 0)),
                                "note": ln.get("qc_remark") or ln.get("remark") or "", "source": "spk"})
            continue
        missing = [r for r in rids if not (by_roll.get(r) or {}).get("grade_after")]
        if missing:
            raise ValueError(f"{len(missing)} roll {it.get('product_name') or ''} belum diperiksa di SPK.")
        results = {}
        for r in rids:
            ln = by_roll[r]
            results[r] = {"roll_no": ln.get("roll_no", ""), "grade": ln["grade_after"],
                          "points": float(ln.get("points_snapshot") or 0), "defects": ln.get("defects") or [],
                          "condition": ln.get("condition") or "ok",
                          "actual_qty": round(float(ln.get("actual_qty") if ln.get("actual_qty") is not None
                                                    else ln.get("quantity") or 0), 2),
                          "gsm_actual": ln.get("gsm_actual"), "width_actual": ln.get("width_actual"),
                          "note": ln.get("qc_remark") or ln.get("remark") or "",
                          "inspected_by": ln.get("qc_by") or ln.get("inspected_by", ""),
                          "inspected_at": ln.get("qc_at") or ln.get("inspected_at", "")}
        worst = max((v["grade"] for v in results.values()), key=lambda g: rank.get(g, len(rank)))
        cond = max((v["condition"] for v in results.values()), key=lambda c: _COND_RANK.get(c, 0))
        inspections.append({
            "index": i, "grade": worst, "condition": cond,
            "defects": [d for v in results.values() for d in v["defects"]],
            "accepted_qty": round(sum(v["actual_qty"] for v in results.values()), 2),
            "roll_actuals": {r: v["actual_qty"] for r, v in results.items()},
            "roll_results": results, "source": "spk",
            "note": "; ".join(f"{v['roll_no']}: {v['note']}" for v in results.values() if v["note"])})
    spk = await db.inspections.find_one({"kind": "return_customer", "ref_doc_id": return_id},
                                        {"_id": 0, "number": 1}, sort=[("created_at", -1)])
    for x in inspections:
        x["inspection_number"] = (spk or {}).get("number", "")
    return await complete_inspection(return_id, actor, inspections=inspections, notes=notes)


# ─── R1 — SETTLE : inspected → refund/credit/nego settled ───────────────────

async def _source_roll_provenance(order_id: str, product_id: str) -> Dict[str, Any]:
    """E9.5 — jejak ASAL barang yang dulu dikirim ke pelanggan untuk baris ini.

    CACAT YANG DITUTUP: roll hasil retur pelanggan dibuat TANPA `supplier_id`,
    `po_id`, `po_number`, `supplier_invoice_no`. Akibatnya begitu barang itu kembali
    ke badan usaha pemasok internalnya, badan usaha itu **tidak bisa menemukannya**
    sebagai kandidat retur ke supplier aslinya (`build_returnable_rolls` menyaring
    per supplier/PO) — jejak "kain ini dulu dibeli dari Toba Craft lewat PO-00005"
    hilang begitu saja. Silsilah LOT memang tersimpan, tetapi jalur retur beli
    membaca FIELD ROLL, bukan silsilah lot.

    Juga diwarisi: penanda bahwa barangnya berasal dari **pembelian internal**
    (`cost_basis.interco_purchase`) — inilah yang membuat rambu E9.3 bisa berbunyi.

    Dan **riwayat perolehan** (`acquired_history[]`) ikut diwarisi. Roll retur adalah
    roll BARU, jadi tanpa pewarisan ini rantai perolehannya mulai dari nol: satu-satunya
    catatan yang tersisa adalah "via: return". Padahal pertanyaan manusianya justru
    "kain ini dulu masuk lewat GRN/PO mana?" — dan dua pembaca nyata menjawabnya dari
    riwayat itu (`purchase_return_service.build_returnable_rolls` &
    `routers/product_traceability`, yang mencari `acquired_history.ref_id`/`.po_id`).
    """
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "reserved_ref.type": "sales_order",
         "product_id": product_id}, {"_id": 0}).to_list(1000)
    # Roll yang benar-benar berjalan ke pelanggan lebih dipercaya daripada sisa reservasi.
    rolls.sort(key=lambda r: (0 if r.get("shipped_at") else 1,
                              str(r.get("shipped_at") or r.get("updated_at") or "")),
               reverse=False)
    prov: Dict[str, Any] = {}
    src_ids: List[str] = []
    hist: List[Dict[str, Any]] = []
    seen: set = set()
    for r in rolls:
        src_ids.append(r.get("id", ""))
        for fld in ("supplier_id", "supplier_name", "po_id", "po_number",
                    "supplier_invoice_no", "received_date", "dye_lot", "supplier_lot"):
            if not prov.get(fld) and r.get(fld):
                prov[fld] = r[fld]
        cb = r.get("cost_basis") or {}
        if cb.get("source") == "interco_purchase" and not prov.get("origin_interco_pair_id"):
            prov["origin_interco_pair_id"] = cb.get("interco_pair_id", "")
            prov["origin_interco_number"] = cb.get("interco_number", "")
        # PO bisa hanya tercatat di `acquired`/`acquired_history` (mis. roll hasil GRN
        # yang sudah berpindah kepemilikan). `via` penerimaan gudang bernilai
        # **"inbound"** (lihat `inbound_receiving`); daftar lama hanya menyebut
        # grn/goods_receipt/purchase sehingga cadangan ini tak pernah berbunyi.
        for acq in list(r.get("acquired_history") or []) + [r.get("acquired") or {}]:
            if not acq.get("via"):
                continue
            if (acq.get("via") in ("inbound", "grn", "goods_receipt", "purchase")
                    and not prov.get("po_id")):
                prov["po_id"] = acq.get("po_id") or acq.get("ref_id") or ""
            key = (acq.get("via"), acq.get("ref_id", ""), acq.get("date", ""))
            if key in seen:
                continue
            seen.add(key)
            # Nama singkat saja (E5.3): jejak boleh dibaca, identitas teknis badan
            # usaha lawan tidak boleh ikut menempel di dokumen roll.
            _own_name = acq.get("owner_entity_name") or await _mlabel.short_name_of(
                acq.get("owner_entity_id") or r.get("owner_entity_id", ""))
            hist.append({**{k: v for k, v in acq.items() if k != "owner_entity_id"},
                         "owner_entity_name": _own_name,
                         "inherited_from_roll_id": r.get("id", ""),
                         "inherited_at": now_iso()})
    if src_ids:
        prov["source_roll_ids"] = src_ids[:50]
    if hist:
        # Urut kronologis; batas 20 langkah sama dengan `execute_ownership_transfer`.
        hist.sort(key=lambda h: str(h.get("date") or ""))
        prov["acquired_history"] = hist[-20:]
    return prov


async def _restock_returned_items(ret: Dict[str, Any], items: List[Dict], now: str,
                                  warehouse_id: str = "", owner_entity_id: str = "",
                                  cost_override: Optional[Tuple[float, float]] = None, only_intake: str = "",
                                  penyelesaian: str = "") -> None:
    """R2 — buat rolls masuk **QUARANTINE** (bukan langsung available) + movement + rebuild.
    Roll retur harus disetujui/di-release dulu (keputusan #4). Grade dari hasil inspeksi.
    R3 — `warehouse_id` (lokasi fisik) & `owner_entity_id` (kepemilikan) TERPISAH (SSOT).
      Default bila kosong: warehouse=outbound SO, owner=entity dokumen retur.
    Idempotent via flag ret.stock_adjusted (dicek pemanggil); G6-C — juga bila servernya mati di tengah langkah ini: roll
    yang sudah masuk dipakai lagi dan mutasinya ber-id tetap per `penyelesaian`."""
    from services import return_intake_service as _intake
    if not warehouse_id:   # L08 LN-081 — lokasi fisik hasil scan perjalanan
        from services.return_journey_service import physical_warehouse
        warehouse_id = next((w for it in items for r in (it.get("roll_ids") or [])
                             if (w := physical_warehouse(ret, r))), "")
    warehouse_id = warehouse_id or await _resolve_return_warehouse(ret["order_id"])
    owner_entity_id = owner_entity_id or ret["entity_id"]
    combos: set = set()
    for _ke, item in enumerate(items):
        qty = float(item.get("quantity_returned", 0) or 0)
        if qty <= 0:
            continue
        product_id = item["product_id"]
        condition = item.get("condition", "ok")
        insp = item.get("inspection") or {}
        grade = insp.get("grade") or item.get("grade") or "A"
        # R2/R5 — nilai roll = biaya HPP balik nota kredit (0 bila damaged) agar subledger persediaan rekonsiliasi
        #   dengan GL 1-1300 (anti INV-GL-DRIFT). PK-27 (IV-08) — biaya = potret surat jalan saat dijual
        #   (`return_unit_cost`, fungsi yang sama dengan `_cn_figures`), cadangan rata-rata produk.
        # R5.5 — simpan pecahan basis: unit_cost = biaya penuh (base+landed), base_unit_cost = komponen
        #   dasar → memungkinkan audit/label "incl. landed" tanpa mengubah nilai total (GL-safe).
        if cost_override is not None:   # RQC — biaya nota kredit (retur qc2: nilai sejak nota, bukan dihitung ulang)
            avg_cost, base_cost = float(cost_override[0] or 0), float(cost_override[1] or 0)
        elif condition == "damaged":
            avg_cost, base_cost = 0.0, 0.0
        else:
            avg_cost, base_cost, _src = await return_unit_cost(ret, item)
        # FASE C (D-10) — retur masuk = batch tersendiri: 1 lot per nomor retur × produk
        from services import lot_service as _lots
        _rtn_lot = await _lots.resolve_or_create(
            product_id=product_id, owner_entity_id=owner_entity_id,
            warehouse_id=warehouse_id, lot_code=f"RTN-{ret['number']}",
            source="return",
            source_ref={"type": "sales_return", "id": ret["id"], "number": ret["number"]},
            status="karantina", actor="Retur Jual")
        # E9.5 — jejak asal barang diwariskan dari roll yang DULU dikirim ke pelanggan.
        prov = await _source_roll_provenance(ret.get("order_id", ""), product_id)
        product_doc = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
        # Trial 22 Okt (D8) — qty retur = panjang roll terkirim (SATUAN DASAR, lihat `returnable`) → roll pun satuan dasar.
        base_unit = product_doc.get("base_unit") or "meter"
        # INV-ROLL-01 — nama kanonik nomor roll adalah `roll_no` (dipakai SEMUA layar,
        # CSV, pencarian, label, dan 6 pembuat roll lainnya). Baris ini dulu menulis
        # `roll_number` — nama yang hanya hidup di sini — sehingga roll hasil retur
        # tampil TANPA nomor di Daftar Roll & ekspor CSV, dan tak bisa dicari. Drift-nya
        # bertahan lama karena ia punya pembacanya sendiri (`ReturnQuarantinePanel` +
        # dua service memakai `roll_no or roll_number`), jadi satu layar tampak benar
        # sementara layar lain kosong. Nomornya kini dari sequence bersama (`RTN-NNNNN`,
        # deletion-safe) — bukan potongan id produk yang dulu menghasilkan
        # "RTN-00003-ntai" (4 huruf terakhir `prod_e9_demo_rantai`).
        roll = {
            "id": _intake.id_tetap("roll", ret["id"], penyelesaian, _ke),
            "product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner_entity_id,
            "roll_no": await next_doc_number("inventory_rolls", "roll_no", "RTN-", entity_id=owner_entity_id or None,
                                             scheme="shared", kind="rtn"),   # KP-T5 — PT pemilik roll
            "unit": base_unit,
            "length": round(qty, 2), "length_initial": round(qty, 2), "length_remaining": round(qty, 2),
            "status": "quarantine", "qc_status": "pending_release",
            "origin_type": "return", "origin_ref": ret["id"], "return_id": ret["id"],
            "condition": condition, "grade": grade, "defects": insp.get("defects", []),
            # Fase A · PS-02 — snapshot domain produk (INV-DOMAIN-05)
            **_dr.roll_domain_snapshot(product_doc),
            "inspection": insp, "unit_cost": round(avg_cost, 2), "base_unit_cost": round(base_cost, 2),
            "landed_cost_total": round(max(avg_cost - base_cost, 0.0) * round(qty, 2), 2),
            "earmarked_for": None, "committed_to": None, "reserved_ref": None,
            "lot": _rtn_lot["lot_number"], "lot_id": _rtn_lot["id"],
            "acquired": {"via": "return", "ref_id": ret["id"], "date": now},
            # FASE R5 — retur masuk pipeline fisik yang sama: journey + siap print tag baru
            "journey": {"stage": "received_transit", "routing": "store", "updated_at": now},
            **prov,
            "created_at": now, "updated_at": now,
        }
        # L08 LN-082 — baris dari roll terkirim: identitas roll dipertahankan (utuh = id/nomor sama,
        # potongan = child bernomor induk). Baris lama tanpa roll_ids tetap membuat roll RTN baru.
        if item.get("roll_ids"):
            from services import return_identity_service as _rid
            placed = await _rid.restock_identity(ret, item, roll, qty, now, only_intake=only_intake)   # RQC-T4
        else:
            ada = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})   # masuk sebelum servernya mati
            if not ada:
                await db.inventory_rolls.insert_one(dict(roll))
            placed = [(ada or roll, qty, None)]
        for roll, qty, intake_prev in placed:
          if intake_prev is not None:
              # FIX-6 (D5) — roll sudah masuk karantina retur saat DIPINDAI (mutasi masuk sudah tercatat): settle hanya
              # MENILAI roll itu (nilai WAC + jurnal Nota Kredit di bawah) dan mencatat koreksi qty hasil QC bila beda.
              _delta = round(float(qty) - float(intake_prev), 2)
              if abs(_delta) > 0.005:
                  await _intake.catat_mutasi({
                      "product_id": product_id, "warehouse_id": roll["warehouse_id"],
                      "owner_entity_id": owner_entity_id, "type": "return_qc_adjust", "movement_type": "return_qc_adjust",
                      "direction": "in" if _delta > 0 else "out", "quantity": abs(_delta),
                      "unit": roll.get("unit") or base_unit, "roll_id": roll["id"], "qty_rolls": 1,
                      "ref_type": "sales_return", "ref_id": ret["id"], "source_document": ret["id"], "timestamp": now,
                      "notes": f"Koreksi qty hasil QC retur {ret['number']}: {intake_prev} → {qty}"},
                      (ret["id"], penyelesaian or roll["return_intake"].get("valued_at"), roll["id"], "return_qc_adjust"))
              combos.add((product_id, roll["warehouse_id"], owner_entity_id))
              continue
          await _intake.catat_mutasi({
            "product_id": product_id, "warehouse_id": roll["warehouse_id"],
            "owner_entity_id": owner_entity_id,
            # Nama kanonik buku mutasi adalah `movement_type` (dipakai layar Mutasi,
            # laporan, dan POC). Baris retur dulu HANYA menulis `type`, jadi mutasinya
            # muncul tanpa jenis — label kosong di layar dan pembanding/pengurut
            # jenis mutasi ikut pecah. `type` dipertahankan demi data lama.
            "type": "return_quarantine_in", "movement_type": "return_quarantine_in",
            "direction": "in",
            "quantity": round(qty, 2), "unit": roll.get("unit") or base_unit, "roll_id": roll["id"],
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if roll["id"] else None),
            "ref_type": "sales_return", "ref_id": ret["id"],
            "notes": f"Retur {ret['number']} → karantina (grade {grade}) @ {roll['warehouse_id']} · owner {owner_entity_id}",
            "source_document": ret["id"], "timestamp": now, "lot": roll.get("lot"),
            "lot_id": roll.get("lot_id") or _rtn_lot["id"],
          }, (ret["id"], penyelesaian, roll["id"], "return_quarantine_in"))
          combos.add((product_id, roll["warehouse_id"], owner_entity_id))
    for (pid, wid, eid) in combos:
        await rebuild_balance(pid, wid, eid)


async def get_return_quarantine_rolls(return_id: str) -> List[Dict[str, Any]]:
    """Roll hasil retur (karantina/released/scrap) + enrich R3: nama owner-entity & gudang (lokasi)."""
    rolls = await db.inventory_rolls.find(
        {"return_id": return_id, "origin_type": "return"}, {"_id": 0}).to_list(500)
    if not rolls:
        return rolls
    ent_ids = {r.get("owner_entity_id") for r in rolls if r.get("owner_entity_id")}
    wh_ids = {r.get("warehouse_id") for r in rolls if r.get("warehouse_id")}
    pid_ids = {r.get("product_id") for r in rolls if r.get("product_id")}
    ents = {e["id"]: e async for e in db.business_entities.find(
        {"id": {"$in": list(ent_ids)}}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})}
    whs = {w["id"]: w async for w in db.warehouses.find(
        {"id": {"$in": list(wh_ids)}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}
    prods = {p["id"]: p async for p in db.products.find(
        {"id": {"$in": list(pid_ids)}}, {"_id": 0, "id": 1, "name": 1, "sku": 1})}
    for r in rolls:
        e = ents.get(r.get("owner_entity_id"), {})
        w = whs.get(r.get("warehouse_id"), {})
        p = prods.get(r.get("product_id"), {})
        r["owner_entity_name"] = e.get("short_name") or e.get("legal_name") or r.get("owner_entity_id", "")
        r["warehouse_name"] = w.get("name") or w.get("code") or r.get("warehouse_id", "")
        r["product_name"] = p.get("name") or r.get("product_id", "")
        r["sku"] = p.get("sku", "")
        # E9.3 — kalau barangnya berasal dari pembelian internal, layar WAJIB tahu:
        # tombol "Pindah Kepemilikan" harus mati dan menuntun ke Retur Antar-PT.
        # DIHITUNG SEBELUM `cost_basis` di bawah ditimpa menjadi label teks.
        r["interco_origin"] = await interco_origin_of_roll(r)
        r["ownership_transfer_blocked"] = bool(r["interco_origin"])
        # R5.5 — basis valuasi roll: unit_cost = base_unit_cost + landed cost (freight/duty/handling).
        _uc = float(r.get("unit_cost") or 0)
        _base = float(r.get("base_unit_cost") or 0) or _uc
        r["landed_per_unit"] = round(max(_uc - _base, 0.0), 2)
        r["landed_included"] = r["landed_per_unit"] > 0.005
        r["cost_basis"] = "wac_landed" if r["landed_included"] else "wac"
        # FIX-6 (D5) — karantina retur hasil pindai, nilai ditetapkan saat penyelesaian (belum bisa dilepas).
        r["intake_pending_valuation"] = (r.get("return_intake") or {}).get("state") == "received"             and r.get("status") == "quarantine"
    return rolls


async def release_quarantine(return_id: str, actor: str,
                             decisions: List[Dict] = None, notes: str = "", pelaku: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Keputusan #4 — approve/release roll karantina hasil retur.
    action per roll: 'release' → available (grade final), 'scrap' → damaged (keluar available).
    Tanpa `decisions` → release semua roll karantina return apa adanya. Rebuild balance."""
    rolls = await get_return_quarantine_rolls(return_id)
    # FIX-6 (D5) — roll karantina retur yang BELUM dinilai (dipindai diterima, retur belum diselesaikan) tidak boleh
    # dilepas ke stok tersedia: nilainya baru ditetapkan saat settle.
    from services import return_intake_service as _intake
    q_rolls = [r for r in rolls if r.get("status") == "quarantine" and not _intake.is_unvalued(r)]
    if not q_rolls:
        if any(_intake.is_unvalued(r) for r in rolls):
            raise ValueError("Roll retur ini masih karantina retur yang belum dinilai — selesaikan retur (settle) dulu; "
                             "nilai & jurnal ditetapkan saat penyelesaian.")
        raise ValueError("Tidak ada roll karantina untuk retur ini")
    from services import retur_beli_roll
    await retur_beli_roll.tolak_bila_dipegang(q_rolls)   # P2-A — sedang diretur ke pemasok
    _ret_doc = await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "number": 1, "entity_id": 1}) or {}
    # G1-I — PT mode adaptasi: scrap & turun mutu tanpa jurnal, mutasinya bertanda (dibaca sebelum roll berubah)
    from services.adaptasi_service import penyesuaian_tanpa_jurnal
    adaptasi = {e: await penyesuaian_tanpa_jurnal(e) for e in {r.get("owner_entity_id") or "" for r in q_rolls}}
    dmap = {d.get("roll_id"): d for d in (decisions or []) if d.get("roll_id")}
    for d in dmap.values():   # Fase A · PS-09/D-01 — grade hasil release WAJIB nilai enum resmi (sebelum apa pun dikunci)
        if d.get("grade"):
            grade_service.normalize_or_raise(d["grade"], "Grade release karantina")
    from services.return_grade_impairment import wajib_berpersen
    for r in q_rolls:      # PP-17 (PG-1062) — turun ke grade yang belum punya persen harga ditolak, bukan dianggap 100%
        d = dmap.get(r["id"]) or {}
        if d.get("grade") and d.get("action", "release") != "scrap":
            await wajib_berpersen(r.get("grade"), d["grade"], r.get("owner_entity_id") or "")
    # INV-ATOMIC-01 — klaim retur sesudah roll karantina ditentukan, sebelum roll/JE/mutasi
    # ditulis: dua pelepasan karantina bersamaan tidak boleh menulis write-off ganda.
    # G7-T2 — keadaan rollnya sebelum dilepas ikut tersimpan: mati di tengah diteruskan dari sini.
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim(
        "sales_returns", return_id, "sales_return_quarantine_release", precondition={"quarantine_released": {"$ne": True}},
        actor=actor, niat={"pelaku": {**{k: (pelaku or {}).get(k) for k in ("id", "role") if (pelaku or {}).get(k)}, "name": actor}, "waktu": now_iso(), "notes": notes, "putusan": list(dmap.values()),
                           "roll": [{**_potret_roll(r), "adaptasi": adaptasi[r.get("owner_entity_id") or ""],
                                     # UAT 23 Okt — grade SAAT DIJUAL (penyelesaian retur sudah menurunkan roll ke grade QC)
                                     "sold_grade": next((h.get("grade_before") for h in reversed(r.get("return_history") or [])
                                                         if h.get("return_id") == return_id and h.get("grade_before")), "")}
                                    for r in q_rolls]})
    return await _niat.jalankan("sales_returns", kunci, _lepas_karantina)


def _potret_roll(r: Dict[str, Any]) -> Dict[str, Any]:
    return {k: r.get(k) for k in ("id", "roll_no", "grade", "product_id", "warehouse_id", "owner_entity_id", "unit", "length",
                                  "length_remaining", "unit_cost", "base_unit_cost") if k in r}


async def lanjutkan_lepas_karantina(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    return await _niat.teruskan("sales_returns", doc, "sales_return_quarantine_release", _lepas_karantina)


async def _lepas_karantina(_ret_doc: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah lepas karantina di bawah kunci returnya; tiap langkah aman diulang."""
    from services import atomic_claim as _saga
    from services import return_intake_service as _intake
    return_id, ret_number = _ret_doc["id"], _ret_doc.get("number", _ret_doc["id"])
    actor, notes, now, q_rolls = n["pelaku"]["name"], n["notes"], n["waktu"], n["roll"]
    dmap = {d["roll_id"]: d for d in n["putusan"]}
    combos: set = set()
    released, scrapped, regraded = 0, 0, 0
    writeoff_total = 0.0
    impairment_total = 0.0
    writeoff_jes: List[Dict[str, Any]] = []
    for r in q_rolls:
        d = dmap.get(r["id"], {})
        action = d.get("action", "release")
        if action == "scrap":
            new_status = "damaged"; scrapped += 1
        else:
            new_status = "available"; released += 1
        old_grade = r.get("grade") or "A"
        # Fase A · PS-09/D-01 — grade hasil release WAJIB nilai enum resmi.
        raw_grade = d.get("grade") or old_grade
        # PP-17 (PG-970) — kolom dan riwayat mutunya dari pintu mutu, beserta akun pelakunya. Nilai turunnya tetap aturan retur (R15).
        kolom_mutu, grade_hist_entry = grade_service.tulisan({**r, "grade": old_grade}, raw_grade, "quarantine_release",
                                                             f"Release karantina retur {ret_number}", n["pelaku"])
        grade = kolom_mutu["grade"]
        # R3 — regrade (mis. A→B) saat release. Rekam asal grade utk audit (revaluasi nilai = R5).
        roll_set = {"status": new_status, "qc_status": "released", **kolom_mutu,
                    "released_by": actor, "released_at": now, "updated_at": now}
        regrade_note = ""
        if grade != old_grade:
            regraded += 1
            roll_set["regraded_from"] = old_grade
            roll_set["regraded_at"] = now
            regrade_note = f" · regrade {old_grade}→{grade}"
        # R5.1 — WRITE-OFF GL saat scrap: roll keluar subledger fisik (→damaged) → posting
        #   Dr 5-9500 / Cr 1-1300 sebesar nilai subledger roll (anti INV-GL-DRIFT). Idempotent per roll.
        wo_note = ""
        if action == "scrap":
            qty_wo = float(r.get("length_remaining", r.get("length", 0)) or 0)
            unit_cost = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
            wo_amount = round(qty_wo * unit_cost, 2)
            if wo_amount > 0.01 and r["adaptasi"]:
                roll_set.update({"writeoff_tanpa_jurnal": True, "writeoff_amount": wo_amount, "writeoff_at": now})
                writeoff_total = round(writeoff_total + wo_amount, 2)
                wo_note = f" · hapus nilai {rupiah(wo_amount)} tanpa jurnal (mode adaptasi)"
            elif wo_amount > 0.01:
                je = await gl_service.jurnal_hasil(await gl_service.post_durable(
                    "sales_returns", return_id, lambda r=r, wo_amount=wo_amount: gl_service.post_inventory_writeoff(
                        roll_id=r["id"], entity_id=r.get("owner_entity_id", ""),
                        amount=wo_amount, reason=notes or "scrap retur",
                        label=f"{r.get('roll_no') or r['id']} (retur {ret_number})"),
                    source_type="inventory_writeoff", source_id=r["id"], field=f"jurnal_buang.{r['id']}.gl_status", raise_on_fail=True))
                if je:
                    roll_set["writeoff_je_id"] = je.get("id")
                    roll_set["writeoff_je_number"] = je.get("number")
                    roll_set["writeoff_amount"] = wo_amount
                    roll_set["writeoff_at"] = now
                    writeoff_total = round(writeoff_total + wo_amount, 2)
                    writeoff_jes.append({"roll_id": r["id"], "je_id": je.get("id"),
                                         "je_number": je.get("number"), "amount": wo_amount})
                    wo_note = f" · write-off {je.get('number')} {rupiah(wo_amount)}"
            if roll_set.get("writeoff_je_id") or roll_set.get("writeoff_tanpa_jurnal"):
                # PK-27 (IV-02) — jurnal hapus-buku sudah mengeluarkan nilai roll dari 1-1300 → roll bernilai 0 di
                # tulisan yang sama (status `damaged` tetap dinilai rekonsiliasi). Biaya sebelum scrap disimpan untuk
                # batal scrap (`reverse_writeoff`).
                roll_set.update({"writeoff_unit_cost": float(r.get("unit_cost") or 0),
                                 "writeoff_base_unit_cost": float(r.get("base_unit_cost") or 0),
                                 "unit_cost": 0.0, "base_unit_cost": 0.0})
        # FIX-10 — CAS karantina (dulu `{id}` saja sesudah dibaca) + jejak status roll; saldo dibangun ulang di bawah.
        # R0 — kolom biaya PK-27 (penolan saat scrap) ikut di tulisan yang sama lewat `extra_set`.
        gerak = f"return_quarantine_{action}"
        if not _rs.sudah(await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0, "status_history": 1}), gerak, return_id, now) \
                and not await _rs.transition(
                r["id"], new_status, from_="quarantine", actor=actor, action=gerak,
                reason=f"karantina retur {ret_number} → {'scrap' if action == 'scrap' else 'dilepas'}"
                       + (f": {notes}" if notes else ""),
                ref={"type": "sales_return", "id": return_id, "no": ret_number},
                extra_set={k: v for k, v in roll_set.items() if k not in ("status", "updated_at")},
                push={"grade_history": grade_hist_entry} if grade_hist_entry else None, rebuild=False):
            raise ValueError(f"Roll {r.get('roll_no') or r['id']} tidak lagi berstatus karantina (berubah bersamaan) — "
                             "muat ulang; kunci saga retur perlu dilepas admin bila menggantung.")
        if "writeoff_unit_cost" in roll_set:
            from services import roll_cost_history as _rch
            await _rch.record(r, 0.0, "scrap_writeoff", actor=actor, ref_type="sales_return", ref_id=return_id,
                              ref_number=ret_number, note="tanpa jurnal (mode adaptasi)" if "writeoff_tanpa_jurnal" in
                              roll_set else f"jurnal hapus-buku {roll_set.get('writeoff_je_number') or ''}",
                              kunci=f"{return_id}_{r['id']}_buang")
        # UAT 23 Okt — kerugian turun grade dibanding grade SAAT DIJUAL, bukan grade QC yang sudah dituliskan penyelesaian retur.
        sold_grade = r.get("sold_grade") or old_grade
        if action != "scrap" and grade != sold_grade:
            from services import return_grade_impairment as _rgi
            imp = await _rgi.record({"id": return_id, "number": ret_number, "entity_id": _ret_doc.get("entity_id", "")},
                                    r, sold_grade, grade, actor, tanpa=r["adaptasi"])
            if imp:
                impairment_total = round(impairment_total + imp["amount"], 2)
        await _intake.catat_mutasi({
            "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"],
            "type": "quarantine_release" if new_status == "available" else "quarantine_scrap",
            "movement_type": ("quarantine_release" if new_status == "available"
                              else "quarantine_scrap"),
            "direction": "internal", "quantity": round(float(r.get("length_remaining", r.get("length", 0)) or 0), 2),
            "unit": r.get("unit") or "", "roll_id": r["id"],   # audit pola Lurik — satuan roll, bukan "meter" paten
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if r["id"] else None), "ref_type": "sales_return", "ref_id": return_id,
            "notes": f"Release karantina retur → {new_status} (grade {grade}){regrade_note}{wo_note}",
            "source_document": return_id, "timestamp": now,
            **({"adaptasi": True} if r["adaptasi"] else {}),
        }, (return_id, r["id"], now, "lepas_karantina"))
        combos.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for (pid, wid, eid) in combos:
        await rebuild_balance(pid, wid, eid)
    # KODE Task 7 (P-13) — roll yang dilepas ber-grade lain dari grade kode produknya (`…-002` dilepas B) PINDAH ke
    # varian grade-nya (mode kait: tidak menggagalkan pelepasan), SEBELUM pengarahan di bawah. Roll yang di-scrap (rusak,
    # dihapus-buku) tidak dipindah — saringan sama dengan pengarahan. G7-T2 — sebelum kuncinya lepas, jadi ikut diteruskan.
    from services import grade_variant_service as _gvs
    _gv = await _gvs.selaraskan_roll(
        [r["id"] for r in q_rolls if dmap.get(r["id"], {}).get("action", "release") != "scrap"], actor={"name": actor},
        reason=f"Lepas karantina retur {ret_number}", source="quarantine_release")
    await db.sales_returns.update_one(
        {"id": return_id},
        _saga.finish_set({"quarantine_released": True, "quarantine_released_by": actor,
                          "quarantine_released_at": now, "quarantine_release_notes": notes,
                          "updated_at": now}))
    ret = await db.sales_returns.find_one({"id": return_id})
    ret.pop("_id", None)
    # FIX-3a (FLW-IN-09, D6) — arah roll yang lepas sesuai grade (tetap di Gedung Retur / draf PA ke gudang simpan).
    try:
        routing = await route_released_return_rolls(
            [r["id"] for r in q_rolls if (dmap.get(r["id"], {}).get("action", "release") != "scrap")], ret, actor)
    except Exception as exc:  # noqa: BLE001 — pengarahan tidak boleh menggagalkan pelepasan yang sudah final
        _log.warning("[return] pengarahan roll retur %s gagal: %s", return_id, exc)
        routing = {"error": str(exc)[:200]}
    ret["_release_summary"] = {"released": released, "scrapped": scrapped, "regraded": regraded,
                               "writeoff_total": writeoff_total, "writeoff_jes": writeoff_jes,
                               "grade_impairment_total": impairment_total, "routing": routing,
                               "varian_grade": _gv["pindah"], "varian_grade_peringatan": _gv["peringatan"]}
    return ret


# ─── R3 — CROSS-ENTITY: pindah kepemilikan roll retur (GL-safe, reuse inter-co) ──

async def interco_origin_of_roll(roll: Dict[str, Any]) -> Dict[str, Any]:
    """E9.3 — apakah roll ini berasal dari **pembelian internal antar-PT**?

    Dua sumber penanda: jejak yang diwarisi roll retur (`origin_interco_pair_id`,
    E9.5) dan penilaian ulang roll saat barang antar-PT diterima
    (`cost_basis.source == "interco_purchase"`).
    """
    pair_id = (roll.get("origin_interco_pair_id") or "").strip()
    number = (roll.get("origin_interco_number") or "").strip()
    if not pair_id:
        cb = roll.get("cost_basis") or {}
        if isinstance(cb, dict) and cb.get("source") == "interco_purchase":
            pair_id = (cb.get("interco_pair_id") or "").strip()
            number = (cb.get("interco_number") or "").strip()
    if not pair_id:
        return {}
    seller = await db.interco_transactions.find_one(
        {"pair_id": pair_id, "role": "seller"},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "seller_entity_id": 1,
         "seller_entity_name": 1, "buyer_entity_id": 1, "buyer_entity_name": 1}) or {}
    buyer = await db.interco_transactions.find_one(
        {"pair_id": pair_id, "role": "buyer"}, {"_id": 0, "id": 1, "number": 1}) or {}
    return {
        "pair_id": pair_id,
        "interco_id": seller.get("id", ""),
        "number": number or seller.get("number", ""),
        "buyer_doc_number": buyer.get("number", ""),
        "status": seller.get("status", ""),
        "seller_entity_id": seller.get("seller_entity_id", ""),
        "seller_entity_name": seller.get("seller_entity_name", ""),
        "buyer_entity_id": seller.get("buyer_entity_id", ""),
        "buyer_entity_name": seller.get("buyer_entity_name", ""),
    }


async def transfer_return_roll_ownership(return_id: str, roll_id: str,
                                         dest_entity_id: str, actor: str, notes: str = "") -> Dict[str, Any]:
    """R3 §I — pindahkan KEPEMILIKAN roll retur ke entitas lain (lokasi fisik TETAP).
    Reuse engine transfer antar-PT: `execute_ownership_transfer` (owner src→dst, movement
    ownership_transfer_out/in, rebuild balance) + `gl_service.post_intercompany_transfer`
    (Dr IC-AR/Cr Persediaan @src; Dr Persediaan/Cr IC-AP @dst, at-cost, idempotent).
    Syarat: roll milik retur ini, sudah `available` (di-release dari karantina), owner ≠ tujuan.

    FASE E-9 (E9.3) — **jalur ini DITOLAK bila barangnya berasal dari pembelian
    internal antar-PT.** Alasannya bukan selera: jalur at-cost tidak memperbarui
    `returned_qty` transaksi asal (barang yang sama bisa diretur dua kali), tidak
    membalik PPN, memindahkan uang di HARGA POKOK sehingga saldo pasangan PT tidak
    akan pernah nol, dan tidak memperbarui eliminasi margin di konsolidasi (laba grup
    tetap kembung). Untuk peristiwa itu sudah ada satu jalan yang benar — **Retur
    Antar-PT** — lengkap dengan dokumen kembar, alasan wajib, dan dual-control.
    """
    from services.roll_service import execute_ownership_transfer
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    roll = await db.inventory_rolls.find_one(
        {"id": roll_id, "return_id": return_id, "origin_type": "return"}, {"_id": 0})
    if not roll:
        raise ValueError("Roll retur tidak ditemukan untuk dokumen ini")
    # G3 D4-INTERCO-01 — percobaan sebelumnya sudah memindah kepemilikan tapi jurnal/riwayat belum tuntas
    # → LANJUTKAN dokumen transfer yang sama (JE per sisi idempoten), jangan ditolak/diulang.
    pending_x = await db.warehouse_transfers.find_one(
        {"origin_sales_return_id": return_id, "origin_roll_id": roll_id, "status": "executing"}, {"_id": 0})
    from services import atomic_claim as _saga
    from services import niat as _niat
    if pending_x:
        kunci = await _saga.claim("sales_returns", return_id, "transfer_ownership", actor=actor, niat={
            "pelaku": {"name": actor}, "transfer": {k: v for k, v in pending_x.items() if k != "items"}, "roll_id": roll_id})
        return await _niat.jalankan("sales_returns", kunci, _pindah_pt)
    src = roll.get("owner_entity_id") or ""
    if dest_entity_id == src:
        raise ValueError("Entitas tujuan harus berbeda dari pemilik saat ini")
    dst_ent = await db.business_entities.find_one({"id": dest_entity_id}, {"_id": 0})
    if not dst_ent:
        raise ValueError(f"Entitas tujuan {dest_entity_id} tidak ditemukan")
    if roll.get("status") != "available":
        raise ValueError(
            "Hanya roll 'available' (sudah di-release dari karantina) yang bisa dipindah kepemilikannya.")
    # E9.3 — rambu SATU JALAN untuk satu peristiwa.
    ic = await interco_origin_of_roll(roll)
    if ic:
        raise ValueError(
            f"Barang ini berasal dari pembelian internal {ic.get('number') or ic.get('pair_id')} "
            f"({ic.get('seller_entity_name') or 'badan usaha lain'} → "
            f"{ic.get('buyer_entity_name') or 'badan usaha ini'}), jadi pengembaliannya "
            f"WAJIB lewat Retur Antar-PT — bukan pindah kepemilikan harga pokok. "
            f"Hanya jalur Retur Antar-PT yang memperbarui jumlah yang sudah diretur pada "
            f"transaksi asal (supaya barang yang sama tidak bisa diretur dua kali), "
            f"membalik PPN, mengecilkan saldo utang/piutang antar-PT, dan memperbarui "
            f"eliminasi margin di laporan konsolidasi. Buka Antar Entitas → Retur Antar-PT "
            f"atas dokumen {ic.get('number') or ''}, lalu pilih roll retur ini.")

    now = now_iso()
    transfer_id = new_id("xfer")
    transfer = {
        "id": transfer_id,
        "code": f"RTNX-{ret['number'][-5:]}-{roll_id[-4:]}",
        "transfer_kind": "inter_entity",
        "entity_id": src,   # FASE E-0 (L14)
        "source_entity_id": src, "dest_entity_id": dest_entity_id,
        "source_warehouse_id": roll.get("warehouse_id", ""),
        "dest_warehouse_id": roll.get("warehouse_id", ""),   # lokasi fisik tetap
        "status": "executing",
        "origin_sales_return_id": return_id, "origin_roll_id": roll_id,
        "notes": notes, "requested_by": actor,
        "approved_by": actor, "approved_at": now,
        "created_by": actor, "created_at": now, "updated_at": now,
    }
    # Sesi 11 — klaim saga atas dokumen retur SESUDAH semua validasi, SEBELUM roll/JE/transfer ditulis. G7-T2 — surat pindahnya
    # tersimpan di kuncinya: mati di tengah diteruskan dengan surat yang sama.
    kunci = await _saga.claim("sales_returns", return_id, "transfer_ownership", actor=actor, niat={
        "pelaku": {"name": actor}, "transfer": transfer, "roll_id": roll_id})
    return await _niat.jalankan("sales_returns", kunci, _pindah_pt)


async def lanjutkan_pindah_pt(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    return await _niat.teruskan("sales_returns", doc, "transfer_ownership", _pindah_pt)


async def _pindah_pt(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah pindah PT satu roll retur di bawah kunci returnya; tiap langkah aman diulang."""
    from services import niat as _niat
    from services.roll_service import execute_ownership_transfer
    transfer, roll_id, actor = dict(n["transfer"]), n["roll_id"], n["pelaku"]["name"]
    return_id, transfer_id, src = ret["id"], transfer["id"], transfer["source_entity_id"]
    ada = await db.warehouse_transfers.find_one({"id": transfer_id}, {"_id": 0})
    if not ada:
        # Reservasi roll SPESIFIK ini untuk transfer (agar execute_ownership_transfer memindah tepat roll ini).
        roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
        if (roll.get("reserved_ref") or {}).get("id") != transfer_id and await _rs.transition(
                roll_id, "reserved", from_="available", actor=actor, action="reserve",
                reason="roll retur dipesan untuk pindah kepemilikan", ref={"type": "transfer", "id": transfer_id},
                extra_filter={"active_movement": None, "length_reserved": {"$not": {"$gt": 0}}},
                extra_set={"reserved_ref": {"type": "transfer", "id": transfer_id}}, rebuild=False) != 1:
            raise _niat.belum_berubah(ValueError("Roll berubah status saat memulai transfer. Coba lagi."))
        qty = round(float(roll.get("length_remaining", roll.get("length", 0)) or 0), 2)
        from services import line_scope as _lines            # FASE L
        await _lines.stamp_doc(db, transfer)
        transfer["items"] = [{"product_id": roll["product_id"], "qty": qty, "quantity": qty}]
        await db.warehouse_transfers.insert_one(dict(transfer))   # intent DURABLE sebelum efek
        ada = transfer
    transfer = ada
    if transfer.get("status") == "cancelled":   # pemindahannya ditolak dan rollnya sudah dikembalikan sebelum prosesnya mati
        raise _niat.belum_berubah(ValueError("Pindah kepemilikannya sudah dibatalkan. Ulangi bila masih diperlukan."))
    try:
        moved = await execute_ownership_transfer(transfer)
    except Exception as exc:
        # rollback reservasi bila gagal SEBELUM kepemilikan pindah
        still_src = await db.inventory_rolls.find_one({"id": roll_id, "owner_entity_id": src}, {"_id": 1})
        if still_src:
            await _rs.transition(roll_id, "available", from_="reserved", actor=actor, action="reserve_rollback",
                                 reason="pindah kepemilikan roll retur gagal — reservasi dilepas",
                                 ref={"type": "transfer", "id": transfer_id},
                                 extra_filter={"reserved_ref.id": transfer_id}, extra_set={"reserved_ref": None})
            await db.warehouse_transfers.update_one({"id": transfer_id, "status": transfer["status"]}, {"$set": {"status": "cancelled"}})
            _niat.belum_berubah(exc)
        raise
    await db.warehouse_transfers.update_one({"id": transfer_id}, {"$set": {"ownership_moved": moved}})
    transfer["ownership_moved"] = moved
    return await _finish_return_transfer(transfer, return_id, roll_id, actor)


async def _finish_return_transfer(transfer: Dict[str, Any], return_id: str, roll_id: str,
                                  actor: str) -> Dict[str, Any]:
    from services import atomic_claim as _saga
    transfer_id, src, dest_entity_id = transfer["id"], transfer["source_entity_id"], transfer["dest_entity_id"]
    qty, now = float((transfer.get("items") or [{}])[0].get("qty") or 0), now_iso()
    moved = transfer.get("ownership_moved")
    je = await gl_service.post_intercompany_transfer(transfer)
    transfer["je_intercompany"] = je
    await db.warehouse_transfers.update_one({"id": transfer_id}, {"$set": {
        "status": "completed", "je_intercompany": je, "updated_at": now}})
    fin = _saga.finish_set({"updated_at": now})
    fin["$push"] = {"ownership_transfers": {
        "transfer_id": transfer_id, "code": transfer["code"], "roll_id": roll_id,
        "from_entity": src, "to_entity": dest_entity_id, "qty": qty,
        "je_posted": je.get("posted"), "je_total": je.get("total", 0), "at": now}}
    await db.sales_returns.update_one({"id": return_id, "ownership_transfers.transfer_id": {"$ne": transfer_id}}, fin)
    updated_roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    return {"transfer_id": transfer_id, "code": transfer["code"], "from_entity": src,
            "to_entity": dest_entity_id, "qty": qty, "moved": moved, "je": je, "roll": updated_roll}


def _settle_lines(ret: Dict[str, Any], outcome: str, item_decisions: List[Dict] = None) -> Tuple[List[Dict], List[Dict]]:
    """Keputusan per item (kecualikan / sebagian qty) → (items retur bertanda settle_outcome/settled_qty, baris yang
    diselesaikan). Nego memakai baris kompensasi yang diputus Finance (cutloss/diskon)."""
    d_by_idx: Dict[int, Dict] = {}
    d_by_pid: Dict[str, Dict] = {}
    for d in item_decisions or []:
        if d.get("index", -1) is not None and int(d.get("index", -1)) >= 0:
            d_by_idx[int(d["index"])] = d
        if d.get("product_id"):
            d_by_pid[d["product_id"]] = d
    items = ret.get("items", [])
    effective: List[Dict] = []
    for i, it in enumerate(items):
        d = d_by_idx.get(i) or d_by_pid.get(it.get("product_id")) or {}
        item_outcome = d.get("outcome") or outcome
        full_qty = float(it.get("quantity_returned", 0) or 0)
        sq = d.get("settle_qty", -1)
        try:
            sq = float(sq)
        except (ValueError, TypeError):
            sq = -1
        qty = full_qty if sq < 0 else max(0.0, min(sq, full_qty))
        it["settle_outcome"] = item_outcome
        it["settled_qty"] = round(qty, 2)
        if item_outcome == st.OUTCOME_REJECT or qty <= 0:
            continue
        effective.append({**it, "quantity_returned": qty})
    if outcome == st.OUTCOME_NEGO:
        from services import return_compensation_service as _comp
        effective = _comp.settle_items(ret) or effective
    return items, effective


async def _settlement_type(ret: Dict[str, Any], outcome: str, nego_payout: str = "") -> Any:
    """Jenis penyelesaian Nota Kredit untuk outcome ini (None = bawaan metode bayar SO asal)."""
    settlement_type = None if outcome == st.OUTCOME_REFUND else \
        ("store_credit" if outcome == st.OUTCOME_STORE_CREDIT else "nego")
    if outcome == st.OUTCOME_NEGO and nego_payout in ("refund", "store_credit"):
        settlement_type = "cash" if nego_payout == "refund" else "store_credit"   # KLR-10 — pilihan customer
    if outcome == st.OUTCOME_REFUND:
        # LN-091 — refund = potong tagihan SO asal dulu, kelebihan dibayar tunai (bukan menggantung di piutang).
        from services.return_policy_service import return_assumptions
        if (await return_assumptions(ret.get("entity_id", ""))).get("bill_first", True):
            settlement_type = "cash"
    return settlement_type


SETTLE_SPLIT_LABEL = {"cash": "Refund tunai ke pelanggan", "store_credit": "Jadi saldo pelanggan",
                      "ar": "Pengurang piutang", "nego": "Pengurang piutang"}


async def preview_settlement(return_id: str, outcome: str, item_decisions: List[Dict] = None,
                             nego_payout: str = "", refund_account_code: str = "",
                             refund_account_id: str = "") -> Dict[str, Any]:
    """23 Okt — pratinjau keputusan retur SEBELUM diselesaikan: nilai Nota Kredit (DPP + PPN), pembagiannya (potong
    tagihan SO asal / refund / saldo / pengurang piutang), HPP yang balik ke stok, dan baris jurnalnya. Memakai fungsi
    hitung yang SAMA dengan penyelesaian (`_settle_lines` → `_cn_figures` → `_source_bill_split` →
    `gl_service.sales_return_lines`) dan tidak menulis apa pun."""
    import copy
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    if outcome not in st.SETTLE_OUTCOMES:
        raise ValueError(f"Outcome tidak valid: '{outcome}'.")
    ret = copy.deepcopy(ret)
    _, effective = _settle_lines(ret, outcome, item_decisions)
    post_stock = outcome in (st.OUTCOME_REFUND, st.OUTCOME_STORE_CREDIT)
    fig = await _cn_figures(ret, effective, post_stock)
    settlement = await _settlement_type(ret, outcome, nego_payout) or _default_settlement(fig["order"])
    applies, ar_amt = await _source_bill_split(ret, fig["order"], settlement, fig["gross"])
    rest = round(fig["gross"] - ar_amt, 2)
    split = []
    if ar_amt > 0:
        split.append({"kind": "source_bill", "label": f"Potong sisa tagihan {ret.get('order_number') or 'SO asal'}",
                      "amount": ar_amt})
    if rest > 0:
        split.append({"kind": settlement, "label": SETTLE_SPLIT_LABEL.get(settlement, "Pengurang piutang"), "amount": rest})
    problem = ""
    if settlement == "nego" and rest > 0 and fig["order"]:
        problem = (f"Sisa tagihan {ret.get('order_number') or 'SO asal'} hanya {rupiah(ar_amt)}, Nota Kredit {rupiah(fig['gross'])}. "
                   "Pilih 'Jadi saldo' atau 'Refund tunai' untuk kelebihannya — utang SO lain tidak ikut dipotong.")
    cash_acc = ""
    if settlement == "cash":   # Kas & Bank 1 — akun kas jurnal refund yang sama dengan penyelesaian (`akun_refund`)
        from services import cash_ledger as _cl
        cash_acc = (await _cl.akun_refund(ret.get("entity_id", ""), refund_account_id,
                                          refund_account_code))["account_code"]
    raw = gl_service.sales_return_lines(return_net=fig["net"], return_ppn=fig["ppn"], return_cogs=fig["cogs"],
                                        is_cash=settlement == "cash", settlement=settlement, cash_account_code=cash_acc,
                                        ar_part=ar_amt if settlement in ("cash", "store_credit") else 0.0,
                                        label="(nomor Nota Kredit saat terbit)")
    from services import gl_mapping_service as _glm
    eid = ret.get("entity_id", "")
    journal = await _glm.remap_lines(raw, eid, "sales_return")
    names = await gl_service._account_names([ln["account_code"] for ln in journal])
    cost_codes = {await gl_service.account_for("persediaan.persediaan", eid), await gl_service.account_for("persediaan.hpp", eid)}
    for ln in journal:
        ln["account_name"] = names.get(ln["account_code"], "")
        ln["cost"] = ln["account_code"] in cost_codes
    return {"outcome": outcome, "settlement": settlement, "post_stock": post_stock,
            "lines": fig["lines"], "net_amount": fig["net"], "ppn_amount": fig["ppn"], "gross_amount": fig["gross"],
            "cogs_amount": fig["cogs"], "split": split, "journal": journal,
            "source_bill_checked": applies, "order_number": ret.get("order_number", ""), "problem": problem,
            "basis": ("Nilai diputus Finance (cutloss/diskon)" if outcome == st.OUTCOME_NEGO
                      else "Harga transaksi neto SO asal × qty diselesaikan; PPN mengikuti rasio PPN SO asal")}


#: G6-C — aksi klaim dokumen retur gaya lama; `AKSI_UANG` = semua proses uang retur (Tolak menunggu ini)
SELESAI_LAMA, BALIK_LAMA = "sales_return_settle", "sales_return_reverse"
AKSI_UANG = ("sales_return_roll_settle", "sales_return_roll_settle_complete", "sales_return_roll_reverse",
             SELESAI_LAMA, BALIK_LAMA)


@uang_retur_terkunci
async def settle_return(return_id: str, actor: str, outcome: str,
                        item_decisions: List[Dict] = None, notes: str = "",
                        return_warehouse_id: str = "", refund_account_code: str = "",
                        nego_payout: str = "", refund_account_id: str = "", pelaku: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Selesaikan retur dengan salah satu outcome finansial (R1):
      refund       → Credit Note + refund (tunai/AR) + barang masuk stok → refund_settled
      store_credit → Credit Note (potong bon) + barang masuk stok → credit_settled (ledger saldo di R5)
      nego         → Credit Note diskon TANPA gerak stok → nego_settled

    R3 — `return_warehouse_id`: LOKASI fisik gudang penerimaan (owner TETAP = entity SO agar
      COGS-reversal & subledger persediaan rekonsiliasi di satu entitas; perubahan kepemilikan
      lintas-entitas via transfer inter-entity yang GL-balanced). Default cerdas bila kosong.

    Partial per item/roll: `item_decisions` = [{index|product_id, outcome, settle_qty}].
      - item outcome "reject" → item dikecualikan dari penyelesaian (sisa bisa dikirim-ulang).
      - settle_qty (-1 = penuh) membatasi qty yang diselesaikan.
    Idempotent: bila sudah settled dgn outcome sama → kembalikan dokumen apa adanya."""
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    if outcome not in st.SETTLE_OUTCOMES:
        raise ValueError(
            f"Outcome settle tidak valid: '{outcome}'. Pilihan: {', '.join(sorted(st.SETTLE_OUTCOMES))} "
            "(gunakan endpoint reject untuk menolak).")

    if ret.get("roll_outcomes"):
        raise ValueError("Retur ini sudah diselesaikan per roll — lanjutkan lewat penyelesaian per roll.")
    from services import atomic_claim as _saga
    isi = {"actor": actor, "outcome": outcome, "item_decisions": item_decisions, "notes": notes, "nego_payout": nego_payout,
           "return_warehouse_id": return_warehouse_id, "refund_account_code": refund_account_code,
           "refund_account_id": refund_account_id}
    if ret.get("outcome") and terputus(ret, (SELESAI_LAMA,)):   # barangnya mungkin sudah masuk: hanya pilihan yang sama
        dulu = (ret[_saga.LOCK] or {}).get("niat") or {}
        if any((dulu.get(k) or "") != (isi[k] or "") for k in ("outcome", "item_decisions", "nego_payout")):
            raise HTTPException(status_code=409, detail=(
                f"Penyelesaian retur ini dengan pilihan {st.OUTCOME_LABEL.get(ret['outcome'], ret['outcome'])} terputus di "
                "tengah. Selesaikan dulu dengan pilihan yang sama; bila ternyata salah, batalkan sesudahnya."))
    target = st.state_for_outcome(outcome)
    # Idempotency: sudah di state target dengan outcome sama.
    if ret["status"] == target and ret.get("outcome") == outcome:
        ret.pop("_id", None)
        if ret.get("gl_status") == "failed" and ret.get("credit_note_id"):
            cn = await db.credit_notes.find_one({"id": ret["credit_note_id"]}, {"_id": 0})
            if cn:   # PK-32 — tuntaskan langkah nota yang belum `done` (jurnal lewat `_post_cn_gl`)
                from services import credit_note_service as cns
                await cns.settle(cn["id"], actor)
                ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
        return ret
    st.assert_transition(ret["status"], target)
    # PK-20 — refund TUNAI: rekening penerima diperiksa SEBELUM stok / nota kredit / jurnal (tanpa tulisan). Bagian
    # tunai dibaca dari pratinjau yang memakai fungsi hitung yang sama dengan penyelesaian; retur yang notanya sudah
    # terbit di percobaan sebelumnya (G6-C) memakai angka nota itu.
    nota = await _nota_retur_utuh(ret)
    if nota:
        if ret.get("outcome") and ret["outcome"] != outcome:   # percobaan pertama sudah menerbitkan nota untuk pilihan lain
            raise HTTPException(status_code=409, detail=(
                f"Nota kredit {nota.get('number', '')} retur ini sudah terbit untuk pilihan "
                f"{st.OUTCOME_LABEL.get(ret['outcome'], ret['outcome'])}. Selesaikan dengan pilihan yang sama."))
        tunai = float(nota.get("excess_amount", nota.get("gross_amount", 0)) or 0) if nota.get("settlement") == "cash" else 0.0
        refund_account_id = refund_account_id or nota.get("refund_account_id") or ""
    else:
        try:
            _pv = await preview_settlement(return_id, outcome, item_decisions, nego_payout, refund_account_code,
                                           refund_account_id)
        except Exception:  # noqa: BLE001 — pratinjau gagal: kas diperiksa lagi saat dibuat (jalur `settlement_pending`)
            _pv = {}
        if _pv.get("problem"):   # G6-C — dinilai lagi di dalam kunci pesanan: sisa tagihannya bisa baru saja terpakai
            raise HTTPException(status_code=409, detail=_pv["problem"])
        if float(_pv.get("gross_amount") or 0) > 0:
            # PK-32 (FX-12) — batas total nota kredit pesanan diperiksa SEBELUM stok / klaim (409 tanpa tulisan)
            from services import credit_note_service as _cns
            await _cns.assert_cap({"id": ret["order_id"]}, float(_pv["gross_amount"]))
        tunai = sum(float(x.get("amount") or 0) for x in (_pv.get("split") or []) if x.get("kind") == "cash")
    if tunai > 0:
        from services import cash_ledger as _cl
        refund_account_id = (await _cl.periksa_rekening(
            ret.get("entity_id", ""), refund_account_id, _cl.cash_type_for(refund_account_code)))["account_id"]
        if pelaku:   # PP-14 — kosong = penerus proses yang terputus, sudah ditanya saat dimulai
            from services import uang_keluar
            await uang_keluar.periksa_uang_retur(pelaku, ret, tunai)
    # KN-B02 — klaim ATOMIK berprasyarat status: dua "selesaikan" bersamaan tidak boleh
    # restock dua kali, menerbitkan dua nota kredit, atau refund dua kali.
    # G6-C — isian orangnya ikut disimpan sebagai niat: server mati di tengah → `lanjutkan_selesai`.
    kunci = (await klaim_uang(return_id, SELESAI_LAMA, niat=isi, precondition={"status": ret["status"]}, actor=actor))[_saga.LOCK]

    items, effective = _settle_lines(ret, outcome, item_decisions)

    now = now_iso()
    settlement: Dict[str, Any] = {"outcome": outcome, "settled_at": now, "settled_by": actor}
    cn_fields: Dict[str, Any] = {}
    gagal: Dict[str, str] = {}   # efek yang belum tuntas → retur TIDAK selesai (W2-020; G6-C: juga nota & saldo)

    if effective:
        post_stock = outcome in (st.OUTCOME_REFUND, st.OUTCOME_STORE_CREDIT)
        settlement_type = await _settlement_type(ret, outcome, nego_payout)
        # R3 — tujuan penerimaan: LOKASI dipilih user; OWNER tetap = entity SO (GL-safe).
        dest_warehouse = return_warehouse_id or await _resolve_return_warehouse(ret["order_id"])
        dest_owner = ret.get("entity_id", "")
        # tandai outcome + tujuan di dokumen agar CN & audit mencatatnya
        await db.sales_returns.update_one({"id": return_id}, {"$set": {
            "outcome": outcome,
            "return_warehouse_id": dest_warehouse,
            "return_owner_entity_id": dest_owner}})
        ret["outcome"] = outcome
        # Barang masuk stok (refund/store_credit) — idempotent via stock_adjusted.
        if post_stock and not ret.get("stock_adjusted"):
            await _restock_returned_items(ret, effective, now,
                                          warehouse_id=dest_warehouse, owner_entity_id=dest_owner)
        cn: Dict[str, Any] = {}
        try:
            if await db.sales_orders.count_documents({"id": ret.get("order_id") or ""}, limit=1):
                cn = await _create_credit_note_and_post_gl(
                    ret, items=effective, post_stock=post_stock, settlement_type=settlement_type,
                    refund_account_code=refund_account_code, refund_account_id=refund_account_id)
            else:   # data lama tanpa pesanan asal: tidak ada harga acuan, jadi tidak ada uang yang dikembalikan
                _log.warning("retur %s selesai tanpa nota kredit: pesanan asalnya tidak ada", ret.get("number", return_id))
        except Exception as e:  # noqa: BLE001
            _log.exception("Gagal Credit Note/GL settle retur %s: %s", return_id, e)
            gagal = {"effect": "credit_note", "error": str(getattr(e, "detail", "") or e)[:300] or "error",
                     "pesan": _pesan_galat(e, "nota kreditnya gagal dituntaskan")}
            tercatat = await _nota_retur_utuh(ret)
            if tercatat:
                cn_fields = {"credit_note_id": tercatat["id"], "credit_note_number": tercatat["number"],
                             "credit_note_amount": tercatat["gross_amount"]}
        if cn:
            cn_fields = {"credit_note_id": cn["id"], "credit_note_number": cn["number"],
                         "credit_note_amount": cn["gross_amount"]}
            settlement.update({"credit_note_number": cn["number"], "gross_amount": cn["gross_amount"],
                               "net_amount": cn.get("net_amount", 0), "settlement": cn.get("settlement", "")})
            # R5.3 — refund TUNAI: catat mutasi kas keluar (buku kas/bank) + akun terpilih.
            payout = float(cn.get("excess_amount", cn.get("gross_amount", 0)) or 0)
            settlement["ar_applied"] = float(cn.get("ar_applied") or 0)
            settlement["excess_amount"] = payout
            if cn.get("settlement") == "cash" and payout > 0:
                refund_account_id = cn.get("refund_account_id") or refund_account_id
                try:
                    from services import cash_ledger
                    ak = await cash_ledger.akun_refund(ret.get("entity_id", ""), refund_account_id,
                                                       refund_account_code)   # Kas & Bank 1 — akun & jenis kas jurnal
                    acc = ak["kode_pilihan"]
                    ctxn = await cash_ledger.record_return_cash(
                        direction="out", amount=payout, account_code=ak["account_code"], cash_type=ak["cash_type"],
                        category="Refund Retur Jual",
                        description=f"Refund tunai retur {ret.get('number', '')} → {ret.get('customer_name', '')}",
                        entity_id=ret.get("entity_id", ""), ref_type="sales_return", ref_id=ret["id"],
                        journal_entry_id=cn.get("journal_entry_id", ""), created_by=actor,
                        account_id=refund_account_id)
                    if ctxn:
                        settlement["cash_txn_id"] = ctxn.get("id")
                        settlement["cash_txn_number"] = ctxn.get("number")
                        settlement["refund_account_code"] = acc
                        settlement["refund_account_id"] = ctxn.get("account_id", "")
                except Exception as e:  # noqa: BLE001
                    _log.exception("Gagal catat kas refund retur %s: %s", return_id, e)
                    # W2-020 — refund TIDAK boleh final tanpa buku kas
                    gagal = {"effect": "cash_ledger", "error": str(e)[:300] or "error"}
            if cn.get("settlement") == "store_credit" and payout > 0:
                # R5.2 — terbitkan saldo store credit ke ledger pelanggan (idempotent).
                settlement["store_credit_amount"] = payout
                try:
                    from services import store_credit_service as _sc
                    sc_entry = await _sc.issue(
                        customer_id=ret.get("customer_id"), entity_id=ret.get("entity_id", ""),
                        amount=payout, ref_type="sales_return", ref_id=ret["id"],
                        ref_number=cn["number"], actor=actor, je_id=cn.get("journal_entry_id", ""),
                        customer_name=ret.get("customer_name", ""))
                    if sc_entry:
                        settlement["store_credit_ledger_id"] = sc_entry.get("id")
                        settlement["store_credit_balance_after"] = sc_entry.get("balance_after")
                except Exception as e:  # noqa: BLE001 — G6-C: jurnalnya sudah berisi saldo ini, jadi retur belum selesai
                    _log.exception("Gagal terbitkan store credit retur %s: %s", return_id, e)
                    gagal = {"effect": "store_credit", "error": str(getattr(e, "detail", "") or e)[:300] or "error",
                             "pesan": _pesan_galat(e, "saldo pelanggannya gagal dicatat")}

    # FIX-6 (D5, keputusan pemilik 10 Nov) — roll yang sudah masuk KARANTINA RETUR saat dipindai: yang ikut stok sudah
    # DINILAI di `_restock_returned_items` (roll yang sama, tanpa roll/jurnal kedua); sisanya (nego tanpa gerak stok,
    # baris ditolak / sebagian) bukan stok perusahaan → dibalik (roll kembali "di pelanggan"). Idempoten.
    from services import return_intake_service as _intake
    await _intake.reverse(ret, None, actor, f"Penyelesaian {outcome}: barang tidak masuk stok")
    update = {
        "status": target, "outcome": outcome, "items": items,
        "settlement": settlement, "settled_by": actor, "settled_at": now,
        "settle_notes": notes, "updated_at": now,
    }
    if outcome in (st.OUTCOME_REFUND, st.OUTCOME_STORE_CREDIT) and effective:
        update["stock_adjusted"] = True
    update.update(cn_fields)
    if gagal:
        # W2-020 — efek yang SUDAH terjadi disimpan durable (nota kredit, stok) supaya retry idempotent
        # melengkapi sisanya tanpa memposting GL/stok lagi; status tetap belum final.
        keep = {**cn_fields, "settlement_pending": {"effect": gagal["effect"], "error": gagal["error"], "at": now},
                "updated_at": now}
        if update.get("stock_adjusted"):
            keep["stock_adjusted"] = True
        await db.sales_returns.update_one({"id": return_id}, _saga.finish_set(keep))
        raise HTTPException(status_code=409, detail=(
            "Nota kredit tercatat, tetapi mutasi kas refund gagal dicatat — retur BELUM selesai. "
            f"Ulangi 'Selesaikan' untuk melengkapi buku kas. ({gagal['error']})" if gagal["effect"] == "cash_ledger"
            else f"Retur BELUM selesai: {gagal['pesan']} Ulangi 'Selesaikan' untuk melengkapinya; barang dan nota yang "
                 "sudah tercatat tidak dibuat dua kali."))
    update["settlement_pending"] = None
    if kunci.get("sejak"):
        await _intake.saldo_ulang(return_id)
    _fin = _saga.finish_set(update)
    _fin["$push"] = {"status_history": _srt.history_entry(target, actor, notes, "settle")}
    await pintu_status.tulis("sales_returns", {"id": return_id, f"{_saga.LOCK}.token": kunci["token"]}, _fin, aktor=actor, catatan=notes,
                             hanya_dari=ret["status"])
    ret = await db.sales_returns.find_one({"id": return_id})
    ret.pop("_id", None)
    return ret


async def _teruskan(return_id: str, kerja) -> Dict[str, Any]:
    """Jalankan kelanjutan proses yang servernya mati. Ditolak aturan → alasannya dicatat di kuncinya dan menunggu orang
    (penyapu tidak mencoba lagi); masih dikerjakan orang lain → dibiarkan."""
    from services import atomic_claim as saga
    try:
        return await kerja
    except Exception as exc:
        if not saga.sedang_dikunci(exc):
            await saga.mark_failed("sales_returns", return_id, str(getattr(exc, "detail", "") or exc))
        raise


async def lanjutkan_selesai(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: "Selesaikan" retur gaya lama yang servernya mati di tengah, dengan isian yang sama."""
    from services.atomic_claim import LOCK
    isi = dict(doc[LOCK]["niat"])
    return await _teruskan(doc["id"], settle_return(doc["id"], isi.pop("actor", "") or aktor.get("name", ""), **isi))


async def lanjutkan_balik(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: pembalikan uang retur (gaya lama maupun per roll)."""
    from services.atomic_claim import LOCK
    kunci = doc[LOCK]
    return await _teruskan(doc["id"], reverse_settlement(doc["id"], kunci.get("by") or aktor.get("name", ""),
                                                         (kunci.get("niat") or {}).get("reason") or ""))


# ─── R5.4 — REVERSAL / KOREKSI settle (settled → cancelled, GL-safe & append-only) ──

def _saldo_terbitan_terkunci(fn):
    """G1-F (UANG-01) — saldo kredit terbitan retur ini tidak bisa dipakai di sela pemeriksaan "belum dipakai" dan
    pembatalannya: kunci saldo pelanggan dipegang selama `fn(return_id, actor, …)` berjalan (retur tanpa saldo kredit:
    tanpa kunci)."""
    @functools.wraps(fn)
    async def jalan(return_id: str, actor: str, *args, **kwargs):
        from services import store_credit_service as _sc
        async with _sc.kunci_terbitan(return_id, actor):
            return await fn(return_id, actor, *args, **kwargs)
    return jalan


@uang_retur_terkunci
@_saldo_terbitan_terkunci
async def reverse_settlement(return_id: str, actor: str, reason: str = "") -> Dict[str, Any]:
    """R5.4 — Batalkan/koreksi penyelesaian retur jual yang salah, aman terhadap integritas GL.

    Membalik: JE sales_return (revenue/PPN/piutang/kas/store-credit + HPP/persediaan), menghapus
    roll restock (kembalikan subledger sesuai GL yang dibalik), void cash refund, void entri ledger
    store credit `issue`, void Credit Note; retur → `cancelled` (append-only, history utuh).

    Guard ketat agar tak merusak data hilir:
      - hanya dari state settled; belum pernah di-reversal (idempotent);
      - karantina belum dilepas & roll retur masih utuh di karantina (tak dikomit/dipesan/terpakai);
      - bila outcome store_credit → saldo terbit belum dipakai.
    """
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    ret.pop("_id", None)
    status = ret.get("status")
    from services import atomic_claim as _saga
    from services import return_roll_settlement_service as _rrs
    if terputus(ret, (_rrs.BALIK,)):   # G6-C — uangnya sudah dibalik semua, servernya mati di pekerjaan akhirnya
        kunci = ret[_saga.LOCK]
        dibalik = set((kunci.get("niat") or {}).get("settlement_ids") or [])
        if dibalik and not dibalik & {e["id"] for e in ret.get("settlements") or []}:
            await _rrs.penutup_balik(return_id, kunci["token"])
            return await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    # Idempotent: sudah dibatalkan/di-reversal.
    if ret.get("reversed") or status == st.CANCELLED:
        return ret
    from services.return_replacement_service import pengganti_hidup
    ganti = await pengganti_hidup(ret)
    if ganti:
        raise ValueError(f"Retur ini sudah punya pesanan pengganti {ganti.get('number') or ''}. Batalkan pesanan itu dulu, "
                         "baru returnya bisa dibalik.")
    if any(e.get("status") == "done" for e in ret.get("settlements") or []):   # UAT 23 Okt — penyelesaian per roll
        return await _rrs.reverse_all(ret, actor, reason)
    if status not in st.SETTLED_STATES:
        raise ValueError(
            f"Hanya retur yang sudah diselesaikan (settled) yang bisa di-reversal. Status saat ini: '{status}'.")

    outcome = ret.get("outcome", "")
    now = now_iso()

    # ── GUARDS ────────────────────────────────────────────────────────────────
    if ret.get("quarantine_released"):
        raise ValueError(
            "Roll retur sudah dilepas dari karantina (release/scrap). Reversal otomatis tidak aman — "
            "lakukan koreksi manual di jurnal.")
    rolls = await db.inventory_rolls.find(
        {"return_id": return_id, "origin_type": "return"}, {"_id": 0}).to_list(500)
    from services.return_intake_service import pesan_bukan_karantina
    for r in rolls:
        rlabel = r.get("roll_no") or r.get("id")
        if pesan_bukan_karantina(r):
            raise ValueError(pesan_bukan_karantina(r))
        if r.get("committed_to") or r.get("reserved_ref") or r.get("earmarked_for"):
            raise ValueError(f"Roll {rlabel} sudah dipesan/dikomit ke transaksi lain. Reversal dibatalkan.")
        if round(float(r.get("length_remaining", 0) or 0), 2) != round(float(r.get("length", 0) or 0), 2):
            raise ValueError(f"Roll {rlabel} sudah terpakai sebagian. Reversal dibatalkan.")

    from services import store_credit_service as _sc
    if outcome == st.OUTCOME_STORE_CREDIT:
        terpakai = _sc.pesan_terpakai(await _sc.issued_from_return(return_id))
        if terpakai:
            raise ValueError(terpakai)

    # ── ACTIONS (idempotent) ────────────────────────────────────────────────
    # INV-ATOMIC-01 (T-01 Opsi B) — klaim retur SESUDAH semua guard, SEBELUM JE dibalik/roll
    # dihapus/kas di-void: dua reversal bersamaan tidak boleh sama-sama menulis.
    kunci = (await klaim_uang(return_id, BALIK_LAMA, niat={"reason": reason}, actor=actor, precondition={
        "status": {"$in": list(st.SETTLED_STATES)}, "reversed": {"$ne": True}}))[_saga.LOCK]
    # a) Balik JE sales_return (revenue+PPN+piutang/kas/store-credit + HPP/persediaan). P1-F — kas refundnya ditahan dulu.
    async with kas_retur_ditahan(return_id, [return_id], kunci["token"]) as kas:
        rev_jes = await gl_service.reverse_document(
            "sales_return", return_id, reason=reason or "Pembatalan/koreksi retur jual", actor_name=actor)

    # b) Hapus roll restock + catat movement keluar + rebuild balance (subledger ikut GL yang dibalik).
    from services import return_intake_service as _intake
    combos: set = set()
    for r in rolls:
        await _intake.catat_mutasi({   # mutasi dulu, baru rollnya: roll yang sudah hilang tidak bisa dicatat belakangan
            "product_id": r.get("product_id"),
            "warehouse_id": r.get("warehouse_id"), "owner_entity_id": r.get("owner_entity_id"),
            "type": "return_reversal_out", "movement_type": "return_reversal_out",
            "direction": "out",
            "quantity": round(float(r.get("length_remaining", r.get("length", 0)) or 0), 2),
            "unit": r.get("unit") or "meter", "roll_id": r["id"],
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if r["id"] else None), "ref_type": "sales_return", "ref_id": return_id,
            "notes": f"Reversal retur {ret.get('number', return_id)} — roll {r.get('roll_no') or r['id']} dibatalkan",
            "source_document": return_id, "timestamp": now,
        }, (return_id, "", r["id"], "return_reversal_out"))
        if r.get("returned_identity"):
            from services import return_identity_service as _rid
            await _rid.restore_identity_roll(r, now)   # L08 LN-082 — roll asli kembali "di pelanggan"
        else:
            await db.inventory_rolls.delete_one({"id": r["id"]})
        if r.get("product_id") and r.get("warehouse_id"):
            combos.add((r["product_id"], r["warehouse_id"], r.get("owner_entity_id", "")))
    for (pid, wid, eid) in combos:
        await rebuild_balance(pid, wid, eid)
    if kunci.get("sejak"):   # meneruskan pembalikan yang servernya mati di tengah
        await _intake.saldo_ulang(return_id)

    # c) Void cash refund (buku kas) bila ada.
    from services import kas_void_klaim as _kvk
    for kas_id in kas:
        await _kvk.void_dokumen(kas_id, alasan=reason, oleh=actor)

    # d) Void entri ledger store credit `issue` (GL 2-1450 sudah dibalik di langkah a).
    if outcome == st.OUTCOME_STORE_CREDIT:
        await _sc.void_issue_entry(return_id=return_id, reason=reason, actor=actor)

    # e) Void Credit Note (+ tarik pengurang piutang SO yang diterapkan nota ini).
    async for _cn in db.credit_notes.find({"return_id": return_id, "status": {"$ne": "void"},
                                          "ar_applied": {"$gt": 0}}, {"_id": 0}):
        # PK-19 — pengurang piutang nota kredit DIBALIK (baris pembalik bertanggal), tidak ditarik diam-diam.
        from services import ar_allocation_service as _aas
        await _aas.reverse(source_id=_cn["id"], date=now, actor=actor,
                           reason=f"nota kredit {_cn.get('number', '')} dibatalkan · {reason}",
                           order_id=ret["order_id"])
    await pintu_status.tulis_banyak("credit_notes",
        {"return_id": return_id, "status": {"$ne": "void"}},
        {"$set": {"status": "void", "reversed": True, "reversed_at": now,
                  "reversal_reason": reason, "updated_at": now}}, aktor=actor, catatan=reason)
    await gl_service.seimbangkan_uang_muka(ret["order_id"])   # G6-C — piutang yang terbuka lagi ditutup uang muka yang ada
    from services import faktur_koreksi
    await faktur_koreksi.segarkan_aman(ret["order_id"])   # P2-C — dokumen pajak nota yang batal ikut dibuang

    # f) Retur → cancelled + metadata reversal (append-only).
    st.assert_transition(status, st.CANCELLED)
    update = {
        "status": st.CANCELLED, "reversed": True, "reversed_by": actor, "reversed_at": now,
        "reversal_reason": reason, "reversal_je_ids": [j.get("id") for j in rev_jes],
        "stock_adjusted": False, "updated_at": now,
    }
    _fin = _saga.finish_set(update)
    _fin["$push"] = {"status_history": _srt.history_entry(st.CANCELLED, actor, reason, "reverse_settlement")}
    await pintu_status.tulis("sales_returns", {"id": return_id, f"{_saga.LOCK}.token": kunci["token"]}, _fin, aktor=actor, catatan=reason,
                             hanya_dari=status)
    ret = await db.sales_returns.find_one({"id": return_id})
    ret.pop("_id", None)
    ret["_reversal_summary"] = {"reversal_jes": len(rev_jes), "rolls_removed": len(rolls),
                                "outcome": outcome}
    return ret


# ─── R5.4b — REVERSAL WRITE-OFF (un-scrap) roll retur karantina ──────────────

async def reverse_writeoff(return_id: str, actor: str, roll_ids: List[str] = None,
                           reason: str = "", restore_status: str = "available") -> Dict[str, Any]:
    """R5.4b — Batalkan write-off (scrap) roll retur & KEMBALIKAN roll fisik ke stok.

    Untuk tiap roll `damaged` hasil scrap (punya `writeoff_je_id`) milik retur ini:
      a) balik jurnal write-off (source_type='inventory_writeoff') → Dr 1-1300 / Cr 5-9500
         (nilai persediaan GL dipulihkan),
      b) roll dipulihkan: status damaged → `restore_status` (default 'available'), length utuh
         (scrap tak mengurangi length), tandai writeoff_reversed=True,
      c) catat movement `writeoff_reversal` (masuk) + rebuild_balance segmen.

    Append-only & idempotent (roll yg sudah writeoff_reversed dilewati; reverse JE idempotent).
    """
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    q = {"return_id": return_id, "origin_type": "return", "status": "damaged"}
    scrapped = await db.inventory_rolls.find(q, {"_id": 0}).to_list(500)
    if roll_ids:
        want = set(roll_ids)
        scrapped = [r for r in scrapped if r.get("id") in want]
    targets = [r for r in scrapped if (r.get("writeoff_je_id") or r.get("writeoff_tanpa_jurnal"))
               and not r.get("writeoff_reversed")]
    if not targets:
        raise ValueError(
            "Tidak ada roll write-off (scrap) yang bisa dibatalkan untuk retur ini "
            "(hanya roll ber-status 'damaged' dengan jurnal write-off & belum dibalik).")

    # G1-I — scrap mode adaptasi tidak punya jurnal. Batalnya melihat buku: saldo awal sudah dicatat sesudah scrap →
    # berjurnal (`tanpa_asal`), diperiksa dulu sebelum apa pun berubah; belum → tetap tanpa jurnal.
    from services.adaptasi_service import pembatalan_tanpa_jurnal
    tanpa_jurnal: Dict[str, bool] = {}
    tanpa_asal: Dict[str, Dict[str, Any]] = {}
    for r in targets:
        ent, asli = r.get("owner_entity_id") or "", bool(r.get("writeoff_tanpa_jurnal"))
        tanpa_jurnal[r["id"]] = await pembatalan_tanpa_jurnal(ent, asli_tanpa_jurnal=asli,
                                                              waktu_asli=r.get("writeoff_at") or "")
        if asli and not tanpa_jurnal[r["id"]]:
            lbl = f"{r.get('roll_no') or r['id']} (retur {ret.get('number', '')})"
            lines = await gl_service.baris_batal_hapus_persediaan(ent, float(r.get("writeoff_amount") or 0), lbl)
            await gl_service.preflight_entry(lines=lines, entity_id=ent, source_type="inventory_writeoff_reversal")
            tanpa_asal[r["id"]] = {"entity_id": ent, "lines": lines, "label": lbl}

    # INV-ATOMIC-01 — klaim retur SESUDAH target ditentukan, SEBELUM JE dibalik/roll dipulihkan:
    # dua un-scrap bersamaan tidak boleh sama-sama membalik jurnal write-off.
    # G7-T2 — keadaan rollnya saat dibuang ikut tersimpan: mati di tengah diteruskan dari sini.
    from services import atomic_claim as _saga
    from services import niat as _niat
    kunci = await _saga.claim("sales_returns", return_id, "sales_return_reverse_writeoff", actor=actor, niat={
        "pelaku": {"name": actor}, "waktu": now_iso(), "reason": reason, "restore_status": restore_status,
        "roll": [{**_potret_roll(r), **{k: r[k] for k in ("writeoff_unit_cost", "writeoff_base_unit_cost", "writeoff_amount") if k in r},
                  "tanpa_jurnal": tanpa_jurnal[r["id"]], "tanpa_asal": tanpa_asal.get(r["id"])} for r in targets]})
    return await _niat.jalankan("sales_returns", kunci, _batal_buang)


async def lanjutkan_batal_buang(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    return await _niat.teruskan("sales_returns", doc, "sales_return_reverse_writeoff", _batal_buang)


async def _batal_buang(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah batal buang di bawah kunci returnya; tiap langkah aman diulang."""
    from services import atomic_claim as _saga
    from services import return_intake_service as _intake
    return_id, actor, now, reason, restore_status = ret["id"], n["pelaku"]["name"], n["waktu"], n["reason"], n["restore_status"]
    combos: set = set()
    detail: List[Dict[str, Any]] = []
    total = 0.0
    for r in n["roll"]:
        rid = r["id"]
        rev_je = {} if r["tanpa_jurnal"] else await gl_service.jurnal_hasil(await gl_service.post_durable(
            "sales_returns", return_id, lambda r=r, rid=rid: gl_service.jurnal_pertama(gl_service.reverse_document(
                "inventory_writeoff", rid, tanpa_asal=r["tanpa_asal"],
                reason=reason or "Batalkan write-off (un-scrap) roll retur", actor_name=actor)),
            source_type=gl_service.jenis_pembalik("inventory_writeoff"), source_id=rid, field=f"jurnal_batal_buang.{rid}.gl_status",
            raise_on_fail=True)) or {}
        qty = round(float(r.get("length_remaining", r.get("length", 0)) or 0), 2)
        # PK-27 (IV-02) — scrap menolkan biaya roll; batal scrap memulihkannya dari biaya yang disimpan saat scrap.
        # Roll scrap lama (sebelum PK-27, tanpa field simpanan) biayanya memang tidak pernah dinolkan.
        pulih = ({"unit_cost": float(r.get("writeoff_unit_cost") or 0),
                  "base_unit_cost": float(r.get("writeoff_base_unit_cost") or 0)}
                 if "writeoff_unit_cost" in r else {})
        # FIX-10 — CAS `damaged` & belum dibalik (dulu `{id}` saja) + jejak status roll; saldo di bawah.
        # R0 — biaya roll dipulihkan (PK-27) di tulisan yang sama (`extra_set`).
        await _rs.transition(rid, restore_status, from_="damaged", actor=actor, action="writeoff_reversal",
                             reason=f"write-off dibatalkan (un-scrap){': ' + reason if reason else ''}",
                             ref={"type": "sales_return", "id": return_id, "no": ret.get("number", "")},
                             extra_filter={"writeoff_reversed": {"$ne": True}},
                             extra_set={**pulih, "qc_status": "released", "writeoff_reversed": True, "writeoff_reversed_at": now,
                                        "writeoff_reversed_by": actor, "writeoff_reversal_reason": reason,
                                        "writeoff_reversal_je_id": rev_je.get("id", ""),
                                        "writeoff_reversal_je_number": rev_je.get("number", ""),
                                        "unscrapped_from": "damaged"}, rebuild=False)
        if pulih:
            from services import roll_cost_history as _rch
            await _rch.record(r, pulih["unit_cost"], "scrap_writeoff_reversal", actor=actor, ref_type="sales_return",
                              ref_id=return_id, ref_number=ret.get("number", ""),
                              note=f"jurnal pembalik {rev_je.get('number', '')}", kunci=f"{return_id}_{rid}_batal_buang")
        await _intake.catat_mutasi({
            "product_id": r.get("product_id"),
            "warehouse_id": r.get("warehouse_id"), "owner_entity_id": r.get("owner_entity_id"),
            "type": "writeoff_reversal", "movement_type": "writeoff_reversal", "direction": "in",
            "quantity": qty, "unit": r.get("unit") or "", "roll_id": rid,   # audit pola Lurik — satuan roll
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if rid else None),
            "ref_type": "sales_return", "ref_id": return_id, "source_document": return_id,
            "notes": f"Batalkan write-off (un-scrap) roll {r.get('roll_no') or rid} — "
                     f"kembali ke stok ({restore_status})",
            "timestamp": now, **({"adaptasi": True} if r["tanpa_jurnal"] else {})}, (return_id, rid, now, "batal_buang"))
        total = round(total + float(r.get("writeoff_amount", 0) or 0), 2)
        detail.append({"roll_id": rid, "roll_no": r.get("roll_no", ""),
                       "reversal_je": rev_je.get("number", ""),
                       "amount": float(r.get("writeoff_amount", 0) or 0)})
        if r.get("product_id") and r.get("warehouse_id"):
            combos.add((r["product_id"], r["warehouse_id"], r.get("owner_entity_id", "")))
    for (pid, wid, eid) in combos:
        await rebuild_balance(pid, wid, eid)

    await db.sales_returns.update_one({"id": return_id}, _saga.finish_set({
        "updated_at": now, "last_writeoff_reversal_at": now, "last_writeoff_reversal_by": actor}))
    ret = await db.sales_returns.find_one({"id": return_id})
    ret.pop("_id", None)
    ret["_writeoff_reversal_summary"] = {"rolls": len(detail), "amount": total, "detail": detail}
    return ret


# ─── REJECT : (pending_approval|approved|inspecting|inspected) → rejected ────

#: RQC-FIX I1 — penyelesaian per roll yang sudah memindahkan uang (atau terhenti di tengah) mengunci tombol Tolak
UANG_DIPROSES = ("posting", "done")
PESAN_UANG_DIPROSES = ("Uang retur {nomor} sudah diproses Finance ({n} roll). Batalkan penyelesaian uangnya dulu lewat "
                       "Batal / Pembalikan. Retur alur lama selesai sebagai Dibatalkan; retur dua tahap kembali ke "
                       "Disetujui dan sesudah itu bisa ditolak.")
PESAN_UANG_TERHENTI = ("Penyelesaian uang retur {nomor} terhenti di tengah. Tekan Lengkapi, lalu Batal / Pembalikan, "
                       "sebelum menolak retur.")


PESAN_UANG_BERJALAN = ("Uang retur {nomor} sedang diproses, atau terhenti di tengah. Muat ulang sebentar lagi; bila masih "
                       "begitu, ulangi penyelesaiannya sampai tuntas sebelum menolak retur.")


def assert_belum_ada_uang(ret: Dict[str, Any]) -> None:
    """RQC-FIX I1 (spec §5.2: `approved → rejected` hanya sebelum Finance) — retur yang uangnya sudah diproses per roll
    (nota kredit / refund / saldo, nilai transit) tidak boleh ditolak begitu saja: nota & uangnya tetap, gudang disuruh
    mengembalikan barang, nilai tertahan di 1-1300/1-1320. Berlaku untuk DUA alur (retur lama `inspected` dengan
    penyelesaian sebagian punya celah yang sama). → 409 `UANG_RETUR_SUDAH_DIPROSES`, tanpa tulisan."""
    from services.return_qc2_flow import galat
    events = [e for e in ret.get("settlements") or [] if e.get("status") in UANG_DIPROSES]
    if not events and not (ret.get("roll_outcomes") or {}):
        return
    nomor = ret.get("number") or ret.get("id") or ""
    if any(e.get("status") == "posting" for e in events):
        raise galat(409, "UANG_RETUR_SUDAH_DIPROSES", PESAN_UANG_TERHENTI.format(nomor=nomor))
    raise galat(409, "UANG_RETUR_SUDAH_DIPROSES",
                PESAN_UANG_DIPROSES.format(nomor=nomor, n=len(ret.get("roll_outcomes") or {}) or len(events)))


async def reject_return(return_id: str, rejected_by: str, reason: str) -> Dict[str, Any]:
    ret = await db.sales_returns.find_one({"id": return_id})
    if not ret:
        raise ValueError(f"Return {return_id} tidak ditemukan")
    flow = ret.get("flow") or ""   # RQC-FIX I1 — tabel transisi menurut alur dokumen
    st.assert_transition(ret["status"], st.REJECTED, flow)
    assert_belum_ada_uang(ret)
    now = now_iso()
    # CAS juga pada `settlement_seq` dan kunci saga penyelesaian: Finance yang mulai memproses uang di sela pembacaan
    # dan tulisan ini membuat penolakan kalah (dibaca ulang → 409 di atas), bukan menolak retur yang uangnya berjalan.
    from services import niat as _niat
    from services import return_intake_service as _intake
    n = await _intake.mulai_tolak(ret, None, rejected_by, f"Retur {ret.get('number', '')} ditolak: {reason}", now)
    ret = await _srt.transition(return_id, ret["status"], st.REJECTED, actor_name=rejected_by, note=reason,
                                action="reject", set_fields={"outcome": st.OUTCOME_REJECT, "rejected_by": rejected_by,
                                                             "rejected_at": now, "reject_reason": reason},
                                extra_filter={"settlement_seq": ret.get("settlement_seq"),
                                              "saga_lock.action": {"$nin": list(AKSI_UANG)}},
                                flow=flow)
    if not ret:
        await _niat.tutup(n, batal=True)
        cur = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
        assert_belum_ada_uang(cur)
        if (cur.get("saga_lock") or {}).get("action") in AKSI_UANG:   # gaya lama: belum ada barisnya di `settlements`
            raise HTTPException(status_code=409, detail=PESAN_UANG_BERJALAN.format(nomor=cur.get("number") or return_id))
        raise ValueError("Retur baru saja berubah oleh pengguna lain — muat ulang lalu ulangi.")
    # FIX-6 (D5) — retur DITOLAK sebelum settle: roll karantina retur hasil pindai diterima dibalik (roll utuh kembali
    # "di pelanggan", potongan dihapus) — barangnya bukan stok perusahaan.
    rev = await _intake.tuntaskan_tolak(n, ret)
    if rev.get("reversed"):
        ret["_intake_reversed"] = rev
    return ret


# ─── HELPER: resolve warehouse ───────────────────────────────────────────────

async def _resolve_return_warehouse(order_id: str) -> str:
    """Cari warehouse dari outbound task atau fallback ke gudang pertama."""
    # LN-140 — tugas pengambilan ditandai `flow_type` (bukan `type`); dulu selalu meleset
    # sehingga retur jatuh ke gudang PERTAMA grup (bisa gudang khusus PT lain).
    task = await db.wms_tasks.find_one(
        {"order_id": order_id, "$or": [{"flow_type": "outbound"}, {"type": "outbound"}]},
        sort=[("created_at", -1)]
    )
    if task and task.get("warehouse_id"):
        return task["warehouse_id"]
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "entity_id": 1, "allocations": 1}) or {}
    for a in so.get("allocations") or []:
        if a.get("warehouse_id"):
            return a["warehouse_id"]
    if so.get("entity_id"):
        from services import warehouse_scope_service as whs
        rows = await whs.list_for_entity(so["entity_id"], only_active=True)
        if rows:
            return rows[0]["id"]
    wh = await db.warehouses.find_one({}, sort=[("created_at", 1)])
    return wh["id"] if wh else "wh_default"
