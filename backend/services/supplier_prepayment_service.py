"""G5-B (E7 + VB-4 + O9-3) — UANG MUKA PEMASOK (UMP-): satu dokumen uang muka ke pihak pemasok tanpa PO/tagihan.

Rancangan: `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` Bagian 3 (E7), `docs/superpowers/specs/
2026-11-29-vendor-biaya-design.md` §5.6 (VB-4), telusur `15_wip_makloon_rantai.md` N9-07 (mitra makloon). Rencana:
`docs/superpowers/plans/2026-11-29-g5-b-uang-muka.md`.

* **Pihak** `pemasok` (`suppliers`) atau `makloon` (`makloons`). **Jenis hutang** (`ledger`, = potret `ap_ledger` tagihan)
  dipotret saat dibuat: pemasok non-produk → `biaya` (akun `hutang.uang_muka_vendor_biaya`, bawaan 1-1420), pemasok
  produk & mitra makloon → `usaha` (`akun_uang_muka_pemasok`: 1-1400 sampai PT pindah saldo, sesudahnya 1-1410). Akun
  jurnal selalu dari `gl_service.akun_uang_muka_vendor(PT, ledger)` saat jurnal terbit; kode akun yang dipakai dipotret
  di dokumen sesudah dibayar (`akun_kode`). Ubah jenis vendor tidak memindah UMP lama.
* **Jenis** `uang_muka` (dipotong otomatis saat bayar tagihan berikutnya pihak itu di PT yang sama) | `jaminan` (hanya
  pemasok non-produk; tidak pernah dipotong otomatis; selesai dengan kembali atau hangus).
* **Alur**: draf → **Ajukan** (potret kontrol dua orang) → **Setujui** / **Tolak** (bisa diubah & diajukan lagi) →
  **Bayar** (kas keluar + jurnal Dr uang muka / Cr kas) → terbuka sampai sisa 0 ("habis"). **Batalkan** sebelum dibayar.
  Kontrol `kontrol.uang_muka_pemasok_langsung` (kelompok B, bawaan dua orang; M7 a: TIDAK di daftar selalu-dua-orang,
  jadi izin putus sendiri dan satu-satunya pemegang izin O0-1 berlaku). Aturan Persetujuan `supplier_prepayment` (jenis
  hutang usaha) / `supplier_prepayment.biaya` (biaya).
* **Izin per jenis hutang** (M25 a): usaha → `supplier_prepayment.<aksi>`; biaya → `expense_bill.<aksi>`.
* **PT** = PT aktif sesi (N1); pemasok non-produk hanya di PT yang menyalakan `tagihan_biaya.aktif` (akun 1-1420 hidup
  bersama Hutang Biaya).
* **Versi** (`version`): setiap tulisan isi/status menaikkan versi; tulisan perpindahan status bersyarat versi bacaan.
  Dokumen yang sedang diklaim (`saga_lock`, mis. sedang dibayar) menolak ubah, lampiran, dan batal.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah, safe_doc, timeline_entry
from db import db

COLL = "supplier_prepayments"
PREFIX = "UMP-"
AKSI_KONTROL = "uang_muka_pemasok_langsung"
USAHA, BIAYA = "usaha", "biaya"
JENIS_SETUJU = {USAHA: "supplier_prepayment", BIAYA: "supplier_prepayment.biaya"}
JENIS_DOK = ("uang_muka", "jaminan")
LABEL_JENIS = {"uang_muka": "Uang muka", "jaminan": "Jaminan"}
PIHAK = ("pemasok", "makloon")
UBAH_DIBOLEHKAN = ("draft", "rejected")
STATUS_LABEL = {"draft": "Draf", "submitted": "Diajukan", "approved": "Disetujui", "paid": "Dibayar",
                "rejected": "Ditolak", "cancelled": "Dibatalkan"}
#: Izin per jenis hutang (M25 a): sumber daya pemegang aksi UMP jenis hutang itu.
MODUL = {USAHA: "supplier_prepayment", BIAYA: "expense_bill"}
NAMA_MODUL = {USAHA: "Hutang Supplier & Kontrabon", BIAYA: "Pemasok Non-produk & Tagihan Biaya"}
_KATA = {"view": "melihat", "create": "membuat atau mengubah", "approve": "menyetujui", "reject": "menolak",
         "pay": "membayar atau menerima pengembalian"}
LOCK = "saga_lock"
EPS = 0.005


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def _sen(v: Any) -> int:
    return int(round(float(v or 0) * 100))


def ledger(doc: Optional[Dict[str, Any]]) -> str:
    return BIAYA if (doc or {}).get("ledger") == BIAYA else USAHA


def izin(ledger_: str, aksi: str) -> Tuple[str, str]:
    """Pasangan izin aksi UMP untuk jenis hutang `ledger_`."""
    return (MODUL[BIAYA if ledger_ == BIAYA else USAHA], aksi)


def izin_semua(aksi: str) -> List[Tuple[str, str]]:
    """Pasangan izin aksi untuk KEDUA jenis hutang (pintu router: salah satu cukup, Z1)."""
    return [(MODUL[USAHA], aksi), (MODUL[BIAYA], aksi)]


async def periksa_izin(actor: Optional[Dict[str, Any]], doc: Dict[str, Any], aksi: str) -> None:
    """Izin aksi untuk jenis hutang dokumen; tidak dipegang → 403 berkalimat (Z6), tanpa kode izin."""
    from dependencies import denied, has_permission
    lg = ledger(doc)
    if not await has_permission(actor or {}, *izin(lg, aksi)):
        jenis = "pemasok non-produk" if lg == BIAYA else "pemasok produk atau mitra makloon"
        raise denied([izin(lg, aksi)], detail=(
            f"Anda belum punya akses untuk {_KATA.get(aksi, aksi)} uang muka ke {jenis}. Minta Admin menambahkan "
            f"akses '{NAMA_MODUL[lg]}'."))


async def ledger_terlihat(actor: Optional[Dict[str, Any]]) -> Tuple[str, ...]:
    """Jenis hutang yang UMP-nya boleh dilihat pelaku (`<modul jenis>.view`)."""
    from dependencies import has_permission
    out = []
    for lg in (USAHA, BIAYA):
        if await has_permission(actor or {}, *izin(lg, "view")):
            out.append(lg)
    return tuple(out)


def entitas_tulis(ctx) -> str:
    """PT dokumen = PT aktif sesi; mode "Semua PT" ditolak (N1; uang wajib satu pemilik)."""
    from services.cash_entity_service import assert_owned
    return assert_owned(getattr(ctx, "active_entity_id", "") or "", what="Uang muka pemasok")


async def pihak(jenis_pihak: str, pihak_id: str) -> Dict[str, Any]:
    """PERIKSA pihak → `{jenis, id, nama, vendor_kind, ledger}`. Pemasok entitas grup, nonaktif, atau tak ada ditolak."""
    from services import vendor_kind as vk
    jenis_pihak = jenis_pihak if jenis_pihak in PIHAK else "pemasok"
    if jenis_pihak == "makloon":
        mk = await db.makloons.find_one({"id": pihak_id or "__none__"}, {"_id": 0})
        if not mk:
            raise HTTPException(status_code=400, detail="Pilih mitra makloon yang terdaftar.")
        if str(mk.get("status") or "active") in ("inactive", "nonaktif"):
            raise HTTPException(status_code=400, detail=f"Mitra makloon “{mk.get('name', '')}” sudah dinonaktifkan.")
        return {"jenis": "makloon", "id": mk["id"], "nama": mk.get("name", ""), "vendor_kind": "makloon",
                "ledger": USAHA}
    sup = await db.suppliers.find_one({"id": pihak_id or "__none__"}, {"_id": 0})
    if not sup:
        raise HTTPException(status_code=400, detail="Pilih pemasok yang terdaftar.")
    if sup.get("status") == "inactive":
        raise HTTPException(status_code=400, detail=f"Pemasok “{sup.get('name', '')}” sudah dinonaktifkan.")
    if sup.get("partner_kind") == "entity" or sup.get("group_entity_id"):
        raise HTTPException(status_code=409, detail=(f"“{sup.get('name', '')}” adalah PT dalam grup — uang muka antar-PT "
                                                     "dicatat lewat dokumen antar-PT, bukan uang muka pemasok."))
    kind = vk.jenis(sup)
    return {"jenis": "pemasok", "id": sup["id"], "nama": sup.get("name", ""), "vendor_kind": kind,
            "ledger": BIAYA if kind == vk.NON_PRODUK else USAHA}


async def _periksa_pt_biaya(entity_id: str) -> None:
    from services import expense_bill_service as ebs
    if not await ebs.aktif(entity_id):
        raise HTTPException(status_code=409, detail=(
            "Uang muka ke pemasok non-produk dibukukan bersama tagihan biaya (akun Uang Muka & Jaminan Vendor Biaya), "
            "yang belum dipakai di PT ini. " + ebs.PESAN_MATI.split(". ", 1)[-1]))


async def _rekening(entity_id: str, account_id: str) -> str:
    if not account_id:
        return ""
    acc = await db.bank_accounts.find_one({"id": account_id}, {"_id": 0, "entity_id": 1, "is_active": 1, "name": 1})
    if not acc or (acc.get("entity_id") or "") != entity_id or acc.get("is_active") is False:
        raise HTTPException(status_code=400, detail="Rencana rekening harus rekening aktif PT ini.")
    return account_id


def _tanggal(nilai: str, label: str) -> str:
    from services.book_date import tanggal_buku
    if not (nilai or "").strip():
        return ""
    try:
        return tanggal_buku(nilai)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{label} tidak dikenali (YYYY-MM-DD).") from exc


async def _isi(data: Dict[str, Any], entity_id: str, p: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA + isi dokumen dari permintaan (tanpa tulisan)."""
    jenis = str(data.get("jenis") or "uang_muka")
    if jenis not in JENIS_DOK:
        raise HTTPException(status_code=400, detail="Jenis uang muka harus Uang muka atau Jaminan.")
    if jenis == "jaminan" and p["ledger"] != BIAYA:
        raise HTTPException(status_code=400, detail=("Jaminan hanya untuk pemasok non-produk (sewa, jasa). Ke pemasok "
                                                     "produk atau mitra makloon, catat sebagai uang muka."))
    nominal = _r(data.get("amount"))
    if _sen(nominal) <= 0:
        raise HTTPException(status_code=400, detail="Nominal uang muka harus lebih dari 0.")
    alasan = str(data.get("alasan") or "").strip()
    if len(alasan) < 5:
        raise HTTPException(status_code=400, detail="Alasan uang muka wajib diisi (min. 5 karakter).")
    return {"jenis": jenis, "amount": nominal, "alasan": alasan,
            "rencana_tanggal": _tanggal(str(data.get("rencana_tanggal") or ""), "Rencana tanggal bayar"),
            "rencana_rekening_id": await _rekening(entity_id, str(data.get("rencana_rekening_id") or "").strip()),
            "notes": str(data.get("notes") or "").strip()}


async def buat(data: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Draf UMP di PT `entity_id`. Izin per jenis hutang pihak (`create`)."""
    from core_utils import next_doc_number
    from dependencies import audit
    p = await pihak(str(data.get("pihak_jenis") or "pemasok"), str(data.get("pihak_id") or ""))
    await periksa_izin(actor, {"ledger": p["ledger"]}, "create")
    if p["ledger"] == BIAYA:
        await _periksa_pt_biaya(entity_id)
    isi = await _isi(data, entity_id, p)
    now = now_iso()
    doc = {"id": new_id("ump"), "number": await next_doc_number(COLL, "number", PREFIX, entity_id=entity_id),
           "entity_id": entity_id, "pihak_jenis": p["jenis"], "pihak_id": p["id"], "pihak_nama": p["nama"],
           "vendor_kind": p["vendor_kind"], "ledger": p["ledger"],
           **isi, "status": "draft", "attachments": [], "version": 1,
           "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""), "editors": [actor.get("id", "")],
           "timeline": [timeline_entry("created", "Uang muka pemasok dibuat (draf)", actor.get("name", ""),
                                       f"{p['nama']} · {rupiah(isi['amount'])} · {LABEL_JENIS[isi['jenis']]}")],
           "created_at": now, "updated_at": now}
    await db[COLL].insert_one(dict(doc))
    await audit(actor.get("name", ""), "supplier_prepayment_created", "supplier_prepayment", doc["id"],
                {"number": doc["number"], "amount": doc["amount"], "pihak_id": doc["pihak_id"], "jenis": doc["jenis"]})
    return safe_doc(doc)


async def ambil(ump_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": ump_id or "__none__"}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Uang muka pemasok tidak ditemukan.")
    return safe_doc(doc)


def _harus_draf(doc: Dict[str, Any]) -> None:
    if doc.get("status") not in UBAH_DIBOLEHKAN:
        raise HTTPException(status_code=409, detail=(f"Uang muka {doc.get('number', '')} berstatus "
                                                     f"{STATUS_LABEL.get(doc.get('status'), doc.get('status'))} — hanya "
                                                     "draf atau yang ditolak yang bisa diubah."))


def _syarat_ubah(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Tulisan bersyarat: status masih bisa diubah, versi sama dengan yang dibaca, tidak sedang diklaim."""
    return {"id": doc["id"], "status": {"$in": list(UBAH_DIBOLEHKAN)}, "version": doc.get("version", 1),
            LOCK: {"$exists": False}}


async def ubah(doc: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ubah draf/ditolak (nominal, jenis, alasan, rencana, catatan). Pihak & jenis hutang tetap (buat dokumen baru bila
    pihaknya salah). Pengubah dicatat (`editors`) — pembanding orang kedua."""
    from dependencies import audit
    from pymongo import ReturnDocument
    await periksa_izin(actor, doc, "create")
    _harus_draf(doc)
    p = {"ledger": ledger(doc)}
    isi = await _isi({**data, "jenis": data.get("jenis") or doc.get("jenis")}, doc["entity_id"], p)
    baru = await db[COLL].find_one_and_update(
        _syarat_ubah(doc),
        {"$set": {**isi, "updated_at": now_iso()}, "$inc": {"version": 1},
         "$addToSet": {"editors": actor.get("id", "")},
         "$push": {"timeline": timeline_entry("edited", "Draf uang muka diubah", actor.get("name", ""),
                                              f"{rupiah(doc.get('amount'))} → {rupiah(isi['amount'])}")}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail=("Uang muka ini baru saja berubah (diajukan, diubah, atau sedang "
                                                     "diproses orang lain). Muat ulang lalu ulangi."))
    await audit(actor.get("name", ""), "supplier_prepayment_updated", "supplier_prepayment", doc["id"],
                {k: isi[k] for k in ("amount", "jenis")}, before={k: doc.get(k) for k in ("amount", "jenis")})
    return safe_doc(baru)


# ─── Lampiran (penawaran / pro-forma; unggah & hapus hanya saat draf/ditolak dan tidak sedang diklaim) ─────────────────
def lampiran_aktif(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [a for a in doc.get("attachments") or [] if not a.get("is_deleted")]


async def tambah_lampiran(doc: Dict[str, Any], filename: str, content_type: str, data: bytes,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import storage_service as storage
    await periksa_izin(actor, doc, "create")
    _harus_draf(doc)
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    att_id = new_id("att")
    path = f"supplier_prepayments/{doc['id']}/{att_id}.{storage.ext_of(filename)}"
    await storage.put_object(path, data, ct)
    att = {"id": att_id, "filename": filename or "lampiran", "content_type": ct, "size": len(data), "path": path,
           "uploaded_by": actor.get("name", ""), "uploaded_by_id": actor.get("id", ""), "uploaded_at": now_iso()}
    res = await db[COLL].update_one(_syarat_ubah(doc), {"$push": {"attachments": att}, "$inc": {"version": 1},
                                                        "$set": {"updated_at": now_iso()},
                                                        "$addToSet": {"editors": actor.get("id", "")}})
    if not res.modified_count:
        try:
            await storage.delete_object(path)
        except Exception:  # noqa: BLE001
            pass
        raise HTTPException(status_code=409, detail="Uang muka baru saja berubah — lampiran tidak disimpan. Muat ulang.")
    await audit(actor.get("name", ""), "supplier_prepayment_attachment_added", "supplier_prepayment", doc["id"],
                {"attachment_id": att_id, "filename": att["filename"]})
    return att


async def ambil_lampiran(doc: Dict[str, Any], att_id: str):
    from services import storage_service as storage
    att = next((a for a in lampiran_aktif(doc) if a.get("id") == att_id), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus_lampiran(doc: Dict[str, Any], att_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import storage_service as storage
    await periksa_izin(actor, doc, "create")
    _harus_draf(doc)
    att = next((a for a in lampiran_aktif(doc) if a.get("id") == att_id), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    res = await db[COLL].update_one(_syarat_ubah(doc), {"$pull": {"attachments": {"id": att_id}},
                                                        "$inc": {"version": 1}, "$set": {"updated_at": now_iso()},
                                                        "$addToSet": {"editors": actor.get("id", "")}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Uang muka baru saja berubah — lampiran tidak dihapus. Muat ulang.")
    try:
        await storage.delete_object(att["path"])
    except Exception:  # noqa: BLE001 — berkas yatim tidak menggagalkan penghapusan dari dokumen
        pass
    await audit(actor.get("name", ""), "supplier_prepayment_attachment_deleted", "supplier_prepayment", doc["id"],
                {"attachment_id": att_id})
    return {"deleted": att_id}


# ─── Ajukan · Setujui · Tolak · Batalkan ──────────────────────────────────────────────────────────────────────────────
def pengaju(doc: Dict[str, Any]) -> List[str]:
    """Pembanding orang kedua: pembuat, setiap pengubah draf (termasuk lampiran), dan pengaju (id akun)."""
    out: List[str] = []
    for x in [doc.get("created_by_id"), *(doc.get("editors") or []), doc.get("submitted_by_id")]:
        if x and x not in out:
            out.append(str(x))
    return out


async def ajukan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Draf/ditolak → DIAJUKAN (menunggu Setujui) dengan POTRET keputusan dua orang (G2-D). Satu tulisan bersyarat status
    + versi bacaan + tanpa klaim.

    G5-B putaran 1 (butir 3; ruling pemimpin) — Ajukan TIDAK PERNAH menyetujui (fitur "langsung disetujui saat diajukan"
    dibuang: tidak diminta rencana, dan melangkahi izin `approve` + Aturan Persetujuan). Potret yang tidak butuh orang
    kedua (jumlah orang 1, nominal ≤ batas) berarti pemegang izin `approve` jenis hutang ini BOLEH menyetujui ajuannya
    sendiri lewat pintu Setujui (Aturan Persetujuan tetap dinilai); tanpa izin approve → 403."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from services import dual_control as dc
    await periksa_izin(actor, doc, "create")
    _harus_draf(doc)
    ent = doc.get("entity_id") or ""
    if ledger(doc) == BIAYA:
        await _periksa_pt_biaya(ent)
    await pihak(doc.get("pihak_jenis") or "pemasok", doc.get("pihak_id") or "")   # pihak masih aktif
    nominal = _r(doc.get("amount"))
    potret = await dc.potret_keputusan(AKSI_KONTROL, ent, nominal)
    now = now_iso()
    sets: Dict[str, Any] = {"kontrol_potret": potret, "submitted_by": actor.get("name", ""),
                            "submitted_by_id": actor.get("id", ""), "submitted_at": now, "rejection_reason": "",
                            "status": "submitted", "updated_at": now}
    tl = timeline_entry("submitted_for_approval", "Menunggu persetujuan", actor.get("name", ""),
                        "disetujui orang selain pembuat, pengubah, dan pengajunya" if potret["dua_orang"]
                        else "disetujui pemegang izin setuju (boleh pengajunya sendiri)")
    baru = await db[COLL].find_one_and_update(_syarat_ubah(doc), {"$set": sets, "$inc": {"version": 1},
                                                                  "$push": {"timeline": tl}},
                                              projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail=("Uang muka berubah sejak diperiksa (diubah atau diajukan orang lain) — "
                                                     "tidak ada yang diajukan. Muat ulang lalu ajukan lagi."))
    await audit(actor.get("name", ""), "supplier_prepayment_submitted", "supplier_prepayment", doc["id"],
                {"number": doc.get("number"), "to": sets["status"], "amount": nominal})
    return safe_doc(baru)


async def setujui(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Diajukan → disetujui. Izin `<modul jenis>.approve` + Aturan Persetujuan jenis hutang; pembuat, pengubah, dan
    pengaju ditolak bila potret butuh orang kedua (kecuali izin putus sendiri / satu-satunya pemegang izin, tercatat)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from services import approval_policy_service as aps
    from services import dual_control as dc
    await periksa_izin(actor, doc, "approve")
    ent = doc.get("entity_id") or ""
    nominal = _r(doc.get("amount"))
    await aps.assert_can_decide(JENIS_SETUJU[ledger(doc)], ent, nominal, actor)
    if doc.get("status") != "submitted":
        raise HTTPException(status_code=409, detail=(f"Uang muka {doc.get('number', '')} tidak menunggu persetujuan "
                                                     f"({STATUS_LABEL.get(doc.get('status'), doc.get('status'))})."))
    await dc.tolak_bila_pelaku_sama("uang_muka_pemasok_langsung", doc, actor, ent, nominal=nominal, pengaju=pengaju(doc),
                                    dua_orang=dc.dua_orang_dari(doc.get("kontrol_potret")))
    baru = await db[COLL].find_one_and_update(
        {"id": doc["id"], "status": "submitted", "version": doc.get("version", 1), LOCK: {"$exists": False}},
        {"$set": {"status": "approved", "approved_by": actor.get("name", ""), "approved_by_id": actor.get("id", ""),
                  "approved_at": now_iso(), "updated_at": now_iso()}, "$inc": {"version": 1},
         "$push": {"timeline": timeline_entry("approved", "Disetujui", actor.get("name", ""), rupiah(nominal))}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Uang muka baru saja berubah (diputus orang lain). Muat ulang.")
    await audit(actor.get("name", ""), "supplier_prepayment_approved", "supplier_prepayment", doc["id"],
                {"number": doc.get("number"), "amount": nominal})
    return safe_doc(baru)


async def tolak(doc: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Diajukan → ditolak beralasan (bisa diubah lalu diajukan lagi)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from services import approval_policy_service as aps
    await periksa_izin(actor, doc, "reject")
    await aps.assert_can_decide(JENIS_SETUJU[ledger(doc)], doc.get("entity_id"), _r(doc.get("amount")), actor,
                                action="reject")
    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise HTTPException(status_code=400, detail="Alasan penolakan wajib diisi (min. 5 karakter).")
    baru = await db[COLL].find_one_and_update(
        {"id": doc["id"], "status": "submitted", LOCK: {"$exists": False}},
        {"$set": {"status": "rejected", "rejection_reason": alasan, "rejected_by": actor.get("name", ""),
                  "rejected_by_id": actor.get("id", ""), "rejected_at": now_iso(), "updated_at": now_iso()},
         "$unset": {"kontrol_potret": ""}, "$inc": {"version": 1},
         "$push": {"timeline": timeline_entry("rejected", "Ditolak", actor.get("name", ""), alasan)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Uang muka tidak menunggu persetujuan (sudah diproses). Muat ulang.")
    await audit(actor.get("name", ""), "supplier_prepayment_rejected", "supplier_prepayment", doc["id"],
                {"number": doc.get("number")}, reason=alasan)
    return safe_doc(baru)


async def batalkan(doc: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batal SEBELUM dibayar (draf, diajukan, disetujui, ditolak); alasan wajib. Sesudah dibayar tidak ada pembatalan:
    uang dikembalikan pemasok lewat "Kembalikan". Dokumen yang sedang diklaim (dibayar) → 409."""
    from dependencies import audit
    from pymongo import ReturnDocument
    await periksa_izin(actor, doc, "create")
    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise HTTPException(status_code=400, detail="Alasan pembatalan wajib diisi (min. 5 karakter).")
    st = doc.get("status")
    if st == "paid":
        raise HTTPException(status_code=409, detail=("Uang muka yang sudah dibayar tidak bisa dibatalkan. Bila pemasok "
                                                     "mengembalikan uangnya, catat lewat “Kembalikan”."))
    if st not in ("draft", "submitted", "approved", "rejected"):
        raise HTTPException(status_code=409, detail=f"Uang muka berstatus {STATUS_LABEL.get(st, st)} tidak bisa dibatalkan.")
    baru = await db[COLL].find_one_and_update(
        {"id": doc["id"], "status": st, "version": doc.get("version", 1), LOCK: {"$exists": False}},
        {"$set": {"status": "cancelled", "cancel_reason": alasan, "cancelled_by": actor.get("name", ""),
                  "cancelled_at": now_iso(), "updated_at": now_iso()}, "$inc": {"version": 1},
         "$push": {"timeline": timeline_entry("cancelled", "Dibatalkan", actor.get("name", ""), alasan)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail=("Uang muka baru saja berubah (sedang dibayar atau diputus orang "
                                                     "lain). Muat ulang."))
    await audit(actor.get("name", ""), "supplier_prepayment_cancelled", "supplier_prepayment", doc["id"],
                {"number": doc.get("number"), "from": st}, reason=alasan)
    return safe_doc(baru)


# ─── Bayar (kontrak posting `02` §1) ──────────────────────────────────────────────────────────────────────────────────
def _kas_niat(doc: Dict[str, Any], rek: Dict[str, Any], txn_date: str) -> Dict[str, Any]:
    """Bentuk kas keluar pembayaran UMP untuk PERIKSA jurnal (`gl_service.preflight_cash`) — sama dengan yang dibuat
    `cash_ledger.create_cash` (rujukan `supplier_prepayment`, id dokumen)."""
    return {"direction": "out", "amount": _r(doc.get("amount")), "ref_type": "supplier_prepayment",
            "ref_id": doc["id"], "entity_id": doc["entity_id"], "account_id": rek["account_id"],
            "cash_type": rek["cash_type"], "txn_date": txn_date or now_iso(), "category": "uang muka pemasok"}


async def periksa_bayar(doc: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan apa pun: izin bayar jenis hutang, status disetujui, rekening aktif milik PT dokumen, cara
    bayar, periode TANGGAL BAYAR, dan baris jurnal Dr akun uang muka (pembantu per jenis hutang) / Cr kas lolos
    `preflight_cash` (akun aktif, pemetaan). → `{rek, txn_date, method}`."""
    from services import cash_ledger
    from services import gl_service as gl
    from services import payment_method_service as pms
    await periksa_izin(actor, doc, "pay")
    if doc.get("status") != "approved":
        raise HTTPException(status_code=409, detail=(f"Uang muka {doc.get('number', '')} berstatus "
                                                     f"{STATUS_LABEL.get(doc.get('status'), doc.get('status'))} — hanya "
                                                     "yang sudah disetujui yang bisa dibayar."))
    ent = doc.get("entity_id") or ""
    rek = await cash_ledger.periksa_rekening(ent, str(data.get("account_id") or "").strip(), "")
    txn_date = _tanggal(str(data.get("txn_date") or ""), "Tanggal bayar")
    try:
        method = (await pms.wajib(ent, str(data.get("method") or "transfer"), arah="keluar"))["code"]
    except pms.CaraBayarError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        await gl.preflight_cash(_kas_niat(doc, rek, txn_date))
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=f"{exc} Tidak ada yang berubah.") from exc
    except gl.JournalValidationError as exc:
        raise HTTPException(status_code=409, detail=(f"Uang muka belum bisa dibayar: {exc}. Tidak ada yang "
                                                     "berubah.")) from exc
    return {"rek": rek, "txn_date": txn_date, "method": method}


async def bayar(doc: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Bayar UMP yang disetujui: PERIKSA → KLAIM dokumen (saga, syarat status + versi bacaan) → EFEK kas keluar lewat
    pembuat kas satu pintu (id tetap dari rujukan `supplier_prepayment`/id UMP; jurnal Dr akun uang muka / Cr kas lewat
    pintu tahan-gagal `post_cash_durable`) → SELESAI status dibayar + potret akun & kas, kunci dilepas.

    Kirim ulang sesudah dibayar → dokumen yang sama (`replayed`). Jurnal kas gagal → kas tetap tercatat (uang sudah
    keluar) bertanda gagal di Posting Gagal; UMP dibayar ber-`gl_status: failed` dan TIDAK dihitung buku pembantu sampai
    jurnalnya terbit (penahan pindah saldo). Kas ditolak (`CashRejected`) → kunci dilepas, tidak ada tulisan."""
    from services import atomic_claim as saga
    if doc.get("status") == "paid" and (doc.get("pembayaran") or {}).get("cash_txn_id"):
        await periksa_izin(actor, doc, "pay")
        return {**safe_doc(doc), "replayed": True}
    cek = await periksa_bayar(doc, data, actor)
    rek, txn_date = cek["rek"], cek["txn_date"]
    from services import uang_keluar   # PP-14 — aturan orang kedua bayar hutang, sama dengan bayar tagihan
    await uang_keluar.periksa(
        "bayar_hutang", doc, actor, entity_id=doc["entity_id"], nominal=_r(doc.get("amount")), pengaju=[doc.get("approved_by_id") or doc.get("approved_by")],
        sebab="Anda yang menyetujui uang mukanya", izin=(("expense_bill" if ledger(doc) == "biaya" else "supplier_prepayment", "pay"),),
        pihak=doc.get("pihak_id") or "", kunci=doc["id"],
        rujukan=[(COLL, {"id": doc["id"], "status": "paid"}), (COLL, {"id": doc["id"], "saga_lock.action": "supplier_prepayment_pay"})],
        batal=[(COLL, {"id": doc["id"], "status": {"$nin": ["approved", "paid"]}})])
    # G7-T (KB-08) — kuncinya menyimpan niat bayar: yang mati di tengah diteruskan, bukan terkunci selamanya.
    klaim = await saga.claim(COLL, doc["id"], "supplier_prepayment_pay",
                             precondition={"status": "approved", "version": doc.get("version", 1)}, actor=actor.get("name", ""),
                             niat={"rek": {k: rek[k] for k in ("account_id", "cash_type", "account_code")}, "txn_date": txn_date,
                                   "method": cek["method"], "notes": str(data.get("notes") or "").strip(), "pelaku": _pelaku(actor)})
    return await _jalankan_bayar(klaim)


def _pelaku(actor: Dict[str, Any]) -> Dict[str, Any]:
    return {k: actor.get(k) for k in ("id", "name", "role")}


async def _keterangan_pemasok(doc: Dict[str, Any], delta: float, tanda: str) -> None:
    """`suppliers.advance_balance` (keterangan lama, semua PT) ikut naik/turun seperti kelebihan bayar `ap_advance` — dibaca
    penjaga lama pengembalian dana lewat kasus; buku pembantu per PT tetap sumber angka. Satu `tanda` = sekali (G7-T)."""
    if doc.get("pihak_jenis") == "pemasok" and ledger(doc) == USAHA:
        await db.suppliers.update_one({"id": doc["pihak_id"], "advance_langkah": {"$ne": tanda}}, {
            "$inc": {"advance_balance": delta}, "$set": {"updated_at": now_iso()},
            "$push": {"advance_langkah": {"$each": [tanda], "$slice": -200}}})


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (KB-08) — teruskan bayar / pengembalian / jaminan hangus yang prosesnya mati."""
    from services import atomic_claim as saga
    from services import niat as _niat
    aksi = doc[saga.LOCK]["action"]
    lk = await _niat.ambil_kunci(COLL, doc, aksi)
    return await {"supplier_prepayment_pay": _jalankan_bayar, "supplier_prepayment_return": _jalankan_kembali,
                  "supplier_prepayment_forfeit": _jalankan_hangus}[aksi](lk)


async def _jalankan_bayar(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Semua tulisan sesudah klaim bayar; aman diulang (kas ber-id tetap)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    from services import atomic_claim as saga
    from services import cash_ledger
    from services import gl_service as gl
    n, token = doc[saga.LOCK]["niat"], doc[saga.LOCK]["token"]
    rek, txn_date, actor = n["rek"], n["txn_date"], n["pelaku"]
    gagal_jurnal = ""
    try:
        txn = await cash_ledger.create_cash(
            entity_id=doc["entity_id"], direction="out", amount=_r(doc.get("amount")), ref_type="supplier_prepayment",
            ref_id=doc["id"], account_id=rek["account_id"], cash_type=rek["cash_type"], txn_date=txn_date,
            category="uang muka pemasok",
            description=(f"{LABEL_JENIS.get(doc.get('jenis'), 'Uang muka')} {doc.get('number', '')} — "
                         f"{doc.get('pihak_nama', '')}").strip(),
            actor=actor.get("name", ""),
            extra={"counterparty_name": doc.get("pihak_nama", ""), "ref_number": doc.get("number", "")})
    except cash_ledger.CashPostingError as exc:   # kas tersimpan, jurnal gagal (Posting Gagal) — uang sudah keluar
        txn, gagal_jurnal = exc.txn, exc.error
    except BaseException:
        await saga.release(COLL, doc["id"], token)
        raise
    akun = await gl.akun_uang_muka_vendor(doc["entity_id"], ledger(doc))
    bayar_isi = {"cash_txn_id": txn.get("id", ""), "cash_txn_number": txn.get("number", ""),
                 "account_id": rek["account_id"], "cash_type": rek["cash_type"], "method": n["method"],
                 "txn_date": txn.get("txn_date") or txn_date, "notes": n["notes"],
                 "paid_at": now_iso(), "paid_by": actor.get("name", ""), "paid_by_id": actor.get("id", "")}
    await _keterangan_pemasok(doc, _r(doc.get("amount")), f"{doc['id']}:bayar")
    baru = await db[COLL].find_one_and_update(
        {"id": doc["id"], f"{saga.LOCK}.token": token},
        {**saga.finish_set({"status": "paid", "pembayaran": bayar_isi, "akun_kode": akun,
                            "gl_status": "failed" if gagal_jurnal else (txn.get("gl_status") or "posted"),
                            "gl_error": gagal_jurnal, "updated_at": now_iso()}),
         "$inc": {"version": 1},
         "$push": {"timeline": timeline_entry("paid", "Dibayar", actor.get("name", ""),
                                              f"{rupiah(doc.get('amount'))} · kas {txn.get('number', '')}"
                                              + (" · jurnal gagal (Posting Gagal)" if gagal_jurnal else ""))}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:   # kunci diambil alih (dilepas admin di sela) — kas sudah ada; bayar ulang menuntaskan pencatatannya
        raise HTTPException(status_code=409, detail=("Kas uang muka sudah tercatat, tetapi dokumennya baru saja diproses "
                                                     "pintu lain. Muat ulang lalu ulangi bayar untuk menuntaskannya."))
    await audit(actor.get("name", ""), "supplier_prepayment_paid", "supplier_prepayment", doc["id"],
                {"number": doc.get("number"), "amount": doc.get("amount"), "cash": txn.get("number", ""),
                 "akun": akun, "gl_status": baru.get("gl_status")})
    out = safe_doc(baru)
    if gagal_jurnal:
        out["warning"] = (f"Uang muka tercatat dibayar (kas {txn.get('number', '')}), tetapi jurnalnya belum terbit: "
                          f"{gagal_jurnal}. Buka Keuangan › Posting Gagal untuk mengulang.")
    return out


# ─── Kembali (kas masuk) & hangus (jaminan → beban) — pemakaian uang muka ber-kunci kolam ─────────────────────────────
def _pid(prefix: str, doc: Dict[str, Any], kunci: str) -> str:
    import hashlib
    return f"{prefix}_" + hashlib.sha1(f"{doc['id']}|{kunci or new_id('acak')}".encode()).hexdigest()[:24]


async def sisa_dokumen(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Sisa UMP yang boleh dikembalikan/dihanguskan + versi kunci kolam (dibaca LEBIH DULU). Jaminan: nominal − pemakaian
    bernama (kembali/hangus/potongan kontrabon). Uang muka: sisa sumbernya di pembaca `uang_muka_tersedia` (juga dikurangi
    potongan tagihan & pengembalian kasus, tertua dulu); belum terjurnal → 0."""
    from services import supplier_advance_service as sas
    versi = await sas.versi_kolam(doc["entity_id"], doc["pihak_id"], ledger(doc))
    if doc.get("jenis") == "jaminan":
        return {"versi": versi, "sisa": await sas.sisa_jaminan(doc)}
    t = await sas.uang_muka_tersedia(doc["entity_id"], doc["pihak_id"], ledger(doc))
    x = next((s for s in t["sumber"] if s["id"] == doc["id"]), None)
    return {"versi": t["versi"], "sisa": _r((x or {}).get("sisa"))}


def _tidak_sebelum_bayar(doc: Dict[str, Any], tanggal: str, label: str) -> None:
    """G5 perbaikan akhir (M7-1, ledger G5-B) — pengembalian / jaminan hangus tidak boleh bertanggal SEBELUM uang muka itu
    dibayar (akun uang muka bersaldo kredit di bulan yang masih terbuka). Tanggal dibanding sebagai tanggal buku WIB."""
    from services.book_date import tanggal_buku
    bayar = str((doc.get("pembayaran") or {}).get("txn_date") or "")
    if not bayar or not tanggal:
        return
    try:
        t, b = tanggal_buku(tanggal), tanggal_buku(bayar)
    except ValueError:
        return
    if t < b:
        raise HTTPException(status_code=400, detail=(f"{label} {t} sebelum uang muka {doc.get('number', '')} dibayar "
                                                     f"({b}). Pilih tanggal pada atau sesudah tanggal bayar."))


def _nominal_pemakaian(data: Dict[str, Any], sisa: float, kata: str) -> float:
    nominal = _r(data.get("amount"))
    if nominal <= 0:
        raise HTTPException(status_code=400, detail=f"Nominal {kata} harus lebih dari 0.")
    if nominal > sisa + EPS:
        raise HTTPException(status_code=400, detail=f"Nominal {kata} {rupiah(nominal)} melebihi sisa {rupiah(sisa)}.")
    return nominal


async def kembalikan(doc: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any], kunci: str = "") -> Dict[str, Any]:
    """Pemasok mengembalikan uang muka/jaminan (VB-4 "jaminan kembali", E7 pengembalian): kas MASUK Dr kas / Cr akun uang
    muka kolam. PERIKSA (izin bayar jenis hutang, status dibayar, sisa, rekening PT, periode, baris jurnal) tanpa tulisan
    → NIAT pemakaian `kembali` (id tetap dari kunci; kunci kolam bersyarat versi) → EFEK kas lewat pembuat kas satu pintu
    (id tetap dari rujukan pemakaian; jurnal tahan-gagal) → SELESAI pemakaian diterapkan."""
    from services import cash_ledger
    from services import gl_service as gl
    from services import uang_muka_pemakaian_service as ump
    await periksa_izin(actor, doc, "pay")
    if doc.get("status") != "paid":
        raise HTTPException(status_code=409, detail="Hanya uang muka yang sudah dibayar yang bisa dikembalikan.")
    pid = _pid("umk", doc, kunci)
    lama = await ump.ambil(pid)
    if lama and lama.get("status") == "diterapkan":   # kirim ulang
        return {**safe_doc(doc), "pemakaian": safe_doc(lama), "replayed": True}
    lanjut = bool(lama and lama.get("status") == "dipesan")   # proses sebelumnya terhenti sesudah NIAT → teruskan
    s = await sisa_dokumen(doc)
    nominal = _r(lama["nominal"]) if lanjut else _nominal_pemakaian(data, s["sisa"], "pengembalian")
    ent = doc["entity_id"]
    rek = await cash_ledger.periksa_rekening(ent, str(data.get("account_id") or "").strip(), "")
    tanggal = _tanggal(str(data.get("txn_date") or ""), "Tanggal terima") or now_iso()
    _tidak_sebelum_bayar(doc, tanggal, "Tanggal terima")
    akun_um = await gl.akun_uang_muka_vendor(ent, ledger(doc))
    try:
        await gl.preflight_entry(lines=[{"account_code": rek["account_code"], "debit": nominal, "credit": 0.0},
                                        {"account_code": akun_um, "debit": 0.0, "credit": nominal}],
                                 entity_id=ent, date=tanggal, source_type="cash_transaction")
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=f"{exc} Tidak ada yang berubah.") from exc
    except gl.JournalValidationError as exc:
        raise HTTPException(status_code=409, detail=f"Pengembalian belum bisa dicatat: {exc}. Tidak ada yang berubah.") from exc
    kas_id = cash_ledger.cash_id("supplier_prepayment_return", pid, "in")
    # Pelajaran jalur uang — menilai lalu menulis uang ATAS dokumen yang diklaim: UMP diklaim (status dibayar) sesudah
    # PERIKSA, sebelum NIAT; dua pengembalian/hangus atas UMP yang sama berurutan. Kunci kolam tetap menjaga pemakaian
    # dari dokumen lain (potongan tagihan/kontrabon).
    from services import atomic_claim as saga
    klaim = await saga.claim(COLL, doc["id"], "supplier_prepayment_return", precondition={"status": "paid"},
                             actor=actor.get("name", ""), niat={
                                 "pid": pid, "kas_id": kas_id, "nominal": nominal, "versi": s["versi"], "tanggal": tanggal,
                                 "rek": {k: rek[k] for k in ("account_id", "cash_type", "account_code")}, "akun_um": akun_um,
                                 "notes": str(data.get("notes") or "").strip(), "pelaku": _pelaku(actor)})
    return await _jalankan_kembali(klaim)


async def _versi_terkini(doc: Dict[str, Any], n: Dict[str, Any], lama: Optional[Dict[str, Any]], kata: str) -> int:
    """Versi kunci kolam untuk memesan pemakaian. Dilanjutkan sesudah mati (`sejak`) dan pemakaiannya belum tercatat →
    sisa dan versinya dibaca ulang."""
    if lama or not doc["saga_lock"].get("sejak"):
        return n["versi"]
    s = await sisa_dokumen(doc)
    _nominal_pemakaian({"amount": n["nominal"]}, s["sisa"], kata)
    return s["versi"]


async def _jalankan_kembali(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Semua tulisan sesudah klaim pengembalian; aman diulang (pemakaian dan kas ber-id tetap)."""
    from dependencies import audit
    from services import atomic_claim as saga
    from services import uang_muka_pemakaian_service as ump
    n, token = doc[saga.LOCK]["niat"], doc[saga.LOCK]["token"]
    pid, nominal, actor = n["pid"], n["nominal"], n["pelaku"]
    try:
        lama = await ump.ambil(pid)
        txn, gagal = await _kembali_efek(
            doc, {"notes": n["notes"]}, actor, pid=pid, kas_id=n["kas_id"], lanjut=bool(lama and lama.get("status") != "batal"),
            nominal=nominal, versi=await _versi_terkini(doc, n, lama, "pengembalian"), tanggal=n["tanggal"], rek=n["rek"],
            akun_um=n["akun_um"])
    except BaseException:
        await saga.release(COLL, doc["id"], token)
        raise
    await _keterangan_pemasok(doc, -nominal, pid)
    await db[COLL].update_one({"id": doc["id"], f"{saga.LOCK}.token": token}, {
        **saga.finish_set({"updated_at": now_iso()}), "$push": {"timeline": timeline_entry(
            "returned", "Dikembalikan pemasok", actor.get("name", ""),
            f"{rupiah(nominal)} · kas {txn.get('number', '')}" + (" · jurnal gagal (Posting Gagal)" if gagal else ""))}})
    await audit(actor.get("name", ""), "supplier_prepayment_returned", "supplier_prepayment", doc["id"],
                {"number": doc.get("number"), "amount": nominal, "cash": txn.get("number", ""), "pemakaian": pid})
    out = {**safe_doc(await ambil(doc["id"])), "pemakaian": safe_doc(await ump.ambil(pid))}
    if gagal:
        out["warning"] = (f"Pengembalian tercatat (kas {txn.get('number', '')}), tetapi jurnalnya belum terbit: {gagal}. "
                          "Buka Keuangan › Posting Gagal untuk mengulang.")
    return out


async def _kembali_efek(doc: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any], *, pid: str, kas_id: str,
                        lanjut: bool, nominal: float, versi: int, tanggal: str, rek: Dict[str, Any],
                        akun_um: str) -> Tuple[Dict[str, Any], str]:
    """NIAT pemakaian `kembali` (kunci kolam bersyarat versi) → EFEK kas masuk (id tetap) → pemakaian diterapkan.
    Dipanggil SESUDAH UMP diklaim. → (kas, galat jurnal kas atau "")."""
    from services import cash_ledger
    from services import uang_muka_pemakaian_service as ump
    ent = doc["entity_id"]
    if not lanjut:
        await ump.pesan(pid=pid, entity_id=ent, pihak_id=doc["pihak_id"], pihak_nama=doc.get("pihak_nama", ""),
                        ledger=ledger(doc), pintu="kembali", dokumen_jenis="supplier_prepayment", dokumen_id=doc["id"],
                        dokumen_nomor=doc.get("number", ""), nominal=nominal,
                        sumber=[{"jenis": "ump", "id": doc["id"], "nomor": doc.get("number", ""), "nominal": nominal}],
                        versi=versi, actor=actor, tanggal=tanggal,
                        extra={"kas_id": kas_id, "alasan": str(data.get("notes") or "").strip()})
    gagal = ""
    try:
        txn = await cash_ledger.create_cash(
            entity_id=ent, direction="in", amount=nominal, ref_type="supplier_prepayment_return", ref_id=pid,
            account_id=rek["account_id"], cash_type=rek["cash_type"], txn_date=tanggal,
            category="pengembalian uang muka pemasok", contra_account_code=akun_um, txn_id=kas_id,
            description=f"Pengembalian {LABEL_JENIS.get(doc.get('jenis'), 'uang muka').lower()} {doc.get('number', '')} — "
                        f"{doc.get('pihak_nama', '')}",
            actor=actor.get("name", ""), extra={"counterparty_name": doc.get("pihak_nama", ""),
                                                "ref_number": doc.get("number", "")})
    except cash_ledger.CashPostingError as exc:   # kas tersimpan (Posting Gagal) — uang sudah masuk
        txn, gagal = exc.txn, exc.error
    except BaseException:
        await ump.batal(pid, "kas pengembalian ditolak")
        raise
    await ump.terapkan(pid, gl_status="failed" if gagal else "posted", gl_error=gagal,
                       journal_entry_id=txn.get("journal_entry_id", ""))
    return txn, gagal


async def hanguskan(doc: Dict[str, Any], data: Dict[str, Any], actor: Dict[str, Any], kunci: str = "") -> Dict[str, Any]:
    """Jaminan hangus/dipakai (VB-4): Dr akun beban PILIHAN / Cr 1-1420. Persetujuan seperti tagihan biaya: izin
    `expense_bill.approve` + kontrol `kontrol.tagihan_biaya.*` (di atas batas, pembuat/pengubah/pengaju jaminan tidak
    menghanguskan sendiri; izin putus sendiri & satu-satunya pemegang izin berlaku). Alasan wajib. PERIKSA jurnal sebelum
    tulisan; NIAT pemakaian `hangus` (kunci kolam bersyarat versi); JURNAL lewat pintu tahan-gagal (Posting Gagal)."""
    from dependencies import denied, has_permission
    from services import dual_control as dc
    from services import gl_service as gl
    from services import uang_muka_pemakaian_service as ump
    from services.expense_vendor_service import akun_beban
    if not await has_permission(actor, "expense_bill", "approve"):
        raise denied([("expense_bill", "approve")], detail=(
            "Anda belum punya akses untuk menghanguskan jaminan (persetujuan seperti tagihan biaya). Minta Admin "
            f"menambahkan akses '{NAMA_MODUL[BIAYA]}'."))
    if doc.get("jenis") != "jaminan" or doc.get("status") != "paid":
        raise HTTPException(status_code=409, detail="Hanya jaminan yang sudah dibayar yang bisa dihanguskan.")
    pid = _pid("umh", doc, kunci)
    lama = await ump.ambil(pid)
    if lama and lama.get("status") == "diterapkan":   # kirim ulang: jurnal yang kurang diteruskan, hasil sama
        await ump.jurnal(pid)
        return {**safe_doc(doc), "pemakaian": safe_doc(await ump.ambil(pid)), "replayed": True}
    alasan = str(data.get("alasan") or "").strip()
    if len(alasan) < 5:
        raise HTTPException(status_code=400, detail="Alasan jaminan hangus wajib diisi (min. 5 karakter).")
    ent = doc["entity_id"]
    s = await sisa_dokumen(doc)
    nominal = _nominal_pemakaian(data, s["sisa"], "jaminan hangus")
    akun = await akun_beban(str(data.get("akun_beban") or ""), ent)
    if not akun:
        raise HTTPException(status_code=400, detail="Pilih akun beban untuk jaminan yang hangus.")
    await dc.tolak_bila_pelaku_sama("tagihan_biaya", doc, actor, ent, nominal=nominal, pengaju=pengaju(doc))
    tanggal = _tanggal(str(data.get("tanggal") or ""), "Tanggal") or now_iso()
    _tidak_sebelum_bayar(doc, tanggal, "Tanggal jaminan hangus")
    niat = {"id": pid, "entity_id": ent, "pihak_id": doc["pihak_id"], "pihak_nama": doc.get("pihak_nama", ""),
            "ledger": ledger(doc), "pintu": "hangus", "dokumen_nomor": doc.get("number", ""), "nominal": nominal,
            "akun_beban": akun, "tanggal": tanggal}
    try:
        await gl.post_uang_muka_pemakaian(niat, dry_run=True)
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=f"{exc} Tidak ada yang berubah.") from exc
    except gl.JournalValidationError as exc:
        raise HTTPException(status_code=409, detail=f"Jaminan hangus belum bisa dibukukan: {exc}. Tidak ada yang "
                                                    "berubah.") from exc
    from services import atomic_claim as saga
    klaim = await saga.claim(COLL, doc["id"], "supplier_prepayment_forfeit", precondition={"status": "paid"},
                             actor=actor.get("name", ""), niat={"pid": pid, "nominal": nominal, "versi": s["versi"], "tanggal": tanggal,
                                                                "akun": akun, "alasan": alasan, "pelaku": _pelaku(actor)})
    return await _jalankan_hangus(klaim)


async def _jalankan_hangus(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Semua tulisan sesudah klaim jaminan hangus; aman diulang."""
    from dependencies import audit
    from services import atomic_claim as saga
    from services import uang_muka_pemakaian_service as ump
    n, token, ent = doc[saga.LOCK]["niat"], doc[saga.LOCK]["token"], doc["entity_id"]
    pid, nominal, tanggal, akun, alasan, actor = (n[k] for k in ("pid", "nominal", "tanggal", "akun", "alasan", "pelaku"))
    try:
        versi = await _versi_terkini(doc, n, await ump.ambil(pid), "jaminan hangus")
        await ump.pesan(pid=pid, entity_id=ent, pihak_id=doc["pihak_id"], pihak_nama=doc.get("pihak_nama", ""),
                        ledger=ledger(doc), pintu="hangus", dokumen_jenis="supplier_prepayment", dokumen_id=doc["id"],
                        dokumen_nomor=doc.get("number", ""), nominal=nominal,
                        sumber=[{"jenis": "ump", "id": doc["id"], "nomor": doc.get("number", ""), "nominal": nominal}],
                        versi=versi, actor=actor, tanggal=tanggal, extra={"akun_beban": akun, "alasan": alasan})
        await ump.terapkan(pid)
    except BaseException:
        await saga.release(COLL, doc["id"], token)
        raise
    res = await ump.jurnal(pid)   # pintu tahan-gagal: gagal → Posting Gagal, hangus tetap tercatat
    await db[COLL].update_one({"id": doc["id"], f"{saga.LOCK}.token": token}, {
        **saga.finish_set({"updated_at": now_iso()}), "$push": {"timeline": timeline_entry(
            "forfeited", "Jaminan hangus", actor.get("name", ""), f"{rupiah(nominal)} ke {akun} · {alasan}")}})
    await audit(actor.get("name", ""), "supplier_prepayment_forfeited", "supplier_prepayment", doc["id"],
                {"number": doc.get("number"), "amount": nominal, "akun_beban": akun, "pemakaian": pid}, reason=alasan)
    out = {**safe_doc(await ambil(doc["id"])), "pemakaian": safe_doc(await ump.ambil(pid))}
    if res.get("gl_status") == "failed":
        out["warning"] = (f"Jaminan hangus tercatat, tetapi jurnalnya belum terbit: {res.get('gl_error')}. Buka "
                          "Keuangan › Posting Gagal untuk mengulang.")
    return out


# ─── Bacaan ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def hiasi(doc: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Dokumen + label + aksi yang boleh dipakai pelaku (izin & status; kontrol dua orang dinilai pintunya)."""
    from dependencies import has_permission
    d = dict(doc)
    d["status_label"] = STATUS_LABEL.get(d.get("status"), d.get("status"))
    d["jenis_label"] = LABEL_JENIS.get(d.get("jenis"), d.get("jenis"))
    d["ledger_label"] = "Hutang Biaya" if ledger(d) == BIAYA else "Hutang Usaha"
    st = d.get("status")
    aksi = []

    async def boleh(a: str) -> bool:
        return actor is not None and await has_permission(actor, *izin(ledger(d), a))
    if actor is not None:
        if st in UBAH_DIBOLEHKAN and await boleh("create"):
            aksi += ["ubah", "ajukan", "batal"]
        if st == "submitted":
            if await boleh("approve"):
                aksi.append("setujui")
            if await boleh("reject"):
                aksi.append("tolak")
            if await boleh("create"):
                aksi.append("batal")
        if st == "approved":
            if await boleh("pay"):
                aksi.append("bayar")
            if await boleh("create"):
                aksi.append("batal")
    if st == "paid":   # G5-B T7 — sisa (uang muka/jaminan) + aksi kembali / hangus
        d["sisa"] = (await sisa_dokumen(d))["sisa"]
        d["pengembalian"] = [{"id": p["id"], "nominal": p["nominal"], "tanggal": p.get("tanggal") or ""} async for p in db.uang_muka_pemakaian.find(
            {"dokumen_id": d["id"], "pintu": "kembali", "status": "diterapkan"}, {"_id": 0, "id": 1, "nominal": 1, "tanggal": 1})]   # PP-41 — tombol Batalkan
        if d["sisa"] <= EPS:
            d["status_label"] = "Habis"
        elif actor is not None:
            if await boleh("pay"):
                aksi.append("kembalikan")
            if d.get("jenis") == "jaminan" and await has_permission(actor, "expense_bill", "approve"):
                aksi.append("hanguskan")
    d["aksi"] = aksi
    kas_id = (d.get("pembayaran") or {}).get("cash_txn_id")
    if kas_id:   # status jurnal terkini dari kasnya (ulang di Posting Gagal memperbarui kas, bukan dokumen ini)
        kas = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0, "gl_status": 1, "gl_error": 1}) or {}
        d["gl_status"], d["gl_error"] = kas.get("gl_status") or d.get("gl_status"), kas.get("gl_error") or ""
    return d


async def daftar(entity_ids: List[str], actor: Dict[str, Any], *, pihak_id: str = "", status: str = "",
                 page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    """Daftar UMP berhalaman (PT dalam cakupan, jenis hutang yang boleh dilihat pelaku)."""
    lgs = await ledger_terlihat(actor)
    q: Dict[str, Any] = {"entity_id": {"$in": list(entity_ids)}}
    if lgs != (USAHA, BIAYA):
        q["ledger"] = BIAYA if lgs == (BIAYA,) else {"$ne": BIAYA}
    if pihak_id:
        q["pihak_id"] = pihak_id
    if status:
        q["status"] = status
    page = max(1, int(page or 1))
    page_size = min(200, max(1, int(page_size or 50)))
    total = await db[COLL].count_documents(q)
    rows = await db[COLL].find(q, {"_id": 0, "timeline": 0}).sort([("created_at", -1), ("id", -1)]).skip(
        (page - 1) * page_size).limit(page_size).to_list(page_size)
    return {"items": [await hiasi(r, actor) for r in rows], "total": total, "page": page, "page_size": page_size}


async def meta(entity_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Isian form: kontrol dua orang PT ("Di atas Rp … perlu disetujui orang lain"), sakelar tagihan biaya PT, jenis hutang
    yang boleh dibuat pelaku."""
    from dependencies import has_permission
    from services import dual_control as dc
    from services import expense_bill_service as ebs
    pt = entity_id if entity_id and entity_id != "all" else ""
    return {"entity_id": pt, "kontrol": await dc.nilai_aksi(AKSI_KONTROL, pt),
            "tagihan_biaya_aktif": await ebs.aktif(pt) if pt else False,
            "boleh_buat": [lg for lg in (USAHA, BIAYA) if await has_permission(actor, *izin(lg, "create"))]}
