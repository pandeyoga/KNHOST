"""G6-D — USULAN TOKO untuk rencana kunjungan seorang sales, dengan alasan yang bisa dibaca.

Alasan (terberat lebih dulu): `tagihan` lewat tempo · `janji` tindak lanjut yang jatuh minggu itu · `jatuh_tempo` segera ·
`turun` belanja menurun · `lama` tidak dikunjungi. Tidak ada hitungan baru: tagihan = daftar tagih sales
(`customer_service.collection_worklist`), belanja = laporan pergerakan toko (`customer_movement`), batasnya pengaturan
`kunjungan.*` dan `ar.collection_horizon_days`. Toko yang sudah direncanakan minggu itu tidak ditawarkan lagi.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List

from core_utils import rupiah
from db import db
from services import tindak_lanjut as tl
from services.book_date import tanggal_buku
from services.customer_service import collection_worklist

BOBOT = {"tagihan": 5, "janji": 4, "jatuh_tempo": 3, "turun": 2, "lama": 1}


def _selisih(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


async def _terakhir_dikunjungi(ids: List[str]) -> Dict[str, str]:
    pipa = [{"$match": {"customer_id": {"$in": ids}, "status": "done"}}, {"$group": {"_id": "$customer_id", "t": {"$max": "$date"}}}]
    return {r["_id"]: r["t"] async for r in db.hr_visits.aggregate(pipa)}


async def _tagihan(sales: Dict[str, Any], pt: List[str], sampai: int) -> Dict[str, Dict[str, Any]]:
    """customer_id → {lewat, telat, segera, sisa_hari} dari tagihan yang memang ia tagih (bukan yang hanya ia ikuti)."""
    from services.work_desk_service import jendela_tagih
    jendela = min(sampai, await jendela_tagih())
    out: Dict[str, Dict[str, Any]] = {}
    for r in await collection_worklist(sales, sales_id=sales["id"], entity_ids=pt):
        if r.get("peran_tagih") == "co_sales" or float(r.get("outstanding") or 0) <= 0:
            continue
        x = out.setdefault(r["customer_id"], {"lewat": 0.0, "telat": 0, "segera": 0.0, "sisa_hari": None})
        hari = int(r.get("days_late") or 0)
        if hari > 0:
            # U-17 — hanya bagian yang lewat; sisa pesanan yang belum jatuh tempo bukan "lewat" (dulu ikut terjumlah).
            x["lewat"] += float(r.get("overdue_amount") or 0)
            x["telat"] = max(x["telat"], hari)
        elif hari >= -jendela:
            x["segera"] += float(r["outstanding"])
            x["sisa_hari"] = -hari if x["sisa_hari"] is None else min(x["sisa_hari"], -hari)
    return out


async def usulan(sales: Dict[str, Any], week: str, pt: List[str], batas: int = 50) -> Dict[str, Any]:
    from services.customer_movement import _nilai_belanja   # noqa: SLF001 — satu ekspresi nilai belanja dengan laporannya
    from services.nilai_pengaturan import nilai
    ent = pt[0] if len(pt) == 1 else ""
    hari_lama = int(await nilai("kunjungan.hari_tanpa_kunjungan", ent))
    persen_turun = int(await nilai("kunjungan.turun_beli_persen", ent))
    jendela = int(await nilai("kunjungan.periode_banding_hari", ent))
    hi = tanggal_buku()
    toko = {c["id"]: c async for c in db.customers.find(
        {"entity_id": {"$in": pt}, "status": {"$nin": ["inactive", "merged"]}, "shared_walk_in": {"$ne": True},
         "$or": [{"assigned_sales_id": sales["id"]}, {"sales_team.sales_id": sales["id"]}]},
        {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1})}
    sudah = {p["customer_id"] async for p in db.visit_plans.find(
        {"sales_id": sales["id"], "date": {"$gte": week, "$lte": tl.geser(week, 6)}, "status": {"$ne": "batal"}},
        {"_id": 0, "customer_id": 1})}
    ids = [i for i in toko if i not in sudah]
    terakhir = await _terakhir_dikunjungi(ids)
    tagihan = await _tagihan(sales, pt, max(7, _selisih(hi, tl.geser(week, 6))))   # jatuh tempo 7 hari ini atau sampai akhir minggu itu
    kini = await _nilai_belanja(ids, pt, tl.geser(hi, 1 - jendela), hi) if persen_turun else {}
    dulu = await _nilai_belanja(ids, pt, tl.geser(hi, 1 - 2 * jendela), tl.geser(hi, -jendela)) if persen_turun else {}
    janji: Dict[str, Dict[str, Any]] = {}
    async for d in db[tl.KOL].find({"$and": [tl.klausa_pemilik([sales["id"]]), tl.terbuka({"customer_id": {"$in": ids}})]},
                                   {"_id": 0}):
        t = tl.tampil(d, hi)
        if t["date"] and t["date"] <= tl.geser(week, 6) and (d["customer_id"] not in janji or t["date"] < janji[d["customer_id"]]["date"]):
            janji[d["customer_id"]] = t
    rows = []
    for i in ids:
        alasan: List[Dict[str, Any]] = []
        t = tagihan.get(i)
        if t and t["lewat"] > 0:
            alasan.append({"jenis": "tagihan", "teks": f"{rupiah(t['lewat'])} lewat tempo {t['telat']} hari", "angka": t["telat"]})
        if i in janji:
            j = janji[i]
            kapan = f"terlambat {j['days_late']} hari" if j["days_late"] else "hari ini" if j["date"] == hi else "minggu ini"
            alasan.append({"jenis": "janji", "teks": f"Tindak lanjut {kapan}: {j['note'] or 'hubungi lagi'}"[:120], "angka": j["days_late"]})
        if t and t["segera"] > 0:
            kapan = "hari ini" if not t["sisa_hari"] else f"{t['sisa_hari']} hari lagi"
            alasan.append({"jenis": "jatuh_tempo", "teks": f"{rupiah(t['segera'])} jatuh tempo {kapan}", "angka": -(t["sisa_hari"] or 0)})
        lama_nilai = dulu.get(i, 0.0)
        if persen_turun and lama_nilai > 0:
            turun = round(100 * (lama_nilai - kini.get(i, 0.0)) / lama_nilai)
            if turun >= persen_turun:
                alasan.append({"jenis": "turun", "teks": f"Belanja turun {turun}% dibanding {jendela} hari sebelumnya", "angka": turun})
        if hari_lama:
            if i not in terakhir:
                alasan.append({"jenis": "lama", "teks": "Belum pernah dikunjungi", "angka": 0})
            elif _selisih(terakhir[i], hi) >= hari_lama:
                n = _selisih(terakhir[i], hi)
                alasan.append({"jenis": "lama", "teks": f"Sudah {n} hari tidak dikunjungi", "angka": n})
        if alasan:
            c = toko[i]
            rows.append({"customer_id": i, "customer_name": c.get("name") or "", "code": c.get("code") or "", "city": c.get("city") or "",
                         "last_visit": terakhir.get(i, ""), "alasan": alasan})
    rows.sort(key=lambda r: (-BOBOT[r["alasan"][0]["jenis"]], -r["alasan"][0]["angka"], -len(r["alasan"]), r["customer_name"].lower()))
    return {"rows": rows[:batas], "total": len(rows)}
