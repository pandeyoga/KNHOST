"""Tugas otomatis dari kejadian dokumen (G8-B): pesanan disahkan → ambil barang, labdip ditolak → ulang labdip, dan seterusnya.

ATURANNYA PENGATURAN. `tugas.aturan_otomatis` (Pengaturan › Persetujuan › Meja kerja): satu baris per pemicu — tugasnya, siapa
penerimanya, tenggat, dan kapan selesai. Baris PT dipakai lebih dulu, lalu baris grup, lalu bawaan; `aktif` mematikan satu
aturan untuk grup atau untuk satu PT.

CARA KERJA: MENYAMAKAN, BUKAN MENGHITUNG KEJADIAN. Untuk satu pemicu, `KEBUTUHAN` membaca dari dokumennya pekerjaan apa yang
SEKARANG masih harus dikerjakan. Yang belum punya tugas dibuatkan; tugas yang pekerjaannya sudah tidak ada ditutup. Karena
yang dibaca keadaan dokumen, kejadian yang terulang, server yang menyala ulang, dan kejadian yang terlewat memberi hasil sama.

* Dijalankan sesudah kejadian dokumen (`pasang`, di latar — tidak pernah menahan atau menggagalkan aksi utamanya) dan disapu
  tiap 5 menit (`job_sapuan`).
* Tidak ganda: `_id` tugas diturunkan dari aturan + dokumen + sasaran + putaran, ditulis dengan `$setOnInsert`.
* DITUTUP DENGAN BUKTI DOKUMENNYA. Tugas yang pekerjaannya tidak ditemukan tidak langsung ditutup: dokumen tugas itu dibaca
  ulang, dan hanya ditutup bila dokumennya sendiri menunjukkan pekerjaannya selesai, dibatalkan, atau berpindah.
* Tugas yang ditutup orang tidak dibuat lagi untuk pekerjaan yang sama; yang ditutup sistem dibuat lagi bila pekerjaannya
  muncul kembali (putaran berikutnya). Tugas menagih mencatat tagihan yang dicakupnya (`cakup`): tagihan lain atau tempo
  berikutnya adalah pekerjaan baru.
* Penerimanya nonaktif: tugas otomatis kembali ke kelompoknya, tugas manual dikabarkan ke pemberinya sekali (`penerima_nonaktif`).
* Notifikasi: hanya pemicu yang belum punya notifikasi sendiri (`kabari`), dan hanya untuk pekerjaan yang baru muncul
  (≤ 1 hari), supaya aturan yang baru dinyalakan tidak mengirim ratusan pesan untuk dokumen lama.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Set

import doc_status_registry as kamus
from core_utils import now_iso
from db import db

log = logging.getLogger("tugas_otomatis")

KUNCI = "tugas.aturan_otomatis"
SISTEM = {"id": "", "name": "Sistem"}
SALES_TOKO, PEMEGANG, TIM = "sales_toko", "pemegang", "tim"
PENERIMA_LABEL = {TIM: "Tim pemegang izin", SALES_TOKO: "Sales pemilik toko", PEMEGANG: "Pemegang dokumen"}
OTOMATIS, MANUAL = "otomatis", "manual"
SELESAI_LABEL = {OTOMATIS: "Sendiri, saat pekerjaan di dokumennya selesai", MANUAL: "Ditandai selesai oleh pelaksana"}
#: Isian yang boleh dipakai di teks tugas.
ISIAN = ("nomor", "pelanggan", "gudang", "tanggal", "alasan")
#: Banyak dokumen/tugas per kueri; semuanya tetap dibaca.
KELOMPOK = 500
AWALAN_STATUS = "status:"

#: Pemicu bawaan. `koleksi` = perubahan dokumen mana yang memeriksanya seketika. `hilang` = tugas yang ditandai selesai oleh
#: orang ikut dibatalkan dengan alasan ini bila pekerjaannya sudah tidak ada (tanpa itu: menunggu pelaksananya).
PEMICU: Dict[str, Dict[str, Any]] = {
    "ambil_barang": {"label": "Pesanan disahkan, barang siap diambil", "koleksi": ("sales_orders", "wms_tasks"), "kabari": False},
    "labdip_ditolak": {"label": "Labdip atau sample ditolak", "koleksi": ("md_samples",), "kabari": True},
    "perkiraan_mundur": {"label": "Perkiraan selesai pesanan khusus mundur", "koleksi": ("special_orders",), "kabari": False,
                         "hilang": "Perkiraannya sudah kembali, pelanggan tidak perlu dikabari."},
    "retur_diperiksa": {"label": "Barang retur sudah di gudang", "koleksi": ("sales_returns",), "kabari": False},
    "faktur_lewat_tempo": {"label": "Tagihan toko lewat jatuh tempo", "koleksi": ("customer_balances",), "kabari": False,
                           "hilang": "Tagihan yang lewat jatuh tempo sudah lunas."},
}

BAWAAN: List[Dict[str, Any]] = [
    {"pemicu": "ambil_barang", "tugas": "Ambil barang {nomor}", "penerima": TIM, "izin": "wms.scan", "tenggat_hari": 1,
     "selesai_bila": OTOMATIS, "aktif": True},
    {"pemicu": "labdip_ditolak", "tugas": "Ulang labdip/sample {nomor}", "penerima": PEMEGANG, "izin": "rnd.decide",
     "tenggat_hari": 2, "selesai_bila": OTOMATIS, "aktif": True},
    {"pemicu": "perkiraan_mundur", "tugas": "Kabari {pelanggan}: {nomor} mundur ke {tanggal}", "penerima": SALES_TOKO,
     "izin": "order.verify", "tenggat_hari": 1, "selesai_bila": MANUAL, "aktif": True},
    {"pemicu": "retur_diperiksa", "tugas": "Periksa barang retur {nomor}", "penerima": TIM, "izin": "inspection.inspect",
     "tenggat_hari": 2, "selesai_bila": OTOMATIS, "aktif": True},
    {"pemicu": "faktur_lewat_tempo", "tugas": "Tagih {pelanggan}", "penerima": SALES_TOKO, "izin": "order.verify",
     "tenggat_hari": 3, "selesai_bila": OTOMATIS, "aktif": True},
]


# ─── Pilihan dan pemeriksa isi pengaturan ───────────────────────────────────────────────────────────────────────────
def pemicu_status() -> Dict[str, str]:
    """Pemicu "dokumen berada di status X" untuk setiap status yang masih berjalan: `status:<jenis>:<status>` → label.
    Pemilik memakainya untuk aturan yang tidak ada di `PEMICU`, tanpa menunggu perubahan aplikasi."""
    return {f"{AWALAN_STATUS}{j}:{s}": f"{m['label']}: {t}" for j, m in kamus.JENIS.items()
            for s, (t, beres) in m["status"].items() if not beres and s != "draft"}


def pilihan_pemicu() -> List[Dict[str, str]]:
    return [{"value": k, "label": m["label"]} for k, m in PEMICU.items()] + \
           [{"value": k, "label": f"Status dokumen — {t}"} for k, t in pemicu_status().items()]


def label_pemicu(p: str) -> str:
    return (PEMICU.get(p) or {}).get("label") or pemicu_status().get(p) or p


def _isi_teks(templat: str, isi: Dict[str, str]) -> str:
    out = templat
    for k in ISIAN:
        out = out.replace("{" + k + "}", str(isi.get(k) or "").strip())
    return " ".join(out.split())[:200]


def periksa_aturan(value: Any) -> List[Dict[str, Any]]:
    """Isi tabel sebelum disimpan. `ValueError` berpesan siap tampil."""
    import re
    from services.reminder_policy import _izin_ada
    if not isinstance(value, list):
        raise ValueError("Aturan tugas otomatis harus berupa daftar baris.")
    out: List[Dict[str, Any]] = []
    dipakai: Dict[str, int] = {}
    for n, row in enumerate(value, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Baris {n}: isinya tidak sah.")
        p = str(row.get("pemicu") or "").strip()
        if p not in PEMICU and p not in pemicu_status():
            raise ValueError(f"Baris {n}: pilih pemicunya.")
        if p in dipakai:
            raise ValueError(f"Baris {n}: “{label_pemicu(p)}” sudah ada di baris {dipakai[p]}.")
        dipakai[p] = n
        teks = str(row.get("tugas") or "").strip()
        if not teks or len(teks) > 120:
            raise ValueError(f"Baris {n}: isi tugasnya (paling panjang 120 huruf).")
        asing = [x for x in re.findall(r"\{([^{}]*)\}", teks) if x not in ISIAN]
        if asing:
            raise ValueError(f"Baris {n}: “{{{asing[0]}}}” tidak dikenal. Yang bisa dipakai: "
                             + ", ".join("{" + x + "}" for x in ISIAN) + ".")
        penerima, izin = str(row.get("penerima") or TIM), str(row.get("izin") or "").strip()
        if penerima not in PENERIMA_LABEL:
            raise ValueError(f"Baris {n}: pilih penerimanya.")
        if not _izin_ada(izin):
            raise ValueError(f"Baris {n}: pilih izin timnya (dipakai juga bila sales atau pemegang dokumennya tidak ada).")
        try:
            hari = int(row.get("tenggat_hari") or 0)
        except (TypeError, ValueError):
            hari = -1
        if not 0 <= hari <= 90:
            raise ValueError(f"Baris {n}: tenggat harus 0 sampai 90 hari.")
        selesai = str(row.get("selesai_bila") or OTOMATIS)
        if selesai not in SELESAI_LABEL:
            raise ValueError(f"Baris {n}: pilih kapan tugasnya selesai.")
        out.append({"pemicu": p, "tugas": teks, "penerima": penerima, "izin": izin, "tenggat_hari": hari,
                    "selesai_bila": selesai, "aktif": bool(row.get("aktif", True))})
    return out


async def aturan_untuk(entity_id: str) -> Dict[str, Dict[str, Any]]:
    """Pemicu → baris yang berlaku di PT ini (baris PT → baris grup → bawaan). Pengaturan rusak = bawaan."""
    from config_registry import default_of
    from services.config_resolver import resolve
    tabel: List[Any] = [default_of(KUNCI)]
    try:
        grup = await resolve(KUNCI, {})
        if grup["source_layer"] != "code_default":
            tabel.append(grup["value"])
        if entity_id:
            pt = await resolve(KUNCI, {"entity_id": entity_id})
            if pt["source_layer"] in ("entity", "legacy_entity"):
                tabel.append(pt["value"])
    except Exception as exc:  # noqa: BLE001 — tugas tidak boleh hilang karena pengaturan rusak
        log.warning("[tugas_otomatis] aturan %s gagal dibaca (%s): memakai bawaan", entity_id, exc)
    return {str(b.get("pemicu")): b for t in tabel for b in (t or []) if isinstance(b, dict)}


# ─── Pekerjaan yang masih harus dikerjakan, per pemicu ──────────────────────────────────────────────────────────────
def _butuh(dok: Dict[str, Any], jenis: str, sasaran: str, sejak: Any, *, gudang: str = "", gudang_nama: str = "",
           orang: str = "", nomor: str = "", kerjakan: Optional[Dict[str, str]] = None, **isian: Any) -> Dict[str, Any]:
    nomor = nomor or kamus.nomor(jenis, dok)
    return {"entity_id": dok.get("entity_id") or next(iter(dok.get("entity_ids") or []), ""),
            "doc_type": jenis, "doc_id": dok["id"], "nomor": nomor, "sasaran": sasaran, "sejak": str(sejak or ""), "gudang": gudang, "gudang_nama": gudang_nama, "orang": orang,
            "kerjakan": kerjakan,   # tempat mengerjakannya bila bukan layar dokumennya
            "toko": str(dok.get("customer_id") or ""),
            "isian": {"nomor": nomor, "pelanggan": dok.get("customer_name") or "", "gudang": gudang_nama, **isian}}


def _pilih(ids: Optional[Set[str]], kolom: str = "id") -> Dict[str, Any]:
    return {kolom: {"$in": sorted(ids)}} if ids is not None else {}


def _per_kelompok(isi: Iterable[str]) -> Iterable[List[str]]:
    urut = sorted(set(isi))
    return (urut[i:i + KELOMPOK] for i in range(0, len(urut), KELOMPOK))


async def _ambil_barang(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Per pesanan per gudang asal: masih ada roll yang belum diambil. Tugas gudang yang masih "terjadwal" (ditahan sampai
    tanggal/pembayarannya) belum waktunya diambil."""
    from services.kunci_kerja import AMBIL, pekerjaan_gudang
    kelompok: Dict[tuple, Dict[str, Any]] = {}
    async for t in db.wms_tasks.find(
            {"flow_type": "outbound", "status": {"$in": ["created", "picking", "escalated", "partially_shipped"]},
             "task_subtype": {"$ne": "sample_cut"}, "order_id": {"$nin": ["", None]}, **_pilih(ids, "order_id")},
            {"_id": 0, "id": 1, "order_id": 1, "order_number": 1, "entity_id": 1, "warehouse_id": 1, "warehouse_name": 1, "created_at": 1,
             "status": 1, "quantity": 1, "picked_qty": 1}):
        if pekerjaan_gudang(t) != AMBIL:
            continue   # semuanya sudah diambil, tinggal dikirim
        k = (t["order_id"], t.get("warehouse_id") or "")
        if k not in kelompok or str(t.get("created_at") or "") < str(kelompok[k].get("created_at") or ""):
            kelompok[k] = t
    pesanan: Dict[str, Dict[str, Any]] = {}
    for grup in _per_kelompok(k[0] for k in kelompok):
        pesanan.update({o["id"]: o async for o in db.sales_orders.find(
            {"id": {"$in": grup}}, {"_id": 0, "id": 1, "customer_id": 1, "customer_name": 1, "sales_id": 1})})
    return [_butuh({**(pesanan.get(oid) or {}), "id": oid, "entity_id": t.get("entity_id")}, "sales_order", wid, t.get("created_at"),
                   nomor=t.get("order_number") or "", gudang=wid, gudang_nama=t.get("warehouse_name") or "",
                   orang=(pesanan.get(oid) or {}).get("sales_id") or "", kerjakan={"type": "wms_task", "id": t["id"]})
            for (oid, wid), t in kelompok.items()]


async def _labdip_ditolak(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Putaran terakhir satu mitra ditolak / minta revisi, dan putaran berikutnya belum dibuka."""
    out = []
    async for s in db.md_samples.find({"status": {"$nin": ["decided", "cancelled", "draft"]},
                                       "rounds.result": {"$in": ["tolak", "revisi"]}, **_pilih(ids)}, {"_id": 0}):
        akhir: Dict[tuple, Dict[str, Any]] = {}
        for r in s.get("rounds") or []:
            k = (r.get("supplier_id") or "", r.get("type_code") or "")
            if k not in akhir or int(r.get("round_no") or 0) >= int(akhir[k].get("round_no") or 0):
                akhir[k] = r
        out += [_butuh(s, "md_sample", str(r.get("id") or r.get("round_no")), r.get("assessed_at"),
                       orang=kamus.pemegang("md_sample", s)["pic_id"], alasan=r.get("assess_note") or "",
                       pelanggan=s.get("customer_name") or "")
                for r in akhir.values() if r.get("result") in ("tolak", "revisi")]
    return out


async def _dikabarkan(ids: Optional[Set[str]]) -> Dict[str, List[str]]:
    """Pesanan khusus → tanggal yang sudah dikabarkan ke pelanggannya, urut waktu (tugas kabar yang ditandai selesai orang)."""
    out: Dict[str, List[str]] = {}
    async for t in db.todo_tasks.find({"aturan": "perkiraan_mundur", "status": "selesai", "ditutup_sistem": {"$ne": True},
                                       **_pilih(ids, "doc_ref.id")}, {"_id": 0, "doc_ref.id": 1, "sasaran": 1}).sort("done_at", 1):
        out.setdefault(t["doc_ref"]["id"], []).append(str(t.get("sasaran") or "").split("#")[0])
    return out


async def _perkiraan_mundur(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Pelanggan perlu dikabari bila perkiraan sekarang bukan yang terakhir ia dengar: mundur dari janji semula, atau berubah lagi
    (juga pulih) sesudah dikabari. Perkiraan yang pulih sebelum sempat dikabarkan tidak perlu dikabarkan."""
    from services.book_date import tanggal_panjang
    kabar = await _dikabarkan(ids)
    out = []
    async for od in db.special_orders.find(
            {"status": {"$nin": ["draft", "pending_approval", "rejected", "cancelled", "done"]},
             "$or": [{"perkiraan.mundur.ke": {"$exists": True}}, {"id": {"$in": sorted(kabar)}}], **_pilih(ids)}, {"_id": 0}):
        kira = od.get("perkiraan") or {}
        m = kira.get("mundur") or {}
        kini = str(kira.get("tanggal") or m.get("ke") or "")[:10]
        dengar = kabar.get(od["id"]) or []
        if not kini or (kini == dengar[-1] if dengar else not m.get("ke")):
            continue
        b = _butuh(od, "special_order", kini + (f"#{len(dengar)}" if dengar else ""), m.get("at") or kira.get("dihitung_at"),
                   orang=od.get("sales_id") or "", tanggal=tanggal_panjang(kini), alasan=m.get("sebab") or "")
        if dengar and kini < dengar[-1]:
            b.update(judul=f"Kabari {od.get('customer_name') or 'pelanggan'}: perkiraan {b['nomor']} kembali ke {tanggal_panjang(kini)}",
                     kabari=True)
            b["isian"]["alasan"] = f"pelanggan terakhir dikabari {tanggal_panjang(dengar[-1])}, perkiraannya sudah maju lagi"
        out.append(b)
    return out


async def _retur_diperiksa(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Barang retur sudah di gudang dan belum selesai diperiksa. Alur ringkas (qc2): begitu ada roll yang tiba di area QC,
    walau uangnya sudah selesai lebih dulu; alur lama: sesudah semua barangnya diterima."""
    from services.return_journey_service import receipt_progress
    out = []
    async for r in db.sales_returns.find({"status": {"$in": ["approved", "inspecting"]}, "flow": {"$ne": "qc2"}, **_pilih(ids)},
                                         {"_id": 0}):
        if not receipt_progress(r)["ready_for_qc"]:
            continue
        lokasi = list((r.get("roll_locations") or {}).values())
        tiba = max([str(x.get("at") or "") for x in lokasi] + [str(r.get("goods_arrived_at") or "")])
        out.append(_butuh(r, "sales_return", "", tiba or r.get("updated_at"), orang=r.get("created_by_id") or "",
                          gudang=next((x["warehouse_id"] for x in lokasi if x.get("warehouse_id")), "")))
    async for r in db.sales_returns.find({"flow": "qc2", "goods_counts.at_qc": {"$gt": 0}, "status": {"$nin": ["draft", "rejected", "cancelled"]},
                                          **_pilih(ids)}, {"_id": 0}):
        tiba = [x for x in (r.get("roll_locations") or {}).values() if x.get("is_qc_area")]
        out.append(_butuh(r, "sales_return", "", max([str(x.get("at") or "") for x in tiba], default="") or r.get("updated_at"),
                          orang=r.get("created_by_id") or "", gudang=next((x["warehouse_id"] for x in tiba if x.get("warehouse_id")), "")))
    return out


async def _faktur_lewat_tempo(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Per toko per PT per penanggung jawab tagih (aturan yang sama dengan papan tagih). Tanpa nominal di tugasnya. `cakup` =
    tagihan yang lewat tempo sekarang (pesanan + jatuh temponya). Pesanan tunai menunggu jedanya dulu (`ar.jeda_ingat_tunai_hari`), kecuali yang
    tugasnya sudah berjalan: jeda yang diperpanjang belakangan tidak berarti sudah dibayar."""
    from services.ar_aging_service import CATAT_DULU, dalam_jeda_tunai, pembaca_jeda_tunai, piutang_per_pesanan, sebut_tunai
    from services.penanggung_tagih import Penilai
    baris = [p for p in await piutang_per_pesanan(None, pelanggan=ids, tempo=True)
             if p["overdue"] > 0 and (ids is None or p["customer_id"] in ids)]
    jeda = pembaca_jeda_tunai()
    muda = {p["order_id"]: p["customer_id"] for p in baris if await dalam_jeda_tunai(p.get("tunai"), p.get("entity_id"), int(p.get("hari_lewat") or 0), jeda)}
    if muda:
        berjalan = {c.split("|", 1)[0] for t in await _aktif_pemicu("faktur_lewat_tempo", set(muda.values())) for c in t.get("cakup") or []}
        baris = [p for p in baris if p["order_id"] not in muda or p["order_id"] in berjalan]
    tunai = {p["order_id"]: p.get("number") or "" for p in baris if p.get("tunai")}
    penilai = Penilai()
    await penilai.muat(baris)
    hari_ini = date.fromisoformat(_hari_ini())
    kelompok: Dict[tuple, Dict[str, Set[str]]] = {}
    for p in baris:
        k = (p["customer_id"], p.get("entity_id") or "", penilai.penanggung_jawab(p) or "")
        kelompok.setdefault(k, {})[p["order_id"]] = set(p.get("tempo") or
                                                        [(hari_ini - timedelta(days=int(p.get("hari_lewat") or 0))).isoformat()])
    toko: Dict[str, Dict[str, Any]] = {}
    for grup in _per_kelompok(k[0] for k in kelompok):
        toko.update({c["id"]: c async for c in db.customers.find({"id": {"$in": grup}}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1})})
    out = []
    for (cid, ent, uid), tagihan in kelompok.items():
        c = toko.get(cid)
        if c:
            uang = sorted(tunai[o] for o in tagihan if o in tunai)
            b = _butuh({"id": cid, "entity_id": ent or c.get("entity_id"), "customer_id": cid,
                        "customer_name": (c.get("name") or "") + sebut_tunai(len(uang), len(tagihan))},
                       "customer", f"{ent}|{uid}", min(t for x in tagihan.values() for t in x), nomor=c.get("name") or "", orang=uid)
            out.append({**b, "cakup": sorted(f"{o}|{t}" for o, x in tagihan.items() for t in x),
                        "catatan": f"Pesanan tunai {', '.join(uang)}. {CATAT_DULU}" if uang else ""})
    return out


async def _di_status(pemicu: str, ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    _, jenis, status = pemicu.split(":", 2)
    m = kamus.JENIS[jenis]
    out = []
    async for d in db[m["koleksi"]].find({m["field"]: status, **m["saring"], **_pilih(ids)}, {"_id": 0}):
        if kamus.selesai(jenis, status, d):   # statusnya tetap, pekerjaannya sudah beres (retur beli yang sudah diterima pemasok)
            continue
        p = kamus.pemegang(jenis, d)
        if len(d.get("entity_ids") or []) > 1 and p["pic_id"]:   # dokumen beberapa PT: tugasnya di PT yang ditugaskan ke pemegangnya
            tugas = await _pt_akun(p["pic_id"])
            d["entity_ids"] = sorted(d["entity_ids"], key=lambda x: x not in tugas)
        # Kiriman yang belum berangkat dan ikut sebuah perjalanan disiapkan dan diberangkatkan dari layar perjalanannya.
        ikut = jenis == "logistics_delivery" and status in ("prepared", "loaded") and d.get("perjalanan_id")
        out.append(_butuh(d, jenis, "", d.get("updated_at") or d.get("created_at"), orang=p["pic_id"], gudang=p["warehouse_id"],
                          tanggal=p["due_at"][:10], kerjakan={"type": "perjalanan_kirim", "id": ikut} if ikut else None))
    return out


async def _pt_akun(uid: str) -> List[str]:
    from entity_scope import penugasan_pt
    u = await db.users.find_one({"id": uid}, {"_id": 0})
    return await penugasan_pt(u) if u else []


KEBUTUHAN: Dict[str, Callable[[Optional[Set[str]]], Awaitable[List[Dict[str, Any]]]]] = {
    "ambil_barang": _ambil_barang, "labdip_ditolak": _labdip_ditolak, "perkiraan_mundur": _perkiraan_mundur,
    "retur_diperiksa": _retur_diperiksa, "faktur_lewat_tempo": _faktur_lewat_tempo}


def _hari_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()


# ─── Penerima ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _boleh_menerima(uid: str, aturan: Dict[str, Any], entity_id: str) -> Optional[Dict[str, Any]]:
    """Akunnya bila ia boleh menerima tugas aturan ini di PT itu."""
    from dependencies import has_permission
    from services.todo_service import alasan_bukan_penerima
    u = await db.users.find_one({"id": uid}, {"_id": 0})
    if not u or await alasan_bukan_penerima(u, entity_id):
        return None
    return u if aturan["penerima"] != PEMEGANG or await has_permission(u, *aturan["izin"].split(".", 1)) else None


async def _penerima(aturan: Dict[str, Any], b: Dict[str, Any], orang: Optional[Dict[tuple, Any]] = None) -> Dict[str, Any]:
    """`{assignee…}` bila orangnya jelas dan boleh menerima; selain itu tugas tim pemegang izinnya di gudang asalnya.
    `orang` = ingatan satu putaran: satu sales bisa memegang ratusan tugas."""
    from access_modules import ACTION_LABEL, RESOURCE_LABEL
    from services.dokumen_kerja import boleh_lihat, muat
    orang = {} if orang is None else orang
    uid = ""
    if aturan["penerima"] == SALES_TOKO:
        uid = b["orang"] if b["doc_type"] == "customer" else ""
        if not uid and b["toko"]:
            c = await db.customers.find_one({"id": b["toko"]}, {"_id": 0, "assigned_sales_id": 1}) or {}
            uid = c.get("assigned_sales_id") or b["orang"]
        uid = uid or b["orang"]
    elif aturan["penerima"] == PEMEGANG:
        uid = b["orang"]
    res, _, act = aturan["izin"].partition(".")
    if uid:
        k = (uid, b["entity_id"])
        if k not in orang:
            orang[k] = await _boleh_menerima(uid, aturan, b["entity_id"])
        u = orang[k]
        if u and await boleh_lihat(u, b["doc_type"], await muat(b["doc_type"], b["doc_id"])):
            return {"assignee_id": u["id"], "assignee_name": u.get("name", "")}
    nama = ACTION_LABEL.get(aturan["izin"]) or f"{RESOURCE_LABEL.get(res, res)} — {ACTION_LABEL.get(act, act)}"
    return {"assignee_id": "", "assignee_name": "", "tim_izin": aturan["izin"], "tim_gudang_id": b["gudang"],
            "tim_nama": f"Tim {b['gudang_nama']}" if b["gudang_nama"] else f"Tim: {nama}"}


async def _kabari_tim(t: Dict[str, Any]) -> None:
    from services.notification_audience import resolve_recipients
    from services.notification_service import create_addressed
    from services.payment_code_service import label_tanggal
    from services.todo_service import _tim_saya
    from services.turn_notification_service import turn_roles
    res, _, act = t["tim_izin"].partition(".")
    alamat = {"permission": (res, act), "entity_id": t["entity_id"], "warehouse_id": t.get("tim_gudang_id") or ""}
    # Hanya yang tugasnya tampil di Giliran saya: pengawas dan petugas gudang lain tidak ikut dikabari.
    peran = await turn_roles({"permission": (res, act)})
    lain = [u["id"] for u in await resolve_recipients(**alamat) if u.get("role") not in peran or not await _tim_saya(u, t)]
    await create_addressed(**alamat, exclude_users=lain, notif_type="todo_assigned",
                           title=f"Tugas tim: {t['title'][:80]}", body=f"{t['tim_nama']} · tenggat {label_tanggal(t['due_date']) or '—'}.",
                           link="my-desk", ref=f"todo:{t['id']}", dedupe_scope="ever")


# ─── Menyamakan tugas dengan pekerjaan yang ada ─────────────────────────────────────────────────────────────────────
_KUNCI_JALAN: Dict[str, asyncio.Lock] = {}


def _id_tugas(pemicu: str, b: Dict[str, Any], putaran: int) -> str:
    kunci = "|".join([pemicu, b["doc_type"], b["doc_id"], b["sasaran"], str(putaran)])
    return "tdo_" + hashlib.sha256(kunci.encode()).hexdigest()[:16]


def _baru(sejak: str) -> bool:
    try:
        w = datetime.fromisoformat(str(sejak).replace("Z", "+00:00"))
    except ValueError:
        return False
    w = w if w.tzinfo else w.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - w <= timedelta(days=1)


async def _tugas_lama(pemicu: str, perlu: List[Dict[str, Any]]) -> Dict[tuple, List[Dict[str, Any]]]:
    """Tugas yang pernah ada untuk pekerjaan-pekerjaan ini, (dokumen, sasaran) → tugasnya. Satu kueri per kelompok dokumen."""
    out: Dict[tuple, List[Dict[str, Any]]] = {}
    for grup in _per_kelompok(b["doc_id"] for b in perlu):
        async for x in db.todo_tasks.find({"aturan": pemicu, "doc_ref.id": {"$in": grup}}, {
                "_id": 0, "id": 1, "status": 1, "ditutup_sistem": 1, "sasaran": 1, "cakup": 1, "done_at": 1, "doc_ref.id": 1}):
            out.setdefault((x["doc_ref"]["id"], x.get("sasaran") or ""), []).append(x)
    return out


def _sudah_ditangani(lama: List[Dict[str, Any]], b: Dict[str, Any]) -> bool:
    """Masih dikerjakan, atau sudah ditutup orang untuk pekerjaan yang sama. Tugas bercakupan (`cakup`) yang ditutup orang hanya
    menutup tagihan yang waktu itu dicakupnya; tugas lama tanpa catatan dianggap mencakup yang jatuh tempo sebelum ditutup."""
    from services import todo_service as td
    if any(x["status"] in td.AKTIF for x in lama):
        return True
    oleh_orang = [x for x in lama if not x.get("ditutup_sistem")]
    if not oleh_orang or not b.get("cakup"):
        return bool(oleh_orang)
    dicakup = {c for x in oleh_orang for c in x.get("cakup") or []}
    tanpa_catatan = max((str(x.get("done_at") or "")[:10] for x in oleh_orang if not x.get("cakup")), default="")
    return all(c in dicakup or c.rsplit("|", 1)[-1] < tanpa_catatan for c in b["cakup"])


async def _lahirkan(pemicu: str, aturan: Dict[str, Any], b: Dict[str, Any], orang: Dict[tuple, Any]) -> bool:
    from services import todo_service as td
    lama = (await _tugas_lama(pemicu, [b])).get((b["doc_id"], b["sasaran"])) or []   # dibaca lagi tepat sebelum menulis
    if _sudah_ditangani(lama, b):
        return False
    if b["gudang"] and not b["gudang_nama"]:
        w = await db.warehouses.find_one({"id": b["gudang"]}, {"_id": 0, "name": 1}) or {}
        b["gudang_nama"] = b["isian"]["gudang"] = w.get("name") or ""
    hari = int(aturan.get("tenggat_hari") or 0)
    tenggat = (date.fromisoformat(_hari_ini()) + timedelta(days=hari)).isoformat() if hari else ""
    t = td.dokumen_tugas(
        tid=_id_tugas(pemicu, b, len(lama)), entity_id=b["entity_id"],
        judul=str(b.get("judul") or "")[:200] or _isi_teks(aturan["tugas"], b["isian"]) or label_pemicu(pemicu),
        catatan=(b.get("catatan") or (f"Alasan: {b['isian']['alasan']}" if b["isian"].get("alasan") else ""))[:td.BATAS_CATATAN], tenggat=tenggat,
        pemberi=SISTEM, sumber=td.OTOMATIS, aturan=pemicu, aturan_label=label_pemicu(pemicu), sasaran=b["sasaran"],
        doc_ref={"type": b["doc_type"], "id": b["doc_id"], "number": b["nomor"]}, gudang_id=b["gudang"], gudang_nama=b["gudang_nama"],
        kerjakan=b["kerjakan"], izin_kerja=aturan["izin"] if aturan["penerima"] != SALES_TOKO else "",
        **({"cakup": b["cakup"]} if b.get("cakup") else {}),
        selesai_otomatis=aturan["selesai_bila"] == OTOMATIS, **await _penerima(aturan, b, orang))
    r = await db.todo_tasks.update_one({"_id": t["id"]}, {"$setOnInsert": t}, upsert=True)
    if not r.upserted_id:
        return False
    if _baru(b["sejak"]) and (b.get("kabari") or (PEMICU.get(pemicu) or {}).get("kabari", True)):
        await _kabari_penerima(t)
    _sinyal(t["entity_id"])
    return True


async def _kabari_penerima(t: Dict[str, Any]) -> None:
    from services import todo_service as td
    try:
        await (td._beri_tahu_tugas(t, SISTEM) if t["assignee_id"] else _kabari_tim(t))
    except Exception as exc:  # noqa: BLE001 — tugasnya sudah ada di Kotak Kerja; kabarnya tambahan
        log.warning("[tugas_otomatis] kabar %s gagal: %s", t["id"], exc)


def _sinyal(entity_id: str) -> None:
    try:
        from services.live_bus import bus
        bus.publish(["todo"], entity_ids=[entity_id] if entity_id else (), exact=False)
    except Exception as exc:  # noqa: BLE001 — layar tetap menyegarkan diri berkala
        log.debug("[tugas_otomatis] sinyal live dilewati: %s", exc)


async def _tutup(t: Dict[str, Any], status: str, sebab: str) -> None:
    from services import todo_service as td
    r = await db.todo_tasks.update_one({"id": t["id"], "status": {"$in": list(td.AKTIF)}}, {"$set": {
        "status": status, "done_at": now_iso(), "done_by": td.DITUTUP_SISTEM, "done_by_id": "", "ditutup_sistem": True,
        "alasan_batal" if status == td.STATUS_BATAL else "alasan_selesai": sebab, "updated_at": now_iso()}})
    if r.modified_count:
        _sinyal(t.get("entity_id") or "")


async def _akhir_dokumen(tugas: List[Dict[str, Any]]) -> Dict[tuple, str]:
    """(jenis, id) dokumen tugas-tugas ini → 'batal' / 'selesai' bila dokumennya sudah ditutup, '' bila masih berjalan."""
    per_jenis: Dict[str, Set[str]] = {}
    for t in tugas:
        ref = t.get("doc_ref") or {}
        if ref.get("type") in kamus.JENIS:
            per_jenis.setdefault(ref["type"], set()).add(str(ref.get("id")))
    out: Dict[tuple, str] = {}
    for jenis, ids in per_jenis.items():
        m = kamus.JENIS[jenis]
        for grup in _per_kelompok(ids):
            out.update({(jenis, i): "batal" for i in grup})   # dokumennya sudah tidak ada
            async for d in db[m["koleksi"]].find({"id": {"$in": grup}}, {"_id": 0}):
                status = str(d.get(m["field"]) or "")
                out[(jenis, d["id"])] = "batal" if status in ("cancelled", "rejected", "expired", "void") \
                    else "selesai" if kamus.selesai(jenis, status, d) else ""
    return out


async def _aktif_pemicu(pemicu: str, ids: Optional[Set[str]] = None, **saring: Any) -> List[Dict[str, Any]]:
    from services import todo_service as td
    return [t async for t in db.todo_tasks.find({"aturan": pemicu, "status": {"$in": list(td.AKTIF)}, **_pilih(ids, "doc_ref.id"), **saring}, {
        "_id": 0, "id": 1, "entity_id": 1, "doc_ref": 1, "sasaran": 1, "selesai_otomatis": 1, "assignee_id": 1, "cakup": 1, "note": 1})]


async def selaras(pemicu: str, ids: Optional[Iterable[str]] = None) -> Dict[str, int]:
    """Samakan tugas satu pemicu dengan pekerjaan yang ada (semua dokumen, atau hanya `ids`)."""
    from services import todo_service as td
    ids = {str(i) for i in ids if i} if ids is not None else None
    if ids is not None and not ids:
        return {"dibuat": 0, "ditutup": 0}
    dibuat = ditutup = 0
    aturan: Dict[str, Dict[str, Any]] = {}

    async def berlaku(entity_id: str) -> Dict[str, Any]:
        if entity_id not in aturan:
            aturan[entity_id] = (await aturan_untuk(entity_id)).get(pemicu) or {}
        return aturan[entity_id]

    async with _KUNCI_JALAN.setdefault(pemicu, asyncio.Lock()):
        baca = KEBUTUHAN.get(pemicu) or (lambda x: _di_status(pemicu, x))
        perlu = {(b["doc_id"], b["sasaran"]): b for b in await baca(ids) if (await berlaku(b["entity_id"])).get("aktif")}

        def hilang(t: Dict[str, Any]) -> bool:
            return ((t.get("doc_ref") or {}).get("id"), t.get("sasaran")) not in perlu
        aktif = await _aktif_pemicu(pemicu, ids)
        calon = [t for t in aktif if hilang(t)]
        if calon and ids is None:
            # Bukti dari dokumennya sendiri: dokumen tugas yang akan ditutup dibaca ulang, bukan disimpulkan dari daftar di atas.
            for grup in _per_kelompok(t["doc_ref"]["id"] for t in calon):
                perlu.update({(b["doc_id"], b["sasaran"]): b for b in await baca(set(grup)) if (await berlaku(b["entity_id"])).get("aktif")})
            calon = [t for t in calon if hilang(t)]
        ditutup = await _tutup_yang_selesai(pemicu, calon, {k[0] for k in perlu}, berlaku)
        lama = await _tugas_lama(pemicu, list(perlu.values()))
        orang: Dict[tuple, Any] = {}
        for k, b in perlu.items():
            if not _sudah_ditangani(lama.get(k) or [], b):
                dibuat += await _lahirkan(pemicu, await berlaku(b["entity_id"]), b, orang)
        for t in aktif:   # tugas menagih yang masih berjalan mencakup tagihan yang lewat tempo sekarang
            b = perlu.get((t["doc_ref"]["id"], t.get("sasaran")))
            if b and b.get("cakup") and b["cakup"] != t.get("cakup"):
                # pesanan tunai masuk atau keluar dari cakupannya: judul dan catatannya ikut menyebut atau berhenti menyebut
                sebut = {"title": _isi_teks((await berlaku(b["entity_id"]))["tugas"], b["isian"]), "note": b["catatan"][:td.BATAS_CATATAN]} \
                    if b.get("catatan") or t.get("note") else {}
                await db.todo_tasks.update_one({"id": t["id"]}, {"$set": {"cakup": b["cakup"], **sebut}})
    return {"dibuat": dibuat, "ditutup": ditutup}


async def _tutup_yang_selesai(pemicu: str, calon: List[Dict[str, Any]], dok_hidup: Set[str],
                              berlaku: Callable[[str], Awaitable[Dict[str, Any]]]) -> int:
    """Tutup tugas yang pekerjaannya sudah tidak ada menurut dokumennya; alasannya dari keadaan dokumen itu."""
    from services import todo_service as td
    if not calon:
        return 0
    akhir, nonaktif = await _akhir_dokumen(calon), await td.akun_nonaktif(t.get("assignee_id") for t in calon)
    n = 0
    for t in calon:
        ref = t.get("doc_ref") or {}
        keadaan, pengganti = akhir.get((ref.get("type"), ref.get("id")), ""), ref.get("id") in dok_hidup
        if not (await berlaku(t["entity_id"])).get("aktif"):
            hasil = (td.STATUS_BATAL, "Aturan tugas otomatisnya dimatikan.")
        elif keadaan == "batal":
            hasil = (td.STATUS_BATAL, "Dokumennya dibatalkan.")
        elif pengganti and t.get("assignee_id") in nonaktif:
            hasil = (td.STATUS_BATAL, "Penerimanya sudah tidak aktif, pekerjaannya dipindahkan ke tugas baru.")
        elif t.get("selesai_otomatis"):
            hasil = (td.STATUS_SELESAI, "Pekerjaan di dokumennya sudah selesai.")
        elif pengganti:
            hasil = (td.STATUS_BATAL, "Digantikan tugas yang lebih baru untuk dokumen yang sama.")
        elif keadaan:
            hasil = (td.STATUS_BATAL, "Dokumennya sudah selesai.")
        elif (PEMICU.get(pemicu) or {}).get("hilang"):
            hasil = (td.STATUS_BATAL, PEMICU[pemicu]["hilang"])
        else:
            continue   # ditandai selesai oleh pelaksananya sendiri
        await _tutup(t, *hasil)
        n += 1
    return n


# ─── Penerima yang tidak aktif lagi ─────────────────────────────────────────────────────────────────────────────────
async def penerima_nonaktif() -> int:
    """Tugas yang dipegang akun nonaktif: yang otomatis dicarikan penerima lagi menurut aturannya (biasanya kembali ke timnya),
    yang dibuat orang dikabarkan sekali ke pemberinya. → banyak tugas yang berpindah."""
    from services import todo_service as td
    nonaktif = sorted(await td.akun_nonaktif(await db.todo_tasks.distinct(
        "assignee_id", {"status": {"$in": list(td.AKTIF)}, "assignee_id": {"$nin": ["", None]}})))
    if not nonaktif:
        return 0
    saring = {"status": {"$in": list(td.AKTIF)}, "assignee_id": {"$in": nonaktif}}
    async for t in db.todo_tasks.find({**saring, "source": {"$ne": td.OTOMATIS}}, {"_id": 0}):
        await td.kabari_penerima_nonaktif(t)
    pindah = 0
    berlaku: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for pemicu in await db.todo_tasks.distinct("aturan", {**saring, "source": td.OTOMATIS}):
        if pemicu not in PEMICU and pemicu not in pemicu_status():
            continue
        baca = KEBUTUHAN.get(pemicu) or (lambda x, p=pemicu: _di_status(p, x))
        tugas = await _aktif_pemicu(pemicu, assignee_id={"$in": nonaktif})
        for grup in _per_kelompok(t["doc_ref"]["id"] for t in tugas):
            perlu = {(b["doc_id"], b["sasaran"]): b for b in await baca(set(grup))}
            for t in tugas:
                b = perlu.get((t["doc_ref"]["id"], t.get("sasaran")))
                if b and t["entity_id"] not in berlaku:
                    berlaku[t["entity_id"]] = await aturan_untuk(t["entity_id"])
                baris = berlaku[t["entity_id"]].get(pemicu) if b else None
                if not baris or not baris.get("aktif"):
                    continue   # pekerjaannya sudah tidak ada: ditutup `selaras`
                baru = {"tim_izin": "", "tim_gudang_id": "", "tim_nama": "", **await _penerima(baris, b), "jawaban": "", "updated_at": now_iso()}
                t2 = await db.todo_tasks.find_one_and_update({"id": t["id"], "assignee_id": t["assignee_id"], "status": {"$in": list(td.AKTIF)}},
                                                             {"$set": baru}, return_document=True, projection={"_id": 0})
                if t2:
                    pindah += 1
                    await _kabari_penerima(t2)
                    _sinyal(t2["entity_id"])
    return pindah


async def _pemicu_dipakai() -> List[str]:
    """Pemicu bawaan + pemicu status yang dipakai aturan grup/PT mana pun atau masih punya tugas terbuka."""
    from services import todo_service as td
    pakai: Set[str] = set(await db.todo_tasks.distinct("aturan", {"source": td.OTOMATIS, "status": {"$in": list(td.AKTIF)}}))
    for e in ["", *[x["id"] async for x in db.business_entities.find({}, {"_id": 0, "id": 1})]]:
        pakai |= {p for p, b in (await aturan_untuk(e)).items() if b.get("aktif")}
    status = pemicu_status()
    return [*PEMICU, *sorted(p for p in pakai if p in status)]


# ─── Seketika: sesudah dokumennya berubah ───────────────────────────────────────────────────────────────────────────
_ANTRE: Set[asyncio.Task] = set()
#: Toko yang saldonya baru berubah. Satu kwitansi menyentuh saldonya beberapa kali, dan job malam mengubah ratusan toko sekaligus:
#: dikumpulkan sebentar lalu dibaca dalam satu putaran.
_TOKO: Set[str] = set()
JEDA_TOKO = 1.0


async def sesudah_dokumen(koleksi: str, doc_id: str) -> None:
    """Dipanggil di latar sesudah dokumen disentuh. Tidak melempar."""
    try:
        for pemicu in await _pemicu_dipakai():
            if pemicu.startswith(AWALAN_STATUS):
                cocok = kamus.JENIS[pemicu.split(":", 2)[1]]["koleksi"] == koleksi
            else:
                cocok = koleksi in PEMICU[pemicu]["koleksi"]
            if not cocok:
                continue
            did = doc_id
            if pemicu == "ambil_barang" and koleksi == "wms_tasks":
                did = (await db.wms_tasks.find_one({"id": doc_id}, {"_id": 0, "order_id": 1}) or {}).get("order_id") or ""
            await selaras(pemicu, [did])
    except Exception as exc:  # noqa: BLE001 — aksi utamanya sudah selesai; sapuan 5 menit mengulang
        log.warning("[tugas_otomatis] %s/%s gagal, diulang sapuan berikutnya: %s", koleksi, doc_id, exc)


def _latar(kerja: Any) -> None:
    t = asyncio.get_running_loop().create_task(kerja)
    _ANTRE.add(t)
    t.add_done_callback(_ANTRE.discard)


def pasang() -> None:
    """Daftarkan pendengar kejadian dokumen (sekali, saat server menyala)."""
    from services import doc_events
    if _dengar not in doc_events.PENDENGAR:
        doc_events.PENDENGAR.append(_dengar)


def _dengar(koleksi: str, doc_id: str) -> None:
    if koleksi != "customer_balances":
        _latar(sesudah_dokumen(koleksi, doc_id))
        return
    if not _TOKO:
        _latar(_toko_terkumpul())
    _TOKO.add(doc_id)


async def _toko_terkumpul() -> None:
    try:
        await asyncio.sleep(JEDA_TOKO)
        ids = set(_TOKO)
        _TOKO.clear()
        await selaras("faktur_lewat_tempo", ids)
    except Exception as exc:  # noqa: BLE001 — pembayarannya sudah tercatat; sapuan per jam mengulang
        log.warning("[tugas_otomatis] tagihan lewat tempo gagal disamakan, diulang sapuan berikutnya: %s", exc)


# ─── Sapuan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
_PIUTANG_TERAKHIR = {"jam": ""}


async def job_sapuan(semua: bool = False) -> Dict[str, Any]:
    """Penjadwal tiap 5 menit. Tagihan lewat tempo dihitung sekali per jam (atau `semua`): hitungannya berat dan berubah harian."""
    dibuat = ditutup = pindah = 0
    gagal: List[str] = []
    jam = now_iso()[:13]
    try:
        pindah = await penerima_nonaktif()
    except Exception as exc:  # noqa: BLE001 — sapuan pemicunya tetap berjalan; dilaporkan di hasil job
        log.exception("[tugas_otomatis] penerima nonaktif gagal diperiksa")
        gagal.append(f"Penerima nonaktif: {exc}")
    for pemicu in await _pemicu_dipakai():
        if pemicu == "faktur_lewat_tempo" and not semua and _PIUTANG_TERAKHIR["jam"] == jam:
            continue
        try:
            r = await selaras(pemicu)
        except Exception as exc:  # noqa: BLE001 — satu pemicu rusak tidak menahan pemicu lain; dilaporkan di hasil job
            log.exception("[tugas_otomatis] pemicu %s gagal", pemicu)
            gagal.append(f"{label_pemicu(pemicu)}: {exc}")
            continue
        if pemicu == "faktur_lewat_tempo":
            _PIUTANG_TERAKHIR["jam"] = jam
        dibuat, ditutup = dibuat + r["dibuat"], ditutup + r["ditutup"]
    return {"created": dibuat, "closed": ditutup, "moved": pindah, "gagal": gagal,
            "detail": f"{dibuat} tugas dibuat, {ditutup} ditutup" + (f", {pindah} dipindahkan" if pindah else "") + (f"; gagal: {'; '.join(gagal)}" if gagal else "")}
