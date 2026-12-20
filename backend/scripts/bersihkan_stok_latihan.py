"""P6 (mode adaptasi inventory, keputusan A-2) — pembersihan stok LATIHAN: roll `acquired.via == "initial"`.

Dua mode, bawaannya hanya membaca:

  python backend/scripts/bersihkan_stok_latihan.py --cek --keluaran DIR
      Menulis `laporan.json`, `laporan.md`, dan `daftar_usulan.json` (usulan daftar hapus) ke DIR. TIDAK menulis ke
      database sama sekali.

  python backend/scripts/bersihkan_stok_latihan.py --terapkan --daftar FILE.json --backup-ok [--keluaran DIR]
      Hanya menghapus roll yang (a) tercantum di daftar dan (b) masih lolos pemeriksaan "tidak dirujuk" saat dijalankan,
      beserta mutasi `initial_stock`-nya, tag RFID yang menunjuk roll itu, dan lot yang jadi kosong. Saldo segmen dihitung
      ulang lewat `roll_service.rebuild_balance`, lalu satu entri audit. Aman diulang (roll yang sudah hilang dilewati).
      WAJIB sesudah `deploy/backup.sh` — tanda `--backup-ok` adalah pernyataan itu. Hanya atas perintah pemilik.

Berkas daftar: `{"roll_ids": ["roll_…", …], "gudang_ids": ["wh_…", …]}` (salah satu atau keduanya; `gudang_ids` = semua
roll yang layak dihapus di gudang itu).

Roll yang TIDAK pernah dihapus (dijaga / dirujuk):
  * semua roll yang bukan `initial` (termasuk 48 `initial_registration`);
  * roll `initial` yang berstatus selain `available`, punya `reserved_ref`/cadangan/perpindahan aktif, panjangnya berubah,
    punya mutasi selain `initial_stock`, atau ID-nya muncul di dokumen mana pun (SO, PO/GRN, TRF, PA, antar-PT, makloon,
    retur, BS, job cetak, registrasi, …). Pemeriksaan dokumen bersifat umum: SEMUA koleksi dipindai untuk teks yang persis
    sama dengan ID roll, kecuali koleksi turunan/log (`KOLEKSI_DILEWATI`) — jadi tidak bergantung pada nama bidang.
Produk master tidak disentuh.
"""
import argparse
import asyncio
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db import db  # noqa: E402

VIA_LATIHAN = "initial"
MUTASI_LATIHAN = "initial_stock"
# Koleksi yang BUKAN dokumen rujukan: roll/mutasi/saldo/lot sendiri, tag (ikut dihapus), serta log/turunan harian.
KOLEKSI_DILEWATI = {
    "inventory_rolls", "inventory_movements", "inventory_balances", "inventory_lots", "rfid_tags",
    "audit_logs", "notifications", "sys_scheduler_runs", "sys_wa_outbox", "idempotency_keys", "login_attempts",
    "rfid_v2_retention_runs",
}
AWALAN_DILEWATI = ("fact_", "ai_")
MAKS_RUJUKAN_PER_ROLL = 5
CHUNK = 1000
LABEL_DOK = ("number", "doc_number", "so_number", "po_number", "code", "name", "no")


def _dilewati(nama: str) -> bool:
    return nama in KOLEKSI_DILEWATI or nama.startswith(AWALAN_DILEWATI) or nama.startswith("system.")


def _potong(daftar: List[str], n: int = CHUNK) -> Iterable[List[str]]:
    for i in range(0, len(daftar), n):
        yield daftar[i:i + n]


def _cari_teks(nilai: Any, sasaran: Set[str], jalur: str, temu: Dict[str, str]) -> None:
    """Telusuri dokumen; catat (ID roll → jalur bidang pertama) untuk setiap teks yang persis sama dengan ID roll."""
    if isinstance(nilai, str):
        if nilai in sasaran and nilai not in temu:
            temu[nilai] = jalur
    elif isinstance(nilai, dict):
        for k, v in nilai.items():
            if isinstance(k, str) and k in sasaran and k not in temu:   # ID roll sebagai KUNCI dict
                temu[k] = f"{jalur}.<kunci>" if jalur else "<kunci>"
            _cari_teks(v, sasaran, f"{jalur}.{k}" if jalur else str(k), temu)
    elif isinstance(nilai, (list, tuple)):
        for v in nilai:
            _cari_teks(v, sasaran, f"{jalur}[]", temu)


async def _rujukan_dokumen(sasaran: Set[str]) -> Dict[str, List[Dict[str, str]]]:
    """ID roll → daftar rujukan {koleksi, dokumen_id, nomor, bidang}. Hanya membaca."""
    hasil: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    if not sasaran:
        return hasil
    for nama in sorted(await db.list_collection_names()):
        if _dilewati(nama):
            continue
        async for dok in db[nama].find({}, {"_id": 0}):
            temu: Dict[str, str] = {}
            _cari_teks(dok, sasaran, "", temu)
            if not temu:
                continue
            nomor = next((str(dok[k]) for k in LABEL_DOK if dok.get(k) and isinstance(dok.get(k), (str, int))), "")
            for rid, jalur in temu.items():
                if len(hasil[rid]) < MAKS_RUJUKAN_PER_ROLL:
                    hasil[rid].append({"koleksi": nama, "dokumen_id": str(dok.get("id", "")), "nomor": nomor,
                                       "bidang": jalur})
    return hasil


async def analisis() -> Dict[str, Any]:
    """Baca (tanpa menulis) lalu pilah roll: layak_hapus / dirujuk / dijaga. Mengembalikan struktur kerja + ringkasan."""
    proj = {"_id": 0, "id": 1, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, "lot_id": 1, "status": 1,
            "length_remaining": 1, "length_initial": 1, "unit": 1, "reserved_ref": 1, "acquired.via": 1,
            "active_movement": 1, "length_reserved": 1, "length_reservations": 1, "rfid_tag_id": 1, "roll_no": 1}
    rolls: List[Dict[str, Any]] = [r async for r in db.inventory_rolls.find({}, proj, batch_size=5000)]
    latihan = [r for r in rolls if (r.get("acquired") or {}).get("via") == VIA_LATIHAN]
    dijaga = [r for r in rolls if (r.get("acquired") or {}).get("via") != VIA_LATIHAN]
    ids_latihan = {r["id"] for r in latihan}

    mutasi: Dict[str, Counter] = defaultdict(Counter)
    async for m in db.inventory_movements.find({"roll_id": {"$in": list(ids_latihan)}} if len(ids_latihan) < 2000 else {},
                                               {"_id": 0, "roll_id": 1, "movement_type": 1}, batch_size=5000):
        if m.get("roll_id") in ids_latihan:
            mutasi[m["roll_id"]][m.get("movement_type") or ""] += 1
    tag: Counter = Counter()
    async for t in db.rfid_tags.find({}, {"_id": 0, "roll_id": 1}, batch_size=5000):
        if t.get("roll_id") in ids_latihan:
            tag[t["roll_id"]] += 1
    rujukan = await _rujukan_dokumen(ids_latihan)

    layak: List[Dict[str, Any]] = []
    dirujuk: List[Dict[str, Any]] = []
    for r in latihan:
        alasan: List[str] = []
        if r.get("status") != "available":
            alasan.append(f"status:{r.get('status')}")
        if r.get("reserved_ref"):
            alasan.append("reserved_ref")
        if float(r.get("length_reserved") or 0) > 0 or r.get("length_reservations"):
            alasan.append("cadangan_panjang")
        if (r.get("active_movement") or {}).get("id"):
            alasan.append("perpindahan_aktif")
        if abs(float(r.get("length_remaining") or 0) - float(r.get("length_initial") or 0)) > 1e-9:
            alasan.append("panjang_berubah")
        lain = sorted(k for k in mutasi.get(r["id"], {}) if k != MUTASI_LATIHAN)
        if lain:
            alasan.append("mutasi_lain:" + ",".join(lain))
        if rujukan.get(r["id"]):
            alasan.append("dokumen")
        if alasan:
            dirujuk.append({**r, "alasan": alasan, "rujukan": rujukan.get(r["id"], [])})
        else:
            layak.append(r)

    # Lot yang akan kosong: semua roll lot itu ada di himpunan hapus.
    per_lot_total: Counter = Counter(r.get("lot_id") for r in rolls if r.get("lot_id"))
    per_lot_hapus: Counter = Counter(r.get("lot_id") for r in layak if r.get("lot_id"))
    lot_kosong = sorted(l for l, n in per_lot_hapus.items() if per_lot_total[l] == n)
    return {"rolls": rolls, "latihan": latihan, "dijaga": dijaga, "layak": layak, "dirujuk": dirujuk,
            "mutasi": mutasi, "tag": tag, "lot_kosong": lot_kosong}


def _kelompok(daftar: List[Dict[str, Any]], mutasi: Dict[str, Counter], tag: Counter, lot_kosong: Set[str],
              kunci) -> List[Dict[str, Any]]:
    out: Dict[Any, Dict[str, Any]] = {}
    lot_per: Dict[Any, Set[str]] = defaultdict(set)
    for r in daftar:
        k = kunci(r)
        g = out.setdefault(k, {"roll": 0, "qty_per_satuan": defaultdict(float), "mutasi": 0, "tag": 0, "lot_kosong": 0})
        g["roll"] += 1
        g["qty_per_satuan"][r.get("unit") or "?"] += float(r.get("length_remaining") or 0)
        g["mutasi"] += sum(mutasi.get(r["id"], {}).values())
        g["tag"] += tag.get(r["id"], 0)
        if r.get("lot_id") in lot_kosong:
            lot_per[k].add(r["lot_id"])
    for k, g in out.items():
        g["lot_kosong"] = len(lot_per[k])
        g["qty_per_satuan"] = {u: round(q, 2) for u, q in g["qty_per_satuan"].items()}
    return [{"kunci": list(k) if isinstance(k, tuple) else k, **g} for k, g in sorted(out.items(), key=lambda x: str(x[0]))]


BIDANG_SALDO = ("available_qty", "on_hand_qty", "roll_count", "on_hand_roll_count")


def _angka(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _isi_saldo(g: Dict[str, Any], bal: Optional[Dict[str, Any]], unit_beda: bool) -> None:
    """Saldo `inventory_balances` segmen ini sekarang, dan PERKIRAAN sesudah roll layak-hapus lenyap (saldo − Σ roll
    layak, yang semuanya `available`). Perkiraan memakai satuan roll apa adanya; `perkiraan_tak_pasti` bila satuan roll
    ≠ satuan dasar produk (saldo sebenarnya dihitung `rebuild_balance` dengan konversi)."""
    now = {k: _angka((bal or {}).get(k)) for k in BIDANG_SALDO}
    qty = sum(g["qty_per_satuan"].values())
    g["saldo_sekarang"] = {k: round(v, 2) for k, v in now.items()}
    g["saldo_sesudah_perkiraan"] = {
        "available_qty": round(now["available_qty"] - qty, 2), "on_hand_qty": round(now["on_hand_qty"] - qty, 2),
        "roll_count": int(now["roll_count"] - g["roll"]), "on_hand_roll_count": int(now["on_hand_roll_count"] - g["roll"])}
    g["ada_saldo"] = bal is not None
    g["perkiraan_tak_pasti"] = bool(unit_beda)


def _jumlah_saldo(g: Dict[str, Any], anak: List[Dict[str, Any]]) -> None:
    for kunci in ("saldo_sekarang", "saldo_sesudah_perkiraan"):
        g[kunci] = {k: round(sum(a[kunci][k] for a in anak), 2) for k in BIDANG_SALDO}
    g["perkiraan_tak_pasti"] = any(a["perkiraan_tak_pasti"] for a in anak)


async def _ringkasan_jurnal() -> List[Dict[str, Any]]:
    """Informasi untuk spec §9: jurnal per PT dan source_type (apa adanya; penentuan mana yang latihan = keputusan pemilik)."""
    g: Dict[Any, Dict[str, Any]] = {}
    async for j in db.journal_entries.find({"status": {"$ne": "void"}},
                                           {"_id": 0, "entity_id": 1, "source_type": 1, "total_debit": 1, "created_by": 1}):
        k = (j.get("entity_id") or "", j.get("source_type") or "")
        a = g.setdefault(k, {"entity_id": k[0], "source_type": k[1], "jumlah": 0, "total_debit": 0.0,
                             "dibuat_oleh": Counter()})
        a["jumlah"] += 1
        a["total_debit"] += float(j.get("total_debit") or 0)
        a["dibuat_oleh"][j.get("created_by") or ""] += 1
    return [{**a, "total_debit": round(a["total_debit"], 2), "dibuat_oleh": dict(a["dibuat_oleh"])}
            for _, a in sorted(g.items())]


async def _nama(koleksi: str, kolom_nama: Iterable[str]) -> Dict[str, str]:
    out = {}
    async for d in db[koleksi].find({}, {"_id": 0, "id": 1, "code": 1, "name": 1, "short_name": 1, "doc_prefix": 1}):
        out[d["id"]] = next((str(d[k]) for k in kolom_nama if d.get(k)), d["id"])
    return out


async def cek() -> Dict[str, Any]:
    """Susun laporan (struktur JSON). Hanya membaca."""
    a = await analisis()
    gudang = await _nama("warehouses", ("name", "code"))
    pt = await _nama("business_entities", ("short_name", "name", "doc_prefix"))
    produk = await _nama("products", ("name", "sku"))
    lot_kosong = set(a["lot_kosong"])
    layak, dirujuk, dijaga = a["layak"], a["dirujuk"], a["dijaga"]

    def seg_gudang(r): return (r.get("warehouse_id") or "", r.get("owner_entity_id") or "")
    def seg_produk(r): return (r.get("warehouse_id") or "", r.get("owner_entity_id") or "", r.get("product_id") or "")

    per_gudang_pt = _kelompok(layak, a["mutasi"], a["tag"], lot_kosong, seg_gudang)
    for g in per_gudang_pt:
        g["gudang_nama"], g["pt_nama"] = gudang.get(g["kunci"][0], g["kunci"][0]), pt.get(g["kunci"][1], g["kunci"][1])
    per_produk = _kelompok(layak, a["mutasi"], a["tag"], lot_kosong, seg_produk)
    saldo = {(b.get("warehouse_id"), b.get("owner_entity_id"), b.get("product_id")): b
             async for b in db.inventory_balances.find({}, {"_id": 0})}
    base_unit = {p["id"]: (p.get("base_unit") or "meter").lower()
                 async for p in db.products.find({}, {"_id": 0, "id": 1, "base_unit": 1})}
    unit_beda: Set[tuple] = {seg_produk(r) for r in layak if (r.get("unit") or "").lower() != base_unit.get(r.get("product_id"), "")}
    for g in per_produk:
        g["produk_nama"] = produk.get(g["kunci"][2], g["kunci"][2])
        _isi_saldo(g, saldo.get(tuple(g["kunci"])), tuple(g["kunci"]) in unit_beda)
    for g in per_gudang_pt:
        _jumlah_saldo(g, [p for p in per_produk if tuple(p["kunci"][:2]) == tuple(g["kunci"])])
    dirujuk_per_gudang = Counter(r.get("warehouse_id") or "" for r in dirujuk)
    dijaga_per_gudang = Counter(r.get("warehouse_id") or "" for r in dijaga)
    laporan = {
        "dibuat": datetime.now(timezone.utc).isoformat(),
        "database": db.name,
        "mode": "cek (hanya baca)",
        "ringkasan": {
            "roll_total": len(a["rolls"]), "roll_initial": len(a["latihan"]), "layak_hapus": len(layak),
            "dirujuk": len(dirujuk), "dijaga_non_initial": len(dijaga),
            "mutasi_initial_stock_ikut_dihapus": sum(a["mutasi"][r["id"]].get(MUTASI_LATIHAN, 0) for r in layak),
            "tag_ikut_dihapus": sum(a["tag"].get(r["id"], 0) for r in layak),
            "lot_menjadi_kosong": len(lot_kosong),
            "dijaga_per_via": dict(Counter((r.get("acquired") or {}).get("via") for r in dijaga)),
            "dirujuk_per_alasan": dict(Counter(x.split(":")[0] for r in dirujuk for x in r["alasan"])),
        },
        "per_gudang": [
            {"gudang_id": w, "gudang_nama": gudang.get(w, w),
             "layak_hapus": sum(g["roll"] for g in per_gudang_pt if g["kunci"][0] == w),
             "dirujuk": dirujuk_per_gudang.get(w, 0), "dijaga": dijaga_per_gudang.get(w, 0)}
            for w in sorted(set(g["kunci"][0] for g in per_gudang_pt) | set(dirujuk_per_gudang) | set(dijaga_per_gudang))],
        "per_gudang_pt": per_gudang_pt,
        "per_produk": per_produk,
        "dirujuk_dokumen": [
            {"roll_id": r["id"], "roll_no": r.get("roll_no"), "gudang_id": r.get("warehouse_id"),
             "produk_id": r.get("product_id"), "status": r.get("status"), "alasan": r["alasan"],
             "rujukan": r["rujukan"]} for r in dirujuk],
        "dijaga": [
            {"roll_id": r["id"], "roll_no": r.get("roll_no"), "via": (r.get("acquired") or {}).get("via"),
             "gudang_id": r.get("warehouse_id"), "status": r.get("status")} for r in dijaga],
        "jurnal_latihan_per_pt": await _ringkasan_jurnal(),
    }
    laporan["_usulan"] = sorted(r["id"] for r in layak)
    return laporan


def _md(l: Dict[str, Any]) -> str:
    s = l["ringkasan"]
    b = [f"# Laporan pembersihan stok latihan (mode cek)", "",
         f"Dibuat {l['dibuat']} · database `{l['database']}` · {l['mode']}", "",
         "## Ringkasan", "",
         f"- Roll total: {s['roll_total']} · `initial`: {s['roll_initial']}",
         f"- Layak dihapus: **{s['layak_hapus']}** (mutasi `initial_stock` ikut: {s['mutasi_initial_stock_ikut_dihapus']}, "
         f"tag ikut: {s['tag_ikut_dihapus']}, lot menjadi kosong: {s['lot_menjadi_kosong']})",
         f"- Dirujuk dokumen / tidak bersih (tidak dihapus): **{s['dirujuk']}** — per alasan: {s['dirujuk_per_alasan']}",
         f"- Dijaga (bukan `initial`): **{s['dijaga_non_initial']}** — per asal: {s['dijaga_per_via']}", "",
         "## Per gudang", "", "| Gudang | Layak hapus | Dirujuk | Dijaga |", "|---|---:|---:|---:|"]
    b += [f"| {g['gudang_nama']} | {g['layak_hapus']} | {g['dirujuk']} | {g['dijaga']} |" for g in l["per_gudang"]]
    b += ["", "## Per gudang dan PT (yang akan dihapus; saldo = hanya segmen berkandidat)", "",
          "| Gudang | PT | Roll | Qty | Mutasi | Tag | Lot kosong | Saldo tersedia sekarang → sesudah (perkiraan) | "
          "Saldo fisik sekarang → sesudah |", "|---|---|---:|---|---:|---:|---:|---|---|"]
    b += [f"| {g['gudang_nama']} | {g['pt_nama']} | {g['roll']} | {g['qty_per_satuan']} | {g['mutasi']} | {g['tag']} | "
          f"{g['lot_kosong']} | {g['saldo_sekarang']['available_qty']} → {g['saldo_sesudah_perkiraan']['available_qty']}"
          f"{' (tak pasti: satuan campur)' if g['perkiraan_tak_pasti'] else ''} | "
          f"{g['saldo_sekarang']['on_hand_qty']} → {g['saldo_sesudah_perkiraan']['on_hand_qty']} |"
          for g in l["per_gudang_pt"]]
    top = sorted(l["per_produk"], key=lambda g: -g["roll"])[:25]
    b += ["", f"## Per produk (25 terbanyak dari {len(l['per_produk'])} segmen produk; lengkap di laporan.json)", "",
          "| Produk | Gudang | PT | Roll | Qty | Saldo tersedia sekarang → sesudah |", "|---|---|---|---:|---|---|"]
    b += [f"| {g['produk_nama']} | {g['kunci'][0]} | {g['kunci'][1]} | {g['roll']} | {g['qty_per_satuan']} | "
          f"{g['saldo_sekarang']['available_qty']} → {g['saldo_sesudah_perkiraan']['available_qty']} |" for g in top]
    b += ["", f"## Dirujuk dokumen / tidak bersih ({len(l['dirujuk_dokumen'])} roll — TIDAK dihapus)", "",
          "| Roll | Gudang | Status | Alasan | Rujukan |", "|---|---|---|---|---|"]
    for r in l["dirujuk_dokumen"][:300]:
        ruj = "; ".join(f"{x['koleksi']}:{x['nomor'] or x['dokumen_id']}" for x in r["rujukan"]) or "-"
        b.append(f"| {r['roll_no'] or r['roll_id']} | {r['gudang_id']} | {r['status']} | {', '.join(r['alasan'])} | {ruj} |")
    if len(l["dirujuk_dokumen"]) > 300:
        b.append(f"| … | | | | {len(l['dirujuk_dokumen']) - 300} roll lain di laporan.json |")
    b += ["", f"## Dijaga — bukan `initial` ({len(l['dijaga'])} roll)", "", "| Asal | Jumlah |", "|---|---:|"]
    b += [f"| {k} | {v} |" for k, v in sorted(s["dijaga_per_via"].items(), key=lambda x: str(x[0]))]
    b += ["", "## Jurnal per PT dan source_type (informasi untuk spec §9; belum ada yang diubah)", "",
          "| PT | source_type | Jumlah | Total debit | Dibuat oleh |", "|---|---|---:|---:|---|"]
    b += [f"| {j['entity_id']} | {j['source_type']} | {j['jumlah']} | {j['total_debit']} | {j['dibuat_oleh']} |"
          for j in l["jurnal_latihan_per_pt"]]
    return "\n".join(b) + "\n"


async def tulis_laporan(keluaran: Path) -> Dict[str, Any]:
    laporan = await cek()
    usulan = laporan.pop("_usulan")
    keluaran.mkdir(parents=True, exist_ok=True)
    (keluaran / "laporan.json").write_text(json.dumps(laporan, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
    (keluaran / "laporan.md").write_text(_md(laporan), encoding="utf-8", newline="\n")
    (keluaran / "daftar_usulan.json").write_text(
        json.dumps({"keterangan": "USULAN, belum disetujui pemilik. Hapus baris yang tidak boleh dihapus.",
                    "database": laporan["database"], "roll_ids": usulan}, ensure_ascii=False), encoding="utf-8", newline="\n")
    return laporan


JURNAL = "bersihkan_stok_latihan_jurnal"   # satu dokumen per segmen yang sedang dikerjakan; hilang bila selesai


async def _selesaikan_segmen(entri: Dict[str, Any]) -> Dict[str, int]:
    """Bagian sesudah roll dihapus untuk satu segmen: buang mutasi `initial_stock` dan tag milik roll yang sudah hilang,
    hitung ulang saldo, bersihkan lot kosong, lalu hapus catatan jurnal. Aman diulang (dipakai juga untuk pemulihan)."""
    from services import lot_service, roll_service  # noqa: PLC0415
    ids = list(entri["roll_ids"])
    ada: Set[str] = set()
    for bagian in _potong(ids):
        ada |= {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": bagian}}, {"_id": 0, "id": 1})}
    hilang = [x for x in ids if x not in ada]
    n_mut = n_tag = 0
    for bagian in _potong(hilang):
        n_mut += (await db.inventory_movements.delete_many(
            {"roll_id": {"$in": bagian}, "movement_type": MUTASI_LATIHAN})).deleted_count
        n_tag += (await db.rfid_tags.delete_many({"roll_id": {"$in": bagian}})).deleted_count
    await roll_service.rebuild_balance(entri["product_id"], entri["warehouse_id"], entri["owner_entity_id"])
    n_lot = 0
    for lid in entri.get("lot_ids") or []:
        if await db.inventory_rolls.count_documents({"lot_id": lid}) == 0:
            n_lot += (await db.inventory_lots.delete_one({"id": lid})).deleted_count
        else:
            await lot_service.recompute(lid)
    await db[JURNAL].delete_one({"id": entri["id"]})
    return {"mutasi": n_mut, "tag": n_tag, "lot": n_lot}


# Syarat yang bisa dinyatakan sebagai saringan penghapusan (diperiksa ULANG saat menghapus, bukan hanya saat analisis).
SARINGAN_HAPUS = {
    "acquired.via": VIA_LATIHAN, "status": "available", "reserved_ref": None,
    "active_movement.id": {"$in": [None, ""]}, "length_reserved": {"$in": [None, 0, 0.0]},
}


async def terapkan(daftar: Dict[str, Any], backup_ok: bool, aktor: str = "skrip bersihkan_stok_latihan") -> Dict[str, Any]:
    """Hapus roll latihan yang tercantum DAN masih layak. Tanpa `backup_ok` menolak sebelum membaca/menulis apa pun.

    Tahan-mati: tiap segmen dicatat di `JURNAL` sebelum roll dihapus dan baru dibuang setelah saldo/lot beres; pada awal
    setiap jalan, catatan yang tersisa (proses mati di tengah) diselesaikan dulu."""
    if not backup_ok:
        raise ValueError("Tolak: --terapkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu dan pastikan berhasil).")
    pulih = {"segmen": 0, "mutasi": 0, "tag": 0, "lot": 0}
    async for entri in db[JURNAL].find({}, {"_id": 0}):
        h = await _selesaikan_segmen(entri)
        pulih["segmen"] += 1
        for k in ("mutasi", "tag", "lot"):
            pulih[k] += h[k]
    a = await analisis()
    layak = {r["id"]: r for r in a["layak"]}
    ada = {r["id"]: r for r in a["rolls"]}
    dirujuk = {r["id"]: r for r in a["dirujuk"]}
    diminta: Set[str] = set(daftar.get("roll_ids") or [])
    gudang_ids = set(daftar.get("gudang_ids") or [])
    if gudang_ids:
        diminta |= {rid for rid, r in layak.items() if r.get("warehouse_id") in gudang_ids}
    ditolak, sudah_hilang, target = [], 0, []
    for rid in sorted(diminta):
        if rid in layak:
            target.append(layak[rid])
        elif rid not in ada:
            sudah_hilang += 1
        elif rid in dirujuk:
            ditolak.append({"roll_id": rid, "alasan": dirujuk[rid]["alasan"]})
        else:
            ditolak.append({"roll_id": rid, "alasan": ["dijaga:bukan_initial"]})
    segmen: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for r in target:
        segmen[(r["product_id"], r["warehouse_id"], r["owner_entity_id"])].append(r)
    n_mut = n_tag = n_roll = n_lot = 0
    berubah: List[str] = []
    from core_utils import new_id  # noqa: PLC0415
    for (pid, wid, oid), rs in segmen.items():
        ids = [r["id"] for r in rs]
        entri = {"id": new_id("bsl"), "product_id": pid, "warehouse_id": wid, "owner_entity_id": oid, "roll_ids": ids,
                 "lot_ids": sorted({r["lot_id"] for r in rs if r.get("lot_id")}), "dibuat": datetime.now(timezone.utc).isoformat()}
        await db[JURNAL].insert_one(dict(entri))
        for bagian in _potong(rs):   # panjang juga diperiksa ulang: roll yang dipotong/berubah sesudah analisis dilewati
            await db.inventory_rolls.delete_many({"$and": [SARINGAN_HAPUS, {"$or": [
                {"id": r["id"], "length_remaining": r.get("length_remaining")} for r in bagian]}]})
        masih = set()
        for bagian in _potong(ids):
            masih |= {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": bagian}}, {"_id": 0, "id": 1})}
        berubah += sorted(masih)           # berubah antara analisis dan hapus → dilewati, TIDAK dihapus
        n_roll += len(ids) - len(masih)
        entri["roll_ids"] = [x for x in ids if x not in masih]
        h = await _selesaikan_segmen(entri)
        n_mut, n_tag, n_lot = n_mut + h["mutasi"], n_tag + h["tag"], n_lot + h["lot"]
    hasil = {"diminta": len(diminta), "dihapus": n_roll, "sudah_tidak_ada": sudah_hilang, "ditolak": ditolak,
             "berubah_saat_hapus": berubah, "mutasi_dihapus": n_mut + pulih["mutasi"], "tag_dihapus": n_tag + pulih["tag"],
             "lot_dihapus": n_lot + pulih["lot"], "segmen_dihitung_ulang": len(segmen) + pulih["segmen"],
             "dipulihkan_dari_jalan_sebelumnya": pulih["segmen"]}
    if n_roll or pulih["segmen"]:
        from dependencies import audit  # noqa: PLC0415
        await audit(aktor, "bersihkan_stok_latihan", "inventory_rolls", "bersihkan_stok_latihan",
                    {k: v for k, v in hasil.items() if k not in ("ditolak", "berubah_saat_hapus")}
                    | {"ditolak": len(ditolak), "berubah_saat_hapus": len(berubah)},
                    reason="A-2: pembersihan stok latihan atas persetujuan pemilik", scope_entity_id="")
    return hasil


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--cek", action="store_true", help="laporan saja (bawaan)")
    p.add_argument("--terapkan", action="store_true", help="hapus roll pada daftar yang disetujui (butuh --daftar --backup-ok)")
    p.add_argument("--daftar", help="berkas JSON daftar yang disetujui pemilik")
    p.add_argument("--backup-ok", action="store_true", help="menyatakan deploy/backup.sh sudah dijalankan")
    p.add_argument("--keluaran", default="laporan_bersihkan_stok", help="folder keluaran laporan")
    a = p.parse_args(argv)
    if a.cek and a.terapkan:
        p.error("pilih salah satu: --cek atau --terapkan")
    if not a.terapkan:
        l = asyncio.run(tulis_laporan(Path(a.keluaran)))
        print(json.dumps(l["ringkasan"], ensure_ascii=False, indent=1, default=str))
        print(f"Laporan ditulis ke {a.keluaran} (database {l['database']}; tidak ada yang diubah).")
        return 0
    if not a.backup_ok:
        print("Ditolak: --terapkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu).", file=sys.stderr)
        return 2
    if not a.daftar:
        print("Ditolak: --terapkan memerlukan --daftar FILE.json.", file=sys.stderr)
        return 2
    daftar = json.loads(Path(a.daftar).read_text(encoding="utf-8"))
    print(f"Menerapkan ke database {db.name} …")
    hasil = asyncio.run(terapkan(daftar, True))
    print(json.dumps(hasil, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
