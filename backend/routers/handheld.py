"""PREP-G — API aplikasi handheld Chainway C72 (prefix `/api/handheld`). Kontrak: `middleware/c72-app/docs/02_ARSITEKTUR_DAN_KONTRAK.md`.

Identitas:
  * `GET /device/config` — PERANGKAT saja (`X-Device-Key`): binding gudang/site, profil, batas, jam server.
  * Endpoint kerja — PERANGKAT **dan** PENGGUNA (`X-Device-Key` + `Authorization: Bearer`): izin per jenis tugas =
    izin endpoint web asal, cakupan = gudang perangkat ∩ lokasi kerja pengguna.
  * `/devices*` — admin/supervisor ERP (sesi pengguna saja): registri, key, cabut, profil, jejak pakai.
Mutasi idempoten lewat ID klien (`client_batch_id` / `client_request_id`, atau header `Idempotency-Key`).
"""
import logging
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, ValidationError, model_validator

import live_context
from dependencies import audit, require_permission
from services import handheld_core as core
from services import handheld_devices as devs
from services import handheld_sync as sync
from services import handheld_tags as tags
from services import handheld_tasks as tasks
from services import live_stream

router = APIRouter(prefix="/api/handheld", tags=["handheld"])
logger = logging.getLogger(__name__)


class AppVersionIn(BaseModel):
    app_version: str = ""


class SessionEndIn(BaseModel):
    operator_session_id: str
    reason: str = ""


class PresenceIn(BaseModel):
    kind: str = Field(..., max_length=40)
    doc_id: str = Field(..., min_length=1, max_length=200)
    active: bool = True


class IdentifyIn(BaseModel):
    epcs: List[str] = Field(default_factory=list, max_length=50)


class ReadIn(BaseModel):
    epc: str = Field(..., max_length=128)
    rssi: Optional[float] = None
    count: int = 1
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    tid: Optional[str] = Field(None, max_length=64)


class ExcludedReadIn(BaseModel):
    """DS-T20 (spec §14 butir 3) — bacaan asing merah yang dikeluarkan operator sebelum kirim: removed = sudah dikeluarkan
    dari truk · nearby = bacaan nyasar (roll di sekitar, tidak dimuat) · other = lainnya (catatan wajib)."""
    epc: str = Field(..., max_length=128)
    rssi: Optional[float] = None
    reason: Literal["removed", "nearby", "other"]
    note: str = Field("", max_length=200)

    @model_validator(mode="after")
    def _catatan_lainnya(self) -> "ExcludedReadIn":
        if self.reason == "other" and not self.note.strip():
            raise ValueError("Alasan 'Lainnya' wajib disertai catatan.")
        return self


class NearbyReadIn(BaseModel):
    epc: str = Field(..., max_length=128)
    rssi: Optional[float] = None


class BatchIn(BaseModel):
    client_batch_id: str = ""
    kind: str
    doc_id: str
    session_id: Optional[str] = None
    snapshot_version: Optional[str] = None
    operator_session_id: Optional[str] = None
    user_id: Optional[str] = None
    device_time: Optional[str] = None
    clock_offset_ms: Optional[int] = None
    clock_synced: Optional[bool] = None
    captured_from: Optional[str] = None
    captured_to: Optional[str] = None
    reads: List[ReadIn] = Field(default_factory=list, max_length=2000)
    labels: List[str] = Field(default_factory=list, max_length=500)
    label_reason: str = Field("", max_length=300)
    lines: List[Dict[str, Any]] = Field(default_factory=list, max_length=50)
    bin_id: str = ""
    simulated: bool = False          # radio tiruan perangkat (demo/UAT) — bukti berlabel simulasi, tanpa mutasi stok
    # DS-T20 (spec §14) — jangkauan yang dipakai + bukti radio; opsional (aplikasi lama tetap jalan), di luar digest.
    range_preset: Optional[Literal["near", "normal", "far"]] = None
    power_dbm: Optional[int] = Field(None, ge=0, le=50)
    # DS-FR3 (ulasan akhir I3b, T20-2) — bukti mentah, divalidasi PER BUTIR di `_bukti` (ExcludedReadIn / NearbyReadIn):
    # butir tidak sah dibuang & dilaporkan di `evidence_rejected`; bacaan nyata batch tidak ikut ditolak (dulu 422 utuh).
    excluded_reads: Any = None
    nearby_reads: Any = None


# Batas per kiriman = batas C5 (`ForeignReads.MAX_EXCLUDED` / `MAX_NEARBY`); daftar > BUKTI_MAKS butir tidak diproses.
BUKTI = {"excluded_reads": (ExcludedReadIn, 50, "bacaan dikeluarkan"), "nearby_reads": (NearbyReadIn, 200, "roll di sekitar")}
BUKTI_MAKS = 2000
_PESAN_KOLOM = {"epc": "EPC wajib diisi (teks, maks. 128 karakter).", "rssi": "rssi harus angka (dBm).",
                "reason": "Alasan harus removed, nearby, atau other.", "note": "Catatan harus teks, maks. 200 karakter."}


def _pesan_bukti(exc: ValidationError) -> str:
    e = exc.errors()[0]
    kolom = [x for x in e.get("loc") or () if isinstance(x, str)]
    if kolom and kolom[0] in _PESAN_KOLOM:
        return _PESAN_KOLOM[kolom[0]]
    if e.get("type") == "value_error" and (e.get("ctx") or {}).get("error"):
        return str(e["ctx"]["error"])          # pesan validator model (Indonesia), mis. 'Lainnya' wajib bercatatan
    return "Butir bukti harus objek {epc, rssi, …}."


def _isi(field: str, item: Any) -> Dict[str, str]:
    """DS-FR4 (K-RFID-12) — alasan & catatan mentah butir `excluded_reads` yang ditolak: dicatat di sesi cek muat (hasilnya
    TIDAK BERSIH bila tidak diganti pengecualian sah) dan terbaca admin gudang."""
    if field != "excluded_reads" or not isinstance(item, dict):
        return {}
    return {k: item[k].strip()[:200] if isinstance(item.get(k), str) else "" for k in ("reason", "note")}


def _bukti(payload: BatchIn) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """Bukti radio yang sah per butir + daftar yang ditolak `{field, index, epc, [reason, note,] message}` (C5:
    peringatan, tidak ditandai terkirim; `excluded_reads` membawa alasan & catatan mentah — DS-FR4)."""
    keep: Dict[str, List[Dict[str, Any]]] = {}
    ditolak: List[Dict[str, Any]] = []
    for field, (model, cap, label) in BUKTI.items():
        raw, keep[field] = getattr(payload, field), []
        if raw is None:
            continue
        if not isinstance(raw, list) or len(raw) > BUKTI_MAKS:
            ditolak.append({"field": field, "index": None, "epc": "",
                            "message": f"{field} harus daftar (maks. {BUKTI_MAKS} butir) — tidak diproses."})
            continue
        for i, item in enumerate(raw):
            epc = item.get("epc") if isinstance(item, dict) else None
            epc = epc.strip()[:128] if isinstance(epc, str) else ""
            dasar = {"field": field, "index": i, "epc": epc, **_isi(field, item)}
            try:
                ok = model.model_validate(item).model_dump()
            except ValidationError as exc:
                ditolak.append({**dasar, "message": _pesan_bukti(exc)})
                continue
            if len(keep[field]) >= cap:
                ditolak.append({**dasar, "message": f"Melebihi batas {cap} {label} per kiriman."})
                continue
            keep[field].append(ok)
    return keep, ditolak


class RequestIn(BaseModel):
    client_request_id: str = ""
    operator_session_id: Optional[str] = None
    user_id: Optional[str] = None
    session_id: Optional[str] = None


class CutIn(RequestIn):
    roll_id: str = ""
    epc: str = ""
    actual_length: Optional[float] = Field(None, gt=0)
    reason: str = Field("", max_length=300)


class TagWriteIn(RequestIn):
    code: str = ""
    roll_id: str = ""
    reason: str = Field("", max_length=300)


class TagConfirmIn(RequestIn):
    verified_epc: str = ""
    tid: Optional[str] = Field(None, max_length=64)
    rssi: Optional[float] = None
    attempts: Optional[int] = None
    write_power_dbm: Optional[int] = None


class TagFailIn(RequestIn):
    reason: str = Field("", max_length=300)
    attempts: Optional[int] = None


class PoolIn(BaseModel):
    count: int = Field(50, ge=1, le=200)


class LineIdsIn(BaseModel):
    line_ids: List[str] = Field(default_factory=list, max_length=500)


class LabelIn(BaseModel):
    raw: str = Field(..., max_length=2000)
    supplier_id: str = ""


class RackIn(BaseModel):
    done: bool = True


class DeviceCreateIn(BaseModel):
    name: str
    warehouse_id: str
    code: str = ""
    location: str = ""
    scope_level: str = "site"
    profile: Dict[str, Any] = Field(default_factory=dict)
    base_url: str = ""


class RevokeIn(BaseModel):
    reason: str


class ProfileIn(BaseModel):
    profile: Optional[Dict[str, Any]] = None
    scope_level: Optional[str] = None


def _key(request: Request, body_key: str) -> str:
    return (body_key or request.headers.get("Idempotency-Key") or "").strip()


def _tanpa_perubahan(out: Dict[str, Any]) -> bool:
    """Hasil yang tidak mengubah apa pun: final ditolak/konflik (HTTP 200), putar ulang `once()`, atau batch yang semua
    butirnya konflik/ditolak (tidak ada butir yang diterapkan)."""
    if out.get("replay") or out.get("status") in ("rejected", "conflict"):
        return True
    items = out.get("items")
    return isinstance(items, list) and all(i.get("conflict") for i in items)


async def _tandai(ctx: core.HandheldCtx, kind: str, doc_id: str, out: Dict[str, Any]) -> Dict[str, Any]:
    """DS-T5 — tanda PT pemilik dokumen untuk sinyal "data seketika" (spec §5.4a aturan 1, wajib di semua tulisan handheld:
    PT rumah operator bukan PT dokumen). Tanpa tanda (→ sinyal umum ber-cakupan PT operator) bila hasilnya tidak mengubah
    apa pun, atau bila dokumennya di luar jangkauan operator — PT dan gudangnya (`/presence` tidak memeriksa dokumen). Transfer
    antar-PT dengan operator di salah satu PT tetap menandai kedua PT. Cek muat: `ids` = dokumen `<so>~<gudang>` + id SO.
    Galat membaca PT tidak menggagalkan permintaan — tulisannya sudah terjadi."""
    if live_context.current() is None or _tanpa_perubahan(out):
        return out
    try:
        ents = await tasks.doc_entities(ctx, kind, doc_id)
        if await tasks.dalam_jangkauan(ctx, kind, doc_id, ents):
            so = doc_id.split("~", 1)[0] if kind in ("outbound_so", "outbound_sample") and "~" in doc_id else ""
            live_context.mark(entity_ids=ents, ids=[doc_id, so] if so else [doc_id], kind=kind)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] tanda PT handheld %s/%s gagal diabaikan: %s", kind, doc_id, exc)
    return out


# ─── Perangkat ────────────────────────────────────────────────────────────────
@router.get("/device/config")
async def device_config(request: Request, app_version: str = "") -> Dict[str, Any]:
    from services import handheld_makloon as hm   # GRG — APK < 0.3.0 tidak menerima jenis Keluar · Makloon
    dev = await core.device_from(request)
    return hm.saring(await core.device_config(dev, app_version), app_version or dev.get("handheld_app_version"))


# ─── Sesi operator ────────────────────────────────────────────────────────────
@router.post("/session/start")
async def session_start(payload: AppVersionIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request)
    # FIX-1 (audit B2b RFID-7, selaras B1 UI-23) — sesi operator hanya untuk akun yang boleh mengerjakan minimal satu
    # jenis tugas gudang; dulu sopir (izin logistik saja) mendapat sesi C72 dengan gudang SRG-01.
    if not any(k.get("allowed") for k in await core.allowed_kinds(ctx.user)):
        raise core.err(403, "NO_HANDHELD_KIND", "Akun ini tidak berizin mengerjakan tugas gudang di perangkat handheld.")
    op = await core.start_operator(ctx, payload.app_version)
    await audit(ctx.actor_name, "handheld_operator_login", "rfid_device", ctx.device["id"],
                {"device": ctx.device.get("code"), "operator_session_id": op["id"]}, source=ctx.source)
    from services import handheld_makloon as hm   # GRG — APK < 0.3.0 tidak menerima jenis Keluar · Makloon
    return hm.saring(await core.me(ctx, op), await hm.versi_app(ctx, op))


@router.post("/session/end")
async def session_end(payload: SessionEndIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request)
    op = await core.end_operator(ctx, payload.operator_session_id, payload.reason)
    await audit(ctx.actor_name, "handheld_operator_logout", "rfid_device", ctx.device["id"],
                {"device": ctx.device.get("code"), "operator_session_id": op["id"]}, source=ctx.source)
    return {"ok": True, "operator_session": op}


@router.get("/me")
async def me(request: Request) -> Dict[str, Any]:
    from services import handheld_makloon as hm   # GRG — APK < 0.3.0 tidak menerima jenis Keluar · Makloon
    ctx = await core.context(request)
    return hm.saring(await core.me(ctx), await hm.versi_app(ctx))


# ─── Tugas & yang diharapkan ──────────────────────────────────────────────────
@router.get("/tasks/summary")
async def tasks_summary(request: Request) -> Dict[str, Any]:
    ctx = await core.context(request)
    kinds = await core.allowed_kinds(ctx.user)
    from services import handheld_makloon as hm   # GRG — APK < 0.3.0: tanpa Keluar · Makloon (tab Tugas APK lama)
    kinds = hm.saring_jenis(kinds, await hm.versi_app(ctx))
    for k in kinds:
        # Hanya dokumen yang benar-benar tugas (opname: sesi berjalan, bukan setiap gedung — 7 Des 2026).
        k["open_count"] = sum(1 for r in await tasks.list_tasks(ctx, k["code"], "", 300) if r.get("counts_as_task", True)) \
            if k["allowed"] else 0
    return {"kinds": kinds, "warehouses": [w["id"] for w in ctx.warehouses], "features": await core.features(ctx.user)}


@router.post("/presence")
async def presence_touch(payload: PresenceIn, request: Request) -> Dict[str, Any]:
    """Penanda "sedang dikerjakan" (bukan kunci): alat memanggil saat dokumen dibuka, berkala, dan saat ditutup."""
    from services import handheld_presence as presence
    ctx = await core.kind_context(request, payload.kind)
    return await _tandai(ctx, payload.kind, payload.doc_id,
                         await presence.touch(ctx, payload.kind, payload.doc_id, payload.active))


@router.get("/live")
async def live(request: Request, topics: str = ""):
    """DS-T4 — SSE "data seketika" (spec §5.5). Cakupan = PT operator (`ctx.entity_ids`); perangkat tidak punya PT.
    Tiap 60 dtk konteks dihitung ulang (`core.context`): kunci dicabut/perangkat nonaktif atau sesi login operator tidak
    sah lagi → `bye auth`."""
    ctx = await core.context(request)

    async def reauth() -> Optional[List[str]]:
        try:
            return (await core.context(request)).entity_ids
        except HTTPException as exc:
            if exc.status_code in (401, 403):   # kunci/perangkat atau sesi operator ditolak → `bye auth`
                return None
            raise                               # galat lain bukan soal sesi → `bye restart`, klien menyambung ulang

    return live_stream.live_response(request, user_id=ctx.user["id"], entities=ctx.entity_ids, kind="handheld",
                                     topics=topics, reauth=reauth)


@router.post("/identify")
async def identify_tags(payload: IdentifyIn, request: Request) -> Dict[str, Any]:
    """Identitas tag asing (roll lain saat cek muat dsb.) — hanya membaca."""
    ctx = await core.context(request, ("wms", "view"))
    return await tags.identify(ctx, payload.epcs)


@router.get("/tasks")
async def list_tasks(request: Request, kind: str, q: str = "", limit: int = 100) -> Dict[str, Any]:
    ctx = await core.kind_context(request, kind)
    rows = await tasks.list_tasks(ctx, kind, q, limit)
    return {"kind": kind, "count": len(rows), "tasks": rows}


@router.get("/tasks/{kind}/{doc_id}/expected")
async def expected(kind: str, doc_id: str, request: Request, offset: int = Query(0, ge=0),
                   limit: int = Query(5000, ge=1, le=5000), start: bool = False) -> Dict[str, Any]:
    ctx = await core.kind_context(request, kind)
    out = await tasks.expected(ctx, kind, doc_id, offset, limit, start)
    if start and out.get("session_id"):
        await audit(ctx.actor_name, "handheld_session_opened", "rfid_verify_session", out["session_id"],
                    {"kind": kind, "doc_id": doc_id}, source=ctx.source)
    return out


@router.post("/batches")
async def post_batch(payload: BatchIn, request: Request) -> Dict[str, Any]:
    ctx = await core.kind_context(request, payload.kind)
    body = payload.model_dump()
    body["client_batch_id"] = _key(request, payload.client_batch_id)
    bukti, body["evidence_rejected"] = _bukti(payload)   # DS-FR3 (I3b) — bukti tidak sah dibuang per butir
    body.update(bukti)
    return await _tandai(ctx, payload.kind, payload.doc_id, await sync.submit_batch(ctx, body))


@router.post("/tasks/{kind}/{doc_id}/complete")
async def complete(kind: str, doc_id: str, payload: RequestIn, request: Request) -> Dict[str, Any]:
    ctx = await core.kind_context(request, kind)
    body = payload.model_dump()
    body["client_request_id"] = _key(request, payload.client_request_id)
    return await _tandai(ctx, kind, doc_id, await sync.complete(ctx, kind, doc_id, body))


@router.post("/tasks/cutting/{task_id}/cut")
async def cut(task_id: str, payload: CutIn, request: Request) -> Dict[str, Any]:
    ctx = await core.kind_context(request, "cutting")
    body = payload.model_dump()
    body["client_request_id"] = _key(request, payload.client_request_id)
    return await _tandai(ctx, "cutting", task_id, await sync.cut(ctx, task_id, body))


# ─── Roll, tag & tulis EPC ────────────────────────────────────────────────────
@router.get("/lookup")
async def lookup(request: Request, code: str = Query(..., min_length=1, max_length=200)) -> Dict[str, Any]:
    ctx = await core.context(request, ("wms", "view"))
    return await tags.lookup(ctx, code)


@router.get("/rolls/{roll_id}/info")
async def roll_info(roll_id: str, request: Request) -> Dict[str, Any]:
    """ADAPTASI P3 — Info roll C5 (kartu + Riwayat + Dokumen + izin tombol); hanya membaca, tidak mencatat pindai."""
    ctx = await core.context(request, ("wms", "view"))
    return await core.roll_info(ctx, roll_id)


class RollCorrectIn(RequestIn):
    """ADAPTASI P4 — Ubah data roll C5 (badan sama dengan ERP)."""
    changes: Dict[str, Any] = Field(default_factory=dict)
    reason: str = Field("", max_length=500)
    expected: Dict[str, Any] = Field(default_factory=dict)


class RollReprintIn(RequestIn):
    note: str = Field("", max_length=300)


@router.post("/rolls/{roll_id}/correct")
async def roll_correct(roll_id: str, payload: RollCorrectIn, request: Request) -> Dict[str, Any]:
    """ADAPTASI P4 — Ubah data roll (izin `inventory.correct_roll`); `Idempotency-Key` wajib; 409 = data terbaru."""
    ctx = await core.context(request, ("inventory", "correct_roll"))
    return await core.roll_correct(ctx, roll_id, payload.model_dump(), _key(request, payload.client_request_id))


@router.post("/rolls/{roll_id}/reprint-label")
async def roll_reprint(roll_id: str, payload: RollReprintIn, request: Request) -> Dict[str, Any]:
    """ADAPTASI P4 — Cetak ulang label (izin `wms.print`; roll ber-tag hidup → ganti tag, EPC baru) → nomor job + status printer."""
    ctx = await core.context(request, ("wms", "print"))
    return await core.roll_reprint(ctx, roll_id, payload.note, _key(request, payload.client_request_id),
                                   operator_session_id=payload.operator_session_id, user_id=payload.user_id)


# ─── C5-BKL: Barang Keluar Manual dari C5 (pemilik 22 Des 2026) ───────────────
class BklPreviewIn(BaseModel):
    """Isian berbawaan semua: badan `{}` lolos validasi lalu ditolak kunci perangkat (sapuan izin PR-T8)."""
    entity_id: str = Field("", max_length=80)
    warehouse_id: str = Field("", max_length=80)
    epcs: List[str] = Field(default_factory=list, max_length=2000)   # = handheld_manual_issue.MAKS_EPC


class BklSubmitIn(RequestIn):
    entity_id: str = Field("", max_length=80)
    warehouse_id: str = Field("", max_length=80)
    tujuan: str = Field("", max_length=40)
    note: str = Field("", max_length=500)
    recipient_name: str = Field("", max_length=160)
    roll_ids: List[str] = Field(default_factory=list, max_length=500)


@router.get("/manual-issues/options")
async def bkl_options(request: Request) -> Dict[str, Any]:
    """PT bermode adaptasi + tujuan (sama dengan form ERP) + gudang + kontrol dua orang. Izin `inventory.manual_out` +
    `wms.scan`."""
    from services import handheld_manual_issue as hmi
    ctx = await core.context(request, hmi.PERM_BKL)
    return await hmi.opsi(ctx)


@router.post("/manual-issues/preview")
async def bkl_preview(payload: BklPreviewIn, request: Request) -> Dict[str, Any]:
    """EPC tumpukan → roll diterima / ditolak + alasan, per artikel. Hanya membaca."""
    from services import handheld_manual_issue as hmi
    ctx = await core.context(request, hmi.PERM_BKL)
    return await hmi.pratinjau(ctx, payload.model_dump())


@router.post("/manual-issues")
async def bkl_submit(payload: BklSubmitIn, request: Request) -> Dict[str, Any]:
    """Roll diterima → BKL roll utuh lewat `manual_issue_service` (posting langsung; kontrol dua orang "2" → draf).
    `Idempotency-Key` wajib (kirim ulang = BKL yang sama)."""
    from services import handheld_manual_issue as hmi
    ctx = await core.context(request, hmi.PERM_BKL)
    out = await hmi.keluarkan(ctx, payload.model_dump(), _key(request, payload.client_request_id))
    if live_context.current() is not None and not out.get("replay"):
        live_context.mark(entity_ids=[payload.entity_id], ids=[(out.get("issue") or {}).get("id") or ""],
                          kind="manual_issue")
    return out


@router.get("/untagged")
async def untagged(request: Request, warehouse_id: str = "", limit: int = 300) -> Dict[str, Any]:
    ctx = await core.context(request, ("wms", "view"))
    rows = await tags.untagged(ctx, warehouse_id, limit)
    return {"count": len(rows), "rolls": rows}


@router.post("/tag-writes")
async def tag_write(payload: TagWriteIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request, core.TAG_WRITE_PERM)
    body = payload.model_dump()
    body["client_request_id"] = _key(request, payload.client_request_id)
    return await tags.create_write(ctx, body)


@router.post("/tag-writes/{write_id}/confirm")
async def tag_confirm(write_id: str, payload: TagConfirmIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request, core.TAG_WRITE_PERM)
    body = payload.model_dump()
    body["client_request_id"] = _key(request, payload.client_request_id)
    return await tags.confirm_write(ctx, write_id, body)


@router.post("/tag-writes/{write_id}/fail")
async def tag_fail(write_id: str, payload: TagFailIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request, core.TAG_WRITE_PERM)
    return await tags.fail_write(ctx, write_id, payload.model_dump())


# ─── Daftar Awal ──────────────────────────────────────────────────────────────
REG_PERM = core.KINDS["registration"]["perm"]


@router.get("/registration/catalog")
async def reg_catalog(request: Request, q: str = "", limit: int = 3000) -> Dict[str, Any]:
    ctx = await core.context(request, REG_PERM)
    return await tasks.catalog(ctx, q, limit)


@router.post("/registration/{sid}/epc-pool")
async def reg_pool(sid: str, payload: PoolIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request, REG_PERM)
    out = await tags.reserve_epcs(ctx, sid, payload.count)
    await audit(ctx.actor_name, "registration_epc_reserved", "cycle_count", sid, {"device": ctx.device.get("code"),
                                                                                    "reserved": out["count"]}, source=ctx.source)
    return out


@router.post("/registration/{sid}/lines/mark-written")
async def reg_written(sid: str, payload: LineIdsIn, request: Request) -> Dict[str, Any]:
    ctx = await core.context(request, REG_PERM)
    return await tags.mark_written(ctx, sid, payload.line_ids)


@router.post("/registration/{sid}/label-decode")
async def reg_label(sid: str, payload: LabelIn, request: Request) -> Dict[str, Any]:
    from services import initial_registration_lines as irl
    ctx = await core.context(request, REG_PERM)
    return await irl.decode_label(await tasks.registration_session(ctx, sid), payload.raw, payload.supplier_id.strip())


@router.post("/registration/{sid}/racks/{rack_id}")
async def reg_rack(sid: str, rack_id: str, payload: RackIn, request: Request) -> Dict[str, Any]:
    from services import initial_registration_service as irs
    ctx = await core.context(request, REG_PERM)
    return await irs.mark_rack(await tasks.registration_session(ctx, sid), rack_id, payload.done, ctx.user)


# ─── Admin: registri perangkat ────────────────────────────────────────────────
@router.get("/devices")
async def list_devices(request: Request, warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    """RFID-C — layar "Perangkat handheld": saringan gudang + cakupan lokasi kerja (sama dengan `GET /rfid/devices`);
    `server_time` + `stale_after_sec` supaya layar menghitung umur detak tanpa memakai jam peramban."""
    await require_permission(request, "wms", "view")
    from core_utils import now_iso
    from entity_scope import entity_ctx
    from services import location_scope
    ctx = await entity_ctx(request)
    rows = await devs.list_devices(location_scope.warehouse_filter(await location_scope.view_for(ctx), warehouse_id))
    return {"count": len(rows), "devices": rows, "server_time": now_iso(), "stale_after_sec": devs.stale_after_sec()}


@router.post("/devices")
async def create_device(payload: DeviceCreateIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    out = await devs.create(payload.model_dump(), actor["name"])
    await audit(actor["name"], "handheld_device_created", "rfid_device", out["device"]["id"],
                {"code": out["device"].get("code"), "warehouse_id": payload.warehouse_id, "scope_level": payload.scope_level})
    return out


@router.post("/devices/{device_id}/rotate-key")
async def rotate_key(device_id: str, request: Request, base_url: str = "") -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    out = await devs.rotate_key(device_id, base_url)
    await audit(actor["name"], "rfid_device_key_issued", "rfid_device", device_id, {"regenerate": True, "via": "handheld"})
    return out


@router.post("/devices/{device_id}/revoke")
async def revoke(device_id: str, payload: RevokeIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "revoke")
    out = await devs.revoke(device_id, payload.reason, actor["name"])
    await audit(actor["name"], "handheld_device_revoked", "rfid_device", device_id, {}, reason=payload.reason.strip())
    return out


@router.post("/devices/{device_id}/enable")
async def enable(device_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    out = await devs.enable(device_id)
    await audit(actor["name"], "handheld_device_enabled", "rfid_device", device_id, {})
    return out


@router.put("/devices/{device_id}/profile")
async def set_profile(device_id: str, payload: ProfileIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "rfid_device", "configure")
    out = await devs.set_profile(device_id, payload.profile, payload.scope_level)
    await audit(actor["name"], "handheld_profile_set", "rfid_device", device_id,
                {"profile_version": out.get("profile_version"), "scope_level": out.get("scope_level")})
    return out


@router.get("/devices/{device_id}/activity")
async def device_activity(device_id: str, request: Request, limit: int = 50) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    return await devs.activity(device_id, limit)
