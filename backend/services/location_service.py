"""Location (Zona → Lemari/Rak → Tingkat → Bin) & Putaway — Fase 5, diperkuat P02.

Struktur lokasi EMBEDDED di `warehouses.zones` (SSOT tunggal). Rack lama boleh punya `bins`
langsung (tanpa tingkat). Bin diidentifikasi flat `id`; `inventory_rolls.bin_id` menunjuk ke sana.
PUTAWAY hanya mengubah `roll.bin_id` → tidak memengaruhi balance (SSOT-safe).
P02: evaluator bersama (`placement_rules`), kapasitas = jumlah roll, okupansi per satuan (DEV-F03),
struktur dilindungi (DEV-F02) + daftar alamat yatim.
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso
from entity_scope import EntityContext, resolve_list_scope
from services import placement_rules as pr

log = logging.getLogger(__name__)


def flatten_bins(warehouse: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Semua bin dgn path lengkap. Dukung rack.levels[].bins (baru) & rack.bins (lama)."""
    out: List[Dict[str, Any]] = []
    for n in pr.flatten_nodes(warehouse):
        b, z, rk, lv = n["bin"], n["zone"], n["rack"], n["level"]
        eff = pr.effective(warehouse, n)
        out.append({"zone": z.get("name", ""), "zone_id": z.get("id"), "rack": rk.get("name", ""), "rack_id": rk.get("id"),
                    "bin_id": b.get("id"), "code": b.get("code", ""),
                    "capacity": float(b.get("capacity", 0) or 0),
                    "capacity_rolls": eff["capacity_rolls"], "function": eff["function"],
                    "single_sku": eff["single_sku"], "single_lot": eff["single_lot"],
                    "level": (lv or {}).get("name", ""), "level_id": (lv or {}).get("id"),
                    "path": "/".join(x for x in (z.get("name", ""), rk.get("name", ""), (lv or {}).get("name", ""), b.get("code", "")) if x)})
    return out


async def _bin_occupancy(warehouse_id: str) -> Dict[str, Dict[str, Any]]:
    """Isi FISIK per bin (semua owner — kapasitas fisik tidak boleh dihitung per filter owner), per satuan."""
    from services.roll_service import PHYSICAL_STATUS_TO_BUCKET
    occ: Dict[str, Dict[str, Any]] = {}
    async for g in db.inventory_rolls.aggregate([
            {"$match": {"warehouse_id": warehouse_id, "length_remaining": {"$gt": 0}, "status": {"$in": list(PHYSICAL_STATUS_TO_BUCKET.keys())}}},
            {"$group": {"_id": {"b": "$bin_id", "u": "$unit"}, "n": {"$sum": 1}, "q": {"$sum": "$length_remaining"}}}]):
        d = occ.setdefault(g["_id"].get("b") or "__unassigned__", {"by_unit": {}, "rolls": 0})
        u = g["_id"].get("u") or "?"
        d["by_unit"][u] = round(d["by_unit"].get(u, 0.0) + float(g["q"] or 0), 2)
        d["rolls"] += g["n"]
    return occ


async def isi_rak(warehouses: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """G3-A — "Isi gudang" Papan Manajer dan pilihan gudang di Lokasi Rak: {gudang: rak terisi, jumlah rak, roll di gudang, roll belum dirak (termasuk
    `roll_tak_terdaftar`, yang alamatnya sudah tidak ada di susunan)}. Rak dan roll
    milik gudang, jadi isinya dihitung dari semua PT. Dulu jumlah kain (yard/kg) dibandingkan dengan kapasitas rak yang
    satuannya lain, sehingga persennya tidak berarti."""
    from services.roll_service import PHYSICAL_STATUS_TO_BUCKET
    rak = {w["id"]: {b["bin_id"] for b in flatten_bins(w) if b["bin_id"]} for w in warehouses}
    out = {wid: {"rak_terisi": 0, "rak_total": len(s), "roll_total": 0, "roll_belum_dirak": 0, "roll_tak_terdaftar": 0} for wid, s in rak.items()}
    async for g in db.inventory_rolls.aggregate([
            {"$match": {"warehouse_id": {"$in": list(rak)}, "length_remaining": {"$gt": 0},
                        "status": {"$in": list(PHYSICAL_STATUS_TO_BUCKET.keys())}}},
            {"$group": {"_id": {"w": "$warehouse_id", "b": "$bin_id"}, "n": {"$sum": 1}}}]):
        wid, bin_id = g["_id"]["w"], g["_id"].get("b")
        out[wid]["roll_total"] += g["n"]
        if bin_id in rak[wid]:
            out[wid]["rak_terisi"] += 1
        else:
            out[wid]["roll_belum_dirak"] += g["n"]
            out[wid]["roll_tak_terdaftar"] += g["n"] if bin_id else 0
    return out


def _merge_units(rows: List[Dict[str, float]]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for r in rows:
        for u, v in r.items():
            out[u] = round(out.get(u, 0.0) + v, 2)
    return out


async def warehouse_locations(warehouse_id: str, ctx: EntityContext, entity_id: Optional[str]) -> Dict[str, Any]:
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0})
    if not wh:
        raise HTTPException(status_code=404, detail="Gudang tidak ditemukan")
    bins = flatten_bins(wh)
    occ = await _bin_occupancy(warehouse_id)
    known = {b["bin_id"] for b in bins}
    for b in bins:
        o = occ.get(b["bin_id"], {"by_unit": {}, "rolls": 0})
        b["occupied_by_unit"] = o["by_unit"]
        b["roll_count"] = o["rolls"]
        b["occupied"] = round(sum(o["by_unit"].values()), 2) if len(o["by_unit"]) == 1 else None
        b["mixed_units"] = len(o["by_unit"]) > 1
        b["utilization"] = round(o["rolls"] / b["capacity_rolls"] * 100, 1) if b["capacity_rolls"] else None
    ua = occ.get("__unassigned__", {"by_unit": {}, "rolls": 0})
    orphan = [v for k, v in occ.items() if k != "__unassigned__" and k not in known]
    site = await db.warehouse_sites.find_one({"id": wh.get("site_id")}, {"_id": 0, "name": 1}) if wh.get("site_id") else None
    caps = [b["capacity_rolls"] for b in bins if b["capacity_rolls"]]
    return {
        "warehouse": {"id": wh["id"], "code": wh.get("code"), "name": wh.get("name"), "site": (site or {}).get("name", "")},
        "zones": wh.get("zones", []),
        "rev": nomor_susunan(wh),
        "tanda": wh.get("denah_tanda") or [],
        "bins": bins,
        "unassigned": {"by_unit": ua["by_unit"], "rolls": ua["rolls"]},
        "orphan": {"by_unit": _merge_units([o["by_unit"] for o in orphan]), "rolls": sum(o["rolls"] for o in orphan)},
        "total_occupied_by_unit": _merge_units([o["by_unit"] for o in occ.values()]),
        "total_rolls": sum(o["rolls"] for o in occ.values()),
        "binned_rolls": sum(o["rolls"] for k, o in occ.items() if k in known),
        "binned_by_unit": _merge_units([o["by_unit"] for k, o in occ.items() if k in known]),
        "capacity_rolls_total": sum(caps) if caps else None,
        "bins_without_capacity": sum(1 for b in bins if not b["capacity_rolls"]),
        "bin_count": len(bins),
    }


def rapikan_kode(kode: Any) -> str:
    """Kode rak seperti yang tertulis di labelnya: tanpa spasi di depan, di belakang, atau berderet."""
    return " ".join(str(kode or "").split())


def _daftar_ringkas(parts: List[str], n: int = 5) -> str:
    """Paling banyak `n` rak disebut satu per satu; sisanya jumlahnya. Pesan yang menyebut ratusan rak tidak terbaca siapa pun."""
    return ", ".join(parts[:n]) + (f", dan {len(parts) - n} rak lagi" if len(parts) > n else "")


def nomor_susunan(wh: Dict[str, Any]) -> int:
    """GUDANG-2 — naik satu tiap susunan disimpan. Layar mengirimkannya kembali supaya dua orang tidak saling menimpa."""
    return int(wh.get("zones_rev") or 0)


def letak_sah(p: Any) -> Optional[Dict[str, int]]:
    """GUDANG-2 — letak satu petak di denah: { x: 0–39, y: 1–399 } bilangan bulat; selain itu tidak disimpan (letaknya kembali otomatis)."""
    if not isinstance(p, dict) or any(isinstance(p.get(k), bool) or not isinstance(p.get(k), int) for k in ("x", "y")):
        return None
    return {"x": p["x"], "y": p["y"]} if 0 <= p["x"] < 40 and 1 <= p["y"] < 400 else None


def tanda_sah(tanda: List[Any]) -> List[Dict[str, Any]]:
    """Tanda di denah gudang (pintu masuk, area muat): paling banyak 20, bernama, dan berletak."""
    out = []
    for t in tanda or []:
        nama, pos = str((t or {}).get("nama") or "").strip()[:40], letak_sah(t)
        if nama and pos:
            out.append({"id": str(t.get("id") or new_id("tanda"))[:40], "nama": nama, **pos})
    if len(out) > 20:
        raise HTTPException(status_code=400, detail="Paling banyak 20 tanda di satu denah.")
    return out


def _ensure_ids(zones: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Beri id pada node baru (tanpa id) + normalisasi kapasitas/fungsi/rules."""
    def norm(node, prefix):
        if not node.get("id"):
            node["id"] = new_id(prefix)
        if "function" in node:
            f = pr._norm(node.get("function"))
            node["function"] = f if f in pr.NODE_FUNCTIONS else ""
        if "rules" in node:
            node["rules"] = pr.node_rules(node)

    for z in zones or []:
        norm(z, "zone")
        for rk in z.get("racks", []) or []:
            norm(rk, "rack")
            if "pos" in rk:   # letaknya di denah; kosong = diatur otomatis menurut nomornya
                rk["pos"] = letak_sah(rk["pos"])
                if not rk["pos"]:
                    del rk["pos"]
            for lvl in rk.get("levels", []) or []:
                norm(lvl, "level")
            for b in [b for lvl in rk.get("levels", []) or [] for b in lvl.get("bins", []) or []] + list(rk.get("bins", []) or []):
                norm(b, "bin")
                b["code"] = rapikan_kode(b.get("code"))
                b["capacity"] = float(b.get("capacity", 0) or 0)
                cr = int(float(b.get("capacity_rolls") or 0))
                if cr < 0:
                    raise HTTPException(status_code=400, detail=f"Batas isi rak {b.get('code')} tidak boleh kurang dari 0.")
                b["capacity_rolls"] = cr or None
    return zones


def _all_ids(zones: List[Dict[str, Any]]) -> List[str]:
    ids = []
    for z in zones or []:
        ids.append(z.get("id"))
        for rk in z.get("racks", []) or []:
            ids.append(rk.get("id"))
            for lvl in rk.get("levels", []) or []:
                ids.append(lvl.get("id"))
                ids += [b.get("id") for b in lvl.get("bins", []) or []]
            ids += [b.get("id") for b in rk.get("bins", []) or []]
    return ids


async def _bin_refs(warehouse_id: str, bin_ids: List[str]) -> Dict[str, Dict[str, int]]:
    """Referensi aktif ke bin: roll fisik & tugas gudang belum selesai."""
    from services.roll_service import PHYSICAL_STATUS_TO_BUCKET
    refs: Dict[str, Dict[str, int]] = {}
    async for r in db.inventory_rolls.aggregate([
            {"$match": {"warehouse_id": warehouse_id, "bin_id": {"$in": bin_ids},
                        "status": {"$in": list(PHYSICAL_STATUS_TO_BUCKET.keys())}, "length_remaining": {"$gt": 0}}},
            {"$group": {"_id": "$bin_id", "n": {"$sum": 1}}}]):
        refs.setdefault(r["_id"], {"rolls": 0, "tasks": 0})["rolls"] = r["n"]
    async for t in db.wms_tasks.aggregate([
            {"$match": {"bin_id": {"$in": bin_ids}, "status": {"$nin": ["done", "completed", "cancelled", "dispatched"]}}},
            {"$group": {"_id": "$bin_id", "n": {"$sum": 1}}}]):
        refs.setdefault(t["_id"], {"rolls": 0, "tasks": 0})["tasks"] = t["n"]
    return refs


def _parents(bins: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Susunan lama menyimpan kotaknya langsung di rak; layar mengirimnya kembali di dalam satu tingkat ber-id `<rak>_lv1`. Itu bentuk data, bukan perpindahan."""
    return {b["bin_id"]: {"parent": (b.get("zone_id"), b.get("rack_id"), b.get("level_id") or f"{b.get('rack_id')}_lv1"), "path": b["path"],
                         "capacity_rolls": b.get("capacity_rolls"), "code": b.get("code")} for b in bins}


async def _migration_changes(warehouse_id: str, old_bins: List[Dict[str, Any]], new_bins: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """L10 LN-100-T03 — bin yang masih berisi roll/tugas lalu pindah induk, atau kapasitasnya di bawah isi saat ini."""
    old, new = _parents(old_bins), _parents(new_bins)
    kept = [k for k in old if k in new]
    refs = await _bin_refs(warehouse_id, kept) if kept else {}
    out = []
    for k, ref in refs.items():
        o, n = old[k], new[k]
        moved = o["parent"] != n["parent"]
        cap = n["capacity_rolls"]
        under = cap is not None and ref["rolls"] > cap and cap != o["capacity_rolls"]   # hanya bila kapasitas diubah
        if moved or under:
            out.append({"bin_id": k, "code": n["code"], "from_path": o["path"], "to_path": n["path"], "moved": moved,
                        "capacity_below_content": under, "capacity_rolls": cap, **ref})
    return out


def _susunan_berubah() -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "SUSUNAN_BERUBAH", "message": (
        "Susunan gudang ini baru saja diubah orang lain, jadi perubahan Anda belum disimpan. Muat ulang susunannya, lalu ulangi perubahan Anda.")})


async def save_warehouse_structure(warehouse_id: str, zones: List[Dict[str, Any]], *, migration_reason: str = "",
                                   actor_name: str = "", rev: Optional[int] = None, tanda: Optional[List[Any]] = None) -> Dict[str, Any]:
    """`rev` (GUDANG-2) = nomor susunan yang dilihat pengirim. Berbeda dari yang tersimpan = ditolak, tidak menimpa. Bin yang dihapus dikunci
    dulu (kunci yang sama dengan menaruh roll), jadi tidak ada roll yang masuk ke bin yang sedang dihapus. `tanda` = tanda di denahnya (None = tidak diubah)."""
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0})
    if not wh:
        raise HTTPException(status_code=404, detail="Gudang tidak ditemukan")
    kini = nomor_susunan(wh)
    if rev is not None and int(rev) != kini:
        raise _susunan_berubah()
    letak = {rk.get("id"): rk["pos"] for z in wh.get("zones") or [] for rk in z.get("racks") or [] if rk.get("pos")}
    for rk in (rk for z in zones or [] for rk in z.get("racks") or []):
        if "pos" not in rk and letak.get(rk.get("id")):   # pengirim yang tidak mengenal denah tidak menghapus letaknya; `pos: null` = kembali otomatis
            rk["pos"] = letak[rk["id"]]
    zones = _ensure_ids(zones or [])
    ids = _all_ids(zones)
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=400, detail="Ada bagian susunan yang terkirim dua kali. Muat ulang susunannya, lalu ulangi.")
    new_bins = flatten_bins({"zones": zones})
    codes = ["".join(b["code"].split()).lower() for b in new_bins if b.get("code")]   # "A-01" dan "A - 01" kode yang sama
    if len(codes) != len(set(codes)):
        dobel = sorted({c.upper() for c in codes if codes.count(c) > 1})[:5]
        raise HTTPException(status_code=400, detail=f"Kode rak {', '.join(dobel)} dipakai dua kali. Setiap kode rak harus unik dalam satu gudang.")
    lama = {b["bin_id"]: b.get("code") or "" for b in flatten_bins(wh)}
    removed = sorted(set(lama) - {b["bin_id"] for b in new_bins})
    ganti = sorted(b["bin_id"] for b in new_bins if b["bin_id"] in lama and (b.get("code") or "") != lama[b["bin_id"]])
    if any(not (b.get("code") or "").strip() for b in new_bins):
        raise HTTPException(status_code=400, detail="Setiap rak wajib punya kode, karena dipakai di label dan saat memindai.")
    terkunci: List[str] = []
    try:
        for bid in removed + ganti:   # rak yang kodenya diganti ikut dikunci: roll yang sedang ditaruh ke sana tidak menyimpan kode lama
            await pr.acquire_bin_lock(bid, actor_name or "susunan gudang")
            terkunci.append(bid)
        out = await _tulis_susunan(wh, zones, new_bins, removed, kini, migration_reason, actor_name, None if tanda is None else tanda_sah(tanda),
                                   ganti=ganti)
    finally:
        for bid in terkunci:
            await pr.release_bin_lock(bid)
    await selaraskan_kode_rak(warehouse_id, actor_name)
    return out


#: Tempat kode rak ikut tercatat: (koleksi, saringan, kolom daftar baris; "" = di catatannya sendiri). Dokumen yang sudah selesai adalah riwayat, tidak disentuh.
_BERKODE = (("inventory_rolls", {}, ""), ("initial_registration_lines", {"live": True}, ""),
            ("cycle_count_sessions", {"status": {"$nin": ["approved", "approved_with_exceptions"]}}, "items"), ("manual_receipts", {"status": "draft"}, "lines"))
_PUTARAN_KODE = 10   # susunan yang terus berganti selama penyelarasan: sisanya diteruskan tugas `kode_rak_selaras`


async def _beda_kode(wh: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    """Catatan yang kode raknya berbeda dari susunan, satu baris per (koleksi, rak, kode lama) → (daftar, roll di rak yang susunannya tanpa kode).
    Rak tanpa kode dan rak yang ditahan (`kode_rak_ditahan`: kodenya baru dikembalikan dari jejak) tidak pernah menimpa kode di rollnya."""
    semua = {b["bin_id"]: b.get("code") or "" for b in flatten_bins(wh) if b.get("bin_id")}
    kosong = [b for b, k in semua.items() if not str(k).strip()]
    kode = {b: k for b, k in semua.items() if b not in {*kosong, *(wh.get("kode_rak_ditahan") or [])}}
    beda: Dict[tuple, Dict[str, Any]] = {}

    def catat(koleksi, kolom, x, kena):
        lama = x.get("bin_code")
        k = (koleksi, x["bin_id"], lama, "bin_code" in x)
        beda.setdefault(k, {"koleksi": koleksi, "kolom": kolom, "bin_id": x["bin_id"], "kode_lama": lama, "tanpa_kolom": "bin_code" not in x,
                            "kode_baru": kode[x["bin_id"]], "kena": []})["kena"].append(kena)

    for koleksi, saring, kolom in _BERKODE:
        q = {**saring, "warehouse_id": wh["id"]}
        if kolom:
            async for d in db[koleksi].find({**q, f"{kolom}.bin_id": {"$in": list(kode)}}, {"_id": 0, "id": 1, kolom: 1}):
                for n, x in enumerate(d.get(kolom) or []):
                    if x.get("bin_id") in kode and (x.get("bin_code") or "") != kode[x["bin_id"]]:
                        catat(koleksi, kolom, x, {"id": d["id"], "n": n})
            continue
        pasang = [g["_id"] async for g in db[koleksi].aggregate([{"$match": {**q, "bin_id": {"$nin": [None, ""]}}}, {"$group": {"_id": {"b": "$bin_id", "k": "$bin_code"}}}])]
        rak = sorted({g["b"] for g in pasang if g["b"] in kode and (g.get("k") or "") != kode[g["b"]]})
        if rak:
            async for x in db[koleksi].find({**q, "bin_id": {"$in": rak}}, {"_id": 0, "id": 1, "bin_id": 1, "bin_code": 1}):
                if (x.get("bin_code") or "") != kode[x["bin_id"]]:
                    catat(koleksi, "", x, x["id"])
    dilewati = await db.inventory_rolls.count_documents({"warehouse_id": wh["id"], "bin_id": {"$in": kosong}, "bin_code": {"$nin": [None, ""]}}) if kosong else 0
    return list(beda.values()), dilewati


async def _ganti_kode(jejak: List[Dict[str, Any]], *, balik: bool = False) -> int:
    """Menulis kode menurut jejaknya: maju (lama → baru) atau balik. Hanya catatan yang masih di rak itu dan masih memakai kode asalnya. → banyak roll."""
    from pymongo import UpdateMany, UpdateOne
    roll = 0
    for koleksi, saring, kolom in _BERKODE:
        ops: List[Any] = []
        for j in (x for x in jejak if x["koleksi"] == koleksi):
            dari, ke = (j["kode_baru"], j["kode_lama"]) if balik else (j["kode_lama"], j["kode_baru"])
            tulis = (lambda k: {"$unset": {k: ""}}) if balik and j["tanpa_kolom"] else (lambda k, ke=ke: {"$set": {k: ke}})
            if kolom:
                ops += [UpdateOne({**saring, "id": x["id"], f"{kolom}.{x['n']}.bin_id": j["bin_id"], f"{kolom}.{x['n']}.bin_code": dari}, tulis(f"{kolom}.{x['n']}.bin_code"))
                        for x in j["kena"]]
            else:
                ops.append(UpdateMany({**saring, "id": {"$in": j["kena"]}, "warehouse_id": j["warehouse_id"], "bin_id": j["bin_id"], "bin_code": dari}, tulis("bin_code")))
        if ops:
            n = (await db[koleksi].bulk_write(ops, ordered=balik)).modified_count
            roll += n if koleksi == "inventory_rolls" else 0
    return roll


async def selaraskan_kode_rak(warehouse_id: str, oleh: str = "", *, jalan: str = "", periksa_isi: bool = False) -> int:
    """GUDANG-2 — kode rak yang tercatat di roll (`bin_code`, dibaca HP, daftar kirim, opname, dan letak roll) disamakan dengan susunan gudangnya. Pintu satu-satunya
    untuk mengganti kode rak yang berisi. Boleh diulang kapan pun. → banyak roll yang diperbarui.

    Jejaknya (`location_migrations`, `jenis` "kode_rak") ditulis SEBELUM kodenya diganti; `kembalikan_kode_rak(jalan)` mengembalikannya. Sesudah menulis, bedanya
    dihitung ulang dari susunan terbaru; `kode_rak_rev` baru dipasang bila tidak ada lagi yang berbeda. Jadi dua simpanan yang bertumpuk berakhir di kode terbaru,
    walau yang pertama menulis belakangan. Mati di tengah = diteruskan saat server menyala dan oleh tugas `kode_rak_selaras`.
    `periksa_isi` = isinya dibandingkan walau nomornya sudah sama (kode diganti selagi versi lama terpasang tidak menaikkan nomornya)."""
    diubah, jalan = 0, jalan or new_id("kode")
    for putaran in range(_PUTARAN_KODE):
        wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0})
        rev = nomor_susunan(wh or {})
        if not wh or (not putaran and not periksa_isi and wh.get("kode_rak_rev") == rev):
            return 0
        beda, dilewati = await _beda_kode(wh)
        if dilewati and not putaran:
            log.warning("[kode rak] %s: %s roll berada di rak yang susunannya tanpa kode; kode di rollnya dibiarkan", warehouse_id, dilewati)
        if not beda:
            res = await db.warehouses.update_one({"id": warehouse_id, "zones_rev": rev if rev else {"$in": [None, 0]}}, {"$set": {"kode_rak_rev": rev}})
            if res.matched_count:
                return diubah
            continue   # susunannya disimpan lagi di antara keduanya
        jejak = [{"id": new_id("locmig"), "jenis": "kode_rak", "jalan": jalan, "putaran": putaran, "warehouse_id": warehouse_id, "zones_rev": rev,
                  **b, "jumlah": len(b["kena"]), "by": oleh or "sistem", "at": now_iso()} for b in beda]
        await db.location_migrations.insert_many([dict(j) for j in jejak])
        diubah += await _ganti_kode(jejak)
    log.warning("[kode rak] %s: susunannya terus berganti selama kodenya disamakan; diteruskan tugas berkala", warehouse_id)
    return diubah


async def kembalikan_kode_rak(jalan: str, oleh: str, warehouse_id: str = "") -> int:
    """Kebalikan satu jalan penyelarasan, dari jejaknya (boleh satu gudang saja) → banyak roll yang kodenya kembali. Yang dikembalikan hanya catatan yang masih di
    rak itu dan masih memakai kode hasil penyelarasannya. Raknya ditahan lebih dulu, jadi penyelarasan berikutnya tidak menimpanya lagi; tahanannya lepas saat kode
    rak itu diganti di Ubah rak. Boleh diulang."""
    q = {"jenis": "kode_rak", "jalan": jalan, **({"warehouse_id": warehouse_id} if warehouse_id else {})}
    jejak = await db.location_migrations.find(q, {"_id": 0}).sort([("putaran", -1)]).to_list(None)
    for wid in sorted({j["warehouse_id"] for j in jejak}):
        await db.warehouses.update_one({"id": wid}, {"$addToSet": {"kode_rak_ditahan": {"$each": sorted({j["bin_id"] for j in jejak if j["warehouse_id"] == wid})}}})
    diubah = await _ganti_kode(jejak, balik=True)
    await db.location_migrations.update_many(q, {"$set": {"dikembalikan_oleh": oleh, "dikembalikan_at": now_iso()}})
    return diubah


async def sapu_kode_rak(*, penyalaan: bool = False) -> Dict[str, Any]:
    """Gudang yang penyelarasannya terhenti atau belum pernah dijalankan. Saat server menyala isinya dibandingkan di semua gudang, bukan hanya nomornya."""
    rolls = gudang = 0
    jalan, galat = new_id("kode"), None
    async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "zones_rev": 1, "kode_rak_rev": 1}):
        if not penyalaan and w.get("kode_rak_rev") == nomor_susunan(w):
            continue
        oleh = "penyalaan pertama" if w.get("kode_rak_rev") is None else "penyalaan server" if penyalaan else "tugas berkala"
        try:   # satu gudang yang datanya bermasalah tidak menahan gudang lain
            rolls += await selaraskan_kode_rak(w["id"], oleh, jalan=jalan, periksa_isi=penyalaan)
            gudang += 1
        except Exception as exc:  # noqa: BLE001 — dilempar lagi sesudah gudang lain selesai
            log.warning("[kode rak] %s belum disamakan: %s", w["id"], exc)
            galat = exc
    if galat:
        raise galat
    return {"gudang": gudang, "roll": rolls, **({"jalan": jalan, "detail": f"{rolls} roll di {gudang} gudang mengikuti kode raknya sekarang (jejak {jalan})"} if rolls else {})}


async def sapu_kode_rak_saat_menyala() -> None:
    """Dijalankan `server.lifespan` di latar, sesudah server melayani: kode lama di roll hanya tampilan (letaknya `bin_id`), jadi tidak ada yang perlu menunggu."""
    try:
        hasil = await sapu_kode_rak(penyalaan=True)
        if hasil["roll"]:
            log.warning("[kode rak] disamakan saat server menyala: %s", hasil)
    except Exception as exc:  # noqa: BLE001 — tugas `kode_rak_selaras` mengulangnya
        log.warning("[kode rak] penyelarasan saat server menyala belum selesai: %s", exc)


async def _tulis_susunan(wh: Dict[str, Any], zones: List[Dict[str, Any]], new_bins: List[Dict[str, Any]], removed: List[str], kini: int,
                         migration_reason: str, actor_name: str, tanda: Optional[List[Dict[str, Any]]] = None, *,
                         ganti: Optional[List[str]] = None) -> Dict[str, Any]:
    """Pemeriksaan isi dan tulisan susunan, sesudah bin yang dihapus terkunci."""
    warehouse_id = wh["id"]
    if removed:
        refs = await _bin_refs(warehouse_id, removed)
        if refs:
            old = {b["bin_id"]: b["code"] for b in flatten_bins(wh)}
            parts = [f"{old.get(k, k)} ({v['rolls']} roll, {v['tasks']} tugas)" for k, v in refs.items()]
            raise HTTPException(status_code=409, detail={
                "code": "LOCATION_IN_USE", "bins": refs,
                "message": f"Rak masih dipakai: {_daftar_ringkas(parts)}. Pindahkan rollnya atau selesaikan tugasnya dulu. Mengganti namanya tetap boleh."})
    changes = await _migration_changes(warehouse_id, flatten_bins(wh), new_bins)
    reason = (migration_reason or "").strip()
    if changes and len(reason) < 5:
        parts = [f"{c['code']} ({c['rolls']} roll, {c['tasks']} tugas: "
                 + ("pindah " + c["from_path"] + " → " + c["to_path"] if c["moved"] else f"kapasitas {c['capacity_rolls']} < isi")
                 + ")" for c in changes]
        raise HTTPException(status_code=409, detail={
            "code": "LOCATION_MIGRATION_REASON", "changes": changes,
            "message": f"Rak yang masih berisi ikut berubah: {_daftar_ringkas(parts)}. Isi alasannya, paling sedikit 5 huruf. Rollnya tetap tercatat di rak yang sama."})
    mig = None
    if changes:
        mig = {"id": new_id("locmig"), "warehouse_id": warehouse_id, "changes": changes, "reason": reason,
               "by": actor_name, "at": now_iso()}
        await db.location_migrations.insert_one(dict(mig))
    res = await db.warehouses.update_one({"id": warehouse_id, "zones_rev": kini if kini else {"$in": [None, 0]}},
                                         {"$set": {"zones": zones, "zones_rev": kini + 1, "updated_at": now_iso(), **({} if tanda is None else {"denah_tanda": tanda}),
                                                   **({"kode_rak_rev": kini + 1} if not ganti and wh.get("kode_rak_rev") == kini else {})},
                                          **({"$pull": {"kode_rak_ditahan": {"$in": ganti}}} if ganti and wh.get("kode_rak_ditahan") else {})})
    if not res.matched_count:
        if mig:
            await db.location_migrations.delete_one({"id": mig["id"]})
        raise _susunan_berubah()
    out = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0})
    if mig:
        out["_migration"] = {"id": mig["id"], "changes": len(changes)}
    return out


async def _queue_block(roll: Dict[str, Any]) -> Optional[str]:
    if (roll.get("active_movement") or {}).get("id"):
        return f"Sedang dalam perpindahan {roll['active_movement'].get('number') or ''}".strip()
    if pr.is_held(roll):
        return "QC/ditahan — hanya boleh ke area QC/karantina"
    if float(roll.get("length_reserved") or 0) > 0:
        return "Ada reservasi potong yang belum dikonfirmasi"
    return None


def _unbinned_query(warehouse_id: Optional[str]) -> Dict[str, Any]:
    from services.roll_service import PHYSICAL_STATUS_TO_BUCKET
    q: Dict[str, Any] = {
        "length_remaining": {"$gt": 0},
        "status": {"$in": list(PHYSICAL_STATUS_TO_BUCKET.keys())},
        "$or": [{"bin_id": None}, {"bin_id": ""}, {"bin_id": {"$exists": False}}],
    }
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    return q


async def putaway_queue_counts(warehouse_id: Optional[str], ctx: EntityContext, entity_id: Optional[str]) -> Dict[str, int]:
    """FIX-2 (B1b UI-46) — jumlah SUNGGUHAN antrean (cakupan PT yang sama dengan daftar) + jumlah gedung semua PT (angka
    agregat saja, sama dengan KPI "Belum Ditempatkan") supaya batas daftar tidak lagi senyap."""
    q = resolve_list_scope("inventory_rolls", _unbinned_query(warehouse_id), ctx, entity_id)
    total = await db.inventory_rolls.count_documents(q)
    building = await db.inventory_rolls.count_documents(_unbinned_query(warehouse_id)) if warehouse_id else total
    return {"total": total, "total_building": building}


async def putaway_queue(warehouse_id: Optional[str], ctx: EntityContext, entity_id: Optional[str], limit: int = 500,
                        skip: int = 0) -> List[Dict[str, Any]]:
    """Roll fisik yang BELUM ditempatkan ke bin, dengan status siap/terhambat + alasannya.
    FIX-2 (UI-46) — berhalaman (`skip`/`limit`, yang paling lama masuk dulu); jumlah total lewat
    `putaway_queue_counts`."""
    q = resolve_list_scope("inventory_rolls", _unbinned_query(warehouse_id), ctx, entity_id)
    rolls = await db.inventory_rolls.find(
        q, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "warehouse_id": 1, "grade": 1, "inspection": 1,
            "owner_entity_id": 1, "lot": 1, "length_remaining": 1, "unit": 1, "status": 1,
            "active_movement": 1, "length_reserved": 1, "hold": 1}).sort([("created_at", 1), ("id", 1)]).skip(max(0, int(skip or 0))).limit(limit).to_list(limit)
    pids = list({r["product_id"] for r in rolls})
    prods = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "sku": 1, "name": 1}).to_list(2000)}
    for r in rolls:
        p = prods.get(r["product_id"], {})
        r["sku"], r["product_name"] = p.get("sku", ""), p.get("name", "")
        r["blocked_reason"] = await _queue_block(r)
        r["ready"] = r["blocked_reason"] is None or r["blocked_reason"].startswith("QC")
        r.pop("inspection", None)
    return rolls


def klausa_fisik() -> Dict[str, Any]:
    """Roll yang benar-benar ada di gudang (status fisik dan masih bersisa). Satu aturan untuk daftar roll, isi rak, dan unduhannya."""
    from services.roll_service import PHYSICAL_ROLL_STATUSES
    return {"status": {"$in": list(PHYSICAL_ROLL_STATUSES)}, "length_remaining": {"$gt": 0}}


def klausa_kedatangan(asal: str) -> Dict[str, Any]:
    """Roll dari satu dokumen kedatangan (`kunci` di `kedatangan_belum_dirak`)."""
    return {"$or": [{"grn_id": asal}, {"acquired.ref_id": asal}]}


async def kedatangan_belum_dirak(warehouse_id: str, ctx: EntityContext, entity_id: Optional[str], limit: int = 50) -> List[Dict[str, Any]]:
    """GUDANG-2 — dokumen kedatangan yang rollnya belum punya rak, terbaru dulu: `{kunci, nomor, po, jenis, roll, tanggal}`. `kunci` dipakai saringan `asal`
    di `GET /inventory/rolls`, supaya semua roll satu kedatangan bisa ditaruh sekaligus. Stok awal bukan kedatangan."""
    from services.gl_service import roll_origin_label
    from services.movement_label_service import nomor_dokumen
    q = resolve_list_scope("inventory_rolls", {**_unbinned_query(warehouse_id), "acquired.via": {"$nin": [None, "", "initial"]}}, ctx, entity_id)
    out: Dict[str, Dict[str, Any]] = {}
    async for g in db.inventory_rolls.aggregate([
            {"$match": q},
            {"$group": {"_id": {"g": "$grn_id", "r": "$acquired.ref_id", "v": "$acquired.via"}, "n": {"$sum": 1}, "at": {"$max": "$created_at"}, "po": {"$first": "$po_number"}}}]):
        kunci = g["_id"].get("g") or g["_id"].get("r")
        if not kunci:
            continue
        b = out.setdefault(kunci, {"kunci": kunci, "jenis": roll_origin_label(g["_id"].get("v")), "roll": 0, "tanggal": "", "po": g.get("po") or ""})
        b["roll"] += g["n"]
        b["tanggal"] = max(b["tanggal"], str(g.get("at") or ""))
    baris = sorted(out.values(), key=lambda b: b["tanggal"], reverse=True)[:limit]
    nomor = await nomor_dokumen([b["kunci"] for b in baris])
    return [{**b, "nomor": nomor.get(b["kunci"]) or ""} for b in baris]


async def evaluate_target(roll_id: str, bin_ref: str) -> Dict[str, Any]:
    """Pratinjau kelayakan (UI rekomendasi) — server tetap memvalidasi ulang saat simpan."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    wh = await db.warehouses.find_one({"id": roll["warehouse_id"]}, {"_id": 0}) or {}
    node = pr.resolve_bin(wh, bin_ref)
    if not node:
        raise HTTPException(status_code=400, detail=f"Alamat '{bin_ref}' tidak ada di master gudang {wh.get('name', '')}.")
    prod = await db.products.find_one({"id": roll["product_id"]}, {"_id": 0}) or {}
    ok = ("receiving",) if roll.get("status") == "receiving" else ()
    res = await pr.evaluate(wh, node, roll, prod, extra_status_ok=ok)
    return {**res, "bin_id": node["bin"]["id"], "bin_code": node["bin"].get("code", ""),
            "rules": pr.effective_view(wh, node)}


async def suggest_for_roll(roll_id: str, limit: int = 8) -> Dict[str, Any]:
    """Saran bin valid (evaluator yang sama dengan aksi simpan)."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    wh = await db.warehouses.find_one({"id": roll["warehouse_id"]}, {"_id": 0}) or {}
    prod = await db.products.find_one({"id": roll["product_id"]}, {"_id": 0}) or {}
    ok = ("receiving",) if roll.get("status") == "receiving" else ()
    return {"roll_id": roll_id, "held": pr.is_held(roll), **await pr.recommend(wh, roll, prod, limit, extra_status_ok=ok)}


async def place_roll(roll: Dict[str, Any], wh: Dict[str, Any], node: Dict[str, Any], *,
                     actor: Optional[Dict[str, Any]] = None,
                     override: Optional[Dict[str, Any]] = None, cas: Optional[Dict[str, Any]] = None,
                     extra_set: Optional[Dict[str, Any]] = None, extra_status_ok: tuple = (),
                     reason: str = "", meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Jalur TUNGGAL penulisan bin: evaluasi → kunci bin → evaluasi ulang → CAS tulis → mutasi berjejak.

    ADAPTASI P0 (B-7) — mutasi `putaway` (qty 0) ditulis lewat `movement_service.record_movement` dengan asal → tujuan
    rak terstruktur (`from_bin_id/to_bin_id/from_bin_code/to_bin_code`), aktor, dan `reason`; `source_document` lama
    (`putaway:<bin lama>-><bin baru>`) dan `by` tetap diisi untuk pembaca lama.
    ADAPTASI P4 — `meta` opsional `{source_doc_type, source_doc_id, adaptasi}` (koreksi roll: rujukan koreksi + tanda
    mode adaptasi pada mutasi `putaway`); hasil membawa `movement_id`."""
    prod = await db.products.find_one({"id": roll["product_id"]}, {"_id": 0}) or {}
    bin_id = node["bin"]["id"]
    from services import registration_freeze as _rfz   # PREP-B K-OPN-03 — area beku pendaftaran awal
    await _rfz.assert_movable(action="penempatan/pindah bin", roll=roll, to_warehouse_id=wh["id"], to_bin_id=bin_id)
    await pr.check_override(actor, override, await pr.evaluate(wh, node, roll, prod, extra_status_ok=extra_status_ok))
    await pr.acquire_bin_lock(bin_id, (actor or {}).get("id", "system"))
    try:
        # GUDANG-2 — susunannya dibaca lagi di dalam kunci: binnya bisa baru saja dihapus, atau kapasitas dan aturannya diubah.
        wh = await db.warehouses.find_one({"id": wh["id"]}, {"_id": 0}) or wh
        kode = node["bin"].get("code", "")
        node = pr.resolve_bin(wh, bin_id)
        if not node:
            raise HTTPException(status_code=409, detail=f"Rak {kode or bin_id} baru saja dihapus dari susunan gudang. Pilih rak lain.")
        exc = await pr.check_override(actor, override, await pr.evaluate(wh, node, roll, prod, extra_status_ok=extra_status_ok))
        flt = {"id": roll["id"], "warehouse_id": roll.get("warehouse_id") or wh["id"],
               "bin_id": roll.get("bin_id") or {"$in": [None, ""]}, **(cas or {})}
        res = await db.inventory_rolls.update_one(flt, {"$set": {"bin_id": bin_id, "bin_code": node["bin"].get("code", ""),
                                                                "updated_at": now_iso(), **(extra_set or {})}})
        if not res.matched_count:
            raise HTTPException(status_code=409, detail="Roll berubah saat ditempatkan (status/gudang) — muat ulang lalu coba lagi.")
        old_bin = roll.get("bin_id")
        old_code = ""
        if old_bin:   # kode rak asal dari master gudang; bin yatim → kode yang tercatat di roll
            old_node = pr.resolve_bin(wh, old_bin)
            old_code = (old_node["bin"].get("code") if old_node else roll.get("bin_code")) or ""
        from services.movement_service import record_movement
        meta = meta or {}
        mov = await record_movement(
            movement_type="putaway", quantity=0.0, unit=roll.get("unit", "meter"), product_id=roll["product_id"],
            warehouse_id=roll["warehouse_id"], owner_entity_id=roll.get("owner_entity_id"), roll_id=roll["id"],
            lot=roll.get("lot", ""), lot_id=roll.get("lot_id") or "",
            source_document=f"putaway:{old_bin or '-'}->{bin_id}",
            from_bin_id=old_bin or "", to_bin_id=bin_id, from_bin_code=old_code,
            to_bin_code=node["bin"].get("code", ""), reason=reason, actor=actor,
            source_doc_type=meta.get("source_doc_type") or "", source_doc_id=meta.get("source_doc_id") or "",
            adaptasi=bool(meta.get("adaptasi")), qty_rolls=meta.get("qty_rolls"),
            extra={"capacity_override": exc, "by": (actor or {}).get("name", "System")})
    finally:
        await pr.release_bin_lock(bin_id)
    return {"roll_id": roll["id"], "bin_id": bin_id, "bin_code": node["bin"].get("code", ""),
            "bin_path": node["path"], "from_bin": roll.get("bin_id"), "capacity_override": exc,
            "movement_id": mov.get("id")}


async def putaway_roll(roll_id: str, bin_id: str, actor_name: str = "System", *, actor: Optional[Dict[str, Any]] = None,
                       override: Optional[Dict[str, Any]] = None, seen_bin_id: Optional[str] = None) -> Dict[str, Any]:
    """Tempatkan/pindahkan roll ke bin dalam gudang yang sama (layar, scan, skrip).
    G3-C — `seen_bin_id` = rak roll waktu pengirim melihatnya: aksi HP yang lama tersimpan tanpa sinyal tidak memindahkan
    roll yang sementara itu sudah ditaruh orang lain di rak lain."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    wh = await db.warehouses.find_one({"id": roll["warehouse_id"]}, {"_id": 0})
    if not wh:
        raise HTTPException(status_code=404, detail="Gudang roll tidak ditemukan")
    node = pr.resolve_bin(wh, bin_id)
    if not node:
        raise HTTPException(status_code=400, detail="Rak tujuan tidak ada di gudang roll ini.")
    gerak = roll.get("active_movement") or {}
    if gerak.get("id"):   # GUDANG-2 — dulu hanya tombolnya yang mati di layar; servernya menerima
        raise HTTPException(status_code=409, detail=(
            f"{roll.get('roll_no') or 'Roll ini'} sedang dalam perpindahan {gerak.get('number') or ''}".rstrip()
            + ". Selesaikan atau batalkan dulu perpindahannya, baru ubah raknya."))
    kini = roll.get("bin_id") or ""
    if seen_bin_id is not None and kini not in (seen_bin_id, node["bin"]["id"]):
        letak = f"sekarang tercatat di rak {roll.get('bin_code') or kini}" if kini else "sekarang tidak tercatat di rak mana pun"
        raise HTTPException(status_code=409, detail={"code": "RAK_BERUBAH", "bin_id": kini, "bin_code": roll.get("bin_code") or "", "message": (
            f"{roll.get('roll_no') or 'Roll ini'} {letak}, berbeda dari yang tampil di layar Anda. Lihat dulu letaknya. Bila kainnya memang "
            f"Anda pegang, tekan Tetap taruh untuk memindahkannya ke rak {node['bin'].get('code') or ''}.")})
    return await place_roll(roll, wh, node, actor=actor or {"name": actor_name}, override=override,
                            cas={"status": roll.get("status"), "active_movement.id": {"$in": [None, ""]}})


async def menunggu_rak(roll: Dict[str, Any], order_id: str, why: str) -> None:
    """Roll yang bebas lagi dan sudah ada di gudangnya, tetapi belum di raknya: masuk daftar "belum ditaruh". Sekali saja per roll."""
    await db.inventory_rolls.update_one({"id": roll["id"], "status": "available", "return_to_rack": {"$exists": False}}, {"$set": {
        "bin_id": None, "bin_code": "", "return_to_rack": {"from_bin_id": roll.get("bin_id") or "", "order_id": order_id, "why": why, "at": now_iso()}}})


async def orphan_rolls(warehouse_id: str) -> List[Dict[str, Any]]:
    """Roll fisik yang alamat bin-nya tidak ada di master (masuk exception, tetap terhitung fisik)."""
    from services.roll_service import PHYSICAL_STATUS_TO_BUCKET
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0}) or {}
    known = [b["bin_id"] for b in flatten_bins(wh)]
    return await db.inventory_rolls.find(
        {"warehouse_id": warehouse_id, "bin_id": {"$nin": known + [None, ""], "$exists": True},
         "status": {"$in": list(PHYSICAL_STATUS_TO_BUCKET.keys())}},
        {"_id": 0, "id": 1, "roll_no": 1, "bin_id": 1, "unit": 1, "length_remaining": 1, "status": 1,
         "product_id": 1, "owner_entity_id": 1}).to_list(1000)


async def fix_orphan(roll_id: str, bin_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Koreksi alamat berjejak: ke bin valid (lewat evaluator) atau dikosongkan (kembali ke antrean)."""
    if len((reason or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Alasan koreksi alamat minimal 5 karakter.")
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    if bin_id:
        out = await putaway_roll(roll_id, bin_id, actor=actor)
    else:
        res = await db.inventory_rolls.update_one({"id": roll_id, "bin_id": roll.get("bin_id")}, {"$set": {"bin_id": None, "bin_code": "", "updated_at": now_iso()}})
        if not res.matched_count:   # orang lain baru saja menaruhnya di rak: jangan dikosongkan lagi
            raise HTTPException(status_code=409, detail=f"Alamat {roll.get('roll_no') or 'roll ini'} baru saja diubah orang lain. Muat ulang, lalu lihat letaknya sekarang.")
        out = {"roll_id": roll_id, "bin_id": None, "from_bin": roll.get("bin_id")}
    await db.location_corrections.insert_one({"id": new_id("locfix"), "roll_id": roll_id, "warehouse_id": roll["warehouse_id"],
                                              "from_bin": roll.get("bin_id"), "to_bin": bin_id or None, "reason": reason.strip(),
                                              "by": actor.get("name"), "at": now_iso()})
    return out
