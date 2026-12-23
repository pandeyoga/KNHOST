"""PLG-T2 — PINTU KEPEMILIKAN TUNGGAL pelanggan (toko) + riwayat pemilik bertanggal (`customer_owner_history`).

Rancangan `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §5.2 dan §6.6. Satu-satunya penulis
`assigned_sales_id/name`, PIC `sales_team`, `owner_since`, dan `entity_id` (pindah PT) sesudah toko dibuat; satu-satunya
penulis `customer_owner_history`. Pemanggil: tombol "Pindah Sales" / meja Admin Sales (`POST /customers/{id}/reassign`),
jalur buat (`buka_riwayat`), kasus tanpa belanja, permintaan pegang, impor, konversi lead.

Baris riwayat = satu masa kepemilikan `{id "coh_…", customer_id, entity_id, sales_id, sales_name, valid_from, valid_to
(None = sekarang), terbuka, kind, reason, by_id, by_name, ref, created_at}`. Paling banyak satu baris `terbuka` per
pelanggan (indeks unik wajib `uq_owner_history_open`, parsial `{terbuka: True}`). Baris tulisan pintu pindah juga
membawa pemegang sebelumnya (`dari_sales_id`, `dari_sales_name`, `dari_entity_id`) — dasar baris `isi_awal` (R2).

RIWAYAT TERIKAT CAS (perbaikan tinjauan 1): `customers` adalah sumber kebenaran; urutan pindah = urutan pemenang tulisan
bersyarat, dan `valid_from = now` diambil sesudah membaca dan sebelum CAS, jadi naik searah urutan itu. Tulisan riwayat
dua pindah berurutan bisa saling menyela; karena itu baris hanya pernah DITUTUP (`valid_to` hanya bergerak mundur ke
`valid_from` baris sesudahnya, tidak pernah dibuka lagi) dan setiap kejanggalan (baris pendahulu tidak ditemukan, sisip
bentrok indeks, ada baris yang lebih baru) dirapikan menurut urutan `valid_from` (`_rapikan`). Hasil akhirnya selalu:
tepat satu baris terbuka = pemegang + PT sekarang, semua pindah yang berhasil tercatat berurutan.

Pembagian tugas: router memeriksa izin `sales_force.assign` dan akses PT asal/tujuan; pintu ini memeriksa aturan bisnis
(alasan, status pelanggan, daftar sales PT tujuan, jenis riwayat).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db
from services.book_date import tanggal_buku
from services.customer_identity import OWNER_KINDS, assert_customer_usable

logger = logging.getLogger(__name__)

COLL = "customer_owner_history"
ALASAN_MIN_HURUF = 5
PESAN_ALASAN = "Tulis alasan pindah (minimal 5 huruf)."
KODE_BERSAING = "GANTI_BERSAING"
ALASAN_AWAL = "Pemegang sebelum pindah pertama (isi awal riwayat)."
_BATCH = 1000   # `pemilik_pada_banyak`: satu kueri riwayat per 1.000 pelanggan
_ULANG = 5      # `_rapikan`: batas putaran bila sisip bentrok indeks baris terbuka


def _galat(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _iso(nilai: Any) -> Optional[str]:
    """Cap waktu → teks ISO UTC `…+00:00` (tanpa zona dianggap UTC), bentuk yang urutan teksnya = urutan waktu (dipakai
    kueri `$lt`/`$gt` pada `valid_from`); teks yang tidak bisa dibaca dibiarkan; kosong → None."""
    if not nilai:
        return None
    dt = nilai
    if not isinstance(dt, datetime):
        try:
            dt = datetime.fromisoformat(str(nilai).strip().replace("Z", "+00:00"))
        except ValueError:
            return str(nilai)
    dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _urut(row: Dict[str, Any]) -> Tuple[str, bool]:
    # `valid_from` sama (pindah pertama: isi_awal ditutup tepat saat baris baru dibuka) → baris tertutup lebih dulu.
    return str(row.get("valid_from") or ""), bool(row.get("terbuka"))


def jumlah_huruf(teks: Any) -> int:
    return sum(1 for ch in str(teks or "") if ch.isalpha())


async def _nama_sales(sales_id: str) -> str:
    if not sales_id:
        return ""
    u = await db.users.find_one({"id": sales_id}, {"_id": 0, "name": 1}) or {}
    return u.get("name") or sales_id


async def _nama_pt(entity_id: str) -> str:
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "legal_name": 1, "name": 1,
                                                                "short_name": 1}) or {}
    return e.get("legal_name") or e.get("name") or e.get("short_name") or entity_id or "-"


# ── Daftar sales PT (dipakai juga pintu tulis pelanggan, PLG-T4) ─────────────────────────────────────────────────────
async def daftar_sales_pt(entity_id: str) -> Optional[set]:
    """Id sales AKTIF di daftar sales PT `entity_id` (`incentive_targets.sales_roster`). None bila PT kosong/"all" (data
    lama tanpa PT pengelola): pemeriksa lalu memakai aturan lama, akun sales aktif mana pun (`sales_sah`)."""
    from services.incentive_targets import sales_roster
    if not entity_id or entity_id == "all":
        return None
    return {s["id"] for s in await sales_roster(entity_id) if s.get("active")}


async def sales_sah(sales_id: str, roster: Optional[set]) -> bool:
    from services.incentive_targets import is_sales_account
    if roster is None:
        return await is_sales_account(sales_id)
    return bool(sales_id) and sales_id in roster


async def galat_bukan_daftar(sales_id: str, entity_id: str, nama: str = "") -> HTTPException:
    nama = nama or await _nama_sales(sales_id)
    return _galat(400, "SALES_BUKAN_DAFTAR", f"{nama or 'Sales kosong'} bukan sales aktif di {await _nama_pt(entity_id)}.")


async def periksa_daftar_sales(sales_ids: Iterable[str], entity_id: str) -> Optional[set]:
    """Semua `sales_ids` wajib aktif di daftar sales PT `entity_id` → kalau tidak, 400 `SALES_BUKAN_DAFTAR` untuk sales
    pertama yang tidak. Mengembalikan daftarnya (`daftar_sales_pt`)."""
    roster = await daftar_sales_pt(entity_id)
    for sid in sales_ids:
        if not await sales_sah(sid, roster):
            raise await galat_bukan_daftar(sid, entity_id)
    return roster


def _baris(customer_id: str, *, entity_id: str, sales_id: str, sales_name: str, valid_from: str,
           valid_to: Optional[str], kind: str, reason: str, actor: Dict[str, Any], ref: str) -> Dict[str, Any]:
    return {"id": new_id("coh"), "customer_id": customer_id, "entity_id": entity_id or "", "sales_id": sales_id or "",
            "sales_name": sales_name or "", "valid_from": valid_from, "valid_to": valid_to, "terbuka": valid_to is None,
            "kind": kind, "reason": reason or "", "by_id": (actor or {}).get("id") or "",
            "by_name": (actor or {}).get("name") or "", "ref": ref or "", "created_at": now_iso()}


# ── Jalur buat ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def buka_riwayat(customer: Dict[str, Any], *, kind: str, actor: Dict[str, Any], reason: str = "",
                       ref: str = "") -> Dict[str, Any]:
    """Baris terbuka untuk toko yang baru dibuat (`valid_from = created_at`), lalu `owner_since` bila masih kosong.
    Sudah ada baris terbuka → dikembalikan apa adanya (dipanggil ulang tidak menggandakan)."""
    if kind not in OWNER_KINDS:
        raise ValueError(f"Jenis riwayat pemilik tidak dikenal: {kind}")
    cid = customer["id"]
    ada = await db[COLL].find_one({"customer_id": cid, "terbuka": True}, {"_id": 0})
    if ada:
        return ada
    mulai = _iso(customer.get("created_at")) or now_iso()
    row = _baris(cid, entity_id=customer.get("entity_id") or "", sales_id=customer.get("assigned_sales_id") or "",
                 sales_name=customer.get("assigned_sales_name") or "", valid_from=mulai, valid_to=None, kind=kind,
                 reason=reason, actor=actor, ref=ref)
    await db[COLL].insert_one(dict(row))
    await db.customers.update_one({"id": cid, "owner_since": {"$in": [None, ""]}}, {"$set": {"owner_since": mulai}})
    return row


# ── Pintu pindah pengelola ───────────────────────────────────────────────────────────────────────────────────────────
def _tim_baru(team: List[Dict[str, Any]], sales_id: str, sales_name: str, roster: set) -> List[Dict[str, Any]]:
    """PIC = pemegang baru dengan porsi PIC lama; pendamping tetap bila aktif di daftar sales PT tujuan dan ≠ pemegang
    baru; porsi anggota yang gugur masuk ke PIC. Tim kosong → PIC tunggal 100 % (`normalize_sales_team`)."""
    from services.customer_service import normalize_sales_team
    team = [dict(m) for m in (team or []) if m.get("sales_id")]
    if not team:
        return normalize_sales_team([], sales_id, sales_name, max_members=1)
    pic = next((m for m in team if m.get("role") == "pic"), team[0])
    porsi_pic = float(pic.get("split_pct") or 0)
    tetap: List[Dict[str, Any]] = []
    for m in team:
        if m is pic:
            continue
        if m["sales_id"] != sales_id and m["sales_id"] in roster:
            tetap.append({**m, "role": "co"})
        else:
            porsi_pic += float(m.get("split_pct") or 0)
    return [{"sales_id": sales_id, "name": sales_name, "role": "pic", "split_pct": round(porsi_pic, 2)}, *tetap]


async def pindah_pengelola(customer_id: str, *, to_sales_id: str, to_entity_id: str = "", reason: str, kind: str,
                           actor: Dict[str, Any], ref: str = "", harap_sales_id: Optional[str] = None) -> Dict[str, Any]:
    """Pindah sales dan/atau PT pengelola toko → `{"customer": dokumen sesudah, "riwayat": baris baru}`.

    Aturan: alasan ≥ 5 huruf (400 `ALASAN_WAJIB`); pelanggan dapat dipakai (`assert_customer_usable`: 409
    `PELANGGAN_DIGABUNG`/`PELANGGAN_NONAKTIF`); sales tujuan aktif di daftar sales PT tujuan, atau kosong hanya untuk
    `kind="lepas"` (400 `SALES_BUKAN_DAFTAR`); `kind` ∈ `OWNER_KINDS`.
    Efek: (1) satu tulisan bersyarat (CAS) pada pemilik + PT lama (+ titipan lama ke buku PT lama bila PT berubah,
    `customer_deposit_service.ganti_pemilik`); kalah balapan → 409; (2) tutup baris terbuka — belum ada baris sama
    sekali → baris `isi_awal` pemegang lama dari `created_at` sampai saat ini (ruling R2); (3) baris baru terbuka;
    (4) saldo tersimpan disegarkan bila PT berubah; (5) jejak `customer_owner_changed`; (6) notifikasi ke sales lama
    dan baru.

    `harap_sales_id` (opsional, PLB-T5) — pemegang yang diharapkan pemanggil; bila pemegang hasil bacaan pintu berbeda
    (dibandingkan sesudah `or ""`) → 409 `GANTI_BERSAING` tanpa tulisan apa pun. CAS memakai nilai hasil bacaan, jadi
    penjaganya atomik (dua tugas yang berlomba melepas toko yang sama: hanya satu yang menang)."""
    from services import customer_deposit_service as cds
    to_sales_id = (to_sales_id or "").strip()
    if kind not in OWNER_KINDS or (kind == "lepas" and to_sales_id):
        raise ValueError(f"Jenis riwayat pemilik tidak sah untuk pindah pengelola: {kind}")
    reason = (reason or "").strip()
    if jumlah_huruf(reason) < ALASAN_MIN_HURUF:
        raise _galat(400, "ALASAN_WAJIB", PESAN_ALASAN)
    customer = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if harap_sales_id is not None and (customer.get("assigned_sales_id") or "") != (harap_sales_id or ""):
        raise _galat(409, KODE_BERSAING, cds.PESAN_GANTI_BERSAING)
    await assert_customer_usable(customer)
    pt_lama = customer.get("entity_id")
    pt_baru = (to_entity_id or "").strip() or pt_lama or ""
    sales_name = await _nama_sales(to_sales_id)
    # PT kosong/"all" (data lama tanpa PT pengelola): aturan lama (akun sales aktif mana pun), tanpa pendamping.
    roster = await daftar_sales_pt(pt_baru)
    if kind != "lepas" and not await sales_sah(to_sales_id, roster):
        raise await galat_bukan_daftar(to_sales_id, pt_baru, sales_name)
    team = _tim_baru(customer.get("sales_team") or [], to_sales_id, sales_name, roster or set()) if to_sales_id else []
    pt_berubah = (pt_baru or "") != (pt_lama or "")

    # (1) Tulisan bersyarat: pemilik, PT, dan `owner_since` yang dibaca masih sama (dua pindah bersamaan → satu menang;
    # `owner_since` mencegah ABA S1→S2→S1 dan tim yang dihitung dari potret basi).
    now = now_iso()
    saring, ops = cds.ganti_pemilik(customer, pt_baru, actor.get("name", "")) if pt_berubah else ({}, {})
    sales_lama = customer.get("assigned_sales_id")
    after = await db.customers.find_one_and_update(
        {"id": customer_id, "assigned_sales_id": sales_lama, "entity_id": pt_lama,
         "owner_since": customer.get("owner_since"), **saring},
        {"$set": {"assigned_sales_id": to_sales_id, "assigned_sales_name": sales_name, "sales_team": team,
                  "owner_since": now, "entity_id": pt_baru, "updated_at": now},
         "$unset": {"sales_pic": ""}, **ops},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if after is None:
        raise _galat(409, KODE_BERSAING, cds.PESAN_GANTI_BERSAING)

    # (2) Tutup baris pemegang lama / isi awal; (3) baris baru. Sesudah CAS tidak boleh lagi gagal 500: kepemilikan
    # sudah berubah, jadi jejak dan notifikasi tetap ditulis walau riwayat gagal (galatnya dicatat di jejak).
    row = {**_baris(customer_id, entity_id=pt_baru, sales_id=to_sales_id, sales_name=sales_name, valid_from=now,
                    valid_to=None, kind=kind, reason=reason, actor=actor, ref=ref),
           "dari_sales_id": sales_lama or "", "dari_sales_name": customer.get("assigned_sales_name") or "",
           "dari_entity_id": pt_lama or ""}
    riwayat_gagal = ""
    try:
        await _tulis_riwayat(customer, row, actor=actor, ref=ref)
    except Exception as exc:  # noqa: BLE001 — dicatat di jejak + log; `customers` tetap sumber kebenaran
        logger.exception("[PLG-T2] riwayat pemilik %s gagal ditulis sesudah pindah", customer_id)
        riwayat_gagal = str(exc)[:300]

    # (4) Saldo tersimpan kedua PT (titipan lama pindah ke buku PT lama).
    if pt_berubah:
        from services import customer_balance_service as cbs
        await cbs.refresh_safe(customer_id)

    # (5) Jejak.
    from dependencies import audit
    kunci = ("assigned_sales_id", "assigned_sales_name", "entity_id", "sales_team", "owner_since")
    await audit(actor.get("name", ""), "customer_owner_changed", "customer", customer_id,
                {**{k: after.get(k) for k in kunci}, "kind": kind, "history_id": row["id"],
                 **({"riwayat_gagal": riwayat_gagal} if riwayat_gagal else {})}, reason=reason,
                before={k: customer.get(k) for k in kunci})
    if ops:   # G5-A R2 — jejak khusus pemindahan titipan lama ke buku PT lama (sama dengan jalur PATCH lama)
        jejak = (ops.get("$push") or {}).get("titipan_pemetaan") or {}
        await audit(actor.get("name", ""), "titipan_pindah_pemilik", "customer", customer_id,
                    {"pt_lama": jejak.get("pt") or pt_lama or "", "pt_baru": jejak.get("pt_baru") or pt_baru,
                     "amount": jejak.get("amount") or 0, "sebab": jejak.get("sebab") or ""},
                    reason="Ganti PT pengelola: titipan lama tetap di buku PT lama")

    # (6) Notifikasi ke sales lama dan baru (satu per orang).
    await _beri_tahu(after, customer, row, pt_berubah)
    tersimpan = await db[COLL].find_one({"id": row["id"]}, {"_id": 0})
    return {"customer": after, "riwayat": tersimpan or row}


async def _beri_tahu(after: Dict[str, Any], before: Dict[str, Any], row: Dict[str, Any], pt_berubah: bool) -> None:
    """Satu notifikasi per orang, dicap PT orang itu: daftar notifikasi disaring PT pengguna
    (`routers/notifications._scope_query`), jadi sales lama yang hanya ditugaskan di PT lama harus menerima cap PT lama
    (perbaikan tinjauan 1). Sales yang sama di kedua sisi → cap PT baru."""
    from services.notification_service import create_notification
    nama_lama = before.get("assigned_sales_name") or "tanpa sales"
    nama_baru = after.get("assigned_sales_name") or "tanpa sales"
    pt = f" · PT {await _nama_pt(after.get('entity_id') or '')}" if pt_berubah else ""
    body = f"{after.get('name') or after['id']}: {nama_lama} → {nama_baru}{pt}. Alasan: {row['reason']}"
    penerima: Dict[str, Any] = {}
    if before.get("assigned_sales_id"):
        penerima[before["assigned_sales_id"]] = before.get("entity_id") or None
    if after.get("assigned_sales_id"):
        penerima[after["assigned_sales_id"]] = after.get("entity_id") or None
    for sid, eid in penerima.items():
        try:
            await create_notification(notif_type="customer_owner_changed", title="Pemegang toko berubah", body=body,
                                      link="customers-crm", entity_id=eid, recipient_role="", recipient_user=sid,
                                      ref=f"{after['id']}:{row['id']}", dedupe=False)
        except Exception as exc:  # noqa: BLE001 — pemberitahuan tidak boleh menggagalkan pindah yang sudah tersimpan
            logger.warning("[PLG-T2] notifikasi pindah pemegang %s gagal: %s", after.get("id"), exc)


# ── Tulisan riwayat sesudah CAS (terikat urutan pemenang CAS) ────────────────────────────────────────────────────────
async def _baca(customer_id: str) -> List[Dict[str, Any]]:
    rows = await db[COLL].find({"customer_id": customer_id}, {"_id": 0}).to_list(None)
    return sorted(rows, key=_urut)


async def _sesudah(customer_id: str, waktu: str) -> Optional[str]:
    """`valid_from` terdekat sesudah `waktu` (pindah yang lebih baru sudah tercatat), atau None."""
    b = await db[COLL].find_one({"customer_id": customer_id, "valid_from": {"$gt": waktu}},
                                {"_id": 0, "valid_from": 1}, sort=[("valid_from", 1)])
    return (b or {}).get("valid_from")


async def _tulis_riwayat(customer: Dict[str, Any], row: Dict[str, Any], *, actor: Dict[str, Any], ref: str) -> None:
    """(2) Tutup HANYA baris yang diharapkan (terbuka, pemegang + PT lama, lebih awal); (3) sisip baris baru — tertutup
    bila pindah yang lebih baru sudah tercatat. Pendahulu tidak ditemukan / sisip bentrok / ada baris lebih baru →
    `_rapikan` (urutan `valid_from`)."""
    cid, now = customer["id"], row["valid_from"]
    tutup = await db[COLL].find_one_and_update(
        {"customer_id": cid, "terbuka": True, "sales_id": row["dari_sales_id"], "entity_id": row["dari_entity_id"],
         "valid_from": {"$lt": now}},
        {"$set": {"terbuka": False, "valid_to": now}}, projection={"_id": 0, "id": 1})
    nanti = await _sesudah(cid, now)
    sisip: Optional[Dict[str, Any]] = None
    try:
        await db[COLL].insert_one({**row, "terbuka": False, "valid_to": nanti} if nanti else dict(row))
    except DuplicateKeyError:   # baris terbuka lain masih ada (pendahulu belum tertutup atau pindah lebih baru)
        sisip = row
    if tutup is None or nanti or sisip is not None or await _sesudah(cid, now):
        await _rapikan(customer, sisip, actor=actor, ref=ref)


async def _akhiri(row: Dict[str, Any], sampai: str) -> None:
    """Tutup `row` di `sampai` bila masih terbuka atau berakhir lebih lambat (`valid_to` hanya mundur)."""
    vt = row.get("valid_to")
    if vt and str(vt) <= sampai:
        return
    await db[COLL].update_one({"id": row["id"], "$or": [{"valid_to": None}, {"valid_to": {"$gt": sampai}}]},
                              {"$set": {"valid_to": sampai, "terbuka": False}})


async def _pastikan_awal(customer: Dict[str, Any], rows: List[Dict[str, Any]], sisip: Optional[Dict[str, Any]], *,
                         actor: Dict[str, Any], ref: str) -> List[Dict[str, Any]]:
    """R2 — masa sebelum pindah PERTAMA milik pemegang sebelum pindah itu (`dari_*` baris pindah paling awal), kecuali
    toko sudah punya baris pembuka (buat/impor/lead/isi awal skrip). Satu baris ber-id tetap per toko; bila pindah yang
    lebih awal tercatat belakangan, isinya diganti ke pindah itu (`valid_to` hanya mundur)."""
    cid = customer["id"]
    awal_id = f"coh_awal_{cid}"
    pindah = sorted([b for b in rows if b.get("dari_sales_id") is not None] + ([sisip] if sisip else []), key=_urut)
    if not pindah:
        return rows
    e = pindah[0]
    if any(b.get("dari_sales_id") is None and b["id"] != awal_id and str(b.get("valid_from") or "") <= e["valid_from"]
           for b in rows):
        return rows
    isi = {"sales_id": e["dari_sales_id"], "sales_name": e.get("dari_sales_name") or "",
           "entity_id": e.get("dari_entity_id") or ""}
    if not any(b["id"] == awal_id for b in rows):
        mulai = min(_iso(customer.get("created_at")) or e["valid_from"], e["valid_from"])
        awal = {**_baris(cid, valid_from=mulai, valid_to=e["valid_from"], kind="isi_awal", reason=ALASAN_AWAL,
                         actor=actor, ref=ref, **isi), "id": awal_id}
        try:
            await db[COLL].insert_one(dict(awal))
        except DuplicateKeyError:   # perapi lain lebih dulu → isinya disamakan di bawah bila pindahnya lebih awal
            pass
    await db[COLL].update_one({"id": awal_id, "valid_to": {"$gt": e["valid_from"]}},
                              {"$set": {**isi, "valid_to": e["valid_from"], "terbuka": False}})
    return await _baca(cid)


async def _rapikan(customer: Dict[str, Any], sisip: Optional[Dict[str, Any]], *, actor: Dict[str, Any],
                   ref: str) -> None:
    """Rapikan riwayat satu toko menurut urutan `valid_from`: isi awal (R2); tiap baris berakhir di `valid_from` baris
    sesudahnya; baris yang belum tersisip (`sisip`, bentrok indeks) disisip — tertutup bila sudah ada yang lebih baru.
    Hanya menutup/memundurkan `valid_to`, tidak pernah membuka lagi → perapi yang berjalan bersamaan tidak saling
    membatalkan, dan baris terakhir (pemenang CAS terakhir) satu-satunya yang terbuka."""
    cid = customer["id"]
    for _ in range(_ULANG):
        rows = await _pastikan_awal(customer, await _baca(cid), sisip, actor=actor, ref=ref)
        semua = sorted(rows + ([sisip] if sisip else []), key=_urut)
        for a, b in zip(semua, semua[1:]):
            if a is not sisip:
                await _akhiri(a, b["valid_from"])
        if sisip is None:
            return
        nanti = [str(b["valid_from"]) for b in rows if str(b.get("valid_from") or "") > sisip["valid_from"]]
        try:
            await db[COLL].insert_one({**sisip, "terbuka": False, "valid_to": min(nanti)} if nanti else dict(sisip))
            return
        except DuplicateKeyError:   # baris terbuka baru muncul sesudah dibaca → putaran berikutnya
            continue
    raise RuntimeError(f"Riwayat pemilik {cid} belum bisa dirapikan sesudah {_ULANG} putaran.")


# ── Pembaca ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def riwayat_pemilik(customer_id: str) -> List[Dict[str, Any]]:
    return await _baca(customer_id)


def _pilih(rows: List[Dict[str, Any]], tanggal: str) -> Optional[Dict[str, Any]]:
    """Baris yang berlaku pada `tanggal` (WIB): `tanggal_buku(valid_from) <= tanggal` dan (`valid_to` kosong atau
    `tanggal_buku(valid_to) > tanggal`); dua baris → `valid_from` terbaru. Tanggal sebelum baris paling awal → baris
    paling awal (ruling R3). `rows` sudah urut `_urut`."""
    if not rows:
        return None
    cocok = [b for b in rows if _tgl(b.get("valid_from")) <= tanggal
             and (not b.get("valid_to") or _tgl(b["valid_to"]) > tanggal)]
    if cocok:
        return cocok[-1]
    if tanggal < _tgl(rows[0].get("valid_from")):
        return rows[0]
    return None


def _tgl(nilai: Any) -> str:
    """Tanggal buku WIB; kosong = sejak awal ("" lebih kecil dari tanggal mana pun)."""
    return tanggal_buku(nilai) if nilai else ""


def _kini(customer: Dict[str, Any]) -> Dict[str, Any]:
    """Cadangan tanpa baris riwayat (sampai skrip Task 13 dijalankan): pemilik sekarang, `kind="kini"`."""
    return {"customer_id": customer["id"], "entity_id": customer.get("entity_id") or "",
            "sales_id": customer.get("assigned_sales_id") or "",
            "sales_name": customer.get("assigned_sales_name") or "",
            "valid_from": _iso(customer.get("owner_since") or customer.get("created_at")), "valid_to": None,
            "terbuka": True, "kind": "kini"}


_PROYEKSI_KINI = {"_id": 0, "id": 1, "entity_id": 1, "assigned_sales_id": 1, "assigned_sales_name": 1,
                  "owner_since": 1, "created_at": 1}


async def pemilik_pada(customer_id: str, tanggal: str) -> Optional[Dict[str, Any]]:
    """Pemilik toko pada `tanggal` (`YYYY-MM-DD` WIB) → baris riwayat; tanpa riwayat → pemilik kini (`kind="kini"`);
    pelanggan tidak ada → None."""
    rows = await riwayat_pemilik(customer_id)
    if rows:
        return _pilih(rows, tanggal)
    c = await db.customers.find_one({"id": customer_id}, _PROYEKSI_KINI)
    return _kini(c) if c else None


async def pemilik_pada_banyak(pasangan: Iterable[Tuple[str, str]]) -> Dict[Tuple[str, str], str]:
    """(customer_id, tanggal) → sales_id ("" = lepas). Satu kueri riwayat (dan satu kueri pelanggan untuk yang belum
    punya riwayat) per 1.000 pelanggan. Pasangan yang tidak terjawab (pelanggan tidak ada) tidak dimuat."""
    return {k: b.get("sales_id") or "" for k, b in (await baris_pemilik_pada_banyak(pasangan)).items()}


async def baris_pemilik_pada_banyak(pasangan: Iterable[Tuple[str, str]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Seperti `pemilik_pada_banyak`, tetapi baris riwayatnya utuh (`sales_id`, `sales_name`, `entity_id`, `valid_from`,
    …; tanpa riwayat → pemilik kini `kind="kini"`) — laporan pergerakan memakai pemegang + PT + tanggal serah PADA akhir
    periode (review akhir I6)."""
    pasangan = list(dict.fromkeys(pasangan))
    cids = sorted({c for c, _ in pasangan if c})
    per: Dict[str, List[Dict[str, Any]]] = {}
    kini: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(cids), _BATCH):
        potong = cids[i:i + _BATCH]
        async for b in db[COLL].find({"customer_id": {"$in": potong}}, {"_id": 0}):
            per.setdefault(b["customer_id"], []).append(b)
        tanpa = [c for c in potong if c not in per]
        if tanpa:
            async for c in db.customers.find({"id": {"$in": tanpa}}, _PROYEKSI_KINI):
                kini[c["id"]] = _kini(c)
    for rows in per.values():
        rows.sort(key=_urut)
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for cid, tanggal in pasangan:
        hasil = _pilih(per[cid], tanggal) if cid in per else kini.get(cid)
        if hasil is not None:
            out[(cid, tanggal)] = hasil
    return out
