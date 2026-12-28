"""FASE F — Router **R&D & DESAIN** (Spesifikasi · Labdip/Proofing · Laporan).

Satu pintu untuk alur yang sebelumnya TIDAK ADA di sistem (KN_18 PS-12/13/14/18/19):
spesifikasi R&D → sample labdip/proofing ke ≥1 supplier → round rnd 1..n ber-bukti →
penilaian → keputusan pemenang → kontrak harga + barang supplier → PR/PO.

RBAC: `rnd` (view/create/submit/assess/decide/manage). Keputusan sensitif (ACC
spesifikasi, pilih pemenang) DIJAGA LAGI oleh kebijakan `rnd.*_roles` di dalam
layanan, sehingga wewenang tidak bisa dilangkahi lewat endpoint.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import domain_registry as dr
from db import db
from pagination import halaman_berstatus, is_paged
from dependencies import audit, current_user, has_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_list_scope
from schemas_rnd import (IssueMaterialBody, ReasonBody, ReleaseBody, RoundAssessBody, RoundOpenBody,
                         RoundSubmitBody, SampleDecideBody, SampleDeliverBody,
                         SampleFinishBody, SampleInput, SamplePatch,
                         SampleSendBody, SpecApproveBody, SpecInput, SpecPatch)
from services import approval_matrix_service as amx  # PS-20 — matriks persetujuan mengikat
from services import master_registry as mreg         # FASE S — master jenis sampling
from services import rnd_gate
from services import rnd_required_tests as rtests
from services.penyaji_sample import pemasok_asli
from services import line_scope as _lines
from services import cetak_pdf
from services import rnd_kpi_export as kpi_export
from services import rnd_kpi_service as kpi
from services import rnd_sample_service as smp
from services import rnd_sla_service as sla_svc
from services import rnd_spec_service as spec_svc
from services import scheduler_service as sched_svc
from services.rnd_spec_service import RndError

router = APIRouter(prefix="/api")


def _err(exc: Exception, code: int = 400) -> HTTPException:
    # KODE — galat berkode (mis. `IndukWajib` → {code: "INDUK_WAJIB", message}) membawa `detail` sendiri.
    return HTTPException(status_code=getattr(exc, "http_status", code), detail=getattr(exc, "detail", None) or str(exc))


async def _eligible_performer(user: Dict[str, Any], sample: Dict[str, Any]) -> str:
    """'' bila user sah jadi pelaksana sample ini; selain itu alasan penolakan."""
    from dependencies import has_permission
    from entity_scope import allowed_entities_for
    if not await has_permission(user, "rnd", "submit"):
        return "tidak punya izin R&D (submit)"
    if sample.get("entity_id") and sample["entity_id"] not in await allowed_entities_for(user):
        return "tidak ditugaskan pada badan usaha sample ini"
    if not _lines.can_touch(user, sample):
        return "di luar lini sample ini"
    return ""


async def _performer_for(sample: Dict[str, Any], user_id: str) -> Optional[Dict[str, str]]:
    """W2-REQ-01 — pelaksana fisik round; kosong → layanan menolak (422) setelah validasi lain."""
    uid = (user_id or "").strip()
    if not uid:
        return None
    user = await db.users.find_one({"id": uid, "status": "active"}, {"_id": 0, "password_hash": 0})
    if not user:
        raise HTTPException(status_code=422, detail="Pelaksana tidak ditemukan atau akunnya tidak aktif.")
    why = await _eligible_performer(user, sample)
    if why:
        raise HTTPException(status_code=422, detail=f"Pelaksana {user.get('name', '')} {why}.")
    return {"id": user["id"], "name": user.get("name", "")}


def _spec_body_from_sample(spec_body: Dict[str, Any], sample_body: Dict[str, Any]) -> Dict[str, Any]:
    """Spesifikasi lahir bersama sample: judul/desain/pesanan/lini/warna diwariskan dari permintaan bila kosong."""
    if not (spec_body.get("title") or "").strip():
        spec_body["title"] = sample_body.get("title") or ""
    for k in ("design_id", "so_id", "customer_id", "line_code"):
        if not spec_body.get(k) and sample_body.get(k):
            spec_body[k] = sample_body[k]
    _sc = sample_body.get("color_target") or {}
    if not (spec_body.get("color_target") or {}).get("color_id") and (_sc.get("color_id") or _sc.get("name") or _sc.get("hex")):
        spec_body["color_target"] = _sc   # UAT 24 Okt (P4.4) — termasuk warna BARU labdip (nama + hex + Pantone)
    if not spec_body.get("base_unit") and sample_body.get("unit"):
        spec_body["base_unit"] = sample_body["unit"]
    types = sample_body.get("sample_types") or []
    if types:
        spec_body["sample_type_hint"] = types[0]
    return spec_body


def _validate_spec_for_types(spec_body: Dict[str, Any], sample_types: List[str]) -> None:
    """Syarat spesifikasi per jenis: labdip → warna target; proofing → desain; semua → jenis kain."""
    types = [str(t).lower() for t in (sample_types or [])]
    target = spec_body.get("target") or {}
    if not (target.get("fabric_type") or "").strip():
        raise RndError("Spesifikasi: jenis kain (woven/knit) wajib diisi.")
    ct = spec_body.get("color_target") or {}
    if "labdip" in types and not any(ct.get(k) for k in ("color_id", "hex", "pantone_code")):
        raise RndError("Spesifikasi labdip: warna target wajib diisi — pilih dari Pustaka, "
                       "isi kode Pantone, atau pilih warnanya di pemilih warna.")
    if "proofing" in types and not spec_body.get("design_id"):
        raise RndError("Spesifikasi proofing: desain/pattern wajib dipilih.")



async def _spec_guard(spec_id: str, ctx) -> Dict[str, Any]:
    doc = await spec_svc.get_spec(spec_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Spesifikasi tidak ditemukan.")
    assert_entity_access(doc, "md_specs", ctx)
    from services import line_scope as _lines
    _lines.assert_can_touch(getattr(ctx, "user", None), doc, "Spesifikasi ini")
    return doc


async def _require_typed(request: Request, action: str, sample_id: str) -> Dict[str, Any]:
    """LN-015-T03 — `rnd.<action>` umum ATAU `rnd.<action>_<jenis>` untuk SEMUA jenis uji sample."""
    from dependencies import current_user, has_permission
    user = await current_user(request)
    if await has_permission(user, "rnd", action):
        return user
    doc = await smp.get_sample(sample_id)
    types = smp.types_of(doc or {})
    missing = [t for t in types if not await has_permission(user, "rnd", f"{action}_{t}")]
    if doc and types and not missing:
        return user
    from dependencies import denied   # PR-T6 (Z6) — kalimat tanpa kode; kode izin di header untuk alat uji
    raise denied([("rnd", action), *[("rnd", f"{action}_{t}") for t in (missing or [])]])


async def _sample_guard(sample_id: str, ctx) -> Dict[str, Any]:
    doc = await smp.get_sample(sample_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Permintaan sample tidak ditemukan.")
    assert_entity_access(doc, "md_samples", ctx)
    # W2-025 — lini kerja ditegakkan pada detail & semua aksi turunan, bukan hanya daftar.
    from services import line_scope as _lines
    _lines.assert_can_touch(getattr(ctx, "user", None), doc, "Sample ini")
    return doc


# PS-18 — laporan PENILAIAN ORANG (KPI desainer & papan eskalasi) bukan data sample
# biasa: isinya nilai kerja rekan sekantor. `rnd.view` saja tidak cukup karena sales &
# gudang pun memilikinya (mereka perlu melihat permintaan sample, bukan rapor orang).
# Karena itu dibatasi izin `rnd.report` (PR-T2; bawaan admin & manager, peran yang memang menilai).
async def _assert_appraisal_role(actor: Dict[str, Any]) -> None:
    """PR-T2 — rapor desainer & papan SLA = izin `rnd.report` (dulu nama peran admin/manager)."""
    if not await has_permission(actor, "rnd", "report"):
        raise HTTPException(
            status_code=403,
            detail="Anda belum punya akses untuk melihat laporan penilaian desainer. Minta Admin menambahkan akses "
                   "'Riset & Sample (R&D)'. Permintaan sample dan hasil round-nya tetap bisa dilihat di menu R&D.")


# ═══ META ══════════════════════════════════════════════════════════════════
@router.get("/rnd/meta")
async def rnd_meta(request: Request, entity_id: str = Query("")) -> Dict[str, Any]:
    """Enum, kebijakan yang BERLAKU, label alasan & statistik untuk layar R&D."""
    await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    scope_spec = resolve_list_scope("md_specs", {}, ctx, entity_id or None)
    scope_smp = resolve_list_scope("md_samples", {}, ctx, entity_id or None)
    return {
        "policy": await rnd_gate.policy(eid),
        "reasons": smp.reasons(),
        # FASE S — jenis sampling dari MASTER (nilai hidup), bukan dari benih enum:
        # jenis yang baru ditambah pemilik harus muncul di form tanpa restart, dan
        # `bulk_sample` yang dinonaktifkan harus HILANG dari pilihan tanpa hilang
        # dari label dokumen lama.
        "sample_types": await mreg.sample_type_options(eid),
        # Kamus bentuk hasil ukur (label · satuan · batas) — dipakai form setor hasil
        # supaya kolomnya bernama manusia, bukan `gsm_actual`.
        "measurements": dr.enum_items("sample_measurement"),
        "deliver_targets": smp.deliver_targets(),
        "lifecycles": dr.enum_items("lifecycle"),
        "spec_statuses": list(spec_svc.SPEC_STATUSES),
        "sample_statuses": list(smp.SAMPLE_STATUSES),
        "round_results": list(smp.ROUND_RESULTS),
        "spec_stats": await spec_svc.stats(scope_spec),
        "sample_stats": await smp.stats(scope_smp),
    }


# ═══ FASE S — JENIS SAMPLING (master hidup, dipakai pemilih & POC) ═════════
@router.get("/rnd/sample-types")
async def list_sample_types(request: Request, entity_id: str = Query(""),
                            line: str = Query("", description="saring per lini kerja"),
                            ) -> List[Dict[str, Any]]:
    """Jenis sampling EFEKTIF untuk badan usaha aktif (opsional disaring per lini).

    Endpoint terpisah dari `/rnd/meta` DENGAN SENGAJA: pemilih jenis dipakai juga di
    layar Master (Pengaturan) dan di POC, dan menumpangkannya pada meta membuat
    keduanya harus menarik statistik yang tidak dibutuhkan.
    """
    await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    return await mreg.sample_type_options(entity_id or ctx.active_entity_id, line)


# ═══ SPESIFIKASI (md_specs) ════════════════════════════════════════════════
@router.get("/rnd/specs")
async def list_specs(request: Request, entity_id: Optional[str] = Query(None),
                     q: str = Query(""), status: str = Query(""),
                     lifecycle: str = Query(""),
                     line: str = Query("", description="FASE L — penyaring lini"),
                     limit: int = Query(200, ge=1, le=500)) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_specs", {}, ctx, entity_id)
    # FASE L — pagar lini di daftar spesifikasi (dan di `stats` supaya kartu &
    # daftar tidak pernah bercerita beda).
    from services import line_scope as _lines
    scope = _lines.narrow(scope, actor, line)
    if is_paged(request):
        return await halaman_berstatus(request, db.md_specs, {**scope, **({"lifecycle": lifecycle} if lifecycle else {})}, status=status,
                                       cari=("number", "title", "sku_hint", "product_sku", "color_target.name", "color_target.code"))
    rows = await spec_svc.list_specs(scope, q=q, status=status, lifecycle=lifecycle, limit=limit)
    return {"count": len(rows), "items": rows, "stats": await spec_svc.stats(scope)}


@router.post("/rnd/specs")
async def create_spec(payload: SpecInput, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "create")
    ctx = await entity_ctx(request)
    try:
        from services.rnd_catalog_validation import validate_spec_catalog
        await validate_spec_catalog(payload.model_dump(), actor, ctx)
        doc = await spec_svc.create_spec(payload.model_dump(), entity_id=ctx.active_entity_id,
                                        actor=actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_spec_created", "md_specs", doc["id"],
                {"number": doc["number"], "title": doc["title"]})
    return doc


@router.get("/rnd/specs/{spec_id}")
async def get_spec(spec_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    doc = await _spec_guard(spec_id, ctx)
    doc["samples"] = await smp.list_samples({"spec_id": spec_id}, limit=50)
    doc["kode_sku"] = await spec_svc.kode_sku_acc(doc)   # KODE (Task 3) — layar ACC: SKU otomatis / wajib / tanpa induk
    if doc.get("product_id"):
        from services.catalog_access import product_for, public_product
        doc["product"] = public_product(await product_for(actor, doc['product_id']), actor)
    return doc


@router.patch("/rnd/specs/{spec_id}")
async def patch_spec(spec_id: str, payload: SpecPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "create")
    ctx = await entity_ctx(request)
    current = await _spec_guard(spec_id, ctx)
    try:
        from services.rnd_catalog_validation import validate_spec_catalog
        await validate_spec_catalog({**current, **payload.model_dump(exclude_unset=True)}, actor, ctx)
        doc = await spec_svc.patch_spec(spec_id, payload.model_dump(exclude_unset=True),
                                       actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_spec_updated", "md_specs", spec_id,
                payload.model_dump(exclude_unset=True))
    return doc


@router.post("/rnd/specs/{spec_id}/submit")
async def submit_spec(spec_id: str, request: Request) -> Dict[str, Any]:
    # Pengaju spesifikasi (termasuk sales) BOLEH mengajukan miliknya sendiri untuk
    # persetujuan — karena itu izinnya `create`, bukan `submit` (yang dipakai operasi
    # sample ke supplier).
    actor = await require_permission(request, "rnd", "create")
    ctx = await entity_ctx(request)
    await _spec_guard(spec_id, ctx)
    try:
        doc = await spec_svc.submit_spec(spec_id, actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_spec_submitted", "md_specs", spec_id,
                {"number": doc.get("number")})
    return doc


@router.post("/rnd/specs/{spec_id}/approve")
async def approve_spec(spec_id: str, payload: SpecApproveBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "assess")
    ctx = await entity_ctx(request)
    doc = await _spec_guard(spec_id, ctx)
    # PS-20 (D-14) — matriks persetujuan MENGIKAT untuk tahap "ACC Desain".
    ev = await amx.guard("design_acc", actor, doc, doc.get("entity_id", ""), action="approve")
    try:
        res = await spec_svc.approve_spec(spec_id, payload.model_dump(), actor)
        override = (res.get("spec") or {}).get("required_tests_override")
        if (res.get("product") or {}).get("id"):
            from services import color_service as _colors
            await _colors.sync_product_colors(res["product"]["id"])
    except RndError as exc:
        raise _err(exc) from exc
    await amx.record(stage="design_acc", action="approve", actor=actor, doc=doc,
                     entity_id=doc.get("entity_id", ""), level=ev.get("level", 1),
                     level_label=ev.get("level_label", ""), outcome="disetujui",
                     note=payload.note or "", enforced=ev.get("enforced", True))
    await audit(actor.get("name", ""), "rnd_spec_approved", "md_specs", spec_id,
                {"number": res["spec"].get("number"), "product": res["product"].get("sku"),
                 "required_tests_override": override},
                reason=payload.note or payload.override_reason or "")
    return res


@router.post("/rnd/specs/{spec_id}/reject")
async def reject_spec(spec_id: str, payload: ReasonBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "assess")
    ctx = await entity_ctx(request)
    cur = await _spec_guard(spec_id, ctx)
    ev = await amx.guard("design_acc", actor, cur, cur.get("entity_id", ""), action="reject")
    try:
        doc = await spec_svc.reject_spec(spec_id, payload.reason, actor)
    except RndError as exc:
        raise _err(exc) from exc
    await amx.record(stage="design_acc", action="reject", actor=actor, doc=cur,
                     entity_id=cur.get("entity_id", ""), level=ev.get("level", 1),
                     level_label=ev.get("level_label", ""), outcome="ditolak",
                     note=payload.reason or "", enforced=ev.get("enforced", True))
    await audit(actor.get("name", ""), "rnd_spec_rejected", "md_specs", spec_id,
                {"number": doc.get("number")}, reason=payload.reason)
    return doc


@router.post("/rnd/specs/{spec_id}/release-product")
async def release_product(spec_id: str, payload: ReleaseBody, request: Request) -> Dict[str, Any]:
    """Rilis ke produksi → produk BOLEH dipesan/dijual (lifecycle `produksi`)."""
    actor = await require_permission(request, "rnd", "decide")
    ctx = await entity_ctx(request)
    await _spec_guard(spec_id, ctx)
    try:
        res = await spec_svc.release_product(spec_id, actor, payload.note or payload.reason,
                                             override_reason=payload.override_reason)
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_product_released", "products",
                res["product"].get("id", ""),
                {"sku": res["product"].get("sku"), "lifecycle": "produksi",
                 "required_tests_override": (res.get("spec") or {}).get("release_tests_override")},
                reason=payload.reason)
    return res


@router.get("/rnd/specs/{spec_id}/required-tests")
async def spec_required_tests(spec_id: str, request: Request) -> Dict[str, Any]:
    """W2-REQ-03 — pratinjau uji wajib sebelum ACC spesifikasi / rilis (peringatan)."""
    await require_permission(request, "rnd", "view")
    doc = await _spec_guard(spec_id, await entity_ctx(request))
    return await rtests.for_spec(doc)


# ═══ PERMINTAAN SAMPLE (md_samples) ════════════════════════════════════════
@router.get("/rnd/samples")
async def list_samples(request: Request, entity_id: Optional[str] = Query(None),
                       q: str = Query(""), status: str = Query(""),
                       sample_type: str = Query("", description="FASE S — satu JENIS "
                                                                "(keanggotaan array)"),
                       spec_id: str = Query(""),
                       so_id: str = Query("", description="FASE S — sample milik pesanan"),
                       line: str = Query("", description="FASE L — penyaring lini"),
                       purpose: str = Query("", description="UAT 24 Okt P4.1 — new_development | revalidation"),
                       color_batch_id: str = Query("", description="UAT 24 Okt P4.3 — anggota kelompok labdip"),
                       limit: int = Query(200, ge=1, le=500)) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    scope = _lines.narrow(scope, actor, line)   # FASE L
    if purpose == "revalidation":
        scope = {**scope, "purpose": "revalidation"}
    elif purpose == "new_development":
        scope = {**scope, "purpose": {"$ne": "revalidation"}}
    if color_batch_id:
        scope = {**scope, "color_batch_id": color_batch_id}
    rows = await smp.list_samples(scope, q=q, status=status, sample_type=sample_type,
                                  spec_id=spec_id, so_id=so_id, limit=limit)
    await smp.attach_spec_summaries(rows)
    return {"count": len(rows), "items": rows, "stats": await smp.stats(scope)}


@router.post("/rnd/samples/{sample_id}/spec")
async def attach_sample_spec(sample_id: str, payload: SpecInput, request: Request) -> Dict[str, Any]:
    """Lengkapi spesifikasi untuk sample lama yang belum punya (1 sample = 1 spesifikasi)."""
    actor = await require_permission(request, "rnd", "create")
    ctx = await entity_ctx(request)
    doc = await _sample_guard(sample_id, ctx)
    if doc.get("spec_id"):
        raise HTTPException(status_code=400, detail=f"Sample ini sudah punya spesifikasi {doc.get('spec_number') or ''}.")
    try:
        spec_body = _spec_body_from_sample(payload.model_dump(), doc)
        _validate_spec_for_types(spec_body, doc.get("sample_types") or [])
        spec_doc = await spec_svc.create_spec(spec_body, entity_id=doc.get("entity_id") or ctx.active_entity_id,
                                              actor=actor.get("name", ""))
        return await smp.link_spec(sample_id, spec_doc, actor=actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc


@router.get("/rnd/labdip-history")
async def labdip_history(request: Request, entity_id: Optional[str] = Query(None),
                         color_id: str = Query(""), product_id: str = Query(""),
                         type_code: str = Query("labdip")) -> Dict[str, Any]:
    """MD-06 — riwayat labdip per warna/barang (tanggal butuh per putaran + tautan)."""
    actor = await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    # W2-025 — riwayat lintas sample ikut pagar lini (bukan hanya daftar).
    scope = _lines.narrow(resolve_list_scope("md_samples", {}, ctx, entity_id), actor)
    try:
        return await smp.labdip_history(scope, color_id=color_id, product_id=product_id,
                                        type_code=type_code)
    except RndError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _inherit_parent_construction(spec_body: Dict[str, Any], parent_sample_id: str) -> None:
    """P4.2 — labdip mewarisi KONSTRUKSI handfeel induk yang ACC (jenis kain, gramasi, lebar, benang, …)."""
    if not parent_sample_id:
        return
    from db import db as _db
    parent = await _db.md_samples.find_one({"id": parent_sample_id}, {"_id": 0, "spec_id": 1})
    pspec = await _db.md_specs.find_one({"id": (parent or {}).get("spec_id") or ""}, {"_id": 0}) if parent else None
    if not pspec:
        return
    tgt = dict(spec_body.get("target") or {})
    for k, v in (pspec.get("target") or {}).items():
        if v not in (None, "", [], {}) and tgt.get(k) in (None, "", [], {}):
            tgt[k] = v
    spec_body["target"] = tgt
    for k in ("template_id", "base_fabric_template_id", "base_unit", "line_code"):
        if not spec_body.get(k) and pspec.get(k):
            spec_body[k] = pspec[k]


async def _create_color_batch(payload: SampleInput, body: Dict[str, Any], colors: List[Dict[str, Any]], ctx,
                              actor: Dict[str, Any]) -> Dict[str, Any]:
    from core_utils import new_id
    pol = await rnd_gate.policy(ctx.active_entity_id or "")
    limit = int(pol.get("labdip_max_colors") or 10)
    if "labdip" not in [str(t).lower() for t in payload.sample_types]:
        raise _err(RndError("Banyak warna sekaligus hanya untuk permintaan LABDIP."))
    if len(colors) > limit:
        raise _err(RndError(f"Maksimal {limit} warna per permintaan labdip (pengaturan R&D)."))
    if payload.spec_id or not payload.spec:
        raise _err(RndError("Labdip multi-warna lahir bersama spesifikasi target (satu spesifikasi per warna)."))
    batch = new_id("lbb")
    docs = []
    try:
        for i, color in enumerate(colors, start=1):
            one = {**body, "color_target": color, "color_batch_id": batch, "color_batch_index": i,
                   "color_batch_size": len(colors),
                   "title": f"{body.get('title') or ''} — {color.get('name') or color.get('code') or f'Warna {i}'}".strip(" —")}
            spec_body = _spec_body_from_sample(payload.spec.model_dump(), one)
            spec_body["color_target"] = color
            spec_body["title"] = one["title"]
            await _inherit_parent_construction(spec_body, one.get("parent_sample_id") or "")
            _validate_spec_for_types(spec_body, payload.sample_types)
            spec_doc = await spec_svc.create_spec(spec_body, entity_id=ctx.active_entity_id, actor=actor.get("name", ""))
            one["spec_id"] = spec_doc["id"]
            one.pop("spec", None)
            docs.append(await smp.create_sample(one, entity_id=ctx.active_entity_id, actor=actor.get("name", "")))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_labdip_batch_created", "md_samples", docs[0]["id"],
                {"batch": batch, "numbers": [d["number"] for d in docs]})
    return {**docs[0], "color_batch": {"id": batch, "samples": [{"id": d["id"], "number": d["number"],
                                                                "color": d.get("color_target")} for d in docs]}}


@router.post("/rnd/samples/{sample_id}/send-batch")
async def send_color_batch(sample_id: str, payload: SampleSendBody, request: Request) -> Dict[str, Any]:
    """P4.3 — kirim SEMUA warna satu kelompok labdip ke supplier yang sama sekaligus (ronde per supplier × warna)."""
    from db import db as _db
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    doc = await _sample_guard(sample_id, ctx)
    if not doc.get("color_batch_id"):
        raise HTTPException(status_code=400, detail="Sampel ini bukan bagian kelompok labdip multi-warna.")
    sent, errors = [], []
    async for s in _db.md_samples.find({"color_batch_id": doc["color_batch_id"], "status": {"$in": ["draft", "sent", "in_progress"]}},
                                       {"_id": 0, "id": 1, "number": 1}).sort("color_batch_index", 1):
        try:
            await smp.send_sample(s["id"], payload.supplier_ids, due_date=payload.due_date, note=payload.note,
                                  type_codes=payload.type_codes, actor=actor.get("name", ""))
            sent.append(s["number"])
        except RndError as exc:
            errors.append(f"{s['number']}: {exc}")
    if not sent and errors:
        raise HTTPException(status_code=400, detail=" · ".join(errors[:4]))
    await audit(actor.get("name", ""), "rnd_labdip_batch_sent", "md_samples", sample_id,
                {"sent": sent, "errors": errors, "suppliers": payload.supplier_ids})
    return {"sent": sent, "errors": errors, "sample": await smp.get_sample(sample_id)}


@router.get("/rnd/base-fabrics")
async def rnd_base_fabrics(request: Request) -> Dict[str, Any]:
    """P4.8 — induk kain dasar yang LOLOS (SKU berjalan / handfeel-labdip ACC) untuk proofing/printing."""
    await require_permission(request, "rnd", "view")
    from services import rnd_flow_service as _flow
    return {"items": await _flow.passed_base_fabrics()}


@router.post("/rnd/samples")
async def create_sample(payload: SampleInput, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "create")
    ctx = await entity_ctx(request)
    body = payload.model_dump()
    try:
        if payload.product_id:
            body.pop("spec", None)
            body = await smp.prepare_revalidation(body)
            _lines.assert_can_touch(actor, {"line_code": body.get("line_code") or ""}, "SKU ini")
        elif not payload.spec_id and not payload.spec:
            raise RndError("Spesifikasi produk WAJIB — setiap permintaan sample (labdip/handfeel/proofing) "
                           "lahir bersama spesifikasi target-nya. Isi bagian Spesifikasi atau pilih spesifikasi acuan.")
        colors = [c for c in (body.pop("color_targets", None) or []) if (c or {}).get("color_id") or (c or {}).get("name")]
        if len(colors) > 1:
            # UAT 24 Okt (P4.3) — labdip MULTI-WARNA: satu sampel (+ spesifikasi) per warna, satu kelompok.
            return await _create_color_batch(payload, body, colors, ctx, actor)
        if colors:
            body["color_target"] = colors[0]
        if payload.spec and not payload.spec_id:
            spec_body = _spec_body_from_sample(payload.spec.model_dump(), body)
            await _inherit_parent_construction(spec_body, body.get("parent_sample_id") or "")
            _validate_spec_for_types(spec_body, payload.sample_types)
            spec_doc = await spec_svc.create_spec(spec_body, entity_id=ctx.active_entity_id, actor=actor.get("name", ""))
            body["spec_id"] = spec_doc["id"]
        body.pop("spec", None)
        doc = await smp.create_sample(body, entity_id=ctx.active_entity_id,
                                      actor=actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    override = doc.get("chain_override") or {}
    await audit(actor.get("name", ""), "rnd_sample_created", "md_samples", doc["id"],
                {"number": doc["number"], "types": doc.get("sample_types") or [],
                 "so_id": doc.get("so_id", ""),
                 # K-16 (26 Okt) — labdip tanpa handfeel ACC: alasan ikut jejak audit.
                 **({"chain_override": override.get("missing", "")} if override else {})},
                **({"reason": override.get("reason", "")} if override else {}))
    return doc


@router.get("/rnd/samples/{sample_id}")
async def get_sample(sample_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    doc = await _sample_guard(sample_id, ctx)
    if doc.get("spec_id"):
        doc["spec"] = await spec_svc.get_spec(doc["spec_id"])
    doc["master_data"] = await smp.master_data_of(doc)
    doc["caps"] = await smp.caps_for(doc, actor)   # PR-T7 — bendera tombol dari pemeriksa server
    return doc


@router.get("/rnd/samples/{sample_id}/performers")
async def sample_performers(sample_id: str, request: Request) -> Dict[str, Any]:
    """W2-REQ-01 — daftar akun aktif yang sah dipilih sebagai pelaksana round."""
    await require_permission(request, "rnd", "submit")
    doc = await _sample_guard(sample_id, await entity_ctx(request))
    users = await db.users.find({"status": "active"}, {"_id": 0, "password_hash": 0}).to_list(1000)
    items = [{"id": u["id"], "name": u.get("name", ""), "role": u.get("role", "")}
             for u in users if not await _eligible_performer(u, doc)]
    items.sort(key=lambda x: (x["name"] or "").lower())
    return {"count": len(items), "items": items}


@router.get("/rnd/samples/{sample_id}/required-tests")
async def sample_required_tests(sample_id: str, request: Request,
                                supplier_id: str = Query("")) -> Dict[str, Any]:
    """W2-REQ-03 — pratinjau uji wajib sebelum keputusan pemenang (peringatan)."""
    await require_permission(request, "rnd", "view")
    doc = await _sample_guard(sample_id, await entity_ctx(request))
    return await rtests.for_sample(doc, pemasok_asli(doc, supplier_id))


@router.patch("/rnd/samples/{sample_id}")
async def patch_sample(sample_id: str, payload: SamplePatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "create")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.patch_sample(sample_id, payload.model_dump(exclude_unset=True),
                                     actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_updated", "md_samples", sample_id,
                payload.model_dump(exclude_unset=True))
    return doc


@router.get("/rnd/samples/{sample_id}/partner-options")
async def sample_partner_options(sample_id: str, request: Request) -> Dict[str, Any]:
    """MP-T3 — tujuan kirim sample: pemasok + mitra makloon yang mengerjakan proses jenis sample-nya."""
    await require_permission(request, "rnd", "submit")
    doc = await _sample_guard(sample_id, await entity_ctx(request))
    from services import rnd_sample_service as _smp
    items = await _smp.partner_options(doc)
    return {"count": len(items), "items": items}


@router.post("/rnd/samples/{sample_id}/send")
async def send_sample(sample_id: str, payload: SampleSendBody, request: Request) -> Dict[str, Any]:
    """Kirim permintaan ke ≥1 supplier × ≥1 JENIS sekaligus (hasilnya dibandingkan)."""
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.send_sample(sample_id, payload.supplier_ids,
                                    due_date=payload.due_date, note=payload.note,
                                    type_codes=payload.type_codes,
                                    actor=actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_sent", "md_samples", sample_id,
                {"number": doc.get("number"), "suppliers": payload.supplier_ids,
                 "types": payload.type_codes or (doc.get("sample_types") or [])})
    return doc


@router.post("/rnd/samples/{sample_id}/rounds")
async def open_round(sample_id: str, payload: RoundOpenBody, request: Request) -> Dict[str, Any]:
    """Buka round berikutnya (rnd 2, 3, …) setelah hasil `revisi`, **per jenis**."""
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.open_round(sample_id, payload.supplier_id,
                                   type_code=payload.type_code,
                                   due_date=payload.due_date,
                                   note=payload.note, reason=payload.reason, actor=actor)
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_round_opened", "md_samples", sample_id,
                {"supplier_id": payload.supplier_id, "type_code": payload.type_code},
                reason=payload.reason or "")
    return doc


@router.post("/rnd/samples/{sample_id}/rounds/{round_id}/attachments")
async def upload_round_file(sample_id: str, round_id: str, request: Request,
                            file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    data = await file.read()
    try:
        meta = await smp.add_attachment(sample_id, round_id, file.filename or "bukti",
                                        file.content_type or "", data, actor.get("name", ""))
    except (RndError, ValueError) as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_round_attachment", "md_samples", sample_id,
                {"round_id": round_id, "file": meta.get("filename")})
    return meta


@router.get("/rnd/samples/{sample_id}/rounds/{round_id}/attachments/{file_id}")
async def download_round_file(sample_id: str, round_id: str, file_id: str, request: Request):
    await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        data, ctype = await smp.get_attachment(sample_id, round_id, file_id)
    except RndError as exc:
        raise _err(exc, 404) from exc
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Berkas fisik tidak ditemukan.")
    return Response(content=data, media_type=ctype,
                    headers={"Cache-Control": "private, max-age=300"})


@router.get("/rnd/samples/{sample_id}/order-references/{file_id}")
async def download_order_reference(sample_id: str, file_id: str, request: Request):
    """G1-A — foto dari pesanan khusus yang ikut ke sample ini (berkas yang sama dengan di pesanannya)."""
    await require_permission(request, "rnd", "view")
    doc = await _sample_guard(sample_id, await entity_ctx(request))
    from services.special_order_brief import jawab_foto
    return await jawab_foto(doc, file_id)


@router.post("/rnd/samples/{sample_id}/rounds/{round_id}/submit")
async def submit_round(sample_id: str, round_id: str, payload: RoundSubmitBody,
                       request: Request) -> Dict[str, Any]:
    """Setor hasil round — lampiran + catatan WAJIB (PS-18)."""
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    cur = await _sample_guard(sample_id, ctx)
    performer = await _performer_for(cur, payload.performed_by_user_id)
    try:
        doc = await smp.submit_round(sample_id, round_id, payload.model_dump(),
                                     actor.get("name", ""), performer=performer)
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_round_submitted", "md_samples", sample_id,
                {"round_id": round_id, "performed_by": performer["name"],
                 "performed_by_user_id": performer["id"], "recorded_by": actor.get("name", "")},
                reason=payload.note or "")
    return doc


@router.post("/rnd/samples/{sample_id}/rounds/{round_id}/assess")
async def assess_round(sample_id: str, round_id: str, payload: RoundAssessBody,
                       request: Request) -> Dict[str, Any]:
    actor = await _require_typed(request, "assess", sample_id)
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.assess_round(sample_id, round_id, payload.model_dump(), actor)
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_round_assessed", "md_samples", sample_id,
                {"round_id": round_id, "result": payload.result, "score": payload.score},
                reason=payload.note or "")
    return doc


@router.post("/rnd/samples/{sample_id}/decide")
async def decide_sample(sample_id: str, payload: SampleDecideBody,
                        request: Request) -> Dict[str, Any]:
    """Pilih pemenang → kontrak harga (Fase E) + barang supplier terbentuk."""
    actor = await _require_typed(request, "decide", sample_id)
    ctx = await entity_ctx(request)
    cur = await _sample_guard(sample_id, ctx)
    if cur.get("purpose") == "revalidation" and cur.get("revalidation"):
        # L03 LN-034 — hasil teknis uji ulang (tanpa harga/kontrak) tidak lewat matriks ACC Sample.
        try:
            doc = await smp.decide_sample(sample_id, payload.model_dump(), actor)
        except RndError as exc:
            raise _err(exc) from exc
        await audit(actor.get("name", ""), "rnd_revalidation_decided", "md_samples", sample_id,
                    {"number": doc.get("number"), "decision": doc.get("decision")}, reason=payload.note)
        return doc
    from dependencies import has_permission
    if not await has_permission(actor, "rnd", "decide"):
        from dependencies import denied   # PR-T6 (Z6)
        raise denied([("rnd", "decide")], note="Keputusan ini membuat kontrak harga; ACC teknis per jenis uji tidak "
                                              "memberi hak kontrak.")
    # PS-20 (D-14) — tahap "ACC Sample" kini mengikat (matriks persetujuan divisi).
    ev = await amx.guard("sample_acc", actor, cur, cur.get("entity_id", ""), action="approve")
    try:
        doc = await smp.decide_sample(sample_id, payload.model_dump(), actor)
    except RndError as exc:
        raise _err(exc) from exc
    await amx.record(stage="sample_acc", action="approve", actor=actor, doc=cur,
                     entity_id=cur.get("entity_id", ""), level=ev.get("level", 1),
                     level_label=ev.get("level_label", ""),
                     outcome=f"diputus: {doc.get('decision', {}).get('supplier_name', '')}".strip(),
                     note=payload.note or payload.reason_code or "",
                     enforced=ev.get("enforced", True))
    await audit(actor.get("name", ""), "rnd_sample_decided", "md_samples", sample_id,
                {"number": doc.get("number"), "decision": doc.get("decision")},
                reason=payload.note or payload.reason_code)
    return doc


class SampleContractBody(BaseModel):
    valid_to: str = Field("", max_length=10)   # kosong = masa berlaku yang diisi saat memilih pemenang


@router.post("/rnd/samples/{sample_id}/contract")
async def create_winner_contract(sample_id: str, request: Request, payload: SampleContractBody = SampleContractBody()) -> Dict[str, Any]:
    """T-31 — kontrak harga pemenang yang barangnya tidak lahir bersamanya. Haknya sama dengan memilih pemenang (`rnd.decide`)."""
    actor = await require_permission(request, "rnd", "decide")
    await _sample_guard(sample_id, await entity_ctx(request))
    try:
        doc = await smp.buat_kontrak_pemenang(sample_id, payload.valid_to, actor)
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_contract_created", "md_samples", sample_id,
                {"number": doc.get("number"), "contract_number": (doc.get("decision") or {}).get("contract_number")})
    return doc


class PicDecisionBody(BaseModel):
    action: str
    reason: str = ""
    scope: Dict[str, Any] = Field(default_factory=dict)


@router.post("/rnd/samples/{sample_id}/pic-decision")
async def revalidation_pic_decision(sample_id: str, payload: PicDecisionBody, request: Request) -> Dict[str, Any]:
    """L03 LN-034 — PIC memutus tindak lanjut uji ulang GAGAL (hasil tetap gagal)."""
    actor = await require_permission(request, "rnd", "pic_decide")
    ctx = await entity_ctx(request)
    cur = await _sample_guard(sample_id, ctx)
    from dependencies import has_permission
    from services import rnd_revalidation_service as rv
    try:
        out = await rv.pic_decide(cur, payload.model_dump(), actor,
                                  can_override=await has_permission(actor, "rnd", "override_fail"))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (rv.RevalError, RndError) as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_revalidation_pic_decision", "md_samples", sample_id,
                {"number": cur.get("number"), "action": payload.action, "scope": payload.scope,
                 "retest": (out.get("retest") or {}).get("number", "")}, reason=payload.reason)
    return out


@router.get("/rnd/samples/{sample_id}/contract-options")
async def revalidation_contract_options(sample_id: str, request: Request) -> Dict[str, Any]:
    """L03 LN-034 — kontrak existing yang sah direferensikan hasil uji ulang (hanya dibaca, tidak diubah)."""
    await require_permission(request, "rnd", "decide")
    ctx = await entity_ctx(request)
    cur = await _sample_guard(sample_id, ctx)
    from services import rnd_revalidation_service as rv
    return {"items": await rv.contract_options(cur)}


@router.get("/rnd/revalidation/pic-queue")
async def revalidation_pic_queue(request: Request) -> Dict[str, Any]:
    await require_permission(request, "rnd", "assess")
    ctx = await entity_ctx(request)
    from services import rnd_revalidation_service as rv
    return {"items": await rv.pic_queue(ctx.active_entity_id or "")}


@router.get("/rnd/revalidation/partners")
async def revalidation_partners(request: Request, q: str = Query(""), product_id: str = Query("")) -> Dict[str, Any]:
    """L03 LN-034 — pilihan supplier/mitra makloon untuk form uji ulang SKU existing.
    UAT 24 Okt (P4.6/P4-K1) — dengan `product_id`: hanya yang BERKONTRAK untuk produk/induknya, lalu "pernah PO".
    G2-D — pembaca tanpa izin lihat pemasok memilih lewat nomor kontrak/PO-nya ("Pemasok 1"), dan kata cari diabaikan."""
    actor = await require_permission(request, "rnd", "create")
    from services import field_visibility, nama_pemasok
    tutup = "supplier" in await field_visibility.hidden_for_user(actor)
    cari = "" if tutup else q.strip()
    if product_id:
        from services import rnd_flow_service as _flow
        rows = await _flow.contract_partners(product_id, cari)
        return {"items": nama_pemasok.sebut_mitra(rows) if tutup else rows, "basis": "contract"}
    from services import rnd_revalidation_service as rv
    rows = await rv.lookup_partners(cari)   # tanpa barang tidak ada kontrak pembeda: yang tersisa mitra makloon
    return {"items": [r for r in rows if r["partner_kind"] == "makloon"] if tutup else rows}


@router.get("/rnd/products/{product_id}/supplier-eligibility")
async def revalidation_eligibility(product_id: str, request: Request) -> Dict[str, Any]:
    """L03 LN-034 — hasil uji ulang per supplier: terbaru, terdahulu, siklus berjalan (dari histori, bukan satu field)."""
    await require_permission(request, "rnd", "assess")
    from services import rnd_revalidation_service as rv
    return await rv.eligibility(product_id)


@router.post("/rnd/samples/{sample_id}/issue-material")
async def issue_material(sample_id: str, payload: IssueMaterialBody,
                         request: Request) -> Dict[str, Any]:
    """PS-19 — ambil bahan dari roll: stok gudang BERKURANG (satu angka stok)."""
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        res = await smp.issue_material(sample_id, payload.model_dump(), actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_material_issued", "md_samples", sample_id,
                {"issue": res["issue"]}, reason=payload.note or "")
    return res


@router.post("/rnd/samples/{sample_id}/cancel")
async def cancel_sample(sample_id: str, payload: ReasonBody, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rnd", "manage")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.cancel_sample(sample_id, payload.reason, actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_cancelled", "md_samples", sample_id,
                {"number": doc.get("number")}, reason=payload.reason)
    return doc


# ═══ FASE S — PELAKSANAAN: sample JADI → DIKIRIM (user story S.F-4) ════════
# Dua endpoint terpisah, bukan satu "selesai", karena keduanya PERISTIWA BERBEDA
# yang tanggalnya dipakai orang berbeda: "jadi" dipakai R&D menutup pekerjaan,
# "dikirim" dipakai sales menjawab pelanggan. Menggabungkannya berarti salah satu
# tanggal harus ditebak.
#
# Izin: `rnd.submit` (bukan `decide`). Ini pencatatan pelaksanaan, BUKAN keputusan —
# keputusan pemilik sesi ini: tidak butuh persetujuan siapa pun. Alasan itu ditulis
# di `verify_approval_queues.DOOR_EXEMPT` supaya gate INV-APPR-01 tetap menuntut
# salah satu dari dua kemungkinan (antrean ATAU pembebasan beralasan).
@router.post("/rnd/samples/{sample_id}/finish")
async def finish_sample(sample_id: str, payload: SampleFinishBody,
                        request: Request) -> Dict[str, Any]:
    """Tandai sample **JADI** — wajib ada round yang ACC lebih dulu."""
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.finish_sample(sample_id, payload.model_dump(),
                                      actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_finished", "md_samples", sample_id,
                {"number": doc.get("number"), "finished_at": doc.get("finished_at")},
                reason=payload.note or "")
    return doc


@router.post("/rnd/samples/{sample_id}/deliver")
async def deliver_sample(sample_id: str, payload: SampleDeliverBody,
                         request: Request) -> Dict[str, Any]:
    """Catat sample **DIKIRIM** — tujuan WAJIB (pelanggan/sales/supplier/internal)."""
    actor = await require_permission(request, "rnd", "submit")
    ctx = await entity_ctx(request)
    await _sample_guard(sample_id, ctx)
    try:
        doc = await smp.deliver_sample(sample_id, payload.model_dump(),
                                       actor.get("name", ""))
    except RndError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_sample_delivered", "md_samples", sample_id,
                {"number": doc.get("number"), "to": doc.get("delivered_to"),
                 "to_name": doc.get("delivered_to_name"),
                 "delivered_at": doc.get("delivered_at")},
                reason=payload.note or "")
    return doc


# ═══ LAPORAN ═══════════════════════════════════════════════════════════════
@router.get("/rnd/reports/performer")
async def performer_report(request: Request,
                           entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Kinerja pelaksana R&D: jumlah ACC, rata-rata hari per round, skor rata-rata."""
    actor = await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    scope = _lines.narrow(resolve_list_scope("md_samples", {}, ctx, entity_id), actor)
    rows = await smp.performer_report(scope)
    return {"count": len(rows), "items": rows, "stats": await smp.stats(scope)}


@router.get("/rnd/reports/designer-kpi")
async def designer_kpi_report(request: Request,
                              entity_id: Optional[str] = Query(None),
                              period: str = Query("all", description="month|30d|90d|all"),
                              division: str = Query("", description="filter divisi (PS-17)"),
                              ) -> Dict[str, Any]:
    """PS-18 — **KPI Desainer**: on-time, rework, keterlambatan & grade komposit.

    Semua angka lahir dari jejak round yang sudah wajib ber-bukti — tidak ada input
    manual. Bobot & penalti grade diambil dari Pusat Pengaturan (`rnd.kpi_*`).
    PS-17: `division` menyaring baris ke satu divisi (peringkat tetap global).
    """
    actor = await require_permission(request, "rnd", "view")
    await _assert_appraisal_role(actor)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    eid = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    return await kpi.designer_kpi(scope, period=period, entity_id=eid or "",
                                  division=division)


@router.get("/rnd/reports/my-kpi")
async def my_designer_kpi(request: Request,
                          entity_id: Optional[str] = Query(None),
                          period: str = Query("30d", description="month|30d|90d|all"),
                          ) -> Dict[str, Any]:
    """PS-18 — **KPI Saya**: kartu penilaian MILIK SENDIRI untuk layar Profil Saya.

    Sengaja TANPA `require_permission`: setiap orang berhak melihat nilainya sendiri.
    Yang dijaga adalah kebalikannya — penyaringan nama dilakukan di SERVER sehingga
    nilai rekan **tidak mungkin** ikut terkirim. Dari tim hanya dikembalikan angka
    gabungan (rata-rata & jumlah) plus posisi peringkat, tanpa nama siapa pun.
    """
    user = await current_user(request)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    eid = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    return await kpi.my_kpi(scope, name=user.get("name", ""), period=period,
                            entity_id=eid or "")


@router.get("/rnd/reports/designer-kpi/trend")
async def designer_kpi_trend_report(request: Request,
                                    entity_id: Optional[str] = Query(None),
                                    months: int = Query(6, ge=3, le=12),
                                    metric: str = Query("grade", description="grade|avg_score|design_score"),
                                    ) -> Dict[str, Any]:
    """PS-18 lanjutan — **Tren nilai desainer per bulan** untuk grafik.

    Titik grafik memakai `compute_grade` yang SAMA dengan tabel KPI, hanya round
    disaring per bulan → tren "nilai bila dinilai dari pekerjaan bulan itu".
    """
    actor = await require_permission(request, "rnd", "view")
    await _assert_appraisal_role(actor)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    eid = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    return await kpi.designer_kpi_trend(scope, months=months, metric=metric,
                                        entity_id=eid or "")


@router.get("/rnd/reports/designer-kpi/export")
async def export_designer_kpi(request: Request,
                              entity_id: Optional[str] = Query(None),
                              period: str = Query("all"),
                              format: str = Query("xlsx", description="csv|xlsx|pdf"),
                              ) -> Response:
    """Unduh laporan KPI desainer (CSV / Excel / PDF) untuk dibawa ke rapat bulanan.

    Angka diambil dari fungsi yang SAMA dengan layar, jadi berkas dan layar tidak
    mungkin berbeda.
    """
    actor = await require_permission(request, "rnd", "view")
    await _assert_appraisal_role(actor)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    eid = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    rep = await kpi.designer_kpi(scope, period=period, entity_id=eid or "")
    ent = await db.business_entities.find_one({"id": eid}, {"_id": 0, "legal_name": 1, "short_name": 1}) or {}
    try:
        data, fname, media = await cetak_pdf.buat_kecil(kpi_export.render, rep, format, ent.get("legal_name") or ent.get("short_name") or "")
    except ValueError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_designer_kpi_exported", "md_samples",
                "designer-kpi", {"format": format, "period": rep.get("period"),
                                 "rows": rep.get("count")})
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename={fname}"})


@router.get("/rnd/reports/designer-kpi/report")
async def designer_kpi_report_pdf(request: Request,
                                  designer: str = Query(..., description="Nama desainer"),
                                  entity_id: Optional[str] = Query(None),
                                  period: str = Query("all"),
                                  format: str = Query("pdf", description="pdf"),
                                  note: str = Query("", max_length=1200,
                                                    description="Catatan evaluasi (opsional)"),
                                  ) -> Response:
    """PS-18 lanjutan — **Rapor per-desainer** (1 halaman PDF) untuk lampiran evaluasi.

    Berisi grade + metrik kunci + pembanding tim AGREGAT + riwayat round terbaru untuk
    SATU orang, plus kotak **Catatan Evaluasi** (opsional, ditulis penilai sebelum
    unduh). Sumber angka sama dengan layar (`my_kpi`), jadi tidak ada hitungan kedua.
    """
    actor = await require_permission(request, "rnd", "view")
    await _assert_appraisal_role(actor)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    eid = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    mine = await kpi.my_kpi(scope, name=designer, period=period, entity_id=eid or "")
    ent = await db.business_entities.find_one({"id": eid}, {"_id": 0, "legal_name": 1, "short_name": 1}) or {}
    try:
        data, fname, media = await cetak_pdf.buat_kecil(
            kpi_export.render_designer_report, mine, format, ent.get("legal_name") or ent.get("short_name") or "", note=note)
    except ValueError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "rnd_designer_report_exported", "md_samples",
                "designer-kpi-report", {"designer": designer, "period": mine.get("period"),
                                        "has_note": bool((note or "").strip()),
                                        "grade": (mine.get("me") or {}).get("grade_letter")})
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename={fname}"})


@router.get("/rnd/sla/board")
async def sla_board(request: Request,
                    entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Papan eskalasi SLA: round yang masih berjalan tetapi sudah lewat tenggat."""
    actor = await require_permission(request, "rnd", "view")
    await _assert_appraisal_role(actor)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("md_samples", {}, ctx, entity_id)
    eid = entity_id if entity_id and entity_id != "all" else ctx.active_entity_id
    return await sla_svc.board(scope, entity_id=eid or "")


@router.post("/rnd/sla/escalate")
async def run_sla_escalation(request: Request) -> Dict[str, Any]:
    """Jalankan eskalasi SLA SEKARANG (tanpa menunggu jadwal 07:35 WIB).

    Idempotent: notifikasi disaring sekali per hari per round, jadi menekan tombol
    ini berulang kali tidak membanjiri manager/admin.
    """
    actor = await require_permission(request, "rnd", "manage")
    run = await sched_svc.run_job("rnd_sla_escalation", trigger="manual",
                                  actor=actor.get("name", ""))
    await audit(actor.get("name", ""), "rnd_sla_escalation_run", "md_samples", "sla",
                {"status": run.get("status"), "created": run.get("created"),
                 "scanned": run.get("scanned"), "gagal": run.get("gagal")})
    return run


@router.get("/rnd/lifecycle-board")
async def lifecycle_board(request: Request,
                          entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Papan lifecycle produk — berapa produk di setiap tahap & mana yang belum sah dijual."""
    await require_permission(request, "rnd", "view")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    # G5-D — dihitung database atas SEMUA barang (dulu 5.000 barang pertama).
    counts: Dict[str, int] = {}
    async for r in db.products.aggregate([{"$group": {"_id": "$lifecycle", "n": {"$sum": 1}}}]):
        tahap = rnd_gate.lifecycle_of({"lifecycle": r["_id"]})
        counts[tahap] = counts.get(tahap, 0) + r["n"]
    belum_sah = {"$nor": [rnd_gate.kueri_orderable()]}
    return {
        "enforcement": await rnd_gate.enforcement_mode(eid),
        "counts": counts,
        "not_orderable": await db.products.find(
            belum_sah, {"_id": 0, "id": 1, "sku": 1, "name": 1, "lifecycle": 1, "spec_id": 1, "status": 1}).limit(200).to_list(200),
        "not_orderable_total": await db.products.count_documents(belum_sah),
        "total": sum(counts.values()),
    }
