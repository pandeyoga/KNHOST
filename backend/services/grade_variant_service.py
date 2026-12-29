"""KODE Task 7 (keputusan pemilik 22 Des, P-12/P-13) — grade hanya lewat kode: GANTI GRADE ROLL = PINDAH VARIAN GRADE.

Produk "bersumbu grade" = produk yang KODE-nya membawa grade (`grade_dalam_kode`): varian berkode baru
`KF-WV26000001-L-ABC-002-A` / `…-002-B` (P-14, 24 Des: kode baru selalu berakhiran grade; kode lama tanpa akhiran dibaca
grade A), atau varian induk format lama yang bersumbu `grade`. Produk khusus
(`MTO-`, `BSK-`, BS kiloan), produk tanpa induk / tanpa sumbu grade, dan karung BS → perilaku lama (grade per roll; label
tetap menulis grade non-A).

Satu pintu (`pindah_varian_grade`, dan bagian yang SAMA di dalam tulisan grade `grade_service.set_roll_grade`):
  PERIKSA  (`periksa`, tanpa tulisan) roll ada di gudang (`STATUS_PINDAH`) dan tidak dipegang dokumen (cadangan
           SO/DO/transfer/makloon, perpindahan) → 409 `GRADE_ROLL_DIPEGANG` "lepaskan cadangan dulu"; varian saudara
           (induk sama, warna & nomor warna sama, grade target) nonaktif → 409 `VARIAN_GRADE_NONAKTIF`. Induk FORMAT
           LAMA tanpa varian grade target (atau induk berkode baru yang diarsipkan) → perilaku lama untuk roll itu (tidak
           pindah, tidak ditolak; label menulis grade-nya). Roll yang menunggu keputusan QC kedatangan /
           karantina TIDAK dipindah di pintu grade: grade finalnya diputus QC → `selaraskan_roll` dari keputusan QC
           (pola `bs_regrade.kait_grade` / `kait_qc`).
  SIAPKAN  (`siapkan`) varian saudara dicari; belum ada (induk berkode baru) → dibuat lewat jalur pembuat varian
           (`product_variant_service.save_product` → kode `kode_varian(artikel, nomor_warna, grade)`; sumbu/pilihan grade
           induk ditambahkan di dalam `family_lock` bila belum ada); dua regrade serentak → satu varian (kunci induk +
           cari ulang). Lot tujuan: lot asal bila roll kembali ke varian asal, selain itu satu lot anak per (lot asal ×
           produk tujuan) lewat `lot_service.resolve_or_create` (pola alih kepemilikan `_rehome_lot_to_owner`: lot
           tidak lintas produk, INV-LOT-05; genealogi ke lot asal).
  TULIS    SATU `find_one_and_update` ber-CAS (produk lama, tidak dipegang, tanpa penanda lain, + CAS pemanggil):
           `product_id`, lot, salinan `sku`/`product_name` roll, dan penanda langkah `ganti_varian_op` — ditulis BERSAMA
           grade bila lewat `set_roll_grade`. Roll tidak pernah setengah pindah.
  LANJUT   (`selesaikan`, idempoten; penanda tetap ada sampai selesai, panggilan berikutnya meneruskan): mutasi
           `ganti_varian_grade` −qty di produk lama & +qty di produk baru (id tetap, `qty_rolls` −1/+1 — saldo laporan
           mutasi per produk tetap cocok dengan roll, `SELISIH_BUKU` 0); saldo kedua segmen dibangun ulang
           (`roll_service.rebuild_balance`) + agregat kedua lot; tag RFID roll (`sku`, `product_id`, `product_name`,
           `lot`); tanda label `label_cetak_ulang` (daftar Cetak & Verifikasi — padam saat label berkode baru tercetak;
           kembali ke kode yang tercetak → padam); satu audit `roll_varian_grade`; penanda dihapus.
HPP / `unit_cost` roll tidak berubah; tanpa jurnal (akun persediaan = `persediaan.persediaan` per PT, bukan per produk).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

import domain_registry as dr
from core_utils import new_id, now_iso
from db import db

logger = logging.getLogger(__name__)

OP = "ganti_varian_op"
MUTASI = "ganti_varian_grade"
AUDIT = "roll_varian_grade"
KHUSUS = ("MTO-", "BSK-")
#: Status roll yang boleh pindah varian grade (ada di gudang, tidak dipesan/dipindah/diproses).
STATUS_PINDAH = ("available", "hold", "blocked", "damaged")
SEBAB_LABEL = "grade_varian"
COBA = 12            # percobaan cari/buat varian saudara saat induk sedang dikunci proses lain
SEWA_TTL = 120       # detik — sewa langkah lanjutan proses yang mati kedaluwarsa (pola `roll_correction` KUNCI_TTL)
JEDA = 0.05          # detik (dikali nomor percobaan)
LOT_SEWA = "ganti_varian_sewa"   # sewa singkat di lot asal saat lot anak dicari/dibuat
LOT_SEWA_TTL = 30    # detik
PESAN_BERUBAH = "Data roll berubah bersamaan — muat ulang lalu ulangi perubahan grade."


def _galat(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def _g(v: Any) -> str:
    """Grade dinormalkan (enum resmi); tidak dikenal → teks huruf besar apa adanya; kosong → ""."""
    raw = str(v or "").strip()
    if not raw:
        return ""
    return dr.normalize_grade(raw)["value"] or raw.upper()


# ── Kode membawa grade? ─────────────────────────────────────────────────────────────────────────────────────────────
def khusus(product: Optional[Dict[str, Any]]) -> bool:
    p = product or {}
    return bool(p.get("bs_kiloan")) or str(p.get("sku") or "").upper().startswith(KHUSUS)


def _sumbu(tpl: Optional[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    return next((a for a in (tpl or {}).get("axes") or [] if a.get("key") == key), None)


def grade_dalam_kode(product: Optional[Dict[str, Any]], tpl: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Grade yang DIBAWA kode produk (P-12), atau None bila kodenya tidak membawa grade (produk khusus, tanpa induk /
    tanpa sumbu grade). Kode format baru: akhiran grade (kode lama tanpa akhiran, sebelum P-14 = "A"). Induk format lama
    bersumbu `grade`: grade varian itu (bagian dari kombinasinya)."""
    p = product or {}
    if not p or khusus(p):
        return None
    from services import kode_produk_service as kps
    d = kps.urai_kode(str(p.get("sku") or ""))
    if d and d["warna"]:
        return d["grade"] or "A"
    if tpl and _sumbu(tpl, "grade") and p.get("template_id") == tpl.get("id"):
        return _g((p.get("variant_attrs") or {}).get("grade") or p.get("grade")) or "A"
    return None


async def _induk(product: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    tid = str(product.get("template_id") or "")
    return await db.product_templates.find_one({"id": tid}, {"_id": 0}) if tid else None


def menunggu_qc(roll: Dict[str, Any]) -> bool:
    """Roll menunggu keputusan QC kedatangan / karantina: grade finalnya diputus QC (sama dengan `bs_regrade`)."""
    return bool(roll.get("qc_task_id")) or roll.get("status") == "quarantine"


# ── PERIKSA ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _periksa_roll(roll: Dict[str, Any]) -> None:
    from services import roll_state
    nomor = roll.get("roll_no") or roll.get("id")
    held = (roll.get("reserved_ref") or float(roll.get("length_reserved") or 0) > 0 or roll.get("length_reservations")
            or roll.get("status") in ("reserved", "committed", "picked", "packed"))
    if held:
        from services.roll_correction_service import _nomor_pencadang
        raise _galat(409, "GRADE_ROLL_DIPEGANG", (
            f"Roll {nomor} sedang dicadangkan untuk {await _nomor_pencadang(roll)} — lepaskan cadangan dulu, baru ubah "
            "grade (grade menentukan kode varian roll)."))
    if (roll.get("active_movement") or {}).get("id"):
        raise _galat(409, "GRADE_ROLL_DIPEGANG", (
            f"Roll {nomor} sedang dalam perpindahan — selesaikan dulu perpindahannya, baru ubah grade (grade "
            "menentukan kode varian roll)."))
    if roll.get("status") not in STATUS_PINDAH:
        raise _galat(409, "GRADE_ROLL_BUKAN_DI_GUDANG", (
            f"Roll {nomor} berstatus {roll_state.label(roll.get('status') or '')} — grade hanya bisa diubah untuk roll "
            "yang ada di gudang (grade menentukan kode varian roll)."))


def _kode_artikel(sku: str) -> Tuple[str, int]:
    """(bagian kode sebelum nomor warna — memuat pemasoknya —, nomor warna) varian berkode baru."""
    from services import kode_produk_service as kps
    return kps.awalan_varian(sku), int((kps.urai_kode(sku) or {})["warna"])


def _opsi_grade(axis: Optional[Dict[str, Any]], grade: str) -> Optional[Dict[str, Any]]:
    for o in (axis or {}).get("options") or []:
        if grade in (_g(o.get("code")), _g(o.get("label")), _g(o.get("value"))):
            return o
    return None


async def _cari_saudara(prod: Dict[str, Any], tpl: Optional[Dict[str, Any]], grade: str) -> Optional[Dict[str, Any]]:
    """Varian saudara (induk sama, warna/nomor warna sama, grade target) — None bila belum ada. P-14 — grade A: varian
    berkode baru `…-002-A` ATAU varian lama yang kodenya belum berakhiran (`…-002`, dibuat sebelum 24 Des) — keduanya
    varian A yang sama, jadi tidak dibuat varian A kedua. VP-1 — saudara mutu wajib milik PEMASOK YANG SAMA: warna yang sama
    dari pemasok lain adalah barang lain walau artikel, nomor warna, dan mutunya sama."""
    from services import kode_produk_service as kps
    from services.varian_pemasok_service import SUMBU_PEMASOK, identitas_varian
    ident = identitas_varian(prod)
    sama_pemasok = {f"variant_options.{SUMBU_PEMASOK}": ident} if ident else {}
    if kps.urai_kode(str(prod.get("sku") or "")):
        artikel, nomor = _kode_artikel(prod["sku"])
        skus = kps.calon_kode_varian(artikel, nomor, grade)
        q: Dict[str, Any] = {"id": {"$ne": prod["id"]}, "$or": [
            {"sku": {"$in": skus}}, {"template_id": prod.get("template_id"), "nomor_warna": nomor, "grade": grade, **sama_pemasok}]}
        sib = await db.products.find_one(q, {"_id": 0})
        if sib and sib.get("template_id") != prod.get("template_id"):
            raise _galat(409, "VARIAN_GRADE_BENTROK", (
                f"Kode {sib.get('sku')} sudah dipakai produk di luar induk {(tpl or {}).get('sku_prefix') or ''} — "
                "periksa data produk sebelum mengubah grade."))
        return sib
    opsi = _opsi_grade(_sumbu(tpl, "grade"), grade)
    if not opsi:
        return None
    q = {"id": {"$ne": prod["id"]}, "template_id": prod.get("template_id"), "variant_options.grade": opsi["code"]}
    for k, v in (prod.get("variant_options") or {}).items():
        if k not in ("grade", "color"):
            q[f"variant_options.{k}"] = v
    warna = _kode_warna(prod, tpl)   # warna saudara WAJIB sama (varian lama tanpa kode pilihan warna ikut dibandingkan)
    async for c in db.products.find(q, {"_id": 0}):
        if _kode_warna(c, tpl) == warna:
            return c
    return None


async def saudara_grade(product_id: str) -> List[Dict[str, Any]]:
    """G1-I (X1-20) — semua varian sebarang berbeda grade (induk & warna sama) yang SUDAH ada, tanpa membuat apa pun.
    Dipakai pemilih roll retur beli: roll yang grade-nya turun sesudah QC tercatat di varian lain dari produk PO-nya."""
    import domain_registry as dr
    prod = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not prod or not prod.get("template_id"):
        return []
    tpl, out = await _induk(prod), {}
    for grade in dr.values_of("grade"):
        try:
            s = await _cari_saudara(prod, tpl, _g(grade))
        except HTTPException:   # kode varian dipakai produk di luar induk: bukan saudara
            continue
        if s:
            out[s["id"]] = s
    return list(out.values())


def _kode_warna(p: Dict[str, Any], tpl: Optional[Dict[str, Any]]) -> str:
    """Kode pilihan warna varian: `variant_options.color`, atau label warna lama dicocokkan ke pilihan sumbu warna induk
    (kode/label/nilai, tanpa peka huruf besar); induk tanpa sumbu warna → label warna apa adanya (huruf besar)."""
    vo = str((p.get("variant_options") or {}).get("color") or "").strip()
    if vo:
        return vo.upper()
    lab = str((p.get("variant_attrs") or {}).get("color") or p.get("color") or "").strip()
    for o in (_sumbu(tpl, "color") or {}).get("options") or []:
        if lab and lab.casefold() in {str(o.get(k) or "").strip().casefold() for k in ("code", "label", "value")}:
            return str(o.get("code") or "").upper()
    return lab.upper()


def _aktif(p: Dict[str, Any]) -> bool:
    return (p.get("status") or "active") == "active" and p.get("is_active", True) is not False


async def periksa(roll: Dict[str, Any], grade: Any) -> Optional[Dict[str, Any]]:
    """PERIKSA tanpa tulisan apa pun. None = roll TIDAK pindah varian (kode produknya tidak membawa grade, grade sama
    dengan grade kode, roll karung, atau menunggu keputusan QC). Selain itu `{prod, tpl, grade, saudara}` (`saudara`
    None = varian akan dibuat). Ditolak → HTTPException 409 (lihat docstring modul)."""
    g = _g(grade)
    if not g or roll.get("bentuk") == "karung" or float(roll.get("length_remaining") or 0) <= 0:
        return None
    prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0})
    if not prod:
        return None
    tpl = await _induk(prod)
    gk = grade_dalam_kode(prod, tpl)
    if gk is None or gk == g or menunggu_qc(roll):
        return None
    from services.product_template_service import induk_kode_baru
    sib = await _cari_saudara(prod, tpl, g)
    if sib is None and not (tpl and induk_kode_baru(tpl) and tpl.get("status", "active") == "active"):
        # Ruling pengendali (22 Des): induk FORMAT LAMA tanpa varian grade target (produksi masih format lama sampai
        # ganti kode) — dan induk berkode baru yang sudah diarsipkan (varian tidak bisa dibuat) — TIDAK ditolak:
        # perilaku lama untuk roll ini (grade per roll, tetap di variannya; label tetap menulis grade-nya karena kodenya
        # membawa grade lain). Menolak di sini memblokir QC / Ubah data grade. Diputus SEBELUM syarat roll (cadangan,
        # status): syarat itu hanya untuk roll yang benar-benar pindah (tinjauan Task 7, butir 1).
        return None
    await _periksa_roll(roll)   # roll AKAN pindah: dicadangkan / dipindah / bukan di gudang → 409
    if sib is not None and not _aktif(sib):
        raise _galat(409, "VARIAN_GRADE_NONAKTIF", (
            f"Varian {sib.get('sku')} (grade {g}) nonaktif — aktifkan dulu di Data SKU, baru ubah grade roll ini."))
    return {"prod": prod, "tpl": tpl, "grade": g, "saudara": sib}


# ── SIAPKAN: varian saudara & lot tujuan ────────────────────────────────────────────────────────────────────────────
#: 409 dari kunci induk / simpan varian yang berarti "proses lain sedang menulis" → cari ulang lalu coba lagi.
KONFLIK = ("SAGA_IN_PROGRESS", "STATE_CHANGED")


def _konflik(exc: BaseException) -> bool:
    """Kalah balapan (kunci induk, kombinasi/SKU sudah dibuat proses lain) — bukan galat isian."""
    from pymongo.errors import DuplicateKeyError
    if isinstance(exc, DuplicateKeyError):
        return True
    if not (isinstance(exc, HTTPException) and exc.status_code == 409):
        return False
    d = exc.detail
    return d.get("code") in KONFLIK if isinstance(d, dict) else True   # teks = kombinasi/SKU sudah dipakai, produk berubah


async def _pastikan_sumbu_grade(tid: str, grade: str, actor_name: str) -> None:
    """Induk berkode baru: pilihan `grade` target ada di sumbu grade induk. Induk tanpa sumbu grade (kode tetap membawa
    grade: `-A`, atau kode lama tanpa akhiran = A) → sumbu grade ditambahkan dan varian yang ada diberi pilihan
    grade-nya (kombinasi dihitung ulang). Di dalam `family_lock` induk (serial dengan generate/simpan varian). Urutan: induk dulu, lalu
    varian — varian yang belum diberi pilihan tetap sah (grade dibaca dari field `grade`), dan langkah ini diulang
    pada panggilan berikutnya."""
    from services import catalog_rules
    from services.product_variant_service import family_lock
    async with family_lock(tid, "grade_varian", actor=actor_name):
        tpl = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
        maks = catalog_rules.batas_pilihan(tpl)
        axes = catalog_rules.normalize_axes(tpl.get("axes") or [], maks)
        gx = _sumbu({"axes": axes}, "grade")
        anak = await db.products.find({"template_id": tid}, {"_id": 0}).to_list(None)
        if gx is None:
            ada = {_g(p.get("grade")) or "A" for p in anak} | {"A", grade}
            urut = sorted(ada, key=lambda x: (dr.grade_rank(x) or 99, x))
            axes.append({"key": "grade", "label": "Grade", "options": [{"code": x, "label": x} for x in urut]})
        elif not _opsi_grade(gx, grade):
            gx["options"].append({"code": grade, "label": grade})
        axes = catalog_rules.normalize_axes(axes, maks)
        if axes != tpl.get("axes"):
            await db.product_templates.update_one({"id": tid}, {"$set": {"axes": axes, "updated_at": now_iso()}})
        baru = {**tpl, "axes": axes}
        for p in anak:
            if "grade" in (p.get("variant_options") or {}):
                continue
            q = dict(p)
            q["variant_attrs"] = {**(p.get("variant_attrs") or {}), "grade": _g(p.get("grade")) or "A"}
            q["variant_options"] = {**(p.get("variant_options") or {})}
            try:
                catalog_rules.combination(baru, q)
            except ValueError as exc:
                raise _galat(409, "VARIAN_GRADE_SUMBU", f"Varian {p.get('sku')}: {exc}") from exc
            await db.products.update_one(
                {"id": p["id"], "updated_at": p.get("updated_at"), "saga_lock": {"$exists": False}},
                {"$set": {k: q[k] for k in ("variant_attrs", "variant_options", "variant_key", "variant_label")}
                 | {"updated_at": now_iso()}})


#: Field varian asal yang disalin ke varian grade baru (kain fisiknya sama; identitas & harga dari induk).
SALIN = ("category", "motif", "stage", "fabric_type", "yarn_count", "yarn_count_system", "supplier", "supplier_id",
         "origin", "versi_pemasok", "base_unit", "gramasi", "lebar", "kg_per_meter", "image", "description", "line_code", "exclusivity",
         "owner_sales_ids", "color", "color_code", "color_name", "color_hex", "lifecycle", "harga_pokok", "design_id",
         "exclusive_customer_id", "uom_conversions", "uom_conversion", "gsm", "width_cm")


async def _buat_saudara(prod: Dict[str, Any], grade: str, actor_name: str) -> Dict[str, Any]:
    """Varian grade baru di induk berkode baru lewat jalur pembuat varian (Task 1): `save_product` menyusun kodenya
    (`kode_varian(artikel, nomor_warna, grade)`, nomor warna = nomor warna varian asal) di dalam kunci induk."""
    from services import base_fabric
    from services import product_variant_service as pvs
    tid = prod["template_id"]
    await _pastikan_sumbu_grade(tid, grade, actor_name)
    tpl = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
    src = await db.products.find_one({"id": prod["id"]}, {"_id": 0}) or prod
    opsi = _opsi_grade(_sumbu(tpl, "grade"), grade) or {"code": grade, "label": grade}
    attrs = {**(src.get("variant_attrs") or {}), "grade": opsi["label"]}
    opts = {**(src.get("variant_options") or {}), "grade": opsi["code"]}
    label = [str(attrs.get(a["key"]) or "") for a in tpl.get("axes") or [] if attrs.get(a["key"])]
    doc: Dict[str, Any] = {k: src[k] for k in SALIN if k in src}
    doc.update({k: src.get(k, "") for k in base_fabric.FIELDS if k in src})
    doc.update({
        "name": f"{tpl.get('name') or ''} {' '.join(label)}".strip(), "variant": " ".join(label) or "Regular",
        "grade": opsi["label"], "price": round(float(tpl.get("base_price") or src.get("price") or 0), 2),
        "status": "active", "media": [], "media_revision": 0, "reorder_point": 0, "reorder_qty": 0,
        "batch_lot_rolls": [], "template_id": tid, "template_name": tpl.get("name") or "", "catalog_version": 2,
        "variant_attrs": attrs, "variant_options": opts,
        "dibuat_dari": {"sebab": "ganti_grade_roll", "product_id": src["id"], "sku": src.get("sku") or ""},
    })
    # Varian baru = salinan kain varian asal: isian domain yang kurang DI VARIAN ASAL (data lama) tidak menghalangi ganti
    # grade (alur QC/gudang) — varian baru ditandai perlu ditinjau (`needs_review` + alasan), bukan ditolak 400.
    # Tinjauan Task 7 — varian buatan SELALU ditandai perlu ditinjau: harganya = harga dasar induk (varian BS tidak boleh
    # terjual dengan harga grade A tanpa dilihat orang).
    # KODE perbaikan I-3 — sampai harganya ditetapkan (Harga per PT) varian ini TIDAK bisa dipesan: `rnd_gate`
    # mengenali `dibuat_dari.sebab` + alasan berpenanda `HARGA_GRADE_PENANDA` (bukan sekadar peringatan).
    from services.rnd_gate import HARGA_GRADE_PENANDA
    dr.apply_normalization(doc)
    cek = dr.validate_product(doc)
    doc.update(needs_review=True, needs_review_reasons=[
        f"Varian grade {opsi['label']} {HARGA_GRADE_PENANDA} — periksa harga jual (sementara = harga dasar induk "
        f"{doc['price']:g}); sampai harganya ditetapkan di Harga per PT varian ini belum bisa dipesan", *cek["needs_review_reasons"],
        *cek["errors"]])
    baru = await pvs.save_product(doc, actor=actor_name, strict=False)
    await _kabari_harga_varian(baru, opsi["label"], src)
    return baru


#: KODE perbaikan I-3 — notifikasi ke pemegang izin ubah produk: varian grade otomatis menunggu penetapan harga.
NOTIF_HARGA = "varian_grade_menunggu_harga"


async def _kabari_harga_varian(prod: Dict[str, Any], grade: str, src: Dict[str, Any]) -> None:
    """Pemegang `pricelist.manage` (per orang, sekali per varian) diberi tahu: varian grade baru menunggu harga. Tidak pernah
    menggagalkan ganti grade (best-effort)."""
    try:
        from services.notification_service import create_addressed
        sku = prod.get("sku") or prod.get("id") or ""
        await create_addressed(
            permission=("pricelist", "manage"), notif_type=NOTIF_HARGA, ref=str(prod.get("id") or ""), dedupe_scope="ever",
            title=f"Varian grade {grade} menunggu harga — {sku}",
            body=(f"Varian {sku} (grade {grade}) dibuat otomatis saat grade roll diubah, dari {src.get('sku') or '-'}. "
                  f"Harganya sementara harga dasar induk ({float(prod.get('price') or 0):g}) dan varian ini belum bisa "
                  "dipesan sampai harganya ditetapkan di Harga per PT.")[:400],
            severity="warning", link="pricelist")
    except Exception:  # noqa: BLE001 — pemberitahuan tidak boleh menggagalkan ganti grade
        logger.exception("[grade_varian] notifikasi harga varian %s gagal dibuat", prod.get("id"))


async def _saudara(info: Dict[str, Any], actor_name: str) -> Tuple[Dict[str, Any], bool]:
    """Varian saudara grade target: yang ada, atau dibuat (induk berkode baru). Dua pemanggil serentak → satu varian
    (yang kalah kunci induk / kombinasi menunggu lalu mencari ulang). → (varian, dibuat?)."""
    prod, g = info["prod"], info["grade"]
    sib = info.get("saudara")
    dibuat = False
    for i in range(COBA):
        if sib is None:
            sib = await _cari_saudara(prod, info["tpl"], g)
        if sib is not None:
            if not _aktif(sib):
                raise _galat(409, "VARIAN_GRADE_NONAKTIF", (
                    f"Varian {sib.get('sku')} (grade {g}) nonaktif — aktifkan dulu di Data SKU, baru ubah grade roll "
                    "ini."))
            return sib, dibuat
        try:
            sib = await _buat_saudara(prod, g, actor_name)
            dibuat = True
        except Exception as exc:  # noqa: BLE001 — hanya konflik (kunci/kombinasi) yang diulang
            if not _konflik(exc):
                raise
            sib = None
            await asyncio.sleep(JEDA * (i + 1))
    raise _galat(409, "VARIAN_GRADE_SIBUK", "Induk produk sedang diubah proses lain — tunggu sebentar lalu ulangi.")


async def _lot_tujuan(roll: Dict[str, Any], ke: Dict[str, Any], actor_name: str) -> Optional[Dict[str, Any]]:
    """Lot roll di produk tujuan: lot asal (kembali ke varian asal), atau satu lot anak per (lot asal × produk tujuan)."""
    if not roll.get("lot_id"):
        return None
    lama = await db.inventory_lots.find_one({"id": roll["lot_id"]}, {"_id": 0})
    if not lama:
        return None
    owner = roll.get("owner_entity_id") or lama.get("owner_entity_id") or ""
    if lama.get("product_id") == ke["id"]:
        return lama
    for pid in lama.get("parent_lot_ids") or []:
        induk = await db.inventory_lots.find_one({"id": pid}, {"_id": 0})
        if induk and induk.get("product_id") == ke["id"] and induk.get("owner_entity_id") == owner:
            return induk
    from services import lot_service
    # Sewa singkat di lot asal: roll-roll satu lot yang diregrade serentak memakai SATU lot anak (tanpa sewa: tiap
    # pemanggil membuat lot anak sendiri). Sewa tidak didapat (proses lain lama) → tetap jalan (lot anak bisa terbelah,
    # data tetap benar).
    from datetime import datetime, timedelta, timezone
    token = new_id("lks")
    sewa = None
    for i in range(COBA):
        basi = (datetime.now(timezone.utc) - timedelta(seconds=LOT_SEWA_TTL)).isoformat()
        sewa = await db.inventory_lots.find_one_and_update(
            {"id": lama["id"], "$or": [{LOT_SEWA: {"$exists": False}}, {f"{LOT_SEWA}.at": {"$lt": basi}}]},
            {"$set": {LOT_SEWA: {"token": token, "at": now_iso()}}}, projection={"_id": 1})
        if sewa:
            break
        await asyncio.sleep(JEDA * (i + 1))
    try:
        return await lot_service.resolve_or_create(
            product_id=ke["id"], owner_entity_id=owner,
            warehouse_id=roll.get("warehouse_id") or lama.get("warehouse_id") or "",
            source="split", source_ref={"type": MUTASI, "id": lama["id"], "number": lama.get("lot_number") or ""},
            supplier_lot=lama.get("supplier_lot") or "", dye_lot=lama.get("dye_lot") or "",
            supplier_id=lama.get("supplier_id") or "", supplier_name=lama.get("supplier_name") or "",
            status=lama.get("lot_status") or "released", actor=actor_name, parent_lot_ids=[lama["id"]])
    finally:
        if sewa:
            await db.inventory_lots.update_one({"id": lama["id"], f"{LOT_SEWA}.token": token}, {"$unset": {LOT_SEWA: ""}})


async def siapkan(roll: Dict[str, Any], grade: Any, *, actor: Optional[Dict[str, Any]] = None, reason: str = "",
                  source: str = "") -> Optional[Dict[str, Any]]:
    """`periksa` + varian saudara (dibuat bila perlu) + lot tujuan → rencana pindah (`syarat`/`tulisan` dipakai
    penulis roll), atau None bila roll tidak pindah. Roll BELUM ditulis."""
    info = await periksa(roll, grade)
    if not info:
        return None
    actor = actor or {}
    nama = actor.get("name") or "Sistem"
    ke, dibuat = await _saudara(info, nama)
    lot = await _lot_tujuan(roll, ke, nama)
    dari = info["prod"]
    op = {"id": new_id("gvg"), "roll_id": roll["id"], "roll_no": roll.get("roll_no") or "",
          "dari": dari["id"], "ke": ke["id"], "kode_lama": dari.get("sku") or "", "kode_baru": ke.get("sku") or "",
          "nama_baru": ke.get("name") or "", "grade_lama": roll.get("grade") or "", "grade": info["grade"],
          "varian_dibuat": dibuat, "qty": round(float(roll.get("length_remaining") or 0), 4),
          "unit": roll.get("unit") or "", "warehouse_id": roll.get("warehouse_id") or "",
          "owner_entity_id": roll.get("owner_entity_id") or "",
          "lot_lama_id": roll.get("lot_id") or "", "lot_lama": roll.get("lot") or "",
          "lot_baru_id": (lot or {}).get("id") or roll.get("lot_id") or "",
          "lot_baru": (lot or {}).get("lot_number") or roll.get("lot") or "",
          "source": source, "reason": (reason or "").strip()[:300],
          "actor": {"id": actor.get("id") or "", "name": nama}, "at": now_iso()}
    return {"op": op, "dari": dari, "ke": ke, "roll": roll}


def syarat(rencana: Dict[str, Any]) -> Dict[str, Any]:
    """Syarat CAS tulisan pindah (digabung `$and` dengan CAS pemanggil): produk lama, roll di gudang & tidak dipegang
    dokumen/perpindahan (keadaan saat diperiksa), tanpa pindah varian lain yang belum selesai."""
    return {"product_id": rencana["op"]["dari"], OP: {"$exists": False}, "status": {"$in": list(STATUS_PINDAH)},
            "reserved_ref": {"$in": [None, {}]}, "length_reserved": {"$not": {"$gt": 0}},
            "active_movement.id": {"$in": [None, ""]}}


def tulisan(rencana: Dict[str, Any]) -> Dict[str, Any]:
    """`$set` tulisan pindah: produk + lot + salinan SKU/nama roll + penanda langkah lanjutan."""
    op, roll = rencana["op"], rencana["roll"]
    out: Dict[str, Any] = {"product_id": op["ke"], "lot_id": op["lot_baru_id"], "lot": op["lot_baru"], OP: op,
                           "updated_at": now_iso()}
    if "sku" in roll:
        out["sku"] = op["kode_baru"]
    if "product_name" in roll:
        out["product_name"] = op["nama_baru"]
    return out


def riwayat(rencana: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Tambahan entri `grade_history` untuk grade yang memindah varian."""
    if not rencana:
        return {}
    op = rencana["op"]
    return {"varian_op": op["id"], "product_id_before": op["dari"], "product_id_after": op["ke"],
            "sku_before": op["kode_lama"], "sku_after": op["kode_baru"]}


# ── LANJUT ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _tandai_label(roll: Dict[str, Any], op: Dict[str, Any]) -> bool:
    """Roll berlabel (ber-tag / pernah dicetak) → `label_cetak_ulang` kode baru. Kode yang tercetak di label = kode lama
    tanda sebelumnya (bila ada), selain itu kode sebelum pindah; sama dengan kode baru (B → A sebelum dicetak ulang) →
    tanda padam. P-14 — "sama" lewat `kode_setara`: label lama `…-002` (tanpa akhiran = A) setara dengan `…-002-A`.
    → label perlu dicetak ulang?"""
    berlabel = bool(roll.get("rfid_tag_id")) or bool(
        await db.roll_label_prints.find_one({"roll_id": roll["id"]}, {"_id": 1}))
    if not berlabel:
        return False
    from services.kode_produk_service import kode_setara
    lama = (roll.get("label_cetak_ulang") or {}).get("kode_lama") or op["kode_lama"]
    if kode_setara(lama) == kode_setara(op["kode_baru"]):
        await db.inventory_rolls.update_one({"id": roll["id"], f"{OP}.id": op["id"]}, {"$unset": {"label_cetak_ulang": ""}})
        return False
    await db.inventory_rolls.update_one({"id": roll["id"], f"{OP}.id": op["id"]}, {"$set": {"label_cetak_ulang": {
        "sebab": SEBAB_LABEL, "kode_lama": lama, "kode_baru": op["kode_baru"], "batch": op["id"], "at": now_iso()}}})
    return True


def pesan(op: Dict[str, Any], label: bool) -> str:
    teks = f"Roll {op.get('roll_no') or ''} pindah ke varian {op['kode_baru']} (grade {op['grade']})".replace("  ", " ")
    if op.get("varian_dibuat"):
        teks += " — varian baru dibuat, periksa harga jualnya"
    return teks + (". Label perlu dicetak ulang dengan kode baru." if label else
                   ". Label roll ini belum pernah dicetak — cetak label dengan kode baru.")


async def _sewa(roll_id: str) -> Optional[Dict[str, Any]]:
    """Klaim langkah lanjutan (`ganti_varian_op.jalan`): hanya SATU proses menjalankannya sekaligus; sewa basi (proses
    mati) kedaluwarsa sesudah `SEWA_TTL` detik. → roll (dengan penanda) atau None (tidak ada penanda / sedang jalan)."""
    from datetime import datetime, timedelta, timezone
    from pymongo import ReturnDocument
    basi = (datetime.now(timezone.utc) - timedelta(seconds=SEWA_TTL)).isoformat()
    return await db.inventory_rolls.find_one_and_update(
        {"id": roll_id, f"{OP}.id": {"$exists": True},
         "$or": [{f"{OP}.jalan": {"$exists": False}}, {f"{OP}.jalan": {"$lt": basi}}]},
        {"$set": {f"{OP}.jalan": now_iso()}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)


async def selesaikan(roll_id: str) -> Optional[Dict[str, Any]]:
    """Langkah lanjutan pindah varian yang tercatat di penanda roll (idempoten; diteruskan bila proses mati; satu proses
    sekaligus lewat sewa `_sewa`). → ringkasan (`ringkas`), atau None bila tidak ada penanda / sedang dijalankan proses
    lain. Galat → sewa dilepas (panggilan berikutnya meneruskan), galat diteruskan."""
    roll = await _sewa(roll_id)
    op = (roll or {}).get(OP)
    if not op:
        return None
    try:
        return await _langkah(roll, op)
    except BaseException:
        await db.inventory_rolls.update_one({"id": roll_id, f"{OP}.id": op["id"]}, {"$unset": {f"{OP}.jalan": ""}})
        raise


async def _langkah(roll: Dict[str, Any], op: Dict[str, Any]) -> Dict[str, Any]:
    from services import lot_service
    from services.movement_service import record_movement
    from services.roll_service import rebuild_balance
    roll_id = roll["id"]
    sumber = {"source_document": f"Ganti grade {op.get('roll_no') or roll_id}: {op['kode_lama']} → {op['kode_baru']}",
              "source_doc_type": MUTASI, "source_doc_id": op["id"], "reason": op.get("reason") or "",
              "actor": op.get("actor") or {}}
    ekstra = {"from_product_id": op["dari"], "to_product_id": op["ke"], "from_sku": op["kode_lama"],
              "to_sku": op["kode_baru"], "grade_before": op.get("grade_lama") or "", "grade_after": op["grade"]}
    for sisi, pid, qty, n, lot, lot_id in (("keluar", op["dari"], -op["qty"], -1, op["lot_lama"], op["lot_lama_id"]),
                                           ("masuk", op["ke"], op["qty"], 1, op["lot_baru"], op["lot_baru_id"])):
        await record_movement(movement_type=MUTASI, quantity=qty, unit=op.get("unit") or "", product_id=pid,
                              warehouse_id=op["warehouse_id"], owner_entity_id=op["owner_entity_id"], roll_id=roll_id,
                              lot=lot, lot_id=lot_id, from_lot=op["lot_lama"], to_lot=op["lot_baru"],
                              movement_id=f"mov_{op['id']}_{sisi}", qty_rolls=n, extra=ekstra, **sumber)
    for pid in (op["dari"], op["ke"]):
        await rebuild_balance(pid, op["warehouse_id"], op["owner_entity_id"])
    lots = sorted({x for x in (op.get("lot_lama_id"), op.get("lot_baru_id")) if x})
    if lots:
        await lot_service.recompute_many(lots)
    await db.rfid_tags.update_many(
        {"roll_id": roll_id, "status": {"$in": ["active", "pending_print"]}},
        {"$set": {"product_id": op["ke"], "sku": op["kode_baru"], "product_name": op.get("nama_baru") or "",
                  "lot": op["lot_baru"], "updated_at": now_iso()}})
    label = await _tandai_label(roll, op)
    if not await db.audit_logs.find_one({"action": AUDIT, "entity_id": roll_id, "after.op_id": op["id"]}, {"_id": 1}):
        from dependencies import audit
        await audit((op.get("actor") or {}).get("name") or "system", AUDIT, "inventory_roll", roll_id, {
            "op_id": op["id"], "roll_no": op.get("roll_no"), "grade_before": op.get("grade_lama"),
            "grade_after": op["grade"], "product_id_before": op["dari"], "product_id_after": op["ke"],
            "sku_before": op["kode_lama"], "sku_after": op["kode_baru"], "varian_dibuat": op.get("varian_dibuat"),
            "lot_before": op["lot_lama"], "lot_after": op["lot_baru"], "qty": op["qty"], "unit": op.get("unit"),
            "source": op.get("source"), "label_cetak_ulang": label}, reason=op.get("reason") or "",
            scope_entity_id=op["owner_entity_id"])
    await db.inventory_rolls.update_one({"id": roll_id, f"{OP}.id": op["id"]}, {"$unset": {OP: ""}})
    return ringkas(op, label)


def ringkas(op: Dict[str, Any], label: bool) -> Dict[str, Any]:
    return {"op_id": op["id"], "roll_id": op["roll_id"], "product_id_before": op["dari"], "product_id": op["ke"],
            "kode_lama": op["kode_lama"],
            "kode_baru": op["kode_baru"], "grade": op["grade"], "varian_dibuat": bool(op.get("varian_dibuat")),
            "label_perlu_cetak_ulang": label, "pesan": pesan(op, label)}


async def lanjutkan(roll: Dict[str, Any]) -> Dict[str, Any]:
    """Penanda pindah varian yang tertinggal (proses mati sesudah tulisan roll) → diteruskan dulu; → roll terbaru."""
    if roll and roll.get(OP):
        await selesaikan(roll["id"])
        return await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}) or roll
    return roll


async def sapu_ganti_varian_macet(limit: int = 200) -> Dict[str, Any]:
    """KODE perbaikan M-3 — penanda `ganti_varian_op` yang TERTINGGAL (proses mati sesudah tulisan roll; tidak ada yang
    membuka roll itu lagi) diselesaikan: penanda lebih tua dari `SEWA_TTL` → `selesaikan` (idempoten; satu proses
    sekaligus lewat sewa). Dipanggil saat server start (`bootstrap`) dan job penjadwal `grade_varian_sweep`. Galat per roll
    dicatat, tidak menghentikan roll lain. → `{selesai, gagal, dilewati}`."""
    from datetime import datetime, timedelta, timezone
    basi = (datetime.now(timezone.utc) - timedelta(seconds=SEWA_TTL)).isoformat()
    ids = [r["id"] async for r in db.inventory_rolls.find(
        {f"{OP}.id": {"$exists": True}, f"{OP}.at": {"$lt": basi}}, {"_id": 0, "id": 1}).limit(max(1, int(limit)))]
    out = {"selesai": 0, "gagal": 0, "dilewati": 0}
    for rid in ids:
        try:
            hasil = await selesaikan(rid)
        except Exception:  # noqa: BLE001 — sewa dilepas `selesaikan`; dicoba lagi pada sapuan berikutnya
            logger.exception("[grade_varian] penanda pindah varian roll %s gagal diselesaikan", rid)
            out["gagal"] += 1
            continue
        out["selesai" if hasil else "dilewati"] += 1   # None = sedang dijalankan proses lain (sewa masih hidup)
    if ids:   # G1-I (X1-15) — terbaca di layar tugas terjadwal
        out["detail"] = f"{out['selesai']} pindah grade diselesaikan" + (f", {out['gagal']} gagal" if out["gagal"] else "")
    return out


def galat_berubah(roll: Dict[str, Any]) -> HTTPException:
    return _galat(409, "ROLL_CHANGED", f"Roll {roll.get('roll_no') or roll.get('id')}: {PESAN_BERUBAH}")


def galat_lanjutan(exc: BaseException) -> HTTPException:
    return _galat(500, "VARIAN_GRADE_TERTUNDA", (
        "Grade dan varian roll sudah tersimpan, tetapi langkah lanjutannya (saldo, mutasi, tag, label) terhenti: "
        f"{str(exc)[:200]}. Ulangi simpan — langkah yang tertunda diteruskan tanpa tercatat dua kali."))


# ── Pintu berdiri sendiri (grade roll sudah tersimpan, mis. keputusan QC kedatangan) ────────────────────────────────
async def pindah_varian_grade(roll_id: str, grade: Any = None, *, actor: Optional[Dict[str, Any]] = None,
                              reason: str = "", source: str = "") -> Optional[Dict[str, Any]]:
    """Pindahkan roll ke varian grade-nya (`grade` kosong = grade roll sekarang). Idempoten: roll yang sudah di varian
    grade-nya → None tanpa tulisan. Ditolak → HTTPException 409 (lihat `periksa`)."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise LookupError(f"Roll {roll_id} tidak ditemukan")
    roll = await lanjutkan(roll)
    g = _g(grade) or _g(roll.get("grade"))
    rencana = await siapkan(roll, g, actor=actor, reason=reason, source=source)
    if not rencana:
        return None
    upd = await db.inventory_rolls.find_one_and_update(
        {"id": roll_id, "grade": roll.get("grade"), "$and": [syarat(rencana)]}, {"$set": tulisan(rencana)},
        projection={"_id": 0, "id": 1})
    if upd is None:
        raise galat_berubah(roll)
    try:   # None = langkah lanjutan sudah diambil proses lain (sewa) — pindahnya tetap berlaku
        return await selesaikan(roll_id) or ringkas(rencana["op"], bool(roll.get("rfid_tag_id")))
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise galat_lanjutan(exc) from exc


async def _tetap_di_kode_lama(roll_ids: List[str]) -> List[str]:
    """PP-17 (PG-719) — roll yang mutunya di bawah kode barangnya, dan kode grade itu belum ada: satu kalimat per barang dan grade, menyebut akibat dan
    jalannya."""
    from services.bs_penjualan import di_bawah_kode
    rolls = [r async for r in db.inventory_rolls.find({"id": {"$in": roll_ids}}, {
        "_id": 0, "id": 1, "roll_no": 1, "grade": 1, "product_id": 1, "status": 1, "qc_task_id": 1}) if not menunggu_qc(r)] if roll_ids else []
    turun, per = await di_bawah_kode(rolls), {}
    for r in rolls:
        if r["id"] in turun:
            per.setdefault((r["product_id"], r["grade"]), []).append(r.get("roll_no") or r["id"])
    out = []
    for (pid, grade), nomor in per.items():
        p = await db.products.find_one({"id": pid}, {"_id": 0, "sku": 1, "grade": 1}) or {}
        sebut = ", ".join(nomor[:6]) + (f" dan {len(nomor) - 6} lainnya" if len(nomor) > 6 else "")
        out.append(f"{len(nomor)} roll grade {grade} ({sebut}) tetap di kode {p.get('sku') or ''} grade {p.get('grade') or ''}, karena barang ini belum punya kode "
                   f"grade {grade}. Rollnya tidak dibagikan sendiri ke pesanan. Sales yang mau menjualnya memilih rollnya di pesanan.")
    return out


async def selaraskan_roll(roll_ids: List[str], *, actor: Optional[Dict[str, Any]] = None, reason: str = "",
                          source: str = "") -> Dict[str, Any]:
    """Mode kait (sesudah grade tersimpan, mis. keputusan QC kedatangan): tiap roll pindah ke varian grade-nya; tidak
    pernah melempar — roll yang tidak bisa pindah tetap di produknya (label tetap menulis grade-nya) dan dilaporkan.
    → `{pindah: [ringkasan], peringatan: [teks]}`."""
    out: Dict[str, Any] = {"pindah": [], "peringatan": []}
    tetap: List[str] = []
    for rid in dict.fromkeys(r for r in roll_ids or [] if r):
        try:
            hasil = await pindah_varian_grade(rid, actor=actor, reason=reason, source=source)
            if hasil:
                out["pindah"].append(hasil)
            else:
                tetap.append(rid)
        except Exception as exc:  # noqa: BLE001 — grade sudah tersimpan; pindah varian dilaporkan, tidak menggagalkan
            d = getattr(exc, "detail", None)
            teks = d.get("message") if isinstance(d, dict) else str(d or exc)
            logger.warning("[grade_varian] roll %s tidak pindah varian: %s", rid, teks)
            out["peringatan"].append(teks)
    try:
        out["peringatan"] += await _tetap_di_kode_lama(tetap)
    except Exception:  # noqa: BLE001 — kabar saja
        logger.exception("[grade_varian] roll di bawah kodenya belum bisa disebut")
    return out


__all__ = ["OP", "MUTASI", "grade_dalam_kode", "khusus", "menunggu_qc", "periksa", "siapkan", "syarat", "tulisan",
           "riwayat", "selesaikan", "ringkas", "lanjutkan", "pindah_varian_grade", "selaraskan_roll",
           "sapu_ganti_varian_macet"]
