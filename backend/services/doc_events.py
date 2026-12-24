"""Catatan kejadian dokumen (`doc_events`, hanya-tambah) — G2-B.

Satu baris per kejadian: dokumen apa, dari status apa ke status apa, kapan, oleh siapa, dipegang siapa, dan tenggatnya.
Dipakai linimasa di jendela Jejak Dokumen dan menjadi bahan Kotak Kerja.

SIAPA YANG MENCATAT
1. `services/pintu_status.py` — pintu menulis status dokumen; mencatat status lama → baru pada tulisan yang sama.
2. `sesudah_audit()` — jaring untuk dokumen baru dan untuk penulis status yang belum lewat pintu (daftarnya di garis dasar
   INV-STATUS-01): bila status dokumen tidak sama dengan kejadian terakhirnya, selisihnya dicatat.

JANJI
* Tidak pernah menggagalkan atau menahan aksi utama: tidak melempar kesalahan, batas waktu `BATAS_DETIK`, dan sesudah satu
  kegagalan baris berikutnya langsung diantrekan selama `JEDA_DETIK` (aksi berikutnya tidak ikut menunggu).
* Kegagalannya terlihat: masuk log, tampil di Pengaturan › Kesehatan Konfigurasi, dan baris yang gagal dicoba lagi
  (`susulkan`, juga dari sapuan notifikasi tiap 5 menit).
* Idempoten per dokumen + versi: `_id` diturunkan dari dokumen, versinya, dan perpindahannya, jadi permintaan yang terulang
  tidak menggandakan baris. Karena kuncinya `_id`, tidak perlu indeks unik tambahan.
* Tidak ada migrasi: dokumen lama menampilkan riwayat dari `status_history` miliknya (`linimasa`).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

import doc_status_registry as kamus
from core_utils import now_iso
from db import db

log = logging.getLogger("doc_events")

BATAS_DETIK = 2.0
JEDA_DETIK = 30.0
_JEDA = {"sampai": 0.0}
#: Baris yang gagal ditulis, menunggu disusulkan. Dibatasi supaya gangguan panjang tidak memenuhi memori.
_TERTUNDA: Deque[Dict[str, Any]] = deque(maxlen=500)
#: Yang ingin tahu dokumen mana baru disentuh: `fn(koleksi, doc_id)`, sinkron dan cepat (kerjanya dijadwalkan sendiri).
#: Diisi saat server menyala (G8-B `tugas_otomatis.pasang`); kosong di uji unit lain.
PENDENGAR: List[Any] = []
_CATATAN: Dict[str, Any] = {"gagal": 0, "terakhir": "", "sebab": "", "contoh": deque(maxlen=5)}


def _koleksi():
    return db.doc_events


def _aktor(aktor: Any) -> Dict[str, str]:
    """`aktor` boleh dict akun, nama, atau kosong (= pengguna permintaan yang sedang berjalan; tanpa itu = Sistem)."""
    from request_context import get_actor
    kini = get_actor() or {}
    if isinstance(aktor, dict) and (aktor.get("id") or aktor.get("name")):
        return {"id": str(aktor.get("id") or ""), "name": str(aktor.get("name") or aktor.get("email") or "")}
    nama = str(aktor or "") if not isinstance(aktor, dict) else ""
    if not nama or nama in (kini.get("name"), kini.get("email")):
        if kini:
            return {"id": str(kini.get("id") or ""), "name": str(kini.get("name") or nama)}
    return {"id": "", "name": nama or "Sistem"}


def _baris(jenis: str, dok: Dict[str, Any], kejadian: str, dari: Any, ke: Any, aktor: Any, pic_id: Optional[str],
           tenggat: Optional[str], catatan: Optional[str]) -> Dict[str, Any]:
    p, waktu = kamus.pemegang(jenis, dok), now_iso()
    versi = str(dok.get("updated_at") or dok.get("version") or waktu)
    kunci = "|".join([jenis, str(dok.get("id") or ""), versi, kejadian, str(dari or ""), str(ke or "")])
    kid = "evt_" + hashlib.sha256(kunci.encode()).hexdigest()[:24]
    return {"_id": kid, "id": kid, "at": waktu, "entity_id": dok.get("entity_id") or "",
            "warehouse_id": p["warehouse_id"], "customer_id": str(dok.get("customer_id") or ""),
            "doc_type": jenis, "doc_id": str(dok.get("id") or ""), "doc_no": kamus.nomor(jenis, dok), "event": kejadian,
            "status_dari": str(dari or ""), "status_ke": str(ke or ""), "actor": _aktor(aktor),
            "pic_id": p["pic_id"] if pic_id is None else str(pic_id),
            "due_at": p["due_at"] if tenggat is None else str(tenggat), "note": str(catatan or "")[:500]}


async def _tulis(baris: Dict[str, Any]) -> None:
    await asyncio.wait_for(_koleksi().update_one({"_id": baris["_id"]}, {"$setOnInsert": baris}, upsert=True), BATAS_DETIK)


async def catat_kejadian(jenis_dokumen: str, dokumen: Dict[str, Any], kejadian: str, dari: Any = "", ke: Any = "",
                         aktor: Any = None, pic_id: Optional[str] = None, tenggat: Optional[str] = None,
                         catatan: Optional[str] = None) -> Optional[str]:
    """Catat satu kejadian → id-nya; None = tidak dicatat (jenis tak dikenal, status tidak berubah, atau gagal).

    `dokumen` = isi dokumen SESUDAH kejadian (cukup kolom `kamus.kolom(jenis)`). `pic_id`/`tenggat` kosong = diambil dari
    kolom dokumennya sendiri."""
    baris: Dict[str, Any] = {}
    try:
        if jenis_dokumen not in kamus.JENIS or not (dokumen or {}).get("id"):
            return None
        if kejadian == "status" and str(dari or "") == str(ke or ""):
            return None
        baris = _baris(jenis_dokumen, dokumen, kejadian, dari, ke, aktor, pic_id, tenggat, catatan)
        if time.monotonic() < _JEDA["sampai"]:
            raise RuntimeError(_CATATAN["sebab"] or "pencatat sedang terganggu")
        await _tulis(baris)
        _kabari_pendengar(kamus.JENIS[jenis_dokumen]["koleksi"], baris["doc_id"])
        return baris["id"]
    except Exception as exc:  # noqa: BLE001 — pencatat tidak boleh menggagalkan aksi utama; kegagalannya dilaporkan
        _gagal(baris or {"doc_type": jenis_dokumen, "doc_id": (dokumen or {}).get("id"), "event": kejadian}, exc)
        return None


def _kabari_pendengar(koleksi: str, doc_id: str) -> None:
    for fn in PENDENGAR:
        try:
            fn(koleksi, doc_id)
        except Exception as exc:  # noqa: BLE001 — pendengar tidak boleh mengganggu pencatat maupun aksi utama
            log.warning("[doc_events] pendengar gagal untuk %s/%s: %s", koleksi, doc_id, exc)


def _gagal(baris: Dict[str, Any], exc: BaseException) -> None:
    sebab = str(exc) or type(exc).__name__
    _CATATAN["gagal"] += 1
    if time.monotonic() >= _JEDA["sampai"]:
        _JEDA["sampai"] = time.monotonic() + JEDA_DETIK
    _CATATAN.update(terakhir=now_iso(), sebab=sebab[:200])
    _CATATAN["contoh"].append(f"{kamus.JENIS.get(baris.get('doc_type'), {}).get('label', baris.get('doc_type'))} "
                              f"{baris.get('doc_no') or baris.get('doc_id')}")
    if baris.get("_id"):
        _TERTUNDA.append(baris)
    log.error("[doc_events] kejadian %s %s (%s → %s) belum tercatat: %s", baris.get("doc_type"), baris.get("doc_id"),
              baris.get("status_dari", ""), baris.get("status_ke", ""), sebab)


async def susulkan() -> int:
    """Tulis ulang baris yang tadi gagal → jumlah yang berhasil. Berhenti pada kegagalan pertama (gangguan belum selesai)."""
    n = 0
    while _TERTUNDA:
        baris = _TERTUNDA[0]
        try:
            await _tulis(baris)
        except Exception as exc:  # noqa: BLE001 — tetap tertunda, dicoba lagi pada sapuan berikutnya
            log.warning("[doc_events] susulan belum berhasil: %s", exc)
            break
        _TERTUNDA.popleft()
        _JEDA["sampai"] = 0.0
        n += 1
    return n


async def kesehatan() -> Dict[str, Any]:
    """Untuk layar Kesehatan Konfigurasi: berapa yang gagal sejak server menyala, dan kapan kejadian terakhir tercatat."""
    await susulkan()
    try:
        akhir = await _koleksi().find_one({}, {"_id": 0, "at": 1}, sort=[("at", -1)]) or {}
    except Exception as exc:  # noqa: BLE001 — layar kesehatan tetap tampil saat koleksinya bermasalah
        log.warning("[doc_events] kesehatan tidak terbaca: %s", exc)
        akhir = {}
    return {"gagal": _CATATAN["gagal"], "tertunda": len(_TERTUNDA), "gagal_terakhir": _CATATAN["terakhir"],
            "sebab": _CATATAN["sebab"], "contoh": list(_CATATAN["contoh"]), "tercatat_terakhir": akhir.get("at", "")}


# ─── Jaring: dokumen baru + penulis status yang belum lewat pintu ───────────────────────────────────────────────────
#: Nama sumber daya di jejak audit → koleksi. Nama koleksi dan nama jenis dokumen dikenali tanpa ditulis di sini.
_NAMA_AUDIT: Dict[str, str] = {
    **{m["koleksi"]: m["koleksi"] for m in kamus.JENIS.values()}, **{k: m["koleksi"] for k, m in kamus.JENIS.items()},
    "wms_task": "wms_tasks", "order": "sales_orders", "sample": "md_samples", "crm_lead": "crm_leads",
    "hr_visit": "hr_visits", "cycle_count_session": "cycle_count_sessions", "amendment": "doc_amendments",
}


def sesudah_audit(entity_type: str, doc_id: str) -> None:
    """Dipanggil `dependencies.audit()`: periksa di latar apakah status dokumennya berpindah tanpa tercatat."""
    koleksi = _NAMA_AUDIT.get(str(entity_type or ""))
    if not koleksi or not doc_id:
        return
    try:
        asyncio.get_running_loop().create_task(_jaring(koleksi, str(doc_id)))
    except RuntimeError as exc:   # dipanggil skrip tanpa event loop
        log.debug("[doc_events] jaring dilewati: %s", exc)


async def _jaring(koleksi: str, doc_id: str) -> None:
    try:
        await asyncio.sleep(0.3)   # audit kadang ditulis sebelum statusnya (sama dengan giliran notifikasi)
        if not await selaraskan(koleksi, doc_id):   # tersentuh tanpa pindah status (mis. labdip ditolak, roll diambil)
            _kabari_pendengar(koleksi, doc_id)
    except Exception as exc:  # noqa: BLE001 — bekerja di latar; tidak ada yang menunggu hasilnya
        log.warning("[doc_events] jaring %s/%s gagal: %s", koleksi, doc_id, exc)


async def selaraskan(koleksi: str, doc_id: str) -> Optional[str]:
    """Catat status dokumen bila belum sama dengan kejadian terakhirnya. Dokumen lama yang belum punya kejadian dicatat
    sejak perpindahan berikutnya; riwayat sebelumnya dibaca dari `status_history`-nya."""
    dok = await db[koleksi].find_one({"id": doc_id}, {"_id": 0, "status_history": 1, "created_at": 1,
                                                      **{k: 1 for k in kamus.kolom_koleksi(koleksi)}})
    jenis = kamus.jenis_dari(koleksi, dok)
    if not dok or not jenis:
        return None
    kini = str(dok.get(kamus.JENIS[jenis]["field"]) or "")
    akhir = await _koleksi().find_one({"doc_type": jenis, "doc_id": doc_id},
                                      {"_id": 0, "status_ke": 1, "pic_id": 1, "due_at": 1}, sort=[("at", -1)])
    if akhir:
        if akhir["status_ke"] != kini:
            return await catat_kejadian(jenis, dok, "status", akhir["status_ke"], kini)
        p = kamus.pemegang(jenis, dok)   # status tetap: pekerjaannya berpindah tangan, atau tenggatnya diubah
        beda = "ditugaskan" if p["pic_id"] != akhir.get("pic_id") else "tenggat" if p["due_at"] != akhir.get("due_at") else ""
        return await catat_kejadian(jenis, dok, beda, kini, kini) if beda else None
    if _baru_saja(dok.get("created_at")):
        await _isi_pemegang(koleksi, jenis, dok)
        return await catat_kejadian(jenis, dok, "dibuat", "", kini)
    # Dokumen lama, kejadian pertama: status sebelumnya diambil dari riwayatnya sendiri bila perpindahannya baru saja.
    riwayat = [r for r in dok.get("status_history") or [] if isinstance(r, dict) and r.get("status")]
    if len(riwayat) > 1 and riwayat[-1]["status"] == kini and _baru_saja(riwayat[-1].get("timestamp")):
        return await catat_kejadian(jenis, dok, "status", riwayat[-2]["status"], kini, riwayat[-1].get("user"),
                                    catatan=riwayat[-1].get("note"))
    return None


async def _isi_pemegang(koleksi: str, jenis: str, dok: Dict[str, Any]) -> None:
    """Dokumen baru yang dipegang pembuatnya tetapi hanya menyimpan namanya (pesanan khusus, sample, SPK makloon): simpan
    id akunnya di `pic_id`, supaya pekerjaannya bisa ditemukan. Dokumen lama tidak disentuh."""
    pembuat = _aktor(None)["id"]
    if not pembuat or "created_by_id" not in kamus.JENIS[jenis]["pic"] or kamus.pemegang(jenis, dok)["pic_id"]:
        return
    r = await db[koleksi].update_one({"id": dok["id"], "pic_id": {"$in": [None, ""]}}, {"$set": {"pic_id": pembuat}})
    if r.modified_count:
        dok["pic_id"] = pembuat


def _berdekatan(a: Any, b: Any, detik: int = 60) -> bool:
    from datetime import datetime, timezone
    try:
        x, y = (datetime.fromisoformat(str(w).replace("Z", "+00:00")) for w in (a, b))
    except ValueError:
        return False
    x, y = (w if w.tzinfo else w.replace(tzinfo=timezone.utc) for w in (x, y))
    return abs((x - y).total_seconds()) <= detik


def _baru_saja(waktu: Any) -> bool:
    return _berdekatan(waktu, now_iso())


# ─── Linimasa satu dokumen ──────────────────────────────────────────────────────────────────────────────────────────
def _dari_riwayat(jenis: str, dok: Dict[str, Any], sebelum: str) -> List[Dict[str, Any]]:
    """Kejadian dari `status_history` dokumen untuk masa sebelum catatan `doc_events` pertamanya (tanpa disalin). Baris
    pertamanya disebut "dibuat" hanya bila waktunya memang waktu dokumen dibuat: sebagian riwayat baru mulai belakangan."""
    out: List[Dict[str, Any]] = []
    lalu = ""
    lahir = dok.get("created_at")
    for r in dok.get("status_history") or []:
        if not isinstance(r, dict) or not r.get("status"):
            continue
        waktu = str(r.get("timestamp") or r.get("at") or "")
        if sebelum and waktu >= sebelum:
            break
        ke = str(r["status"])
        if ke != lalu:
            awal = not out and (not lahir or _berdekatan(waktu, lahir))
            out.append({"at": waktu, "event": "dibuat" if awal else "status", "status_dari": lalu, "status_ke": ke,
                        "actor": {"id": "", "name": str(r.get("user") or r.get("actor") or "")},
                        "note": str(r.get("note") or r.get("reason") or "")})
        lalu = ke
    return out


async def linimasa(jenis: str, dok: Dict[str, Any], batas: int = 200) -> Dict[str, Any]:
    """Kejadian satu dokumen urut waktu + pemegang dan tenggatnya sekarang. Dokumen lama dilengkapi riwayatnya sendiri."""
    m = kamus.JENIS[jenis]
    baris = await _koleksi().find({"doc_type": jenis, "doc_id": dok["id"]}, {"_id": 0}).sort("at", -1).limit(batas).to_list(batas)
    baris.reverse()
    awal = _dari_riwayat(jenis, dok, baris[0]["at"] if baris else "")
    if awal and baris and awal[-1]["status_ke"] == baris[0]["status_ke"] and baris[0]["event"] == "status":
        awal.pop()   # perpindahan yang sama ditulis dua-duanya (riwayat dokumen sedetik lebih dulu)
    semua = awal + baris
    if dok.get("created_at") and not any(b["event"] == "dibuat" for b in semua):
        semua.insert(0, {"at": str(dok["created_at"]), "event": "dibuat", "status_dari": "",
                         "status_ke": semua[0]["status_dari"] if semua else str(dok.get(m["field"]) or ""),
                         "actor": {"id": "", "name": str(dok.get("created_by") or "")}, "note": ""})
    nama = await _nama_akun([b["actor"].get("name") or b["actor"].get("id") for b in semua])
    p = kamus.pemegang(jenis, dok)
    orang = await _nama_akun([p["pic_id"]])
    status = str(dok.get(m["field"]) or "")
    akhir = next((b.get("status_ke") for b in reversed(semua) if b.get("status_ke")), status)
    return {
        "doc_type": jenis, "jenis": m["label"], "doc_id": dok["id"], "doc_no": kamus.nomor(jenis, dok),
        "status": status, "status_label": kamus.label(jenis, status), "selesai": kamus.selesai(jenis, status),
        "terputus": akhir != status,   # dokumen lama: status terakhirnya berpindah sebelum kejadian dicatat
        "pemegang": {**p, "pic_name": orang.get(p["pic_id"], ""), "warehouse_name": await _nama_gudang(p["warehouse_id"])},
        "kejadian": [{"at": b["at"], "event": b["event"], "event_label": kamus.KEJADIAN.get(b["event"], b["event"]),
                      "status_dari": b.get("status_dari", ""), "status_ke": b.get("status_ke", ""),
                      "label_dari": kamus.label(jenis, b.get("status_dari")), "label_ke": kamus.label(jenis, b.get("status_ke")),
                      "actor_name": nama.get(b["actor"].get("name") or b["actor"].get("id"), b["actor"].get("name", "")),
                      "note": b.get("note", "")} for b in semua]}


async def _nama_akun(kunci: List[Any]) -> Dict[str, str]:
    """id atau email akun → nama. Dokumen lama menyimpan email di `created_by`; yang bukan akun tetap apa adanya."""
    cari = sorted({str(k) for k in kunci if k and ("@" in str(k) or str(k).startswith("user_") or str(k).startswith("usr_"))})
    if not cari:
        return {}
    out: Dict[str, str] = {}
    async for u in db.users.find({"$or": [{"id": {"$in": cari}}, {"email": {"$in": cari}}]},
                                 {"_id": 0, "id": 1, "email": 1, "name": 1}):
        out.update({str(u.get("id")): u.get("name", ""), str(u.get("email")): u.get("name", "")})
    return out


async def _nama_gudang(wid: str) -> str:
    if not wid:
        return ""
    w = await db.warehouses.find_one({"id": wid}, {"_id": 0, "name": 1}) or \
        await db.warehouse_sites.find_one({"id": wid}, {"_id": 0, "name": 1}) or {}
    return w.get("name", "")
