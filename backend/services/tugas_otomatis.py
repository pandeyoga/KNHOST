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
* Tugas yang ditutup orang tidak dibuat lagi untuk pekerjaan yang sama; yang ditutup sistem dibuat lagi bila pekerjaannya
  muncul kembali (putaran berikutnya).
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
BATAS_DOKUMEN = 1000
AWALAN_STATUS = "status:"

#: Pemicu bawaan. `koleksi` = perubahan dokumen mana yang memeriksanya seketika.
PEMICU: Dict[str, Dict[str, Any]] = {
    "ambil_barang": {"label": "Pesanan disahkan, barang siap diambil", "koleksi": ("sales_orders", "wms_tasks"), "kabari": False},
    "labdip_ditolak": {"label": "Labdip atau sample ditolak", "koleksi": ("md_samples",), "kabari": True},
    "perkiraan_mundur": {"label": "Perkiraan selesai pesanan khusus mundur", "koleksi": ("special_orders",), "kabari": False},
    "retur_diperiksa": {"label": "Barang retur sudah di gudang", "koleksi": ("sales_returns",), "kabari": False},
    "faktur_lewat_tempo": {"label": "Tagihan toko lewat jatuh tempo", "koleksi": (), "kabari": False},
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
    return {"entity_id": dok.get("entity_id") or "", "doc_type": jenis, "doc_id": dok["id"], "nomor": nomor, "sasaran": sasaran,
            "sejak": str(sejak or ""), "gudang": gudang, "gudang_nama": gudang_nama, "orang": orang,
            "kerjakan": kerjakan,   # tempat mengerjakannya bila bukan layar dokumennya
            "toko": str(dok.get("customer_id") or ""),
            "isian": {"nomor": nomor, "pelanggan": dok.get("customer_name") or "", "gudang": gudang_nama, **isian}}


def _pilih(ids: Optional[Set[str]], kolom: str = "id") -> Dict[str, Any]:
    return {kolom: {"$in": sorted(ids)}} if ids is not None else {}


async def _ambil_barang(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Per pesanan per gudang asal: masih ada roll yang belum diambil. Tugas gudang yang masih "terjadwal" (ditahan sampai
    tanggal/pembayarannya) belum waktunya diambil."""
    from services.outbound_task_state import EPS
    kelompok: Dict[tuple, Dict[str, Any]] = {}
    async for t in db.wms_tasks.find(
            {"flow_type": "outbound", "status": {"$in": ["created", "picking", "escalated", "partially_shipped"]},
             "task_subtype": {"$ne": "sample_cut"}, "order_id": {"$nin": ["", None]}, **_pilih(ids, "order_id")},
            {"_id": 0, "id": 1, "order_id": 1, "order_number": 1, "entity_id": 1, "warehouse_id": 1, "warehouse_name": 1, "created_at": 1,
             "status": 1, "quantity": 1, "picked_qty": 1}).sort("created_at", 1).limit(BATAS_DOKUMEN):
        if t["status"] == "partially_shipped" and float(t.get("picked_qty") or 0) >= float(t.get("quantity") or 0) - EPS:
            continue   # semuanya sudah diambil, tinggal dikirim
        kelompok.setdefault((t["order_id"], t.get("warehouse_id") or ""), t)
    pesanan = {o["id"]: o async for o in db.sales_orders.find(
        {"id": {"$in": sorted({k[0] for k in kelompok})}}, {"_id": 0, "id": 1, "customer_id": 1, "customer_name": 1, "sales_id": 1})}
    return [_butuh({**(pesanan.get(oid) or {}), "id": oid, "entity_id": t.get("entity_id")}, "sales_order", wid, t.get("created_at"),
                   nomor=t.get("order_number") or "", gudang=wid, gudang_nama=t.get("warehouse_name") or "",
                   orang=(pesanan.get(oid) or {}).get("sales_id") or "", kerjakan={"type": "wms_task", "id": t["id"]})
            for (oid, wid), t in kelompok.items()]


async def _labdip_ditolak(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Putaran terakhir satu mitra ditolak / minta revisi, dan putaran berikutnya belum dibuka."""
    out = []
    async for s in db.md_samples.find({"status": {"$nin": ["decided", "cancelled", "draft"]},
                                       "rounds.result": {"$in": ["tolak", "revisi"]}, **_pilih(ids)}, {"_id": 0}).limit(BATAS_DOKUMEN):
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


async def _perkiraan_mundur(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    from services.book_date import tanggal_panjang
    out = []
    async for od in db.special_orders.find({"status": {"$nin": ["draft", "pending_approval", "rejected", "cancelled", "done"]},
                                            "perkiraan.mundur.ke": {"$exists": True}, **_pilih(ids)}, {"_id": 0}).limit(BATAS_DOKUMEN):
        m = od["perkiraan"]["mundur"] or {}
        if m.get("ke"):
            out.append(_butuh(od, "special_order", str(m["ke"]), m.get("at"), orang=od.get("sales_id") or "",
                              tanggal=tanggal_panjang(m["ke"]), alasan=m.get("sebab") or ""))
    return out


async def _retur_diperiksa(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Barang retur sudah di gudang dan belum selesai diperiksa. Alur ringkas (qc2): begitu ada roll yang tiba di area QC,
    walau uangnya sudah selesai lebih dulu; alur lama: sesudah semua barangnya diterima."""
    from services.return_journey_service import receipt_progress
    out = []
    async for r in db.sales_returns.find({"status": {"$in": ["approved", "inspecting"]}, "flow": {"$ne": "qc2"}, **_pilih(ids)},
                                         {"_id": 0}).limit(BATAS_DOKUMEN):
        if not receipt_progress(r)["ready_for_qc"]:
            continue
        lokasi = list((r.get("roll_locations") or {}).values())
        tiba = max([str(x.get("at") or "") for x in lokasi] + [str(r.get("goods_arrived_at") or "")])
        out.append(_butuh(r, "sales_return", "", tiba or r.get("updated_at"), orang=r.get("created_by_id") or "",
                          gudang=next((x["warehouse_id"] for x in lokasi if x.get("warehouse_id")), "")))
    async for r in db.sales_returns.find({"flow": "qc2", "goods_counts.at_qc": {"$gt": 0}, "status": {"$nin": ["draft", "rejected", "cancelled"]},
                                          **_pilih(ids)}, {"_id": 0}).limit(BATAS_DOKUMEN):
        tiba = [x for x in (r.get("roll_locations") or {}).values() if x.get("is_qc_area")]
        out.append(_butuh(r, "sales_return", "", max([str(x.get("at") or "") for x in tiba], default="") or r.get("updated_at"),
                          orang=r.get("created_by_id") or "", gudang=next((x["warehouse_id"] for x in tiba if x.get("warehouse_id")), "")))
    return out


async def _faktur_lewat_tempo(ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    """Per toko per PT per penanggung jawab tagih (aturan yang sama dengan papan tagih). Tanpa nominal di tugasnya."""
    from services.ar_aging_service import piutang_per_pesanan
    from services.penanggung_tagih import Penilai
    baris = [p for p in await piutang_per_pesanan(None) if p["overdue"] > 0 and (ids is None or p["customer_id"] in ids)]
    penilai = Penilai()
    await penilai.muat(baris)
    kelompok: Dict[tuple, int] = {}
    for p in baris:
        k = (p["customer_id"], p.get("entity_id") or "", penilai.penanggung_jawab(p) or "")
        kelompok[k] = max(kelompok.get(k, 0), int(p.get("hari_lewat") or 0))
    toko = {c["id"]: c async for c in db.customers.find({"id": {"$in": sorted({k[0] for k in kelompok})}},
                                                        {"_id": 0, "id": 1, "name": 1, "entity_id": 1})}
    hari_ini = date.fromisoformat(_hari_ini())
    out = []
    for (cid, ent, uid), lewat in kelompok.items():
        c = toko.get(cid)
        if c:
            out.append(_butuh({"id": cid, "entity_id": ent or c.get("entity_id"), "customer_id": cid, "customer_name": c.get("name")},
                              "customer", f"{ent}|{uid}", (hari_ini - timedelta(days=lewat)).isoformat(), nomor=c.get("name") or "",
                              orang=uid))
    return out


async def _di_status(pemicu: str, ids: Optional[Set[str]]) -> List[Dict[str, Any]]:
    _, jenis, status = pemicu.split(":", 2)
    m = kamus.JENIS[jenis]
    out = []
    async for d in db[m["koleksi"]].find({m["field"]: status, **m["saring"], **_pilih(ids)}, {"_id": 0}) \
            .sort("updated_at", -1).limit(BATAS_DOKUMEN):
        if kamus.selesai(jenis, status, d):   # statusnya tetap, pekerjaannya sudah beres (retur beli yang sudah diterima pemasok)
            continue
        p = kamus.pemegang(jenis, d)
        out.append(_butuh(d, jenis, "", d.get("updated_at") or d.get("created_at"), orang=p["pic_id"], gudang=p["warehouse_id"],
                          tanggal=p["due_at"][:10]))
    return out


KEBUTUHAN: Dict[str, Callable[[Optional[Set[str]]], Awaitable[List[Dict[str, Any]]]]] = {
    "ambil_barang": _ambil_barang, "labdip_ditolak": _labdip_ditolak, "perkiraan_mundur": _perkiraan_mundur,
    "retur_diperiksa": _retur_diperiksa, "faktur_lewat_tempo": _faktur_lewat_tempo}


def _hari_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()


# ─── Penerima ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _penerima(aturan: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """`{assignee…}` bila orangnya jelas dan boleh menerima; selain itu tugas tim pemegang izinnya di gudang asalnya."""
    from access_modules import ACTION_LABEL, RESOURCE_LABEL
    from dependencies import has_permission
    from services.dokumen_kerja import boleh_lihat, muat
    from services.todo_service import alasan_bukan_penerima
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
        u = await db.users.find_one({"id": uid}, {"_id": 0})
        if u and not await alasan_bukan_penerima(u, b["entity_id"]) \
                and (aturan["penerima"] != PEMEGANG or await has_permission(u, res, act)) \
                and await boleh_lihat(u, b["doc_type"], await muat(b["doc_type"], b["doc_id"])):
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


async def _lahirkan(pemicu: str, aturan: Dict[str, Any], b: Dict[str, Any]) -> bool:
    from services import todo_service as td
    lama = await db.todo_tasks.find({"aturan": pemicu, "doc_ref.id": b["doc_id"], "sasaran": b["sasaran"]},
                                    {"_id": 0, "status": 1, "done_by_id": 1, "ditutup_sistem": 1}).to_list(200)
    if any(x["status"] in td.AKTIF for x in lama) or any(not x.get("ditutup_sistem") for x in lama):
        return False   # masih dikerjakan, atau sudah ditutup orang untuk pekerjaan yang sama
    if b["gudang"] and not b["gudang_nama"]:
        w = await db.warehouses.find_one({"id": b["gudang"]}, {"_id": 0, "name": 1}) or {}
        b["gudang_nama"] = b["isian"]["gudang"] = w.get("name") or ""
    hari = int(aturan.get("tenggat_hari") or 0)
    tenggat = (date.fromisoformat(_hari_ini()) + timedelta(days=hari)).isoformat() if hari else ""
    t = td.dokumen_tugas(
        tid=_id_tugas(pemicu, b, len(lama)), entity_id=b["entity_id"], judul=_isi_teks(aturan["tugas"], b["isian"]) or label_pemicu(pemicu),
        catatan=(f"Alasan: {b['isian']['alasan']}" if b["isian"].get("alasan") else "")[:td.BATAS_CATATAN], tenggat=tenggat,
        pemberi=SISTEM, sumber=td.OTOMATIS, aturan=pemicu, aturan_label=label_pemicu(pemicu), sasaran=b["sasaran"],
        doc_ref={"type": b["doc_type"], "id": b["doc_id"], "number": b["nomor"]}, gudang_id=b["gudang"], gudang_nama=b["gudang_nama"],
        kerjakan=b["kerjakan"],
        selesai_otomatis=aturan["selesai_bila"] == OTOMATIS, **await _penerima(aturan, b))
    r = await db.todo_tasks.update_one({"_id": t["id"]}, {"$setOnInsert": t}, upsert=True)
    if not r.upserted_id:
        return False
    if _baru(b["sejak"]) and (PEMICU.get(pemicu) or {}).get("kabari", True):
        try:
            await (td._beri_tahu_tugas(t, SISTEM) if t["assignee_id"] else _kabari_tim(t))
        except Exception as exc:  # noqa: BLE001 — tugasnya sudah ada di Kotak Kerja; kabarnya tambahan
            log.warning("[tugas_otomatis] kabar %s gagal: %s", t["id"], exc)
    _sinyal(t["entity_id"])
    return True


def _sinyal(entity_id: str) -> None:
    try:
        from services.live_bus import bus
        bus.publish(["todo"], entity_ids=[entity_id] if entity_id else (), exact=False)
    except Exception as exc:  # noqa: BLE001 — layar tetap menyegarkan diri berkala
        log.debug("[tugas_otomatis] sinyal live dilewati: %s", exc)


async def _tutup(t: Dict[str, Any], status: str, sebab: str) -> None:
    from services import todo_service as td
    r = await db.todo_tasks.update_one({"id": t["id"], "status": {"$in": list(td.AKTIF)}}, {"$set": {
        "status": status, "done_at": now_iso(), "done_by": t.get("assignee_name") or "Sistem", "done_by_id": "", "ditutup_sistem": True,
        "alasan_batal" if status == td.STATUS_BATAL else "alasan_selesai": sebab, "updated_at": now_iso()}})
    if r.modified_count:
        _sinyal(t.get("entity_id") or "")


async def _akhir_dokumen(t: Dict[str, Any]) -> str:
    """'' bila dokumennya masih berjalan; 'batal' / 'selesai' bila sudah ditutup."""
    ref = t.get("doc_ref") or {}
    m = kamus.JENIS.get(ref.get("type") or "")
    if not m:
        return ""
    d = await db[m["koleksi"]].find_one({"id": ref.get("id")}, {"_id": 0})
    status = str((d or {}).get(m["field"]) or "")
    if not d or status in ("cancelled", "rejected", "expired", "void"):
        return "batal"
    return "selesai" if kamus.selesai(ref["type"], status, d) else ""


async def selaras(pemicu: str, ids: Optional[Iterable[str]] = None) -> Dict[str, int]:
    """Samakan tugas satu pemicu dengan pekerjaan yang ada (semua dokumen, atau hanya `ids`)."""
    from services import todo_service as td
    ids = {str(i) for i in ids if i} if ids is not None else None
    if ids is not None and not ids:
        return {"dibuat": 0, "ditutup": 0}
    dibuat = ditutup = 0
    async with _KUNCI_JALAN.setdefault(pemicu, asyncio.Lock()):
        baca = KEBUTUHAN.get(pemicu) or (lambda x: _di_status(pemicu, x))
        semua = await baca(ids)
        aturan = {e: (await aturan_untuk(e)).get(pemicu) or {} for e in {b["entity_id"] for b in semua}}
        perlu = [b for b in semua if aturan[b["entity_id"]].get("aktif")]
        hidup = {(b["doc_id"], b["sasaran"]) for b in perlu}
        dok_hidup = {b["doc_id"] for b in perlu}
        async for t in db.todo_tasks.find({"aturan": pemicu, "status": {"$in": list(td.AKTIF)}, **_pilih(ids, "doc_ref.id")}, {"_id": 0}):
            did = (t.get("doc_ref") or {}).get("id")
            if (did, t.get("sasaran")) in hidup:
                continue
            baris = aturan.get(t["entity_id"]) or (await aturan_untuk(t["entity_id"])).get(pemicu) or {}
            akhir = await _akhir_dokumen(t)
            if not baris.get("aktif"):
                await _tutup(t, td.STATUS_BATAL, "Aturan tugas otomatisnya dimatikan.")
            elif akhir == "batal":
                await _tutup(t, td.STATUS_BATAL, "Dokumennya dibatalkan.")
            elif t.get("selesai_otomatis"):
                await _tutup(t, td.STATUS_SELESAI, "Pekerjaan di dokumennya sudah selesai.")
            elif did in dok_hidup:
                await _tutup(t, td.STATUS_BATAL, "Digantikan tugas yang lebih baru untuk dokumen yang sama.")
            elif akhir:
                await _tutup(t, td.STATUS_BATAL, "Dokumennya sudah selesai.")
            else:
                continue   # ditandai selesai oleh pelaksananya sendiri
            ditutup += 1
        for b in perlu:
            dibuat += await _lahirkan(pemicu, aturan[b["entity_id"]], b)
    return {"dibuat": dibuat, "ditutup": ditutup}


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
_PIUTANG = {"dijadwalkan": False}
JEDA_PIUTANG = 20.0
#: Penerimaan uang mengubah tagihan toko; hitungan piutang dibaca sekali sesudah jeda, bukan tiap kejadian.
KOLEKSI_PIUTANG = ("ar_receipts", "credit_notes")


async def sesudah_dokumen(koleksi: str, doc_id: str) -> None:
    """Dipanggil di latar sesudah dokumen disentuh. Tidak melempar."""
    try:
        if koleksi in KOLEKSI_PIUTANG:
            _jadwalkan_piutang()
            return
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


def _jadwalkan_piutang() -> None:
    if _PIUTANG["dijadwalkan"]:
        return
    _PIUTANG["dijadwalkan"] = True

    async def jalan() -> None:
        try:
            await asyncio.sleep(JEDA_PIUTANG)
            await selaras("faktur_lewat_tempo")
        except Exception as exc:  # noqa: BLE001
            log.warning("[tugas_otomatis] tagihan lewat tempo gagal disamakan: %s", exc)
        finally:
            _PIUTANG["dijadwalkan"] = False
    _latar(jalan())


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
    _latar(sesudah_dokumen(koleksi, doc_id))


# ─── Sapuan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
_PIUTANG_TERAKHIR = {"jam": ""}


async def job_sapuan(semua: bool = False) -> Dict[str, Any]:
    """Penjadwal tiap 5 menit. Tagihan lewat tempo dihitung sekali per jam (atau `semua`): hitungannya berat dan berubah harian."""
    dibuat = ditutup = 0
    gagal: List[str] = []
    jam = now_iso()[:13]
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
    return {"created": dibuat, "closed": ditutup, "gagal": gagal,
            "detail": f"{dibuat} tugas dibuat, {ditutup} ditutup" + (f"; gagal: {'; '.join(gagal)}" if gagal else "")}
