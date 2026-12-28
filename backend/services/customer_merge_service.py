"""P18 MASTER-05 / COMM-01 + PLG-T12 — gabung pelanggan duplikat (sumber → target) tanpa memutus riwayat.

Semua rujukan sumber dipindah ke target lewat peta `customer_merge_refs` (`customer_id` tingkat atas di semua koleksi,
rujukan bersarang/bernama lain `CUSTOMER_REFS`, rujukan tanpa dobel `KUNCI_DOBEL`); titipan per PT lewat buku titipan
(`customer_deposit_service.pindah_titipan_gabung`); alamat sumber masuk ke target sebagai alamat bukan utama (CAS
`addresses_rev`), kontak didedup per HP baku; baris saldo tersimpan sumber dihapus dan saldo target dihitung ulang semua
PT; baris riwayat pemilik sumber yang terbuka ditutup; kasus tanpa belanja dan permintaan pegang sumber yang masih terbuka
ditutup ("Toko digabung") sebelum rujukan dipindah; sumber menjadi `merged` (`merged_into`). Pemilik (sales) target
dipertahankan. Jurnal tidak ditulis ulang: id sumber di `lines[].party_id` dibaca sebagai target (`alias_pelanggan`).

Hambatan (pratinjau `hambatan`, gabung → 409 sebelum apa pun ditulis): harga khusus aktif bentrok, pengajuan kredit
terbuka di PT yang sama pada keduanya, titipan sumber belum rapi (menunggu kepastian / titipan lama).

`merge_lock` dipasang sebelum memindah dan SELALU dilepas (`finally`); tiap langkah idempoten, jadi gabung yang gagal di
tengah bisa diulang dan meneruskan sisanya — angka pratinjau sebelum pengulangan = angka yang dipindah pengulangan itu.
Sumber yang sudah `merged` → 409. Tujuan gabung dicatat di sumber saat dikunci (`merge_target_tertunda`) dan dihapus saat
tuntas: gabung yang berhenti di tengah HANYA bisa diulang ke tujuan yang sama (diikuti rantai gabung) — toko tidak terbelah
ke dua tujuan; galat di tengah dijawab kalimat yang menyebut tujuan itu (`PESAN_BERHENTI`). Toko yang sedang digabung
(punya tujuan tertunda / sedang dikunci) tidak bisa MENERIMA gabung (`PESAN_SELESAIKAN`) — mencegah siklus S→T tertunda lalu
T→S yang mengunci S selamanya; diperiksa sebelum dan sesudah sumber dikunci. PLG-AKHIR (I4) — kunci yang tertinggal proses
mati (lebih tua dari `MERGE_LOCK_BASI_MENIT`) tidak abadi: gabung ulang, `_target_sibuk`, dan kredit titipan
(`customer_deposit_service._kredit_target`) mengambil alihnya dengan CAS pada nilai kunci lama (`saring_kunci`).
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import customer_merge_refs as refs

ACTIVE_PRICE = {"$in": ["active", "approved", "pending", "draft"]}
PESAN_PENGAJUAN = "Selesaikan pengajuan kredit terbuka di {pt} dulu."
PESAN_ALAMAT_SIBUK = "Alamat pelanggan target sedang diubah pengguna lain. Coba gabung lagi."
PESAN_TERTUNDA = "Gabung {sumber} ke {tujuan} belum tuntas. Ulangi gabung ke {tujuan} dulu."
PESAN_SELESAIKAN = "Selesaikan dulu gabung {sumber} ke {tujuan}."
PESAN_TARGET_SIBUK = "Pelanggan {tujuan} sedang digabung. Coba lagi sesudah selesai."
PESAN_BERHENTI = ("Gabung berhenti di tengah; sebagian data {sumber} sudah pindah ke {tujuan}. Ulangi gabung ke {tujuan} "
                  "untuk menuntaskannya.")
ALASAN_GABUNG = "Toko digabung"   # alasan penutupan kasus tanpa belanja / permintaan pegang terbuka milik sumber (I3)
_PERCOBAAN = 8
#: PLG-AKHIR (I4) — batas TEKNIS (bukan aturan bisnis, bukan pengaturan): `merge_lock` yang lebih tua dari ini dianggap
#: ditinggal proses gabung yang mati (gabung normal selesai dalam hitungan detik; kunci dilepas di `finally`, yang tidak
#: berjalan bila proses mati). Kunci basi boleh DIAMBIL ALIH dengan CAS pada nilai kunci lama, supaya gabung bisa diulang
#: dan titipan tertunda dituntaskan. Kunci yang waktunya tidak terbaca dianggap segar (tidak diambil alih).
MERGE_LOCK_BASI_MENIT = 30
logger = logging.getLogger(__name__)


def kunci_basi(kunci: Any) -> bool:
    """`merge_lock` (`"<now_iso>#<acak>"`) lebih tua dari `MERGE_LOCK_BASI_MENIT`? Kosong / tak terbaca → False."""
    try:
        waktu = datetime.fromisoformat(str(kunci or "").split("#", 1)[0].replace("Z", "+00:00"))
    except ValueError:
        return False
    if waktu.tzinfo is None:
        waktu = waktu.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - waktu > timedelta(minutes=MERGE_LOCK_BASI_MENIT)


def saring_kunci(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Saringan CAS "tidak sedang dikunci gabung" untuk dokumen pelanggan yang DIBACA: tanpa kunci → kunci tidak ada;
    kunci basi → kunci masih bernilai sama (diambil alih); kunci segar → None (sedang digabung)."""
    kunci = (doc or {}).get("merge_lock")
    if not kunci:
        return {"merge_lock": {"$in": [None, ""]}}
    return {"merge_lock": kunci} if kunci_basi(kunci) else None


class MergeError(ValueError):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


def _validate(source: Dict[str, Any], target: Dict[str, Any]) -> None:
    if source["id"] == target["id"]:
        raise MergeError(400, "Pelanggan sumber dan target tidak boleh sama.")
    if source.get("status") == "merged":
        raise MergeError(409, f"Pelanggan {source.get('name')} sudah digabung ke {source.get('merged_into')}.")
    if target.get("status") in ("merged", "inactive"):
        raise MergeError(409, "Pelanggan target harus aktif.")
    if (source.get("entity_id") or "") != (target.get("entity_id") or ""):
        raise MergeError(400, "Penggabungan hanya untuk pelanggan di badan usaha yang sama.")


async def _price_clash(src: str, tgt: str) -> List[Dict[str, Any]]:
    """Barang yang harganya tetap di KEDUA toko, dari Harga per Pelanggan dan harga khusus seterusnya (PG-757): sesudah digabung hanya satu yang
    berlaku, jadi orangnya yang memilih. → [{product_id, nama, entity_id, sumber, target}]."""
    from core_utils import now_iso
    from services import price_approval_service as pas
    from services.harga_masa import sudah_berakhir
    now = now_iso()

    async def harga(cid: str) -> Dict[tuple, Dict[str, Any]]:
        out: Dict[tuple, Dict[str, Any]] = {}
        async for p in db.customer_prices.find({"customer_id": cid, "status": ACTIVE_PRICE}, {"_id": 0}):
            if not sudah_berakhir(p.get("valid_until") or "", now):
                out[(p.get("entity_id") or "", p["product_id"])] = {"nama": p.get("product_name") or p.get("sku"), "harga": p.get("sell_price")}
        async for p in db.price_approvals.find({**pas.STANDING, "customer_id": cid}, {"_id": 0}):
            if not sudah_berakhir(p.get("valid_until") or "", now):   # harga khusus menang atas harga pelanggan
                out[(p.get("entity_id") or "", p["product_id"])] = {"nama": p.get("product_name") or p.get("sku"), "harga": p.get("requested_price")}
        return out
    a, b = await harga(src), await harga(tgt)
    return [{"product_id": k[1], "entity_id": k[0], "nama": a[k]["nama"] or k[1], "sumber": float(a[k]["harga"] or 0), "target": float(b[k]["harga"] or 0)}
            for k in sorted(a.keys() & b.keys())]


def _label(c: Dict[str, Any]) -> str:
    return f"{c.get('name') or c.get('id')} ({c.get('code') or c.get('id')})"


async def _tertunda_lain(source: Dict[str, Any], tgt: str) -> str:
    """Pesan bila sumber punya gabung yang belum tuntas ke tujuan LAIN (tujuan diikuti rantai gabung); "" bila tidak."""
    p = source.get("merge_target_tertunda") or ""
    if not p or p == tgt or (await refs.alias_pelanggan([p])).get(p) == tgt:
        return ""
    akhir = (await refs.alias_pelanggan([p])).get(p, p)
    tujuan = await db.customers.find_one({"id": akhir}, {"_id": 0, "id": 1, "name": 1, "code": 1}) or {"id": akhir}
    return PESAN_TERTUNDA.format(sumber=_label(source), tujuan=_label(tujuan))


async def _target_sibuk(target: Dict[str, Any]) -> str:
    """Pesan bila TARGET sendiri sedang digabung ke pelanggan lain (tujuan tertunda / kunci gabung); "" bila tidak. Target
    yang tujuan tertundanya (diikuti rantai gabung) adalah sumber gabung ini = siklus → kalimat yang sama."""
    p = target.get("merge_target_tertunda") or ""
    if p:
        akhir = (await refs.alias_pelanggan([p])).get(p, p)
        tujuan = await db.customers.find_one({"id": akhir}, {"_id": 0, "id": 1, "name": 1, "code": 1}) or {"id": akhir}
        return PESAN_SELESAIKAN.format(sumber=_label(target), tujuan=_label(tujuan))
    if saring_kunci(target) is None:   # PLG-AKHIR (I4) — kunci basi tidak membuat target "sedang digabung"
        return PESAN_TARGET_SIBUK.format(tujuan=_label(target))
    return ""


async def _hambatan(source: Dict[str, Any], target: Dict[str, Any]) -> tuple:
    """(pesan hambatan, produk harga bentrok). Urutan pesan = urutan pemeriksaan gabung."""
    from services import customer_deposit_service as cds
    from services.credit_profile_service import COLL_REQ, ST_DIAJUKAN
    from services.party_card import _nama_pt
    src, tgt = source["id"], target["id"]
    out: List[str] = []
    for pesan in (await _target_sibuk(target), await _tertunda_lain(source, tgt)):
        if pesan:
            out.append(pesan)
    clash = await _price_clash(src, tgt)
    if clash:
        from core_utils import rupiah
        contoh = "; ".join(f"{c['nama']} {rupiah(c['sumber'])} dan {rupiah(c['target'])}" for c in clash[:5])
        out.append(f"Kedua pelanggan punya harga sendiri untuk {len(clash)} barang yang sama ({contoh}{'; dan lainnya' if len(clash) > 5 else ''}). "
                   "Nonaktifkan salah satunya di Harga per Pelanggan dulu.")
    terbuka = [set(await db[COLL_REQ].distinct("entity_id", {"customer_id": c, "status": ST_DIAJUKAN}))
               for c in (src, tgt)]
    pts = sorted(e for e in terbuka[0] & terbuka[1] if e)
    nama = await _nama_pt(pts) if pts else {}
    out += [PESAN_PENGAJUAN.format(pt=nama.get(e, e)) for e in pts]
    pesan = await cds.hambatan_gabung(src)
    if pesan:
        out.append(pesan)
    return out, clash


async def preview(source: Dict[str, Any], target: Dict[str, Any]) -> Dict[str, Any]:
    from services import customer_deposit_service as cds
    _validate(source, target)
    references, bentrok = await refs.hitung(source["id"], target["id"])
    hambatan, clash = await _hambatan(source, target)
    return {"source_id": source["id"], "target_id": target["id"], "references": references,
            "total": sum(references.values()), "bentrok": bentrok,
            "titipan": await cds.rencana_gabung(source["id"]),
            "saldo_dihapus": await db.customer_balances.count_documents({"customer_id": source["id"]}),
            "tidak_ditulis_ulang": dict(refs.TIDAK_DITULIS_ULANG),
            "price_conflicts": [c["product_id"] for c in clash], "harga_bentrok": clash, "hambatan": hambatan, "can_merge": not hambatan}


# ─── Langkah gabung (masing-masing idempoten) ────────────────────────────────────────────────────────────────────
def _teks_alamat(a: Dict[str, Any]) -> str:
    return " ".join(str(a.get("address") or "").lower().split())


def _kunci_kontak(k: Dict[str, Any]) -> str:
    from services.customer_identity import phone_baku
    hp = str(k.get("phone") or "").strip()
    if hp:
        try:
            return "hp:" + phone_baku(hp)
        except ValueError:   # HP tak sah dibiarkan apa adanya
            return "hp:" + hp
    nama = str(k.get("name") or "").strip().lower()
    return f"nama:{nama}" if nama else ""


async def _gabung_alamat(source: Dict[str, Any], tgt: str, *, actor: str, reason: str, ts: str) -> Dict[str, int]:
    """Alamat sumber → target sebagai alamat BUKAN utama (target tanpa alamat: alamat pertama jadi utama), di bawah CAS
    `addresses_rev` (tidak menimpa suntingan alamat yang berjalan bersamaan). Alamat yang teksnya sama dengan alamat
    target tidak digandakan: rujukan pesanan (`shipping_address_id`) dialihkan ke alamat target. Kontak didedup per HP
    baku (`phone_baku`; HP tak sah apa adanya), masuk bukan utama. `merged_customers` dicatat sekali."""
    src = source["id"]
    for _ in range(_PERCOBAAN):
        t = await db.customers.find_one({"id": tgt}, {"_id": 0, "addresses": 1, "addresses_rev": 1, "contacts": 1,
                                                      "merged_customers": 1}) or {}
        alamat = list(t.get("addresses") or [])
        ids = {a.get("id") for a in alamat if a.get("id")}
        per_teks = {_teks_alamat(a): a.get("id") for a in alamat if _teks_alamat(a)}
        tambah: List[Dict[str, Any]] = []
        alih: Dict[str, str] = {}
        for a in source.get("addresses") or []:
            if a.get("id") and a["id"] in ids:
                continue   # sudah masuk pada percobaan sebelumnya
            sama = per_teks.get(_teks_alamat(a)) if _teks_alamat(a) else None
            if sama is not None:
                if a.get("id") and sama:
                    alih[a["id"]] = sama
                continue
            utama = not alamat and not a.get("archived_at") and not any(x["is_primary"] for x in tambah)
            tambah.append({**a, "is_primary": utama, "is_billing": False})   # G2-A — alamat tagih tetap milik target
            if a.get("id"):
                ids.add(a["id"])
            if _teks_alamat(a):
                per_teks[_teks_alamat(a)] = a.get("id")
        ada = {_kunci_kontak(k) for k in t.get("contacts") or []} - {""}
        kontak: List[Dict[str, Any]] = []
        for k in source.get("contacts") or []:
            kunci = _kunci_kontak(k)
            if not kunci or kunci in ada:   # kontak kosong (tanpa HP & nama) tidak dibawa
                continue
            ada.add(kunci)
            kontak.append({**k, "is_primary": False})
        dorong: Dict[str, Any] = {}
        if kontak:
            dorong["contacts"] = {"$each": kontak}
        if not any(m.get("id") == src for m in t.get("merged_customers") or []):
            dorong["merged_customers"] = {"id": src, "code": source.get("code"), "name": source.get("name"),
                                          "at": ts, "by": actor, "reason": reason}
        rev = int(t.get("addresses_rev") or 0)
        setel: Dict[str, Any] = {"updated_at": ts}
        if tambah:
            setel.update(addresses=alamat + tambah, addresses_rev=rev + 1)
        kunci_rev = {"addresses_rev": rev} if rev else {"$or": [{"addresses_rev": {"$exists": False}},
                                                                 {"addresses_rev": 0}]}
        ops: Dict[str, Any] = {"$set": setel}
        if dorong:
            ops["$push"] = dorong
        res = await db.customers.update_one({"id": tgt, **kunci_rev}, ops)
        if res.matched_count:
            for lama, baru in alih.items():
                await db.sales_orders.update_many({"shipping_address_id": lama}, {"$set": {"shipping_address_id": baru}})
            return {"addresses_added": len(tambah), "contacts_added": len(kontak)}
    raise MergeError(409, PESAN_ALAMAT_SIBUK)


async def _saldo_ulang(src: str, tgt: str) -> int:
    """Baris saldo tersimpan sumber dihapus (turunan), lalu saldo target dihitung ulang di PT sumber + PT target."""
    from services import customer_balance_service as cbs
    pts = set(await db[cbs.COLL].distinct("entity_id", {"customer_id": src}))
    hapus = (await db[cbs.COLL].delete_many({"customer_id": src})).deleted_count
    for eid in sorted(e for e in pts | set(await cbs._pasangan_pelanggan(tgt)) if e):   # noqa: SLF001
        await cbs.refresh_safe(tgt, eid)
    return hapus


async def _tutup_riwayat(src: str, tgt: str, ts: str) -> int:
    """Baris riwayat pemilik sumber yang terbuka ditutup per saat gabung (tanpa baris baru; riwayat lama tetap)."""
    from services.customer_ownership import COLL
    res = await db[COLL].update_many({"customer_id": src, "terbuka": True},
                                     {"$set": {"terbuka": False, "valid_to": ts, "ditutup_karena": "gabung",
                                               "gabung_ke": tgt}})
    return res.modified_count


async def merge(source: Dict[str, Any], target: Dict[str, Any], *, actor: str, reason: str) -> Dict[str, Any]:
    from services import customer_deposit_service as cds
    _validate(source, target)
    src, tgt = source["id"], target["id"]
    hambatan, _clash = await _hambatan(source, target)
    if hambatan:
        raise MergeError(409, hambatan[0])
    kunci = f"{now_iso()}#{uuid.uuid4().hex[:8]}"
    lama = source.get("merge_target_tertunda") or ""
    # PLG-AKHIR (I4) — kunci basi (proses gabung mati sebelum `finally`) diambil alih dengan CAS pada nilai kunci lama
    kini = saring_kunci(await db.customers.find_one({"id": src}, {"_id": 0, "merge_lock": 1}) or {})
    lock = None
    if kini is not None:
        lock = await db.customers.update_one(
            {"id": src, "status": {"$ne": "merged"}, **kini,
             "merge_target_tertunda": {"$in": sorted({lama, ""}) + [None]}},
            {"$set": {"merge_lock": kunci, "merge_target_tertunda": tgt}})
    if lock is None or not lock.modified_count:
        raise MergeError(409, "Pelanggan sumber sedang/sudah digabung.")
    if isinstance(kini["merge_lock"], str):   # kunci basi diambil alih — jejak di log
        logger.warning("[PLG-AKHIR] kunci gabung basi %s diambil alih (%s → %s)", kini["merge_lock"], src, tgt)
    mulai_rujukan = False
    try:
        # sesudah sumber dikunci: target tidak boleh ikut sedang digabung (gabung berlawanan arah yang berjalan bersamaan)
        sibuk = await _target_sibuk(await db.customers.find_one({"id": tgt}, {"_id": 0}) or target)
        if sibuk:
            raise MergeError(409, sibuk)
        try:
            titipan = await cds.pindah_titipan_gabung(src, tgt, actor)
        except HTTPException as exc:
            raise MergeError(exc.status_code, str(exc.detail)) from exc
        mulai_rujukan = True
        # Review akhir I3 — kasus tanpa belanja / permintaan pegang TERBUKA milik sumber ditutup dulu: sapuan rujukan
        # tidak boleh menabrak indeks unik sebagian (`uq_dormancy_open`, `uq_claim_open`) milik target.
        from services import customer_claims, customer_dormancy_cases
        kasus_ditutup = await customer_dormancy_cases.tutup_kasus_toko(src, ALASAN_GABUNG)
        permintaan_dibatalkan = await customer_claims.batalkan_terbuka(src, ALASAN_GABUNG)
        moved = await refs.pindahkan(src, tgt)
        ts = now_iso()
        hasil = await _gabung_alamat(source, tgt, actor=actor, reason=reason, ts=ts)
        saldo_dihapus = await _saldo_ulang(src, tgt)
        riwayat = await _tutup_riwayat(src, tgt, ts)
        from services.customer_activity import beku_gabung
        beku = await beku_gabung(src)   # belanja pertama toko asal, dibekukan (pelanggan baru per toko asal, KP-2)
        res = await db.customers.update_one({"id": src, "merge_lock": kunci}, {
            "$set": {"status": "merged", "merged_into": tgt, "merged_at": ts, "merged_by": actor,
                     "merge_reason": reason, "updated_at": ts, "aktivitas_gabung": beku},
            "$unset": {"merge_lock": "", "merge_target_tertunda": ""}})
        if not res.modified_count:
            raise MergeError(409, "Kunci gabung pelanggan sumber hilang di tengah proses. Ulangi gabung.")
    except MergeError:
        if not lama and not mulai_rujukan and await cds.belum_ada_titipan_pindah(src):
            # gagal sebelum apa pun pindah (gabung pertama) → tujuan tidak mengikat
            await db.customers.update_one({"id": src, "merge_lock": kunci}, {"$unset": {"merge_target_tertunda": ""}})
        raise
    except Exception as exc:
        logger.exception("[PLG-T12] gabung %s → %s berhenti di tengah", src, tgt)
        raise MergeError(500, PESAN_BERHENTI.format(sumber=_label(source), tujuan=_label(target))) from exc
    finally:
        await db.customers.update_one({"id": src, "merge_lock": kunci}, {"$unset": {"merge_lock": ""}})
    return {"source_id": src, "target_id": tgt, "moved": moved, "total_moved": sum(moved.values()),
            "titipan": titipan, "saldo_dihapus": saldo_dihapus, "riwayat_ditutup": riwayat,
            "kasus_ditutup": kasus_ditutup, "permintaan_dibatalkan": permintaan_dibatalkan, **hasil}
