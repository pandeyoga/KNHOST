"""Saringan pekerjaan gudang, dikerjakan di server (G3-A, keputusan pemilik G2).

Petugas gudang melihat pekerjaan semua PT di gudangnya, jadi yang ia butuhkan adalah saringan menurut pekerjaannya:

* **Barang mau dikirim** — tanggal kirim (terlambat, hari ini, besok, …), kota tujuan, pengantar (kurir, armada, ambil
  sendiri), dan tahap (ambil, kemas, siap muat = kolom `status` tugas).
* **Barang mau datang** — tanggal datang dan pemasok.
* **Roll** — barang, warna, lot, grade, status, rak (`routers/inventory.py`; pilihannya dari `pilihan_roll`).

Dipakai komputer dan HP lewat titik API yang sama. Rencana kirim (unit berikutnya) memakai `SaringKirim` + `saring_kirim`.
Tanggal, kota, dan pengantar tidak disalin ke tugas: dibaca dari pesanan dan pengirimannya saat daftar dibuka, supaya
perubahan tanggal kirim langsung terlihat.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import rencana_kirim
from services.book_date import tanggal_buku
from services.cari_dokumen import seperti_terlihat

#: Pilihan tanggal siap pakai (kunci → label layar). Urutan = urutan tampil.
KAPAN: Dict[str, str] = {"terlambat": "Terlambat", "hari_ini": "Hari ini", "besok": "Besok", "7_hari": "7 hari ke depan",
                         "tanpa_tanggal": "Belum ada tanggal"}
#: Tahap tugas yang pekerjaannya sudah tidak ada lagi di gudang.
SELESAI_KELUAR = ("dispatched", "cancelled", "completed")
#: … dan tugas terima yang barangnya sudah datang (tinggal diperiksa) atau batal.
SELESAI_MASUK = ("completed", "put_away", "cancelled", "qc_rejected", "qc_pending", "qc_check")
AMBIL_SENDIRI = "Ambil sendiri"
#: Nilai saringan rak untuk roll yang belum ditempatkan.
TANPA_RAK = "__none__"


@dataclass(frozen=True)
class SaringKirim:
    """Saringan "barang mau dikirim". Semua kosong = tidak menyaring."""
    kapan: str = ""          # kunci KAPAN
    dari: str = ""           # YYYY-MM-DD
    sampai: str = ""
    kota: str = ""           # nama kota tujuan
    pengantar: str = ""      # "kurir:<nama>" | "armada:<plat>" | "ambil" (ambil sendiri) | "belum" (belum ditentukan)
    cari: str = ""
    urut: str = ""           # "tanggal" = paling mendesak di atas

    def aktif(self) -> bool:
        return any((self.kapan, self.dari, self.sampai, self.kota, self.pengantar, self.cari, self.urut))


@dataclass(frozen=True)
class SaringDatang:
    """Saringan "barang mau datang"."""
    kapan: str = ""
    dari: str = ""
    sampai: str = ""
    pemasok: str = ""        # id pemasok
    cari: str = ""
    urut: str = ""

    def aktif(self) -> bool:
        return any((self.kapan, self.dari, self.sampai, self.pemasok, self.cari, self.urut))


def _tgl(v: Any) -> str:
    """Tanggal `YYYY-MM-DD`, "" bila kosong atau tidak terbaca."""
    if not v:
        return ""
    try:
        return tanggal_buku(v)
    except (ValueError, TypeError):
        return ""


def hari_ini() -> str:
    return tanggal_buku()


def cocok_tanggal(tgl: str, kapan: str = "", dari: str = "", sampai: str = "", kini: str = "") -> bool:
    """Tanggal `tgl` masuk pilihan `kapan` dan rentang `dari`–`sampai`?"""
    kini = kini or hari_ini()
    if kapan == "tanpa_tanggal":
        return not tgl
    if (kapan or dari or sampai) and not tgl:
        return False
    if kapan:
        esok = lambda n: (date.fromisoformat(kini) + timedelta(days=n)).isoformat()   # noqa: E731
        boleh = {"terlambat": tgl < kini, "hari_ini": tgl == kini, "besok": tgl == esok(1),
                 "7_hari": kini <= tgl <= esok(7)}.get(kapan)
        if not boleh:
            return False
    return (not dari or tgl >= dari) and (not sampai or tgl <= sampai)


def _cocok_kata(cari: str, *isi: Any) -> bool:
    kata = (cari or "").strip().lower()
    return not kata or all(k in " ".join(str(x or "") for x in isi).lower() for k in kata.split())


# ─── Barang mau dikirim ─────────────────────────────────────────────────────────────────────────────────────────────
async def info_kirim(order_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """{pesanan: tanggal_kirim, cara_kirim, kota_tujuan, alamat_tujuan, penerima, pengantar, kurir_rencana, customer_name} — satu
    tempat bagi semua daftar tugas. `pengantar` = yang sudah ditetapkan logistik; `kurir_rencana` = yang diminta sales."""
    ids = sorted({o for o in order_ids if o})
    if not ids:
        return {}
    antar: Dict[str, str] = {}
    antar_kiriman: Dict[Tuple[str, str], str] = {}
    async for d in db.logistics_deliveries.find(
            {"$or": [{"order_ids": {"$in": ids}}, {"order_id": {"$in": ids}}], "status": {"$nin": ["cancelled", "failed"]}},
            {"_id": 0, "order_id": 1, "order_ids": 1, "courier_name": 1, "vehicle_plate": 1, "mode": 1, "rencana_id": 1}).sort("created_at", 1):
        nama = _nama_pengantar(d)
        for oid in {*(d.get("order_ids") or []), d.get("order_id")}:
            if nama and oid:
                antar[oid] = nama
                antar_kiriman[(oid, d.get("rencana_id") or "")] = nama
    # G4-A — kendaraan/ekspedisi yang sudah ditetapkan logistik terlihat gudang sebelum surat jalannya terbit
    truk: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    async for p in db.perjalanan_kirim.find({"muatan.order_id": {"$in": ids}, "status": {"$ne": "batal"}},
                                            {"_id": 0, "id": 1, "number": 1, "tanggal": 1, "status": 1, "mode": 1, "courier_name": 1, "service_level": 1, "vehicle_plate": 1,
                                             "driver_name": 1, "muatan.order_id": 1, "muatan.rencana_id": 1, "muatan.baris": 1}).sort("number", 1):
        for m in p.get("muatan") or []:
            if m["order_id"] in ids:
                truk.setdefault((m["order_id"], m["rencana_id"]), []).append({**{k: p.get(k) or "" for k in ("number", "tanggal", "status")}, "perjalanan_id": p["id"],
                                                                              "kunci": _nama_pengantar(p), "baris": m.get("baris") or [], "gudang_terbit": set()})
    pj = {t["perjalanan_id"]: [x for xs in truk.values() for x in xs if x["perjalanan_id"] == t["perjalanan_id"]] for xs in truk.values() for t in xs if t["status"] == "disusun"}
    async for s in db.shipments.find({"perjalanan_id": {"$in": list(pj)}, "daftar_truk": True, "status": {"$nin": ["cancelled", "void"]}} if pj else {"id": "__none__"},
                                     {"_id": 0, "perjalanan_id": 1, "order_id": 1, "rencana_id": 1, "warehouse_id": 1}):
        for t in truk.get((s["order_id"], s.get("rencana_id") or ""), []):
            if t["perjalanan_id"] == s["perjalanan_id"]:
                t["gudang_terbit"].add(s.get("warehouse_id"))
    from services import qc_pesanan   # GQ-1 — QC yang diminta sales ikut di setiap daftar tugas (komputer dan HP)
    out: Dict[str, Dict[str, Any]] = {}
    async for o in db.sales_orders.find(
            {"id": {"$in": ids}},
            {"_id": 0, "id": 1, "customer_name": 1, "fulfillment_method": 1, "delivery_date": 1, "pickup_date": 1,
             "shipping_city": 1, "shipping_address": 1, "customer_city": 1, "rencana_kirim": 1, "items": 1, "qc_request": 1}):
        kiriman = rencana_kirim.semua_tujuan(o)
        rencana = rencana_kirim.baca(o)
        ambil = str(o.get("fulfillment_method") or "kirim").strip().lower() == "ambil"
        out[o["id"]] = {
            "cara_kirim": "ambil" if ambil else "kirim",
            "tanggal_kirim": _tgl(o.get("pickup_date") if ambil else o.get("delivery_date")) or _tgl(o.get("delivery_date")),
            "kota_tujuan": "" if ambil else str(o.get("shipping_city") or (o.get("shipping_address") or {}).get("city")
                                                or o.get("customer_city") or "").strip(),
            "pengantar": "ambil" if ambil else antar.get(o["id"], "belum"), "customer_name": o.get("customer_name") or "",
            "qc": qc_pesanan.ringkas_simpanan(o), "truk": _truk_kiriman(truk, o["id"], rencana[0]) if len(rencana) == 1 else [], **_ke_siapa(kiriman[0])}
        if rencana_kirim.dipecah(o):   # G4-A — tiap tugas mengikuti kirimannya sendiri
            out[o["id"]]["per_kiriman"] = {r["id"]: {
                "cara_kirim": r["cara"], "tanggal_kirim": _tgl(r["tanggal"]), "kota_tujuan": "" if r["cara"] == "ambil" else r["kota"],
                "pengantar": "ambil" if r["cara"] == "ambil" else antar_kiriman.get((o["id"], r["id"]), "belum"),
                "customer_name": o.get("customer_name") or "", "kiriman_ke": i, "rencana_id": r["id"], "qc": out[o["id"]]["qc"],
                "truk": _truk_kiriman(truk, o["id"], r), **_ke_siapa(kiriman[i - 1])}
                for i, r in enumerate(rencana, 1)}
    return out


def _truk_kiriman(truk: Dict[Tuple[str, str], List[Dict[str, Any]]], order_id: str, r: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Truk kiriman ini + jumlah tiap barang yang dibawanya (`jatah` None = semuanya)."""
    from services.daftar_muat import jatah
    return [{**{k: t[k] for k in ("perjalanan_id", "number", "tanggal", "status", "kunci", "gudang_terbit")}, "jatah": jatah(r, t["baris"]) if t["baris"] else None}
            for t in truk.get((order_id, r["id"]), [])]


def truk_barang(i: Dict[str, Any], product_id: str) -> List[Dict[str, Any]]:
    """PP-03 (PG-1426) — truk yang memang membawa barang ini: yang masih dimuat, atau bila sudah tidak ada, yang sudah berangkat."""
    bawa = [t for t in i.get("truk") or [] if t["jatah"] is None or product_id in t["jatah"]]
    return [t for t in bawa if t["status"] == "disusun"] or bawa


def pengantar_barang(i: Dict[str, Any], product_id: str) -> List[str]:
    """Kunci pengantar satu tugas (untuk saringan); beberapa bila barangnya dibagi ke beberapa truk."""
    if i.get("cara_kirim") == "ambil":
        return ["ambil"]
    return list(dict.fromkeys(t["kunci"] for t in truk_barang(i, product_id) if t["kunci"])) or [i.get("pengantar") or "belum"]


def _ke_siapa(t: Dict[str, Any]) -> Dict[str, str]:
    return {"alamat_tujuan": t["alamat_tujuan"], "penerima": t["penerima"], "kurir_rencana": t["kurir"]}


def _nama_pengantar(d: Dict[str, Any]) -> str:
    return f"kurir:{d['courier_name']}" if d.get("courier_name") else f"armada:{d['vehicle_plate']}" if d.get("vehicle_plate") else ""


def info_tugas(info: Dict[str, Dict[str, Any]], task: Dict[str, Any]) -> Dict[str, Any]:
    """Tanggal, kota, dan pengantar untuk SATU tugas: milik kirimannya bila pesanannya dipecah. Tugas lama yang tidak menyebut
    kirimannya milik kiriman pertama (`rencana_kirim.id_kiriman`)."""
    i = info.get(task.get("order_id") or "") or {}
    per = i.get("per_kiriman") or {}
    return per.get(task.get("rencana_id") or next(iter(per), "")) or i


def tujuan_kiriman(info: Dict[str, Dict[str, Any]], order_id: str, rencana_id: str = "") -> Dict[str, Any]:
    """P1-B — tujuan satu kiriman untuk daftar ambil dan cek siap: alamat, penerima, tanggal, dan yang mengantar."""
    i = info_tugas(info, {"order_id": order_id, "rencana_id": rencana_id})
    return {"rencana_id": i.get("rencana_id") or rencana_id, "kiriman_ke": i.get("kiriman_ke") or 0, "cara": i.get("cara_kirim") or "kirim",
            "alamat_tujuan": i.get("alamat_tujuan") or "", "penerima": i.get("penerima") or "", "tanggal": i.get("tanggal_kirim") or "",
            "kurir": _semua_truk(i) or _label_antar(i) or i.get("kurir_rencana") or ""}


def _semua_truk(i: Dict[str, Any]) -> str:
    """Semua truk yang masih akan membawa kiriman ini (PG-1428: dulu hanya satu yang tercetak)."""
    return ", ".join(dict.fromkeys(label_pengantar(t["kunci"]) for t in i.get("truk") or [] if t["status"] == "disusun" and t["kunci"]))


def _label_antar(i: Dict[str, Any]) -> str:
    return label_pengantar(i["pengantar"]) if i.get("pengantar", "belum") not in ("ambil", "belum") else ""


def _sebut_truk(truk: List[Dict[str, Any]], product_id: str, unit: str) -> str:
    """Satu truk: namanya. Beberapa: tiap truk dengan jumlah barang ini yang dibawanya."""
    from core_utils import qty_num_id
    nama = [(label_pengantar(t["kunci"]) or t["number"], (t["jatah"] or {}).get(product_id)) for t in truk]
    return nama[0][0] if len(nama) == 1 else ", ".join(f"{n} ({qty_num_id(q)} {unit})".replace(" )", ")") if q else n for n, q in nama)


def _lengkap(task: Dict[str, Any], info: Optional[Dict[str, Any]], kini: str) -> Dict[str, Any]:
    i = info or {}
    pid = task.get("product_id") or ""
    truk = truk_barang(i, pid)
    tgl = i.get("tanggal_kirim") or ""
    task.update({"tanggal_kirim": tgl, "cara_kirim": i.get("cara_kirim") or "kirim", "kota_tujuan": i.get("kota_tujuan") or "",
                 "pengantar": _sebut_truk(truk, pid, task.get("unit") or "") if truk else _label_antar(i), "kurir_rencana": i.get("kurir_rencana") or "",
                 "truk": [{"perjalanan_id": t["perjalanan_id"], "number": t["number"], "tanggal": t["tanggal"], "armada": label_pengantar(t["kunci"]) if t["kunci"] else "",
                           "jatah": (t["jatah"] or {}).get(pid), "terbit": task.get("warehouse_id") in t["gudang_terbit"]} for t in truk if t["status"] == "disusun"],
                 "alamat_tujuan": i.get("alamat_tujuan") or "", "penerima": i.get("penerima") or "",
                 "qc": i.get("qc"),
                 "terlambat": bool(tgl and tgl < kini and task.get("status") not in SELESAI_KELUAR),
                 **({"kiriman_ke": i["kiriman_ke"], "rencana_id": i["rencana_id"]} if i.get("kiriman_ke") else {})})
    if not task.get("customer_name") and i.get("customer_name"):   # petugas mencari barangnya menurut nama pelanggan
        task["customer_name"] = i["customer_name"]
    return task


def label_pengantar(kunci: str) -> str:
    if kunci in ("ambil", "belum"):
        return AMBIL_SENDIRI if kunci == "ambil" else "Belum ditentukan"
    jenis, _, nama = (kunci or "").partition(":")
    return f"Armada {nama}" if jenis == "armada" and nama else nama


async def lengkapi_kirim(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tugas keluar membawa tanggal kirim, kota tujuan, cara kirim, pengantar, dan tanda terlambat."""
    info, kini = await info_kirim(t.get("order_id") for t in tasks), hari_ini()
    from services import versi_warna   # VP-3
    await versi_warna.tandai_tugas(tasks)
    from services.sample_sale_service import tandai_potong
    await tandai_potong(tasks)      # contoh jenis apa, berapa potong, dan ukurannya
    return [_lengkap(t, info_tugas(info, t), kini) for t in tasks]


_KOLOM = {"_id": 0, "id": 1, "product_id": 1, "order_id": 1, "po_id": 1, "status": 1, "created_at": 1, "order_number": 1, "po_number": 1,
          "product_name": 1, "sku": 1, "warehouse_name": 1, "supplier_name": 1, "rencana_id": 1}


async def saring_kirim(query: Dict[str, Any], s: SaringKirim) -> Optional[List[str]]:
    """Id tugas keluar yang cocok, berurutan (`urut="tanggal"`: paling mendesak dulu, tanpa tanggal terakhir; selain itu
    terbaru dulu). `None` = saringan tidak dipakai. `query` = kueri tugas yang SUDAH dipagari gudang dan PT."""
    if not s.aktif():
        return None
    tasks = await db.wms_tasks.find(query, _KOLOM).sort("created_at", -1).to_list(None)
    if s.cari:
        tasks = await seperti_terlihat(tasks)
    info, kini = await info_kirim(t.get("order_id") for t in tasks), hari_ini()
    hasil: List[Tuple[str, str]] = []
    for t in tasks:
        i = info_tugas(info, t)
        tgl = i.get("tanggal_kirim") or ""
        if s.kapan == "terlambat" and t.get("status") in SELESAI_KELUAR:
            continue
        if not cocok_tanggal(tgl, s.kapan, s.dari, s.sampai, kini):
            continue
        if s.kota and (i.get("kota_tujuan") or "").lower() != s.kota.strip().lower():
            continue
        if s.pengantar and s.pengantar not in pengantar_barang(i, t.get("product_id") or ""):
            continue
        if not _cocok_kata(s.cari, t.get("order_number"), i.get("customer_name"), t.get("product_name"), t.get("sku"),
                           t.get("warehouse_name"), i.get("kota_tujuan")):
            continue
        hasil.append((tgl or "9999-99-99", t["id"]))
    if s.urut == "tanggal":
        hasil.sort(key=lambda x: x[0])
    return [tid for _, tid in hasil]


async def pilihan_kirim(query: Dict[str, Any]) -> Dict[str, Any]:
    """Isi saringan "barang mau dikirim" + jumlah tugasnya (hanya tugas yang belum selesai)."""
    q = {"$and": [query, {"status": {"$nin": list(SELESAI_KELUAR)}}]}
    tasks = await db.wms_tasks.find(q, {"_id": 0, "order_id": 1, "status": 1, "rencana_id": 1, "product_id": 1}).to_list(None)
    info, kini = await info_kirim(t.get("order_id") for t in tasks), hari_ini()
    kota: Dict[str, int] = {}
    antar: Dict[str, int] = {}
    kapan = {k: 0 for k in KAPAN}
    for t in tasks:
        i = info_tugas(info, t)
        if i.get("kota_tujuan"):
            kota[i["kota_tujuan"]] = kota.get(i["kota_tujuan"], 0) + 1
        for a in pengantar_barang(i, t.get("product_id") or ""):
            antar[a] = antar.get(a, 0) + 1
        for k in KAPAN:
            kapan[k] += cocok_tanggal(i.get("tanggal_kirim") or "", k, kini=kini)
    return {"total": len(tasks), "hari_ini": kini, "kapan": _pilihan_kapan(kapan),
            "kota": [{"key": k, "label": k, "count": n} for k, n in sorted(kota.items())],
            "pengantar": [{"key": k, "label": label_pengantar(k), "count": n}
                          for k, n in sorted(antar.items(), key=lambda x: (x[0] == "belum", x[0]))]}


def _pilihan_kapan(jumlah: Dict[str, int]) -> List[Dict[str, Any]]:
    return [{"key": k, "label": lb, "count": jumlah.get(k, 0)} for k, lb in KAPAN.items()]


# ─── Barang mau datang ──────────────────────────────────────────────────────────────────────────────────────────────
async def info_datang(po_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    ids = sorted({p for p in po_ids if p})
    return {p["id"]: {"tanggal_datang": _tgl(p.get("expected_delivery_date")), "supplier_id": p.get("supplier_id") or "",
                      "supplier_name": p.get("supplier_name") or ""}
            async for p in db.purchase_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "expected_delivery_date": 1,
                                                                          "supplier_id": 1, "supplier_name": 1})} if ids else {}


async def lengkapi_datang(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tugas terima membawa pemasok, tanggal datang, dan tanda terlambat."""
    info, kini = await info_datang(t.get("po_id") for t in tasks), hari_ini()
    for t in tasks:
        i = info.get(t.get("po_id") or "") or {}
        tgl = i.get("tanggal_datang") or ""
        t.update({"tanggal_datang": tgl, "terlambat": bool(tgl and tgl < kini and t.get("status") not in SELESAI_MASUK)})
        if t.get("po_id"):
            t.update({"supplier_name": i.get("supplier_name", ""), "supplier_id": i.get("supplier_id", "")})
    return tasks


async def saring_datang(query: Dict[str, Any], s: SaringDatang) -> Optional[List[str]]:
    """Seperti `saring_kirim`, untuk tugas terima."""
    if not s.aktif():
        return None
    tasks = await db.wms_tasks.find(query, _KOLOM).sort("created_at", -1).to_list(None)
    if s.cari:
        tasks = await seperti_terlihat(tasks)
    info, kini = await info_datang(t.get("po_id") for t in tasks), hari_ini()
    hasil: List[Tuple[str, str]] = []
    for t in tasks:
        i = info.get(t.get("po_id") or "") or {}
        tgl = i.get("tanggal_datang") or ""
        if s.kapan == "terlambat" and t.get("status") in SELESAI_MASUK:
            continue
        if not cocok_tanggal(tgl, s.kapan, s.dari, s.sampai, kini) or (s.pemasok and i.get("supplier_id") != s.pemasok):
            continue
        if not _cocok_kata(s.cari, t.get("po_number"), i.get("supplier_name"), t.get("product_name"), t.get("sku"),
                           t.get("warehouse_name")):
            continue
        hasil.append((tgl or "9999-99-99", t["id"]))
    if s.urut == "tanggal":
        hasil.sort(key=lambda x: x[0])
    return [tid for _, tid in hasil]


async def pilihan_datang(query: Dict[str, Any]) -> Dict[str, Any]:
    q = {"$and": [query, {"status": {"$nin": list(SELESAI_MASUK)}}]}
    tasks = await db.wms_tasks.find(q, {"_id": 0, "po_id": 1, "status": 1}).to_list(None)
    info, kini = await info_datang(t.get("po_id") for t in tasks), hari_ini()
    pemasok: Dict[str, Dict[str, Any]] = {}
    kapan = {k: 0 for k in KAPAN}
    for t in tasks:
        i = info.get(t.get("po_id") or "") or {}
        if i.get("supplier_id"):
            p = pemasok.setdefault(i["supplier_id"], {"key": i["supplier_id"], "label": i["supplier_name"], "count": 0})
            p["count"] += 1
        for k in KAPAN:
            kapan[k] += cocok_tanggal(i.get("tanggal_datang") or "", k, kini=kini)
    return {"total": len(tasks), "hari_ini": kini, "kapan": _pilihan_kapan(kapan),
            "pemasok": sorted(pemasok.values(), key=lambda x: x["label"].lower())}


#: Jenis tugas di aplikasi HP → kueri tugasnya.
JENIS: Dict[str, Dict[str, Any]] = {
    "inbound": {"flow_type": "inbound"}, "outbound": {"flow_type": "outbound", "task_subtype": {"$ne": "sample_cut"}},
    "sample_cut": {"flow_type": "outbound", "task_subtype": "sample_cut"},
    "keluar": {"flow_type": "outbound"}}   # G3-B — tab Keluar HP: barang pesanan dan potongan sample dalam satu muatan


async def halaman(ids: List[str], skip: int, limit: int) -> List[Dict[str, Any]]:
    """Tugas utuh untuk satu halaman daftar id berurutan."""
    potong = ids[skip:skip + limit]
    rows = {t["id"]: t async for t in db.wms_tasks.find({"id": {"$in": potong}}, {"_id": 0})}
    return [rows[i] for i in potong if i in rows]


# ─── Roll ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def produk_warna(warna: str) -> List[str]:
    """Id barang berwarna `warna` (nama atau kode warna, tidak peduli huruf besar)."""
    import re
    rx = {"$regex": f"^{re.escape((warna or '').strip())}$", "$options": "i"}
    return await db.products.distinct("id", {"$or": [{"color": rx}, {"color_name": rx}, {"variant_attrs.color": rx},
                                                     {"color_code": rx}]})


async def pilihan_roll(query: Dict[str, Any], tersembunyi: Iterable[str] = ()) -> Dict[str, Any]:
    """Isi saringan roll dari roll yang memang ada dalam cakupan `query`: warna, grade, status, rak (bila satu gudang).
    `tersembunyi` = atribut yang dirahasiakan bagi pembacanya (grade dan lot tidak ditawarkan)."""
    rahasia = set(tersembunyi or ())
    pids = await db.inventory_rolls.distinct("product_id", query)
    warna: Dict[str, str] = {}
    async for p in db.products.find({"id": {"$in": pids}}, {"_id": 0, "color": 1, "color_name": 1, "variant_attrs.color": 1}):
        w = str(p.get("color_name") or p.get("color") or (p.get("variant_attrs") or {}).get("color") or "").strip()
        if w:
            warna.setdefault(w.lower(), w)
    out: Dict[str, Any] = {"warna": [{"key": w, "label": w} for w in sorted(warna.values(), key=str.lower)],
                           "status": sorted(x for x in await db.inventory_rolls.distinct("status", query) if x),
                           "grade": [] if "grade" in rahasia else
                           sorted(x for x in await db.inventory_rolls.distinct("grade", query) if x), "rak": []}
    if isinstance(query.get("warehouse_id"), str) and "rak" not in rahasia:
        from services.location_service import flatten_bins
        wh = await db.warehouses.find_one({"id": query["warehouse_id"]}, {"_id": 0})
        isi = set(await db.inventory_rolls.distinct("bin_id", query))
        out["rak"] = [{"key": b["bin_id"], "label": b["path"] or b["code"]} for b in flatten_bins(wh or {}) if b["bin_id"] in isi]
        if isi & {None, ""}:
            out["rak"].append({"key": TANPA_RAK, "label": "Belum dirak"})
    return out
