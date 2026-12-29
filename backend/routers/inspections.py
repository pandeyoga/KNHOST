"""FASE I — **INSPEKSI & QC SEBAGAI DOKUMEN** (`/api/inspections`).

Pembagian izin (modul `inspection`, `permissions_config.DEFAULT_PERMISSIONS`):
  * `view`    — admin · manajer · gudang · Admin Sales (Admin Sales: memantau retur)
  * `create`  — admin · manajer (jalur normalnya OTOMATIS dari penerimaan PO)
  * `assign`  — admin · manajer
  * `inspect` — admin · manajer · **gudang** (petugas Bagian Inspect)
  * `decide`  — admin · manajer (tutup dengan keputusan; `tolak` wajib ber-alasan)
  * `reopen`  — admin · manajer (alasan wajib)

Pagar yang ditegakkan DI SINI (bukan di layar):
  * badan usaha — `resolve_list_scope` pada daftar, `assert_entity_access` pada detail
    (rute akar `POST /api/inspections` otomatis 409 di mode "Semua Entitas");
  * lini produk — `line_scope.narrow` + `assert_can_touch`, supaya petugas printing
    tidak memeriksa (atau memutuskan) pekerjaan woven;
  * **tahanan warna** — pelepasnya hanya manajer/admin, diperiksa di layanan supaya
    tidak ada jalur kedua yang lebih longgar.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

import pagination as pg
from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from dependencies import audit, has_permission, require_any_permission, require_permission
from entity_scope import cakupan_daftar, entity_ctx, resolve_list_scope
from schemas_inspection import (InspectionAssign, InspectionCreate, InspectionFinish,
                                InspectionLineInspect, InspectionReason, QcFourPointCreate, RandomCheckCreate)
from services import inspection_service as svc
from services import line_scope

router = APIRouter(prefix="/api")


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.BarisBerubah):   # G3-C — hasil petugas lain sudah tercatat: kedua hasil dibandingkan di layar
        return HTTPException(status_code=409, detail={"code": "BARIS_BERUBAH", "message": str(exc), "tercatat": exc.tercatat})
    return HTTPException(status_code=400, detail=str(exc))


async def _guarded(ins_id: str, request: Request, actor: Dict[str, Any]) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    doc = await svc.get_one(ins_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen inspeksi tidak ditemukan.")
    # T3 audit training 2026-06 — detail/PDF seketat daftar: badan usaha AKTIF. G3-A — orang gudang (QC, MD Quality):
    # SPK PT mana pun yang rollnya di gudangnya; PT permintaan ini mengikuti PT SPK-nya.
    from entity_scope import guard_doc
    await guard_doc(request, svc.COLL, doc, strict=True)
    from services import location_scope   # FIX-1 (STM-IN-02) — pagar lokasi lewat gudang tugas penerimaan
    await location_scope.assert_inspection(ctx.user, doc)
    line_scope.assert_can_touch(actor, doc)
    return doc


#: PR-T5 — empat endpoint BACA inspeksi (meta, daftar, unduhan, detail) terbuka bagi salah satu izin lihat menu Kualitas:
#: modul "MD Quality" dan "QC" kini benar-benar membuka daftar SPK (dulu `md_quality.view` tidak diperiksa di mana pun).
_VIEW_ANY = [("inspection", "view"), ("md_quality", "view"), ("qc", "view")]


@router.get("/inspections/meta")
async def meta(request: Request, entity_id: str = Query("")) -> Dict[str, Any]:
    """Kosakata + kebijakan selisih warna/handfeel yang BERLAKU + daftar petugas."""
    actor = await require_any_permission(request, _VIEW_ANY)   # PR-T5 — + md_quality.view / qc.view
    ctx = await entity_ctx(request)
    out = await svc.meta(entity_id or ctx.active_entity_id)
    # FE-04 — petugas = akun aktif berkemampuan inspect (termasuk peran kustom) di badan usaha ini.
    officers = await svc.eligible_officers(entity_id or ctx.active_entity_id or "")
    # Cek UI UAT v3 (S8) — dulu id peran mentah ("warehouse_admin", "md_quality") di pilihan petugas.
    from role_registry import role_label
    from config_divisions import division_name
    # Audit UI tahap 2 (G3-18) — `dedicated` & `group` ikut dikirim: petugas QC khusus dikelompokkan lebih dulu,
    # peran lain yang juga berkemampuan inspect di bawah "Peran lain".
    out["officers"] = [{"value": u["id"],
                        "label": f"{u.get('name', '')} · "
                                 f"{(division_name(u['division']) if u.get('division') else '') or role_label(u.get('role', ''))}",
                        "dedicated": bool(u.get("dedicated")),
                        "group": "Petugas QC" if u.get("dedicated") else "Peran lain"}
                       for u in officers]
    out["role"] = (actor or {}).get("role", "")
    out["can_assign"] = await has_permission(actor, "inspection", "assign")
    out["can_release_hold"] = await has_permission(actor, "inspection", "release")   # PR-T2 — sama dengan gerbang lepas
    out["can_md_quality"] = await has_permission(actor, "md_quality", "inspect")
    out["can_md_quality_decide"] = await has_permission(actor, "md_quality", "decide")
    out["can_qc"] = await has_permission(actor, "qc", "inspect")
    out["can_random_check"] = await has_permission(actor, "qc", "random_check")
    out["can_qc_release"] = await has_permission(actor, "qc", "release")
    out["can_inspect_all"] = await has_permission(actor, "inspection", "inspect")
    return out


_PART_PERM = {"md_quality": ("md_quality", "inspect"), "qc": ("qc", "inspect"),
              "": ("inspection", "inspect")}


async def _qc4_per_pt(payload: QcFourPointCreate, actor: Dict[str, Any], ctx) -> Dict[str, Any]:
    """G3-A — SPK QC 4-point untuk roll PT mana pun di gudangnya: PT dari SPK/tugas/roll sumbernya; roll beberapa PT →
    satu SPK per PT (jawaban = SPK pertama + `pecahan`)."""
    from services.lingkup_gudang import pt_dari_roll, wajib_di_gudang
    isi = payload.model_dump()
    if payload.inspection_id:
        sumber = await svc.get_one(payload.inspection_id) or {}
        if sumber:
            await wajib_di_gudang(ctx, ((sumber.get("lines") or [{}])[0] or {}).get("warehouse_id"), "memeriksa barang ini")
        return await svc.create_qc_4point(isi, actor, sumber.get("entity_id") or ctx.active_entity_id)
    if payload.task_id:
        tugas = await db.wms_tasks.find_one({"id": payload.task_id}, {"_id": 0, "entity_id": 1, "warehouse_id": 1}) or {}
        await wajib_di_gudang(ctx, tugas.get("warehouse_id"), "memeriksa barang datang di gudang ini")
        return await svc.create_qc_4point(isi, actor, tugas.get("entity_id") or ctx.active_entity_id)
    per_pt = await pt_dari_roll(ctx, payload.roll_ids, aksi="memeriksa roll ini")
    for pt in per_pt:   # petugasnya diperiksa untuk semua PT dulu, sebelum SPK pertama terbit
        await svc.periksa_petugas(payload.assigned_to or actor.get("id") or "", pt)
    docs = [await svc.create_qc_4point({**isi, "roll_ids": ids}, actor, pt) for pt, ids in per_pt.items()]
    if not docs:
        raise svc.InspectionError("Tidak ada roll untuk diperiksa QC 4-point.")
    return {**docs[0], **({"pecahan": [{k: d.get(k) for k in ("id", "number", "entity_id")} for d in docs]}
                          if len(docs) > 1 else {})}


@router.post("/inspections/qc-4point")
async def create_qc_4point(payload: QcFourPointCreate, request: Request) -> Dict[str, Any]:
    """Trial 22 Okt (E9) — SPK QC 4-point tersendiri (kapan saja): dari SPK MD Quality / tugas penerimaan / roll."""
    actor = await require_permission(request, "qc", "inspect")
    ctx = await entity_ctx(request)
    try:
        doc = await _qc4_per_pt(payload, actor, ctx) if ctx.lintas_pt_gudang else \
            await svc.create_qc_4point(payload.model_dump(), actor, ctx.active_entity_id)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    if not doc.get("sudah_ada"):
        await audit(actor["name"], "inspection_qc4_created", "inspection", doc["id"],
                    {"number": doc["number"], "rolls": len(doc.get("lines") or [])})
    return doc


@router.post("/inspections/random-check")
async def create_random_check(payload: RandomCheckCreate, request: Request) -> Dict[str, Any]:
    """P05 IMP-16 — random check QC: N roll Tersedia diambil acak & DITAHAN selama dicek."""
    actor = await require_permission(request, "qc", "random_check")
    ctx = await entity_ctx(request)
    try:
        if ctx.lintas_pt_gudang:   # G3-A — roll gudangnya, PT mana pun; SPK terbit per PT pemilik
            from services.lingkup_gudang import wajib_di_gudang
            await wajib_di_gudang(ctx, payload.warehouse_id, "mengecek barang di gudang ini")
        doc = await svc.create_random_check(payload.model_dump(), actor, ctx.active_entity_id,
                                            pt_boleh=ctx.allowed_entity_ids if ctx.lintas_pt_gudang else None,
                                            gudang_boleh=ctx.warehouse_ids if ctx.lintas_pt_gudang else None)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_random_check_created", "inspection", doc["id"],
                {"number": doc["number"], "rolls": len(doc.get("lines") or [])})
    return doc


@router.get("/inspections")
async def list_inspections(request: Request, entity_id: Optional[str] = Query(None),
                           kind: str = Query(""), status: str = Query(""),
                           assigned_to: str = Query(""), line: str = Query(""),
                           hold_only: bool = Query(False),
                           q: str = Query(""),
                           limit: int = Query(200, ge=1, le=500)) -> Dict[str, Any]:
    """Daftar inspeksi (berhalaman opsional, `?page=&page_size=` — kontrak P2)."""
    actor = await require_any_permission(request, _VIEW_ANY)   # PR-T5 — + md_quality.view / qc.view
    ctx = await entity_ctx(request)
    scope = await cakupan_daftar(svc.COLL, {}, ctx, entity_id)
    scope = line_scope.narrow(scope, actor, line)      # FASE L
    # FIX-1 (K-B1-01, B2a STM-IN-02) — SPK per lokasi kerja (lewat gudang tugas penerimaan); petugas berpagar tidak
    # lagi melihat 118 SPK lintas lokasi. SPK tanpa tugas (cek acak/retur) tetap terlihat.
    from services import location_scope
    _loc = await location_scope.inspection_clause((await location_scope.view_for(ctx)).get("ids"))
    if _loc:
        scope = {"$and": [scope, _loc]}
    if pg.is_paged(request):
        page, page_size, q_param, _sort = pg.get_page_params(request)
        rows, total = await svc.list_inspections(
            scope, kind=kind, status=status, assigned_to=assigned_to,
            hold_only=hold_only, q=q or q_param,
            skip=(page - 1) * page_size, limit=page_size)
        return {"items": rows, "total": total, "page": page, "page_size": page_size,
                "has_more": (page * page_size) < total,
                "stats": await svc.stats(svc.saring_daftar(scope, kind=kind, assigned_to=assigned_to, q=q or q_param))}
    rows, total = await svc.list_inspections(
        scope, kind=kind, status=status, assigned_to=assigned_to,
        hold_only=hold_only, q=q, limit=limit)
    return {"items": rows, "count": len(rows), "total": total,
            "stats": await svc.stats(scope)}


@router.get("/inspections/export")
async def export_inspections(request: Request, entity_id: Optional[str] = Query(None),
                             kind: str = Query(""), status: str = Query(""),
                             line: str = Query("")) -> StreamingResponse:
    """Unduh CSV daftar inspeksi (`;` + BOM + desimal koma — gaya Indonesia)."""
    actor = await require_any_permission(request, _VIEW_ANY)   # PR-T5 — + md_quality.view / qc.view
    ctx = await entity_ctx(request)
    scope = await cakupan_daftar(svc.COLL, {}, ctx, entity_id)
    scope = line_scope.narrow(scope, actor, line)
    from services import location_scope   # FIX-1 — unduhan mengikuti cakupan lokasi yang sama dengan daftar
    _loc = await location_scope.inspection_clause((await location_scope.view_for(ctx)).get("ids"))
    if _loc:
        scope = {"$and": [scope, _loc]}
    rows, _total = await svc.list_inspections(scope, kind=kind, status=status, limit=2000)

    def _num(v: Any) -> str:
        if v in (None, ""):
            return ""
        return f"{float(v):.2f}".replace(".", ",")

    def _rolls(v: Any) -> str:
        """Sel kolom Roll di CSV: KOSONG bila belum pernah diisi (bukan "0").

        Keputusan pemilik 2026-08-20 (FASE U): di CSV selnya dikosongkan — bukan "—" —
        supaya SUM di lembar kerja tetap bekerja. Yang dilarang keras adalah menulis
        "0", karena 0 roll adalah PERNYATAAN "tidak ada gulungan".
        """
        return "" if v in (None, "") else str(int(float(v)))

    head = ["Nomor", "Jenis", "Dokumen sumber", "Supplier/Pelanggan", "Petugas",
            "Tanggal SPK", "Status", "Baris", "Roll", "Ukuran", "Satuan",
            "Poin cacat", "Ditahan", "Keputusan"]
    lines_out = [";".join(head)]
    for r in rows:
        s = r.get("summary") or {}
        lines_out.append(";".join([
            r.get("number", ""), svc.KIND_LABEL.get(r.get("kind", ""), r.get("kind", "")),
            r.get("ref_doc_number", ""),
            r.get("supplier_name", "") or r.get("customer_name", ""),
            r.get("assigned_name", ""), r.get("spk_date", ""),
            svc.STATUS_LABEL.get(r.get("status", ""), r.get("status", "")),
            str(s.get("lines") or 0), _rolls(s.get("rolls")),
            _num(s.get("measure")), s.get("unit", ""),
            _num(s.get("points_total")), str(s.get("hold") or 0),
            r.get("decision_label", ""),
        ]))
    body = "\ufeff" + "\r\n".join(lines_out)
    return StreamingResponse(
        iter([body]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="inspeksi.csv"'})


@router.get("/inspections/hp/ringkas")
async def ringkas_hp(request: Request) -> Dict[str, Any]:
    """G3-C — jumlah pekerjaan per menu aplikasi HP mutu (lencana tab, saringan, menu Lainnya)."""
    actor = await require_any_permission(request, _VIEW_ANY)
    from services import hp_mutu
    return {"jumlah": await hp_mutu.ringkas(actor, await entity_ctx(request))}


async def _berkas(isi: Any) -> Response:
    try:
        data, tipe = await isi
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan.") from exc
    return Response(content=data, media_type=tipe, headers={"Cache-Control": "private, max-age=300"})


@router.get("/inspections/{ins_id}/identitas-roll")
async def identitas_roll(ins_id: str, request: Request) -> Dict[str, Any]:
    """LN-051 — barang, kode, warna KN, warna pemasok, dan jumlah stok tiap roll di lembar pemeriksaan (layar dan cetakannya)."""
    actor = await require_any_permission(request, _VIEW_ANY)
    from services import lembar_inspeksi
    return {"lines": await lembar_inspeksi.identitas(await _guarded(ins_id, request, actor))}


@router.get("/inspections/{ins_id}/acuan")
async def acuan(ins_id: str, request: Request) -> Dict[str, Any]:
    """G3-C — contoh yang disetujui untuk SPK ini, dengan fotonya, untuk dibandingkan dengan kain yang datang."""
    actor = await require_any_permission(request, _VIEW_ANY)
    from services import hp_mutu
    return await hp_mutu.acuan(await _guarded(ins_id, request, actor))


@router.get("/inspections/{ins_id}/acuan/{file_id}")
async def berkas_acuan(ins_id: str, file_id: str, request: Request) -> Response:
    actor = await require_any_permission(request, _VIEW_ANY)
    from services import hp_mutu
    return await _berkas(hp_mutu.berkas_acuan(await _guarded(ins_id, request, actor), file_id))


def _baris(doc: Dict[str, Any], line_id: str) -> Dict[str, Any]:
    ln = next((x for x in doc.get("lines") or [] if x.get("id") == line_id), None)
    if not ln:
        raise HTTPException(status_code=404, detail="Roll ini tidak ada di SPK.")
    return ln


@router.get("/inspections/{ins_id}/lines/{line_id}/photos/{foto_id}")
async def foto_baris(ins_id: str, line_id: str, foto_id: str, request: Request) -> Response:
    """G3-C — satu foto pemeriksaan (foto cacat atau foto kain) milik baris SPK."""
    actor = await require_any_permission(request, _VIEW_ANY)
    from services import inspection_foto
    return await _berkas(inspection_foto.buka(_baris(await _guarded(ins_id, request, actor), line_id), foto_id))


@router.get("/inspections/{ins_id}/lines/{line_id}/usulan-grade")
async def usulan_grade(ins_id: str, line_id: str, request: Request, p1: int = Query(0, ge=0, le=9999), p2: int = Query(0, ge=0, le=9999),
                       p3: int = Query(0, ge=0, le=9999), p4: int = Query(0, ge=0, le=9999)) -> Dict[str, Any]:
    """G3-C — total poin dan grade usulan dari jumlah cacat per poin. Tidak menulis apa pun; petugas yang menetapkan."""
    actor = await require_any_permission(request, _VIEW_ANY)
    from services import hp_mutu
    doc = await _guarded(ins_id, request, actor)
    return await hp_mutu.usulan_grade(doc, _baris(doc, line_id), {1: p1, 2: p2, 3: p3, 4: p4})


@router.post("/inspections/{ins_id}/ambil")
async def ambil_inspeksi(ins_id: str, request: Request) -> Dict[str, Any]:
    """G3-C — petugas mengambil sendiri SPK yang belum ditugaskan (pengaturan `qc.petugas_ambil_sendiri`)."""
    actor = await require_any_permission(request, [_PART_PERM["qc"], _PART_PERM["md_quality"]])
    doc = await _guarded(ins_id, request, actor)
    if doc.get("md_only"):   # yang boleh mengambil = yang boleh mengisi hasilnya
        actor = await require_permission(request, *_PART_PERM["md_quality"])
    elif doc.get("kind") in (svc.KIND_QC_4POINT, svc.KIND_RANDOM_CHECK):
        actor = await require_permission(request, *_PART_PERM["qc"])
    try:
        out = await svc.ambil(doc["id"], actor)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_taken", "inspection", doc["id"], {"number": doc["number"]})
    return out


@router.get("/inspections/{ins_id}")
async def get_inspection(ins_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, _VIEW_ANY)   # PR-T5 — + md_quality.view / qc.view
    doc = await _guarded(ins_id, request, actor)
    # UAT 24 Okt (P11.3) — indikator "x/y roll dicek (wajib n)" di layar SPK.
    # B1 (keputusan pemilik 26 Okt 2026) — roll yang masih/akan ditahan, supaya layar memperingatkan SEBELUM
    # "Diterima seluruhnya" (termasuk roll gagal QC 4-point yang tahanannya menunggu lepas karantina).
    held = await svc.held_rolls(doc) if doc.get("status") in svc.OPEN_STATUSES else []
    return {**doc, "sampling": await svc.sampling_rule(doc), "held_rolls": held}


@router.post("/inspections")
async def create_inspection(payload: InspectionCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inspection", "create")
    ctx = await entity_ctx(request)
    try:
        pt = ctx.active_entity_id
        if ctx.lintas_pt_gudang:   # G3-A — PT dari dokumen yang diperiksa
            pt = await svc.pt_sumber(payload.kind, payload.ref_doc_id) or pt
        doc = await svc.create(payload.model_dump(), actor, pt)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_created", "inspection", doc["id"],
                {"number": doc["number"], "kind": doc["kind"],
                 "ref": doc.get("ref_doc_number", "")})
    return doc


@router.post("/inspections/{ins_id}/assign")
async def assign_inspection(ins_id: str, payload: InspectionAssign,
                            request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inspection", "assign")
    doc = await _guarded(ins_id, request, actor)
    try:
        out = await svc.assign(doc["id"], payload.model_dump(), actor)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_assigned", "inspection", doc["id"],
                {"number": doc["number"], "assigned_to": out.get("assigned_name", "")})
    return out


@router.post("/inspections/{ins_id}/start")
async def start_inspection(ins_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("inspection", "inspect"), ("qc", "inspect")])
    doc = await _guarded(ins_id, request, actor)
    try:
        return await svc.start(doc["id"], actor)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc


@router.post("/inspections/{ins_id}/lines/{line_id}/inspect")
async def inspect_line(ins_id: str, line_id: str, payload: InspectionLineInspect,
                       request: Request) -> Dict[str, Any]:
    part = (payload.part or "").strip().lower()
    if part not in _PART_PERM:
        raise HTTPException(status_code=400, detail="Bagian pemeriksaan harus md_quality atau qc.")
    actor = await require_permission(request, *_PART_PERM[part])
    doc = await _guarded(ins_id, request, actor)
    body = payload.model_dump()
    body["defects"] = [d for d in (body.get("defects") or [])]
    try:
        out = await svc.inspect_line(doc["id"], line_id, body, actor, kunci=request.headers.get("idempotency-key") or "",
                                     otomatis=(request.headers.get("x-idempotency-auto") or "").lower() == "true")
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_line_inspected", "inspection", doc["id"],
                {"number": doc["number"], "line_id": line_id,
                 "color": body.get("color_result", ""),
                 "handfeel": body.get("handfeel_result", "")})
    return out


@router.post("/inspections/{ins_id}/lines/{line_id}/release-hold")
async def release_hold(ins_id: str, line_id: str, payload: InspectionReason,
                       request: Request) -> Dict[str, Any]:
    """Lepas tahanan barang (warna/handfeel menyimpang) — **manajer/admin**, alasan wajib."""
    actor = await require_any_permission(request, [("inspection", "decide"), ("md_quality", "decide")])
    doc = await _guarded(ins_id, request, actor)
    await _aps.guard_door("inspection_hold", actor, doc=doc)   # KP-T4 — Aturan Persetujuan
    try:
        out = await svc.release_hold(doc["id"], line_id, payload.reason, actor,
                                     can_md_quality=await has_permission(actor, "md_quality", "decide"))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_hold_released", "inspection", doc["id"],
                {"number": doc["number"], "line_id": line_id, "reason": payload.reason})
    return out


@router.post("/inspections/{ins_id}/lines/{line_id}/reject-hold")
async def reject_hold(ins_id: str, line_id: str, payload: InspectionReason,
                      request: Request) -> Dict[str, Any]:
    """P05 IMP-16 — MD Quality menolak barang yang ditahan (roll tetap ditahan), alasan wajib."""
    actor = await require_any_permission(request, [("inspection", "decide"), ("md_quality", "decide")])
    doc = await _guarded(ins_id, request, actor)
    try:
        out = await svc.reject_hold(doc["id"], line_id, payload.reason, actor,
                                    can_md_quality=await has_permission(actor, "md_quality", "decide"))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_hold_rejected", "inspection", doc["id"],
                {"number": doc["number"], "line_id": line_id, "reason": payload.reason})
    return out


@router.post("/inspections/{ins_id}/finish")
async def finish_inspection(ins_id: str, payload: InspectionFinish,
                            request: Request) -> Dict[str, Any]:
    """Tutup inspeksi dengan KEPUTUSAN (antrean `inspection_hold` untuk yang ditahan)."""
    user_doc = await svc.get_one(ins_id)
    # F-14 (keputusan owner Q-03a) — SPK penerimaan PO kini SEKALIGUS memutus karantina, jadi pemutus karantina
    # (`qc.release`, bawaan QC/MD/Admin Gudang) boleh menutupnya — sama seperti random check.
    # 23 Okt — + SPK retur pelanggan: menutupnya = "QC retur selesai" (keputusan uang tetap Manajer saat settle).
    # + SPK hasil makloon BER-TUGAS QC (karantina hasil langkah terakhir) = setara SPK penerimaan PO.
    if user_doc and (user_doc.get("kind") in (svc.KIND_RANDOM_CHECK, svc.KIND_PO_RECEIPT, svc.KIND_QC_4POINT,
                                              svc.KIND_RETURN_CUSTOMER)   # + SPK QC 4-point (Trial 22 Okt E9)
                     or (user_doc.get("kind") == svc.KIND_MAKLOON_OUTPUT and user_doc.get("task_id"))):
        perms = [("inspection", "decide"), ("qc", "release")]
        if user_doc.get("md_only"):
            # UAT 24 Okt (P11.6, keputusan pemilik P11-K1) — MD Quality boleh menutup SPK MD-nya sendiri.
            perms.append(("md_quality", "decide"))
        actor = await require_any_permission(request, perms)
    elif user_doc and user_doc.get("kind") == svc.KIND_SALES_ORDER:
        # GQ-1 — petugas QC yang memeriksa rollnya mengirim hasilnya sendiri; tidak ada langkah "diputuskan orang lain".
        actor = await require_any_permission(request, [("inspection", "decide"), ("qc", "release"), ("qc", "inspect")])
    else:
        actor = await require_permission(request, "inspection", "decide")
    doc = await _guarded(ins_id, request, actor)
    try:
        out = await svc.finish(doc["id"], payload.decision, payload.remark, actor,
                               reject_disposition=payload.reject_disposition,
                               rejected_roll_ids=payload.rejected_roll_ids,
                               return_remedy=payload.return_remedy,
                               return_remedy_reason=payload.return_remedy_reason)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_finished", "inspection", doc["id"],
                {"number": doc["number"], "decision": payload.decision,
                 "remark": payload.remark})
    return out


@router.post("/inspections/{ins_id}/reopen")
async def reopen_inspection(ins_id: str, payload: InspectionReason,
                            request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "inspection", "reopen")
    doc = await _guarded(ins_id, request, actor)
    try:
        out = await svc.reopen(doc["id"], payload.reason, actor)
    except svc.InspectionError as exc:
        raise _fail(exc) from exc
    await audit(actor["name"], "inspection_reopened", "inspection", doc["id"],
                {"number": doc["number"], "reason": payload.reason})
    return out


@router.get("/inspections/meta/ref-docs")
async def ref_doc_options(request: Request, kind: str = Query(""),
                         entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Pilihan DOKUMEN SUMBER untuk pop-up "Buat SPK" — dilayani modul INI sendiri.

    Kenapa endpoint sendiri, bukan layar yang memanggil `/api/sales-returns` &
    `/api/makloon-orders` langsung (versi pertama layar ini melakukannya):
    `inspection.view` dimiliki **gudang**, sedangkan `sales_return.view` TIDAK.
    Akibatnya pemilih dokumen di layar inspeksi dijawab **403** untuk petugas gudang
    — panel mati, dan `audit_sales_roles_ux` memang memerah karenanya (terukur
    2026-08-23). Menambal dengan "sembunyikan pemilihnya untuk gudang" tidak cukup:
    penilaian layar memakai penutupan IMPOR, dan yang salah memang arsitekturnya —
    pelajaran FASE D ("endpoint baru jangan menumpang modul API bersama").

    Daftarnya sengaja RINGKAS (nomor + nama pihak): layar hanya butuh memilih, dan
    mengirim seluruh dokumen berarti membocorkan nilai transaksi ke peran yang tidak
    berhak melihatnya.
    """
    actor = await require_permission(request, "inspection", "view")
    ctx = await entity_ctx(request)
    want = (kind or "").strip().lower()
    out: List[Dict[str, str]] = []

    async def _scoped(coll: str) -> Dict[str, Any]:
        return await cakupan_daftar(coll, {}, ctx, entity_id)

    if want in (svc.KIND_RETURN_CUSTOMER, svc.KIND_REPLACEMENT):
        rows = await db.sales_returns.find(
            await _scoped("sales_returns"),
            {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "complaint_label": 1}
        ).sort("created_at", -1).to_list(150)
        out = [{"value": r["id"],
                "label": " · ".join(x for x in (r.get("number"), r.get("customer_name"),
                                                r.get("complaint_label")) if x)}
               for r in rows]
    elif want == svc.KIND_SALES_ORDER:
        # GQ-1 — pesanan yang meminta QC, sedang dikerjakan gudang, dan belum lulus. SPK-nya lahir sendiri; nomornya disebut di sini.
        from services import qc_pesanan
        rows = await db.sales_orders.find({**await _scoped("sales_orders"), "qc_request.mode": {"$in": list(qc_pesanan.MODE)},
                                           "qc_request.status": {"$ne": "passed"}, "status": {"$in": list(qc_pesanan.AKTIF)}},
                                          {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "qc_request": 1}).sort("created_at", -1).to_list(150)
        jalan = {d["ref_doc_id"]: d async for d in db.inspections.find(
            {"kind": "sales_order", "ref_doc_id": {"$in": [r["id"] for r in rows]}, "status": {"$in": list(qc_pesanan.BUKA)}},
            {"_id": 0, "ref_doc_id": 1, "number": 1, "status": 1}).sort("created_at", 1)}
        out = [{"value": r["id"], "label": " · ".join(x for x in (r.get("number"), r.get("customer_name"), qc_pesanan.sebutan_mode(r["qc_request"])) if x),
                **({"spk_number": jalan[r["id"]].get("number", ""), "spk_status": jalan[r["id"]].get("status", "")} if r["id"] in jalan else {})} for r in rows]
    elif want == svc.KIND_RETURN_SUPPLIER:
        rows = await db.purchase_returns.find(
            await _scoped("purchase_returns"),
            {"_id": 0, "id": 1, "number": 1, "supplier_name": 1}
        ).sort("created_at", -1).to_list(150)
        out = [{"value": r["id"],
                "label": " · ".join(x for x in (r.get("number"), r.get("supplier_name")) if x)}
               for r in rows]
    elif want == svc.KIND_MAKLOON_OUTPUT:
        # Proyeksi menyertakan `steps.*` karena nomor & mitra order makloon TIDAK ada di
        # akar dokumen (terukur: `mko_number`, dan `makloon_name` per tahap). Hanya
        # empat sub-field yang diambil — tarif, nilai, dan biaya jasa tidak dikirim ke
        # layar inspeksi.
        rows = await db.makloon_orders.find(
            await _scoped("makloon_orders"),
            {"_id": 0, "id": 1, "mko_number": 1, "number": 1,
             "steps.seq": 1, "steps.makloon_id": 1, "steps.makloon_name": 1,
             "steps.output_lot_ids": 1, "steps.output_lot_id": 1}
        ).sort("created_at", -1).to_list(150)
        for r in rows:
            # Order makloon yang BELUM menyerahkan hasil tidak ditawarkan: SPK-nya akan
            # lahir NOL BARIS (terukur: MKO-00002 `in_process`, nol lot hasil), dan
            # dokumen tanpa barang tidak bisa diperiksa siapa pun. `create()` menolaknya
            # juga — pemilih hanya berhenti menawarkan jalan buntu.
            if not svc.makloon_output_lot_ids(r):
                continue
            out.append({"value": r["id"],
                        "label": " · ".join(x for x in (svc.makloon_ref_number(r),
                                                        svc.makloon_vendor(r)[1]) if x)})

    # ── Tandai dokumen yang SUDAH punya SPK jenis ini ────────────────────────────
    # Pemilih yang diam soal ini membuat kepala gudang menerbitkan SPK kedua atas barang
    # yang sama, lalu garis waktu retur menyebut nomor SPK yang berbeda dari yang ia
    # buka. `create()` menolak bila SPK lama masih BERJALAN; label di sini membuat
    # penolakan itu bisa diduga SEBELUM tombol ditekan (dan yang sudah diputuskan tetap
    # boleh dipilih — pemeriksaan ulang sesudah keputusan adalah kejadian nyata).
    if out:
        ada = await db[svc.COLL].find(
            {"kind": want, "ref_doc_id": {"$in": [o["value"] for o in out]}},
            {"_id": 0, "ref_doc_id": 1, "number": 1, "status": 1}).to_list(400)
        peta = {d.get("ref_doc_id"): d for d in ada}
        for o in out:
            d = peta.get(o["value"])
            if not d:
                continue
            berjalan = str(d.get("status")) in svc.OPEN_STATUSES
            o["spk_number"] = d.get("number", "")
            o["spk_status"] = d.get("status", "")
            o["label"] += (f" · sudah ada SPK {d.get('number')} "
                           + ("(masih berjalan)" if berjalan else "(sudah diputuskan)"))

    # Gudang boleh MEMBACA daftarnya (agar pemilih tidak mati), tetapi membuat SPK
    # tetap butuh `inspection.create` — pagarnya di `POST /api/inspections`, bukan di
    # sini. Menyembunyikan daftar tidak menambah keamanan, hanya menambah kebingungan.
    return {"items": out, "kind": want,
            "can_create": await has_permission(actor, "inspection", "create")}   # PR-T2 — = gerbang POST /inspections


@router.get("/inspections/{ins_id}/pdf")
async def inspection_pdf(ins_id: str, request: Request,
                         download: bool = Query(True)):
    """Cetak SPK Inspeksi lewat PLATFORM DOKUMEN (G-4), bukan mesin PDF sendiri.

    Sengaja menumpang platform: kop surat per badan usaha, blok "Referensi Dokumen",
    QR Jejak Dokumen, dan tanda tangan elektronik sudah hidup di sana. Membuat mesin
    kedua berarti dokumen inspeksi akan berbeda rupa dari 22 dokumen lain — dan
    perbaikan kop surat harus dikejar di dua tempat.
    """
    actor = await require_permission(request, "inspection", "view")
    doc = await _guarded(ins_id, request, actor)
    from fastapi.responses import Response

    from services import pdf_service
    try:
        content, media, built = await pdf_service.render_document(
            "inspection_spk", doc["id"], doc.get("entity_id", ""), fmt="pdf")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500,
                            detail=f"Gagal mencetak SPK inspeksi: {exc}") from exc
    num = str(built["doc"].get("number") or doc["id"]).replace("/", "-")
    disp = "attachment" if download else "inline"
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'{disp}; filename="SPK-Inspeksi-{num}.pdf"'})


@router.get("/inspections/queue/qc-tasks")
async def qc_tasks_without_doc(request: Request) -> List[Dict[str, Any]]:
    """Tugas QC yang BELUM punya SPK inspeksi — jaring pengaman, bukan pintu kedua.

    Dokumen `po_receipt` lahir otomatis saat barang masuk antrean QC. Daftar ini ada
    supaya kalau otomatisasi itu pernah gagal (mis. penerimaan lama sebelum FASE I),
    kepala gudang MELIHATNYA dan bisa menerbitkan SPK-nya — bukan menemukannya
    setahun kemudian saat barang sudah terjual.
    """
    await require_permission(request, "inspection", "view")
    ctx = await entity_ctx(request)
    tasks = await db.wms_tasks.find(
        resolve_list_scope("wms_tasks",
                           {"flow_type": "inbound", "status": "qc_pending"}, ctx),
        {"_id": 0, "id": 1, "po_id": 1, "po_number": 1, "product_name": 1,
         "quantity": 1, "unit": 1, "updated_at": 1}).to_list(200)
    have = {d.get("task_id") for d in await db[svc.COLL].find(
        {"task_id": {"$ne": ""}}, {"_id": 0, "task_id": 1}).to_list(2000)}
    return [t for t in tasks if t["id"] not in have]


class MdqCutIn(BaseModel):
    cut_yard: float = 0.25
    weight_kg: Optional[float] = None
    reason: str = ""


@router.post("/inspections/{ins_id}/lines/{line_id}/mdq-cut")
async def mdq_cut_ep(ins_id: str, line_id: str, payload: MdqCutIn, request: Request) -> Dict[str, Any]:
    """L04 LN-042 — potong uji MD Quality (default 0,25 yard) sebagai mutasi pemakaian, idempoten per baris."""
    from services import mdq_cut_service as mcs
    actor = await require_permission(request, "md_quality", "inspect")
    doc = await db.inspections.find_one({"id": ins_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Inspeksi tidak ditemukan.")
    from entity_scope import guard_doc   # G3-A — sama dengan rincian SPK
    await guard_doc(request, "inspections", doc, strict=True)
    out = await mcs.cut(ins_id, line_id, cut_yard=payload.cut_yard, weight_kg=payload.weight_kg,
                        reason=payload.reason, actor=actor)
    if not out.get("replayed"):
        await audit(actor.get("name", ""), "mdq_cut", "inspections", ins_id,
                    {"line_id": line_id, "qty": out.get("qty"), "unit": out.get("unit"), "basis": out.get("basis")})
    return out
