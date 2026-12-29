"""FASE F · PS-12 — Layanan **SPESIFIKASI PRODUK versi R&D** (`md_specs`).

Alur yang dijamin di sini:
    draft → submit → (review) → approve → PRODUK lahir (lifecycle `disetujui`)
                                        → release → lifecycle `produksi` (boleh dijual)

Kenapa produk baru lahir `disetujui` dan BUKAN langsung `produksi`: KN_18 PS-12
menyatakan produk = **hasil approve spesifikasi**, sedangkan izin dijual/dibeli
adalah keputusan terpisah (rilis). Dengan begitu "barang belum jadi" tidak pernah
bocor ke SO/PR/PO — dijaga `services/rnd_gate.py`.

Tidak ada edit senyap: setiap transisi menulis `timeline[]` + audit log (router).
Semua relasi dokumen memakai `doc_refs_service` (FASE G-4), bukan field ad-hoc.
"""
import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

import domain_registry as dr
from core_utils import new_id, next_doc_number, now_iso, parse_decimal, safe_doc, timeline_entry
from pagination import search_pattern
from db import db
from services import pintu_status
from services import doc_refs_service as refs
from services import rnd_gate
from services import base_fabric
from services.uom_service import lebar_meter
from services import line_scope as _lines      # FASE L — satu pintu normalisasi lini

COLL = "md_specs"
PREFIX = "spec"

SPEC_STATUSES = ("draft", "review", "approved", "rejected")
OPEN_STATUSES = ("draft", "review")


class RndError(ValueError):
    """Kesalahan alur R&D dengan pesan siap tampil (Bahasa Indonesia)."""


class SkuBentrok(RndError):
    """G1-H — kode SKU yang diminta sudah menjadi milik produk lain. Bukan data yang belum lengkap: keputusan sample yang
    sekaligus meng-ACC ditolak di muka, sebelum kontrak lahir."""


class WarnaBeda(RndError):
    """T-31 — varian yang dipilih berwarna lain dari warna labdipnya. Sama seperti `SkuBentrok`: ditolak di muka, sebelum kontrak lahir."""


class IndukWajib(RndError):
    """KODE (R-12) — ACC spesifikasi tanpa induk artikel → 400 `INDUK_WAJIB`. Turunan `RndError` supaya keputusan sample
    yang sekaligus meng-ACC tetap tercatat (pesannya masuk `master_error`); router memakai `detail` berkode."""
    http_status = 400
    PESAN = ("Pilih atau buat induk artikel dulu (PT, kategori, asal, pemasok) untuk spesifikasi ini — kode produk dibuat "
             "otomatis dari induk artikel.")

    def __init__(self) -> None:
        super().__init__(self.PESAN)
        self.detail = {"code": "INDUK_WAJIB", "message": self.PESAN}


def _perlu_ditegaskan(pesan: str) -> HTTPException:
    """T-31 — warnanya mungkin sama ("NAVY" dan "NAVY 5A"): orangnya yang menegaskan, sekali. Kirim lagi dengan `warna_sama`."""
    return HTTPException(409, {"code": "WARNA_PERLU_DITEGASKAN", "message": f"{pesan} Bila memang sama, centang penegasannya lalu setujui lagi."})


async def kode_sku_acc(spec: Optional[Dict[str, Any]], sample: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """KODE (R-12, Task 3) — bagaimana SKU produk lahir bila spesifikasi ini di-ACC, untuk layar ACC (Persetujuan Saya,
    panel Master data, rincian spesifikasi, keputusan pemenang). Hanya membaca; urutan aturannya SAMA dengan
    `approve_spec`:
      * `tanpa_induk` — belum ada induk (spesifikasi / SKU konsep) → ACC ditolak `INDUK_WAJIB`;
      * `konsep`      — SKU konsep yang dipilih dipakai (`sku`);
      * `otomatis`    — induk berkode baru: kode varian dibuat sistem, isian SKU tidak dipakai;
      * `wajib`       — induk berkode format lama: SKU wajib diketik.
    `kontrak_lewat` (T-31) — {number, valid_to} pemenang yang masa berlaku kontraknya sudah lewat: tanggal barunya diminta saat ACC.
    `warna_beda` (T-31) — kalimat penolakan ACC bila varian yang dipilih berwarna lain dari labdipnya; `warna_ragu` — kalimat yang harus
    ditegaskan orangnya. `sample` = sample yang sedang dibuka: bila ia labdip yang belum diputus, warnanya yang menjadi acuan."""
    spec = spec or {}
    target = None
    if spec.get("target_product_id"):
        target = await db.products.find_one({"id": spec["target_product_id"]}, {"_id": 0, "sku": 1, "template_id": 1})
    tid = str(spec.get("template_id") or (target or {}).get("template_id") or "").strip()
    tpl = await db.product_templates.find_one({"id": tid}, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1, "axes": 1}) if tid else None
    out = {"mode": "tanpa_induk", "induk_id": tid if tpl else "", "induk_nama": (tpl or {}).get("name", ""),
           "induk_kode": (tpl or {}).get("sku_prefix", ""), "sku": ""}
    if not tpl:
        return out
    from services.product_template_service import induk_kode_baru
    if target:
        out.update(mode="konsep", sku=target.get("sku", ""))
    else:
        out["mode"] = "otomatis" if induk_kode_baru(tpl) else "wajib"
    pilihan = _warna_pilihan(tpl, spec)
    if pilihan:
        from services import rnd_flow_service as flow
        hasil, pesan, _ = await _nilai_warna(spec, pilihan, await flow.acuan_warna(spec, sample))
        if hasil != flow.SAMA:
            out["warna_beda" if hasil == flow.BEDA else "warna_ragu"] = pesan
    from services.rnd_sample_service import kontrak_lewat
    if spec.get("id") and (lewat := await kontrak_lewat(spec["id"])):
        out["kontrak_lewat"] = lewat
    return out


def _warna_pilihan(tpl: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    """Warna varian yang dipilih spesifikasi, bentuk yang sama dengan hasil `catalog_rules.combination`. {} = induk tanpa sumbu warna."""
    kode = (spec.get("variant_options") or {}).get("color")
    baru = (spec.get("new_axis_values") or {}).get("color") or {}
    opsi = next((o for a in tpl.get("axes") or [] if a.get("key") == "color" for o in [*(a.get("options") or []), baru] if kode and o.get("code") == kode), None)
    return {"color_code": opsi.get("value") or kode, "color_name": opsi.get("label"), "variant_options": {"color": kode}} if opsi else {}


async def _nilai_warna(spec: Dict[str, Any], barang: Dict[str, Any], acuan: Tuple[Dict[str, Any], str]) -> Tuple[str, str, Dict[str, Any]]:
    """(SAMA/RAGU/BEDA, kalimatnya, warna acuannya) untuk varian `barang`; yang sudah ditegaskan orang = SAMA."""
    from services import rnd_flow_service as flow
    target, sebutan = acuan
    hasil = await flow.banding_warna(target, barang)
    if hasil == flow.RAGU and flow.sudah_ditegaskan(spec, target, barang):
        hasil = flow.SAMA
    pesan = "" if hasil == flow.SAMA else (flow.pesan_warna_beda if hasil == flow.BEDA else flow.pesan_warna_ragu)(target, barang, sebutan)
    return hasil, pesan, target


# ─── Helper ───────────────────────────────────────────────────────
async def _color_snapshot(color: Dict[str, Any]) -> Dict[str, Any]:
    """PS-13 & UAT 24 Okt (P4.4) — warna Pustaka, atau warna BARU labdip (nama/hex/Pantone). Aturan & bentuknya di satu
    pintu `color_service.warna_target` (dipakai juga pesanan khusus & permintaan desain)."""
    from services.color_service import warna_target
    try:
        return await warna_target(color) or {"color_id": "", "code": "", "name": "", "hex": ""}
    except ValueError as exc:
        raise RndError(str(exc)) from exc


async def warna_diubah(kirim: Dict[str, Any], kini: Dict[str, Any]) -> Dict[str, Any]:
    """G1-H (X1-06) — warna target yang diubah pada permintaan/spesifikasi. Pantone warna Pustaka milik Pustaka Warna: kode
    yang diketik di sini ditolak dengan petunjuk (dulu diterima tanpa berbekas). Warna baru tetap diisi di sini."""
    kirim, kini = dict(kirim or {}), kini or {}
    ketik = " ".join(str(kirim.get("pantone_code") or "").upper().split())
    if ketik and not any(kirim.get(k) for k in ("color_id", "code", "name", "hex")):
        kirim = {**kini, "pantone_code": ketik}   # hanya Pantone yang dikirim → warnanya tetap
    snap = await _color_snapshot(kirim)
    tersimpan = kini.get("pantone_code") if kini.get("color_id") == snap["color_id"] else ""
    if snap["color_id"] and ketik and ketik not in (snap["pantone_code"], tersimpan):
        raise RndError(f"Kode Pantone warna {snap['code']} · {snap['name']} diubah di Pustaka Warna (Produk & Harga → Pustaka "
                       "Warna), bukan di sini.")
    return snap


async def _design_snapshot(design_id: str, version: int = 0) -> Dict[str, Any]:
    if not design_id:
        return {"design_id": "", "design_code": "", "design_title": "", "design_version": 0}
    row = await db.design_gallery.find_one({"id": design_id}, {"_id": 0})
    if not row:
        raise RndError("Kode desain tidak ditemukan di Master Desain.")
    if (row.get("status") or "") == "retired":
        raise RndError(f"Desain '{row.get('code') or row.get('title')}' sudah di-retire — "
                       "tidak boleh dipakai permintaan baru.")
    return {"design_id": row["id"], "design_code": row.get("code", ""),
            "design_title": row.get("title", ""),
            "design_version": int(version or row.get("version") or 1)}


def _clean_target(target: Dict[str, Any]) -> Dict[str, Any]:
    t = dict(target or {})
    out: Dict[str, Any] = {
        "stage": (t.get("stage") or "finished").strip().lower(),
        "fabric_type": (t.get("fabric_type") or "").strip().lower(),
        "yarn_count": (t.get("yarn_count") or "").strip(),
        "yarn_count_system": (t.get("yarn_count_system") or "").strip(),
        "yarn_material": (t.get("yarn_material") or "").strip().lower(),
        "yarn_ply": str(t.get("yarn_ply") or "").strip(),
        "yarn_twist": (t.get("yarn_twist") or "").strip().upper(),
        "yarn_dye_status": (t.get("yarn_dye_status") or "").strip().lower(),
        "warp_count": (t.get("warp_count") or "").strip(),
        "weft_count": (t.get("weft_count") or "").strip(),
        "grade": (t.get("grade") or "").strip(),
    }
    for num in ("gramasi", "lebar", "epi", "ppi", "reed_width"):
        val = t.get(num)
        out[num] = None if val in (None, "") else parse_decimal(val)
    return out


def _product_draft(spec: Dict[str, Any], sku: str, name: str, price: float) -> Dict[str, Any]:
    """Bentuk dokumen produk dari spesifikasi (dipakai saat ACC)."""
    t = spec.get("target") or {}
    color = spec.get("color_target") or {}
    doc: Dict[str, Any] = {
        "id": new_id("prod"),
        "sku": sku,
        "name": name,
        "category": spec.get("category") or "",
        "base_unit": spec.get("base_unit") or "meter",
        "price": round(float(price or 0), 2),
        "harga_pokok": 0.0,
        "status": "active",
        "stage": t.get("stage") or "finished",
        "fabric_type": t.get("fabric_type") or "",
        "gramasi": t.get("gramasi"),
        "lebar": lebar_meter(t.get("lebar")),  # R&D cm -> product master meter
        "yarn_count": t.get("yarn_count") or "",
        "yarn_count_system": t.get("yarn_count_system") or "",
        "yarn_material": t.get("yarn_material") or "",
        "yarn_ply": t.get("yarn_ply") or "",
        "yarn_twist": t.get("yarn_twist") or "",
        "yarn_dye_status": t.get("yarn_dye_status") or "",
        "grade": t.get("grade") or "",
        "construction": {k: t.get(k) for k in ("epi", "ppi", "warp_count", "weft_count", "reed_width")},
        "color_id": color.get("color_id", "") or "",   # MP-T3 — tertaut pustaka warna, bukan hanya teks
        "color_code": color.get("code", ""), "color_name": color.get("name", ""),
        "color_hex": color.get("hex", ""), "color": color.get("name", ""),
        # FASE F — jejak asal produk (dua arah dengan md_specs).
        "lifecycle": "disetujui",
        "spec_id": spec["id"],
        "design_id": spec.get("design_id", ""),
        "design_version": int(spec.get("design_version") or 0),
        "template_id": spec.get("template_id") or "",
        "variant_attrs": spec.get("variant_attrs") or {},
        "variant_options": spec.get("variant_options") or {},
        "line_code": spec.get("line_code") or "",
        "exclusive_customer_id": spec.get("exclusive_customer_id") or "",
        **{k: spec.get(k, "") for k in base_fabric.FIELDS},
        "image": "", "media": [], "media_revision": 0,
        "batch_lot_rolls": [],
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    return doc


async def _assert_color_lock(color: Dict[str, Any], exclusive_customer_id: str, context: str = "spesifikasi") -> None:
    """Kunci Warna Eksklusif — warna milik pelanggan lain butuh izin manager."""
    from services import color_lock_service as _lock
    try:
        await _lock.assert_can_use(color_id=(color or {}).get("color_id") or "",
                                   target_customer_id=exclusive_customer_id, context=context)
    except _lock.ColorLockError as exc:
        raise RndError(str(exc)) from exc


# ─── CRUD ──────────────────────────────────────────────────────
def opsi_sumbu_baru(tpl: Dict[str, Any], values: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Nilai sumbu baru yang sah untuk induk `tpl`: {sumbu: opsi}. Hanya memeriksa (G1-H X1-05), tidak menulis."""
    import re as _re
    baru: Dict[str, Dict[str, Any]] = {}
    for key, opt in (values or {}).items():
        axis = next((a for a in tpl.get("axes") or [] if a.get("key") == key), None)
        if not axis:
            raise RndError(f"Induk {tpl.get('name', '')} tidak punya sumbu '{key}' — nilai baru hanya bisa ditambahkan "
                           "ke sumbu yang sudah ada.")
        code = str((opt or {}).get("code") or "").strip().upper()
        label = str((opt or {}).get("label") or "").strip()
        if not _re.match(r"^[A-Z0-9][A-Z0-9_.-]{0,39}$", code) or not label:
            raise RndError(f"Nilai baru sumbu '{axis.get('label') or key}': kode (huruf besar/angka) dan label wajib diisi.")
        same = next((o for o in axis.get("options") or [] if o.get("code") == code), None)
        if same:
            if (same.get("label") or "").strip().lower() != label.lower():
                raise RndError(f"Kode '{code}' sudah dipakai '{same.get('label')}' di sumbu {axis.get('label') or key}.")
            continue
        new_opt = {"code": code, "label": label, "value": str((opt or {}).get("value") or code)}
        if (opt or {}).get("hex"):
            new_opt["hex"] = str(opt["hex"]).upper()
        baru[key] = new_opt
    return baru


async def add_axis_values(template_id: str, values: Dict[str, Dict[str, Any]], actor: str = "") -> List[str]:
    """UAT 24 Okt (P5.3) — tambahkan NILAI sumbu baru ke induk (mis. warna baru dari labdip ACC). Sumbu harus sudah
    ada di induk; kode divalidasi unik. Opsi lama tidak pernah diubah (aturan katalog: hanya boleh menambah)."""
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0, "id": 1, "axes": 1, "name": 1})
    if not tpl:
        raise RndError("Induk produk tidak ditemukan.")
    added: List[str] = []
    for key, new_opt in opsi_sumbu_baru(tpl, values).items():
        code = new_opt["code"]
        await db.product_templates.update_one(
            {"id": template_id, "axes": {"$elemMatch": {"key": key, "options.code": {"$ne": code}}}},
            {"$push": {"axes.$.options": new_opt}, "$set": {"updated_at": now_iso()}})
        added.append(f"{key}:{code}")
    return added


async def create_spec(payload: Dict[str, Any], *, entity_id: str, actor: str = "") -> Dict[str, Any]:
    title = (payload.get("title") or "").strip()
    if not title:
        raise RndError("Judul spesifikasi wajib diisi.")
    hint = (payload.get("sample_type_hint") or "labdip").strip().lower()
    if not dr.is_valid("sample_type", hint):
        raise RndError(f"Jenis sample '{hint}' tidak dikenal. "
                       f"Pilihan: {', '.join(dr.values_of('sample_type'))}.")
    target = _clean_target(payload.get("target") or {})
    if not target["fabric_type"]:
        raise RndError("Jenis kain (woven/knit) wajib diisi — dipakai membentuk produk saat ACC.")
    if not dr.is_valid("fabric_type", target["fabric_type"]):
        raise RndError(f"Jenis kain '{target['fabric_type']}' tidak dikenal.")
    if not dr.is_valid("stage", target["stage"]):
        raise RndError(f"Tahap bahan '{target['stage']}' tidak dikenal.")
    color = await _color_snapshot(payload.get("color_target") or {})
    await _assert_color_lock(color, payload.get("exclusive_customer_id") or "")
    design = await _design_snapshot(payload.get("design_id") or "",
                                   int(payload.get("design_version") or 0))
    try:
        fabric = await base_fabric.snapshot(payload.get("base_fabric_template_id"))
    except ValueError as exc:
        raise RndError(str(exc)) from exc
    doc: Dict[str, Any] = {
        "id": new_id(PREFIX),
        "number": await next_doc_number(COLL, "number", "SPEC-", entity_id=entity_id),
        "entity_id": entity_id or "",
        "title": title,
        "status": "draft",
        "lifecycle": "konsep",
        "category": (payload.get("category") or "").strip(),
        "base_unit": (payload.get("base_unit") or "meter").strip(),
        "sku_hint": (payload.get("sku_hint") or "").strip().upper(),
        "sample_type_hint": hint,
        # FASE L — lini kerja MD spesifikasi. Sengaja dari payload (pilihan MD), bukan
        # ditebak dari `fabric_type`: kain woven bisa dikerjakan lini woven MAUPUN
        # printing, jadi menebaknya akan menaruh pekerjaan di papan yang salah.
        "line_code": _lines.norm(payload.get("line_code")),
        "target": target,
        **({"jenis_kain_belum_tahu": True} if payload.get("jenis_kain_belum_tahu") else {}),   # G6-A — pesanan khusus
        "color_target": color,
        **design,
        **fabric,
        "customer_id": (payload.get("customer_id") or "").strip(),
        "exclusive_customer_id": (payload.get("exclusive_customer_id") or "").strip(),
        "so_id": (payload.get("so_id") or "").strip(),
        "target_price": parse_decimal(payload.get("target_price"), 2),
        "notes": payload.get("notes") or "",
        "product_id": "",
        "sample_ids": [],
        "template_id": payload.get("template_id") or "",
        "target_product_id": payload.get("target_product_id") or "",
        "variant_attrs": payload.get("variant_attrs") or {},
        "variant_options": payload.get("variant_options") or {},
        "new_axis_values": payload.get("new_axis_values") or {},   # UAT 24 Okt (P5.3)
        "attachments": [],
        "refs": [],
        "timeline": [timeline_entry("created", "Spesifikasi dibuat (draft)", actor)],
        "created_by": actor, "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db[COLL].insert_one(dict(doc))
    if doc["so_id"]:
        await refs.safe_link(("md_spec", doc["id"]), ("sales_order", doc["so_id"]), "parent",
                             note="permintaan pelanggan")
    if doc.get("design_id"):
        from services import design_studio_service as _studio
        await _studio.log_external(doc["design_id"], actor, "spec_linked",
                                   f"Spesifikasi {doc['number']} — {title} dibuat dengan desain ini",
                                   spec_id=doc["id"], spec_number=doc["number"])
    return safe_doc(doc)


async def get_spec(spec_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db[COLL].find_one({"id": spec_id}, {"_id": 0, "saga_lock.niat": 0}))   # isian ACC yang sedang berjalan bukan untuk layar


async def list_specs(query: Dict[str, Any], *, q: str = "", status: str = "",
                     lifecycle: str = "", limit: int = 200) -> List[Dict[str, Any]]:
    flt = dict(query or {})
    if status:
        flt["status"] = status
    if lifecycle:
        flt["lifecycle"] = lifecycle
    if q:
        rx = {"$regex": search_pattern(q), "$options": "i"}
        flt["$or"] = [{"number": rx}, {"title": rx}, {"sku_hint": rx},
                      {"color_target.name": rx}, {"color_target.code": rx}]
    rows = await db[COLL].find(flt, {"_id": 0, "saga_lock.niat": 0}).sort("created_at", -1).to_list(limit)
    return [safe_doc(r) for r in rows]


async def patch_spec(spec_id: str, payload: Dict[str, Any], actor: str = "") -> Dict[str, Any]:
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0})
    if not cur:
        raise RndError("Spesifikasi tidak ditemukan.")
    if cur.get("status") not in OPEN_STATUSES:
        raise RndError(f"Spesifikasi berstatus '{cur.get('status')}' tidak bisa diubah. "
                       "Buat spesifikasi baru bila targetnya berbeda (jejak tetap utuh).")
    data: Dict[str, Any] = {}
    for key in ("title", "category", "base_unit", "sku_hint", "customer_id", "so_id", "notes", "template_id", "target_product_id", "variant_attrs", "variant_options",
                "new_axis_values"):
        if payload.get(key) is not None:
            data[key] = payload[key]
    if payload.get("sample_type_hint"):
        hint = str(payload["sample_type_hint"]).strip().lower()
        if not dr.is_valid("sample_type", hint):
            raise RndError(f"Jenis sample '{hint}' tidak dikenal.")
        data["sample_type_hint"] = hint
    if payload.get("target") is not None:
        merged = {**(cur.get("target") or {}), **(payload["target"] or {})}
        data["target"] = _clean_target(merged)
        if payload["target"].get("fabric_type"):   # G6-A — sudah ditentukan R&D
            data["jenis_kain_belum_tahu"] = False
    if payload.get("color_target") is not None:
        data["color_target"] = await warna_diubah(payload["color_target"], cur.get("color_target"))
        await _assert_color_lock(data["color_target"], cur.get("exclusive_customer_id") or "")
    if payload.get("design_id") is not None:
        data.update(await _design_snapshot(payload["design_id"],
                                          int(payload.get("design_version") or 0)))
    if payload.get("target_price") is not None:
        data["target_price"] = parse_decimal(payload["target_price"], 2)
    if payload.get("base_fabric_template_id") is not None:
        try:
            data.update(await base_fabric.snapshot(payload["base_fabric_template_id"]))
        except ValueError as exc:
            raise RndError(str(exc)) from exc
    data["updated_at"] = now_iso()
    await db[COLL].update_one({"id": spec_id}, {
        "$set": data,
        "$push": {"timeline": timeline_entry("updated", "Spesifikasi diperbarui", actor)}})
    return await get_spec(spec_id)


# ─── Transisi ──────────────────────────────────────────────────
async def submit_spec(spec_id: str, actor: str = "") -> Dict[str, Any]:
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0})
    if not cur:
        raise RndError("Spesifikasi tidak ditemukan.")
    if cur.get("status") != "draft":
        raise RndError(f"Hanya spesifikasi draft yang bisa diajukan (sekarang '{cur.get('status')}').")
    await pintu_status.tulis(COLL, {"id": spec_id}, {
        "$set": {"status": "review", "submitted_by": actor, "submitted_at": now_iso(),
                 "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("submitted", "Diajukan untuk persetujuan", actor)}}, hanya_dari="draft")
    return await get_spec(spec_id)


#: KP-T4 — kunci kebijakan peran lama → jenis dokumen Aturan Persetujuan (`approval_kinds.py`).
_POLICY_KIND = {"spec_approval_roles": "rnd_spec", "sample_decision_roles": "rnd_sample",
                "release_roles": "rnd_spec.rilis"}


async def _decision(actor: Dict[str, Any], policy_key: str, entity_id: str) -> Dict[str, Any]:
    from services import approval_policy_service as _aps
    return await _aps.can_decide(_POLICY_KIND[policy_key], entity_id or None, 0, actor or {}, check_permission=False)


async def role_allowed(actor: Dict[str, Any], policy_key: str, entity_id: str) -> bool:
    """Jawaban pemeriksa kebijakan peran TANPA melempar. PR-T7 — dipakai `_assert_role` DAN bendera `caps` pada jawaban
    rincian sample, supaya tombol layar dan penolakan server selalu sepakat. KP-T4 — aturannya dari Aturan Persetujuan
    (dulu kunci `rnd.spec_approval_roles` / `rnd.sample_decision_roles`)."""
    return bool((await _decision(actor, policy_key, entity_id))["allowed"])


async def _assert_role(actor: Dict[str, Any], policy_key: str, entity_id: str, what: str) -> None:
    """Wewenang tidak bisa dilangkahi lewat endpoint. KP-T4 — peran yang boleh dibaca dari Aturan Persetujuan. Izin pintu
    diperiksa routernya."""
    res = await _decision(actor, policy_key, entity_id)
    if not res["allowed"]:
        raise RndError(res["message"])


async def _rancang_produk(cur: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any],
                          acuan: Optional[Tuple[Dict[str, Any], str]] = None) -> Dict[str, Any]:
    """Semua pemeriksaan ACC spesifikasi dan rancangan produknya, TANPA menulis apa pun (G1-H X1-05). `acuan` = jawaban
    `rnd_flow_service.acuan_warna` yang sudah dihitung pemutus sample; kosong = dibaca dari spesifikasinya."""
    if cur.get("status") not in ("review", "draft"):
        raise RndError(f"Spesifikasi berstatus '{cur.get('status')}' tidak bisa disetujui lagi.")
    await _assert_role(actor, "spec_approval_roles", cur.get("entity_id", ""),
                       "menyetujui spesifikasi")
    actor_name = (actor or {}).get("name", "")
    name = (payload.get("name") or cur.get("title") or "").strip()
    target_product = None
    if cur.get('target_product_id'):
        from services.catalog_access import product_for
        target_product = await product_for(actor, cur['target_product_id'])
        if target_product.get('spec_id') or rnd_gate.dirilis(target_product):   # KODE perbaikan I-3 — tahap R&D saja
            raise RndError('SKU ini sudah dirilis atau memiliki spesifikasi. Pilih SKU konsep yang belum terhubung.')
    # KODE (R-12) — produk biasa lahir dari induk artikel (spesifikasi, atau SKU konsep yang dipilih). Tanpa induk → 400
    # `INDUK_WAJIB` sebelum apa pun ditulis (dulu: induk cadangan + SKU `RND-…`).
    tid = str(cur.get("template_id") or (target_product or {}).get("template_id") or "").strip()
    if not tid:
        raise IndukWajib()
    from services.catalog_access import template_for
    from services.product_template_service import induk_kode_baru
    parent = await template_for(actor, tid, manage=True)
    from services import rnd_required_tests as rtests   # W2-REQ-03 — peringatan, bukan blokir
    tests_gap = await rtests.for_spec(cur)
    tests_override = rtests.resolve(tests_gap, payload.get("override_reason"), actor_name, "ACC spesifikasi")
    if target_product:
        sku = target_product['sku']
    elif induk_kode_baru(parent):
        # Kode varian dibuat penyusun kode di `save_product` (artikel + nomor warna + grade); isian SKU / `sku_hint`
        # layar lama diabaikan. SKU yang lahir dibaca dari hasil simpan (`prod["sku"]`) untuk semua jejak di bawah.
        sku = ""
    else:
        # Induk format lama (sebelum diganti kodenya): SKU diketik seperti POST /products — tanpa cadangan `RND-`.
        sku = (payload.get("sku") or cur.get("sku_hint") or "").strip().upper()
        if not sku:
            raise RndError(f"Induk {parent.get('name') or tid} masih berkode format lama — isi Kode SKU, atau pilih induk "
                           "artikel berkode baru (kode produk dibuat otomatis).")
        if await db.products.find_one({"sku": sku}, {"_id": 0, "id": 1}):
            raise SkuBentrok(f"SKU '{sku}' sudah dipakai produk lain. Isi kode SKU yang berbeda.")
        from services import kode_produk_service as _kps   # KODE (Task 4) — kode lama produk lain bukan SKU baru
        _lama = await _kps.pemilik_kode_lama(sku)
        if _lama:
            raise SkuBentrok(_kps.pesan_kode_lama(sku, _lama))
    opsi_baru = opsi_sumbu_baru(parent, cur["new_axis_values"]) if cur.get("new_axis_values") else {}
    prod = _product_draft(cur, sku, name, payload.get("price") or cur.get("target_price") or 0)
    prod["template_id"] = tid
    if target_product:
        prod["price"] = target_product.get("price") or prod.get("price") or 0   # A13 — harga barang yang sudah ada tidak ditulis dari sini
        prod = {**target_product, **prod, 'id': target_product['id'], 'media': target_product.get('media', []), 'image': target_product.get('image', '')}
    from services import product_variant_service as pvs
    prod['exclusivity'] = parent.get('exclusivity') or 'umum'
    prod['owner_sales_ids'] = parent.get('owner_sales_ids') or []
    prod['line_code'] = parent.get('line_code') or prod.get('line_code', '')
    await pvs.prepare(prod, actor_name, opsi_baru=opsi_baru)
    from services import rnd_flow_service as flow
    hasil, pesan, target_warna = await _nilai_warna(cur, prod, acuan or await flow.acuan_warna(cur))
    if hasil == flow.BEDA:
        raise WarnaBeda(pesan)
    if hasil == flow.RAGU and not payload.get("warna_sama"):
        raise _perlu_ditegaskan(pesan)
    check = dr.validate_product(prod)
    if check["errors"]:
        raise RndError("Spesifikasi belum lengkap untuk menjadi produk: " + " ".join(check["errors"]))
    prod["needs_review"] = check["needs_review"]
    prod["needs_review_reasons"] = check["needs_review_reasons"]
    return {"prod": prod, "target_product": target_product, "tid": tid, "sku": sku, "name": name,
            "tests_gap": tests_gap, "tests_override": tests_override,
            "warna_ditegaskan": flow.catat_tegas(target_warna, prod, actor_name) if hasil == flow.RAGU else None}


async def periksa_persetujuan(spec_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                              warna: Optional[Dict[str, Any]] = None, acuan: Optional[Tuple[Dict[str, Any], str]] = None) -> None:
    """G1-H (X1-05) — apakah `approve_spec` akan berhasil dengan isian ini? Tidak menulis apa pun; galatnya sama. `warna` =
    warna yang akan ditulis labdip pemenang ke spesifikasi sebelum ACC-nya; `acuan` = warna acuan yang juga dipakai ACC-nya nanti."""
    from services import product_variant_service as pvs
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0}) or {}
    if warna:
        cur["color_target"] = warna
    await _periksa_masa_berlaku(spec_id, payload)
    await pvs.check_duplicate((await _rancang_produk(cur, payload, actor, acuan))["prod"])


async def _periksa_masa_berlaku(spec_id: str, payload: Dict[str, Any]) -> None:
    """T-31 — pemenang yang masa berlaku kontraknya sudah lewat: tanggal barunya diminta sebelum barangnya lahir, supaya kontraknya ikut lahir."""
    from services.rnd_sample_service import kontrak_lewat, tanggal_berlaku
    lewat = await kontrak_lewat(spec_id)
    if lewat and not tanggal_berlaku(payload.get("contract_valid_to")):
        from services.book_date import tanggal_panjang
        raise HTTPException(409, {"code": "KONTRAK_LEWAT", "message": (
            f"Masa berlaku harga pemenang {lewat['number']} sudah lewat ({tanggal_panjang(lewat['valid_to'])}). Isi tanggal berlaku yang baru, hari ini atau "
            "sesudahnya, supaya kontraknya dibuat bersama barangnya.")})


AKSI_ACC = "rnd_catalog_approve"


async def approve_spec(spec_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                       acuan: Optional[Tuple[Dict[str, Any], str]] = None) -> Dict[str, Any]:
    """ACC spesifikasi → **produk lahir** berstatus `disetujui` (belum boleh dijual). `acuan` = warna acuan yang sudah dipakai pemeriksaan
    di mukanya (keputusan pemenang yang sekaligus meng-ACC).

    T-31 — kuncinya menyimpan isian ACC dan hidup sampai sample pemenangnya terikat (kontrak, barang pemasok, rute). Server mati di
    tengah → diteruskan penyapu atau ACC berikutnya (`lanjutkan_acc`), sekali saja."""
    from services import atomic_claim as saga
    from services import niat
    from services import product_variant_service as pvs
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0})
    if not cur:
        raise RndError("Spesifikasi tidak ditemukan.")
    kunci = cur.get(saga.LOCK) or {}
    if kunci.get("action") == AKSI_ACC:
        if not ("niat" in kunci and saga.terhenti(kunci)):
            await saga.tolak_kalah(COLL, spec_id)
        await lanjutkan_acc(cur, actor)
        cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0})
    actor_name = (actor or {}).get("name", "")
    if cur.get("status") == 'approved' and cur.get('product_id'):
        old = await db.products.find_one({'id': cur['product_id']}, {'_id': 0})
        if old:
            await _ikat_yang_tertinggal(cur, payload, actor)
            return {'spec': await get_spec(spec_id), 'product': safe_doc(old)}
    await _periksa_masa_berlaku(spec_id, payload)
    if acuan is None:
        from services import rnd_flow_service as flow
        acuan = await flow.acuan_warna(cur)
    r = await _rancang_produk(cur, payload, actor, acuan)
    lk = await saga.claim(COLL, spec_id, AKSI_ACC, precondition={'status': {'$in': ['draft', 'review']}}, actor=actor_name, niat={
        "isi": json.loads(json.dumps(payload, default=str)), "pelaku": niat.pelaku(actor), "acuan": list(acuan), "produk": r["prod"]["id"],
        "catatan": {"required_tests_check": r["tests_gap"], "required_tests_override": r["tests_override"],
                    **({"warna_ditegaskan": r["warna_ditegaskan"]} if r["warna_ditegaskan"] else {})}})
    try:
        if cur.get("new_axis_values"):
            await add_axis_values(r["tid"], cur["new_axis_values"], actor_name)   # UAT 24 Okt (P5.3)
        prod = await pvs.save_product(r["prod"], actor=actor_name, existing=r["target_product"], entity_id=cur.get('entity_id', ''))
    except Exception:
        await saga.release(COLL, spec_id)
        raise
    try:
        doc = await _catat_lahir(lk, prod)
    except Exception as exc:
        # SKU tertulis tapi relasi belum selesai: jangan lepas kunci atau mengulang penciptaan.
        await saga.mark_failed(COLL, spec_id, str(exc))
        raise
    await niat.akibat(COLL, doc, _akibat_acc)
    return {"spec": await get_spec(spec_id), "product": safe_doc(prod)}


async def _catat_lahir(lk: Dict[str, Any], prod: Dict[str, Any]) -> Dict[str, Any]:
    """Tulis status disetujui beserta barangnya, di bawah kunci ACC yang tetap terpasang. → spesifikasinya."""
    from services import atomic_claim as saga
    from services import rnd_required_tests as rtests
    n, sku = lk[saga.LOCK]["niat"], prod.get("sku") or ""   # KODE — SKU yang benar-benar lahir (kode baru dari penyusun kode), bukan isian/RND-
    nama, catatan = n["pelaku"].get("name", ""), n["catatan"]
    doc = await db[COLL].find_one_and_update({"id": lk["id"], f"{saga.LOCK}.token": lk[saga.LOCK]["token"]}, {
        "$set": {"status": "approved", "lifecycle": "disetujui", "product_id": prod["id"],
                 "template_id": prod['template_id'], 'variant_attrs': prod['variant_attrs'], 'variant_options': prod['variant_options'],
                 "product_sku": sku, "approved_by": nama, "approved_at": now_iso(), **catatan, "updated_at": now_iso()},
        "$push": {"timeline": {"$each": rtests.timeline_of(catatan["required_tests_override"]) + ([timeline_entry(
            "color_confirmed", f"Warna {prod.get('color_name') or ''} ditegaskan sama dengan labdipnya", nama)] if catatan.get("warna_ditegaskan") else []) + [timeline_entry(
                "approved", f"Disetujui → produk {sku} lahir (belum boleh dijual)", nama, n["isi"].get("note") or "")]}}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        await saga.tolak_kalah(COLL, lk["id"])
    return doc


async def _akibat_acc(doc: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Yang mengikuti barangnya lahir: eksklusif pesanan khusus, sample pemenangnya terikat, dan riwayat desainnya. Aman diulang."""
    from services import design_studio_service as _studio
    from services import rnd_sample_service as _samples
    from services import special_order_link as _odl
    pid, sku, pelaku = doc["product_id"], doc.get("product_sku", ""), n["pelaku"]
    await _odl.link_for_spec(doc["id"], pid)   # SKU dari Pesanan Khusus → katalog eksklusif pelanggan
    await _samples.bind_decided_samples(doc["id"], pid, sku, pelaku.get("name", ""), n["isi"].get("contract_valid_to") or "")   # pemenang sudah dipilih lebih dulu
    if doc.get("design_id") and not await db.design_gallery.find_one({"id": doc["design_id"], "timeline": {"$elemMatch": {"product_id": pid, "spec_id": doc["id"]}}}, {"_id": 1}):
        nama = (await db.products.find_one({"id": pid}, {"_id": 0, "name": 1}) or {}).get("name") or ""
        await _studio.log_external(doc["design_id"], pelaku, "master_product_created",
                                   f"Spesifikasi {doc.get('number')} disetujui → master produk {sku}"
                                   + (f" — {nama}" if nama else "") + " lahir (belum boleh dijual)",
                                   spec_id=doc["id"], spec_number=doc.get("number", ""),
                                   product_id=pid, product_sku=sku, product_name=nama)


async def lanjutkan_acc(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    """T-31 — ACC yang prosesnya mati: barang yang sudah lahir dipakai, lalu statusnya dan ikatan sample-nya dituntaskan."""
    from services import niat
    return await niat.teruskan(COLL, doc, AKSI_ACC, _teruskan_acc)


async def _teruskan_acc(lk: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import product_variant_service as pvs
    if lk.get("status") != "approved" or not lk.get("product_id"):
        prod = await db.products.find_one({"id": n["produk"], "spec_id": lk["id"]}, {"_id": 0})
        if not prod:
            r = await _rancang_produk(lk, n["isi"], n["pelaku"], tuple(n["acuan"]))
            if lk.get("new_axis_values"):
                await add_axis_values(r["tid"], lk["new_axis_values"], n["pelaku"].get("name", ""))
            prod = await pvs.save_product({**r["prod"], "id": n["produk"]}, actor=n["pelaku"].get("name", ""), existing=r["target_product"], entity_id=lk.get("entity_id", ""))
        lk = await _catat_lahir(lk, prod)
    await _akibat_acc(lk, n)


async def _ikat_yang_tertinggal(cur: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """ACC diulang pada spesifikasi yang barangnya sudah lahir: sample pemenang yang belum terikat dituntaskan."""
    from services import atomic_claim as saga
    from services import niat
    from services.rnd_sample_service import belum_terikat
    if not await belum_terikat(cur["id"], cur["product_id"]):
        return
    await _periksa_masa_berlaku(cur["id"], payload)
    lk = await saga.claim(COLL, cur["id"], AKSI_ACC, precondition={"status": "approved", "product_id": cur["product_id"]}, actor=(actor or {}).get("name", ""),
                          niat={"isi": json.loads(json.dumps(payload, default=str)), "pelaku": niat.pelaku(actor)})
    await niat.akibat(COLL, lk, _akibat_acc)


async def reject_spec(spec_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0})
    if not cur:
        raise RndError("Spesifikasi tidak ditemukan.")
    if cur.get("status") not in OPEN_STATUSES:
        raise RndError("Hanya spesifikasi yang masih terbuka bisa ditolak.")
    await _assert_role(actor, "spec_approval_roles", cur.get("entity_id", ""),
                       "menolak spesifikasi")
    name = (actor or {}).get("name", "")
    await pintu_status.tulis(COLL, {"id": spec_id}, {
        "$set": {"status": "rejected", "reject_reason": reason, "rejected_by": name,
                 "rejected_at": now_iso(), "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("rejected", "Ditolak", name, reason)}}, hanya_dari=cur["status"])
    return await get_spec(spec_id)


async def release_product(spec_id: str, actor: Dict[str, Any], note: str = "",
                          override_reason: str = "") -> Dict[str, Any]:
    """Rilis ke produksi → produk boleh dipesan/dijual (lifecycle `produksi`)."""
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0})
    if not cur:
        raise RndError("Spesifikasi tidak ditemukan.")
    if cur.get("status") != "approved" or not cur.get("product_id"):
        raise RndError("Hanya spesifikasi yang sudah disetujui (dan sudah punya produk) "
                       "bisa dirilis ke produksi.")
    await _assert_role(actor, "release_roles", cur.get("entity_id", ""),
                       "merilis produk ke produksi")
    name = (actor or {}).get("name", "")
    if cur.get('lifecycle') == 'produksi':
        return {'spec': safe_doc(cur), 'product': safe_doc(await db.products.find_one({'id': cur['product_id']}, {'_id': 0}))}
    from services import rnd_required_tests as rtests   # W2-REQ-03
    tests_gap = await rtests.for_spec(cur)
    tests_override = rtests.resolve(tests_gap, override_reason, name, "Rilis produk")
    from services import atomic_claim as saga
    from services.catalog_access import product_for
    product = await product_for(actor, cur['product_id'])
    if product.get('spec_id') != spec_id or not product.get('template_id'):
        raise RndError('Relasi induk/SKU/spesifikasi tidak lengkap. Periksa master sebelum rilis.')
    # MP-T1 (K-70) — rilis wajib punya rute utama (jalur beli/buat yang jelas), kecuali pengaturannya dimatikan.
    from services import config_resolver as _cfg, product_route_service as _routes
    if bool(await _cfg.value_of("rnd.release_requires_route", {"entity_id": cur.get("entity_id", "")})) and \
            not await _routes.effective_for_product(product, cur.get("entity_id", "")):
        raise RndError(f"Produk {product.get('sku') or cur['product_id']} belum punya rute utama. Atur di Master "
                       "Produk › Rute sebelum dirilis.")
    await saga.claim(COLL, spec_id, 'rnd_catalog_release', precondition={'status': 'approved'}, actor=name)
    await db.products.update_one({"id": cur["product_id"]},
                                 {"$set": {"lifecycle": "produksi", "updated_at": now_iso()}})
    await db[COLL].update_one({"id": spec_id}, {
        "$set": {"lifecycle": "produksi", "released_by": name, "released_at": now_iso(),
                 "release_tests_check": tests_gap, "release_tests_override": tests_override,
                 "updated_at": now_iso()},
        '$unset': {'saga_lock': ''},
        "$push": {"timeline": {"$each": rtests.timeline_of(tests_override) + [timeline_entry(
            "released", "Dirilis ke produksi (boleh dijual)", name, note)]}}})
    if cur.get("design_id"):
        from services import design_studio_service as _studio
        await _studio.log_external(cur["design_id"], actor, "master_product_released",
                                   f"Master produk {cur.get('product_sku') or product.get('sku', '')} dirilis ke produksi (boleh dijual)",
                                   spec_id=spec_id, spec_number=cur.get("number", ""),
                                   product_id=cur["product_id"], product_sku=cur.get("product_sku") or product.get("sku", ""))
    return {"spec": await get_spec(spec_id),
            "product": safe_doc(await db.products.find_one({"id": cur["product_id"]}, {"_id": 0}))}


async def set_lifecycle_stage(spec_id: str, lifecycle: str) -> None:
    """Dipakai layanan sample: spesifikasi mengikuti tahap sample (labdip/proofing)."""
    if lifecycle not in dr.values_of("lifecycle"):
        return
    cur = await db[COLL].find_one({"id": spec_id}, {"_id": 0, "status": 1, "lifecycle": 1})
    if not cur or cur.get("status") not in OPEN_STATUSES:
        return
    await db[COLL].update_one({"id": spec_id},
                             {"$set": {"lifecycle": lifecycle, "updated_at": now_iso()}})


async def stats(query: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db[COLL].find(dict(query or {}), {"_id": 0, "status": 1}).to_list(5000)
    out = {s: 0 for s in SPEC_STATUSES}
    for r in rows:
        out[r.get("status", "draft")] = out.get(r.get("status", "draft"), 0) + 1
    out["total"] = len(rows)
    return out
