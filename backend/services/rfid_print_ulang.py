"""G1-B (pemilik 23 Des) — CETAK ULANG label: satu roll atau beberapa roll terpilih, ke printer mana pun.

Aturannya satu untuk komputer, HP gudang, dan alat pindai genggam:

* Jenis label mengikuti printer tujuan: printer RFID → label berchip dengan tag baru; printer yang hanya mencetak label
  QR → label QR (tag RFID yang ada tidak disentuh).
* Roll tanpa tag RFID hidup tidak ditolak: mendapat tag baru, atau label QR.
* EPC yang pernah keluar di sebuah chip tidak pernah dicetak lagi. Roll yang labelnya sudah pernah keluar mendapat EPC
  baru, dan tag lamanya tetap berlaku sampai label baru terkonfirmasi tercetak.
* Printer mati bukan penolakan: label menunggu di antrean printer itu, bisa dipindah atau dibatalkan.
* Roll yang labelnya masih menunggu dilewati dengan alasan — klik dobel tidak pernah membuat dua label.
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import rfid_print_plan as plan
from services import rfid_print_service as rps
from services import rfid_printer_tujuan as tujuan_printer

#: Alasan cetak ulang di layar (urut seperti ditampilkan). Kunci = kunci alasan ganti tag, supaya riwayat tag satu bahasa.
ALASAN = [{"kode": "damaged", "label": "Label rusak"}, {"kode": "lost", "label": "Label hilang"},
          {"kode": "wrong_roll", "label": "Salah tempel"}, {"kode": "other", "label": "Lainnya"}]
_LABEL_ALASAN = {a["kode"]: a["label"] for a in ALASAN}
AKSI = {"tag_baru": "Label RFID dengan tag baru", "ganti": "Label RFID dengan tag baru, tag lama berlaku sampai label keluar",
        "tag_ada": "Label RFID untuk tag yang belum pernah dicetak", "qr": "Label QR"}


def _alasan(reason_code: str, note: str) -> Tuple[str, str]:
    if reason_code not in rps.RETAG_REASONS:
        raise HTTPException(status_code=400, detail="Pilih alasan cetak ulang: rusak, hilang, salah tempel, atau lainnya.")
    catatan = (note or "").strip()
    if reason_code == "other" and len(catatan) < 5:
        raise HTTPException(status_code=400, detail="Tulis alasannya (minimal 5 huruf) bila memilih Lainnya.")
    if len(catatan) < 5:
        catatan = f"{_LABEL_ALASAN.get(reason_code) or rps.RETAG_REASONS[reason_code]}" + (f" — {catatan}" if catatan else "")
    return reason_code, catatan[:500]


async def _jenis_dan_tujuan(printer_id: Optional[str], kind: Optional[str], warehouse_id: Optional[str],
                            user_id: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """→ (jenis label, printer tujuan | None). Printer dipilih: jenisnya mengikuti kemampuan printer itu. Tidak dipilih:
    printer gudang roll; gudang tanpa printer → printer yang terakhir dipakai pengguna, atau printer siap lain."""
    if kind and kind not in tujuan_printer.JENIS_LABEL:
        raise HTTPException(status_code=400, detail="Jenis label tidak dikenal")
    if printer_id:
        dev = await tujuan_printer.ambil_printer(printer_id, kind)
        bisa = tujuan_printer.jenis_bisa(plan.printer_row(dev)["capabilities"])
        if not bisa:
            raise HTTPException(status_code=400, detail=f"{dev.get('name') or 'Printer ini'} tidak mencetak label roll.")
        return kind or ("rfid_tag" if "rfid_tag" in bisa else bisa[0]), await tujuan_printer.tujuan_dari(dev)
    daftar = await tujuan_printer.daftar_printer(user_id, [warehouse_id] if warehouse_id else [])
    semua = [p for p in daftar["printers"] if p["bisa"] and (not kind or kind in p["bisa"])]
    sendiri = [p for p in semua if p["gudang_sendiri"]]
    if sendiri:
        return kind or ("rfid_tag" if any("rfid_tag" in p["bisa"] for p in sendiri) else "qr_label"), None
    if not semua:
        return kind or "rfid_tag", None
    # pilihan terakhir pengguna; kalau belum ada: yang siap dulu, printer RFID didahulukan dari printer label QR
    p = next((x for x in semua if x["id"] == daftar["dipilih"]), None) \
        or min(semua, key=lambda x: (not x["siap"], "rfid_tag" not in x["bisa"]))
    jenis = kind or ("rfid_tag" if "rfid_tag" in p["bisa"] else p["bisa"][0])
    return jenis, await tujuan_printer.tujuan_pilihan(p["id"], jenis)


async def _kelompok(roll_ids: List[str], scope_ids: List[str], allowed_warehouses: Optional[List[str]]
                    ) -> Tuple[List[str], List[List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """→ (urutan pilihan, roll lolos per badan usaha + gudang, baris dilewati)."""
    order = [x for x in dict.fromkeys(roll_ids or []) if x]
    if not order:
        raise HTTPException(status_code=400, detail="Centang minimal satu roll")
    if len(order) > rps.RETAG_MAX_ROLLS:
        raise HTTPException(status_code=400, detail=f"Paling banyak {rps.RETAG_MAX_ROLLS} roll sekali cetak ulang.")
    rolls, missing = await plan.rolls_in_order(order)
    ok, lewat = await rps.retag_checks(rolls, scope_ids, allowed_warehouses)
    lewat += [{"roll_id": x, "roll_no": "", "code": "tidak_ditemukan", "reason": "Roll tidak ditemukan", "http_status": 404}
              for x in missing]
    grup: Dict[Tuple[Any, Any], List[Dict[str, Any]]] = {}
    for r in ok:
        grup.setdefault((r.get("owner_entity_id"), r.get("warehouse_id")), []).append(r)
    return order, list(grup.values()), lewat


def _galat_semua(lewat: List[Dict[str, Any]]) -> HTTPException:
    if len(lewat) == 1:
        return HTTPException(status_code=lewat[0].get("http_status") or 409, detail=lewat[0]["reason"])
    head = "; ".join(f"{d.get('roll_no') or 'roll'}: {d['reason']}" for d in lewat[:3])
    more = f" (+{len(lewat) - 3} roll lain)" if len(lewat) > 3 else ""
    return HTTPException(status_code=rps._status_ditolak(lewat), detail=f"Tidak ada label yang bisa dicetak ulang — {head}{more}")


async def roll_dokumen(source: str, scope_ids: List[str], allowed_warehouses: Optional[List[str]] = None) -> Dict[str, Any]:
    """Roll satu dokumen (penerimaan, potong, opname, PO, lot, barang masuk manual) yang masih fisik di gudang — daftar
    untuk dicentang sebelum cetak ulang, dalam urutan dokumen."""
    from services import rfid_service
    from services.roll_correction_service import lot_tampil
    maks = rps.RETAG_MAX_ROLLS
    semua = await plan.document_rolls(source, scope_ids, plan.DOC_SCAN_CAP)
    rolls = [r for r in semua if r.get("status") in rfid_service.PHYSICAL_STATUSES and (r.get("length_remaining") or 0) > 0
             and (allowed_warehouses is None or r.get("warehouse_id") in allowed_warehouses)]
    tampil = rolls[:maks]
    prods, _pts = await rps.label_context(tampil) if tampil else ({}, {})
    ids = [r["rfid_tag_id"] for r in tampil if r.get("rfid_tag_id")]
    ekor = {t["id"]: (t.get("epc") or "")[-6:] async for t in db.rfid_tags.find(
        {"id": {"$in": ids}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}},
        {"_id": 0, "id": 1, "epc": 1})} if ids else {}
    rows = []
    for r in tampil:
        p = prods.get(r.get("product_id")) or {}
        rows.append({"id": r["id"], "roll_no": r.get("roll_no") or "", "product_name": p.get("name") or r.get("product_name") or "",
                     "sku": r.get("sku") or p.get("sku") or "", "lot": lot_tampil(r), "qty": r.get("length_remaining"),
                     "unit": r.get("unit") or "", "warehouse_id": r.get("warehouse_id"),
                     "epc_tail": ekor.get(r.get("rfid_tag_id") or "", "")})
    return {"source_label": await plan.source_label(source), "rolls": rows, "terpotong": len(rolls) > maks, "batas": maks}


async def pratinjau(roll_ids: List[str], scope_ids: List[str], *, printer_id: Optional[str] = None,
                    kind: Optional[str] = None, allowed_warehouses: Optional[List[str]] = None,
                    user_id: str = "") -> Dict[str, Any]:
    """Apa yang akan terjadi per roll, tanpa mengubah apa pun."""
    order, grup, lewat = await _kelompok(roll_ids, scope_ids, allowed_warehouses)
    rows: List[Dict[str, Any]] = [{"roll_id": d["roll_id"], "roll_no": d.get("roll_no") or "", "aksi": "lewati",
                                   "keterangan": d["reason"]} for d in lewat]
    jenis_semua, siap = [], None
    for rolls in grup:
        jenis, ke = await _jenis_dan_tujuan(printer_id, kind, rolls[0].get("warehouse_id"), user_id)
        jenis_semua.append(jenis)
        siap = siap or await plan.printer_readiness(rolls[0].get("warehouse_id"), jenis, (ke or {}).get("target_device_id"))
        antre_qr = await plan.open_qr_jobs([r["id"] for r in rolls]) if jenis == "qr_label" else {}
        putusan = {d["roll_id"]: d for d in await plan.classify(rolls)} if jenis == "rfid_tag" else {}
        for r in rolls:
            if jenis == "qr_label":
                aksi = "lewati" if r["id"] in antre_qr else "qr"
                ket = f"Label roll ini masih menunggu di antrean {antre_qr[r['id']]}" if r["id"] in antre_qr else AKSI["qr"]
            else:
                act = putusan[r["id"]]["action"]
                aksi = {"new_epc": "tag_baru", "write_epc": "tag_ada"}.get(act, "ganti")
                ket = AKSI[aksi]
            rows.append({"roll_id": r["id"], "roll_no": r.get("roll_no") or "", "aksi": aksi, "keterangan": ket})
    pos = {x: i for i, x in enumerate(order)}
    rows.sort(key=lambda x: pos.get(x["roll_id"], len(order)))
    jumlah = sum(1 for x in rows if x["aksi"] != "lewati")
    return {"rows": rows, "jumlah": jumlah, "dilewati": len(rows) - jumlah, "bisa_cetak": jumlah > 0,
            "jenis": sorted(set(jenis_semua)), "printer": siap}


async def cetak_ulang(roll_ids: List[str], scope_ids: List[str], actor: str, *, reason_code: str, note: str = "",
                      printer_id: Optional[str] = None, kind: Optional[str] = None, source: str = "reprint",
                      allowed_warehouses: Optional[List[str]] = None, user_id: str = "") -> Dict[str, Any]:
    """Cetak ulang label roll terpilih → `{jobs, jumlah, replaced, dilewati, printer_warning}`. Satu job per badan usaha
    dan gudang roll (isi label dan pagar lokasi mengikuti roll). Tidak ada satu pun yang bisa dicetak → galat beralasan."""
    reason_code, catatan = _alasan(reason_code, note)
    order, grup, lewat = await _kelompok(roll_ids, scope_ids, allowed_warehouses)
    jobs: List[Dict[str, Any]] = []
    replaced: List[Dict[str, Any]] = []
    for rolls in grup:
        ids = [r["id"] for r in rolls]
        jenis, ke = await _jenis_dan_tujuan(printer_id, kind, rolls[0].get("warehouse_id"), user_id)
        if jenis == "rfid_tag":
            res = await rps._ganti_tag_massal(ids, scope_ids, actor, reason_code, catatan, source=source, tujuan=ke,
                                              allowed_warehouses=allowed_warehouses, user_id=user_id, hanya_terbukti=True)
            replaced += res["replaced"]
            lewat += res["ditolak"]
            job = res["job"]
        else:
            try:
                job = await rps.create_qr_label_job(ids, scope_ids, actor, source=source, tujuan=ke, user_id=user_id,
                                                    extra={"reason_code": reason_code, "reason_note": catatan})
                lewat += [{**d, "http_status": 409} for d in job.get("skipped") or []]
            except HTTPException as exc:   # semua label kelompok ini masih menunggu di antrean
                if exc.status_code != 409:
                    raise
                lewat += [{"roll_id": r["id"], "roll_no": r.get("roll_no") or "", "code": "di_antrean",
                           "reason": rps._kalimat(exc), "http_status": 409} for r in rolls]
                job = None
        if job:
            jobs.append(job)
    if not jobs:
        raise _galat_semua(lewat)
    if printer_id:
        await tujuan_printer.ingat_printer(user_id, jobs[0]["kind"], printer_id)
    pos = {x: i for i, x in enumerate(order)}
    lewat.sort(key=lambda d: pos.get(d["roll_id"], len(order)))
    return {"jobs": jobs, "jumlah": sum(j["item_count"] for j in jobs), "replaced": replaced, "dilewati": lewat,
            "printer_warning": next((j["printer_warning"] for j in jobs if j.get("printer_warning")), "")}


async def boleh_batal(user: Dict[str, Any], job: Dict[str, Any]) -> bool:
    """Label yang belum mulai dicetak boleh dibatalkan pembuatnya sendiri; milik orang lain butuh izin persetujuan."""
    from dependencies import has_permission
    if job.get("created_by_user_id") and job["created_by_user_id"] == user["id"] and (
            await has_permission(user, "wms", "print") or await has_permission(user, "wms", "scan")):
        return True
    return await has_permission(user, "wms", "approve")
