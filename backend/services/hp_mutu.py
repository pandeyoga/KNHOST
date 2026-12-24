"""HP MUTU (G3-C) — data untuk aplikasi HP QC dan MD Quality di atas SPK inspeksi yang sudah ada.

  · `acuan` / `berkas_acuan`  foto contoh yang disetujui untuk dibandingkan dengan kainnya: lampiran putaran yang diputus;
                              bila putaran itu tidak berfoto, foto pesanannya. Dibuka lewat SPK-nya (pagar SPK).
  · `usulan_grade`            poin dan grade menurut server dari jumlah cacat; tidak menulis apa pun.
  · `tindakan_mutu`           tindakan tambahan di kartu roll: buka SPK yang memuat rollnya, atau periksa acak roll ini.
  · `ringkas`                 jumlah pekerjaan per menu, dengan cakupan yang sama dengan daftarnya.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from db import db
from dependencies import has_permission
from services import inspection_service as ins


def _gambar(files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [f for f in files or [] if str(f.get("content_type") or "").startswith("image/") and f.get("path")]


async def _foto_acuan(spk: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], str]:
    from services.rnd_flow_service import foto_warna
    sid = spk.get("baseline_sample_id")
    contoh = (await db.md_samples.find_one({"id": sid}, {"_id": 0, "id": 1, "number": 1, "decision": 1, "rounds": 1, "order_briefs": 1}) or {}) if sid else {}
    putus = contoh.get("decision") or {}
    putaran = next((r for r in contoh.get("rounds") or [] if r.get("id") == putus.get("round_id")), {})
    foto = _gambar(putaran.get("attachments"))
    return contoh, foto or _gambar(foto_warna(contoh)), "Contoh yang disetujui" if foto else "Foto pesanan"


async def acuan(spk: Dict[str, Any]) -> Dict[str, Any]:
    contoh, foto, asal = await _foto_acuan(spk)
    return {"nomor": spk.get("baseline_sample_number") or contoh.get("number") or "", "warna": spk.get("baseline_color") or "",
            "putaran": (contoh.get("decision") or {}).get("round_no"), "pemasok": (contoh.get("decision") or {}).get("supplier_name") or "",
            "foto": [{"id": f["id"], "filename": f.get("filename") or "", "content_type": f.get("content_type"), "asal": asal} for f in foto]}


async def berkas_acuan(spk: Dict[str, Any], file_id: str) -> Tuple[bytes, str]:
    from services import storage_service as storage
    _, foto, _asal = await _foto_acuan(spk)
    f = next((x for x in foto if x["id"] == file_id), None)
    if not f:
        raise FileNotFoundError("Foto contoh tidak ditemukan.")
    data, tipe = await storage.get_object(f["path"])
    return data, f.get("content_type") or tipe


async def usulan_grade(spk: Dict[str, Any], line: Dict[str, Any], jumlah: Dict[int, int]) -> Dict[str, Any]:
    """Aturan yang sama dengan penyimpanannya: PT pemilik roll (retur: PT returnya)."""
    from services import grade_service, qc_inspection_service as qc
    pt = spk.get("entity_id") or ""
    if line.get("roll_id") and spk.get("kind") != ins.KIND_RETURN_CUSTOMER:
        r = await db.inventory_rolls.find_one({"id": line["roll_id"]}, {"_id": 0, "owner_entity_id": 1}) or {}
        pt = r.get("owner_entity_id") or pt
    poin = qc.compute_points([{"point_value": p, "count": n} for p, n in jumlah.items()])
    grade = grade_service.normalize_or_raise(qc.grade_from_points(poin, await qc.grade_thresholds(pt)))
    return {"points": poin, "grade": grade, "auto": await qc.grade_auto(pt)}


async def tindakan_mutu(roll: Dict[str, Any], actor: Dict[str, Any], tindakan: List[Dict[str, Any]], tugas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kartu roll di aplikasi mutu: SPK terbuka yang memuat roll ini dulu, lalu tindakan biasa, lalu periksa acak."""
    from services.hp_gudang import _nomor_pemesan
    from services.roll_service import ORDER_HELD_STATUSES
    out: List[Dict[str, Any]] = []
    qc_terbuka = False
    async for s in db[ins.COLL].find({"lines.roll_id": roll["id"], "status": {"$in": list(ins.OPEN_STATUSES)}},
                                     {"_id": 0, "id": 1, "number": 1, "kind": 1, "md_only": 1, "lines.id": 1, "lines.roll_id": 1}).sort("created_at", -1).limit(5):
        qc_terbuka = qc_terbuka or not s.get("md_only")
        ln = next((x for x in s.get("lines") or [] if x.get("roll_id") == roll["id"]), {})
        out.append({"key": "spk", "label": f"Buka {s.get('number') or 'SPK'}", "boleh": True,
                    "ref": {"id": s["id"], "line_id": ln.get("id") or "", "nomor": s.get("number") or "", "nama": ins.KIND_LABEL.get(s.get("kind"), "")}})
    out += [t for t in tindakan if not (t["key"] == "periksa" and qc_terbuka)]
    if await has_permission(actor, "qc", "random_check"):
        dipesan = roll.get("status") in ORDER_HELD_STATUSES or float(roll.get("length_reserved") or 0) > 0
        bebas = roll.get("status") == "available" and not roll.get("earmarked_for") and not dipesan
        alasan = await _nomor_pemesan(roll, tugas) if dipesan else ("Roll sudah disisihkan untuk pelanggan." if roll.get("earmarked_for") else "Hanya roll yang tersedia yang bisa diperiksa acak.")
        out.append({"key": "cek_acak", "label": "Periksa acak, tahan dulu", "boleh": bool(bebas), **({} if bebas else {"alasan": alasan})})
    return out


async def ringkas(actor: Dict[str, Any], ctx: Any) -> Dict[str, int]:
    from entity_scope import cakupan_daftar, resolve_work_scope
    from services import line_scope, location_scope
    dasar = line_scope.narrow(await cakupan_daftar(ins.COLL, {}, ctx, None), actor, "")
    lokasi = await location_scope.inspection_clause((await location_scope.view_for(ctx)).get("ids"))
    if lokasi:
        dasar = {"$and": [dasar, lokasi]}
    terbuka = {"status": {"$in": list(ins.OPEN_STATUSES)}}

    async def n(q: Dict[str, Any]) -> int:
        return await db[ins.COLL].count_documents({"$and": [dasar, q]})
    out = {"saya": await n({"assigned_to": actor.get("id"), **terbuka}), "belum": await n({"status": ins.STATUS_DRAFT}),
           "ditahan": await n(ins.hold_waiting_query()), "retur": await n({"kind": ins.KIND_RETURN_CUSTOMER, **terbuka})}
    if await has_permission(actor, "qc", "view"):
        out["kedatangan"] = await db.wms_tasks.count_documents(
            await resolve_work_scope("wms_tasks", {"flow_type": "inbound", "status": "qc_pending"}, ctx, cross_pt=False))
    if await has_permission(actor, "task", "view"):
        from services.todo_service import STATUS_TERBUKA
        out["tugas"] = await db.todo_tasks.count_documents({"assignee_id": actor.get("id"), "status": STATUS_TERBUKA})
    return out
