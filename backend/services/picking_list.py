"""ALUR-KIRIM (C2) — picking list: satu daftar per GUDANG untuk satu KIRIMAN pesanan, bukan satu per barang.

Tidak menyimpan apa pun. Tugas ambilnya tetap `wms_tasks` (lahir per alokasi), rollnya dibaca `trip_service.picking_list` yang juga dipakai
daftar ambil gabungan dan Surat Pengambilan, dan yang sudah dibawa dibaca dari dokumen bawanya (`bawa_transit`). Barang pesanan yang tersebar
di beberapa gudang menjadi beberapa picking list; petugas tiap gudang hanya melihat miliknya.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import bawa_transit, jalur_kirim
from services import rencana_kirim as rk
from services import saringan_gudang as sg
from services.shipment_service import picked_roll_ids

EPS = 0.01
KOSONG = "-"                       # penanda kiriman tanpa id di alamat
HARI_SELESAI = 14                  # yang selesai ditampilkan sejauh ini
LABEL = {"belum_diambil": "Belum diambil", "sebagian": "Sebagian diambil", "diambil": "Siap dibawa", "dibawa": "Dibawa ke Transit", "selesai": "Selesai"}
#: tugas ambil di gudang penyimpanan; barang bawaan di Transit bukan picking list
TUGAS = {"flow_type": "outbound", "source_type": "sales_order", "asal_bawaan": {"$in": [None, []]}}
Kunci = Tuple[str, str, str]       # (gudang, pesanan, kiriman)


def rid_alamat(rencana_id: str) -> str:
    return "" if rencana_id == KOSONG else rencana_id


async def _bawaan(q: Dict[str, Any]) -> List[Dict[str, Any]]:
    return await db[bawa_transit.COLL].find({"jenis": bawa_transit.BAWA, **q}, {"_id": 0}).sort("created_at", 1).to_list(None)


async def _roll_alokasi(tugas: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """{tugas: id roll yang dicadangkan untuknya}. Yang harus dipotong dulu dihitung satu."""
    per = {t["allocation_id"]: t["id"] for t in tugas if t.get("allocation_id")}
    out: Dict[str, List[str]] = {}
    async for o in db.sales_orders.find({"id": {"$in": list({t["order_id"] for t in tugas})}}, {"_id": 0, "allocations.id": 1, "allocations.rolls.roll_id": 1}):
        for a in o.get("allocations") or []:
            if a.get("id") in per:
                out[per[a["id"]]] = [x["roll_id"] for x in a.get("rolls") or [] if x.get("roll_id")]
    return out


def _status(roll: Dict[str, int], sisa: float, diambil: float) -> str:
    if diambil > EPS:
        return "sebagian" if sisa > EPS else "diambil"
    return "belum_diambil" if sisa > EPS else "dibawa" if roll["dibawa"] else "selesai"


async def _kelompok(tugas: List[Dict[str, Any]], bawa: List[Dict[str, Any]]) -> Dict[Kunci, Dict[str, Any]]:
    """Tugas dan dokumen bawa → satu baris per picking list. Jumlah rollnya terpisah: `diambil` tidak menghitung yang sudah `dibawa`, `dibawa` tidak
    menghitung yang sudah `tiba`; yang belum diambil = total dikurangi ketiganya."""
    oids = list({t["order_id"] for t in tugas} | {b["sales_order_id"] for b in bawa})
    info = await sg.info_kirim(oids)
    kiriman = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": oids}}, {"_id": 0, "id": 1, "rencana_kirim": 1})}
    alok = await _roll_alokasi(tugas)
    rolls = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for b in bawa for x in bawa_transit.isi_roll(b)]}},
                                                               bawa_transit.KOLOM_ROLL)} if bawa else {}
    jalan = {i for i, x in rolls.items() if x.get("status") == "in_transit_transfer"}
    out: Dict[Kunci, Dict[str, Any]] = {}

    def baris(wid: str, oid: str, rid: str) -> Dict[str, Any]:
        k = sg.tujuan_kiriman(info, oid, rid)
        return out.setdefault((wid, oid, rk.id_pasti(kiriman.get(oid) or {"id": oid}, rid)), {"tugas": [], "bawaan": [], "kirim": k, "kota": sg.info_tugas(info, {"order_id": oid, "rencana_id": rid}).get("kota_tujuan") or "", "pengantar": set(),
                                                           "roll": {"total": 0, "diambil": 0, "dibawa": 0, "tiba": 0}, "sisa": 0.0, "diambil": 0.0, "jumlah": {}})
    for t in tugas:
        b = baris(t["warehouse_id"], t["order_id"], t.get("rencana_id") or "")
        kirim, unit = float(t.get("shipped_qty") or 0), t.get("unit") or ""
        ada = max(float(t.get("picked_qty") or 0) - kirim, 0.0)
        pilih = ([t["roll_id"]] if t.get("roll_id") and ada > EPS else []) if t.get("task_subtype") == "sample_cut" else picked_roll_ids(t)
        n_bawa = sum(float(e.get("actual_qty") or 0) for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id") in jalan)
        ambil = [i for i in pilih if i not in jalan]
        b["tugas"].append(t)
        b["pengantar"] |= set(sg.pengantar_barang(sg.info_tugas(info, t), t.get("product_id") or ""))
        b["roll"]["total"] += len(set(alok.get(t["id"]) or []) - jalan | set(ambil))
        b["roll"]["diambil"] += len(ambil)
        b["sisa"] += max(float(t.get("quantity") or 0) - float(t.get("picked_qty") or 0), 0.0)
        b["diambil"] += max(ada - n_bawa, 0.0)
        b["jumlah"][unit] = round(b["jumlah"].get(unit, 0.0) + max(float(t.get("quantity") or 0) - kirim, 0.0), 2)
    for y in bawa:
        b = baris(y["source_warehouse_id"], y["sales_order_id"], y.get("rencana_id") or "")
        b["bawaan"].append(y)
        for x in bawa_transit.isi_roll(y):
            k = {"tiba": "tiba", "kembali": ""}.get(bawa_transit.keadaan_roll(y, x["roll_id"], rolls.get(x["roll_id"]) or {}), "dibawa")
            if k:
                b["roll"][k] += 1
                b["roll"]["total"] += 1
            if k == "tiba":
                b["jumlah"][x["unit"]] = round(b["jumlah"].get(x["unit"], 0.0) + float(x.get("length") or 0), 2)
    return out


def _tahan(tugas: List[Dict[str, Any]], ubah: Dict[str, str], bayar: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Sebab barangnya jangan disiapkan dulu. Permintaan perubahan disebut lebih dulu, karena memindai barangnya memang ditolak (PP-27)."""
    kena = [t for t in tugas if t["id"] in ubah]
    if kena:
        return {"kode": "perubahan", "kalimat": ubah[kena[0]["id"]], "bayar": False, "barang": sorted({t.get("product_name") or "" for t in kena}), "minta_izin": "", "diminta_pada": ""}
    return {"kode": "bayar", "kalimat": bayar["kalimat"], "bayar": bool(bayar.get("bayar")), "barang": [], "minta_izin": "", "diminta_pada": ""} if bayar else None


def _terakhir(tugas: List[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """Siapa yang terakhir memindai di daftar yang baru sebagian diambil, supaya rekannya tahu harus bertanya ke siapa."""
    e = max((e for t in tugas for e in t.get("scan_log") or [] if e.get("scan_type") == "pick"), key=lambda e: str(e.get("timestamp") or ""), default=None)
    return {"oleh": e.get("actor") or "", "pada": e.get("timestamp") or ""} if e else None


async def _rapikan(kel: Dict[Kunci, Dict[str, Any]], jalur: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    from services import permintaan_perubahan_service as pps
    from services import roll_ditolak_pesanan, syarat_kirim
    from services.dispatch_payment_gate import holds_for_orders
    from services.work_labels import entity_names
    oids = list({k[1] for k in kel})
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": oids}}, {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "entity_id": 1, "rencana_kirim": 1})}
    tahan = await syarat_kirim.tanda_kirim(oids, await holds_for_orders(oids)) if oids else {}
    ubah = await pps.tugas_ditahan([t for b in kel.values() for t in b["tugas"]])
    pt = await entity_names(o.get("entity_id") for o in pesanan.values())
    ditolak = await roll_ditolak_pesanan.tanda_banyak({i for b in kel.values() for t in b["tugas"] for i in picked_roll_ids(t)})
    gudang: Dict[tuple, set] = {}
    for wid, oid, rid in kel:
        gudang.setdefault((oid, rid), set()).add(wid)
    async for t in db.wms_tasks.find({**TUGAS, "order_id": {"$in": oids}, "status": {"$nin": list(sg.SELESAI_KELUAR)}}, {"_id": 0, "order_id": 1, "rencana_id": 1, "warehouse_id": 1}):
        for (o, r), w in gudang.items():      # gudang lain yang masih menyiapkan kiriman yang sama, juga di luar tugas pembacanya: hanya namanya
            if o == t["order_id"] and r == rk.id_pasti(pesanan.get(o) or {"id": o}, t.get("rencana_id") or ""):
                w.add(t["warehouse_id"])
    kini, out = sg.hari_ini(), []
    for (wid, oid, rid), b in kel.items():
        o, k, st = pesanan.get(oid) or {}, b["kirim"], _status(b["roll"], b["sisa"], b["diambil"])
        jadwal = [t for t in b["tugas"] if t.get("status") == "scheduled"]
        langsung = (jalur.get(wid) or {}).get("cara") == jalur_kirim.LANGSUNG
        out.append({"order_id": oid, "rencana_id": rid, "warehouse_id": wid, "task_ids": [t["id"] for t in b["tugas"]], "order_number": o.get("number", ""), "customer_name": o.get("customer_name", ""),
                    "entity_id": o.get("entity_id", ""), "entity_name": pt.get(o.get("entity_id"), ""), "kiriman_ke": k["kiriman_ke"], "tanggal": k["tanggal"], "cara": k["cara"], "kurir": k["kurir"], "kota": b["kota"],
                    "tujuan": k["alamat_tujuan"], "penerima": k["penerima"], "terlambat": bool(k["tanggal"] and k["tanggal"] < kini and st not in ("dibawa", "selesai")), "_pengantar": b["pengantar"],
                    "roll": b["roll"], "jumlah": [{"qty": q, "unit": u} for u, q in b["jumlah"].items() if q > EPS], "status": st,
                    "status_label": "Terjadwal" if jadwal and len(jadwal) == len(b["tugas"]) else "Siap dimuat" if st == "diambil" and langsung else LABEL[st],
                    "terjadwal": {"mulai": min(t.get("hold_until") or t.get("pickup_date") or "" for t in jadwal)} if jadwal else None,
                    "tahan": _tahan(b["tugas"], ubah, tahan.get(oid)), "terakhir": _terakhir(b["tugas"]) if st == "sebagian" else None,
                    "ditolak": sum(1 for t in b["tugas"] for i in picked_roll_ids(t) if ditolak.get(i) and not ditolak[i].get("izin")), "terhenti": sum(1 for t in b["tugas"] if t.get("status") == "escalated"),
                    "menunggu_potong": any(t.get("task_subtype") == "sample_cut" and not t.get("roll_id") for t in b["tugas"]),
                    "menunggu_lain": sorted((jalur.get(w) or {}).get("gudang", "") for w in gudang[(oid, rid)] - {wid})})
    return sorted(out, key=lambda x: (x["tanggal"] or "9999", x["order_number"], x["kiriman_ke"]))


async def daftar(query: Dict[str, Any], *, status: str = "", saring: Optional[sg.SaringKirim] = None, lihat: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Picking list per gudang, tidak pernah dicampur. `query` = saringan tugas yang sudah dipagari PT dan gudang pembacanya; `lihat` = gudang yang
    sedang dilihat."""
    jalur, s = await jalur_kirim.semua(), saring or sg.SaringKirim()
    di = {"source_warehouse_id": {"$in": lihat}} if lihat is not None else {}
    if status == "selesai":
        batas = (datetime.now(timezone.utc) - timedelta(days=HARI_SELESAI)).isoformat()
        tugas = await db.wms_tasks.find({"$and": [query, {**TUGAS, "status": "dispatched", "updated_at": {"$gte": batas}}]}, {"_id": 0}).to_list(None)
        bawa = await _bawaan({"status": "completed", "created_at": {"$gte": batas}, **di})
    else:
        tugas = await db.wms_tasks.find({"$and": [query, {**TUGAS, "status": {"$nin": list(sg.SELESAI_KELUAR)}}]}, {"_id": 0}).to_list(None)
        bawa = await _bawaan({"$or": [{"status": {"$in": ["approved", *bawa_transit.JALAN, "returning"]}}, {"status": "completed", "sales_order_id": {"$in": list({t["order_id"] for t in tugas})}}], **di})
    pt = {x for x in (query.get("entity_id") or {}).get("$in", [])} if isinstance(query.get("entity_id"), dict) else {query["entity_id"]} if query.get("entity_id") else None
    rows = await _rapikan(await _kelompok(tugas, [b for b in bawa if pt is None or b.get("entity_id") in pt]), jalur)
    kata = s.cari.lower().split()

    def cocok(x: Dict[str, Any]) -> bool:
        kunci = x.pop("_pengantar")
        return ((x["status"] == "selesai") == (status == "selesai") and (status in ("", "selesai", x["status"]) or (status == "belum_diambil" and x["status"] == "sebagian"))
                and sg.cocok_tanggal(x["tanggal"], s.kapan, s.dari, s.sampai) and (not s.kota or x["kota"].lower() == s.kota.lower()) and (not s.pengantar or s.pengantar in kunci)
                and all(k in f"{x['order_number']} {x['customer_name']} {x['tujuan']}".lower() for k in kata))
    per: Dict[str, List[Dict[str, Any]]] = {}
    for x in rows:
        if cocok(x):
            per.setdefault(x["warehouse_id"], []).append(x)
    return sorted(({"warehouse_id": w, **_jalur(jalur, w), "jumlah": len(xs), "picking_list": xs} for w, xs in per.items()), key=lambda g: g["gudang"])


def _jalur(jalur: Dict[str, Dict[str, Any]], wid: str) -> Dict[str, Any]:
    j = jalur.get(wid) or {}
    return {"gudang": j.get("gudang", ""), "jalur": {k: v for k, v in j.items() if k != "gudang"}}


async def rinci(warehouse_id: str, order_id: str, rencana_id: str) -> Dict[str, Any]:
    """Isi satu picking list. Pagarnya (PT dan gudang pembaca) sudah diperiksa alamatnya."""
    from services import qc_pesanan, roll_ditolak_pesanan, trip_service
    from services.loading_check_service import roll_siap
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    r = rk.satu(order, rencana_id) if order else None
    if not r:
        raise HTTPException(status_code=404, detail="Picking list tidak ditemukan. Kirimannya mungkin sudah berubah.")
    jalur = await jalur_kirim.semua()
    semua = await db.wms_tasks.find({**TUGAS, "order_id": order_id, "warehouse_id": warehouse_id, "status": {"$ne": "cancelled"}}, {"_id": 0}).sort("created_at", 1).to_list(None)
    tugas = [t for t in semua if rk.id_pasti(order, t.get("rencana_id") or "") == r["id"]]
    bawa = [b for b in await _bawaan({"sales_order_id": order_id, "source_warehouse_id": warehouse_id, "status": {"$nin": ["cancelled", "returned"]}}) if (b.get("rencana_id") or r["id"]) == r["id"]]
    if not tugas and not bawa:
        raise HTTPException(status_code=404, detail="Tidak ada barang kiriman ini di gudang ini.")
    kepala, = await _rapikan(await _kelompok(tugas, bawa), jalur)
    kepala.pop("_pengantar")
    hidup = [t for t in tugas if t.get("status") not in sg.SELESAI_KELUAR]
    d = await trip_service.picking_list([order_id], [], [warehouse_id], [{"order_id": order_id, "rencana_id": r["id"]}]) if hidup else {"warehouses": []}
    isi = next((w for w in d["warehouses"] if w["warehouse_id"] == warehouse_id), {"rolls": [], "tanpa_roll": []})
    milik = {i: tid for tid, ids in (await _roll_alokasi(tugas)).items() for i in ids}
    milik.update({e["roll_id"]: t["id"] for t in tugas for e in t.get("scan_log") or [] if e.get("scan_type") in ("pick", "pick_dibawa") and e.get("roll_id")})
    per_barang = {t["product_id"]: t["id"] for t in hidup}
    qc = await qc_pesanan.untuk_layar(order) or {}
    per_qc = qc.pop("per", {})
    qc.pop("rolls", None)
    buku = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for b in bawa for x in bawa_transit.isi_roll(b)]}}, bawa_transit.KOLOM_ROLL)}
    terbawa = [(bawa_transit.keadaan_roll(b, x["roll_id"], buku.get(x["roll_id"]) or {}), x) for b in bawa for x in bawa_transit.isi_roll(b)]
    terbawa = [("tiba" if k == "tiba" else "dibawa", x) for k, x in terbawa if k != "kembali"]
    sudah = {x["roll_id"] for _k, x in terbawa}
    rolls = [{"roll_id": x["roll_id"], "roll_no": x["roll_no"], "task_id": milik.get(x["roll_id"]) or per_barang.get(x["product_id"], ""), "product_id": x["product_id"], "product_name": x["product_name"],
              "lot": x["lot"] or "", "bin": x["bin"], "panjang": x["length"], "satuan": x["unit"] or "", "diambil": x["picked"], "bertag": x["tagged"], "potong": x["potong"], "ditolak": x["ditolak"],
              "qc": per_qc.get(x["roll_id"]) or None, "keadaan": "diambil" if x["picked"] else "belum_diambil"} for x in isi["rolls"] if x["roll_id"] not in sudah]
    rolls += [{"roll_id": x["roll_id"], "roll_no": x.get("roll_no") or "", "task_id": milik.get(x["roll_id"], ""), "product_id": x["product_id"], "product_name": x["product_name"], "lot": x.get("lot") or "", "bin": "",
               "panjang": x.get("length"), "satuan": x["unit"], "diambil": True, "bertag": True, "potong": False, "ditolak": None, "qc": None, "keadaan": k} for k, x in terbawa]
    siap = await roll_siap(order_id, warehouse_id, r["id"], so=order)
    ditolak = await roll_ditolak_pesanan.tanda_banyak(x["id"] for x in siap)
    bisa = [x["id"] for x in siap if not ditolak.get(x["id"]) or ditolak[x["id"]].get("izin")]
    lewat = (jalur.get(warehouse_id) or {}).get("cara") == jalur_kirim.TRANSIT
    return {**kepala, **_jalur(jalur, warehouse_id),
            "barang": [{"task_id": t["id"], "product_id": t["product_id"], "product_name": t.get("product_name", ""), "sku": t.get("sku", ""), "unit": t.get("unit", ""), "qty": t.get("quantity"), "diambil": t.get("picked_qty"),
                        "picked_qty": t.get("picked_qty"), "shipped_qty": t.get("shipped_qty"), "dibawa": round(sum(float(x.get("length") or 0) for _k, x in terbawa if x["product_id"] == t["product_id"]), 2),
                        "versi_warna": t.get("versi_warna"), "status": t.get("status"), "terhenti": t.get("status") == "escalated", "escalation": t.get("escalation"), "contoh": t.get("task_subtype") == "sample_cut"} for t in tugas],
            "rolls": rolls, "tanpa_roll": isi["tanpa_roll"], "qc": qc,
            "bawaan": [{"id": b["id"], "kode": b["code"], "status": bawa_transit.keadaan(b), "status_label": bawa_transit.LABEL[bawa_transit.keadaan(b)], "roll": len(bawa_transit.isi_roll(b)), "pada": b["created_at"],
                        "oleh": b.get("requested_by", "")} for b in bawa],
            "aksi": {"bawa": {"boleh": bool(bisa), "sebab": "" if bisa else "Roll yang diambil sedang ditahan." if siap else "Belum ada roll yang diambil.", "roll": len(bisa), "roll_ids": bisa} if lewat else None}}


async def cari_tugas(warehouse_id: str, order_id: str, rencana_id: str, kode: str) -> Tuple[str, str]:
    """(tugas, id roll) yang dimaksud satu pindaian di picking list ini. Rollnya dicadangkan untuk kiriman ini → tugasnya; barangnya sama tetapi
    rollnya lain → tugas barang itu yang menilai, sama dengan memindai di tugasnya."""
    from services.daftar_muat import _kenali
    kode = str(kode or "").strip()
    rid = (await _kenali([kode])).get(kode)
    if not rid:
        raise rk.galat("ROLL_TIDAK_DIKENAL", f"{kode or 'Kode'} tidak dikenal. Pindai label atau tag rollnya.", 404)
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    r = rk.satu(order, rencana_id) if order else None
    rows = await db.wms_tasks.find({**TUGAS, "order_id": order_id, "warehouse_id": warehouse_id, "status": {"$nin": list(sg.SELESAI_KELUAR)}, "task_subtype": {"$ne": "sample_cut"}}, {"_id": 0}).sort("created_at", 1).to_list(None)
    tugas = [t for t in rows if r and rk.id_pasti(order, t.get("rencana_id") or "") == r["id"]]
    roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "roll_no": 1, "product_id": 1}) or {}
    if any(e.get("roll_id") == rid and e.get("scan_type") == "pick" for t in tugas for e in t.get("scan_log") or []):
        raise rk.galat("SUDAH_DIAMBIL", f"Roll {roll.get('roll_no') or kode} sudah dipindai.", 409)
    alok = await _roll_alokasi(tugas)
    t = next((t for t in tugas if rid in (alok.get(t["id"]) or [])), None) or next(
        (t for t in tugas if t["product_id"] == roll.get("product_id") and float(t.get("quantity") or 0) - float(t.get("picked_qty") or 0) > EPS), None)
    if not t:
        raise rk.galat("BUKAN_ISINYA", f"Roll {roll.get('roll_no') or kode} bukan barang di picking list ini. Kembalikan ke raknya.", 409)
    return t["id"], rid
