"""FASE F (PS-12) — **Penjaga lifecycle produk** + resolver kebijakan R&D.

Masalah nyata yang diselesaikan: sebelum fase ini `products.lifecycle` hanya ADA di
`domain_registry` (`in_use: False`) tanpa satu pun penulis/pembaca. Artinya sistem
MENGKLAIM punya daur hidup produk (konsep → labdip/proofing → disetujui → produksi)
padahal produk konsep tetap bisa dijual & dibeli. Modul ini menjadikannya nyata.

Aturan pengaman (KN_31 §1 — supaya G-0…G-4 tidak rusak):
  * `lifecycle` KOSONG/tidak ada = **data lama** = dianggap `produksi` (boleh dipesan).
    Karena itu 17 produk seed & seluruh SO/PR/PO lama TIDAK mungkin ikut terblokir.
  * Penegakan **configurable** lewat registry FASE G-0 (`rnd.lifecycle_enforcement`):
    `off` (abaikan) · `warn` (izinkan + catat peringatan) · `block` (tolak 400).
  * SATU fungsi penjaga dipakai 4 titik (SO · PR · PO · katalog). Tidak ada logika
    lifecycle yang tersebar — supaya tidak ada dua sumber kebenaran.
"""
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from services.config_resolver import value_of

# Satu-satunya lifecycle yang boleh dipesan/dijual.
ORDERABLE: set = {"produksi"}

# Alasan penolakan yang bisa DITINDAK user (bukan "error" buntu).
_REASON = {
    "konsep": "masih konsep R&D (belum ada sample yang disetujui)",
    "labdip": "sedang tahap labdip (menunggu hasil sample warna)",
    "proofing": "sedang tahap proofing (menunggu hasil sample printing)",
    "disetujui": "spesifikasinya sudah disetujui tetapi BELUM dirilis ke produksi",
    "dihentikan": "sudah dihentikan (discontinued)",
}

POLICY_KEYS = (
    "rnd.lifecycle_enforcement",
    "rnd.new_product_default_lifecycle",
    "rnd.spec_approval_roles",
    "rnd.sample_decision_roles",
    "rnd.max_rounds",
    "rnd.round_sla_days",
    "rnd.require_attachment_on_round",
    "rnd.require_design_for_proofing",
    "rnd.require_stage_chain",          # UAT 24 Okt (P4.2) — handfeel → labdip → produk baru
    "rnd.labdip_max_colors",            # UAT 24 Okt (P4.3/P4-K2) — batas warna per labdip
    "rnd.auto_contract_on_decide",
    "rnd.sample_material_from_stock",
    # PS-18 — eskalasi SLA otomatis + bobot nilai (grade) desainer.
    "rnd.sla_escalate_admin_days",
    "rnd.kpi_weight_on_time",
    "rnd.kpi_weight_score",
    "rnd.kpi_weight_acc",
    "rnd.kpi_weight_design",
    "rnd.kpi_penalty_rework",
    "rnd.kpi_penalty_overdue",
)


async def policy(entity_id: str = "") -> Dict[str, Any]:
    """Seluruh kebijakan R&D yang BERLAKU (registry FASE G-0, berlapis per entitas)."""
    ctx = {"entity_id": entity_id or ""}
    from services.config_resolver import resolve_keys
    nilai = await resolve_keys(list(POLICY_KEYS), ctx)   # G5-D — sekali muat; dibaca di setiap buka aplikasi (dulu 57 kueri)
    return {key.split(".", 1)[1]: nilai[key]["value"] for key in POLICY_KEYS}


async def enforcement_mode(entity_id: str = "") -> str:
    mode = await value_of("rnd.lifecycle_enforcement", {"entity_id": entity_id or ""})
    return str(mode or "block").strip().lower()


def lifecycle_of(product: Optional[Dict[str, Any]]) -> str:
    """Lifecycle efektif. Kosong/None → `produksi` (kompatibilitas data lama)."""
    raw = str((product or {}).get("lifecycle") or "").strip().lower()
    return raw or "produksi"


def dirilis(product: Optional[Dict[str, Any]]) -> bool:
    """Produk aktif yang tahap R&D-nya sudah dirilis ke produksi (aturan lama `is_orderable`, tanpa syarat harga). Dipakai
    alur R&D yang memeriksa "SKU konsep yang belum dirilis"."""
    return bool(product) and product.get('status', 'active') == 'active' and lifecycle_of(product) in ORDERABLE


#: KODE perbaikan I-3 (tinjauan akhir 22 Des) — penanda alasan "perlu ditinjau" varian grade yang dibuat OTOMATIS saat
#: grade roll diubah (`grade_variant_service._buat_saudara`); harganya sementara = harga dasar induk (grade A).
SEBAB_VARIAN_GRADE = "ganti_grade_roll"
HARGA_GRADE_PENANDA = "dibuat otomatis saat grade roll diubah"


def menunggu_harga_grade(product: Optional[Dict[str, Any]]) -> bool:
    """Varian grade buatan otomatis (`dibuat_dari.sebab = ganti_grade_roll`) yang tinjauannya MASIH terbuka
    (`needs_review` + alasan penanda harga). Tinjauan = harganya ditetapkan di Harga per PT (PP-08, `pricelist_service._lepas_tanda_harga`).
    Menyimpan isian lain di kartu barangnya tidak melepas penanda ini (PG-085)."""
    p = product or {}
    if (p.get("dibuat_dari") or {}).get("sebab") != SEBAB_VARIAN_GRADE or not p.get("needs_review"):
        return False
    return any(HARGA_GRADE_PENANDA in str(x or "") for x in p.get("needs_review_reasons") or [])


async def _punya_harga_pt(products: Iterable[Dict[str, Any]], entity_id: str) -> set:
    ids = [p["id"] for p in products]
    if not ids or not entity_id:
        return set()
    from services import pricelist_service
    return {pid for pid, h in (await pricelist_service.resolve_many(entity_id, ids)).items() if h["source"] == "entity" and not h.get("ikut_barang")}


def is_orderable(product: Optional[Dict[str, Any]]) -> bool:
    """Boleh dipesan/dijual: dirilis (`dirilis`) DAN bukan varian grade otomatis yang harganya belum ditinjau (I-3)."""
    return dirilis(product) and not menunggu_harga_grade(product)


def alasan_menunggu_harga(product: Optional[Dict[str, Any]]) -> List[str]:
    """Alasan "menunggu harga" yang masih terbuka di varian grade otomatis; [] = tidak menunggu."""
    return [x for x in product.get("needs_review_reasons") or [] if HARGA_GRADE_PENANDA in str(x)] if menunggu_harga_grade(product) else []


async def varian_berharga(entity_id: str) -> set:
    """Varian grade otomatis yang masih menunggu harga di PT lain, tetapi PT ini sudah menetapkan harganya: di PT ini boleh dipesan."""
    from db import db
    if not entity_id or entity_id == "all":
        return set()
    return await _punya_harga_pt([p async for p in db.products.find(
        {"dibuat_dari.sebab": SEBAB_VARIAN_GRADE, "needs_review": True}, {"_id": 0})], entity_id)


def kueri_orderable(kecuali: Iterable[str] = ()) -> Dict[str, Any]:
    """Saringan Mongo yang sama dengan `is_orderable` (G5-D — daftar berhalaman menghitung di server). `kecuali` = `varian_berharga`."""
    return {"$and": [
        {"status": {"$in": ["active", None]}},
        {"$or": [{"lifecycle": {"$in": [None, ""]}}, {"lifecycle": {"$regex": r"^\s*(" + "|".join(sorted(ORDERABLE)) + r")\s*$",
                                                                    "$options": "i"}}]},
        {"$nor": [{"id": {"$nin": list(kecuali)}, "dibuat_dari.sebab": SEBAB_VARIAN_GRADE, "needs_review": True,
                   "needs_review_reasons": {"$regex": HARGA_GRADE_PENANDA}}]}]}


def _label_harga(product: Dict[str, Any]) -> str:
    grade = str(product.get("grade") or (product.get("variant_attrs") or {}).get("grade") or "").strip()
    sku = product.get("sku") or product.get("id") or "produk"
    return f"Varian grade {grade} {sku}".replace("  ", " ") if grade else f"Varian {sku}"


def _nama(product: Dict[str, Any]) -> str:
    name = product.get("name") or product.get("sku") or product.get("id") or "produk"
    sku = product.get("sku") or ""
    return f"{name}" + (f" ({sku})" if sku else "")


def _label(product: Dict[str, Any]) -> str:
    lc = lifecycle_of(product)
    return f"{_nama(product)} — {_REASON.get(lc, lc)}"


async def assert_orderable(products: Iterable[Dict[str, Any]], *, entity_id: str = "",
                           where: str = "dokumen") -> List[str]:
    """Tolak/peringatkan pemakaian produk yang belum sah dipesan.

    Return daftar peringatan (mode `warn`). Mode `block` melempar HTTP 400 dengan
    pesan yang menyebut produk & alasannya, plus jalan keluarnya (rilis ke produksi).
    """
    rows = [p for p in (products or []) if p]
    # KODE perbaikan I-3 — varian grade otomatis yang harganya belum ditinjau SELALU ditolak (aturan harga, bukan tahap
    # R&D: mode penegakan R&D off/warn tidak melonggarkannya) — dulu bisa terjual dengan harga grade A.
    harga = [p for p in rows if dirilis(p) and menunggu_harga_grade(p)]
    berharga = await _punya_harga_pt(harga, entity_id)   # PG-082 — PT ini sudah menetapkan harganya sendiri
    harga = [p for p in harga if p["id"] not in berharga]
    if harga:
        daftar = ", ".join(_label_harga(p) for p in harga[:5]) + (f" (+{len(harga) - 5} lagi)" if len(harga) > 5 else "")
        raise HTTPException(status_code=400, detail=(
            f"{daftar} menunggu penetapan harga — varian ini dibuat otomatis saat grade roll diubah dan harganya "
            f"sementara masih harga grade A, jadi belum boleh masuk {where}. Minta MD atau Manajer menetapkan harganya "
            "di Harga per PT, lalu ulangi."))
    bad = [p for p in rows if not is_orderable(p) and p["id"] not in berharga]
    if not bad:
        return []
    mode = await enforcement_mode(entity_id)
    if mode == "off":
        return []
    # PP-07 — barang yang sudah dihentikan bukan barang yang belum lulus R&D: orangnya dulu disuruh menjalankan R&D.
    henti = [p for p in bad if (p.get("status") or "active") != "active" or lifecycle_of(p) == "dihentikan"]
    belum = [p for p in bad if p not in henti]
    kalimat = []
    if henti:
        kalimat.append(f"{len(henti)} produk sudah dihentikan, jadi tidak bisa masuk {where}: {'; '.join(_nama(p) for p in henti[:5])}. "
                       "Aktifkan lagi di Data SKU bila memang masih dipakai, atau pilih barang lain.")
    if belum:
        kalimat.append(f"{len(belum)} produk belum boleh masuk {where}: {'; '.join(_label(p) for p in belum[:5])}. "
                       "Selesaikan dulu alur R&D (Spesifikasi → Sample → Rilis ke Produksi) "
                       "atau ubah kebijakan di Pusat Pengaturan → R&D & Desain.")
    msg = " ".join(kalimat)
    if mode == "warn":
        return [msg]
    raise HTTPException(status_code=400, detail=msg)


async def assert_orderable_ids(product_ids: Iterable[str], *, entity_id: str = "",
                               where: str = "dokumen") -> List[str]:
    """Versi by-id (dipakai jalur yang belum memuat dokumen produk)."""
    ids = [i for i in {str(x) for x in (product_ids or [])} if i]
    if not ids:
        return []
    from db import db
    rows = await db.products.find(
        {"id": {"$in": ids}},
        {"_id": 0, "id": 1, "sku": 1, "name": 1, "lifecycle": 1, "grade": 1, "variant_attrs.grade": 1,
         "needs_review": 1, "needs_review_reasons": 1, "dibuat_dari": 1},   # KODE perbaikan I-3 — syarat harga varian
    ).to_list(len(ids) + 1)
    return await assert_orderable(rows, entity_id=entity_id, where=where)


async def default_new_lifecycle(entity_id: str = "") -> str:
    """Lifecycle produk yang dibuat LANGSUNG dari Master Produk (bukan lewat R&D).

    Default `produksi` supaya alur master data lama tetap berjalan apa adanya.
    """
    val = await value_of("rnd.new_product_default_lifecycle", {"entity_id": entity_id or ""})
    return str(val or "produksi").strip().lower()
