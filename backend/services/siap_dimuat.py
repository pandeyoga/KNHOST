"""ALUR-KIRIM (C1, C3) — barang yang sudah ada di tempat muatnya dan menunggu dibuatkan pengiriman.

Tempat muat = gedung Transit, atau gudang yang mengirim langsung (`jalur_kirim`). Satu baris = satu kiriman pesanan di satu tempat muat, beserta
kelengkapannya PER GUDANG ASAL ("Gudang Woven 10 dari 10, Gudang Knitting 4 dari 6"), jadi orang Transit tahu yang masih ditunggu. Belum lengkap
boleh berangkat dulu. Baca saja; yang membuat pengirimannya `perjalanan_service.simpan`.

Surat jalan versi lama (terbit sebelum alur ini, atau kirim balik retur) yang belum diangkut tampil sebagai baris sendiri: `surat_lama`.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import bawa_transit, jalur_kirim
from services import outbound_task_state as ots
from services import rencana_kirim as rk

EPS = 0.01
Kunci = Tuple[str, str, str]      # (tempat muat, pesanan, kiriman)


async def _dimuat(order_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """{id roll: pengirimannya} untuk roll yang sudah masuk pengiriman yang belum berangkat."""
    out: Dict[str, Dict[str, Any]] = {}
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.order_id": {"$in": list(order_ids)}}, {"_id": 0, "id": 1, "number": 1, "muatan.order_id": 1, "muatan.roll": 1}):
        for m in p["muatan"]:
            for isi in (m.get("roll") or {}).values():
                out.update({x["roll_id"]: {"id": p["id"], "number": p["number"]} for x in isi})
    return out


async def _kelompok(tugas: List[Dict[str, Any]], pesanan: Dict[str, Dict[str, Any]]) -> Dict[Kunci, List[Dict[str, Any]]]:
    """Roll yang siap naik truk per kiriman, belum masuk pengiriman mana pun."""
    from services.loading_check_service import EXPECTED_STATUSES, ringkas_siap, roll_siap
    out: Dict[Kunci, List[Dict[str, Any]]] = {}
    milik: Dict[str, Tuple[Kunci, Dict[str, Any], str]] = {}
    darurat = set()
    for t in tugas:
        k = (t["warehouse_id"], t["order_id"], rk.id_pasti(pesanan.get(t["order_id"]) or {"id": t["order_id"]}, t.get("rencana_id") or ""))
        ids, kapan, tanpa = ringkas_siap([t])
        asal = {e["roll_id"]: e.get("asal_gudang") or "" for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id")}
        milik.update({i: (k, t, asal.get(i) or (t.get("asal_bawaan") or [""])[0]) for i in ids})
        if tanpa:
            darurat.add(k)
    sudah = await _dimuat({t["order_id"] for t in tugas})
    kolom = {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "length_remaining": 1, "unit": 1, "last_transfer": 1, "rfid_tag_id": 1}
    async for r in db.inventory_rolls.find({"id": {"$in": [i for i in milik if i not in sudah]}, "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}}, kolom):
        k, t, asal = milik[r["id"]]
        out.setdefault(k, []).append({**r, "task_id": t["id"], "product_name": t.get("product_name", ""), "asal_id": asal or t["warehouse_id"],
                                      "sejak": (r.get("last_transfer") or {}).get("date") or t.get("updated_at") or ""})
    for k in darurat:      # diambil tanpa pindai: rollnya ditebak dari cadangan pesanannya, orang yang memilih
        for r in await roll_siap(k[1], k[0], k[2]):
            if r["id"] not in sudah and not any(x["id"] == r["id"] for x in out.get(k, [])):
                t = next((t for t in tugas if t["id"] == r["task_id"]), {})
                out.setdefault(k, []).append({**r, "product_name": t.get("product_name", ""), "asal_id": k[0], "sejak": t.get("updated_at") or ""})
    return out


async def _asal(kunci: Iterable[Kunci], pesanan: Dict[str, Dict[str, Any]], jalur: Dict[str, Dict[str, Any]]) -> Dict[Kunci, List[Dict[str, Any]]]:
    """Kelengkapan tiap kiriman per gudang asalnya, dalam roll: `tiba`, `dibawa`, dan `belum` (masih harus diambil atau dibawa)."""
    from services.picking_list import TUGAS, _roll_alokasi
    from services.saringan_gudang import SELESAI_KELUAR
    kunci = list(kunci)
    oids = list({k[1] for k in kunci})
    per: Dict[Kunci, Dict[str, Dict[str, int]]] = {k: {} for k in kunci}

    def catat(tempat: str, oid: str, rid: str, asal: str, kolom: str, n: int) -> None:
        k = (tempat, oid, rk.id_pasti(pesanan.get(oid) or {"id": oid}, rid))
        if k in per and n:
            per[k].setdefault(asal, {"tiba": 0, "dibawa": 0, "belum": 0})[kolom] += n
    bawa = await db[bawa_transit.COLL].find({"jenis": bawa_transit.BAWA, "sales_order_id": {"$in": oids}, "status": {"$nin": ["cancelled", "returned"]}}, {"_id": 0}).to_list(None)
    rolls = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for b in bawa for x in bawa_transit.isi_roll(b)]}}, bawa_transit.KOLOM_ROLL)} if bawa else {}
    jalan = {i for i, x in rolls.items() if x.get("status") == "in_transit_transfer"}
    for b in bawa:
        k = [bawa_transit.keadaan_roll(b, x["roll_id"], rolls.get(x["roll_id"]) or {}) for x in bawa_transit.isi_roll(b)]
        for kolom, n in (("tiba", k.count("tiba")), ("dibawa", k.count("di_jalan"))):
            catat(b["dest_warehouse_id"], b["sales_order_id"], b.get("rencana_id") or "", b["source_warehouse_id"], kolom, n)
    tugas = await db.wms_tasks.find({**TUGAS, "order_id": {"$in": oids}, "status": {"$nin": list(SELESAI_KELUAR)}}, {"_id": 0}).to_list(None)
    alok = await _roll_alokasi(tugas)
    for t in tugas:
        j = jalur.get(t["warehouse_id"]) or {}
        tempat = j.get("transit_id") or t["warehouse_id"]
        sisa = float(t.get("quantity") or 0) - float(t.get("picked_qty") or 0) > EPS
        ambil = {e["roll_id"] for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id")}
        punya = set(alok.get(t["id"]) or []) | ambil
        if j.get("cara") == jalur_kirim.LANGSUNG:      # satu gudang: yang sudah diambil = sudah di tempat muatnya
            catat(tempat, t["order_id"], t.get("rencana_id") or "", t["warehouse_id"], "tiba", len(ambil))
            belum = len(punya - ambil)
        else:
            belum = len(punya - jalan)
        catat(tempat, t["order_id"], t.get("rencana_id") or "", t["warehouse_id"], "belum", belum or (1 if sisa and not punya - ambil else 0))
    return {k: [{"warehouse_id": w, "gudang": (jalur.get(w) or {}).get("gudang", ""), "total": sum(n.values()), **n} for w, n in sorted(v.items(), key=lambda x: (jalur.get(x[0]) or {}).get("gudang", ""))]
            for k, v in per.items()}


def _ditunggu(asal: List[Dict[str, Any]]) -> str:
    return " dan ".join(f"{a['dibawa'] + a['belum']} roll dari {a['gudang']}" for a in asal if a["dibawa"] + a["belum"])


def tahan_bayar(o: Dict[str, Any], k: Kunci, bayar: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    from services import izin_muat
    return {"kode": "bayar", "kalimat": bayar["kalimat"], "minta_izin": "keuangan", "diminta_pada": (izin_muat.bayar_diminta(o, k[0], k[2]) or {}).get("pada", "")} if bayar else None


async def _tahan(o: Dict[str, Any], k: Kunci, rolls: List[Dict[str, Any]], bayar: Optional[Dict[str, Any]], batal: bool, ditolak: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Sebab kiriman ini belum boleh dimuat, dan siapa yang bisa mengizinkan. None = boleh."""
    from services import qc_pesanan
    from services.picking_list import KALIMAT_BATAL
    if batal:
        return {"kode": "batal", "kalimat": KALIMAT_BATAL, "minta_izin": "", "diminta_pada": ""}
    if bayar:
        return tahan_bayar(o, k, bayar)
    qc = await qc_pesanan.untuk_muat(k[1], rolls, k[0]) if qc_pesanan.diminta(o) else None
    if qc and qc["sebab"] and not (qc["semua"] and rolls and all(qc["per"].get(r["id"]) == "lulus" for r in rolls)):
        return {"kode": "qc", "kalimat": qc["sebab"], "minta_izin": "", "diminta_pada": ""}
    if rolls and all(ditolak.get(r["id"]) and not ditolak[r["id"]].get("izin") for r in rolls):
        return {"kode": "ditolak", "kalimat": f"Semua rollnya sedang ditahan: {ditolak[rolls[0]['id']].get('label') or 'ditolak mutu'}. Ganti rollnya atau minta izin kirim.", "minta_izin": "kepala_gudang", "diminta_pada": ""}
    return None


async def _baris(kel: Dict[Kunci, List[Dict[str, Any]]], pesanan: Dict[str, Dict[str, Any]], jalur: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    from services import roll_ditolak_pesanan, so_cancel_service, syarat_kirim
    from services.dispatch_payment_gate import holds_for_orders
    from services.work_labels import entity_names
    oids = list({k[1] for k in kel})
    asal = await _asal(kel, pesanan, jalur)
    bayar = await syarat_kirim.tanda_kirim(oids, await holds_for_orders(oids)) if oids else {}
    batal = await so_cancel_service.held_orders(oids)
    pt = await entity_names(o.get("entity_id") for o in pesanan.values())
    ditolak = await roll_ditolak_pesanan.tanda_banyak(r["id"] for rs in kel.values() for r in rs)
    from services import loading_check_service as lcs
    kosong = set(await lcs.tanpa_label([r for rs in kel.values() for r in rs]))
    rencana: Dict[tuple, Dict[str, Any]] = {}
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.order_id": {"$in": oids}}, {"_id": 0, "id": 1, "number": 1, "vehicle_plate": 1, "driver_name": 1, "courier_name": 1, "warehouse_id": 1, "muatan": 1}):
        for m in p["muatan"]:
            if not m.get("roll") and not m.get("surat_lama"):
                rencana[(m["order_id"], m["rencana_id"])] = {"id": p["id"], "number": p["number"], "armada": p.get("vehicle_plate") or p.get("courier_name") or ""}
    out = []
    for k, rolls in kel.items():
        o = pesanan.get(k[1]) or {}
        semua = rk.baca(o) if o else []
        r = next((x for x in semua if x["id"] == k[2]), None)
        if not r:
            continue
        rolls = sorted(rolls, key=lambda x: (x["product_name"], x.get("roll_no") or ""))
        jumlah: Dict[str, float] = {}
        for x in rolls:
            jumlah[x.get("unit") or ""] = round(jumlah.get(x.get("unit") or "", 0.0) + float(x["length_remaining"]), 2)
        izin = lcs.hasil_muat(o, k[0], k[2]) or {}      # sudah diizinkan sebelum ada truknya
        izin = {x["roll_id"] for x in izin.get("manifest") or []} if izin.get("result") in lcs.LOLOS else set()
        tanpa = [x for x in rolls if x.get("roll_no") in kosong and x["id"] not in izin]
        a, tahan = asal.get(k) or [], await _tahan(o, k, rolls, bayar.get(k[1]), k[1] in batal, ditolak)
        out.append({"warehouse_id": k[0], "kunci": f"{k[1]}:{k[2]}", "order_id": k[1], "rencana_id": k[2], "versi": r["versi"], "order_number": o.get("number", ""), "customer_id": o.get("customer_id", ""),
                    "customer_name": o.get("customer_name", ""), "entity_id": o.get("entity_id", ""), "entity_name": pt.get(o.get("entity_id"), ""), "kiriman_ke": semua.index(r) + 1 if len(semua) > 1 else 0,
                    "kiriman_dari": len(semua), "tujuan": "" if r["cara"] == "ambil" else r["alamat_ringkas"], "kota": r["kota"], "tanggal": r["tanggal"], "cara": r["cara"],
                    "kurir": {**(r.get("kurir") or {}), "sebutan": rk.sebut_kurir(r), "ongkir": r.get("ongkir") or {}}, "asal": a, "lengkap": not _ditunggu(a), "ditunggu": _ditunggu(a),
                    "siap": {"roll": len(rolls), "jumlah": [{"qty": q, "unit": u} for u, q in jumlah.items()]},
                    "rolls": [{"roll_id": x["id"], "roll_no": x.get("roll_no") or "", "product_id": x["product_id"], "product_name": x["product_name"], "lot": x.get("lot") or "",
                               "panjang": round(float(x["length_remaining"]), 2), "satuan": x.get("unit") or "", "asal": (jalur.get(x["asal_id"]) or {}).get("gudang", ""), "ditolak": ditolak.get(x["id"]), "bertag": x.get("roll_no") not in kosong} for x in rolls],
                    "tanpa_tag": {"roll_ids": [x["id"] for x in tanpa], "kalimat": lcs.sebut_tanpa_tag([x.get("roll_no") or x["id"] for x in tanpa])} if tanpa else None,
                    "sejak": min((x["sejak"] for x in rolls if x["sejak"]), default=""), "boleh": tahan is None, "tahan": tahan, "direncanakan": rencana.get((k[1], k[2])), "surat_lama": None})
    return out


async def _surat_lama(scope: Dict[str, Any], cari: str) -> List[Dict[str, Any]]:
    from services import logistics_service as lg
    from services.work_labels import entity_names
    dibawa = await db.perjalanan_kirim.distinct("muatan.surat_lama.shipment_no", {"status": "disusun", "muatan.surat_lama": {"$exists": True}})
    rows, _n = await lg.halaman_belum_diangkut({**scope, "shipment_no": {"$nin": dibawa}} if dibawa else scope, cari=cari)
    ids = [i for r in rows for i in r["shipment_ids"]]
    per = {s["id"]: s async for s in db.shipments.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "rolls": 1, "product_name": 1, "product_id": 1, "ref_order_id": 1, "warehouse_id": 1})}
    no = {r["id"]: r.get("roll_no") or "" async for r in db.inventory_rolls.find({"id": {"$in": [x.get("roll_id") for s in per.values() for x in s.get("rolls") or []]}}, {"_id": 0, "id": 1, "roll_no": 1})}
    pt = await entity_names(r.get("entity_id") for r in rows)
    out = []
    for r in rows:
        sj = [per[i] for i in r["shipment_ids"] if i in per]
        isi = [{"roll_id": x.get("roll_id"), "roll_no": no.get(x.get("roll_id"), ""), "product_id": s.get("product_id", ""), "product_name": s.get("product_name", ""), "lot": x.get("lot") or "",
                "panjang": x.get("length"), "satuan": x.get("unit") or "", "asal": "", "ditolak": None} for s in sj for x in s.get("rolls") or []]
        jumlah: Dict[str, float] = {}
        for x in isi:
            jumlah[x["satuan"]] = round(jumlah.get(x["satuan"], 0.0) + float(x["panjang"] or 0), 2)
        ambil = r.get("fulfillment_method") == "ambil"
        out.append({"warehouse_id": r.get("warehouse_id") or (sj[0].get("warehouse_id") if sj else ""), "kunci": f"sj:{r['shipment_no']}", "order_id": r.get("order_id") or (sj[0].get("ref_order_id") if sj else "") or "",
                    "rencana_id": r.get("rencana_id") or "", "versi": 0, "order_number": r.get("order_number", ""), "customer_id": r.get("customer_id", ""), "customer_name": r.get("customer_name", ""),
                    "entity_id": r.get("entity_id", ""), "entity_name": pt.get(r.get("entity_id"), ""), "kiriman_ke": 0, "kiriman_dari": 1, "tujuan": r.get("shipping_address") or "", "kota": "",
                    "tanggal": r.get("pickup_date") or r.get("delivery_date") or "", "cara": "ambil" if ambil else "kirim", "kurir": {"jenis": "", "sebutan": "", "ongkir": {}}, "asal": [], "lengkap": True, "ditunggu": "",
                    "siap": {"roll": len(isi), "jumlah": [{"qty": q, "unit": u} for u, q in jumlah.items()]}, "rolls": isi, "sejak": r.get("created_at") or "", "boleh": True, "tahan": None, "direncanakan": None,
                    "surat_lama": {"shipment_no": r["shipment_no"], "pada": r.get("created_at") or "", "shipment_ids": r["shipment_ids"]}})
    return out


SIAP = {"flow_type": "outbound", "status": {"$in": list(ots.ACTIVE_PICK)}, "picked_qty": {"$gt": 0}}


async def _baca(tugas: List[Dict[str, Any]], jalur: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": list({t["order_id"] for t in tugas if t.get("order_id")})}}, {"_id": 0})}
    return await _baris(await _kelompok([t for t in tugas if t.get("order_id") in pesanan], pesanan), pesanan, jalur)


async def daftar(query: Dict[str, Any], scope_sj: Dict[str, Any], *, cari: str = "", surat_lama: bool = True) -> List[Dict[str, Any]]:
    """Dikelompokkan per tempat muat. `query` = saringan tugas dan `scope_sj` = saringan surat jalan yang sudah dipagari PT dan gudang pembacanya."""
    jalur = await jalur_kirim.semua()
    tempat = [w for w, j in jalur.items() if j["cara"] == jalur_kirim.LANGSUNG]
    tugas = await db.wms_tasks.find({"$and": [query, {**SIAP, "warehouse_id": {"$in": tempat}}]}, {"_id": 0}).to_list(None)
    kata = (cari or "").lower().split()
    rows = [x for x in await _baca(tugas, jalur) if all(k in f"{x['order_number']} {x['customer_name']} {x['tujuan']} {x['kota']}".lower() for k in kata)]
    rows += await _surat_lama(scope_sj, cari) if surat_lama else []
    per: Dict[str, List[Dict[str, Any]]] = {}
    for x in sorted(rows, key=lambda x: (x["tanggal"] or "9999", x["order_number"], x["kiriman_ke"])):
        per.setdefault(x["warehouse_id"], []).append(x)
    return sorted(({"warehouse_id": w, "gudang": (jalur.get(w) or {}).get("gudang", ""), "lewat_gerbang": bool((jalur.get(w) or {}).get("lewat_gerbang")), "jumlah": len(xs), "kiriman": xs}
                   for w, xs in per.items()), key=lambda g: g["gudang"])


async def kiriman(order_id: str, rencana_id: str, warehouse_id: str) -> Optional[Dict[str, Any]]:
    """Satu kiriman di satu tempat muat, isinya sama dengan barisnya di daftar. None = tidak ada yang siap."""
    jalur = await jalur_kirim.semua()
    tugas = await db.wms_tasks.find({**SIAP, "order_id": order_id, "warehouse_id": warehouse_id}, {"_id": 0}).to_list(None)
    o = {"id": order_id, "rencana_kirim": (await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "rencana_kirim": 1}) or {}).get("rencana_kirim")}
    return next((x for x in await _baca(tugas, jalur) if x["rencana_id"] == rk.id_pasti(o, rencana_id)), None)
