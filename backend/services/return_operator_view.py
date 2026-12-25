"""F-11-layar (uji pra-UAT 2026-10-21) — Gudang & QC membuka retur pelanggan untuk scan & QC.

Keputusan pemilik 2026-10-21 (opsi b, terbatas): pemegang `wms.scan` / `qc.inspect` yang TIDAK
memegang `sales_return.view` ("operator") boleh MELIHAT retur yang sedang mereka kerjakan,
bukan dokumen ber-uang:

* daftar & hitungan status hanya `approved` / `inspecting` (barang ditunggu / sedang diperiksa);
* detail & timeline hanya selama tahap itu, plus `inspected` supaya hasil QC yang baru disimpan
  tetap terbaca (status lain → 403);
* semua field uang dibuang (harga, nilai, kompensasi, nota kredit, ongkir, refund, …) dan jalur
  "Penyelesaian uang" timeline tidak dikirim;
* keputusan owner 2026-10-21: foto/video bukti keluhan boleh DIUNDUH (lampiran lain, mis. PDF, tidak).

Pemegang `sales_return.view` tidak tersentuh modul ini sama sekali.

RQC-T10 — retur alur pemeriksaan dua tahap (`flow = "qc2"`, spec §5.3/§5.4): Gudang/QC mengerjakan BARANG (ambil,
terima, kiriman ke Rancamalang, QC) lepas dari status uangnya (`approved` = menunggu Finance; `*_settled` = uang selesai
padahal barang masih berjalan). Retur qc2 tampil di daftar, hitungan, dan detail menurut tahap barang (dokumen atau satu
roll saja di `QC2_STAGES`, atau roll dipegang KN yang harus dikembalikan), apa pun statusnya (`list_filter`,
`detail_allowed`); uang dibuang di kedalaman berapa pun (`QC2_MONEY_KEYS`). Retur lama: perilaku di atas.
"""
from typing import Any, Dict, Tuple

from fastapi import HTTPException, Request

from dependencies import has_permission, require_any_permission
from services import return_qc2_flow as qflow

READ_PERMS = [("sales_return", "view"), ("wms", "scan"), ("qc", "inspect")]
LIST_STATES = ("approved", "inspecting")
DETAIL_STATES = ("approved", "inspecting", "inspected")

# Kata (dipisah "_") yang menandai nilai rupiah atau keputusan uang pada nama field.
MONEY_TOKENS = frozenset({
    "price", "prices", "amount", "amounts", "total", "totals", "subtotal", "value", "values",
    "cost", "costs", "cogs", "hpp", "refund", "refunds", "credit", "credits", "writeoff", "writeoffs",
    "ppn", "vat", "tax", "dpp", "discount", "discounts", "fee", "fees", "compensation", "payout",
    "payment", "payments", "paid", "balance", "landed", "impairment", "obligation", "obligations",
    "grand", "nominal", "rupiah", "idr", "money", "margin", "cash", "journal", "je", "gl", "ar", "ap",
    "account", "settlement", "decision",
})
SAFE_KEYS = frozenset({"point_value", "total_points"})   # bobot & jumlah poin cacat 4-point, bukan rupiah


def is_money_key(key: Any) -> bool:
    k = str(key).lower()
    return k not in SAFE_KEYS and any(t in MONEY_TOKENS for t in k.split("_"))


#: RQC-T10 — dokumen qc2 sesudah Finance membawa keputusan uang yang namanya tidak memuat kata uang: rencana penyelesaian
#: (`settlements`, juga salinannya sesudah pembalikan `settlements_reversed`: sisa tagihan SO asal `source_open`, potongan
#: ongkir `ongkir_*`, pilihan per roll `outcome`), keputusan per roll, ongkir yang ditagih ke pelanggan, kompensasi.
#: Dibuang dari dokumen ber-`flow == "qc2"` beserta SELURUH isinya (di kedalaman berapa pun); dokumen lama tidak berubah.
QC2_MONEY_KEYS = frozenset({"settlements", "settlements_reversed", "roll_outcomes", "ongkir_pelanggan", "compensation",
                            "reversal_je_ids", "source_open"})
QC2_MONEY_TOKENS = frozenset({"outcome", "outcomes", "ongkir"})


def _qc2_money_key(key: Any) -> bool:
    k = str(key).lower()
    return k in QC2_MONEY_KEYS or any(t in QC2_MONEY_TOKENS for t in k.split("_"))


def strip_money(obj: Any, _qc2: bool = False) -> Any:
    if isinstance(obj, dict):
        qc2 = _qc2 or qflow.is_qc2(obj)
        return {k: strip_money(v, qc2) for k, v in obj.items()
                if not is_money_key(k) and not (qc2 and _qc2_money_key(k))}
    if isinstance(obj, list):
        return [strip_money(v, _qc2) for v in obj]
    return obj


async def is_operator(user: Dict[str, Any]) -> bool:
    return not await has_permission(user, "sales_return", "view")


async def reader(request: Request) -> Tuple[Dict[str, Any], bool]:
    """Pembaca retur: (pengguna, operator?). 403 bila tidak memegang satu pun izin baca."""
    user = await require_any_permission(request, READ_PERMS)
    return user, await is_operator(user)


def list_status(status: str) -> Dict[str, Any]:
    """Saringan status daftar operator — status di luar tahap kerja menghasilkan daftar kosong."""
    return {"$in": [s for s in LIST_STATES if not status or s == status]}


# RQC-T10 — tahap barang retur qc2 yang dikerjakan Gudang/QC (dipegang, di gudang, dalam kiriman, di area QC, sudah QC).
QC2_STAGES = ("with_holder", "at_warehouse", "in_transit", "at_qc", "qc_done")


def _qc2_open_q() -> list:
    """Retur qc2 yang barangnya dikerjakan Gudang/QC — sama dengan baris meja Gudang (dihitung per roll): tahap dokumen
    ∈ `QC2_STAGES`, ATAU ada roll di tahap itu (`goods_counts`, mis. satu roll sudah dibawa sementara roll lain masih di
    pelanggan), ATAU ada roll dipegang KN yang harus dikembalikan (`goods_return_pending`, mis. roll Diskon)."""
    return ([{"goods_stage": {"$in": list(QC2_STAGES)}}] + [{f"goods_counts.{s}": {"$gt": 0}} for s in QC2_STAGES]
            + [{"goods_return_pending": {"$gt": 0}}])


def list_filter(status: str) -> Dict[str, Any]:
    """Saringan daftar & hitungan operator (menggantikan saringan `status`, digabung ke kueri). Retur lama: status tahap
    kerja (`list_status`, perilaku lama). Retur qc2: barang dikerjakan Gudang/QC (`_qc2_open_q`) apa pun statusnya;
    status yang diminta (`a` atau `a,b`) tetap menyaring."""
    qc2: Dict[str, Any] = {"flow": qflow.QC2, "$or": _qc2_open_q()}
    diminta = [s for s in str(status or "").split(",") if s]
    if diminta:
        qc2["status"] = {"$in": diminta}
    from services.posisi_retur_saring import saring_pulang_lama   # G4-B — ditolak di truk: diterima dulu lalu dikembalikan
    pulang = {"$and": [saring_pulang_lama(), {"flow": {"$ne": qflow.QC2}}, *([{"status": {"$in": diminta}}] if diminta else [])]}
    return {"$or": [{"flow": {"$ne": qflow.QC2}, "status": list_status(status)}, qc2, pulang]}


def detail_allowed(doc: Dict[str, Any]) -> bool:
    """Operator boleh membuka detail/timeline/lampiran: qc2 → syarat `_qc2_open_q` (dibaca dari dokumen); lama →
    `DETAIL_STATES`."""
    if qflow.is_qc2(doc):
        counts = doc.get("goods_counts") or {}
        return (doc.get("goods_stage") in QC2_STAGES or any(int(counts.get(s) or 0) > 0 for s in QC2_STAGES)
                or int(doc.get("goods_return_pending") or 0) > 0)
    from services.posisi_retur import pulang_lama
    return doc.get("status") in DETAIL_STATES or pulang_lama(doc)


def assert_open_for_operator(doc: Dict[str, Any]) -> None:
    if detail_allowed(doc):
        return
    if qflow.is_qc2(doc):   # RQC-T10
        raise HTTPException(status_code=403, detail=(
            "Gudang/QC hanya membuka retur yang barangnya sedang dibawa, di gudang, dalam kiriman, atau di QC."))
    raise HTTPException(status_code=403, detail=(
        "Gudang/QC hanya membuka retur yang sedang menunggu terima barang atau diperiksa QC."))


MEDIA_PREFIXES = ("image/", "video/")


def assert_operator_download(att: Dict[str, Any]) -> None:
    if not str(att.get("content_type") or "").startswith(MEDIA_PREFIXES):
        raise HTTPException(status_code=403, detail=(
            "Gudang/QC hanya boleh mengunduh foto/video bukti keluhan — lampiran lain dibuka Sales/Admin."))


def operator_timeline(tl: Dict[str, Any]) -> Dict[str, Any]:
    lanes = {k: v for k, v in (tl.get("lanes") or {}).items() if k != "settlement"}
    events = [e for e in tl.get("events") or [] if e.get("lane") in lanes]
    posisi = tl.get("posisi") or {}   # G4-B — tanpa langkah uang dan tanpa hasil uangnya
    return strip_money({**tl, "lanes": lanes, "events": events, "tahap": [t for t in tl.get("tahap") or [] if t["kunci"] != "hasil"],
                        "posisi": {**posisi, "langkah": [x for x in posisi.get("langkah") or [] if x["jalur"] != "uang"]}})
