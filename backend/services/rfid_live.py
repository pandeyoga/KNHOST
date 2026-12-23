"""DS-T16 — sinyal "data seketika" untuk kejadian RFID (spec §13; inventaris RFID G1–G5, G7, G11, G14, G16).

Jalur gerbang & perangkat hanya memanggil fungsi SINKRON modul ini: tidak ada `await` baru di sana, dan keputusan, kunci
(latch), aturan transaksi, serta waktu gerbang tidak berubah (`docs/rfid/KEPUTUSAN_GATE_RFID.md`). Galat sinyal tidak
pernah menggagalkan pemanggil. Sinyal hanya per KEJADIAN — tidak per bacaan tag, per batch event, per detak, per poll
printer kosong, atau per perpanjang lease.

Cakupan PT (spec §5.4a):
  * gerbang/perangkat/lintasan/kasus/insiden = data per gudang (gudang dipakai semua PT) → sinyal UMUM: `exact=False`,
    tanpa `entity_ids`/`ids`, aturan 4 (semua pelanggan topik; layar memakai `anyEntity`);
  * transaksi gerbang → satu sinyal per dokumen sumber: `ids` dokumen + PT pemilik dokumen (aturan 1, pola
    `handheld._tandai`) supaya layar pindai C5 yang membuka dokumen itu ikut memuat ulang; PT tak terbaca → umum.
    PT dibaca di TUGAS LATAR terpisah supaya pekerja transaksi (dan close simulator) tidak menunggu;
  * klaim job cetak → PT pemilik job (aturan 1) + `ids` job; job tanpa PT → umum.
"""
import asyncio
import contextvars
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set

from services.live_bus import bus

logger = logging.getLogger(__name__)

TOPIK = "rfid"
TOPIK_TRANSAKSI = ("rfid", "wms", "inventory")
# Topik dokumen yang tersentuh transaksi gerbang (= segmen pertama path API dokumen itu, lihat `live_topics`).
TOPIK_DOKUMEN = {"putaway": ("putaway-orders",), "wh_transfer": ("transfers",), "shipment": ("outbound", "deliveries"),
                 "makloon_order": ("makloon-orders",), "repair_order": ("repair-orders",)}
_PT = ("entity_id", "owner_entity_id", "source_entity_id", "dest_entity_id")   # pola `handheld_tasks._OWNER_FIELDS`

# `kind` sinyal (ikut kunci gabung hub: kejadian sejenis dalam 250 ms menjadi satu event).
LINTASAN_DIBUKA = "rfid_passage_open"
TRANSAKSI_GERBANG = "rfid_gate_txn"
KASUS_PERIKSA = "rfid_review_case"
INSIDEN = "rfid_incident"
PUTUSAN_LAMA = "rfid_passage_verdict"
PERANGKAT_ONLINE = "rfid_device_online"
KESEHATAN = "rfid_health"
KLAIM_CETAK = "rfid_print_claim"
STATUS_PRINTER = "rfid_printer_state"

_tugas: Set["asyncio.Task"] = set()


def _terbit(topics: Iterable[str], *, kind: str, entity_ids: Iterable[Any] = (), ids: Iterable[str] = ()) -> None:
    """Ber-PT → tepat (aturan 1, membawa `ids`); tanpa PT → umum (aturan 4, tanpa `ids`)."""
    try:
        pt = [e for e in dict.fromkeys(entity_ids) if isinstance(e, str) and e and e != "all"]
        bus.publish(list(topics), entity_ids=pt, exact=bool(pt), ids=list(ids) if pt else (), kind=kind,
                    rule=1 if pt else 4)
    except Exception as exc:  # noqa: BLE001 — sinyal best-effort
        logger.warning("[live] sinyal RFID %s gagal diabaikan: %s", kind, exc)


def umum(kind: str) -> None:
    """Sinyal umum topik `rfid` (data per gudang) ke semua pelanggan topik."""
    _terbit([TOPIK], kind=kind)


# ─── Perangkat kembali online ─────────────────────────────────────────────────────────────
def _umur_s(ts: Any, sekarang: datetime) -> Optional[float]:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (sekarang - dt).total_seconds()


def basi(sebelum: Optional[Dict[str, Any]]) -> bool:
    """Perangkat TIDAK online sebelum detak ini: status bukan `online`, atau detak terakhir tidak ada / lebih tua dari
    ambang layar kesehatan perangkat (`rfid_incident_service.HEARTBEAT_STALE_SECONDS`, dasar `effective_status`)."""
    from services.rfid_incident_service import HEARTBEAT_STALE_SECONDS   # impor lambat: modul itu mengimpor modul ini
    if (sebelum or {}).get("status") != "online":
        return True
    umur = _umur_s(sebelum.get("last_heartbeat"), datetime.now(timezone.utc))
    return umur is None or umur > HEARTBEAT_STALE_SECONDS


def perangkat_online(sebelum: Optional[Dict[str, Any]]) -> None:
    """Detak/telemetri baru saja menulis `online`. `sebelum` = keadaan perangkat SEBELUM tulisan itu (None = tidak ada
    yang ditulis, mis. perangkat dinonaktifkan) → sinyal hanya pada transisi basi/offline → online."""
    try:
        if sebelum is not None and basi(sebelum):
            umum(PERANGKAT_ONLINE)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] sinyal perangkat online gagal diabaikan: %s", exc)


def telemetri_printer(sebelum: Optional[Dict[str, Any]], state: str) -> None:
    """Telemetri printer baru saja menulis `printer_health.state = state`. `sebelum` = dokumen perangkat SEBELUM tulisan
    itu (None = tidak ada yang ditulis). Paling banyak SATU sinyal per telemetri: kembali online (basi → online), atau —
    bila sudah online — `state` BERUBAH dari nilai tersimpan (kertas/pita habis, kepala terbuka, pulih; ulasan akhir
    RFID M6). Telemetri dengan state sama tidak bersinyal."""
    try:
        if sebelum is None:
            return
        if basi(sebelum):
            umum(PERANGKAT_ONLINE)
        elif ((sebelum.get("printer_health") or {}).get("state")) != state:
            umum(STATUS_PRINTER)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] sinyal status printer gagal diabaikan: %s", exc)


# ─── Transaksi gerbang selesai diproses ───────────────────────────────────────────────────
def _dokumen_lintasan(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dokumen sumber lintasan: masukan transaksi + sumber keputusan (sama dengan isi kasus periksa lintasan)."""
    refs = [s.get("source_ref") for s in (row.get("gate_txn_input") or {}).get("sources") or []]
    refs += list((row.get("decision") or {}).get("sources") or [])
    out: Dict[tuple, Dict[str, Any]] = {}
    for ref in refs:
        if isinstance(ref, dict) and ref.get("source_id"):
            out.setdefault((ref.get("source_type"), ref["source_id"]), ref)
    return list(out.values())


def _topik(ref: Dict[str, Any]) -> List[str]:
    return [*TOPIK_TRANSAKSI, *TOPIK_DOKUMEN.get(ref.get("source_type"), ())]


def _ids(ref: Dict[str, Any]) -> List[str]:
    return [i for i in dict.fromkeys((ref.get("source_id"), ref.get("doc_id"))) if isinstance(i, str) and i]


async def _pt_dokumen(ref: Dict[str, Any]) -> List[str]:
    """PT pemilik dokumen sumber (koleksi & id seperti `rfid_v2_sources.source_document`, hanya kolom PT)."""
    from db import db
    from services.rfid_v2_sources import SOURCE_COLLECTIONS
    name = SOURCE_COLLECTIONS.get(ref.get("source_type"))
    doc_id = str(ref.get("doc_id") or ref.get("source_id") or "")
    if ref.get("source_type") == "makloon_order" and not ref.get("doc_id"):
        doc_id = doc_id.split(":")[0]
    if not name or not doc_id:
        return []
    d = await db[name].find_one({"id": doc_id}, {"_id": 0, **{f: 1 for f in _PT}}) or {}
    return [v for v in dict.fromkeys(d.get(f) for f in _PT) if isinstance(v, str) and v]


async def _terbit_dokumen(refs: List[Dict[str, Any]]) -> None:
    for ref in refs:
        try:
            pt = await _pt_dokumen(ref)
        except Exception as exc:  # noqa: BLE001 — PT tak terbaca → sinyal umum
            logger.warning("[live] PT dokumen gerbang %s gagal dibaca: %s", ref.get("source_id"), exc)
            pt = []
        _terbit(_topik(ref), kind=TRANSAKSI_GERBANG, entity_ids=pt, ids=_ids(ref))


def transaksi_gerbang(row: Dict[str, Any]) -> None:
    """Akhir `gate_txn_service._process` (status akhir lintasan tersimpan; juga jalur ulang: job 2 mnt, sapuan start,
    tombol Ulangi). Satu sinyal per dokumen sumber; lintasan tanpa dokumen → satu sinyal umum. Tidak menunggu apa pun:
    PT dokumen dibaca di tugas latar terpisah (konteks kosong, bukan konteks permintaan)."""
    try:
        refs = _dokumen_lintasan(row)
        if not refs:
            _terbit(TOPIK_TRANSAKSI, kind=TRANSAKSI_GERBANG)
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:   # tanpa loop: umum, tanpa membaca PT
            for ref in refs:
                _terbit(_topik(ref), kind=TRANSAKSI_GERBANG)
            return
        task = loop.create_task(_terbit_dokumen(refs), context=contextvars.Context())
        _tugas.add(task)
        task.add_done_callback(_tugas.discard)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] sinyal transaksi gerbang %s gagal diabaikan: %s", row.get("_id"), exc)


async def tunggu() -> None:
    """Tunggu tugas latar sinyal transaksi gerbang yang masih berjalan di loop ini (uji, penutupan)."""
    loop = asyncio.get_running_loop()
    while True:
        sisa = [t for t in list(_tugas) if not t.done() and t.get_loop() is loop]
        if not sisa:
            return
        await asyncio.gather(*sisa, return_exceptions=True)


# ─── Verifikasi cetak (web) selesai ───────────────────────────────────────────────────────
def verifikasi_cetak_selesai(sesi_id: str, sesi: Optional[Dict[str, Any]]) -> None:
    """Ulasan akhir RFID M3 — `POST /rfid/verify-sessions/{sid}/complete` baru menulis `last_verify` job: rincian job yang
    terbuka di layar lain belum mengenal id sesi baru. Sinyal PERMINTAAN ini (middleware) diberi `ids` = [id sesi, id job]
    (tanda eksplisit menggantikan id dari path, jadi id sesi tetap disebut). Bukan sinyal baru; di luar HTTP = tanpa efek."""
    try:
        import live_context   # impor lambat: modul wadah sinyal per permintaan (tanpa I/O)
        live_context.mark(ids=[sesi_id, str((sesi or {}).get("print_job_id") or "")])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] tanda job verifikasi %s gagal diabaikan: %s", sesi_id, exc)


# ─── Klaim job cetak ──────────────────────────────────────────────────────────────────────
def klaim_cetak(jobs: Iterable[Dict[str, Any]]) -> None:
    """Job cetak BARU diklaim printer (`claim_jobs`): bukan pengiriman ulang lease yang sama, bukan poll kosong."""
    try:
        for job in jobs:
            if not job.get("redelivered") and job.get("id"):
                _terbit([TOPIK], kind=KLAIM_CETAK, entity_ids=[job.get("owner_entity_id")], ids=[job["id"]])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] sinyal klaim cetak gagal diabaikan: %s", exc)
