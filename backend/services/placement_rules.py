"""P02 (IMP-22/24/25) — evaluator penempatan BERSAMA untuk semua jalur (putaway manual, scan
penerimaan, PA antar gedung, transfer) + resolver alamat modern/legacy + kapasitas roll + saran bin.

Keputusan pemilik (DEC-10, 2026-10-11):
- Kapasitas bin = JUMLAH ROLL (`capacity_rolls`). Kosong/0 = tanpa batas, utilisasi "belum diatur".
- Melebihi kapasitas = DITOLAK, kecuali supervisor gudang memberi pengecualian beralasan (tercatat).
- Roll QC/hold/rusak hanya ke area berfungsi `qc` (zona/lemari/tingkat/bin, diwarisi). In-transit,
  offsite, consumed selalu ditolak.
- Rules (kategori, grade, jenis kain) pada gudang/zona/lemari/tingkat/bin digabung AND; anak
  tidak bisa membuka larangan induk.
- Campur SKU/lot dalam satu bin BOLEH, kecuali node diberi aturan `single_sku` / `single_lot` (diwarisi).
- Saran bin: utamakan bin berisi SKU+lot sama, lalu SKU sama, lalu bin kosong, lalu sisanya.
- Struktur & kapasitas diubah oleh warehouse_admin, manager, admin.
- ATURAN-GUDANG (pemilik, 29 Des 2026) — gudang yang diatur menolak barang lain di SEMUA jalan masuk, lewat satu pintu:
  `tolak_bila_melanggar`. Bawaannya semua barang boleh; transit, penerimaan, dan inspeksi hanya disinggahi. Barang yang sudah
  ada di gudang, atau pulang ke gudang asalnya, tidak diusir.
- PREP-C (K-GDG-08, 8 Nov 2026) — aturan juga bisa membatasi ARTIKEL (`template_ids` → `products.template_id`) dan
  PT PEMILIK roll (`owner_entity_ids`); tetap AND dengan aturan lain di setiap lapis (gudang/zona/lemari/tingkat/bin).
  K-GDG-05 — `storage_form` (rak/petak lantai) per gedung/zona hanya informasi; arti bin & kapasitas tetap.
"""
import asyncio
import time
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Union

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from db import db
from core_utils import now_iso

PLACEABLE = {"available", "reserved", "committed", "picked", "packed", "hold", "wip", "quarantine", "blocked", "damaged"}
QC_STATUSES = {"quarantine", "hold", "blocked", "damaged"}
NODE_FUNCTIONS = {"storage", "qc", "staging", "return"}
#: Fungsi gudang yang hanya disinggahi barang: aturan simpannya tidak berlaku bagi barang yang baru datang ke sana.
DATANG: FrozenSet[str] = frozenset({"transit", "central_inbound", "staging", "inspection"})
#: Untuk barang retur, gudang Retur juga hanya disinggahi sampai barangnya diputus.
RETUR: FrozenSet[str] = DATANG | {"return"}
SIMPAN = frozenset({"storage", "material"})
DAFTAR_ATURAN = ("categories", "grades", "fabric_types", "template_ids", "owner_entity_ids")


def _norm(v: Any) -> str:
    return str(v or "").strip().lower()


def node_rules(node: Dict[str, Any]) -> Dict[str, Any]:
    r = (node or {}).get("rules") or {}
    return {"categories": [str(x).strip() for x in r.get("categories") or [] if str(x).strip()],
            "grades": [str(x).strip().upper() for x in r.get("grades") or [] if str(x).strip()],
            "fabric_types": [_norm(x) for x in r.get("fabric_types") or [] if _norm(x)],
            # PREP-C (K-GDG-08) — artikel (product_templates) & PT pemilik roll, digabung AND dengan aturan lain.
            "template_ids": [str(x).strip() for x in r.get("template_ids") or [] if str(x).strip()],
            "owner_entity_ids": [str(x).strip() for x in r.get("owner_entity_ids") or [] if str(x).strip()],
            "single_sku": bool(r.get("single_sku")), "single_lot": bool(r.get("single_lot"))}


def warehouse_rules(wh: Dict[str, Any]) -> Dict[str, Any]:
    """Rules level gudang. DEV-G02: semua daftar yang terisi berlaku (AND), apa pun `mode`-nya."""
    sr = wh.get("storage_rules") or {}
    if (sr.get("mode") or "none") == "none":
        return node_rules({})
    return node_rules({"rules": sr})


def belum_diisi(wh: Dict[str, Any]) -> bool:
    """Data lama: aturannya dipilih tetapi daftarnya kosong, jadi gudang ini menerima semua barang."""
    return ((wh.get("storage_rules") or {}).get("mode") or "none") != "none" and not beraturan(wh)


def beraturan(wh: Dict[str, Any]) -> bool:
    """Gudang ini membatasi barangnya: ada daftar yang terisi. Aturan yang dipilih tetapi kosong = menerima semua."""
    return any(warehouse_rules(wh)[k] for k in DAFTAR_ATURAN)


def hanya_disinggahi(wh: Dict[str, Any]) -> bool:
    """Gudang transit, penerimaan, atau inspeksi yang tidak dipakai menyimpan."""
    fungsi = set(wh.get("roles") or [])
    return bool(fungsi & DATANG) and not fungsi & (SIMPAN | {"return"})


def sebut_gudang(wh: Dict[str, Any]) -> str:
    nama = str(wh.get("name") or wh.get("code") or "").strip()
    return nama if any(x in nama.lower() for x in ("gudang", "gedung")) else f"Gudang {nama}".strip()


async def is_supervisor(actor: Optional[Dict[str, Any]]) -> bool:
    """PR-T2 — wewenang supervisor gudang = izin `wms.approve` (dulu nama peran Admin Gudang/Manajer/Admin)."""
    from dependencies import has_permission
    return await has_permission(actor or {}, "wms", "approve")


async def assert_supervisor(actor: Optional[Dict[str, Any]], action: str) -> None:
    if not await is_supervisor(actor):
        raise HTTPException(status_code=403, detail=(
            f"Anda belum punya akses untuk {action}. Minta Admin menambahkan akses 'Operasi Gudang (WMS)'."))


def flatten_nodes(wh: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Semua bin + rantai node induknya (zona → lemari/rak → tingkat → bin). Legacy rack.bins = tanpa tingkat."""
    out = []
    for z in wh.get("zones") or []:
        for rk in z.get("racks") or []:
            levels = rk.get("levels")
            groups = [(lv, lv.get("bins") or []) for lv in levels] if levels else [(None, rk.get("bins") or [])]
            for lv, bins in groups:
                for b in bins:
                    chain = [n for n in (z, rk, lv, b) if n is not None]
                    path = " / ".join(str(n.get("name") or n.get("code") or "") for n in chain)
                    out.append({"bin": b, "chain": chain, "zone": z, "rack": rk, "level": lv, "path": path})
    return out


def resolve_bin(wh: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
    """Satu resolver alamat (id atau kode/label, tanpa beda besar-kecil) untuk format lama & baru (DEV-F01)."""
    key = _norm(ref)
    if not key:
        return None
    for n in flatten_nodes(wh):
        b = n["bin"]
        if _norm(b.get("id")) == key or _norm(b.get("code")) == key:
            return n
    return None


def effective(wh: Dict[str, Any], node: Dict[str, Any]) -> Dict[str, Any]:
    wr = warehouse_rules(wh)
    layers = [(sebut_gudang(wh), wr)]
    func, single_sku, single_lot = "storage", wr["single_sku"], wr["single_lot"]
    for n in node["chain"]:
        r = node_rules(n)
        layers.append((n.get("name") or n.get("code") or "", r))
        single_sku, single_lot = single_sku or r["single_sku"], single_lot or r["single_lot"]
        if _norm(n.get("function")) in NODE_FUNCTIONS:
            func = _norm(n.get("function"))
    cap = int((node["bin"].get("capacity_rolls") or 0) or 0)
    # PREP-C (K-GDG-05) — bentuk simpan: zona > gedung > bawaan rak. Informasi saja: arti & kapasitas bin tetap.
    form = _norm((node.get("zone") or {}).get("storage_form")) or _norm(wh.get("storage_form")) or "rack"
    return {"layers": layers, "function": func, "capacity_rolls": cap if cap > 0 else None,
            "single_sku": single_sku or single_lot, "single_lot": single_lot, "storage_form": form}


def effective_view(wh: Dict[str, Any], node: Dict[str, Any]) -> Dict[str, Any]:
    """Rules efektif untuk UI (gabungan semua lapisan, tanpa efek samping)."""
    eff = effective(wh, node)
    return {"function": eff["function"], "capacity_rolls": eff["capacity_rolls"],
            "single_sku": eff["single_sku"], "single_lot": eff["single_lot"], "storage_form": eff["storage_form"],
            "layers": [{"label": lbl, **{k: v for k, v in r.items() if v}} for lbl, r in eff["layers"]
                       if any(r.values())]}


def _jenis(fab: str) -> str:
    import domain_registry as dr
    return dr.label_of("fabric_type", fab) or fab or "belum diisi"


def _attr_violations(layers, product: Dict[str, Any], grade: str, owner: str = "",
                     owner_label: str = "") -> List[str]:
    cat, fab, g = str(product.get("category") or ""), _norm(product.get("fabric_type")), (grade or "A").upper()
    tpl = str(product.get("template_id") or "")
    out = []
    for label, r in layers:
        if r["categories"] and cat not in r["categories"]:
            out.append(f"Kategori '{cat or '—'}' tidak diizinkan di {label} (hanya {', '.join(r['categories'])}).")
        if r["grades"] and g not in r["grades"]:
            out.append(f"Grade '{g}' tidak diizinkan di {label} (hanya grade {', '.join(r['grades'])}).")
        if r["fabric_types"] and fab not in r["fabric_types"]:
            out.append(f"Jenis kain '{_jenis(fab)}' tidak diizinkan di {label} (hanya {', '.join(_jenis(f) for f in r['fabric_types'])}).")
        if r.get("template_ids") and tpl not in r["template_ids"]:
            what = product.get("name") or product.get("sku") or "produk ini"
            out.append(f"Artikel {what} tidak termasuk artikel yang diizinkan di {label}.")
        if r.get("owner_entity_ids") and (owner or "") not in r["owner_entity_ids"]:
            out.append(f"Barang milik {owner_label or owner or '—'} tidak diizinkan di {label} (khusus PT lain).")
    return out


async def _owner_label(owner: str) -> str:
    if not owner:
        return ""
    ent = await db.business_entities.find_one({"id": owner}, {"_id": 0, "short_name": 1, "name": 1}) or {}
    return ent.get("short_name") or ent.get("name") or owner


def _needs_owner_label(wh: Dict[str, Any]) -> bool:
    if warehouse_rules(wh).get("owner_entity_ids"):
        return True
    return any(node_rules(n).get("owner_entity_ids") for x in flatten_nodes(wh) for n in x["chain"])


def is_held(roll: Dict[str, Any]) -> bool:
    return bool(((roll.get("inspection") or {}).get("hold") or {}).get("held")) or roll.get("status") in QC_STATUSES


def status_violation(roll: Dict[str, Any], extra_ok: tuple = ()) -> Optional[str]:
    st = roll.get("status") or ""
    if st in PLACEABLE or st in extra_ok:
        return None
    if st.startswith("in_transit"):
        return f"Roll {roll.get('roll_no', '')} masih dalam perjalanan ({st}) — terima dulu di gudang tujuan."
    return f"Roll {roll.get('roll_no', '')} berstatus {st or '—'} (bukan stok fisik di gudang) — tidak bisa ditempatkan."


async def warehouse_violations(wh: Dict[str, Any], roll: Dict[str, Any], product: Dict[str, Any],
                               *, attrs: Optional[bool] = None) -> List[str]:
    """Level gudang (dipakai PA & transfer): owner shared/dedicated + rules gudang (DEV-F05, DEV-G04).
    `attrs=False` (PREP-C, PA ke gedung INSPEKSI) — hanya izin pakai gudang; aturan simpan (kategori/grade/…)
    tidak berlaku untuk roll yang singgah diperiksa, bukan disimpan. Bawaannya berlaku, kecuali gudangnya `hanya_disinggahi`."""
    from services.warehouse_scope_service import is_usable
    out = []
    owner = roll.get("owner_entity_id")
    if owner and not is_usable(wh, owner):
        # Audit UI tahap 2 — nama badan usaha, bukan id mentah ("ent_kanda") & tanpa istilah "(dedicated)".
        ent = await db.business_entities.find_one({"id": owner}, {"_id": 0, "short_name": 1, "name": 1}) or {}
        owner_name = ent.get("short_name") or ent.get("name") or owner
        out.append(f"Gudang {wh.get('name', '')} khusus untuk badan usaha lain — barang milik {owner_name} tidak boleh masuk.")
    if attrs or (attrs is None and not hanya_disinggahi(wh)):
        out += await aturan_dilanggar(wh, roll, product)
    return out


async def aturan_dilanggar(wh: Dict[str, Any], roll: Dict[str, Any], product: Dict[str, Any], *, mutu: bool = True) -> List[str]:
    """Aturan barang gudang ini yang dilanggar satu roll, [] = boleh. `mutu=False` = gradenya belum dihitung, jadi tidak dinilai."""
    wr = warehouse_rules(wh) if mutu else {**warehouse_rules(wh), "grades": []}
    owner = roll.get("owner_entity_id") or ""
    return _attr_violations([(sebut_gudang(wh), wr)], product, roll.get("grade", "A"), owner,
                            await _owner_label(owner) if wr["owner_entity_ids"] else "")


# ─── ATURAN-GUDANG: satu pintu penolakan untuk semua jalan masuk ───────────────────────────────────────────
_GUDANG = {"_id": 0, "id": 1, "name": 1, "code": 1, "site_id": 1, "roles": 1, "storage_rules": 1, "sharing_mode": 1, "entity_ids": 1}


async def _barang_terlarang(wh: Dict[str, Any], barang: List[Dict[str, Any]], produk: Dict[str, Dict[str, Any]],
                            singgah: FrozenSet[str], mutu: bool) -> List[tuple]:
    fungsi = set(wh.get("roles") or [])
    if not beraturan(wh) or hanya_disinggahi(wh):
        return []
    lewat = bool(singgah & fungsi)
    if lewat and (singgah == RETUR or not fungsi & SIMPAN):
        return []
    out = []
    for b in barang:
        if b.get("gudang_asal") == wh["id"]:   # pulang ke gudang asalnya: tidak diusir
            continue
        sebab = await aturan_dilanggar(wh, b, produk.get(b["product_id"]) or {}, mutu=mutu)
        # Penerimaan sekaligus gudang simpan (satu gedung): barangnya boleh singgah selama ada gudang simpan lain di lokasi itu yang menerimanya
        if sebab and not (lewat and await _gudang_lain(wh, [b], produk, frozenset(), mutu)):
            out.append((b, sebab[0]))
    return out


async def sebab_ditolak(wh: Union[str, Dict[str, Any], None], barang: Iterable[Dict[str, Any]], *,
                        singgah: FrozenSet[str] = frozenset(), mutu: bool = True, saran: str = "") -> str:
    """Kalimat kenapa gudang ini tidak menerima `barang`, "" = boleh. Tidak menulis apa pun; dipakai juga untuk peringatan dini.

    `barang` = [{product_id, grade, owner_entity_id, gudang_asal}] (isi secukupnya). `singgah` = fungsi gudang yang hanya disinggahi untuk pekerjaan ini
    (`DATANG` barang datang, `RETUR` barang retur, kosong = barangnya disimpan). `saran` = kalimat cara mengganti gudangnya di dokumen itu."""
    wid = wh if isinstance(wh, str) else (wh or {}).get("id")
    w = await db.warehouses.find_one({"id": wid or ""}, _GUDANG) if wid else None
    if not w or not beraturan(w):
        return ""
    beda = {(b.get("product_id") or "", str(b.get("grade") or "A").upper(), b.get("owner_entity_id") or "", b.get("gudang_asal") or ""): b for b in barang}
    isi = [{"product_id": p, "grade": g, "owner_entity_id": o, "gudang_asal": a} for p, g, o, a in beda if p]
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": sorted({b["product_id"] for b in isi})}}, {
        "_id": 0, "id": 1, "name": 1, "sku": 1, "category": 1, "fabric_type": 1, "template_id": 1})}
    langgar = await _barang_terlarang(w, isi, produk, singgah, mutu)
    if not langgar:
        return ""
    nama = list(dict.fromkeys((produk.get(b["product_id"]) or {}).get("name") or "Barang ini" for b, _ in langgar))
    lain = await _gudang_lain(w, [b for b, _ in langgar], produk, singgah, mutu)
    tujuan = (f"Yang menerimanya di lokasi yang sama: {', '.join(lain)}. {saran}" if lain else
              f"Belum ada gudang lain di lokasi ini yang menerimanya. {saran} Atau minta Admin Gudang mengubah barang yang boleh disimpan di Data Gudang.")
    return f"{', '.join(nama[:3])}{f' dan {len(nama) - 3} barang lain' if len(nama) > 3 else ''} tidak bisa masuk {sebut_gudang(w)}. {langgar[0][1]} {tujuan}".strip()


async def _gudang_lain(wh: Dict[str, Any], barang: List[Dict[str, Any]], produk: Dict[str, Dict[str, Any]], singgah: FrozenSet[str], mutu: bool) -> List[str]:
    from services.warehouse_scope_service import is_usable
    if not wh.get("site_id"):
        return []
    out = []
    async for w in db.warehouses.find({"site_id": wh["site_id"], "id": {"$ne": wh["id"]}, "active": {"$ne": False}, "is_test": {"$ne": True}}, _GUDANG).sort("code", 1):
        fungsi = set(w.get("roles") or [])
        cocok = fungsi & (SIMPAN | singgah) and all(is_usable(w, b["owner_entity_id"]) for b in barang)
        if cocok and not await _barang_terlarang(w, barang, produk, singgah, mutu):
            out.append(sebut_gudang(w))
    return out[:4]


async def tolak_bila_melanggar(wh: Union[str, Dict[str, Any], None], barang: Iterable[Dict[str, Any]], **cara: Any) -> None:
    """SATU pintu: dipanggil sebelum apa pun ditulis oleh setiap pekerjaan yang membawa barang masuk ke sebuah gudang (penjaga
    `verify_aturan_gudang.py`). Ditolak dengan nama gudang, barangnya, dan gudang lain yang menerimanya. Isiannya lihat `sebab_ditolak`."""
    sebab = await sebab_ditolak(wh, barang, **cara)
    if sebab:
        raise galat(sebab)


def galat(sebab: str) -> HTTPException:
    return HTTPException(status_code=400, detail={"code": "GUDANG_MENOLAK_BARANG", "message": sebab})


async def di_luar_aturan(wh: Dict[str, Any]) -> int:
    """Banyak roll yang sudah ada di gudang ini tetapi tidak sesuai aturannya. Hanya dilaporkan: barangnya tidak diusir."""
    if not beraturan(wh) or hanya_disinggahi(wh):
        return 0
    kel = [g async for g in db.inventory_rolls.aggregate([
        {"$match": {"warehouse_id": wh["id"], "status": {"$in": sorted(PLACEABLE)}, "length_remaining": {"$gt": 0}}},
        {"$group": {"_id": {"product_id": "$product_id", "grade": "$grade", "owner_entity_id": "$owner_entity_id"}, "n": {"$sum": 1}}}])]
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": sorted({g["_id"].get("product_id") or "" for g in kel})}}, {
        "_id": 0, "id": 1, "category": 1, "fabric_type": 1, "template_id": 1})}
    return sum([g["n"] for g in kel if await aturan_dilanggar(wh, g["_id"], produk.get(g["_id"].get("product_id")) or {})])


async def bin_contents(warehouse_id: str, bin_ids: Optional[List[str]] = None, exclude_roll: str = "") -> Dict[str, Dict[str, Any]]:
    """Isi fisik per bin (SEMUA owner): jumlah roll + set SKU & (SKU, lot). Satu query untuk banyak bin."""
    q: Dict[str, Any] = {"warehouse_id": warehouse_id, "status": {"$in": sorted(PLACEABLE)},
                         "length_remaining": {"$gt": 0}, "bin_id": {"$in": bin_ids} if bin_ids else {"$nin": [None, ""]}}
    if exclude_roll:
        q["id"] = {"$ne": exclude_roll}
    out: Dict[str, Dict[str, Any]] = {}
    async for r in db.inventory_rolls.find(q, {"_id": 0, "bin_id": 1, "product_id": 1, "lot": 1}):
        c = out.setdefault(r["bin_id"], {"count": 0, "products": set(), "lots": set()})
        c["count"] += 1
        c["products"].add(r.get("product_id"))
        c["lots"].add((r.get("product_id"), r.get("lot") or ""))
    return out


EMPTY = {"count": 0, "products": set(), "lots": set()}


def evaluate_pure(wh: Dict[str, Any], node: Dict[str, Any], roll: Dict[str, Any], product: Dict[str, Any],
                  wh_blocks: List[str], contents: Dict[str, Any], extra_status_ok: tuple = (),
                  owner_label: str = "") -> Dict[str, Any]:
    """Inti evaluasi (tanpa I/O) — SAMA untuk saran dan aksi akhir."""
    eff = effective(wh, node)
    blocks: List[str] = []
    sv = status_violation(roll, extra_status_ok)
    if sv:
        blocks.append(sv)
    if roll.get("warehouse_id") and roll["warehouse_id"] != wh.get("id"):
        blocks.append("Rak tujuannya di gudang lain. Pindahkan dulu rollnya lewat Pindah Gudang.")
    blocks += wh_blocks
    blocks += _attr_violations(eff["layers"][1:], product, roll.get("grade", "A"),
                               roll.get("owner_entity_id") or "", owner_label)
    if is_held(roll) and eff["function"] != "qc":
        blocks.append(f"Roll {roll.get('roll_no', '')} masih menunggu pemeriksa mutu atau ditahan. Taruh di rak khusus pemeriksaan.")
    pid, lot = roll.get("product_id"), roll.get("lot") or ""
    if eff["single_sku"] and contents["products"] - {pid}:
        blocks.append(f"Rak {node['bin'].get('code', '')} khusus satu barang dan sudah berisi barang lain.")
    elif eff["single_lot"] and contents["lots"] - {(pid, lot)}:
        blocks.append(f"Rak {node['bin'].get('code', '')} khusus satu lot dan sudah berisi lot lain.")
    cap, count = eff["capacity_rolls"], contents["count"]
    over = cap is not None and count + 1 > cap
    return {"ok": not blocks and not over, "blocks": blocks, "function": eff["function"], "path": node["path"],
            "capacity": {"limit": cap, "count": count, "over": over},
            "same_lot": (pid, lot) in contents["lots"], "same_sku": pid in contents["products"]}


async def evaluate(wh: Dict[str, Any], node: Dict[str, Any], roll: Dict[str, Any], product: Dict[str, Any],
                   *, extra_status_ok: tuple = ()) -> Dict[str, Any]:
    """Hasil: {ok, blocks[], capacity:{limit,count,over}, function, path}. Tanpa efek samping."""
    bid = node["bin"]["id"]
    contents = (await bin_contents(wh["id"], [bid], exclude_roll=roll.get("id", ""))).get(bid, EMPTY)
    label = await _owner_label(roll.get("owner_entity_id") or "") if _needs_owner_label(wh) else ""
    return evaluate_pure(wh, node, roll, product, await warehouse_violations(wh, roll, product), contents,
                         extra_status_ok, label)


async def recommend(wh: Dict[str, Any], roll: Dict[str, Any], product: Dict[str, Any], limit: int = 8,
                    extra_status_ok: tuple = ()) -> Dict[str, Any]:
    """Saran bin VALID (lolos evaluator yang sama). Urutan: SKU+lot sama → SKU sama → kosong → lainnya."""
    nodes = flatten_nodes(wh)
    contents = await bin_contents(wh["id"], exclude_roll=roll.get("id", ""))
    wh_blocks = await warehouse_violations(wh, roll, product)
    label = await _owner_label(roll.get("owner_entity_id") or "") if _needs_owner_label(wh) else ""
    rows, rejected = [], 0
    for n in nodes:
        c = contents.get(n["bin"]["id"], EMPTY)
        res = evaluate_pure(wh, n, roll, product, wh_blocks, c, extra_status_ok, label)
        if not res["ok"]:
            rejected += 1
            continue
        tier = 0 if res["same_lot"] else 1 if res["same_sku"] else 2 if c["count"] == 0 else 3
        cap = res["capacity"]["limit"]
        rows.append({"bin_id": n["bin"]["id"], "bin_code": n["bin"].get("code", ""), "path": n["path"],
                     "function": res["function"], "tier": tier,
                     "reason": ["Berisi barang dan lot yang sama", "Berisi barang yang sama", "Masih kosong", "Masih ada tempat"][tier],
                     "roll_count": c["count"], "capacity_rolls": cap,
                     "free_rolls": (cap - c["count"]) if cap else None})
    # Rak pemeriksaan, retur, dan singgah selalu terakhir (GUDANG-2): dulu bisa menjadi saran pertama untuk roll biasa. Roll yang ditahan memang hanya boleh ke sana.
    rows.sort(key=lambda r: (r["function"] not in ("", "storage"), r["tier"], -(r["free_rolls"] if r["free_rolls"] is not None else 10 ** 6), r["bin_code"]))
    return {"suggestions": rows[:limit], "valid_count": len(rows), "rejected_count": rejected,
            "warehouse_blocks": wh_blocks}


# ─── Kunci per bin (MongoDB standalone tanpa transaksi) — cegah dua petugas melewati kapasitas ───
#: Lama menunggu bin yang sedang dipakai orang lain sebelum menyerah (detik). Satu taruhan selesai dalam puluhan milidetik.
TUNGGU_BIN = 2.0


async def acquire_bin_lock(bin_id: str, holder: str) -> None:
    batas = time.time() + TUNGGU_BIN
    while True:
        now = time.time()
        await db.bin_locks.delete_many({"bin_id": bin_id, "expires": {"$lt": now}})
        try:
            await db.bin_locks.insert_one({"_id": f"lock:{bin_id}", "bin_id": bin_id, "holder": holder,
                                           "expires": now + 15, "at": now_iso()})
            return
        except DuplicateKeyError:
            if now >= batas:
                raise HTTPException(status_code=409, detail="Rak ini sedang diisi petugas lain. Coba lagi beberapa detik lagi.")
        await asyncio.sleep(0.1)


async def release_bin_lock(bin_id: str) -> None:
    await db.bin_locks.delete_one({"_id": f"lock:{bin_id}"})


async def check_override(actor: Optional[Dict[str, Any]], override: Optional[Dict[str, Any]],
                         res: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kapasitas lebih → wajib pengecualian supervisor ber-alasan. Blok lain tidak bisa dikecualikan."""
    if res["blocks"]:
        raise HTTPException(status_code=400, detail=" | ".join(res["blocks"][:5]))
    if not res["capacity"]["over"]:
        return None
    reason = str((override or {}).get("reason") or "").strip()
    c = res["capacity"]
    if not reason:
        raise HTTPException(status_code=409, detail={
            "code": "BIN_CAPACITY_FULL", "limit": c["limit"], "count": c["count"],
            "message": f"Rak ini penuh: {c['count']} dari {c['limit']} roll. Pilih rak lain, atau minta Admin Gudang menaruhnya dengan alasan."})
    if not await is_supervisor(actor):
        raise HTTPException(status_code=403, detail=(
            "Pengecualian kapasitas hanya oleh supervisor gudang (akses 'Setujui' Operasi Gudang, bawaan Admin Gudang, "
            "Manajer, Admin)."))
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Alasan pengecualian kapasitas minimal 5 karakter.")
    return {"by": actor.get("name"), "by_id": actor.get("id"), "reason": reason, "at": now_iso(),
            "limit": c["limit"], "count": c["count"]}
