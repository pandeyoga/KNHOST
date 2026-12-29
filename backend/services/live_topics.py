"""DS-T2 — peta topik dampak sinyal data seketika (spec §5.3).

Topik dasar = segmen pertama path setelah `/api/`, jadi endpoint baru otomatis bersinyal. `IMPACT` hanya
menambah dampak silang. `topics_for` murni (tanpa I/O).
"""
import re
from typing import Dict, List, Tuple

# (awalan, topik_tambahan, ganti). Awalan berakhiran "/" cocok untuk apa pun di bawahnya; tanpa "/" cocok untuk
# path itu sendiri dan anak-anaknya saja. Segmen `{}` (awalan tanpa "/" akhir) = tepat satu segmen apa pun (id di tengah
# path). `ganti=True` → hasil persis `topik_tambahan` dan baris berikutnya diabaikan.
IMPACT: List[Tuple[str, List[str], bool]] = [
    ("/api/handheld/presence", ["presence"], True),
    # DS-T16 — tulis tag C5 mengaktifkan/mempensiunkan tag & roll bertag; registri perangkat handheld menulis
    # `rfid_devices` — keduanya tampil di layar RFID (Tag & Cetak, Perangkat).
    ("/api/handheld/tag-writes", ["rfid"], False),
    ("/api/handheld/devices", ["rfid"], False),
    # C5-BKL — BKL dari C5 = posting BKL ERP (roll keluar dari daftar roll belum bertag / cetak, sama dengan baris
    # `/api/inventory/manual-issues/{}/post`). `preview` dikecualikan `_EXCLUDE_LAST` (hanya membaca).
    ("/api/handheld/manual-issues", ["rfid"], False),
    ("/api/handheld/", ["wms", "outbound", "inbound", "transfers", "putaway-orders", "cycle-count", "inventory",
                        "sales-orders", "deliveries", "presence"], False),
    ("/api/outbound/", ["wms", "inventory", "sales-orders"], False),
    ("/api/inbound/", ["wms", "inventory", "sales-orders"], False),
    ("/api/wms/", ["wms", "inventory", "sales-orders"], False),
    ("/api/transfers", ["wms", "inventory"], False),
    # ALUR-KIRIM — barang pesanan diambil, dibawa, tiba di Transit: layar gudang, pindah gudang (stok di jalan), dan Pengiriman
    ("/api/picking-list", ["wms", "outbound", "transfers", "inventory", "sales-orders", "logistics"], False),
    ("/api/bawaan", ["wms", "outbound", "transfers", "inventory", "sales-orders", "logistics"], False),
    # Ulasan akhir B1 — transfer antar-PT (TRF kedua PT) dan serah terima potong (cutting_service membuat TRF) mengubah
    # daftar transfer & tugas C5; sesi registrasi yang diubah dari web mengubah layar registrasi C5 (topik handheld).
    ("/api/interco/transactions", ["transfers", "wms"], False),
    ("/api/cutting", ["transfers", "wms"], False),
    ("/api/registration", ["handheld"], False),
    ("/api/putaway-orders", ["wms", "inventory"], False),
    ("/api/cycle-count", ["wms", "inventory"], False),
    ("/api/sales-orders", ["approvals", "wms", "deliveries"], False),
    ("/api/sample-orders", ["wms"], False),  # pesanan sampel melahirkan tugas potong → daftar tugas handheld
    ("/api/deliveries", ["sales-orders", "wms"], False),
    ("/api/price-approvals", ["approvals"], False),
    ("/api/purchase-orders", ["approvals"], False),
    ("/api/purchase-requisitions", ["approvals"], False),
    ("/api/notifications", [], False),  # hanya pelaku (lihat own_only), tanpa topik tambahan
    # Ulasan akhir RFID M2 — rute yang MEMBUAT roll baru (belum bertag) tanpa lewat /api/rfid/* atau handheld: daftar
    # "belum bertag" Tulis Tag C5 & web ikut seketika lewat `rfid` (C5 tidak berlangganan `inventory`, terlalu sering untuk
    # baterai). Anak potong, stok awal, penerimaan retur (pindai terima → roll anak karantina), terima perbaikan (celup
    # ulang → roll anak SKU baru).
    ("/api/inventory/rolls/{}/reservations/{}/cut", ["rfid"], False),
    ("/api/inventory/initial-stock", ["rfid"], False),
    ("/api/sales-returns/{}/journey/scan", ["rfid"], False),
    ("/api/repair-orders/{}/receive", ["rfid"], False),
    ("/api/inventory/manual-receipts/{}/post", ["rfid"], False),   # ADAPTASI P1a — posting BMM melahirkan roll
    # ADAPTASI P1b — posting BKL sebagian memotong roll (anak keluar, induk perlu label baru) dan roll keluar dari daftar
    # roll belum bertag / cetak.
    ("/api/inventory/manual-issues/{}/post", ["rfid"], False),
    # DS-T16 — jejak pindai HP (antrean offline, satu per pindai) hanya `last_scan` roll: topik sempit sendiri, bukan
    # `rfid`/`wms`/`inventory` (dulu memuat ulang semua layar gudang per pindai).
    ("/api/rfid/roll-scans", ["roll-scans"], True),
    ("/api/rfid/", ["wms", "inventory"], False),
]
# P1-E (G-9) — barang tidak sesuai yang dilaporkan atau diputus mengubah daftar Persetujuan, Meja Gudang, dan lencananya.
IMPACT += [(f"/api/{jalur}", ["approvals"], False) for jalur in (
    "inbound/tasks/{}/escalate", "inbound/tasks/{}/resolve-escalation",
    "outbound/tasks/{}/escalate", "outbound/tasks/{}/resolve-escalation", "outbound/tasks/{}/reopen-escalation")]
# GRG — C5 "Keluar · Makloon" menulis daftar kirim & sesi cek muat makloon → panel daftar kirim web (`makloon-orders`)
# ikut seketika. `/api/handheld/presence` tetap hanya `presence` (baris `ganti` di atas berhenti lebih dulu).
IMPACT += [("/api/handheld/", ["makloon-orders"], False)]

_EXCLUDE_PREFIX = ("/api/auth/", "/api/live", "/api/ai/", "/api/telemetry", "/api/handheld/identify",
                   "/api/handheld/session/", "/api/handheld/live",
                   "/api/katalog/")   # G8-A — jejak pengunjung e-katalog (umum, tanpa pelaku)
_EXCLUDE_LAST = {"preview", "search", "export", "identify", "lookup",
                 "telemetry", "heartbeat",  # DS-T3 — detak/telemetri mesin berfrekuensi tinggi
                 "label-decode", "epc-check",  # ulasan akhir A1 — POST baca-saja registrasi (web & handheld)
                 "asisten",   # G8-B — ringkasan obrolan (baca-saja)
                 "label-preview"}  # DS-T16 — pratinjau tata letak label printer (baca-saja)
# DS-T3 — ingest mesin berfrekuensi tinggi (event pembaca U300, cek kesehatan berkala): path persis saja.
# Ulasan akhir A1 — ingest gerbang/reader lama `/api/rfid/ingest`: bacaan mentah sejenis `/rfid/v2/events` (putusan 4/6:
# efek gerbang terkejar polling).
_EXCLUDE_EXACT = {"/api/rfid/v2/events", "/api/rfid/v2/ops/health/check", "/api/rfid/ingest"}
# Ulasan akhir A1 — poll konektor printer tiap 5 dtk (jawab 200 walau tidak ada job): klaim & perpanjang lease. Tanpa
# pelaku, tiap poll dulu menjadi sinyal umum ke semua PT (topik rfid, wms, inventory) → layar gudang muat ulang tiap 5 dtk.
_EXCLUDE_RE = (re.compile(r"^/api/rfid/device-jobs/claim$"),
               re.compile(r"^/api/rfid/device-jobs/[^/]+/attempts/[^/]+/renew$"))

# Ulasan akhir A1 — rute tulis berkunci perangkat (tanpa pelaku → sinyal umum ke semua PT) yang SENGAJA tetap bersinyal
# karena mengubah data yang dilihat layar, sekali per kejadian (bukan poll). Kunci = `METHOD /path` seperti
# `PUBLIC_ALLOWLIST` di `scripts/guardrails/verify_auth_coverage.py`. Penjaga: `tests_mem/test_DS2_live_topics.py` —
# setiap rute berkunci perangkat wajib dikecualikan ATAU tercantum di sini.
DEVICE_ROUTES_SIGNAL_OK: Dict[str, str] = {
    "POST /rfid/device-jobs/{job_id}/ack":
        "ack cetak kontrak lama: job → printed (antrean printer & status tag roll berubah), sekali per job",
    "POST /rfid/device-jobs/{job_id}/attempts/{attempt_id}/start":
        "start barrier: item → started, job → printing (antrean printer berubah), sekali per percobaan",
    "POST /rfid/device-jobs/{job_id}/attempts/{attempt_id}/results":
        "hasil per label: item selesai/gagal, efek tag roll & antrean printer, sekali per batch hasil",
    "POST /rfid/v2/passages/{passage_id}/close":
        "gerbang menutup lintasan: putusan lolos/alarm tercatat, sekali per lintasan (bukan bacaan mentah)",
}
_APPROVAL_LAST = re.compile(r"^(approve|reject|decide|submit)$")
_ID = re.compile(r"^[a-z][a-z0-9]{1,11}_[0-9a-f]{8,32}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def _cocok(path: str, awalan: str) -> bool:
    if "{}" in awalan:   # per segmen: `{}` = satu segmen apa pun; path boleh lebih panjang (anak-anaknya)
        pola, seg = _segmen(awalan), _segmen(path)
        return len(seg) >= len(pola) and all(a == "{}" or a == s for a, s in zip(pola, seg))
    if awalan.endswith("/"):
        return path.startswith(awalan)
    return path == awalan or path.startswith(awalan + "/")


def _segmen(path: str) -> List[str]:
    return [s for s in (path or "").split("?")[0].split("/") if s]


def excluded(path: str) -> bool:
    """Path tanpa sinyal: auth, live, AI, telemetri, ingest mesin, poll konektor printer, endpoint baca-saja berbasis
    POST."""
    p = (path or "").split("?")[0]
    if p.startswith(_EXCLUDE_PREFIX) or p in _EXCLUDE_EXACT or any(r.match(p) for r in _EXCLUDE_RE):
        return True
    seg = _segmen(p)
    return bool(seg) and seg[-1] in _EXCLUDE_LAST


def own_only(path: str) -> bool:
    """Sinyal hanya untuk pelaku sendiri (sinkron tab lain miliknya)."""
    return (path or "").startswith("/api/notifications")


def topics_for(path: str) -> List[str]:
    p = (path or "").split("?")[0]
    seg = _segmen(p)
    hasil: List[str] = []
    if len(seg) >= 2 and seg[0] == "api":
        hasil.append(seg[1])
    for awalan, extra, ganti in IMPACT:
        if _cocok(p, awalan):
            if ganti:
                return list(extra)
            hasil.extend(extra)
    if seg and _APPROVAL_LAST.match(seg[-1]):
        hasil.append("approvals")
    unik: List[str] = []
    for t in hasil:
        if t not in unik:
            unik.append(t)
    return unik


def ids_from_path(path: str) -> List[str]:
    return [s for s in _segmen(path) if _ID.match(s) or _UUID.match(s)]
