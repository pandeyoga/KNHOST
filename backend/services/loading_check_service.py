"""FASE R4 — FINAL LOADING CHECK: sweep handheld vs manifest SO sebelum naik mobil.

Memakai koleksi `rfid_verify_sessions` yang sama (kind="loading_check") agar tidak
ada mesin kembar. Hasil terakhir disimpan di `sales_orders.loading_check`; dispatch
DIBLOKIR bila ada sesi terbuka atau hasil terakhir tidak bersih.

PREP-D2 (K-GDG-02/03) — gedung bermode gate dengan gate OUT tertaut: kebijakan "wajib cek muat" dipenuhi gate
(validasi per trip sesudah SJ terbit); cek muat handheld tetap tersedia sebagai cadangan dan hasilnya tetap mengikat.

P1-B (INV-MUAT-01) — yang diharapkan naik = roll yang SUDAH diambil dan belum berangkat (`roll_siap`), untuk kiriman atau tugas
yang diminta saja. Roll yang masih di rak dan kiriman lain pesanan itu tidak ikut dituntut, dan tidak ikut dibebaskan: hasil cek
dan izin hanya berlaku untuk roll di `manifest`-nya. Pesanan yang dipecah menyimpan hasil per kiriman
(`loading_checks_kiriman.<gudang>.<kiriman>`); `loading_check` dan `loading_checks.<gudang>` tetap hasil yang terakhir.
Pintu terakhirnya `dispatch_guard`, dijalankan `perjalanan_service` sambil memegang kunci pesanan, tepat sebelum surat jalannya berlaku.

PP-03 — satu cek muat untuk SATU TRUK, dari alat mana pun (`perjalanan_id`). Yang diharapkan = daftar roll truk itu (`daftar_muat.isi`).
Barangnya dibagi ke beberapa truk dan rollnya belum dipilih → sesi TERBUKA: roll yang terbaca alat menjadi daftar truknya, dan yang
tidak terbaca tidak dihitung kurang karena memang untuk truk lain. Hasilnya di `loading_checks_truk.<gudang>.<perjalanan>.<kiriman>`.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, safe_doc

# FIX-10 (B3a SSOT-1) — status ROLL yang dipegang pesanan (`roll_service.RELEASABLE_HELD_STATUSES`). `allocated` milik
# `sales_orders.allocations[].status`, bukan status roll — dulu bocor ke daftar ini.
from services.roll_service import RELEASABLE_HELD_STATUSES as _HELD  # noqa: E402
EXPECTED_STATUSES = list(_HELD)
BELUM_DIAMBIL = "Belum ada roll yang diambil untuk muatan ini. Ambil dan pindai rollnya dulu."
# DS-T20 — bukti radio C5 di sesi cek muat (ditulis `handheld_range.record`), dibaca layar hasil cek muat web.
RADIO_FIELDS = ("scan_ranges", "excluded_reads", "nearby_reads")


EPS = 0.01
LOLOS = ("clean", "override", "simulated")
TUNGGU = 30.0      # detik; dua petugas di truk yang sama menunggu gilirannya, bukan ditolak


def _open_q(order_id: str, warehouse_id: Optional[str], rencana_id: str = "", perjalanan_id: str = "") -> Dict[str, Any]:
    """G3 V3-WMS-02 — sesi per pengiriman (SO + gudang); sesi SO-lama (tanpa gudang) tetap menahan. Untuk satu kiriman: sesi
    kiriman itu, atau sesi yang mencakup semua kirimannya. Untuk satu truk: sesi truk itu, atau sesi yang tidak menyebut truk."""
    q: Dict[str, Any] = {"kind": "loading_check", "order_id": order_id, "status": "open"}
    if warehouse_id:
        q["warehouse_id"] = {"$in": [warehouse_id, None]}
    if rencana_id:
        q["rencana_id"] = {"$in": [rencana_id, "", None]}
    if perjalanan_id:
        q["perjalanan_id"] = {"$in": [perjalanan_id, "", None]}
    return q


async def _pesanan(order_id: str) -> Dict[str, Any]:
    return await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}


async def _muatan(so: Dict[str, Any], order_id: str, warehouse_id: Optional[str], rencana_id: str, perjalanan_id: str, *, wajib: bool = False) -> Dict[str, Any]:
    """Roll satu muatan: `{rid, pj, rolls, sumber, calon, truk, jatah, ini, r}`. `pj` = truknya; "" bila kirimannya tidak punya truk, atau beberapa
    kiriman diminta sekaligus. `wajib` = beberapa truk dan tidak disebut yang mana → ditolak, bukan digabung."""
    from services import daftar_muat as dm
    from services import rencana_kirim as rk
    rid = _kiriman(so, rencana_id)
    r = rk.satu(so, rid) if so.get("items") or so.get("rencana_kirim") else None
    if not r or not warehouse_id:       # semua kiriman sekaligus, atau tanpa gudang (data lama)
        rolls = await roll_siap(order_id, warehouse_id, rid, so=so)
        return {"rid": rid, "pj": "", "rolls": rolls, "sumber": dm.SEMUA, "calon": rolls, "truk": [], "jatah": {}, "ini": None, "r": r}
    semua = await dm.truk(so, r["id"], warehouse_id)
    pj = dm.pilih_truk(r, semua, perjalanan_id, wajib=wajib and sum(not t["terbit"] for t in semua) > 1)
    if any(t["perjalanan_id"] == pj and t["terbit"] for t in semua):      # gudang bergerbang: suratnya sudah terbit, barangnya sedang naik truk
        rolls = await _roll_terbit(order_id, r["id"], pj, warehouse_id, rid)
        return {"rid": rid, "pj": pj, "r": r, "rolls": rolls, "calon": rolls, "sumber": dm.SEMUA, "truk": semua, "jatah": {}, "ini": next(t for t in semua if t["perjalanan_id"] == pj), "terbit": True}
    return {"rid": rid, "pj": pj, "r": r, **await dm.isi(so, r, warehouse_id, pj, siap=await roll_siap(order_id, warehouse_id, rid, so=so))}


async def _roll_terbit(order_id: str, kiriman_id: str, perjalanan_id: str, warehouse_id: str, rid: str) -> List[Dict[str, Any]]:
    """Isi surat jalan yang sudah terbit untuk truk ini, bentuknya sama dengan `roll_siap`. Isinya tidak berubah lagi, jadi ceknya hanya mencocokkan."""
    from services import daftar_muat as dm
    ids = [x["roll_id"] for s in await dm.terbit(order_id, kiriman_id, [perjalanan_id]) if s.get("daftar_truk") and s.get("warehouse_id") == warehouse_id for x in s.get("rolls") or []]
    rows = await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1, "product_id": 1, "status": 1, "length_remaining": 1, "warehouse_id": 1, "unit": 1, "lot": 1}).sort("roll_no", 1).to_list(None)
    return [{**r, "rencana_id": rid, "task_id": "", "diambil": "", "pasti": True} for r in rows]


def _kiriman(so: Dict[str, Any], rencana_id: str) -> str:
    """Id kiriman yang dipakai menyaring: "" bila pesanannya tidak dipecah atau kirimannya tidak disebut."""
    from services import rencana_kirim as rk
    return str(rencana_id or "") if rk.dipecah(so) else ""


def _hasil_gudang(so: Dict[str, Any], warehouse_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if warehouse_id and (so.get("loading_checks") or {}).get(warehouse_id):
        return so["loading_checks"][warehouse_id]
    lc = so.get("loading_check")
    if lc and lc.get("warehouse_id") and lc["warehouse_id"] != warehouse_id:
        return None  # hasil gudang lain tidak berlaku untuk pengiriman ini
    return lc


def hasil_muat(so: Optional[Dict[str, Any]], warehouse_id: Optional[str], rencana_id: str = "") -> Optional[Dict[str, Any]]:
    """Hasil cek muat atau izin terakhir untuk gudang ini, atau untuk satu kirimannya. Kiriman yang belum punya hasil sendiri memakai
    hasil sebelum pesanannya dipecah, bukan hasil kiriman lain."""
    so = so or {}
    rid = _kiriman(so, rencana_id)
    if not rid:
        return _hasil_gudang(so, warehouse_id)
    sendiri = ((so.get("loading_checks_kiriman") or {}).get(warehouse_id or "semua") or {}).get(rid)
    umum = _hasil_gudang(so, warehouse_id)
    return sendiri or (umum if umum and not umum.get("rencana_ids") else None)


def hasil_truk(so: Optional[Dict[str, Any]], warehouse_id: Optional[str], rencana_id: str, m: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Hasil cek muat atau izin untuk muatan `m` (`_muatan`). Truk yang belum punya hasil sendiri memakai hasil kirimannya bila hasilnya dibuat
    sebelum ada truk, dan ia membawa seluruh kiriman itu sendirian atau semua rollnya memang tercatat di hasil yang lolos itu. Hasil truk lain
    tidak pernah dipakai."""
    if not m["pj"]:
        lc = hasil_muat(so, warehouse_id, rencana_id)
        return None if lc and lc.get("perjalanan_id") and m["truk"] else lc
    sendiri = (((so or {}).get("loading_checks_truk") or {}).get(warehouse_id or "semua") or {}).get(m["pj"], {}).get(m["rid"] or "satu")
    lama = None if sendiri else hasil_muat(so, warehouse_id, rencana_id)
    if not lama or lama.get("perjalanan_id"):
        return sendiri
    if len(m["truk"]) > 1 or m["ini"]["baris"]:
        isi = {r["id"] for r in m["rolls"]}
        return lama if isi and lama.get("result") in ("clean", "override", "simulated") and isi <= {x.get("roll_id") for x in lama.get("manifest") or []} else None
    return lama


async def _save_result(order_id: str, warehouse_id: Optional[str], lc: Dict[str, Any], kiriman: Iterable[str] = (), *, terbit: bool = False) -> None:
    """`loading_check` = hasil terakhir. Hasil per gudang dan per kiriman dibaca gerbang RFID saat surat jalan satu truk ditutup, jadi
    manifest-nya memuat roll semua truk yang sudah lolos, dan cek truk lain yang belum cocok tidak menghapus yang sudah lolos.
    `terbit` = dicek sesudah surat jalannya terbit: hanya menentukan boleh tidaknya truk itu berangkat, yang dibaca gerbang tidak berubah."""
    s: Dict[str, Any] = {"loading_check": lc}
    pj, gd = lc.get("perjalanan_id") or "", warehouse_id or "semua"
    if terbit:
        await db.sales_orders.update_one({"id": order_id}, {"$set": {f"loading_checks_truk.{gd}.{pj}.{(list(kiriman) or ['satu'])[0]}": lc}})
        return
    lama = await _pesanan(order_id) if pj else {}

    def gabung(dulu: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Hasil truk ini + roll truk lain yang sudah lolos."""
        if not pj or not dulu or dulu.get("result") not in LOLOS:
            return lc
        lain = [{**x, "perjalanan_id": milik} for x in dulu.get("manifest") or [] if (milik := x.get("perjalanan_id") or dulu.get("perjalanan_id") or "") != pj]
        if not lain:
            return lc
        if lc.get("result") not in LOLOS:
            return dulu
        ini = {x["roll_id"] for x in lc.get("manifest") or []}
        return {**lc, "manifest": [*(lc.get("manifest") or []), *(x for x in lain if x["roll_id"] not in ini)]}
    if warehouse_id:
        s[f"loading_checks.{warehouse_id}"] = gabung((lama.get("loading_checks") or {}).get(warehouse_id))
    for rid in kiriman:
        s[f"loading_checks_kiriman.{gd}.{rid}"] = gabung(((lama.get("loading_checks_kiriman") or {}).get(gd) or {}).get(rid))
    if pj:
        s[f"loading_checks_truk.{gd}.{pj}.{(list(kiriman) or ['satu'])[0]}"] = lc
    await db.sales_orders.update_one({"id": order_id}, {"$set": s})


def ringkas_siap(tasks: Iterable[Dict[str, Any]]) -> Tuple[Set[str], Dict[str, str], List[Dict[str, Any]]]:
    """→ (id roll yang sudah diambil dan belum berangkat, {id roll: kapan diambil}, tugas yang jumlahnya diambil tanpa pindai roll)."""
    from services.shipment_service import NON_DISPATCHABLE, picked_roll_ids
    ids: Set[str] = set()
    kapan: Dict[str, str] = {}
    tanpa: List[Dict[str, Any]] = []
    for t in tasks:
        jumlah = min(float(t.get("quantity") or 0), float(t.get("picked_qty") or 0)) - float(t.get("shipped_qty") or 0)
        if t.get("status") in NON_DISPATCHABLE or jumlah <= EPS:
            continue
        # hasil potong sample tidak dipindai ambil: rollnya tercatat di tugasnya
        punya = picked_roll_ids(t) or ([t["roll_id"]] if t.get("task_subtype") == "sample_cut" and t.get("roll_id") else [])
        ids |= set(punya)
        for e in t.get("scan_log") or []:
            if e.get("scan_type") == "pick" and e.get("roll_id") in punya:
                kapan[e["roll_id"]] = str(e.get("timestamp") or "")
        if not punya:
            tanpa.append(t)
    return ids, kapan, tanpa


async def roll_siap(order_id: str, warehouse_id: Optional[str] = None, rencana_id: str = "", task_id: str = "",
                    so: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Roll yang naik truk sekarang: sudah diambil gudang dan belum berangkat, milik kiriman atau tugas yang diminta. Tiap roll
    menyebut kirimannya (`rencana_id`), waktu diambilnya (`diambil`), dan `pasti` = rollnya memang tercatat di tugasnya.

    Yang diambil tanpa pindai roll (jalur darurat) tidak diketahui rollnya, jadi semua roll barang itu milik pesanan ini ikut
    diharapkan. Pesanan tanpa tugas gudang sama sekali (data lama): semua roll yang dipegangnya."""
    from services import rencana_kirim as rk
    so = so if so is not None else await _pesanan(order_id)
    rid = _kiriman(so, rencana_id)
    di_gudang = {"warehouse_id": warehouse_id} if warehouse_id else {}
    tasks = await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound", "status": {"$ne": "cancelled"}, **di_gudang}, {
        "_id": 0, "id": 1, "status": 1, "quantity": 1, "picked_qty": 1, "shipped_qty": 1, "scan_log": 1, "roll_id": 1, "task_subtype": 1,
        "product_id": 1, "warehouse_id": 1, "rencana_id": 1}).to_list(None)
    q: Dict[str, Any] = {"reserved_ref.type": "sales_order", "reserved_ref.id": order_id,
                         "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}, **di_gudang}
    milik: Dict[str, Tuple[str, str]] = {}      # {id roll: (kiriman, tugas)}
    darurat: Dict[tuple, List[Any]] = {}        # {(barang, gudang): [jumlah yang diambil tanpa pindai, tugas, kiriman]}
    kapan: Dict[str, str] = {}
    if tasks:
        atau: List[Dict[str, Any]] = []
        dipindai = {e["roll_id"] for t in tasks for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id")}
        for t in tasks:
            kiriman = rk.id_kiriman(so, t)
            if (task_id and t["id"] != task_id) or (rid and kiriman != rid):
                continue
            ids, w, tanpa = ringkas_siap([t])
            kapan.update(w)
            milik.update(dict.fromkeys(ids, (kiriman, t["id"])))
            for x in tanpa:
                d = darurat.setdefault((x.get("product_id"), x.get("warehouse_id")), [0.0, x["id"], kiriman])
                d[0] += min(float(x.get("quantity") or 0), float(x.get("picked_qty") or 0)) - float(x.get("shipped_qty") or 0)
                atau.append({"id": {"$nin": sorted(dipindai)}, **({"product_id": x["product_id"]} if x.get("product_id") else {}),
                             **({"warehouse_id": x["warehouse_id"]} if x.get("warehouse_id") else {})})
        if not milik and not atau:
            return []
        q["$or"] = [{"id": {"$in": sorted(milik)}}, *atau]
    rolls = await db.inventory_rolls.find(q, {
        "_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1, "product_id": 1, "status": 1,
        "length_remaining": 1, "warehouse_id": 1, "unit": 1, "lot": 1}).sort("roll_no", 1).to_list(None)
    calon = {k: sum(float(r.get("length_remaining") or 0) for r in rolls if r["id"] not in milik and (r.get("product_id"), r.get("warehouse_id")) == k) for k in darurat}

    def satu(r: Dict[str, Any]) -> Dict[str, Any]:
        if r["id"] in milik:
            return {**r, "rencana_id": milik[r["id"]][0], "task_id": milik[r["id"]][1], "diambil": kapan.get(r["id"], ""), "pasti": True}
        k = (r.get("product_id"), r.get("warehouse_id"))
        d = darurat.get(k)      # `cukup` = semua roll calonnya memang yang diambil, jadi tidak ada yang perlu dipilih orang
        return {**r, "rencana_id": d[2] if d else rid, "task_id": d[1] if d else "", "diambil": "", "pasti": False, "cukup": not d or calon[k] <= d[0] + EPS}
    return [satu(r) for r in rolls]


async def gudang_pesanan(order_id: str) -> Set[str]:
    """Gudang tempat roll yang dipegang pesanan ini berada, juga yang belum diambil."""
    return set(await db.inventory_rolls.distinct("warehouse_id", {
        "reserved_ref.type": "sales_order", "reserved_ref.id": order_id, "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}}))


async def _snapshot(rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Roll yang diharapkan naik + EPC tag aktifnya SAAT INI (dipakai start, complete, dan saat daftar truknya berubah)."""
    tag_ids = [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]
    tags = {t["id"]: t for t in await db.rfid_tags.find(
        {"id": {"$in": tag_ids}, "status": "active"}, {"_id": 0}).to_list(None)}
    expected, untagged = [], []
    for r in rolls:
        t = tags.get(r.get("rfid_tag_id"))
        if t:
            expected.append({"epc": t["epc"], "roll_id": r["id"], "roll_no": r.get("roll_no", ""),
                             "sku": t.get("sku", ""), "product_name": t.get("product_name", "")})
        else:  # RF-05 — tanpa tag / tag nonaktif / retired / tag_id menggantung
            untagged.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""),
                             "reason": "tag tidak aktif" if r.get("rfid_tag_id") else "tanpa tag"})
    return {"rolls": rolls, "expected": expected, "untagged": untagged}


async def _potong_beres(order_id: str, warehouse_id: Optional[str], rolls: List[Dict[str, Any]]) -> None:
    """WM-02 — hasil potong yang ikut dimuat harus sudah berlabel dan terverifikasi. Potongan lain pesanan ini yang belum selesai tidak
    menahan roll yang sudah siap (aturan yang sama dengan `roll_service.ship_order_rolls`)."""
    from services.roll_service import assert_cut_identity_ready, unverified_cut_children
    if not all(r["pasti"] for r in rolls) or not rolls:
        # rollnya belum diketahui: aturan utuh per gudang (G3 V3-WMS-02)
        await assert_cut_identity_ready(order_id, warehouse_id=warehouse_id or "")
        return
    ikut = {r["id"] for r in rolls}
    kids = [k for k in await unverified_cut_children(order_id, warehouse_id=warehouse_id or "") if k["id"] in ikut]
    if kids:
        from services.roll_service import pesan_potongan
        raise HTTPException(status_code=409, detail=pesan_potongan(kids))


async def start(order_id: str, scope_ids: List[str], actor_name: str,
                warehouse_id: Optional[str] = None, rencana_id: str = "", perjalanan_id: str = "") -> Dict[str, Any]:
    """Mulai (atau lanjutkan) cek muat satu truk. Dua orang yang menekan bersamaan bergantian di kunci pesanan, jadi yang kedua masuk ke
    sesi yang sama (PG-986). QC yang diminta sales dinilai di sini, jadi alat mana pun menunggunya (PG-375)."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "memulai cek muat", tunggu=TUNGGU):
        return await _mulai(order_id, scope_ids, actor_name, warehouse_id, rencana_id, perjalanan_id)


async def _mulai(order_id: str, scope_ids: List[str], actor_name: str, warehouse_id: Optional[str], rencana_id: str, perjalanan_id: str) -> Dict[str, Any]:
    from services import daftar_muat as dm
    so = await _pesanan(order_id)
    if not so:
        raise HTTPException(status_code=404, detail="SO tidak ditemukan")
    if so.get("entity_id") and so["entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="SO di luar entitas Anda")
    m = await _muatan(so, order_id, warehouse_id, rencana_id, perjalanan_id, wajib=True)
    rid, pj = m["rid"], m["pj"]
    existing = await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id, rid, pj), {"_id": 0}, sort=[("created_at", -1)])
    if existing:
        return await sesi_kini(existing["id"])
    terbit = bool(m.get("terbit"))
    if pj and not terbit:
        await dm.pastikan_belum_terbit(order_id, m["r"]["id"], pj, warehouse_id or "")
    # Gudang yang wajib cek muat, kirimannya belum punya truk (dipilih saat Kirim): yang dipindai saat memuat itulah isinya
    terbuka = m["sumber"] == dm.BELUM or bool(not pj and m["r"] and dm.perlu_truk(m["r"]) and await wajib_cek(warehouse_id))
    rolls = _calon_truk(m) if terbuka else m["rolls"]
    if not terbit:      # yang suratnya sudah terbit sudah dinilai saat terbit
        from services import qc_pesanan
        await qc_pesanan.pastikan_muat(order_id, warehouse_id, rencana_id, rolls=rolls)   # GQ-1
        # WM-02 + G3 V3-WMS-02 — potong & tag anak hanya diperiksa untuk gudang pengiriman ini
        await _potong_beres(order_id, warehouse_id, rolls)
    if not rolls:
        raise HTTPException(status_code=400, detail=BELUM_DIAMBIL)
    snap = await _snapshot(rolls)
    sess = {
        "id": new_id("rvs"), "kind": "loading_check", "order_id": order_id,
        "so_number": so.get("number", ""), "print_job_id": None,
        "owner_entity_id": so.get("entity_id"), "warehouse_id": warehouse_id or None, "rencana_id": rid,
        "perjalanan_id": pj, "truk": (m["ini"] or {}).get("armada") or (m["ini"] or {}).get("number") or "", "terbuka": terbuka,
        "expected": snap["expected"], "scanned_epcs": [], "missing": [], "extra": [],
        "untagged_count": len(snap["untagged"]), "untagged": snap["untagged"], "untagged_resolved": [], "scan_sources": [],
        # Peringatan dini: roll expected yang BELUM committed akan lolos check tapi
        # tertahan saat dispatch (ship_order_rolls hanya kirim roll committed).
        "not_committed_count": sum(1 for r in rolls
                                   if r.get("status") == "reserved"),
        "status": "open", "created_at": now_iso(), "created_by": actor_name,
        "completed_at": None,
    }
    await db.rfid_verify_sessions.insert_one(dict(sess))
    return await sesi_kini(sess["id"])


async def sesi_kini(session_id: str) -> Dict[str, Any]:
    """Sesi cek beserta hitungannya sekarang (`matched_count`, `expected_count`), sama untuk komputer dan HP."""
    from services.rfid_print_service import _verify_progress
    return safe_doc(await _verify_progress(session_id))


def hitung(sess: Dict[str, Any]) -> Dict[str, int]:
    """Roll yang sudah dicek dari semua yang harus dicek, termasuk roll tanpa tag yang dikecualikan."""
    epc = {e["epc"] for e in sess.get("expected") or []}
    return {"dicek": len(epc & set(sess.get("scanned_epcs") or [])) + len(set(sess.get("untagged_resolved") or []) & {u["roll_id"] for u in sess.get("untagged") or []}),
            "dari": len(epc) + len(sess.get("untagged") or [])}


def _calon_truk(m: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Roll yang mungkin naik truk ini: sudah diambil, belum di daftar truk lain, dan memang barang yang dibawa truk ini."""
    return [r for r in m["calon"] if not m["jatah"] or r["product_id"] in m["jatah"]]


async def segarkan_sesi(order_id: str, warehouse_id: str, rencana_id: str, perjalanan_id: str) -> None:
    """Daftar roll truknya berubah selagi ceknya berjalan: yang diharapkan ikut berubah, bacaan yang sudah masuk tetap."""
    so = await _pesanan(order_id)
    rid = _kiriman(so, rencana_id)
    sess = await db.rfid_verify_sessions.find_one({**_open_q(order_id, warehouse_id, rid), "perjalanan_id": perjalanan_id}, {"_id": 0, "id": 1})
    if not sess:
        return
    m = await _muatan(so, order_id, warehouse_id, rid, perjalanan_id)
    snap = await _snapshot(m["rolls"])
    await db.rfid_verify_sessions.update_one({"id": sess["id"], "status": "open"}, {"$set": {
        "expected": snap["expected"], "untagged": snap["untagged"], "untagged_count": len(snap["untagged"]), "terbuka": False, "expected_refreshed_at": now_iso()}})


async def complete(session_id: str, scope_ids: List[str]) -> Dict[str, Any]:
    from services.rfid_print_service import _verify_progress
    prog = await _verify_progress(session_id)
    if prog.get("kind") != "loading_check":
        raise HTTPException(status_code=400, detail="Bukan sesi loading check")
    if prog.get("owner_entity_id") and prog["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    if prog["status"] != "open":
        raise HTTPException(status_code=400, detail="Sesi sudah selesai")
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(prog["order_id"], "menyelesaikan cek muat", tunggu=TUNGGU):   # daftar truknya ikut ditulis di sini
        if await _batal_kosong(session_id):
            return await _verify_progress(session_id)
        return await _selesai(session_id, prog)


KOSONG = "Selesai tanpa satu roll pun terbaca, jadi dianggap batal."


async def _batal_kosong(session_id: str) -> bool:
    """PP-03 (PG-398, PG-986) — "Selesai" tanpa satu bacaan pun = ceknya tidak jadi. Hasil cek sebelumnya tidak ditimpa menjadi "belum
    terbaca", dan alat pindai yang tidak punya tombol batal bisa melepas truknya lagi."""
    kosong = [{"$or": [{k: {"$exists": False}}, {k: []}]} for k in ("scanned_epcs", "untagged_resolved", "excluded_reads", "rejected_exclusions")]
    res = await db.rfid_verify_sessions.update_one(
        {"id": session_id, "status": "open", "saga_lock": {"$exists": False}, "rejected_exclusions_overflow": {"$ne": True}, "$and": kosong},
        {"$set": {"status": "cancelled", "result": "batal", "cancel_reason": KOSONG, "completed_at": now_iso()}})
    return bool(res.modified_count)


async def _selesai(session_id: str, prog: Dict[str, Any]) -> Dict[str, Any]:
    from services import daftar_muat as dm
    from services.rfid_print_service import _verify_progress
    # INV-ATOMIC-01 — klaim sesi (status open) SESUDAH validasi, sebelum SO ditulis; finish_set.
    from services import atomic_claim as _saga
    from services.rfid_print_service import evidence_result
    await _saga.claim("rfid_verify_sessions", session_id, "loading_check_complete",
                      precondition={"status": "open"})
    # FIX-3b (FLW-OUT-6) — "yang diharapkan" dihitung ULANG saat selesai: tag yang ditulis selama sesi (C72 "tulis
    # EPC" di depan truk) tidak lagi dihitung "lebih"/"tanpa tag". Dulu dipotret sekali saat mulai.
    rid, pj, wh = prog.get("rencana_id") or "", prog.get("perjalanan_id") or "", prog.get("warehouse_id")
    try:
        m = await _muatan(await _pesanan(prog["order_id"]), prog["order_id"], wh, rid, pj)
    except HTTPException:      # truknya berangkat, batal, atau kirimannya dikeluarkan: ceknya tidak berlaku lagi
        await _saga.release("rfid_verify_sessions", session_id)
        raise
    terbuka = bool(prog.get("terbuka")) and (m["sumber"] == dm.BELUM or not m["pj"])
    rolls = _calon_truk(m) if terbuka else m["rolls"]
    snap = await _snapshot(rolls)
    await db.rfid_verify_sessions.update_one({"id": session_id}, {"$set": {
        "expected": snap["expected"], "untagged": snap["untagged"], "untagged_count": len(snap["untagged"]),
        "expected_refreshed_at": now_iso()}})
    prog = await _verify_progress(session_id)  # RF-10 — snapshot sesudah klaim; scan terlambat ditolak
    beres = set(prog.get("untagged_resolved") or [])
    unresolved = [u for u in prog.get("untagged", []) if u["roll_id"] not in beres]
    # FIX-3b (K-B3b-02) — EPC yang hanya DITEMPEL/diketik (sumber manual) bukan bukti fisik: dihitung belum terbaca.
    raw = await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "manual_epcs": 1, "proof_epcs": 1,
                                                                       "simulated_epcs": 1, "label_epcs": 1, "label_reads": 1, "excluded_reads": 1, "nearby_reads": 1,
                                                                       "rejected_exclusions": 1, "rejected_exclusions_overflow": 1})
    # COBA-1 — roll yang nomornya diketik atau labelnya dipindai satu per satu (`cek_roll`) dihitung sama dengan yang dibaca alat.
    manual_only = set((raw or {}).get("manual_epcs") or []) - {e for k in ("proof_epcs", "simulated_epcs", "label_epcs") for e in (raw or {}).get(k) or []}
    exp_epcs = {e["epc"] for e in prog.get("expected") or []}
    missing_proof = sorted(set(prog["missing"]) | (exp_epcs & manual_only))
    tidak_dimuat: List[str] = []
    if terbuka:      # roll yang tidak terbaca = untuk truk lain; yang terbaca = daftar truk ini
        terbaca = {e["roll_id"] for e in prog.get("expected") or [] if e["epc"] not in set(prog["missing"])} | beres
        rolls, tidak_dimuat = [r for r in rolls if r["id"] in terbaca], [r.get("roll_no") or r["id"] for r in rolls if r["id"] not in terbaca]
        missing_proof, unresolved = sorted(exp_epcs & manual_only), []
    extra = [e for e in prog["extra"] if e not in manual_only]
    # DS-FR4 (K-RFID-12, gagal-tertutup) — pengecualian yang ditolak ERP & tidak diganti yang sah = roll asing.
    rejected, overflow = _rejected_open(raw, exp_epcs), bool((raw or {}).get("rejected_exclusions_overflow"))
    extra += [r["epc"] for r in rejected if r["epc"] not in extra]
    lebih = _lebih_jatah(m, rolls) if m["ini"] and not m.get("terbit") else ""
    # RF-07 — sesi berisi scan simulasi → 'simulated' (bukan bukti fisik; dispatch tetap terblokir)
    cocok = bool(rolls) and not missing_proof and not extra and not unresolved and not overflow and not lebih
    clean = evidence_result(prog, cocok)
    if clean == "with_issues" and manual_only and not (missing_proof if terbuka else prog["missing"]) and not unresolved and not lebih \
            and not (set(prog["extra"]) - manual_only) and not rejected and not overflow:
        clean = "manual_unverified"
    prog["missing"], prog["extra"] = missing_proof, extra
    manifest = _manifest(rolls)  # RF-06 — hasil terikat roll+panjang saat check
    kiriman = _kiriman_di(rolls, rid)
    now = now_iso()
    if terbuka and cocok:
        await dm.tetapkan(prog["order_id"], m["r"]["id"], pj, wh, [r["id"] for r in rolls], prog.get("created_by") or "", "alat")
    await _save_result(prog["order_id"], wh, {
        "session_id": session_id, "result": clean, "warehouse_id": wh, "rencana_ids": kiriman, "perjalanan_id": pj,
        "matched": prog["matched_count"], "expected": len(rolls) if terbuka else prog["expected_count"],
        "missing": prog["missing"], "extra": prog["extra"], "untagged_unresolved": unresolved,
        **({"lebih_jatah": lebih} if lebih else {}), **({"tidak_dimuat": tidak_dimuat} if tidak_dimuat else {}),
        "scan_sources": prog.get("scan_sources") or [], "manifest": manifest, "checked_at": now, "cara": _cara(raw, exp_epcs),
        **_radio_result(raw, rejected, overflow)}, kiriman, terbit=bool(m.get("terbit")))
    await db.rfid_verify_sessions.update_one({"id": session_id}, _saga.finish_set({
        "status": "completed", "result": clean, "missing": prog["missing"],
        "extra": prog["extra"], **({"lebih_jatah": lebih} if lebih else {}), **({"tidak_dimuat": tidak_dimuat} if tidak_dimuat else {}), "completed_at": now}))
    return await _verify_progress(session_id)


def _cara(raw: Optional[Dict[str, Any]], isi: Set[str]) -> Dict[str, int]:
    """`{"alat": 3, "qr": 1, "ketik": 1}` — dengan cara apa roll muatan ini dicek. Yang juga dibaca alat dihitung alat."""
    alat = set((raw or {}).get("proof_epcs") or []) & isi
    out = {"alat": len(alat)} if alat else {}
    for x in (raw or {}).get("label_reads") or []:
        if x["epc"] in isi - alat:
            out[x["cara"]] = out.get(x["cara"], 0) + 1
    return out


def _lebih_jatah(m: Dict[str, Any], rolls: List[Dict[str, Any]]) -> str:
    """Kalimat bila roll yang terbaca jauh melebihi jatah truknya: biasanya roll truk sebelah ikut terbaca."""
    from services import daftar_muat as dm
    try:
        dm.periksa_jatah(m, rolls)
    except HTTPException as exc:
        return exc.detail["message"]
    return ""


EXCLUDED_KEYS = ("epc", "roll_no", "reason", "note", "by", "at", "device_name")
REJECTED_KEYS = EXCLUDED_KEYS + ("error",)


def _rejected_open(raw: Optional[Dict[str, Any]], own: Set[str]) -> List[Dict[str, Any]]:
    """DS-FR4 — pengecualian ditolak ERP yang masih terbuka (`handheld_range` menghapus yang sudah diganti pengecualian
    sah): satu per EPC (catatan terakhir); EPC milik dokumen bukan roll asing."""
    out: Dict[str, Dict[str, Any]] = {}
    for x in (raw or {}).get("rejected_exclusions") or []:
        if x.get("epc") and x["epc"] not in own:
            out[x["epc"]] = {k: x.get(k) or "" for k in REJECTED_KEYS}
    return list(out.values())


def _radio_result(raw: Optional[Dict[str, Any]], rejected: List[Dict[str, Any]], overflow: bool) -> Dict[str, Any]:
    """DS-FR3 (ulasan akhir I2) — hasil tersimpan (penentu boleh kirim) menyebut pengecualian operator C5: jumlah
    dikeluarkan / roll di sekitar + daftar ringkas (roll, alasan, catatan, siapa, kapan, alat). "Bersih" yang dicapai
    dengan mengeluarkan bacaan merah terbaca beda dari bersih murni di SO, pengiriman, dan jejak roll.
    DS-FR4 — juga pengecualian yang ditolak ERP (dihitung roll asing → TIDAK BERSIH): jumlah + daftar (+ galat)."""
    ex, nb = (raw or {}).get("excluded_reads") or [], (raw or {}).get("nearby_reads") or []
    return {"excluded_count": len(ex), "nearby_count": len(nb),
            "excluded": [{k: x.get(k) or "" for k in EXCLUDED_KEYS} for x in ex],
            "rejected_exclusion_count": len(rejected), "rejected_exclusions": rejected,
            **({"rejected_exclusions_overflow": True} if overflow else {})}


async def cek_roll(session_id: str, code: str, scope_ids: List[str], cara: str, actor: str) -> Dict[str, Any]:
    """Satu roll dicek dari nomornya, QR labelnya, atau kode tagnya. Dihitung sama dengan bacaan alat RFID, beserta caranya (`label_reads`).
    Roll yang bukan isi muatan ini ditolak dengan sebabnya dan tidak dicatat."""
    from services import daftar_muat as dm
    from services import rencana_kirim as rk
    if cara not in ("ketik", "qr"):
        raise HTTPException(status_code=422, detail="Cara cek tidak dikenal.")
    code = " ".join((code or "").split())
    sess = await db.rfid_verify_sessions.find_one({"id": session_id, "kind": "loading_check"}, {"_id": 0})
    if not sess:
        raise HTTPException(status_code=404, detail="Cek muat ini tidak ditemukan. Muat ulang layarnya.")
    if sess.get("owner_entity_id") and sess["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    selesai = rk.galat("CEK_SELESAI", "Cek muat ini sudah selesai atau dibatalkan. Mulai cek yang baru.", 409)
    if sess["status"] != "open":
        raise selesai
    rid = (await dm._kenali([code])).get(code) if code else None
    if rid and any(u["roll_id"] == rid for u in sess.get("untagged") or []):      # labelnya mungkin baru dicetak dan dipasang
        sess = await _segarkan_tag(sess)
    hit = next((e for e in sess.get("expected") or [] if e["roll_id"] == rid), None)
    if not hit:
        tanpa = next((u for u in sess.get("untagged") or [] if u["roll_id"] == rid), None)
        if tanpa:
            raise rk.galat("BELUM_BERTAG", f"{tanpa['roll_no']} belum bertag. Cetak dan pasang labelnya, atau minta izin kirim.", 409, roll_ids=[rid])
        raise rk.galat("BUKAN_ISI", await _bukan_isi(sess, code, rid), 409)
    now = now_iso()
    res = await db.rfid_verify_sessions.update_one(
        {"id": session_id, "status": "open", "saga_lock": {"$exists": False}, "scanned_epcs": {"$ne": hit["epc"]}},
        {"$addToSet": {"scanned_epcs": hit["epc"], "label_epcs": hit["epc"], "scan_sources": "label"}, "$set": {"updated_at": now},
         "$push": {"label_reads": {"epc": hit["epc"], "roll_no": hit["roll_no"], "cara": cara, "by": actor, "at": now},
                   "scan_log": {"$each": [{"at": now, "source": cara, "by": actor, "device_id": None, "device_name": None, "count": 1, "epcs": [hit["epc"]]}], "$slice": -200}}})
    kini = await sesi_kini(session_id)
    if not res.modified_count and hit["epc"] not in (kini.get("scanned_epcs") or []):
        raise selesai
    return {"roll_id": rid, "roll_no": hit["roll_no"], "sudah": not res.modified_count, **hitung(kini), "session": kini}


async def _segarkan_tag(sess: Dict[str, Any]) -> Dict[str, Any]:
    ids = [x["roll_id"] for k in ("expected", "untagged") for x in sess.get(k) or []]
    snap = await _snapshot(await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1}).sort("roll_no", 1).to_list(None))
    isi = {"expected": snap["expected"], "untagged": snap["untagged"], "untagged_count": len(snap["untagged"])}
    await db.rfid_verify_sessions.update_one({"id": sess["id"], "status": "open", "saga_lock": {"$exists": False}}, {"$set": isi})
    return {**sess, **isi}


async def _bukan_isi(sess: Dict[str, Any], code: str, roll_id: Optional[str]) -> str:
    from services import daftar_muat as dm
    if not roll_id:
        return f"{code or 'Kode ini'} tidak dikenal. Periksa nomornya, atau pindai labelnya sekali lagi."
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "roll_no": 1, "reserved_ref": 1}) or {}
    no, lain = roll.get("roll_no") or code, (await dm.pemegang([roll_id])).get(roll_id)
    if lain and lain["perjalanan_id"] != (sess.get("perjalanan_id") or ""):
        return f"{no} isi pengiriman {lain['number']}, bukan surat jalan ini. Turunkan dari truk."
    if (roll.get("reserved_ref") or {}).get("id") == sess.get("order_id"):
        return f"{no} dipesan pesanan ini, tetapi tidak ada di surat jalan ini. Turunkan dari truk."
    return f"{no} tidak ada di surat jalan ini. Turunkan dari truk."


async def scan_label(session_id: str, code: str, scope_ids: List[str], reason: str = "",
                     actor: str = "") -> Dict[str, Any]:
    """RF-05 + W2-REQ-08 — roll tanpa tag hanya lolos lewat PENGECUALIAN berizin
    (`wms.untagged_override`, dicek router) dengan alasan; label = no. roll."""
    from input_rules import reason_problem   # FIX-3b — K-14 dihitung HURUF
    reason = (reason or "").strip()
    if reason_problem(reason):
        raise HTTPException(status_code=422, detail=(
            "Roll tanpa tag wajib RFID — pengecualian lewat label butuh alasan (min. 5 huruf)."))
    sess = await db.rfid_verify_sessions.find_one({"id": session_id, "kind": "loading_check"}, {"_id": 0})
    if not sess:
        raise HTTPException(status_code=404, detail="Sesi loading check tidak ditemukan")
    if sess.get("owner_entity_id") and sess["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    norm = (code or "").strip().upper()
    hit = next((u for u in sess.get("untagged", []) if (u.get("roll_no") or "").strip().upper() == norm), None)
    if not hit:
        raise HTTPException(status_code=400, detail=f"Label '{code}' bukan roll tanpa-tag pada sesi ini.")
    res = await db.rfid_verify_sessions.update_one({"id": session_id, "status": "open", "saga_lock": {"$exists": False}},
                                                   {"$addToSet": {"untagged_resolved": hit["roll_id"]},
                                                    "$push": {"untagged_exceptions": {
                                                        "roll_id": hit["roll_id"], "roll_no": hit.get("roll_no", ""),
                                                        "reason": reason, "by": actor, "at": now_iso()}}})
    if res.matched_count != 1:
        raise HTTPException(status_code=400, detail="Sesi sudah selesai")
    return await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0})


def _manifest(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(({"roll_id": r["id"], "length": round(float(r.get("length_remaining") or 0), 2)} for r in rolls), key=lambda x: x["roll_id"])


def _kiriman_di(rolls: List[Dict[str, Any]], rencana_id: str = "") -> List[str]:
    """Kiriman yang rollnya ikut dinilai ([] bila pesanannya tidak dipecah)."""
    return sorted(({r["rencana_id"] for r in rolls} | {rencana_id}) - {""})


async def warehouse_policy(warehouse_id: Optional[str]) -> str:
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "loading_check_policy": 1}) if warehouse_id else None
    return (wh or {}).get("loading_check_policy") or "optional"


async def wajib_cek(warehouse_id: Optional[str]) -> bool:
    """PP-03 (PG-987) — barang yang keluar dari gudang ini wajib dicek muat: pesanan, bahan makloon, dan pindah gudang. Gerbang RFID yang
    sehat menggantikannya, sama untuk ketiganya."""
    return await warehouse_policy(warehouse_id) == "required" and not await _gate_validates_out(warehouse_id)


async def override(order_id: str, reason: str, actor: str, warehouse_id: Optional[str] = None, rencana_id: str = "",
                   roll_ids: Optional[Iterable[str]] = None, perjalanan_id: str = "") -> Dict[str, Any]:
    """RF-04 — pengecualian berizin (wms.approve): dispatch tanpa sweep RFID, tetap terikat manifest. `roll_ids` = roll yang tampil di
    layar penyetujunya; roll yang diambil sesudah layarnya dimuat tidak ikut diizinkan. Barang yang dibagi ke beberapa truk: roll yang
    disetujui itulah daftar truknya."""
    from input_rules import require_reason   # FIX-3b — K-14 dihitung HURUF
    from services import daftar_muat as dm
    from services.pesanan_tuntas import kunci_pesanan
    reason = require_reason(reason, label="Alasan berangkat tanpa cek muat")
    async with kunci_pesanan(order_id, "menyetujui muatan", tunggu=TUNGGU):
        so = await _pesanan(order_id)
        m = await _muatan(so, order_id, warehouse_id, rencana_id, perjalanan_id, wajib=True)
        rid, pj = m["rid"], m["pj"]
        if await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id, rid, pj), {"_id": 0, "id": 1}):
            raise HTTPException(status_code=400, detail="Masih ada cek muat yang terbuka. Selesaikan atau batalkan dulu.")
        dilihat = None if roll_ids is None else set(roll_ids)
        rolls = [r for r in (m["calon"] if m["sumber"] == dm.BELUM and dilihat else m["rolls"]) if dilihat is None or r["id"] in dilihat]
        if not rolls:
            raise HTTPException(status_code=400, detail=dm.SEBUT_BELUM if m["calon"] and m["sumber"] != dm.SEMUA else BELUM_DIAMBIL)
        if m["ini"] and not m.get("terbit"):
            dm.periksa_jatah(m, rolls)
            await dm.pastikan_belum_terbit(order_id, m["r"]["id"], pj, warehouse_id or "")
            if m["sumber"] == dm.BELUM:
                await dm.tetapkan(order_id, m["r"]["id"], pj, warehouse_id or "", [r["id"] for r in rolls], actor, "izin")
        return await _izinkan(order_id, warehouse_id, rid, pj, rolls, reason, actor, so, (m["r"] or {}).get("id") or "", terbit=bool(m.get("terbit")))


async def _izinkan(order_id: str, warehouse_id: Optional[str], rid: str, pj: str, rolls: List[Dict[str, Any]], reason: str, actor: str, so: Optional[Dict[str, Any]] = None, kiriman_id: str = "", *, terbit: bool = False) -> Dict[str, Any]:
    kiriman = _kiriman_di(rolls, rid)
    lc = {"session_id": None, "result": "override", "reason": reason, "by": actor,
          "warehouse_id": warehouse_id or None, "rencana_ids": kiriman, "perjalanan_id": pj,
          "manifest": _manifest(rolls), "checked_at": now_iso()}
    await _save_result(order_id, warehouse_id, lc, kiriman, terbit=terbit)
    if so:
        from services import izin_muat
        await izin_muat.diberikan(so, warehouse_id, kiriman_id, [r["id"] for r in rolls], reason, actor)
    return lc


async def simulation_on(order_id: str) -> bool:
    """UAT v3 — `wms.rfid_simulation` (per PT pesanan): tag & scan simulasi sah tanpa perangkat RFID."""
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "entity_id": 1})
    from services.config_resolver import value_of
    try:
        return bool(await value_of("wms.rfid_simulation", {"entity_id": (so or {}).get("entity_id") or ""}))
    except Exception:   # noqa: BLE001 — registry belum termuat: anggap mati (aman)
        return False


async def simulate_tags(order_id: str, warehouse_id: Optional[str], scope_ids: List[str], actor: str) -> Dict[str, Any]:
    """UAT v3 — buat tag RFID aktif (EPC dari sistem, `simulated=True`) untuk roll SO di gudang ini yang belum bertag."""
    if not await simulation_on(order_id):
        raise HTTPException(status_code=409, detail=(
            "Mode simulasi RFID tidak aktif untuk badan usaha pesanan ini — nyalakan di Pusat Pengaturan "
            "(Stok & Satuan → Mode simulasi RFID) atau cetak tag nyata."))
    from services import rfid_service
    q: Dict[str, Any] = {"reserved_ref.type": "sales_order", "reserved_ref.id": order_id,
                         "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    rolls = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1}).to_list(2000)
    live = {t["id"] for t in await db.rfid_tags.find(
        {"id": {"$in": [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]},
         "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0, "id": 1}).to_list(2000)}
    made = []
    for r in rolls:
        if r.get("rfid_tag_id") in live:
            continue
        if r.get("rfid_tag_id"):   # tag lama sudah pensiun → lepas dulu supaya bisa di-encode ulang
            await db.inventory_rolls.update_one({"id": r["id"], "rfid_tag_id": r["rfid_tag_id"]},
                                                {"$set": {"rfid_tag_id": None, "updated_at": now_iso()}})
        tag = await rfid_service.encode_tag(r["id"], scope_ids, actor_name=actor)
        await db.rfid_tags.update_one({"id": tag["id"]}, {"$set": {"simulated": True}})
        made.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "epc": tag["epc"]})
    return {"order_id": order_id, "warehouse_id": warehouse_id, "created": made, "count": len(made)}


async def tanpa_label(rolls: List[Dict[str, Any]]) -> List[str]:
    """W2-REQ-08 — nomor roll yang belum punya tag RFID aktif."""
    tag_ids = [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]
    active = {t["id"] async for t in db.rfid_tags.find({"id": {"$in": tag_ids}, "status": "active"}, {"_id": 0, "id": 1})}
    return [r.get("roll_no", "") for r in rolls if r.get("rfid_tag_id") not in active]


async def dispatch_guard(order_id: Optional[str], warehouse_id: Optional[str] = None, rencana_id: str = "", task_id: str = "",
                         perjalanan_id: str = "", roll_ids: Optional[Iterable[str]] = None, *, terbit_dulu: bool = False) -> None:
    """Semua syarat berangkat, untuk satu truk (`perjalanan_id`), satu kiriman (`rencana_id`), satu tugas (`task_id`), atau seluruh yang
    siap di gudang ini. `roll_ids` = roll yang benar-benar berangkat. `perjalanan_service` menjalankannya di dalam kunci pesanan.
    `terbit_dulu` = suratnya terbit sebelum barangnya naik truk (gudang bergerbang): cek muat yang wajib ditagih saat Berangkat (`pastikan_naik`)."""
    if not order_id:
        return
    # C5 — syarat bayar (F-10 CBD/DP, CR-T3 menunggak) lewat satu pintu, SEBELUM pemeriksaan muat/RFID (logika gerbang RFID tidak
    # diubah).
    from services import syarat_kirim
    await syarat_kirim.pastikan_kirim(order_id)
    # BTP-3 (A2-4) — pesanan yang sedang diajukan batal/tutup sisa tidak boleh berangkat sebelum diputus.
    from services import so_cancel_service
    await so_cancel_service.assert_not_pending(order_id)
    from services.cutting_service import pending_handoffs   # L06 LN-061 — potong → Admin Cutting → kirim
    waiting = await pending_handoffs(order_id, rencana_id, task_id, roll_ids)
    if waiting:
        raise HTTPException(status_code=400, detail=(
            f"{len(waiting)} hasil potong sample belum diterima Admin Cutting ({', '.join(w for w in waiting if w) or '-'}) — "
            "serahkan ke Admin Cutting dulu sebelum kirim."))
    await pastikan_muat(order_id, warehouse_id, rencana_id, task_id, perjalanan_id, roll_ids, terbit_dulu=terbit_dulu)


async def pastikan_naik(order_id: str, warehouse_id: Optional[str], rencana_id: str, perjalanan_id: str) -> None:
    """Truk berangkat sesudah suratnya terbit di dalam gudang: cek muatnya tidak sedang berjalan, tidak "belum cocok", dan ada bila wajib."""
    so = await _pesanan(order_id)
    m = await _muatan(so, order_id, warehouse_id, rencana_id, perjalanan_id)
    if m.get("terbit"):
        await _nilai_muat(so, order_id, warehouse_id, m["rid"], m["rolls"], m, tag=False)


async def pastikan_muat(order_id: str, warehouse_id: Optional[str] = None, rencana_id: str = "", task_id: str = "", perjalanan_id: str = "",
                        roll_ids: Optional[Iterable[str]] = None, *, terbit_dulu: bool = False) -> None:
    """Blokir bila ada roll ditahan, cek muat masih terbuka / tidak cocok / tidak mencakup rollnya (RF-06), atau wajib tapi tidak ada
    (RF-04). Hanya roll yang memang berangkat sekarang yang dinilai; tiap truk memakai hasilnya sendiri."""
    from services import qc_pesanan, roll_ditolak_pesanan   # G3-C — roll yang sudah disiapkan lalu ditolak MD Quality/QC
    so = await _pesanan(order_id)
    m = await _muatan(so, order_id, warehouse_id, rencana_id, perjalanan_id) if perjalanan_id or roll_ids is not None else None
    if m:
        dipilih = None if roll_ids is None else set(roll_ids)
        rolls = [r for r in (m["rolls"] if dipilih is None else m["calon"]) if dipilih is None or r["id"] in dipilih]
    else:
        rolls = await roll_siap(order_id, warehouse_id, rencana_id, task_id, so)
    await roll_ditolak_pesanan.periksa_kirim(order_id, warehouse_id, [r["id"] for r in rolls if r["pasti"]])
    await qc_pesanan.pastikan(order_id, rolls, warehouse_id)   # GQ-1 — QC yang diminta sales, dinilai per roll yang berangkat
    await _potong_beres(order_id, warehouse_id, rolls)   # PP-03 (PG-981) — "Siap" di layar kesiapan tidak lagi melewatkannya
    per: Dict[str, List[Dict[str, Any]]] = {}
    for r in rolls:
        per.setdefault(r["rencana_id"], []).append(r)
    for rid in sorted(per) or [_kiriman(so, rencana_id)]:
        mm = m if m and (len(per) < 2 or not m["pj"]) else {"pj": "", "rid": rid, "truk": [], "ini": None}
        await _nilai_muat(so, order_id, warehouse_id, rid, per.get(rid, []), mm, wajib=not terbit_dulu)


def sebut_tanpa_tag(nomor: List[str]) -> str:
    """Kalimat yang sama di Siap dimuat, rincian pengiriman, dan penolakan Berangkat."""
    return (f"{len(nomor)} roll belum bertag RFID aktif: {', '.join(nomor[:5])}{f', dan {len(nomor) - 5} lagi' if len(nomor) > 5 else ''}. "
            "Cetak dan pasang tagnya, atau minta izin kirim.")


def sebut_berjalan(sess: Dict[str, Any]) -> str:
    n = hitung(sess)
    return f"Cek roll masih berjalan, {n['dicek']} dari {n['dari']} roll sudah dicek. Lanjutkan atau batalkan ceknya dulu."


async def _nilai_muat(so: Dict[str, Any], order_id: str, warehouse_id: Optional[str], rid: str, rolls: List[Dict[str, Any]], m: Dict[str, Any], *, wajib: bool = True, tag: bool = True) -> None:
    from services.rencana_kirim import galat
    berjalan = await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id, rid, m["pj"]), {"_id": 0, "scan_log": 0})
    if berjalan:
        raise galat("CEK_BERJALAN", sebut_berjalan(berjalan))
    lc = berlaku_untuk(hasil_truk(so, warehouse_id, rid, m), rolls)
    if not lc:
        # PREP-D2 (K-GDG-02/03) — gedung bermode GATE dengan gate OUT tertaut: gate = alat utama yang memvalidasi
        # barang keluar per trip SESUDAH SJ terbit (sesi dokumen K-RFID-10); cek muat handheld menjadi CADANGAN
        # (opsional — bila dijalankan, hasilnya tetap mengikat di bawah). Syarat roll bertag tetap berlaku.
        gate_out = await _gate_validates_out(warehouse_id)
        if wajib and await warehouse_policy(warehouse_id) == "required" and not gate_out:
            raise galat("CEK_WAJIB", "Gudang ini mewajibkan cek muat sebelum kirim. Cek roll yang naik truk, atau minta izin kirim beserta alasannya.")
        # W2-REQ-08 — semua roll wajib bertag aktif; tanpa check, roll tanpa tag tidak boleh berangkat.
        untagged = await tanpa_label(rolls) if tag else []
        if untagged:
            raise galat("BELUM_BERTAG", sebut_tanpa_tag(untagged), roll_ids=[r["id"] for r in rolls if r.get("roll_no", "") in untagged])
        return
    sim_complete = not (lc.get("missing") or lc.get("extra") or lc.get("untagged_unresolved") or lc.get("lebih_jatah"))
    if lc.get("result") == "simulated" and not (sim_complete and await simulation_on(order_id)):
        raise galat("CEK_BELUM_COCOK", "Cek muat terakhir hanya percobaan, jadi belum membuktikan barangnya. Ulangi ceknya, atau minta izin kirim.")
    if lc.get("result") == "manual_unverified":
        raise galat("CEK_BELUM_COCOK", "Kode tag di cek muat terakhir hanya ditempel, jadi belum membuktikan barangnya. Cek rollnya satu per satu, atau minta izin kirim.")
    if lc.get("result") not in ("clean", "override", "simulated"):
        if lc.get("lebih_jatah"):
            raise galat("CEK_BELUM_COCOK", f"Cek muat belum cocok. {lc['lebih_jatah']}")
        raise galat("CEK_BELUM_COCOK",
                    f"Cek muat belum cocok: {len(lc.get('missing') or [])} roll belum terbaca, {len(lc.get('extra') or [])} roll bukan milik pesanan ini, "
                    f"{len(lc.get('untagged_unresolved') or [])} roll tanpa tag. Perbaiki muatannya, lalu cek lagi.")
    # RF-06 — roll siap kirim sekarang harus subset manifest saat check (roll & panjang sama).
    changed = roll_susulan(lc, rolls)
    if lc.get("manifest") is None or changed:
        raise galat("CEK_BELUM_COCOK", f"{len(changed)} roll diambil atau berubah sesudah cek muat dan izinnya ({', '.join(changed[:5])}). "
                                       "Cek muat lagi, atau minta izin baru untuk roll itu." if changed else
                    "Hasil cek muat ini sudah lama dan tidak menyebut rollnya. Cek muat lagi sebelum kirim.")


def berlaku_untuk(lc: Optional[Dict[str, Any]], rolls: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Hasil yang meloloskan muatan sebelumnya tidak bicara apa pun tentang muatan yang seluruh rollnya lain: dianggap belum ada
    hasil, jadi syarat biasa yang berlaku. Hasil yang tidak cocok tetap menahan sampai dicek ulang."""
    if not lc or lc.get("result") not in LOLOS or lc.get("manifest") is None or not rolls:
        return lc
    return lc if {m["roll_id"] for m in lc["manifest"]} & {r["id"] for r in rolls} else None


def roll_susulan(lc: Optional[Dict[str, Any]], rolls: List[Dict[str, Any]]) -> List[str]:
    """Nomor roll yang belum tercakup hasil ini: tidak ada di manifest-nya, panjangnya berubah, atau baru diambil sesudahnya (hasil
    lama memuat juga roll yang waktu itu masih di rak)."""
    if not lc:
        return []
    dicek = {m["roll_id"]: m["length"] for m in lc.get("manifest") or []}
    kapan = _waktu(lc.get("checked_at"))
    return [r.get("roll_no") or r["id"] for r in rolls if dicek.get(r["id"]) != round(float(r.get("length_remaining") or 0), 2)
            or (kapan and (_waktu(r["diambil"]) or kapan) > kapan)]


def _waktu(v: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(v or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


async def gate_out_state(warehouse_id: Optional[str]) -> Dict[str, Any]:
    """FIX-3b (RFID-12) — gedung gate membebaskan wajib cek muat HANYA bila minimal satu reader OUT yang tertaut
    `enabled` dan SEHAT (tidak berhenti membaca, laporan/telemetry tidak basi — aturan `rfid_v2_health`). Reader
    nonaktif/offline → kembali wajib cek muat handheld (K §10 opsi a: gate padam → SOP handheld). Dulu cukup
    konfigurasi profil + pasangan, walau reader mati."""
    from services import gate_txn_service as _gt
    try:
        pol = await _gt.gate_policy(warehouse_id) if warehouse_id else None
    except Exception:   # noqa: BLE001 — profil gedung tak terbaca: perilaku lama (handheld)
        pol = None
    ids = list((pol or {}).get("device_ids_out") or [])
    if not (pol and pol.get("effective_mode") == "gate" and ids):
        return {"configured": False, "healthy": False, "reason": ""}
    from services import rfid_v2_health as _hl
    problems = []
    async for d in db.rfid_devices.find({"id": {"$in": ids}}, {"_id": 0, "api_key": 0, "api_key_hash": 0}):
        if d.get("enabled") is False:
            problems.append(f"{d.get('code') or d['id']}: nonaktif")
            continue
        try:
            bad = [r for r in await _hl.evaluate(d) if r["active"] and r["rule"] in ("READER_STOPPED", "TELEMETRY_STALE")]
        except Exception as exc:   # noqa: BLE001 — kesehatan tak terbaca = tidak dianggap sehat
            bad = [{"message": f"kesehatan tidak terbaca ({exc})"}]
        if not bad:
            return {"configured": True, "healthy": True, "reason": ""}
        problems.append(f"{d.get('code') or d['id']}: {bad[0].get('message')}")
    return {"configured": True, "healthy": False,
            "reason": "Reader gate OUT tidak sehat (" + "; ".join(problems or ["perangkat tidak ditemukan"]) + ")."}


async def _gate_validates_out(warehouse_id: Optional[str]) -> bool:
    return (await gate_out_state(warehouse_id))["healthy"]


async def status_for_order(order_id: str, warehouse_id: Optional[str] = None, rencana_id: str = "", perjalanan_id: str = "", *, pts: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    from services import daftar_muat as dm
    from services import qc_pesanan
    from services.cutting_service import pending_handoffs
    so = await _pesanan(order_id)
    m = await _muatan(so, order_id, warehouse_id, rencana_id, perjalanan_id)
    rid, rolls, terbuka = m["rid"], m["rolls"], [t for t in m["truk"] if not t["terbit"]]
    open_sess = await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id, rid, m["pj"]), {"_id": 0, "id": 1}, sort=[("created_at", -1)])
    open_sess = await sesi_kini(open_sess["id"]) if open_sess else None      # beserta hitungannya, jadi komputer ikut naik selagi HP memindai
    last = berlaku_untuk(hasil_truk(so, warehouse_id, rid, m), rolls)
    terbit = [s["shipment_no"] for s in await dm.terbit(order_id, m["r"]["id"], [m["pj"]]) if s.get("daftar_truk") and s.get("warehouse_id") == warehouse_id] if m["pj"] else []
    # G3 V3-WMS-02 — SO menampilkan agregat progres per pengiriman/gudang, bukan satu status global
    by_wh = [{"warehouse_id": w, "result": r.get("result"), "matched": r.get("matched"),
              "expected": r.get("expected"), "checked_at": r.get("checked_at"),
              "excluded_count": r.get("excluded_count") or 0, "nearby_count": r.get("nearby_count") or 0,   # DS-FR3 (I2)
              "rejected_exclusion_count": r.get("rejected_exclusion_count") or 0}                         # DS-FR4
             for w, r in ((so or {}).get("loading_checks") or {}).items()]
    log, done = [], None
    if last and last.get("session_id"):  # riwayat scan sesi terakhir (siapa, kapan, dari perangkat apa)
        done = await db.rfid_verify_sessions.find_one({"id": last["session_id"]}, {
            "_id": 0, "scan_log": 1, **{k: 1 for k in RADIO_FIELDS}})
        log = (done or {}).get("scan_log") or []
    # DS-T20 (spec §14) — bukti radio C5 sesi: jangkauan dipakai, bacaan dikeluarkan beralasan, roll di sekitar.
    if last:
        last = {**last, **{k: (done or {}).get(k) or [] for k in RADIO_FIELDS}}
    if open_sess:
        open_sess = {**open_sess, **{k: open_sess.get(k) or [] for k in RADIO_FIELDS}}
    tanpa_truk = bool(m["r"] and m["r"]["cara"] == "kirim" and not m["pj"] and not terbuka)
    wajib, perlu = await wajib_cek(warehouse_id), bool(tanpa_truk and dm.perlu_truk(m["r"]))
    return {"open_session": safe_doc(open_sess) if open_sess else None, "last_result": last,
            "last_scan_log": log, "by_warehouse": by_wh,
            # UAT v3 — layar Barang Keluar menawarkan [Buat tag simulasi] bila mode aktif & ada roll tanpa tag
            "rfid_simulation": await simulation_on(order_id),
            "untagged_rolls": await tanpa_label(rolls),
            # P1-B — roll yang naik truk sekarang, dan yang belum tercakup hasil atau izin terakhir
            "rolls": [_ringkas_roll(r) for r in rolls], "roll_susulan": roll_susulan(last, rolls),
            # PP-03 — truk yang dimuat, dari mana daftar rollnya, dan roll yang sudah diambil tetapi belum di truk mana pun
            "perjalanan_id": m["pj"], "rencana_id": (m["r"] or {}).get("id") or "", "truk": dm.ringkas_truk(m["truk"]), "sumber": m["sumber"], "jatah": m["jatah"], "sj_terbit": sorted(set(terbit)),
            "perlu_truk": perlu, "wajib_cek": wajib, "centang": _centang(m, last, wajib), "pilih_truk": len(terbuka) > 1 and not m["pj"],
            "calon": [_ringkas_roll(r) for r in _calon_truk(m) if r["id"] not in {x["id"] for x in rolls}],
            "minta_izin": _minta_izin(so, warehouse_id, m),
            "terhenti": await _terhenti(order_id, warehouse_id, m),      # surat jalan yang servernya mati di tengah: tombolnya melanjutkan
            "potongan_belum_diterima": await pending_handoffs(order_id, roll_ids=[r["id"] for r in rolls]),      # PG-947 — tampil sebelum tombol kirim ditekan
            "ditolak": await _ditolak(rolls),
            # GQ-1 — kalimat yang sama dengan penolakan server; tampil juga sebelum rollnya dipilih, dari roll yang mungkin naik
            "qc": None if m.get("terbit") else await qc_pesanan.untuk_muat(order_id, rolls or _calon_truk(m), warehouse_id), "terbit": bool(m.get("terbit")),
            # PREP-D2 — gedung bergate: cek muat handheld opsional (cadangan), gate OUT memvalidasi per trip.
            # FIX-3b (RFID-12) — hanya bila reader OUT sehat; selain itu alasan ditampilkan.
            **await _gate_view(warehouse_id)}


async def untuk_pengiriman(p: Dict[str, Any], pesanan: Dict[str, Dict[str, Any]], buku: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per muatan satu pengiriman: cek yang sedang berjalan (`sesi`, `kalimat`), roll yang sudah cocok, dan roll yang belum bertag padahal belum
    diizinkan. Aturannya sama dengan `_nilai_muat`, jadi yang menahan Berangkat sudah tertulis sebelum tombolnya ditekan."""
    wid, out = p.get("warehouse_id") or "", {}
    buka = await db.rfid_verify_sessions.find({"kind": "loading_check", "status": "open", "order_id": {"$in": list(pesanan)}, "warehouse_id": {"$in": [wid, None]}, "perjalanan_id": {"$in": [p["id"], "", None]}},
                                              {"_id": 0, "scan_log": 0}).to_list(None)
    kosong = set(await tanpa_label(list(buku.values()))) if buku else set()
    for m in p["muatan"]:
        o, rolls = pesanan.get(m["order_id"]) or {}, [buku[x["roll_id"]] for isi in (m.get("roll") or {}).values() for x in isi if x["roll_id"] in buku]
        rid = _kiriman(o, m["rencana_id"])
        sesi = next((s for s in buka if s["order_id"] == m["order_id"] and (not rid or s.get("rencana_id") in (rid, "", None))), None)
        lc = berlaku_untuk(hasil_truk(o, wid, rid, {"pj": p["id"], "rid": rid, "rolls": rolls, "truk": [1, 2], "ini": {"baris": []}}), rolls) if o else None
        tanpa = [] if lc else [r for r in rolls if r.get("roll_no") in kosong]
        out[m["id"]] = {"sesi": {"id": sesi["id"], **hitung(sesi)} if sesi else None, "kalimat": sebut_berjalan(sesi) if sesi else "",
                        "cocok": {x["roll_id"] for x in (lc or {}).get("manifest") or []} if (lc or {}).get("result") in ("clean", "simulated") else set(),
                        "tanpa_tag": {"roll_ids": [r["id"] for r in tanpa], "kalimat": sebut_tanpa_tag([r.get("roll_no") or r["id"] for r in tanpa])} if tanpa else None}
    return out


def _minta_izin(so: Dict[str, Any], warehouse_id: Optional[str], m: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Izin kirim yang sudah diminta dan belum diberikan, selama rollnya masih di muatan ini."""
    from services import izin_muat
    x = izin_muat.diminta(so, warehouse_id, (m["r"] or {}).get("id") or "")
    ada = {r["id"] for r in (*m["rolls"], *m["calon"])}
    rolls = [r for r in (x or {}).get("rolls") or [] if r["id"] in ada]
    return {**{k: x.get(k) for k in ("pada", "oleh", "penerima")}, "rolls": rolls} if rolls else None


def _centang(m: Dict[str, Any], last: Optional[Dict[str, Any]], wajib: bool) -> List[str]:
    """Roll yang sudah tercentang saat layar Kirim dibuka: yang sudah diambil. Di gudang yang wajib cek muat hanya yang dipindai saat memuat
    (hasil cek muatnya, atau daftar truk yang dipilih orang), tidak pernah dari pengambilannya."""
    from services import daftar_muat as dm
    if not wajib or m["sumber"] == dm.DIPILIH:
        return [r["id"] for r in m["rolls"]]
    dicek = {x["roll_id"] for x in (last or {}).get("manifest") or []} if (last or {}).get("result") in LOLOS else set()
    return [r["id"] for r in m["rolls"] if r["id"] in dicek]


async def _terhenti(order_id: str, warehouse_id: Optional[str], m: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services.terbit_sj import terhenti
    x = await terhenti(order_id, warehouse_id, (m["r"] or {}).get("id") or "") if warehouse_id and m["r"] else None
    if not x or (m["pj"] and x["perjalanan_id"] != m["pj"]):
        return None
    return {**x, "rolls": [{"id": r["id"], "roll_no": r.get("roll_no") or "", "product_id": r["product_id"], "panjang": round(float(r.get("length_remaining") or 0), 2), "satuan": r.get("unit") or "",
                            "lot": r.get("lot") or ""} async for r in db.inventory_rolls.find({"id": {"$in": x["roll_ids"]}}, {"_id": 0})]}


def _ringkas_roll(r: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": r["id"], "roll_no": r.get("roll_no", ""), "task_id": r["task_id"], "product_id": r.get("product_id") or "",
            "panjang": round(float(r.get("length_remaining") or 0), 2), "satuan": r.get("unit") or "", "lot": r.get("lot") or ""}


async def _ditolak(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """G3-C — roll muatan ini yang sedang ditahan (ditolak MD Quality/QC), untuk layar muat dan surat jalan."""
    from services.roll_ditolak_pesanan import tanda_banyak
    t = await tanda_banyak(r["id"] for r in rolls)
    return [{"roll_id": r["id"], "roll_no": r.get("roll_no") or "", **t[r["id"]]} for r in rolls if r["id"] in t]


async def _gate_view(warehouse_id: Optional[str]) -> Dict[str, Any]:
    st, wajib = await gate_out_state(warehouse_id), await warehouse_policy(warehouse_id) == "required"
    return {"gate_out_primary": st["healthy"], "gate_out_configured": st["configured"],
            "gate_out_reason": st["reason"] + (" Cek muat kembali WAJIB." if st["reason"] and wajib else ""), "kalimat_cek": kalimat_cek(wajib, st)}


def kalimat_cek(wajib: bool, gerbang: Dict[str, Any]) -> str:
    """Satu kalimat untuk layar komputer dan HP: wajib atau tidaknya cek muat mengikuti aturan gudangnya, bukan keadaan alat pintunya saja."""
    if gerbang["healthy"]:
        return "Alat baca di pintu memeriksa muatannya. Cek roll di sini tidak wajib, tetapi hasilnya tetap berlaku bila dijalankan."
    mati = "Alat baca di pintu sedang tidak jalan. " if gerbang["configured"] else ""
    return mati + ("Cek muat wajib di gudang ini, selesaikan sebelum berangkat." if wajib else "Cek muat tidak wajib di gudang ini, tetapi mencegah roll tertukar.")


async def cancel(session_id: str, scope_ids: List[str], reason: str, actor: str) -> Dict[str, Any]:
    """FIX-3b (FLW-OUT-6) — batalkan sesi cek muat yang masih terbuka (salah mulai / muatan berubah) dengan alasan
    K-14. Dulu sesi `open` hanya bisa diselesaikan (hasil tidak bersih) — dan menahan dispatch."""
    from input_rules import require_reason
    reason = require_reason(reason, label="Alasan batal cek muat")
    sess = await db.rfid_verify_sessions.find_one({"id": session_id, "kind": "loading_check"}, {"_id": 0})
    if not sess:
        raise HTTPException(status_code=404, detail="Sesi loading check tidak ditemukan")
    if sess.get("owner_entity_id") and sess["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    res = await db.rfid_verify_sessions.update_one(
        {"id": session_id, "status": "open", "saga_lock": {"$exists": False}},
        {"$set": {"status": "cancelled", "cancel_reason": reason, "cancelled_by": actor, "completed_at": now_iso()}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Sesi sudah selesai / sedang diselesaikan.")
    return await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0})
