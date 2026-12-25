"""C5-BKL — Barang Keluar Manual dari C5 (keputusan pemilik 22 Des 2026).

Staf memisahkan roll yang keluar, memindai tumpukan dengan preset jangkauan Dekat, meninjau daftar, lalu menekan
"Keluarkan". Ini BUKAN mesin keluar stok kedua: dokumen dibuat dan diposting lewat jalur ERP yang sama
(`manual_issue_service.create` + `post` → `doc_posting_claim`, kontrol dua orang, periode buku, mode adaptasi, mutasi).

  * Izin = izin BKL di ERP (`inventory.manual_out`, buat + posting) DAN `wms.scan` (pindai RFID di C5). Cakupan = PT
    penugasan operator (`ctx.entity_ids`) ∩ PT bermode adaptasi; gudang = gudang perangkat ∩ lokasi kerja
    (`ctx.warehouse_ids`) yang boleh dipakai PT itu (`warehouse_scope_service`).
  * `opsi` — PT (mode adaptasi aktif) + daftar tujuan per PT (`adaptasi_service.tujuan_keluar`, sama dengan form ERP) +
    gudang + tanda kontrol dua orang (`dual_control.butuh_orang_kedua`: "2" → C5 menyimpan DRAF).
  * `pratinjau` — EPC hasil pindai → roll DITERIMA / DITOLAK + alasannya (hanya membaca; tidak mencatat pindai). Ditolak:
    tag tak dikenal / tidak aktif, roll milik PT lain, di gudang lain, tidak `available` / dipegang dokumen lain
    (`manual_issue_service.alasan_tidak_tersedia`, kalimat yang sama dengan ERP), area beku Daftar Awal, lebih dari batas
    satu dokumen. Roll di luar cakupan operator tidak dibuka rinciannya.
  * `keluarkan` — roll yang diterima → SATU BKL roll UTUH (tanpa potong). Idempoten per (perangkat, `Idempotency-Key`)
    lewat `handheld_sync.once`; dokumen membawa `client_ref` = `<perangkat>:<kunci>` sehingga permintaan yang terputus
    sesudah draf dibuat memakai draf yang SAMA saat diulang (tidak ada dokumen kedua). Roll diperiksa ulang lebih dulu
    (ada yang berubah → 409 tanpa dokumen), lalu periode buku. Kontrol dua orang "2" → draf saja ("posting orang lain di
    ERP"); selain itu langsung `post`. Posting ditolak dan dokumen kembali draf → draf dibatalkan otomatis (tidak ada draf
    yatim; staf memindai ulang); dokumen yang tertahan `posting` dibiarkan untuk diselesaikan di ERP.
Tidak ada yang dicetak dari jalur ini.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from dependencies import audit, has_permission
from services import manual_issue_service as svc
from services.handheld_core import HandheldCtx, err

PERM_BKL = ("inventory", "manual_out")
PERM_SCAN = ("wms", "scan")
SCOPE = "manual_issue"
#: EPC per pratinjau = batas bacaan satu batch C5 (`batch.max_reads`).
MAKS_EPC = 2000
_SEMENTARA = {"SAGA_IN_PROGRESS", "PROSES_DITERUSKAN", "REQUEST_IN_PROGRESS", "ROLL_BUSY"}


# ── izin & pagar ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def boleh(user: Dict[str, Any]) -> bool:
    """Ubin "Barang Keluar" C5: izin BKL ERP + pindai RFID."""
    return bool(await has_permission(user, *PERM_BKL) and await has_permission(user, *PERM_SCAN))


async def wajib_izin(ctx: HandheldCtx) -> None:
    """`core.context` sudah memeriksa `inventory.manual_out`; di sini izin kedua (`wms.scan`)."""
    if not await has_permission(ctx.user, *PERM_SCAN):
        raise err(403, "PERMISSION_DENIED", f"Izin {PERM_SCAN[0]}.{PERM_SCAN[1]} diperlukan untuk pekerjaan ini.")


async def _pagar(ctx: HandheldCtx, entity_id: str, warehouse_id: str) -> Dict[str, Any]:
    """PT penugasan + gudang cakupan perangkat & lokasi kerja + mode adaptasi + gudang boleh dipakai PT → dok gudang."""
    from services import adaptasi_service, location_scope
    from services import warehouse_scope_service as whscope
    eid, wid = (entity_id or "").strip(), (warehouse_id or "").strip()
    if not eid:
        raise err(400, "PT_WAJIB", "Pilih PT dulu.")
    if not wid:
        raise err(400, "GUDANG_WAJIB", "Pilih gudang dulu.")
    if eid not in ctx.entity_ids:
        raise err(403, "ENTITY_DENIED", "PT ini bukan PT penugasan Anda.")
    ctx.assert_warehouse(wid, "gudang ini")
    await adaptasi_service.wajib_aktif(eid)
    await location_scope.assert_warehouse(ctx.user, wid, "mencatat Barang Keluar Manual di gudang ini")
    return await whscope.assert_usable(wid, eid, action="mengeluarkan Barang Keluar Manual dari sini")


# ── pilihan layar ────────────────────────────────────────────────────────────────────────────────────────────────────
async def opsi(ctx: HandheldCtx) -> Dict[str, Any]:
    from services import adaptasi_service, dual_control
    from services import warehouse_scope_service as whscope
    await wajib_izin(ctx)
    nama = await whscope.entity_name_map()
    whs = [w async for w in db.warehouses.find({"id": {"$in": ctx.warehouse_ids}, "active": {"$ne": False}}, {"_id": 0})]
    whs.sort(key=lambda w: (w.get("code") or "", w.get("name") or ""))
    pts: List[Dict[str, Any]] = []
    for eid in ctx.entity_ids:
        if not await adaptasi_service.mode_aktif(eid):
            continue
        row: Dict[str, Any] = {"id": eid, "name": nama.get(eid, eid), "tujuan": [], "tujuan_error": "",
                               "dua_orang": await dual_control.butuh_orang_kedua(svc.AKSI_KONTROL, eid),
                               "warehouse_ids": [w["id"] for w in whs if whscope.is_usable(w, eid)]}
        try:
            row["tujuan"] = [{"kode": str(t.get("kode") or ""), "label": str(t.get("label") or t.get("kode") or ""),
                              "status_akhir": t.get("status_akhir") or "",
                              "keterangan_wajib": bool(t.get("keterangan_wajib"))}
                             for t in await adaptasi_service.tujuan_keluar(eid)
                             if t.get("kode") and t.get("status_akhir") in svc.STATUS_KELUAR]
        except HTTPException as exc:
            row["tujuan_error"] = _pesan(exc)   # pengaturan tujuan tak terbaca: PT tampil, tujuan kosong + sebabnya
        pts.append(row)
    return {"entities": pts, "warehouses": [{"id": w["id"], "code": w.get("code") or "", "name": w.get("name") or ""}
                                            for w in whs],
            "max_rolls": svc.MAKS_BARIS, "max_epcs": MAKS_EPC, "whole_rolls_only": True}


def _pesan(exc: HTTPException) -> str:
    d = exc.detail
    return str(d.get("message") or d) if isinstance(d, dict) else str(d)


# ── penilaian roll ───────────────────────────────────────────────────────────────────────────────────────────────────
def _kanon(raw: Any) -> str:
    from services.epc import try_canonical
    s = str(raw or "").strip()
    return try_canonical(s) or s.upper()


async def _nilai(ctx: HandheldCtx, roll: Dict[str, Any], eid: str, wid: str,
                 freezes: List[Dict[str, Any]], nama_gudang: Dict[str, str]) -> Tuple[str, str]:
    """→ (kode, alasan); ("", "") = roll boleh dikeluarkan lewat BKL dari gudang `wid` untuk PT `eid`."""
    from services import registration_freeze as rf
    if roll.get("owner_entity_id") != eid:
        return "ROLL_PT_LAIN", "Roll milik PT lain."
    if roll.get("warehouse_id") != wid:
        di = nama_gudang.get(roll.get("warehouse_id") or "") if roll.get("warehouse_id") in ctx.warehouse_ids else ""
        return "ROLL_GUDANG_LAIN", f"Roll ada di gudang lain ({di})." if di else "Roll ada di gudang lain."
    alasan = await svc.alasan_tidak_tersedia(roll, warehouse_id=wid, entity_id=eid)
    if alasan:
        return "ROLL_TIDAK_TERSEDIA", alasan
    for f in freezes:
        if rf.hits(f, wid, roll.get("bin_id")):
            return "ROLL_AREA_BEKU", (f"Roll di {rf.area_label(f)} yang sedang dibekukan untuk Daftar Awal "
                                      f"(sesi {f.get('name') or f.get('id')}) — tunggu sesi itu selesai.")
    return "", ""


def _baris(roll: Dict[str, Any], info: Dict[str, Any], epc: str = "") -> Dict[str, Any]:
    from services import roll_state as rs
    st = roll.get("status") or ""
    return {"epc": epc, "roll_id": roll["id"], "roll_no": info.get("roll_no") or roll.get("roll_no") or "",
            "product_id": roll.get("product_id") or "", "product_name": info.get("product_name") or "",
            "sku": info.get("sku") or "", "lot": info.get("lot") or "",
            "qty": round(float(roll.get("length_remaining") or 0), 4), "unit": roll.get("unit") or "",
            "status": st, "status_label": rs.STATUSES.get(st, {}).get("label", st), "bin_code": info.get("bin_code") or ""}


def _total(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    per: Dict[str, float] = {}
    for r in rows:
        per[r.get("unit") or ""] = per.get(r.get("unit") or "", 0.0) + float(r.get("qty") or 0)
    return [{"unit": u, "qty": round(q, 4)} for u, q in per.items()]


def _kelompok(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per artikel/varian (produk): jumlah roll + total qty per satuan, urut nama."""
    per: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        g = per.setdefault(r["product_id"], {"product_id": r["product_id"], "product_name": r["product_name"],
                                             "sku": r["sku"], "rolls": 0, "roll_ids": [], "_rows": []})
        g["rolls"] += 1
        g["roll_ids"].append(r["roll_id"])
        g["_rows"].append(r)
    out = []
    for g in sorted(per.values(), key=lambda x: (x["product_name"] or x["sku"] or x["product_id"])):
        g["totals"] = _total(g.pop("_rows"))
        out.append(g)
    return out


async def _roll_dan_info(ids: List[str]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})} if ids else {}
    info = await svc._info_roll(list(rolls.values())) if rolls else {}
    return rolls, info


async def _nama_gudang(ids: List[str]) -> Dict[str, str]:
    return {w["id"]: w.get("name") or w.get("code") or w["id"]
            async for w in db.warehouses.find({"id": {"$in": [i for i in ids if i]}}, {"_id": 0, "id": 1, "name": 1,
                                                                                         "code": 1})}


async def pratinjau(ctx: HandheldCtx, body: Dict[str, Any]) -> Dict[str, Any]:
    """EPC pindai → `{accepted, rejected, groups, total_rolls, totals, dua_orang}` (hanya membaca)."""
    from services import dual_control, registration_freeze as rf
    from services.rfid_service import LIVE_TAG_STATUSES
    await wajib_izin(ctx)
    eid, wid = str(body.get("entity_id") or "").strip(), str(body.get("warehouse_id") or "").strip()
    await _pagar(ctx, eid, wid)
    mentah = body.get("epcs") or []
    if len(mentah) > MAKS_EPC:
        raise err(400, "EPC_TERLALU_BANYAK", f"Satu pemeriksaan paling banyak {MAKS_EPC} tag — kurangi tumpukan.")
    epcs = list(dict.fromkeys(e for e in (_kanon(x) for x in mentah) if e))
    tags: Dict[str, Dict[str, Any]] = {}
    async for t in db.rfid_tags.find({"epc": {"$in": epcs}}, {"_id": 0, "epc": 1, "status": 1, "roll_id": 1}):
        lama = tags.get(t["epc"])
        if not lama or (t.get("status") in LIVE_TAG_STATUSES and lama.get("status") not in LIVE_TAG_STATUSES):
            tags[t["epc"]] = t   # tag hidup diutamakan (EPC unik selama hidup; baris pensiun boleh lebih dari satu)
    rolls, info = await _roll_dan_info(sorted({t.get("roll_id") for t in tags.values()
                                               if t.get("roll_id") and t.get("status") in LIVE_TAG_STATUSES}))
    freezes = await rf.active_freezes([wid])
    nama_gudang = await _nama_gudang([r.get("warehouse_id") for r in rolls.values()])
    accepted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    dilihat: Dict[str, str] = {}
    for epc in epcs:
        t = tags.get(epc)
        if not t:
            rejected.append({"epc": epc, "code": "TAG_TIDAK_DIKENAL",
                             "reason": "Tag tidak dikenal ERP — bukan tag roll KNHOST, atau roll belum didaftarkan."})
            continue
        if t.get("status") not in LIVE_TAG_STATUSES:
            rejected.append({"epc": epc, "code": "TAG_TIDAK_AKTIF",
                             "reason": "Tag ini sudah tidak aktif (dicabut / diganti tag baru) — pakai label terbaru roll."})
            continue
        roll = rolls.get(t.get("roll_id") or "")
        if not roll:
            rejected.append({"epc": epc, "code": "TAG_TANPA_ROLL", "reason": "Tag tidak terhubung ke roll mana pun."})
            continue
        if roll["id"] in dilihat:   # dua tag hidup untuk satu roll: roll dihitung sekali
            continue
        dilihat[roll["id"]] = epc
        kode, alasan = await _nilai(ctx, roll, eid, wid, freezes, nama_gudang)
        terlihat = roll.get("owner_entity_id") in ctx.entity_ids and roll.get("warehouse_id") in ctx.warehouse_ids
        if kode:
            row = _baris(roll, info.get(roll["id"], {}), epc) if terlihat else {"epc": epc, "roll_id": "", "roll_no": ""}
            rejected.append({**row, "code": kode, "reason": alasan})
            continue
        if len(accepted) >= svc.MAKS_BARIS:
            rejected.append({**_baris(roll, info.get(roll["id"], {}), epc), "code": "BATAS_ROLL",
                             "reason": f"Melebihi {svc.MAKS_BARIS} roll per dokumen — keluarkan sisanya di dokumen "
                                       "berikutnya."})
            continue
        accepted.append(_baris(roll, info.get(roll["id"], {}), epc))
    accepted.sort(key=lambda r: (r["product_name"], r["roll_no"]))
    return {"entity_id": eid, "warehouse_id": wid, "accepted": accepted, "rejected": rejected,
            "groups": _kelompok(accepted), "total_rolls": len(accepted), "totals": _total(accepted),
            "dua_orang": await dual_control.butuh_orang_kedua(svc.AKSI_KONTROL, eid), "max_rolls": svc.MAKS_BARIS}


# ── keluarkan ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _jejak(ctx: HandheldCtx, aksi: str, doc: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> None:
    """Jejak sama dengan router ERP (`manual_issue_<aksi>`) + sumber perangkat."""
    await audit(ctx.actor_name, f"manual_issue_{aksi}", "manual_issue", doc["id"],
                {"number": doc.get("number", ""), "status": doc.get("status", ""), "warehouse_id": doc.get("warehouse_id"),
                 "tujuan": doc.get("tujuan", ""), "line_count": doc.get("line_count", 0), "channel": "c5",
                 "device": ctx.device.get("code"), **(data or {})},
                scope_entity_id=doc.get("entity_id") or "", source=ctx.source)


def _hasil(doc: Dict[str, Any], rows: List[Dict[str, Any]], *, posted: bool, nama_gudang: str) -> Dict[str, Any]:
    issued = doc.get("issued") or []
    if posted and issued:
        rows = [{"qty": x.get("qty"), "unit": x.get("unit") or ""} for x in issued]
    n = len(issued) if posted and issued else len(rows)
    if posted:
        pesan = (f"{doc['number']} sudah diposting — {n} roll keluar ({doc.get('tujuan_label') or doc.get('tujuan')}). "
                 "Stok sudah berkurang.")
    else:
        pesan = (f"{doc['number']} disimpan sebagai DRAF — kontrol dua orang aktif di PT ini, jadi posting harus "
                 "dilakukan orang lain di ERP (Persediaan › Barang Keluar Manual). Stok belum berkurang.")
    return {"status": "applied", "posted": posted, "needs_second_person": not posted, "message": pesan,
            "issue": {"id": doc["id"], "number": doc["number"], "status": doc.get("status"),
                      "status_label": svc.STATUS_LABEL.get(doc.get("status") or "", doc.get("status") or ""),
                      "entity_id": doc.get("entity_id"), "warehouse_id": doc.get("warehouse_id"),
                      "warehouse_name": nama_gudang, "tujuan": doc.get("tujuan"), "tujuan_label": doc.get("tujuan_label"),
                      "date": doc.get("date"), "line_count": doc.get("line_count", 0)},
            "total_rolls": n, "totals": _total(rows)}


def _final(exc: HTTPException) -> bool:
    """Penolakan bisnis FINAL (disimpan & diputar ulang `once`); 5xx / 401 / 429 / kode sementara boleh diulang."""
    d = exc.detail if isinstance(exc.detail, dict) else {}
    return exc.status_code < 500 and exc.status_code not in (401, 429) and d.get("code") not in _SEMENTARA


def _sebagai_hasil(exc: HTTPException, **lain: Any) -> Dict[str, Any]:
    d = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    kode = d.get("code") or f"HTTP_{exc.status_code}"
    return {"status": "conflict" if exc.status_code == 409 else "rejected", "items": [], "summary": {},
            "error": {**{k: v for k, v in d.items() if k not in ("retryable", "details")}, "code": kode,
                      "message": d.get("message") or str(d), **lain, "http_status": exc.status_code}}


async def keluarkan(ctx: HandheldCtx, body: Dict[str, Any], key: str) -> Dict[str, Any]:
    """Roll diterima → satu BKL roll utuh; posting langsung (atau draf bila kontrol dua orang "2")."""
    from services import handheld_sync as sync
    from services.handheld_core import _http_galat, assert_operator
    await wajib_izin(ctx)
    await assert_operator(ctx, body.get("operator_session_id"), body.get("user_id"))
    ids = list(dict.fromkeys(str(x).strip() for x in body.get("roll_ids") or [] if str(x or "").strip()))
    if not ids:
        raise err(400, "TANPA_ROLL", "Belum ada roll yang bisa dikeluarkan — pindai tumpukan roll dulu.")
    if len(ids) > svc.MAKS_BARIS:
        raise err(400, "BARIS_TERLALU_BANYAK", f"Satu dokumen paling banyak {svc.MAKS_BARIS} roll — pecah jadi dua.")
    isi = {"entity_id": str(body.get("entity_id") or "").strip(), "warehouse_id": str(body.get("warehouse_id") or "").strip(),
           "tujuan": str(body.get("tujuan") or "").strip(), "note": str(body.get("note") or "").strip(),
           "recipient_name": str(body.get("recipient_name") or "").strip(), "roll_ids": ids}

    async def run() -> Dict[str, Any]:
        try:
            return await _keluarkan(ctx, isi, key)
        except HTTPException as exc:
            if _final(exc):
                return _sebagai_hasil(exc)
            raise
    out = await sync.once(ctx, SCOPE, key, isi, run,
                          meta={"entity_id": isi["entity_id"], "warehouse_id": isi["warehouse_id"], "roll_count": len(ids)})
    if out.get("status") in ("conflict", "rejected"):
        raise _http_galat(out.get("error") or {}, bool(out.get("replay")))
    return out


async def _keluarkan(ctx: HandheldCtx, isi: Dict[str, Any], key: str) -> Dict[str, Any]:
    from services import doc_posting_claim as dpc
    from services import dual_control, registration_freeze as rf
    from services.book_date import periksa_periode_dokumen_409
    eid, wid = isi["entity_id"], isi["warehouse_id"]
    wh = await _pagar(ctx, eid, wid)
    ref = f"{ctx.device['id']}:{key}"
    doc = await db[svc.COLL].find_one({"client_ref": ref, "status": {"$ne": "cancelled"}}, {"_id": 0})
    rolls, info = await _roll_dan_info(isi["roll_ids"])
    rows = [_baris(rolls[i], info.get(i, {})) for i in isi["roll_ids"] if i in rolls]
    if not doc:
        # Periksa ulang SEBELUM dokumen dibuat (roll bisa berubah sesudah pratinjau): ada yang ditolak → 409 tanpa
        # dokumen, menyebut roll & alasannya. Posting tetap memeriksa semuanya lagi (`manual_issue_service._rencana`).
        freezes = await rf.active_freezes([wid])
        nama = await _nama_gudang([r.get("warehouse_id") for r in rolls.values()])
        masalah = []
        for i in isi["roll_ids"]:
            r = rolls.get(i)
            if not r or r.get("owner_entity_id") not in ctx.entity_ids or r.get("warehouse_id") not in ctx.warehouse_ids:
                masalah.append({"roll_id": i, "roll_no": "", "code": "ROLL_TIDAK_ADA",
                                "reason": "Roll tidak ditemukan di PT dan gudang perangkat ini."})
                continue
            kode, alasan = await _nilai(ctx, r, eid, wid, freezes, nama)
            if kode:
                masalah.append({"roll_id": i, "roll_no": r.get("roll_no") or "", "code": kode, "reason": alasan})
        if masalah:
            daftar = "; ".join(f"{m['roll_no'] or m['roll_id']}: {m['reason']}" for m in masalah[:5])
            lagi = f" (+{len(masalah) - 5} roll lain)" if len(masalah) > 5 else ""
            raise HTTPException(status_code=409, detail={
                "code": "ROLL_BERUBAH", "rolls": masalah,
                "message": f"{len(masalah)} roll tidak bisa dikeluarkan lagi — periksa ulang daftar. {daftar}{lagi}"})
        await periksa_periode_dokumen_409(eid, dpc.tanggal_dokumen("", kata="barang keluar"), jenis=svc.JENIS)
        doc = await svc.create({"warehouse_id": wid, "date": "", "tujuan": isi["tujuan"], "note": isi["note"],
                                "recipient_name": isi["recipient_name"],
                                "lines": [{"roll_id": i, "qty": None} for i in isi["roll_ids"]]},   # roll UTUH saja
                               ctx.user, eid, asal={"channel": "c5", "client_ref": ref,
                                                    "device_code": ctx.device.get("code") or ""})
        await _jejak(ctx, "created", doc)
    nama_wh = wh.get("name") or wh.get("code") or wid
    if doc.get("status") == "posted":
        return _hasil(doc, rows, posted=True, nama_gudang=nama_wh)
    if doc.get("status") == "draft" and await dual_control.butuh_orang_kedua(svc.AKSI_KONTROL, eid):
        return _hasil(doc, rows, posted=False, nama_gudang=nama_wh)
    try:
        doc = await svc.post(doc["id"], ctx.user)
    except HTTPException as exc:
        if not _final(exc):
            raise   # sementara: draf dibiarkan — kirim ulang dengan kunci sama memakai draf ini
        cur = await svc.get(doc["id"])
        if cur.get("status") == "draft":
            sebab = _pesan(exc)
            batal = await svc.cancel(doc["id"], f"Dibatalkan otomatis: posting dari C5 ditolak — {sebab}"[:500], ctx.user)
            await _jejak(ctx, "cancelled", batal, {"reason": "posting dari C5 ditolak"})
            raise HTTPException(status_code=exc.status_code, detail={
                "code": (exc.detail or {}).get("code") if isinstance(exc.detail, dict) else f"HTTP_{exc.status_code}",
                "number": cur.get("number"), "cancelled": True,
                "message": f"{sebab.rstrip('.')}. Draf {cur.get('number')} dibatalkan otomatis — stok tidak berubah; "
                           "periksa lalu pindai ulang."}) from exc
        raise HTTPException(status_code=exc.status_code, detail={
            "code": (exc.detail or {}).get("code") if isinstance(exc.detail, dict) else f"HTTP_{exc.status_code}",
            "number": cur.get("number"), "cancelled": False,
            "message": f"{_pesan(exc).rstrip('.')}. Selesaikan {cur.get('number')} di ERP (Persediaan › Barang Keluar "
                       "Manual)."}) from exc
    await _jejak(ctx, "posted", doc, {"issued": [x["roll_id"] for x in doc.get("issued") or []]})
    return _hasil(doc, rows, posted=True, nama_gudang=nama_wh)
