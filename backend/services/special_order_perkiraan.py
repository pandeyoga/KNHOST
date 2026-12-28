"""G6-A — perkiraan selesai pesanan khusus: satu perhitungan untuk layar lacak, daftar, pemberitahuan sales, dan tanggal
kirim Pesanan Penjualan.

Tiap barang: (desain → sample proofing) berjalan bersamaan dengan labdip/handfeel → ACC pelanggan & harga → bahan (PO atau
makloon) → QC → kirim. Perkiraan pesanan = barang yang paling lambat.
* **Target** tahap = tenggat di dokumennya; tanpa tenggat = rencana yang dibuat saat pesanan disetujui (`rencana_tahap`).
* **Perkiraan** tahap = yang diisi divisinya (`perkiraan_selesai`, janji mitra makloon, perkiraan tiba pengiriman); belum
  diisi = target; belum ada dokumennya = tahap sebelumnya selesai + lama bawaan (Pengaturan). Tahap yang belum selesai tidak
  pernah diperkirakan selesai sebelum hari ini.
Ringkasannya disimpan di pesanan (`special_orders.perkiraan`) dan dihitung ulang oleh `segarkan` tiap dokumen pemegang tahap
berubah, serta sekali sehari. `segarkan` tidak pernah menggagalkan pekerjaan yang memanggilnya."""
from __future__ import annotations

import datetime as _dt
import logging
from typing import Any, Dict, Iterable, List, Optional

from core_utils import now_iso, timeline_entry
from db import db
from services.book_date import tanggal_buku, tanggal_panjang

logger = logging.getLogger(__name__)

#: tahap → (nama di layar, pemegang bila dokumennya belum menunjuk orang, kunci pengaturan lama bawaannya)
TAHAP: Dict[str, tuple] = {
    "desain": ("Desain", "Tim desain", "sales.special_order_lama_desain"),
    "labdip": ("Labdip", "R&D", "sales.special_order_lama_labdip"),
    "sample": ("Sample", "R&D", "sales.special_order_lama_sample"),
    "acc": ("ACC & harga", "Sales", "sales.special_order_lama_acc"),
    "bahan": ("Bahan & PO", "Pembelian", "sales.special_order_lama_bahan"),
    "makloon": ("Makloon", "Makloon", "sales.special_order_lama_makloon"),
    "qc": ("QC & terima", "Gudang", "sales.special_order_lama_qc"),
    "kirim": ("Kirim", "Gudang", "sales.special_order_lama_kirim"),
}
#: Sebab tanggal mundur yang dibaca sales = pilihan umum ini. Teks bebas divisi (bisa memuat nama pemasok atau harga) tersimpan
#: terpisah di riwayat dokumennya (`catatan_internal`). `lain` = bawaan bila tidak dipilih. Label yang sama dipakai `components/PerkiraanSelesai.jsx`.
SEBAB: Dict[str, Dict[str, str]] = {
    "desain": {"antrean": "Antrean desain sedang penuh", "pelanggan": "Menunggu jawaban pelanggan", "revisi": "Desain direvisi",
               "lain": "Jadwal desain berubah"},
    "sample": {"pemasok_mundur": "Pemasok mundur", "diulang": "Sample perlu diulang", "bahan": "Bahan sample belum siap",
               "pelanggan": "Menunggu jawaban pelanggan", "lain": "Jadwal sample berubah"},
    "po": {"pemasok_mundur": "Pemasok mundur", "bahan": "Bahan baku pemasok belum siap", "pengiriman": "Pengiriman pemasok terlambat",
           "jumlah": "Jumlah pesanan berubah", "lain": "Jadwal pembelian berubah"},
    "makloon": {"lain": "Jadwal makloon berubah"},
}
BELUM_JALAN = ("draft", "pending_approval")
LEWAT_HARGA = ("in_production", "ready", "shipped", "done")
SELESAI = ("shipped", "done", "cancelled")   # sudah dikirim semua: tidak dikejar, tidak bisa mundur lagi (G1-H)
MUNDUR_TANPA_SEBAB = "Tanggalnya mundur. Pilih sebabnya supaya sales bisa menjelaskan ke pelanggan."


class PerkiraanError(ValueError):
    pass


def _tgl(v: Any) -> str:
    try:
        return tanggal_buku(v) if v else ""
    except ValueError:
        return ""


def _tambah(tanggal: str, hari: int) -> str:
    return (_dt.date.fromisoformat(tanggal) + _dt.timedelta(days=hari)).isoformat()


async def lama_tahap(entity_id: str) -> Dict[str, int]:
    from services.nilai_pengaturan import nilai
    return {k: max(int(await nilai(kunci, entity_id) or 0), 0) for k, (_l, _p, kunci) in TAHAP.items()}


async def tenggat_tahap(od: Dict[str, Any], tahap: str, entity_id: str = "") -> str:
    """Tenggat dokumen tahap yang lahir hari ini: hari ini + lama bawaan, tidak melewati tanggal yang dibutuhkan pelanggan."""
    due = _tambah(tanggal_buku(), max(1, (await lama_tahap(entity_id or od.get("entity_id") or ""))[tahap]))
    batas = _tgl(od.get("expected_delivery"))
    return min(due, batas) if batas else due


# ─── Bahan hitungan ──────────────────────────────────────────────────────────
async def _muat(od: Dict[str, Any]) -> Dict[str, Any]:
    ful = {k: v for k, v in (od.get("fulfillment") or {}).items() if isinstance(v, dict)}
    dok = [d for st in ful.values() for d in st.get("docs") or [] if d.get("id")]
    po_ids = {d["id"] for d in dok if d.get("type") == "po"} | ({od["linked_po_id"]} if od.get("linked_po_id") else set())
    mko_ids = {d["id"] for d in dok if d.get("type") == "mko"}
    req_ids = {i.get("design_request_id") for i in od.get("items") or []} | {od.get("design_request_id")}
    so = od.get("linked_sales_order_id") or ""

    async def ambil(koleksi: str, q: Dict[str, Any], n: int = 60) -> List[Dict[str, Any]]:
        return await db[koleksi].find(q, {"_id": 0}).sort("created_at", 1).to_list(None)
    return {
        "ful": ful,
        "dsr": await ambil("design_requests", {"id": {"$in": sorted(x for x in req_ids if x)}}),
        "sample": await ambil("md_samples", {"special_order_id": od["id"]}),
        "po": await ambil("purchase_orders", {"id": {"$in": sorted(po_ids)}}) if po_ids else [],
        "mko": await ambil("makloon_orders", {"id": {"$in": sorted(mko_ids)}}) if mko_ids else [],
        "qc": await db.wms_tasks.find({"$or": [{"po_id": {"$in": sorted(po_ids)}}, {"mko_id": {"$in": sorted(mko_ids)}}],
                                       "status": "qc_pending"}, {"_id": 0, "po_id": 1, "mko_id": 1}).to_list(60)
        if po_ids or mko_ids else [],
        "kirim": await ambil("logistics_deliveries", {"$or": [{"order_id": so}, {"order_ids": so}]}) if so else [],
    }


def _waktu_status(od: Dict[str, Any], *status: str) -> str:
    return next((_tgl(h.get("timestamp")) for h in od.get("status_history") or [] if h.get("status") in status), "")


def _dok(jenis: str, d: Dict[str, Any], nomor: str = "number") -> Dict[str, Any]:
    """Potret dokumen pemegang tahap. Nama pemasok/mitra & harga TIDAK ikut: layar ini dibaca sales."""
    return {"jenis": jenis, "id": d["id"], "nomor": d.get(nomor, "")}


def sebab_umum(jenis: str, kode: str = "") -> str:
    return SEBAB[jenis].get(kode or "") or SEBAB[jenis]["lain"]


def kode_sebab(jenis: str, kode: str) -> str:
    """Kode sebab yang sah ("" bila tidak dipilih)."""
    kode = (kode or "").strip()
    if kode and kode not in SEBAB[jenis]:
        raise PerkiraanError("Sebab mundurnya tidak ada di daftar. Muat ulang halaman lalu pilih lagi.")
    return kode


def _isian(jenis: str, d: Dict[str, Any]) -> Dict[str, Any]:
    """Perkiraan yang diisi divisi pada dokumennya. Yang ikut ke sales hanya sebab umumnya; dokumen lama yang menyimpan teks
    bebas saja → sebab bawaan."""
    ada = d.get("perkiraan_sebab") or d.get("perkiraan_alasan")
    return {"isi": _tgl(d.get("perkiraan_selesai")), "sebab": sebab_umum(jenis, d.get("perkiraan_sebab")) if ada else "",
            "isi_at": d.get("perkiraan_at") or ""}


def _desain(d: Dict[str, Any]) -> Dict[str, Any]:
    return {"dok": _dok("desain", d), "pemegang": d.get("assigned_name") or "", "target": _tgl(d.get("due_date")),
            "selesai": d.get("status") == "approved", "pada": _tgl(d.get("decided_at") or d.get("updated_at")), **_isian("desain", d)}


def _sample(od: Dict[str, Any], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Sample terakhir yang menentukan: revisi menggantikan yang direvisi."""
    s = rows[-1]
    selesai = s.get("status") == "decided"
    # Sample lama menyimpan tenggat kirim PELANGGAN sebagai targetnya — itu bukan target tahap sample.
    target = _tgl(s.get("target_date"))
    target = "" if target == _tgl(od.get("expected_delivery")) else target
    putaran = max((_tgl(r.get("due_date")) for r in s.get("rounds") or [] if r.get("status") == "open"), default="")
    isi = _isian("sample", s)
    return {"dok": _dok("sample", s), "target": target, "selesai": selesai,
            "pada": _tgl((s.get("decision") or {}).get("decided_at") or s.get("updated_at")), **isi, "isi": isi["isi"] or putaran}


async def _makloon(rows: List[Dict[str, Any]], hari_ini: str) -> Dict[str, Any]:
    from services.makloon_order_service import lead_time_maps, perkiraan_tiba
    from services.special_order_tutup_sisa import MKO_SELESAI
    buka = [m for m in rows if m.get("status") not in MKO_SELESAI]
    kontrak, mitra = await lead_time_maps(buka) if buka else ({}, {})
    eta = [perkiraan_tiba(m, kontrak, mitra, hari_ini)[0] for m in buka]
    catatan = max((c for m in buka for s in m.get("steps") or [] for c in s.get("progress_notes") or [] if c.get("promised_date")),
                  key=lambda c: c.get("at") or "", default={})
    return {"dok": _dok("makloon", (buka or rows)[0], "mko_number"), "target": "", "selesai": not buka,
            "pada": max((_tgl(m.get("completed_at") or m.get("updated_at")) for m in rows), default=""),
            "isi": max((e for e in eta if e), default="") if all(eta) else "", "sebab": sebab_umum("makloon") if catatan else "",
            "isi_at": catatan.get("at") or ""}


def _pembelian(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    from services.special_order_tutup_sisa import PO_SELESAI
    buka = [p for p in rows if p.get("status") not in PO_SELESAI]
    lambat = max(buka, key=lambda p: _tgl(p.get("perkiraan_selesai")) or _tgl(p.get("expected_delivery_date")), default=rows[0])
    return {"dok": _dok("po", lambat, "po_number"), "target": _tgl(lambat.get("expected_delivery_date")), "selesai": not buka,
            "pada": max((_tgl(p.get("completed_at") or p.get("updated_at")) for p in rows), default=""), **_isian("po", lambat)}


async def _bahan(od: Dict[str, Any], item: Dict[str, Any], d: Dict[str, Any], hari_ini: str) -> tuple:
    """(kunci tahap, isi) pengadaan satu barang: makloon atau pembelian, termasuk sebelum dokumennya lahir."""
    st = d["ful"].get(item["id"] or "main") or {}
    ids = {x.get("id") for x in st.get("docs") or []}
    mko = [m for m in d["mko"] if m["id"] in ids and m.get("status") != "cancelled"]
    if mko:
        return "makloon", await _makloon(mko, hari_ini)
    po = [p for p in d["po"] if (p["id"] in ids or (not ids and p["id"] == od.get("linked_po_id")))
          and p.get("status") not in ("cancelled", "rejected")]
    if po:
        return "bahan", _pembelian(po)
    jalur = st.get("route") or ""
    if not jalur:
        putus = next((s["decision"] for s in reversed(d["sample"]) if (s.get("decision") or {}).get("partner_kind")
                      and s.get("special_order_item_id", "") == item["id"]), {})
        jalur = putus.get("partner_kind") or ""
        if not jalur and item.get("source_template_id"):
            tpl = await db.product_templates.find_one({"id": item["source_template_id"]}, {"_id": 0, "restock_source": 1}) or {}
            jalur = (tpl.get("restock_source") or {}).get("mode") or ""
    return ("makloon" if jalur == "makloon" else "bahan"), {}


def _barang(od: Dict[str, Any]) -> List[Dict[str, Any]]:
    aktif = [i for i in od.get("items") or [] if i.get("status") != "cancelled"]
    if aktif:
        return aktif
    c = od.get("custom_item") or {}
    return [{**c, "id": "", "line_no": 1, "description": od.get("title") or c.get("description") or "",
             "request_types": od.get("request_types") or [], "design_request_id": od.get("design_request_id") or ""}]


# ─── Hitungan ────────────────────────────────────────────────────────────────
async def _tahap_barang(od: Dict[str, Any], item: Dict[str, Any], d: Dict[str, Any], hari_ini: str) -> List[tuple]:
    """[(kunci, isi dokumennya, tahap yang harus selesai dulu)] untuk satu barang, urut jalannya pekerjaan."""
    # Pesanan lama menyimpan yang diminta di pesanannya, bukan di barangnya.
    jenis = item.get("request_types") or (od.get("request_types") or [] if len(_barang(od)) == 1 else [])
    milik = [s for s in d["sample"] if s.get("status") != "cancelled" and s.get("special_order_item_id", "") == item["id"]]
    proof = [s for s in milik if "proofing" in (s.get("sample_types") or [])]
    warna = [s for s in milik if s not in proof]
    dsr = next((x for x in d["dsr"] if x["id"] == item.get("design_request_id") and x.get("status") != "cancelled"), None)
    out: List[tuple] = []
    if "printing" in jenis and (dsr or item.get("source_type") != "approved_artwork"):
        out.append(("desain", _desain(dsr) if dsr else {}, []))
    if "printing" in jenis:
        out.append(("sample", _sample(od, proof) if proof else {}, ["desain"]))
    if set(jenis) & {"labdip", "handfeel"}:
        out.append(("labdip", _sample(od, warna) if warna else {}, []))
    harga, lewat = od.get("pricing") or {}, od.get("status") in LEWAT_HARGA
    if jenis:
        out.append(("acc", {"selesai": bool(harga.get("locked")) or lewat,
                            "pada": _tgl(harga.get("locked_at")) or _waktu_status(od, *LEWAT_HARGA)}, ["sample", "labdip"]))
    kunci, isi = await _bahan(od, item, d, hari_ini)
    diterima = od.get("status") in ("ready", "shipped", "done")
    isi = {**isi, "selesai": diterima or bool(isi.get("selesai")), "pada": isi.get("pada") or _waktu_status(od, "ready")}
    out.append((kunci, isi, ["acc"]))
    tunggu_qc = any(q.get("po_id") == (isi.get("dok") or {}).get("id") or q.get("mko_id") == (isi.get("dok") or {}).get("id")
                    for q in d["qc"]) if isi.get("dok") else False
    out.append(("qc", {"selesai": od.get("status") in ("shipped", "done") or (isi["selesai"] and not tunggu_qc),
                       "pada": _waktu_status(od, "ready") or isi["pada"]}, [kunci]))
    lgs = [x for x in d["kirim"] if x.get("status") not in ("failed", "completed", "delivered")]
    eta = max((_tgl(x.get("eta")) for x in lgs), default="")
    # G1-H — barang sudah keluar semua ("Dikirim") = tahap ini selesai; pengirimannya sendiri dilacak di Logistik.
    out.append(("kirim", {"selesai": od.get("status") in ("shipped", "done"), "pada": _waktu_status(od, "shipped", "done"), "isi": eta,
                          **({"dok": _dok("pengiriman", lgs[-1])} if lgs else {})}, ["qc"]))
    return out


def _susun(rangkaian: List[tuple], lama: Dict[str, int], rencana: Dict[str, str], mulai: str, hari_ini: str) -> List[Dict[str, Any]]:
    akhir: Dict[str, str] = {}
    beres: Dict[str, bool] = {}
    out = []
    for kunci, isi, sebelum in rangkaian:
        sebelum = [k for k in sebelum if k in akhir]
        awal = max([akhir[k] for k in sebelum] or [mulai])
        selesai, berjalan = bool(isi.get("selesai")), all(beres[k] for k in sebelum)
        target = isi.get("target") or rencana.get(kunci) or ""
        # Yang diisi divisinya > tenggat dokumennya > tahap sebelumnya selesai + lama bawaan.
        patok = isi.get("isi") or isi.get("target") or _tambah(awal, lama[kunci])
        kira = (isi.get("pada") or awal) if selesai else max(patok, hari_ini, "" if berjalan else awal)
        nama, pemegang, _k = TAHAP[kunci]
        out.append({"tahap": kunci, "nama": nama, "pemegang": isi.get("pemegang") or pemegang, "dokumen": isi.get("dok"),
                    "keadaan": "selesai" if selesai else "berjalan" if berjalan else "menunggu", "target": target,
                    "perkiraan": kira, "patok": patok, "diisi": bool(isi.get("isi")), "sebab": isi.get("sebab") or "",
                    "isi_at": isi.get("isi_at") or "",
                    "terlambat": not selesai and berjalan and (patok < hari_ini or bool(target and kira > target))})
        akhir[kunci], beres[kunci] = kira, selesai
    return out


async def hitung(od: Dict[str, Any]) -> Dict[str, Any]:
    """Tahap tiap barang + perkiraan pesanan (barang paling lambat). `terlambat` = lewat dari tanggal yang dibutuhkan
    pelanggan, atau ada tahap berjalan yang melewati targetnya."""
    hari_ini = tanggal_buku()
    d, lama = await _muat(od), await lama_tahap(od.get("entity_id") or "")
    belum = od.get("status") in BELUM_JALAN
    mulai = hari_ini if belum else (_tgl(od.get("routed_at")) or _tgl(od.get("created_at")) or hari_ini)
    rencana = {} if belum else dict(od.get("rencana_tahap") or {})
    barang = []
    for item in _barang(od):
        rangkaian = await _tahap_barang(od, item, d, hari_ini)
        kunci = item["id"] or "main"
        if not rencana.get(kunci) and not belum:   # dibekukan sekali saat pesanan mulai jalan (`segarkan`)
            rencana[kunci] = {t["tahap"]: t["perkiraan"] for t in
                              _susun([(k, {}, s) for k, _i, s in rangkaian], lama, {}, mulai, mulai)}
        tahap = _susun(rangkaian, lama, rencana.get(kunci) or {}, mulai, hari_ini)
        barang.append({"id": item["id"], "line_no": item.get("line_no"), "nama": item.get("description") or "",
                       "tahap": tahap, "perkiraan": tahap[-1]["perkiraan"]})
    lambat = max(barang, key=lambda b: b["perkiraan"])
    jalan = [t for t in lambat["tahap"] if t["keadaan"] == "berjalan"]
    kini = max(jalan, key=lambda t: (t["terlambat"], t["perkiraan"]), default=lambat["tahap"][-1])
    butuh = _tgl(od.get("expected_delivery"))
    lewat = max((_dt.date.fromisoformat(lambat["perkiraan"]) - _dt.date.fromisoformat(butuh)).days, 0) if butuh else 0
    tertunda = [t for b in barang for t in b["tahap"] if t["terlambat"]]
    aktif = od.get("status") not in (*SELESAI, *BELUM_JALAN)
    return {"tanggal": lambat["perkiraan"], "dibutuhkan": butuh, "lewat_hari": lewat, "tahap": kini["tahap"], "nama_tahap": kini["nama"],
            "pemegang": kini["pemegang"], "tahap_terlambat": [t["nama"] for t in tertunda] if aktif else [],
            "terlambat": aktif and bool(lewat or tertunda), "barang": barang, "rencana": rencana}


def _sebab(lama: Dict[str, Any], baru: Dict[str, Any]) -> Dict[str, Any]:
    """Tahap paling awal (pada barang yang paling lambat) yang tanggalnya mundur dari hitungan sebelumnya."""
    dulu = lama.get("rinci") or {}
    lambat = max(baru["barang"], key=lambda b: b["perkiraan"])
    for t in lambat["tahap"]:
        asal = dulu.get(f"{lambat['id'] or 'main'}:{t['tahap']}") or ""
        if t["keadaan"] != "selesai" and asal and t["perkiraan"] > asal:
            teks = f"{t['nama']} mundur dari {tanggal_panjang(asal)} ke {tanggal_panjang(t['perkiraan'])}"
            if t["patok"] < t["perkiraan"] and t["patok"] <= asal:
                teks = f"{t['nama']} belum selesai, seharusnya {tanggal_panjang(t['patok'])}"
            return {**t, "teks": teks + (f": {t['sebab'].lower()}" if t["sebab"] else "")}
    return {}


async def _beri_tahu(od: Dict[str, Any], baru: Dict[str, Any], sebab: Dict[str, Any]) -> None:
    """Penerima = sales pemegang tokonya sekarang; pembuat pesanan ikut bila orangnya lain (pesanan dibuatkan admin sales)."""
    from services import special_order_routing as routing
    from services.notification_service import create_addressed
    toko = await db.customers.find_one({"id": od.get("customer_id") or ""}, {"_id": 0, "assigned_sales_id": 1}) or {}
    pembuat = await routing._requester(od, {})   # noqa: SLF001
    penerima = tuple(dict.fromkeys(x for x in (toko.get("assigned_sales_id"), pembuat.get("id")) if x))
    if not penerima:
        return
    butuh = f" Pelanggan butuh {tanggal_panjang(baru['dibutuhkan'])}." if baru["dibutuhkan"] else ""
    # Rujukan memuat dokumen + tanggal yang diisi: satu kejadian = satu pemberitahuan, bukan satu tiap hari sesudahnya.
    kejadian = f"{sebab.get('tahap', '')}:{sebab.get('patok', '')}:{sebab.get('isi_at', '')}"
    await create_addressed(also_users=penerima, notif_type="special_order_perkiraan", entity_id=od.get("entity_id"),
                           title=f"{od.get('number')} diperkirakan mundur ke {tanggal_panjang(baru['tanggal'])}",
                           body=f"{od.get('customer_name', '')} · {sebab.get('teks') or 'jadwalnya berubah'}.{butuh}",
                           severity="warning" if baru["terlambat"] else "info", link="special-orders",
                           ref=f"sord_perkiraan:{od['id']}:{kejadian}", dedupe_scope="ever")


async def segarkan(od_id: str) -> Optional[Dict[str, Any]]:
    """Hitung ulang & simpan ringkasannya; tanggal mundur → sales pesanan itu diberi tahu dengan sebabnya."""
    if not od_id:
        return None
    try:
        od = await db.special_orders.find_one({"id": od_id}, {"_id": 0})
        if not od or od.get("status") in ("cancelled", *BELUM_JALAN):
            return None
        baru, lama = await hitung(od), od.get("perkiraan") or {}
        mundur = bool(lama.get("tanggal")) and baru["tanggal"] > lama["tanggal"] and od.get("status") not in SELESAI
        sebab = _sebab(lama, baru) if mundur else {}
        ringkas = {k: baru[k] for k in ("tanggal", "tahap", "nama_tahap", "pemegang", "terlambat", "lewat_hari", "tahap_terlambat")}
        # `sebab_umum` menggantikan `sebab` (dulu memuat teks bebas divisi; tidak dibaca lagi).
        ringkas["sebab_umum"] = sebab.get("teks") or (lama.get("sebab_umum") or "" if baru["terlambat"] else "")
        # G8-B — kemunduran terakhir yang belum pulih: bahan tugas "kabari pelanggan" di Kotak Kerja
        m = ({"dari": lama["tanggal"], "ke": baru["tanggal"], "at": now_iso(), "sebab": sebab.get("teks") or ""} if mundur
             else lama.get("mundur") or {})
        ringkas["mundur"] = m if m and baru["tanggal"] > m["dari"] and od.get("status") not in SELESAI else {}
        ringkas["rinci"] = {f"{b['id'] or 'main'}:{t['tahap']}": t["perkiraan"] for b in baru["barang"] for t in b["tahap"]}
        await db.special_orders.update_one({"id": od_id}, {"$set": {
            "perkiraan": {**ringkas, "dihitung_at": now_iso()}, "rencana_tahap": baru["rencana"]}})
        if mundur:
            await _beri_tahu(od, baru, sebab)
        if baru["tanggal"] != lama.get("tanggal"):   # mundur maupun pulih: tugas mengabari pelanggan disamakan
            from services import doc_events
            doc_events._kabari_pendengar("special_orders", od_id)   # noqa: SLF001 — statusnya tetap, jadi tidak ada kejadian
        return ringkas
    except Exception as exc:  # noqa: BLE001 — perkiraan tidak boleh menggagalkan pekerjaan divisi; job harian mengulang
        logger.warning("[perkiraan] %s gagal dihitung ulang: %s", od_id, exc)
        return None


def pesanan_dari(dok: Optional[Dict[str, Any]]) -> List[str]:
    dok = dok or {}
    return [x for x in dict.fromkeys([dok.get("special_order_id"), *(dok.get("special_order_ids") or [])]) if x]


async def segarkan_dokumen(dok: Optional[Dict[str, Any]]) -> None:
    """Untuk permintaan desain, sample, PO, atau SPK makloon yang baru berubah."""
    for od_id in pesanan_dari(dok):
        await segarkan(od_id)


async def segarkan_so(so_ids: Iterable[str]) -> None:
    """Untuk pengiriman: pesanan khusus yang Pesanan Penjualannya ikut di pengiriman ini."""
    ids = [x for x in so_ids if x]
    if ids:
        for od_id in await db.special_orders.distinct("id", {"linked_sales_order_id": {"$in": ids}}):
            await segarkan(od_id)


BELUM_DIHITUNG = {"status": {"$nin": [*SELESAI, *BELUM_JALAN]}, "perkiraan.tanggal": {"$in": [None, ""]}}


async def lengkapi(query: Dict[str, Any], paling_banyak: int = 60) -> int:
    """Pesanan berjalan yang belum pernah dihitung (lahir sebelum ada perkiraan) dihitung sebelum daftarnya dibaca, supaya
    tidak terbaca "tidak terlambat". Kembalian = yang masih belum terhitung (ditandai di layar, sisanya oleh job harian)."""
    q = {"$and": [query, BELUM_DIHITUNG]}
    async for od in db.special_orders.find(q, {"_id": 0, "id": 1}).sort("created_at", -1).limit(paling_banyak):
        await segarkan(od["id"])
    return await db.special_orders.count_documents(q)


async def job_harian() -> Dict[str, Any]:
    """Tahap yang lewat tanggalnya tanpa perubahan dokumen tetap memundurkan perkiraan & memberi tahu sales."""
    n = 0
    async for od in db.special_orders.find({"status": {"$nin": [*SELESAI, *BELUM_JALAN]}}, {"_id": 0, "id": 1}):
        n += 1 if await segarkan(od["id"]) else 0
    return {"dihitung": n}


# ─── Isian divisi ────────────────────────────────────────────────────────────
KOLEKSI = {"desain": ("design_requests", "history", "due_date"), "sample": ("md_samples", "timeline", "target_date"),
           "po": ("purchase_orders", "timeline", "expected_delivery_date")}
TUTUP = {"desain": ("approved", "cancelled"), "sample": ("decided", "cancelled"),
         "po": ("completed", "closed", "closed_short", "cancelled", "rejected")}


PEMISAH = " — "   # tanggal — sebab


def catatan_umum(jenis: str, catatan: str) -> str:
    """Kalimat riwayat lama ("tanggal — sebab · alasan bebas") tanpa alasan bebasnya."""
    tanggal, _, sisa = catatan.partition(PEMISAH)
    sebab = next((s for s in SEBAB[jenis].values() if sisa == s or sisa.startswith(f"{s} · ")), "")
    return tanggal + (f"{PEMISAH}{sebab}" if sebab else "")


async def isi_perkiraan(jenis: str, dok: Dict[str, Any], tanggal: str, alasan: str, actor: Dict[str, Any],
                        sebab: str = "") -> Dict[str, Any]:
    """Perkiraan selesai yang diisi divisi di layar kerjanya. Tenggat/tanggal dokumennya sendiri tidak berubah. `sebab` =
    pilihan yang dibaca sales; `alasan` = catatan bebas untuk divisinya, disimpan terpisah (`catatan_internal`) dari kalimat
    riwayatnya."""
    koleksi, riwayat, bawaan = KOLEKSI[jenis]
    sebab = kode_sebab(jenis, sebab)
    baru = _tgl(tanggal)
    if not baru:
        raise PerkiraanError("Isi tanggal perkiraan selesai.")
    if baru < tanggal_buku():
        raise PerkiraanError("Perkiraan selesai tidak boleh sebelum hari ini.")
    asal, alasan = _tgl(dok.get("perkiraan_selesai")) or _tgl(dok.get(bawaan)), (alasan or "").strip()
    if asal and baru > asal:
        if not sebab and not alasan:
            raise PerkiraanError(MUNDUR_TANPA_SEBAB)
        sebab = sebab or "lain"
    catatan = f"{tanggal_panjang(baru)}" + (f" (sebelumnya {tanggal_panjang(asal)})" if asal and asal != baru else "") \
        + (f"{PEMISAH}{sebab_umum(jenis, sebab)}" if sebab else "")
    isi = {"perkiraan_selesai": baru, "perkiraan_sebab": sebab, "perkiraan_alasan": alasan, "perkiraan_at": now_iso(), "perkiraan_oleh": actor.get("name", "")}
    await db[koleksi].update_one({"id": dok["id"]}, {"$set": isi, "$push": {
        riwayat: {**timeline_entry("perkiraan", "Perkiraan selesai", actor.get("name", ""), catatan), "catatan_internal": alasan}}})
    await segarkan_dokumen(dok)
    return {"id": dok["id"], **isi}
