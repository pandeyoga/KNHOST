"""Catatan kejadian dokumen (`doc_events`, hanya-tambah) — G2-B.

Satu baris per kejadian: dokumen apa, dari status apa ke status apa, kapan, oleh siapa, dipegang siapa, dan tenggatnya.
Dipakai linimasa di jendela Jejak Dokumen dan menjadi bahan Kotak Kerja.

SIAPA YANG MENCATAT
1. `services/pintu_status.py` — pintu menulis status dokumen; mencatat status lama → baru pada tulisan yang sama.
2. `sesudah_audit()` — jaring untuk dokumen baru dan untuk status yang ditulis di luar pintu: bila status dokumen tidak sama
   dengan kejadian terakhirnya, selisihnya dicatat. Nama pelakunya hanya disebut bila riwayat dokumen atau auditnya menyebut
   perpindahan itu; tanpa bukti ditulis "tidak tercatat siapa" dan tandanya tetap ada. Orang yang kebetulan menyentuh
   dokumennya sekarang bukan bukti.

JANJI
* Tidak pernah menggagalkan atau menahan aksi utama: tidak melempar kesalahan, batas waktu `BATAS_DETIK`, dan sesudah satu
  kegagalan baris berikutnya langsung diantrekan selama `JEDA_DETIK` (aksi berikutnya tidak ikut menunggu).
* Kegagalannya terlihat: masuk log, tampil di Pengaturan › Kesehatan Konfigurasi, dan baris yang gagal dicoba lagi
  (`susulkan`, juga dari sapuan notifikasi tiap 5 menit). Antreannya disalin ke berkas (`_berkas_antrean`), jadi tidak hilang
  saat server mati; yang tidak tertampung dihitung di Kesehatan.
* Yang tetap hilang terlihat di linimasanya: kejadian yang tidak menyambung dengan kejadian sebelumnya bertanda `lubang`.
* Idempoten per dokumen + versi: `_id` diturunkan dari dokumen, versinya, dan perpindahannya, jadi permintaan yang terulang
  tidak menggandakan baris. Karena kuncinya `_id`, tidak perlu indeks unik tambahan.
* Tidak ada migrasi: dokumen lama menampilkan riwayat dari `status_history` miliknya (`linimasa`).
* Baris status hanya bila statusnya benar berpindah. Entri `status_history` lain (pemeriksaan, catatan, keputusan yang ikut
  disimpan di sana) tampil sebagai kejadian dengan namanya sendiri; satu aturan untuk semua jenis dokumen (`_riwayat_dokumen`).
* Kejadian yang tidak memindahkan status (pasokan berkurang, batas tahan diperpanjang, kejadian kiriman) hanya keterangan:
  tidak pernah dipakai untuk menilai apakah sebuah perpindahan tidak tercatat (`_kejadian_akhir`).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, Iterator, List, Optional, Tuple

from bson.errors import BSONError

import doc_status_registry as kamus
from core_utils import now_iso
from db import db

log = logging.getLogger("doc_events")

BATAS_DETIK = 2.0
JEDA_DETIK = 30.0
_JEDA = {"sampai": 0.0}
#: Baris yang gagal ditulis, menunggu disusulkan. Dibatasi supaya gangguan panjang tidak memenuhi memori; baris yang datang
#: saat antrean penuh dibuang dan dihitung (`dibuang`).
BATAS_ANTREAN = 5000
_TERTUNDA: Deque[Dict[str, Any]] = deque()
_CATATAN: Dict[str, Any] = {"gagal": 0, "dibuang": 0, "terakhir": "", "sebab": "", "contoh": deque(maxlen=5)}
#: Baris yang sedang disusulkan: sudah keluar dari antrean, belum tentu tertulis.
_DISUSULKAN: List[Dict[str, Any]] = []
#: Salinan antrean di disk: `dimuat` = sudah dibaca sejak server menyala, `berisi` = ada isinya.
_BERKAS: Dict[str, bool] = {"dimuat": False, "berisi": False}
#: Jumlah yang dibuang tetap dilaporkan selama ini walau server sudah dinyalakan ulang.
LAPOR_DIBUANG_HARI = 30
#: Dokumen yang status + kejadiannya sedang ditulis pintu: (koleksi, id) → jumlahnya; id "" = pintunya menulis banyak dokumen.
_SEDANG: Dict[Tuple[str, str], int] = {}
#: Jeda jaring audit sebelum memeriksa ulang bahwa sebuah perpindahan memang tidak dicatat siapa pun.
MANTAP_DETIK = 0.5
#: Pelaku yang memang tidak diketahui (berbeda dari kosong = pengguna permintaan yang sedang berjalan) + catatannya.
TAK_DIKENAL: Dict[str, str] = {"id": "", "name": ""}
TAK_TERCATAT = "tidak tercatat siapa"
_ATAS_NAMA: ContextVar[Optional[Dict[str, Any]]] = ContextVar("kn_kejadian_atas_nama", default=None)
#: Kejadian yang menyebut status dokumennya. Hanya ini yang dibandingkan dengan status dokumen sekarang.
PINDAH = ("dibuat", "status")
#: Kejadian tanpa status yang ikut mengubah tanggal kirim pesanannya: tenggat yang dicatatnya = tenggat pesanan sesudahnya.
UBAH_TENGGAT = ("rencana_kirim", "kirim_ditetapkan")
_TANGGAL = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TITIK = re.compile(r"([.!?])\.(?=\s|$)")   # alasan yang diketik sudah bertitik
KOLOM_PEMBUAT = ("created_by_id", "created_by_name", "created_by")
#: Isi barisnya sendiri yang tidak bisa disimpan (huruf rusak, bentuk aneh): tidak berguna dicoba lagi.
ISI_RUSAK = (ValueError, TypeError, OverflowError, BSONError)
#: Yang ingin tahu dokumen mana baru disentuh: `fn(koleksi, doc_id)`, sinkron dan cepat (kerjanya dijadwalkan sendiri).
#: Diisi saat server menyala (G8-B `tugas_otomatis.pasang`); kosong di uji unit lain.
PENDENGAR: List[Any] = []


def _koleksi():
    return db.doc_events


@contextmanager
def atas_nama(pelaku: Any) -> Iterator[None]:
    """Pekerjaan terhenti yang diteruskan (`services/niat`): kejadiannya atas nama yang memulainya, bukan yang menekan
    Lanjutkan. `pelaku` = dict akun atau nama; kosong = tidak mengubah apa pun."""
    isi = pelaku if isinstance(pelaku, dict) else {"name": str(pelaku or "")}
    tanda = _ATAS_NAMA.set(isi if isi.get("id") or isi.get("name") else _ATAS_NAMA.get())
    try:
        yield
    finally:
        _ATAS_NAMA.reset(tanda)


@contextmanager
def oleh_sistem(alasan: str = "") -> Iterator[None]:
    """Pekerjaan otomatis yang kebetulan berjalan di permintaan seseorang (tugas terjadwal yang ditekan "Jalankan sekarang",
    pesanan yang dilepas sendiri sesudah syaratnya beres): pelakunya Sistem, orangnya disebut sebagai pemicu."""
    with atas_nama({"name": "Sistem", "pemicu": _pemicu(), "alasan": alasan}):
        yield


def _pemicu() -> str:
    kini = _konteks()
    return str(kini.get("pemicu") or "") if _otomatis(kini) else str(kini.get("name") or "")


def nama_pelaku() -> str:
    """Nama yang sedang bekerja; "" = tidak ada (skrip, tugas terjadwal)."""
    return str(_konteks().get("name") or "")


def _otomatis(pelaku: Dict[str, Any]) -> bool:
    return not pelaku.get("id") and str(pelaku.get("name") or "").lower().startswith(("sistem", "system"))


def keterangan(aktor: Any, catatan: str = "") -> str:
    """Catatan kejadian yang sedang terjadi; tindakan Sistem ditambah siapa pemicunya, bila ada orangnya."""
    if not _otomatis(_aktor(aktor)):
        return catatan
    catatan, pemicu = catatan or str(_konteks().get("alasan") or ""), _pemicu()
    if not pemicu:
        return catatan
    return f"{catatan} (dipicu oleh {pemicu})" if catatan else f"Dipicu oleh {pemicu}"


def _konteks() -> Dict[str, Any]:
    from request_context import get_actor
    return _ATAS_NAMA.get() or get_actor() or {}


def _aktor(aktor: Any) -> Dict[str, str]:
    """`aktor` boleh dict akun, nama, atau kosong (= pengguna permintaan yang sedang berjalan; tanpa itu = Sistem)."""
    if aktor is TAK_DIKENAL:
        return dict(TAK_DIKENAL)
    kini = _konteks()
    if isinstance(aktor, dict) and (aktor.get("id") or aktor.get("name")):
        return {"id": str(aktor.get("id") or ""), "name": str(aktor.get("name") or aktor.get("email") or "")}
    nama = str(aktor or "") if not isinstance(aktor, dict) else ""
    if not nama or nama in (kini.get("name"), kini.get("email")):
        if kini:
            return {"id": str(kini.get("id") or ""), "name": str(kini.get("name") or nama)}
    return {"id": "", "name": "Sistem" if nama.lower() in ("", "system") else nama}


def _baris(jenis: str, dok: Dict[str, Any], kejadian: str, dari: Any, ke: Any, aktor: Any, pic_id: Optional[str],
           tenggat: Optional[str], catatan: Optional[str], waktu: Optional[str] = None) -> Dict[str, Any]:
    p, kini = kamus.pemegang(jenis, dok), now_iso()
    versi = "" if kejadian == "dibuat" else str(dok.get("updated_at") or dok.get("version") or kini)   # dibuat sekali saja
    kunci = "|".join([jenis, str(dok.get("id") or ""), versi, kejadian, str(dari or ""), str(ke or "")])
    kid = "evt_" + hashlib.sha256(kunci.encode()).hexdigest()[:24]
    return {"_id": kid, "id": kid, "at": waktu or kini, "entity_id": dok.get("entity_id") or "",
            "warehouse_id": p["warehouse_id"], "customer_id": str(dok.get("customer_id") or ""),
            "doc_type": jenis, "doc_id": str(dok.get("id") or ""), "doc_no": kamus.nomor(jenis, dok), "event": kejadian,
            "status_dari": str(dari or ""), "status_ke": str(ke or ""), "actor": _aktor(aktor),
            "pic_id": p["pic_id"] if pic_id is None else str(pic_id),
            "due_at": p["due_at"] if tenggat is None else str(tenggat), "note": str(catatan or "")[:500]}


async def _tulis(baris: Dict[str, Any]) -> None:
    await asyncio.wait_for(_koleksi().update_one({"_id": baris["_id"]}, {"$setOnInsert": baris}, upsert=True), BATAS_DETIK)


async def catat_kejadian(jenis_dokumen: str, dokumen: Dict[str, Any], kejadian: str, dari: Any = "", ke: Any = "",
                         aktor: Any = None, pic_id: Optional[str] = None, tenggat: Optional[str] = None,
                         catatan: Optional[str] = None, waktu: Optional[str] = None) -> Optional[str]:
    """Catat satu kejadian → id-nya; None = tidak dicatat (jenis tak dikenal, status tidak berubah, atau gagal).

    `dokumen` = isi dokumen SESUDAH kejadian (cukup kolom `kamus.kolom(jenis)`). `pic_id`/`tenggat` kosong = diambil dari
    kolom dokumennya sendiri. `waktu` kosong = sekarang."""
    baris: Dict[str, Any] = {}
    try:
        if jenis_dokumen not in kamus.JENIS or not (dokumen or {}).get("id"):
            return None
        if kejadian == "status" and str(dari or "") == str(ke or ""):
            return None
        baris = _baris(jenis_dokumen, dokumen, kejadian, dari, ke, aktor, pic_id, tenggat, catatan, waktu)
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
    """Antrekan baris yang gagal dan laporkan. Dipanggil di tengah aksi pengguna, jadi tidak pernah melempar."""
    try:
        _antrekan(baris, exc)
    except Exception as lain:  # noqa: BLE001
        log.error("[doc_events] kejadian %s tidak bisa diantrekan: %s", ascii(baris.get("doc_id")), lain)


def _antrekan(baris: Dict[str, Any], exc: BaseException) -> None:
    sebab = str(exc) or type(exc).__name__
    _muat_berkas()   # antrean sebelum server menyala dibaca dulu, supaya salinannya tidak terhitung dua kali
    _CATATAN["gagal"] += 1
    rusak = isinstance(exc, ISI_RUSAK)
    if not rusak and time.monotonic() >= _JEDA["sampai"]:
        _JEDA["sampai"] = time.monotonic() + JEDA_DETIK
    _CATATAN.update(terakhir=now_iso(), sebab=_bersih(sebab)[:200])
    _CATATAN["contoh"].append(_sebutan(baris))
    nasib = "menunggu disusulkan"
    if not rusak and baris.get("_id") and len(_TERTUNDA) < BATAS_ANTREAN:
        _TERTUNDA.append(baris)
        _salin_ke_berkas(baris)
    else:
        nasib = "DIBUANG"
        _hitung_dibuang()
    log.error("[doc_events] kejadian %s %s (%s → %s) belum tercatat, %s: %s", baris.get("doc_type"), baris.get("doc_id"),
              baris.get("status_dari", ""), baris.get("status_ke", ""), nasib, sebab)


def _hitung_dibuang() -> None:
    _CATATAN["dibuang"] += 1
    _salin_ke_berkas({"dibuang": 1, "at": now_iso()})


def _bersih(teks: str) -> str:
    """Huruf rusak diganti tanda tanya, supaya layar Kesehatan tetap terbuka."""
    return teks.encode("utf-8", "replace").decode("utf-8")


def _sebutan(baris: Dict[str, Any]) -> str:
    return _bersih(f"{kamus.JENIS.get(baris.get('doc_type'), {}).get('label', baris.get('doc_type'))} "
                   f"{baris.get('doc_no') or baris.get('doc_id')}")


# ─── Salinan antrean di disk ────────────────────────────────────────────────────────────────────────────────────────
def _berkas_antrean() -> Path:
    from services.storage_service import STORAGE_DIR   # satu-satunya folder yang bertahan saat server diganti
    return STORAGE_DIR / "antrean" / f"doc_events_{db.name}.jsonl"


def _salin_ke_berkas(isi: Dict[str, Any]) -> None:
    try:
        berkas = _berkas_antrean()
        berkas.parent.mkdir(parents=True, exist_ok=True)
        with berkas.open("a", encoding="utf-8") as f:
            f.write(json.dumps(isi, default=str) + "\n")   # huruf rusak pun tersimpan: selain ASCII ditulis sebagai kode
        _BERKAS["berisi"] = True
    except Exception as exc:  # noqa: BLE001 — disk atau isinya bermasalah: antreannya tinggal di memori
        log.warning("[doc_events] antrean tidak tersalin ke disk: %s", exc)


def _muat_berkas() -> None:
    """Sekali sejak server menyala: baca antrean yang ditinggalkan server sebelumnya. Baris yang sama tidak menggandakan
    kejadian (`_id` tetap); baris yang terpotong karena server mati saat menulis, atau isinya aneh, dilewati."""
    if _BERKAS["dimuat"]:
        return
    _BERKAS["dimuat"] = True
    try:
        teks = _berkas_antrean().read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return
    except Exception as exc:  # noqa: BLE001 — berkasnya tidak terbaca: mulai dari antrean kosong
        log.warning("[doc_events] antrean di disk tidak terbaca: %s", exc)
        return
    _BERKAS["berisi"] = True
    ada = {b["_id"] for b in _TERTUNDA}
    for satu in teks.splitlines():
        try:
            _muat_baris(json.loads(satu), ada)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
            log.warning("[doc_events] satu baris antrean di disk dilewati: %s", exc)
    if _TERTUNDA:
        log.warning("[doc_events] %s kejadian dari sebelum server menyala menunggu disusulkan", len(_TERTUNDA))


def _muat_baris(isi: Dict[str, Any], ada: set) -> None:
    if isi.get("dibuang"):
        if _berdekatan(isi.get("at"), now_iso(), LAPOR_DIBUANG_HARI * 86400):
            _CATATAN["dibuang"] += int(isi["dibuang"])
            _CATATAN["terakhir"] = max(_CATATAN["terakhir"], str(isi["at"]))
    elif all(isinstance(isi.get(k), str) for k in ("_id", "doc_type", "doc_id", "at")) and isi["doc_type"] in kamus.JENIS \
            and isi["_id"] not in ada:
        ada.add(isi["_id"])
        _TERTUNDA.append(isi)
        _CATATAN["gagal"] += 1
        _CATATAN["terakhir"] = max(_CATATAN["terakhir"], isi["at"])
        _CATATAN["contoh"].append(_sebutan(isi))


def _rapikan_berkas() -> None:
    """Antrean sudah tertulis semua: berkasnya dihapus, kecuali hitungan yang dibuang."""
    if not _BERKAS["berisi"] or _TERTUNDA or _DISUSULKAN:
        return
    try:
        if _CATATAN["dibuang"]:
            _berkas_antrean().write_text(json.dumps({"dibuang": _CATATAN["dibuang"], "at": _CATATAN["terakhir"]}) + "\n",
                                         encoding="utf-8")
        else:
            _berkas_antrean().unlink(missing_ok=True)
        _BERKAS["berisi"] = False
    except Exception as exc:  # noqa: BLE001
        log.warning("[doc_events] antrean di disk belum terhapus: %s", exc)


async def susulkan() -> int:
    """Tulis ulang baris yang tadi gagal → jumlah yang berhasil. Berhenti pada kegagalan pertama (gangguan belum selesai).
    Aman dijalankan bersamaan: tiap baris diambil dulu dari antrean, dan dikembalikan bila tidak jadi tertulis. Baris yang isinya
    sendiri tidak bisa disimpan (huruf rusak) dibuang dan dihitung, supaya tidak menahan yang di belakangnya."""
    _muat_berkas()
    n = 0
    while _TERTUNDA:
        baris = _TERTUNDA.popleft()
        _DISUSULKAN.append(baris)
        try:
            await _tulis(baris)
        except ISI_RUSAK as exc:
            log.error("[doc_events] kejadian %s DIBUANG, isinya tidak bisa disimpan: %s", ascii(baris.get("doc_id")), exc)
            _hitung_dibuang()
            continue
        except BaseException as exc:  # noqa: BLE001 — tetap tertunda, dicoba lagi pada sapuan berikutnya
            _TERTUNDA.appendleft(baris)
            if not isinstance(exc, Exception):   # sapuannya dihentikan (server dimatikan)
                raise
            log.warning("[doc_events] susulan belum berhasil: %s", exc)
            break
        finally:
            _DISUSULKAN.remove(baris)
        _JEDA["sampai"] = 0.0
        n += 1
    _rapikan_berkas()
    return n


async def kesehatan() -> Dict[str, Any]:
    """Untuk layar Kesehatan Konfigurasi: berapa yang gagal, menunggu disusulkan, dan dibuang, dan kapan kejadian terakhir
    tercatat. Antrean yang ditinggalkan server sebelumnya ikut terhitung."""
    await susulkan()
    try:
        akhir = await _koleksi().find_one({}, {"_id": 0, "at": 1}, sort=[("at", -1)]) or {}
    except Exception as exc:  # noqa: BLE001 — layar kesehatan tetap tampil saat koleksinya bermasalah
        log.warning("[doc_events] kesehatan tidak terbaca: %s", exc)
        akhir = {}
    return {"gagal": _CATATAN["gagal"], "tertunda": len(_TERTUNDA), "dibuang": _CATATAN["dibuang"],
            "gagal_terakhir": _CATATAN["terakhir"], "sebab": _CATATAN["sebab"],
            "contoh": list(_CATATAN["contoh"]), "tercatat_terakhir": akhir.get("at", "")}


# ─── Jaring: dokumen baru + penulis status yang belum lewat pintu ───────────────────────────────────────────────────
#: Nama sumber daya di jejak audit → koleksi. Nama koleksi dan nama jenis dokumen dikenali tanpa ditulis di sini.
_NAMA_AUDIT: Dict[str, str] = {
    **{m["koleksi"]: m["koleksi"] for m in kamus.JENIS.values()}, **{k: m["koleksi"] for k, m in kamus.JENIS.items()},
    "wms_task": "wms_tasks", "order": "sales_orders", "sample": "md_samples", "crm_lead": "crm_leads",
    "hr_visit": "hr_visits", "cycle_count_session": "cycle_count_sessions", "amendment": "doc_amendments",
}


async def catat_dibuat(koleksi: str, dokumen: Dict[str, Any], aktor: Any = None) -> Optional[str]:
    """Dipanggil tepat sesudah dokumen disimpan: untuk surat yang lahir langsung berstatus akhir (tidak ada perpindahan yang
    mencatatnya nanti) dan yang pembuatnya bukan nama di `created_by`. Aman diulang."""
    jenis = kamus.jenis_dari(koleksi, dokumen)
    ke = dokumen.get(kamus.JENIS[jenis]["field"]) if jenis else ""
    return await catat_kejadian(jenis, dokumen, "dibuat", "", ke, aktor, waktu=_iso(dokumen.get("created_at")))


async def catat_tingkat(koleksi: str, dokumen: Dict[str, Any], tingkat: Dict[str, Any], berikut: Dict[str, Any],
                        aktor: Any) -> None:
    """Satu tingkat persetujuan disetujui; statusnya tetap menunggu tingkat berikutnya."""
    jenis = kamus.jenis_dari(koleksi, dokumen)
    kini = dokumen.get(kamus.JENIS[jenis]["field"])
    nama = f" ({tingkat['label']})" if tingkat.get("label") else ""
    await catat_kejadian(jenis, dokumen, "disetujui_tingkat", kini, kini, aktor, catatan=(
        f"Tingkat {tingkat.get('level')}{nama}. Berikutnya {berikut.get('label') or 'tingkat ' + str(berikut.get('level'))}"))


async def catat_tenggat(koleksi: str, lama: Dict[str, Any], baru: Dict[str, Any], aktor: Any, catatan: str = "",
                        pindah: bool = False) -> None:
    """Tanggal atau pemegang dokumen diganti: dicatat oleh yang mengubahnya. `pindah` = statusnya ikut berpindah pada tulisan
    yang sama: pemegang dan tanggal pertama sudah bagian dari perpindahan itu, jadi yang dicatat hanya tanggal lama → baru."""
    jenis = kamus.jenis_dari(koleksi, baru)
    if not jenis:
        return
    a, b, kini = kamus.pemegang(jenis, lama), kamus.pemegang(jenis, baru), baru.get(kamus.JENIS[jenis]["field"])
    if a["pic_id"] != b["pic_id"] and not pindah:
        await catat_kejadian(jenis, baru, "ditugaskan", kini, kini, aktor, catatan=catatan)
    if a["due_at"] != b["due_at"] and (a["due_at"] or not pindah):
        await catat_kejadian(jenis, baru, "tenggat", kini, kini, aktor, catatan=" ".join(
            x for x in (_dari_ke(a["due_at"], b["due_at"]), catatan) if x))


def _dari_ke(lama: str, baru: str) -> str:
    return _tanggal_harian(f"{lama[:10] or 'Belum ada tanggal'} menjadi {baru[:10] or 'tanpa tanggal'}.")


def _tanggal_harian(teks: str) -> str:
    """2026-12-25 → 25 Des 2026."""
    from services.digest_service import _fmt_tanggal
    return _TANGGAL.sub(lambda m: _fmt_tanggal(m[0]), teks)


async def catat_di_pesanan(order_id: str, kejadian: str, kunci: str, catatan: str, aktor: Any = None,
                           waktu: Optional[str] = None) -> None:
    """Kejadian kiriman (rencana, perjalanan, surat jalan, ongkir) di riwayat pesanannya, tanpa status. `kunci` = tanda tetap
    kejadian itu, mis. nomor surat jalannya: langkah yang diulang atau diteruskan tidak menulis dua kali."""
    try:
        order = await asyncio.wait_for(db.sales_orders.find_one({"id": order_id}, {
            "_id": 0, **{k: 1 for k in kamus.kolom("sales_order")}}), BATAS_DETIK)
    except Exception as exc:  # noqa: BLE001 — aksinya sudah terjadi: tetap dicatat, hanya tanpa pemegang dan tanggalnya
        log.warning("[doc_events] pesanan %s tidak terbaca untuk mencatat %s: %s", order_id, kejadian, exc)
        order = {"id": order_id}
    if order:
        await catat_kejadian("sales_order", {**order, "updated_at": kunci}, kejadian, aktor=aktor,
                             catatan=_TITIK.sub(r"\1", _tanggal_harian(catatan)), waktu=_iso(waktu))


def sesudah_audit(entity_type: str, doc_id: str, sebelum: Any = None, sesudah: Any = None, pelaku: str = "") -> None:
    """Dipanggil `dependencies.audit()`: periksa di latar apakah status dokumennya berpindah tanpa tercatat. Isi auditnya
    dibawa sebagai bukti (`_selisih`)."""
    koleksi = _NAMA_AUDIT.get(str(entity_type or ""))
    if not koleksi or not doc_id:
        return
    try:
        asyncio.get_running_loop().create_task(_jaring(koleksi, str(doc_id), {
            "before": sebelum, "after": sesudah, "actor": pelaku}))
    except RuntimeError as exc:   # dipanggil skrip tanpa event loop
        log.debug("[doc_events] jaring dilewati: %s", exc)


@contextmanager
def sedang_ditulis(koleksi: str, saring: Dict[str, Any]) -> Iterator[None]:
    """Dipakai `pintu_status` dari sebelum status ditulis sampai kejadiannya tercatat (atau masuk antrean), dan oleh yang mengganti tanggal atau
    pemegang di luar pintu lalu mencatatnya sendiri (`catat_tenggat`, `UBAH_TENGGAT`): jaring audit menunggu, berapa pun lambatnya mesinnya."""
    i = saring.get("id")
    kunci = (koleksi, i if isinstance(i, str) else "")
    _SEDANG[kunci] = _SEDANG.get(kunci, 0) + 1
    try:
        yield
    finally:
        _SEDANG[kunci] -= 1
        if not _SEDANG[kunci]:
            del _SEDANG[kunci]


async def _jaring(koleksi: str, doc_id: str, audit: Optional[Dict[str, Any]] = None) -> None:
    try:
        await asyncio.sleep(0.3)   # audit kadang ditulis sebelum statusnya (sama dengan giliran notifikasi)
        if not await selaraskan(koleksi, doc_id, audit):   # tersentuh tanpa pindah status (mis. labdip ditolak, roll diambil)
            _kabari_pendengar(koleksi, doc_id)
    except Exception as exc:  # noqa: BLE001 — bekerja di latar; tidak ada yang menunggu hasilnya
        log.warning("[doc_events] jaring %s/%s gagal: %s", koleksi, doc_id, exc)


async def selaraskan(koleksi: str, doc_id: str, audit: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Catat status dokumen bila belum sama dengan kejadian terakhirnya. Dokumen lama yang belum punya kejadian dicatat
    sejak perpindahan berikutnya; riwayat sebelumnya dibaca dari `status_history`-nya. `audit` = {before, after, actor} dari
    jejak audit yang memanggilnya.

    Orang lain bisa memindahkan dokumen yang sama selagi ini berjalan. Karena itu kejadian dibaca SEBELUM dokumennya, lalu
    dibaca lagi sesudah tidak ada tulisan pintu yang berjalan; selisihnya dicatat hanya bila tetap tidak ada yang
    mencatatnya."""
    tercatat = None
    for _ in range(8):
        akhir = await _kejadian_akhir(koleksi, doc_id)
        dok = await db[koleksi].find_one({"id": doc_id}, {"_id": 0, "status_history": 1, "created_at": 1, **{
            k: 1 for k in (*KOLOM_PEMBUAT, *kamus.kolom_koleksi(koleksi))}})
        beda = _selisih(koleksi, dok, akhir, audit or {})
        if not beda:
            return tercatat
        if any(b.get("doc_id") == doc_id for b in _TERTUNDA):   # sudah dicatat, hanya belum tertulis
            await susulkan()
        await asyncio.sleep(MANTAP_DETIK)
        if (koleksi, doc_id) in _SEDANG or (koleksi, "") in _SEDANG or \
                any(b.get("doc_id") == doc_id for b in (*_TERTUNDA, *_DISUSULKAN)):
            continue
        if ((await _kejadian_akhir(koleksi, doc_id)) or {}).get("id") != (akhir or {}).get("id"):
            continue   # sudah tercatat: bandingkan lagi dari awal
        jenis = kamus.jenis_dari(koleksi, dok)
        if beda["kejadian"] == "dibuat":
            await _isi_pemegang(koleksi, jenis, dok, beda["aktor"])
        baru = await catat_kejadian(jenis, dok, **beda)
        if not baru:
            return tercatat
        tercatat = baru   # riwayat dokumennya bisa menyebut lebih dari satu perpindahan: bandingkan lagi
    return tercatat   # dokumennya terus bergerak; perpindahan berikutnya memeriksanya lagi


async def _kejadian_akhir(koleksi: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """Keadaan dokumen menurut catatannya: status dari perpindahan terakhir, pemegang dan tenggat dari kejadian terakhir yang
    membawanya. Kejadian tanpa perpindahan status tidak ikut, berapa pun banyaknya."""
    async def akhir(saring: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        baris = await _koleksi().find({"doc_type": {"$in": kamus.KOLEKSI.get(koleksi, [])}, "doc_id": doc_id, **saring}, {
            "_id": 0, "id": 1, "at": 1, "event": 1, "status_dari": 1, "status_ke": 1, "pic_id": 1, "due_at": 1}).sort(
            "at", -1).limit(10).to_list(10)
        return _urutkan(baris[::-1])[-1] if baris else None

    pindah = await akhir({"event": {"$in": list(PINDAH)}})
    if not pindah:
        return None
    pegang = await akhir({"$or": [{"event": {"$in": [*PINDAH, *UBAH_TENGGAT]}}, {"status_ke": {"$nin": ["", None]}}]}) or pindah
    return {**pindah, "id": f"{pindah['id']}|{pegang['id']}", "pic_id": pegang.get("pic_id"), "due_at": pegang.get("due_at")}


def _selisih(koleksi: str, dok: Optional[Dict[str, Any]], akhir: Optional[Dict[str, Any]],
             audit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kejadian berikutnya yang belum tercatat (isian `catat_kejadian`); None = catatannya sudah sama dengan dokumennya.

    Pelakunya berasal dari riwayat dokumen, dari audit yang menyebut perpindahannya, atau tidak diketahui. Yang tidak
    diketahui ditulis tanpa status asal, jadi tetap bertanda `lubang` di linimasa."""
    jenis = kamus.jenis_dari(koleksi, dok)
    if not dok or not jenis:
        return None
    m, pindah = kamus.JENIS[jenis], _perpindahan(jenis, dok)
    kini = str(dok.get(m["field"]) or "")
    if not akhir:
        if _baru_saja(dok.get("created_at")):
            return {"kejadian": "dibuat", "ke": _status_awal(jenis, dok), "aktor": _pembuat(dok), "waktu": _iso(dok["created_at"])}
        # Dokumen lama, kejadian pertama: dicatat bila riwayatnya sendiri menyebut perpindahan yang baru saja terjadi.
        t = pindah[-1] if pindah and pindah[-1]["dari"] and pindah[-1]["ke"] == kini and _baru_saja(pindah[-1]["waktu"]) else None
        return _dari_perpindahan(t, t["dari"]) if t else None
    if akhir["status_ke"] != kini:
        t = _sesudah_kejadian(pindah, akhir, kini)
        if t:
            return _dari_perpindahan(t, akhir["status_ke"] or t["dari"])
        lama, baru = (audit.get(k) if isinstance(audit.get(k), dict) else {} for k in ("before", "after"))
        dari = str(lama.get(m["field"]) or "")
        if dari and dari != kini and str(baru.get(m["field"]) or "") == kini and audit.get("actor"):
            return {"kejadian": "status", "dari": dari, "ke": kini, "aktor": audit["actor"]}
        return {"kejadian": "status", "dari": "", "ke": kini, "aktor": TAK_DIKENAL, "catatan": TAK_TERCATAT}
    p = kamus.pemegang(jenis, dok)   # status tetap: pekerjaannya berpindah tangan, atau tenggatnya diubah
    for beda, kolom, tetap in (("ditugaskan", m["pic"], p["pic_id"] == (akhir.get("pic_id") or "")),
                               ("tenggat", m["tenggat"], p["due_at"] == (akhir.get("due_at") or ""))):
        if not tetap:
            isi = audit.get("after")   # rincian yang menyebut kolomnya = bukti; dokumen utuh (ber-`id`) bukan
            tahu = isinstance(isi, dict) and "id" not in isi and any(k in isi for k in kolom) and audit.get("actor")
            return {"kejadian": beda, "dari": kini, "ke": kini, "aktor": tahu or TAK_DIKENAL,
                    "catatan": "" if tahu else TAK_TERCATAT}
    return None


def _dari_perpindahan(t: Dict[str, str], dari: str) -> Dict[str, Any]:
    return {"kejadian": "status", "dari": dari, "ke": t["ke"], "aktor": t["pelaku"] or TAK_DIKENAL, "waktu": _iso(t["waktu"]),
            "catatan": t["catatan"] or ("" if t["pelaku"] else TAK_TERCATAT)}


def _riwayat_dokumen(jenis: str, dok: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Isi `status_history` dokumennya, urut. `pindah` = statusnya benar berpindah: berbeda dari status yang sudah diketahui
    sebelumnya, dan bukan langkah di luar status (`stage`: siapa pun boleh memeriksa pesanan tanpa memindahkannya). Selain itu
    kejadian; `ke` = status dokumennya waktu itu, bila disebut."""
    dikenal, out, lalu = kamus.JENIS[jenis]["status"], [], ""
    for r in dok.get("status_history") or []:
        if not isinstance(r, dict) or not r.get("status"):
            continue
        ke, langkah, aksi = str(r["status"]), str(r.get("stage") or ""), str(r.get("action") or "")
        dari = str(r.get("from") or "") or lalu
        asing = ke if langkah and ke not in dikenal else ""   # keputusan yang disimpan di kolom status, mis. cara pemenuhan
        out.append({"pindah": not langkah and ke != dari, "dari": dari, "ke": "" if asing else ke, "aksi": langkah or aksi,
                    "nama": next((n for n in (asing, langkah, aksi) if n in kamus.KEJADIAN and n not in PINDAH), asing or langkah or "catatan"),
                    "waktu": str(r.get("timestamp") or r.get("at") or ""), "pelaku": str(r.get("user") or r.get("actor") or ""),
                    "catatan": str(r.get("note") or r.get("reason") or "")})
        lalu = out[-1]["ke"] or lalu
    return out


def _perpindahan(jenis: str, dok: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Perpindahan yang disebut `status_history` dokumennya sendiri, urut."""
    return [r for r in _riwayat_dokumen(jenis, dok) if r["pindah"]]


def _sesudah_kejadian(pindah: List[Dict[str, str]], akhir: Dict[str, Any], kini: str) -> Optional[Dict[str, str]]:
    """Perpindahan pertama sesudah kejadian terakhir menurut riwayat dokumennya; None bila riwayat itu tidak sampai ke status
    sekarang."""
    batas, hasil = _detik(akhir.get("at")), None
    if not pindah or pindah[-1]["ke"] != kini or batas is None:
        return None
    for t in reversed(pindah):
        w = _detik(t["waktu"])
        if w is None or w <= batas or t["ke"] == akhir["status_ke"]:
            break
        hasil = t
    return hasil


def _saat_dibuat(dok: Dict[str, Any], awal: Dict[str, str], pembuat: set) -> bool:
    """True bila baris pertama riwayatnya (`awal`) memang pembuatan dokumennya. Sebagian riwayat baru dimulai dari keputusan
    pertama, kadang hanya beberapa detik sesudah dibuat."""
    lahir = dok.get("created_at")
    if awal["dari"] or (lahir and not _berdekatan(awal["waktu"], lahir)):
        return False
    if awal["aksi"] or awal["ke"] == "draft":
        return awal["aksi"] in ("", "create")
    return not lahir or (_berdekatan(awal["waktu"], lahir, 5) and (not pembuat or not awal["pelaku"] or awal["pelaku"] in pembuat))


def _belum_diubah(dok: Dict[str, Any]) -> bool:
    return not dok.get("updated_at") or _berdekatan(dok["updated_at"], dok.get("created_at"), 5)


def _status_awal(jenis: str, dok: Dict[str, Any]) -> str:
    """Status saat dokumen dibuat; "" bila tidak diketahui (dokumennya sudah diubah lagi sesudah dibuat)."""
    if kamus.JENIS[jenis]["lahir"]:
        return kamus.JENIS[jenis]["lahir"]
    pindah, kini = _perpindahan(jenis, dok), str(dok.get(kamus.JENIS[jenis]["field"]) or "")
    if pindah:
        return pindah[0]["ke"] if _saat_dibuat(dok, pindah[0], _sebutan_pembuat(dok)) else ""
    return kini if kini == "draft" or _belum_diubah(dok) else ""


def _pelaku_kini() -> set:
    kini = _konteks()
    return {str(kini[k]) for k in ("id", "name", "email") if kini.get(k)}


def _sebutan_pembuat(dok: Dict[str, Any]) -> set:
    """Id, nama, atau email pembuat yang tersimpan di dokumennya; bila ia pengguna yang sedang bekerja, ketiganya."""
    lahir, kini = {str(dok[k]) for k in KOLOM_PEMBUAT if dok.get(k)}, _pelaku_kini()
    return lahir | kini if lahir & kini else lahir


def _pembuat(dok: Dict[str, Any]) -> Any:
    """Pembuat menurut dokumennya; tanpa itu = pengguna yang sedang bekerja, hanya bila dokumennya belum diubah siapa pun."""
    lahir = _sebutan_pembuat(dok)
    if not lahir:
        return None if _belum_diubah(dok) else TAK_DIKENAL
    return None if lahir & _pelaku_kini() else _pembuat_tersimpan(dok)


def _pembuat_tersimpan(dok: Dict[str, Any]) -> Dict[str, str]:
    i, nama = str(dok.get("created_by_id") or ""), str(dok.get("created_by_name") or dok.get("created_by") or "")
    return {"id": nama, "name": ""} if not i and nama.startswith(("user_", "usr_")) else {"id": i, "name": nama}


async def _isi_pemegang(koleksi: str, jenis: str, dok: Dict[str, Any], pelaku: Any) -> None:
    """Dokumen baru yang dipegang pembuatnya tetapi hanya menyimpan namanya (pesanan khusus, sample, SPK makloon): simpan
    id akunnya di `pic_id`, supaya pekerjaannya bisa ditemukan. Dokumen lama tidak disentuh."""
    pembuat = _aktor(pelaku)["id"]
    if not pembuat or "created_by_id" not in kamus.JENIS[jenis]["pic"] or kamus.pemegang(jenis, dok)["pic_id"]:
        return
    r = await db[koleksi].update_one({"id": dok["id"], "pic_id": {"$in": [None, ""]}}, {"$set": {"pic_id": pembuat}})
    if r.modified_count:
        dok["pic_id"] = pembuat


def _waktu(teks: Any) -> Optional[datetime]:
    try:
        w = datetime.fromisoformat(str(teks).replace("Z", "+00:00"))
    except ValueError:
        return None
    return w if w.tzinfo else w.replace(tzinfo=timezone.utc)


def _detik(waktu: Any) -> Optional[float]:
    w = _waktu(waktu)
    return w and w.timestamp()


def _iso(waktu: Any) -> Optional[str]:
    """Waktu dalam bentuk `now_iso()` supaya urut dengan kejadian lain; None bila tidak terbaca."""
    w = _waktu(waktu)
    return w and w.astimezone(timezone.utc).isoformat()


def _berdekatan(a: Any, b: Any, detik: float = 60) -> bool:
    x, y = _detik(a), _detik(b)
    return x is not None and y is not None and abs(x - y) <= detik


def _baru_saja(waktu: Any) -> bool:
    return _berdekatan(waktu, now_iso())


def _berstatus(b: Dict[str, Any]) -> bool:
    return bool(b.get("status_dari") or b.get("status_ke")) or b["event"] in PINDAH


def _urutkan(baris: List[Dict[str, Any]], detik: float = 2) -> List[Dict[str, Any]]:
    """Kejadian urut waktu (`baris`) dirapikan menurut rantainya: dua perpindahan yang hampir bersamaan bisa tercatat
    bertukar sepersekian detik. Hanya kejadian yang berjarak paling jauh `detik` yang boleh bertukar tempat. Yang tidak
    menyebut status tidak ikut dirantai: letaknya menurut waktunya."""
    sisa, out = [b for b in baris if _berstatus(b)], []
    while sisa:
        dekat = 1
        while dekat < len(sisa) and _berdekatan(sisa[0].get("at"), sisa[dekat].get("at"), detik):
            dekat += 1
        i = 0
        if out:
            lalu = out[-1].get("status_ke")
            if sisa[0].get("status_dari") != lalu:
                i = next((j for j in range(1, dekat) if sisa[j].get("status_dari") == lalu), 0)
        elif dekat > 1 and sisa[0].get("status_ke") != sisa[1].get("status_dari"):
            awal = [j for j in range(dekat) if sisa[j].get("status_dari") not in
                    {sisa[k].get("status_ke") for k in range(dekat) if k != j}]
            i = awal[0] if len(awal) == 1 else 0
        out.append(sisa.pop(i))
    for b in baris:
        if not _berstatus(b):
            _sisipkan(out, b)
    return out


def _sisipkan(semua: List[Dict[str, Any]], b: Dict[str, Any]) -> None:
    """Kejadian tanpa status di tempatnya menurut waktu, tanpa menggeser urutan yang lain."""
    semua.insert(max((n + 1 for n, x in enumerate(semua) if (_detik(x.get("at")) or 0) <= (_detik(b.get("at")) or 0)), default=0), b)


# ─── Linimasa satu dokumen ──────────────────────────────────────────────────────────────────────────────────────────
def _dari_riwayat(jenis: str, dok: Dict[str, Any], sebelum: str, pembuat: set) -> List[Dict[str, Any]]:
    """Perpindahan dari `status_history` dokumen untuk masa sebelum catatan `doc_events` pertamanya (tanpa disalin)."""
    out: List[Dict[str, Any]] = []
    for t in _perpindahan(jenis, dok):
        if sebelum and t["waktu"] >= sebelum:
            break
        awal = not out and _saat_dibuat(dok, t, pembuat)
        out.append({"at": t["waktu"], "event": "dibuat" if awal else "status", "status_dari": t["dari"], "status_ke": t["ke"],
                    "actor": {"id": "", "name": t["pelaku"]}, "note": t["catatan"]})
    return out


def _kejadian_riwayat(jenis: str, dok: Dict[str, Any], tercatat: List[Dict[str, Any]], nama: Dict[str, str]) -> List[Dict[str, Any]]:
    """Entri `status_history` yang bukan perpindahan, sepanjang umur dokumennya. `saat` = status dokumennya waktu itu. Yang juga
    dicatat di `doc_events` tidak diulang; satu catatan menutup satu entri."""
    out, sisa = [], [b for b in tercatat if b["event"] != "dibuat"]
    for t in sorted(_riwayat_dokumen(jenis, dok), key=lambda t: not t["pindah"]):   # perpindahannya dipasangkan lebih dulu
        kembar = next((b for b in sisa if _kembar(b, t, nama)), None)
        if kembar:
            sisa.remove(kembar)
        elif not t["pindah"]:
            out.append({"at": t["waktu"], "event": t["nama"], "status_dari": "", "status_ke": "", "saat": t["ke"],
                        "actor": {"id": "", "name": t["pelaku"]}, "note": t["catatan"]})
    return out


def _kembar(b: Dict[str, Any], t: Dict[str, Any], nama: Dict[str, str]) -> bool:
    """`b` (tercatat) dan `t` (entri riwayat) = kejadian yang sama: ditulis bersamaan dengan kalimat yang sama, atau entri itu
    tidak bernama sendiri dan orang yang sama tercatat bertindak pada status yang sama."""
    if not _berdekatan(b.get("at"), t["waktu"], 5):
        return False
    if t["pindah"]:
        return b["event"] == "status" and b.get("status_ke") == t["ke"]
    if t["catatan"] and b.get("note") == t["catatan"][:500]:
        return True
    pelaku = b["actor"].get("name") or b["actor"].get("id") or ""
    return t["nama"] == "catatan" and b.get("status_ke") == t["ke"] and nama.get(pelaku, pelaku) == nama.get(t["pelaku"], t["pelaku"])


def _status_sesudah(b: Dict[str, Any], lalu: str) -> str:
    """Status dokumennya sesudah kejadian `b`. Kejadian tanpa status tidak mengubahnya; status yang disebutnya (`saat`) hanya
    dipakai selama belum ada yang diketahui."""
    return str(b.get("status_ke") or "") if _berstatus(b) else lalu or str(b.get("saat") or "")


def _tandai_lubang(semua: List[Dict[str, Any]]) -> None:
    """`lubang` = terbukti ada perpindahan yang tidak tercatat: status akhir kejadian lalu diketahui, dan kejadian ini tidak
    berangkat dari sana."""
    lalu = ""
    for b in semua:
        b["lubang"] = _berstatus(b) and bool(lalu) and str(b.get("status_dari") or b.get("status_ke") or "") != lalu
        lalu = _status_sesudah(b, lalu)


def _tanpa_bukti(b: Dict[str, Any]) -> bool:
    return b.get("note") == TAK_TERCATAT and not any((b.get("actor") or {}).values())


def _buang_palsu(semua: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris "tidak tercatat siapa" ke status yang memang sudah tercatat sebelumnya: dulu lahir karena jaring membandingkan
    dokumennya dengan kejadian tanpa status. Datanya dibiarkan, hanya tidak ditampilkan."""
    out, lalu = [], ""
    for b in semua:
        if b["event"] == "status" and _tanpa_bukti(b) and lalu and b.get("status_ke") == lalu:
            continue
        out.append(b)
        lalu = _status_sesudah(b, lalu)
    return out


def _pengubah_tanggal(dok: Dict[str, Any], semua: List[Dict[str, Any]]) -> None:
    """Tanggal kirim PO yang dulu tercatat "tidak tercatat siapa": nama dan alasannya ada di catatan perubahan PO-nya."""
    for b in semua:
        if b["event"] != "tenggat" or not _tanpa_bukti(b):
            continue
        for a in dok.get("amendments") or []:
            c = next((c for c in a.get("changes") or [] if c.get("field") == "expected_delivery_date"), None)
            if c and a.get("amended_by") and _berdekatan(a.get("amended_at"), b["at"]):
                b.update(actor={"id": str(a.get("amended_by_id") or ""), "name": str(a["amended_by"])},
                         note=f"{_dari_ke(str(c.get('from') or '').strip('-'), str(c.get('to') or '').strip('-'))} {a.get('reason') or ''}".strip())


async def linimasa(jenis: str, dok: Dict[str, Any], batas: int = 200) -> Dict[str, Any]:
    """Kejadian satu dokumen urut waktu + pemegang dan tenggatnya sekarang. Dokumen lama dilengkapi riwayatnya sendiri."""
    m = kamus.JENIS[jenis]
    baris = await _koleksi().find({"doc_type": jenis, "doc_id": dok["id"]}, {"_id": 0}).sort("at", -1).limit(batas).to_list(batas)
    baris = _urutkan(baris[::-1])
    lahir = [dok.get(k) for k in KOLOM_PEMBUAT]
    pelaku = [t["pelaku"] for t in _riwayat_dokumen(jenis, dok)]
    nama = await _nama_akun([*lahir, *pelaku]) if pelaku else {}
    i = next((n for n, b in enumerate(baris) if b["event"] in PINDAH), len(baris))   # catatan pertama yang menyebut status
    muka, sisa = baris[:i], baris[i:]
    awal = _dari_riwayat(jenis, dok, sisa[0]["at"] if sisa else "", {str(x) for k in lahir for x in (k, nama.get(str(k))) if x})
    if awal and sisa and sisa[0]["event"] == "dibuat":
        sisa.pop(0)   # riwayat dokumennya sudah menyebut kapan ia dibuat
    elif awal and sisa and awal[-1]["status_ke"] == sisa[0]["status_ke"] and not _tanpa_bukti(sisa[0]):
        awal.pop()   # perpindahan yang sama ditulis dua-duanya (riwayat dokumen sedetik lebih dulu)
    semua = sorted([*awal, *muka], key=lambda b: _detik(b["at"]) or 0) + sisa
    for b in _kejadian_riwayat(jenis, dok, baris, nama):
        _sisipkan(semua, b)
    semua = _buang_palsu(semua)
    _pengubah_tanggal(dok, semua)
    if dok.get("created_at") and not any(b["event"] == "dibuat" for b in semua):
        # Status saat dibuat hanya disebut bila diketahui: dokumennya baru saja dibuat, atau kejadian pertamanya menyusul
        # langsung, atau jenisnya selalu lahir berstatus itu. Selain itu kosong, tidak ditebak dari statusnya sekarang.
        satu = next((b for b in semua if _berstatus(b)), None)
        dekat = _berdekatan(dok["created_at"], satu["at"]) if satu else bool(m["lahir"]) or _baru_saja(dok["created_at"])
        semua.insert(0, {"at": str(dok["created_at"]), "event": "dibuat", "status_dari": "",
                         "status_ke": "" if not dekat else satu["status_dari"] if satu else _status_awal(jenis, dok),
                         "actor": _pembuat_tersimpan(dok), "note": ""})
    semua.sort(key=lambda b: b["event"] != "dibuat")   # tidak ada yang terjadi sebelum dokumennya dibuat
    _tandai_lubang(semua)
    nama = await _nama_akun([b["actor"].get("name") or b["actor"].get("id") for b in semua])
    p = kamus.pemegang(jenis, dok)
    orang = await _nama_akun([p["pic_id"]])
    status = str(dok.get(m["field"]) or "")
    akhir = ""
    for b in semua:
        akhir = _status_sesudah(b, akhir) or akhir
    return {
        "doc_type": jenis, "jenis": m["label"], "doc_id": dok["id"], "doc_no": kamus.nomor(jenis, dok),
        "status": status, "status_label": kamus.label(jenis, status, dok), "selesai": kamus.selesai(jenis, status, dok),
        "terputus": akhir != status,   # perjalanan sampai ke statusnya sekarang tidak tercatat
        "pemegang": {**p, "pic_name": orang.get(p["pic_id"], ""), "warehouse_name": await _nama_gudang(p["warehouse_id"])},
        "kejadian": [{"at": b["at"], "event": b["event"], "event_label": kamus.label_kejadian(b["event"]),
                      "status_dari": b.get("status_dari", ""), "status_ke": b.get("status_ke", ""),
                      "label_dari": kamus.label(jenis, b.get("status_dari")),
                      "label_ke": kamus.label(jenis, b.get("status_ke"), dok if b.get("status_ke") == status else None),
                      "lubang": b["lubang"],   # ada perpindahan sebelum kejadian ini yang tidak tercatat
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
