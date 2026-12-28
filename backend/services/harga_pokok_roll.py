"""GUDANG-1 (T-36, U08) — SATU pintu mengisi harga pokok roll yang belum punya harga pokok: per PT, per artikel dan warna, satu harga
untuk semua rollnya, disimpan sekaligus. Tempatnya di Keuangan (Buku Besar › Harga Pokok Stok), izinnya `costing.set`; gudang hanya
mencatat stok.

Yang diisi: roll milik PT itu yang masih stok dan harga barangnya belum ada (`tanpa_harga`, saringan yang sama dengan daftar di Tutup
Buku). Roll dari pembelian, makloon, dan produksi (`DARI_DOKUMEN`) mendapat harga pokok dari dokumennya sendiri, jadi tidak lewat sini;
roll retur menunggu keputusan returnya dulu. Roll BS yang sengaja bernilai 0, yang sudah dihapus-buku, dan yang menunggu persetujuan
hapus tidak ikut. Roll BS dikelompokkan sendiri menurut mutu ROLLNYA, dan tidak diusulkan harga barang bagus.

Harga yang diisi adalah harga barangnya sebelum ongkos. Ongkos perbaikan yang sudah tercatat di roll (dan sudah dijurnal perbaikannya)
ditambahkan di atasnya: harga roll = isian + ongkos itu. Yang dijurnal selalu nilai sesudah dikurangi nilai buku sebelum, untuk sebab
apa pun rollnya sudah bernilai (`_jumlah`).

Satu isian = satu dokumen `pengisian_harga_pokok` per kelompok (kontrak posting `docs/blueprint/02_STANDAR.md` §1):
  PERIKSA  harga, PT, kelompok; baris jurnal lolos `gl_service.preflight_entry` (bulan buku hari ini terbuka, akun aktif)
  NIAT     dokumen ber-id tetap dari kunci kirim + kelompoknya, memuat roll dan panjangnya saat itu
  EFEK     harga ditulis bersyarat (harga dan panjangnya masih seperti di dokumen) + penanda `hpp_isi` di rollnya, yang ikut ke potongannya
  JEJAK    riwayat nilai roll (`roll_cost_history`, PG-089)
  JURNAL   `gl_service.post_durable` → `post_harga_pokok_awal` (Dr Persediaan / Cr Ekuitas Saldo Awal), satu jurnal per dokumen
Mati di tengah → diteruskan dari langkah tercatat: kiriman ulang yang sama, isian berikutnya di PT itu, atau panel Posting Gagal.
Dokumen yang belum tuntas menahan pencatatan saldo awal (`persediaan_berjalan`), dan keduanya memakai kunci per PT yang sama, jadi
nilainya tidak pernah masuk buku dua kali.

Jurnal atau tidak (`_cara_buku`): selama saldo awal persediaan PT itu masih akan dicatat (mode adaptasi, atau saldo awalnya belum
dicatat dan masih boleh), nilainya ikut saldo awal itu dan tidak dijurnal di sini. Sesudah saldo awal, nilainya menyusul lewat jurnal
ber-lawan sama dengan saldo awal.

Yang dinilai hanya sisa roll. Bagian yang sudah keluar sebelum harganya diisi tetap tercatat tanpa harga pokok (HPP kirimnya nol);
jumlahnya disebut di layar sebelum disimpan.

Pembatalan (`batalkan`): roll dan potongannya yang harganya masih persis isian itu dan masih stok kembali seperti sebelum diisi, dengan
nilai sisa SEKARANG; jurnalnya dibalik sebesar itu. Bagian yang sudah keluar dengan harga itu tetap (HPP kirimnya sudah benar) dan
panjangnya disebut, jadi stok dan buku tetap sama.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import UpdateOne

from core_utils import from_cents, now_iso, to_cents
from db import db
from services import harga_roll
from services.book_date import tanggal_buku

COLL = "pengisian_harga_pokok"
JURNAL = "inventory_opening_cost"
BALIK = "inventory_opening_cost_reversal"
#: Asal roll yang harganya datang dari dokumennya sendiri; selain ini diisi di sini bila kosong.
DARI_DOKUMEN = ("inbound", "subcon_receipt", "subcon_receipt_byproduct", "production_output", "bs_karung")
VIA_LABEL = {"initial": "Stok awal", "manual_receipt": "Barang Masuk Manual", "return": "Retur pelanggan", "cycle_count_found": "Temuan opname",
             "cycle_count_adjustment": "Temuan opname", "initial_registration": "Pendaftaran awal", "transfer": "Pindahan antar-PT"}
#: Harga barangnya belum ada: nilainya nol, atau isinya baru ongkos perbaikan / biaya masuk (`cost_missing` tetap menyala).
KOSONG: Dict[str, Any] = {"$or": [
    {"unit_cost": {"$in": [0, None]}, "base_unit_cost": {"$in": [0, None]}},
    {"cost_missing": True, "$or": [{"repair_history.0": {"$exists": True}}, {"landed_cost_total": {"$gt": 0}}]}]}
#: Nilai nol yang disengaja (turun mutu, dihapus-buku, menunggu dihapus), atau yang masih menunggu keputusan returnya.
BUKAN_KOSONG: List[Dict[str, Any]] = [
    {"bs_nilai": {"$exists": True}}, {"bs_hapus_id": {"$exists": True}}, {"grade_impairment_amount": {"$gt": 0}}, {"writeoff_unit_cost": {"$gt": 0}},
    {"acquired.via": "return", "status": "quarantine"}, {"return_intake.state": "received"},
    {"disposition.supplier.plan": {"$exists": True}}]   # nilainya sudah dipotret rencana buangnya
ALASAN_JEJAK, ALASAN_BATAL = "pengisian_harga_pokok", "pengisian_harga_pokok_batal"
POTONG, ULANG = 200, 6
IKUT_SALDO_AWAL = "ikut_saldo_awal"


def _tolak(kode: int, pesan: str, code: str = "") -> HTTPException:
    return HTTPException(status_code=kode, detail={"code": code, "message": pesan} if code else pesan)


def _dasar() -> Dict[str, Any]:
    from services.gl_service import OWNED_ROLL_STATUSES, WRITEOFF_ACTIVE
    return {"status": {"$in": OWNED_ROLL_STATUSES}, "length_remaining": {"$gt": 0}, "$and": [KOSONG, {"$nor": [*BUKAN_KOSONG, WRITEOFF_ACTIVE]}]}


def tanpa_harga(entity_ids: Iterable[str]) -> Dict[str, Any]:
    """SATU saringan "roll tanpa harga pokok", untuk daftar di sini, pengingat di Beranda, dan daftar di Tutup Buku."""
    return {"owner_entity_id": {"$in": [e for e in entity_ids if e]}, **_dasar()}


def saringan(entity_ids: Iterable[str]) -> Dict[str, Any]:
    """Bagian `tanpa_harga` yang diisi di layar ini (selebihnya mengikuti harga dokumen asalnya)."""
    return {**tanpa_harga(entity_ids), "acquired.via": {"$nin": list(DARI_DOKUMEN)}}


def _mutu(mutu: str) -> Dict[str, Any]:
    return {"grade": "BS" if mutu == "BS" else {"$ne": "BS"}}


def _ongkos(r: Dict[str, Any]) -> float:
    """Ongkos per satuan yang sudah tercatat di roll yang harga barangnya belum ada."""
    return harga_roll.satuan({"unit_cost": r.get("lama"), "base_unit_cost": r.get("lama_dasar")})


def _sesudah(r: Dict[str, Any], harga: float) -> float:
    return round(_ongkos(r) + harga, 4)


async def ringkas(entity_ids: List[str]) -> Dict[str, Any]:
    """Jumlah roll tanpa harga pokok, seluruhnya dan per PT; `dari_dokumen` = yang harganya mengikuti dokumen asalnya."""
    per = {g["_id"]: g["n"] async for g in db.inventory_rolls.aggregate(
        [{"$match": saringan(entity_ids)}, {"$group": {"_id": "$owner_entity_id", "n": {"$sum": 1}}}])}
    total = sum(per.values())
    return {"total": total, "per_pt": [{"entity_id": e, "roll": n} for e, n in sorted(per.items())],
            "dari_dokumen": await db.inventory_rolls.count_documents(tanpa_harga(entity_ids)) - total}


# ─── Daftar per artikel dan warna ────────────────────────────────────────────────────────────────────────────────────
def _kunci_kelompok(p: Dict[str, Any], product_id: str, satuan: str, mutu: str) -> Tuple[str, str, str, str]:
    warna = "~".join((str(p.get("color_code") or ""), str(p.get("color_name") or p.get("color") or "")))
    return (p["template_id"], warna, satuan, mutu) if p.get("template_id") else (product_id, "", satuan, mutu)


async def _kelompok(entity_id: str, cari: str = "") -> List[Dict[str, Any]]:
    q = saringan([entity_id])
    if cari.strip():
        from services.cari_dokumen import id_barang
        q["$and"].append({"$or": [{"product_id": {"$in": await id_barang(cari.strip())}},
                                  {"roll_no": {"$regex": re.escape(cari.strip()), "$options": "i"}}]})
    per: List[Dict[str, Any]] = await db.inventory_rolls.aggregate([{"$match": q}, {"$group": {
        "_id": {"p": "$product_id", "u": "$unit", "bs": {"$eq": ["$grade", "BS"]}}, "roll": {"$sum": 1}, "panjang": {"$sum": "$length_remaining"},
        "ongkos": {"$sum": {"$multiply": ["$length_remaining", {"$ifNull": ["$unit_cost", 0]}]}},
        "awal": {"$sum": {"$max": ["$length_initial", "$length_remaining"]}}, "via": {"$addToSet": "$acquired.via"},
        "sejak": {"$min": "$created_at"}, "gudang": {"$addToSet": "$warehouse_id"}}}]).to_list(None)
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": list({g["_id"]["p"] for g in per})}},
                                                        {"_id": 0, "id": 1, "name": 1, "sku": 1, "template_id": 1, "template_name": 1,
                                                         "color_code": 1, "color_name": 1, "color": 1, "base_unit": 1})}
    out: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    for g in per:
        pid, satuan = g["_id"]["p"], g["_id"].get("u") or prods.get(g["_id"]["p"], {}).get("base_unit") or ""
        p = prods.get(pid) or {"name": "Barang tanpa nama"}
        mutu = "BS" if g["_id"]["bs"] else ""
        k = _kunci_kelompok(p, pid, satuan, mutu)
        b = out.setdefault(k, {"id": hashlib.sha1("|".join(k).encode()).hexdigest()[:16], "product_ids": [], "varian": [], "satuan": satuan, "mutu": mutu,
                               "nama": p.get("template_name") if p.get("template_id") else p.get("name"), "warna": " ".join(x for x in (p.get("color_name") or p.get("color") or "", mutu) if x),
                               "roll": 0, "panjang": 0.0, "keluar": 0.0, "ongkos": 0.0, "asal": set(), "sejak": "", "gudang": set()})
        b["product_ids"].append(pid)
        b["varian"].append({"product_id": pid, "nama": p.get("name") or "", "sku": p.get("sku") or "", "roll": g["roll"]})
        b["roll"] += g["roll"]
        b["panjang"] += float(g["panjang"] or 0)
        b["ongkos"] += float(g["ongkos"] or 0)
        b["keluar"] += max(float(g["awal"] or 0) - float(g["panjang"] or 0), 0.0)
        b["asal"] |= {VIA_LABEL.get(v, v) for v in g["via"]}
        b["gudang"] |= {w for w in g["gudang"] if w}
        b["sejak"] = min(x for x in (b["sejak"], g["sejak"]) if x) if b["sejak"] or g["sejak"] else ""
    for b in out.values():
        b["product_ids"].sort()
        b["varian"].sort(key=lambda v: v["nama"])
        b.update(panjang=round(b["panjang"], 2), ongkos=round(b["ongkos"], 2), keluar=round(b["keluar"], 2), asal=sorted(b["asal"]), jumlah_gudang=len(b.pop("gudang")),
                 nama=b["nama"] or b["varian"][0]["nama"])
    return sorted(out.values(), key=lambda b: (-b["roll"], str(b["nama"]), b["warna"]))


async def daftar(entity_id: str, *, cari: str = "", page: int = 1, page_size: int = 25) -> Dict[str, Any]:
    """Satu halaman kelompok beserta harga usulannya. `dilihat_pada` dikirim balik saat menyimpan: roll yang dicatat sesudahnya belum
    dilihat pengisinya, jadi tidak ikut."""
    from pagination import envelope
    from services.hpp_perkiraan import TANPA_USULAN, usulan_harga_pokok
    pada = now_iso()
    semua = await _kelompok(entity_id, cari)
    hal = semua[(page - 1) * page_size:page * page_size]
    for b in hal:
        b["usulan"] = dict(TANPA_USULAN) if b["mutu"] == "BS" else await usulan_harga_pokok(b["product_ids"], entity_id, b["satuan"])
    tanpa, sebab = await _cara_buku(entity_id)
    return {**envelope(hal, len(semua), page, page_size), "roll_total": sum(b["roll"] for b in semua), "dilihat_pada": pada,
            "dijurnal": not tanpa, "tanpa_jurnal_karena": sebab}


async def rolls_kelompok(entity_id: str, product_ids: List[str], satuan: str = "", mutu: str = "", *, page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    """Roll satu kelompok, untuk dilihat sebelum mengisi."""
    from pagination import envelope
    q = {**saringan([entity_id]), "product_id": {"$in": product_ids}, **({"unit": satuan} if satuan else {}), **_mutu(mutu)}
    total = await db.inventory_rolls.count_documents(q)
    rows = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "warehouse_id": 1, "length_initial": 1,
                                             "length_remaining": 1, "unit": 1, "acquired": 1, "created_at": 1, "unit_cost": 1}) \
        .sort([("roll_no", 1), ("id", 1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    whs = {w["id"]: w.get("name") or "" async for w in db.warehouses.find({"id": {"$in": list({r.get("warehouse_id") for r in rows})}},
                                                                          {"_id": 0, "id": 1, "name": 1})}
    nama = {p["id"]: p.get("name") or "" async for p in db.products.find({"id": {"$in": product_ids}}, {"_id": 0, "id": 1, "name": 1})}
    return envelope([{"id": r["id"], "roll_no": r.get("roll_no") or "", "nama": nama.get(r.get("product_id"), ""), "lot": r.get("lot") or "",
                      "gudang": whs.get(r.get("warehouse_id"), ""), "sisa": float(r.get("length_remaining") or 0),
                      "awal": float(r.get("length_initial") or 0), "satuan": r.get("unit") or satuan, "ongkos": float(r.get("unit_cost") or 0),
                      "asal": VIA_LABEL.get((r.get("acquired") or {}).get("via") or "", ""),
                      "masuk": str((r.get("acquired") or {}).get("date") or r.get("created_at") or "")[:10]} for r in rows], total, page, page_size)


# ─── Cara pembukuannya ───────────────────────────────────────────────────────────────────────────────────────────────
async def _cara_buku(entity_id: str) -> Tuple[bool, str]:
    """(tanpa jurnal?, sebabnya). Pengaturan mode adaptasi tak terbaca → 503, bukan diam-diam berjurnal."""
    from services import adaptasi_service as adp, gl_service as gl
    if await adp.penyesuaian_tanpa_jurnal(entity_id):
        return True, "adaptasi"
    if await adp.saldo_awal_dicatat(entity_id):
        return False, ""
    try:
        await gl.assert_trueup_allowed(entity_id)
    except gl.TrueupNotAllowed:
        return False, ""
    return True, IKUT_SALDO_AWAL


def _kunci_pt(entity_id: str):
    from services.gl_service import kunci_saldo_awal_persediaan
    return kunci_saldo_awal_persediaan(entity_id)


# ─── Mengisi ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _harga(nilai: Any, nama: str) -> float:
    from core_utils import parse_decimal
    try:
        h = float(parse_decimal(nilai, 4))
    except (TypeError, ValueError) as exc:
        raise _tolak(400, f"Harga pokok {nama}: {exc}") from None
    if not math.isfinite(h) or h <= 0:
        raise _tolak(400, f"Harga pokok {nama} harus lebih dari nol.")
    return h


async def isi(entity_id: str, kelompok: List[Dict[str, Any]], *, dilihat_pada: str, kunci: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Isi harga beberapa kelompok sekaligus: `[{product_ids, satuan, mutu, harga, nama?}]`. → `{dokumen, roll, nilai, dilewati}`; kelompok yang
    rollnya sudah diisi orang lain disebut di `dilewati`, bukan ditimpa."""
    if not kunci:
        raise _tolak(400, "Muat ulang halamannya, lalu simpan lagi.")
    siap, dipakai = [], set()
    for k in kelompok:
        pids = sorted({str(p) for p in k.get("product_ids") or [] if p})
        nama = str(k.get("nama") or "barang ini")[:120]
        if not pids:
            raise _tolak(400, f"Barang untuk {nama} tidak disebut. Muat ulang halamannya.")
        satuan, mutu = k.get("satuan") or "", "BS" if k.get("mutu") == "BS" else ""
        if dipakai & {(p, satuan, mutu) for p in pids}:
            raise _tolak(400, f"{nama} disebut dua kali. Muat ulang halamannya.")
        dipakai |= {(p, satuan, mutu) for p in pids}
        did = "ihp_" + hashlib.sha1("|".join((kunci, entity_id, satuan, mutu, *pids)).encode()).hexdigest()[:20]
        siap.append({"id": did, "product_ids": pids, "satuan": satuan, "mutu": mutu, "nama": nama, "harga": _harga(k.get("harga"), nama)})
    if not siap:
        raise _tolak(400, "Isi harga pokok paling sedikit satu barang.")
    async with _kunci_pt(entity_id):
        await teruskan_yang_putus(entity_id)
        from services.persediaan_berjalan import tunggu_pengubah_stok
        await tunggu_pengubah_stok(entity_id)
        tanpa, sebab = await _cara_buku(entity_id)
        dokumen, dilewati = [], []
        for s in siap:
            lama = await db[COLL].find_one({"id": s["id"]}, {"_id": 0})
            if lama and (lama["harga"] != s["harga"] or lama["status"] in ("membatalkan", "batal")):   # kunci kirim yang sama, isinya sudah lain
                raise _tolak(409, f"Harga pokok {s['nama']} sudah tersimpan dengan angka lain atau sudah dibatalkan. Muat ulang halamannya.")
            doc = lama or await _susun(entity_id, s, dilihat_pada, tanpa, sebab, kunci, actor)
            if doc is None:
                dilewati.append({"nama": s["nama"], "sebab": await _sebab_kosong(entity_id, s)})
            else:
                dokumen.append(doc)
        baru = [d for d in dokumen if d["status"] == "proses" and not d["tanpa_jurnal"]]
        if baru:
            await _periksa_jurnal(entity_id, sum(d["nilai"] for d in baru), baru[0]["tanggal"])
        for d in dokumen:   # niat semua kelompok dulu: yang mati sesudah ini diteruskan, bukan diketik ulang
            await db[COLL].update_one({"id": d["id"]}, {"$setOnInsert": {k: v for k, v in d.items() if k != "id"}}, upsert=True)
        hasil = [await _teruskan(d) for d in dokumen]
    dilewati += [{"nama": d["nama"], "sebab": f"{len(d['dilewati'])} roll sudah diisi orang lain, habis, atau sedang diproses."}
                 for d in hasil if d.get("dilewati")]
    return {"dokumen": [tampil(d) for d in hasil], "roll": sum(d["jumlah_roll"] for d in hasil),
            "nilai": round(sum(d["nilai"] for d in hasil), 2), "dilewati": dilewati}


async def _susun(entity_id: str, s: Dict[str, Any], dilihat_pada: str, tanpa: bool, sebab: str, kunci: str,
                 actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    q = {**saringan([entity_id]), "product_id": {"$in": s["product_ids"]}, **({"unit": s["satuan"]} if s["satuan"] else {}), **_mutu(s["mutu"]),
         **({"$nor": [{"created_at": {"$gt": dilihat_pada}}]} if dilihat_pada else {})}
    rolls = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "length_remaining": 1, "grade": 1, "unit_cost": 1, "base_unit_cost": 1}) \
        .sort([("roll_no", 1), ("id", 1)]).to_list(None)
    if not rolls:
        return None
    isi_ = [_segarkan({"roll_id": r["id"], "roll_no": r.get("roll_no") or "", "product_id": r["product_id"], "grade": r.get("grade")}, r) for r in rolls]
    kini = now_iso()
    return {"id": s["id"], "kunci": kunci, "entity_id": entity_id, "product_ids": s["product_ids"], "nama": s["nama"], "satuan": s["satuan"],
            "mutu": s["mutu"], "harga": s["harga"], "rolls": isi_, "dilewati": [], **_jumlah(isi_, s["harga"]), "tanggal": tanggal_buku(), "status": "proses",
            "tanpa_jurnal": tanpa, "tanpa_jurnal_karena": sebab, "gl_status": "pending", "gl_error": "", "journal_entry_id": "",
            "created_by": {"id": actor.get("id") or "", "name": actor.get("name") or ""}, "created_at": kini, "updated_at": kini}


def _segarkan(r: Dict[str, Any], kini: Dict[str, Any]) -> Dict[str, Any]:
    """Panjang dan harga roll menurut bacaan terakhir; itulah yang disyaratkan tulisannya dan dihitung nilainya."""
    r.update(qty=float(kini["length_remaining"]), lama=kini.get("unit_cost"), lama_dasar=kini.get("base_unit_cost"))
    return r


def _jumlah(rolls: List[Dict[str, Any]], harga: float) -> Dict[str, Any]:
    """`nilai` = nilai roll sesudah diisi dikurangi nilai bukunya sebelum itu. Per roll dibulatkan ke sen seperti
    `roll_service.roll_value_cents`, jadi Σ-nya persis sama dengan perubahan nilai stoknya. `ongkos` = yang sudah tercatat lebih dulu."""
    sebelum = [to_cents(r["qty"] * _ongkos(r)) for r in rolls]
    return {"jumlah_roll": len(rolls), "panjang": round(sum(r["qty"] for r in rolls), 2), "ongkos": from_cents(sum(sebelum)),
            "nilai": from_cents(sum(to_cents(r["qty"] * _sesudah(r, harga)) for r in rolls) - sum(sebelum))}


async def _sebab_kosong(entity_id: str, s: Dict[str, Any]) -> str:
    lain = await db[COLL].find_one({"entity_id": entity_id, "product_ids": {"$in": s["product_ids"]}, "status": {"$ne": "batal"}},
                                   {"_id": 0, "created_by": 1, "created_at": 1}, sort=[("created_at", -1)])
    oleh = ((lain or {}).get("created_by") or {}).get("name")
    return f"Harga pokoknya sudah diisi oleh {oleh}." if oleh else "Tidak ada lagi roll yang belum punya harga pokok."


async def _periksa_jurnal(entity_id: str, nilai: float, tanggal: str, *, source_type: str = JURNAL) -> None:
    from services import gl_service as gl
    try:
        await gl.preflight_entry(lines=gl.baris_harga_pokok_awal(nilai, "stok", balik=source_type == BALIK), entity_id=entity_id, date=tanggal,
                                 source_type=source_type)
    except ValueError as exc:   # bulan buku tertutup, akun nonaktif, pemetaan
        raise _tolak(409, f"Belum ada yang disimpan. {str(exc)[:300]}", "PERIODE_ATAU_AKUN") from exc


async def _simpan(did: str, **isi_: Any) -> Dict[str, Any]:
    await db[COLL].update_one({"id": did}, {"$set": {**isi_, "updated_at": now_iso()}})
    return await db[COLL].find_one({"id": did}, {"_id": 0}) or {}


async def _tulis_bersyarat(doc: Dict[str, Any], rolls: List[Dict[str, Any]], *, boleh: Callable[[Dict[str, Any]], Dict[str, Any]],
                           tulis: Callable[[Dict[str, Any]], Dict[str, Any]], tanda: Dict[str, Any], kolom: str,
                           semua: Optional[List[Dict[str, Any]]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Tulisan bersyarat untuk banyak roll: panjang dan harganya harus masih sama dengan yang tercatat di dokumen. Yang berubah
    dicatat dulu angka barunya (`semua` = isi `kolom` seutuhnya, bila `rolls` hanya sebagiannya), baru dicoba lagi, supaya nilai yang
    dijurnal selalu nilai saat harganya ditulis, juga bila servernya mati di sela. → (kena, dilewati)."""
    kena, lewat, sisa = [], [], list(rolls)
    for _ in range(ULANG):
        for i in range(0, len(sisa), POTONG):
            await db.inventory_rolls.bulk_write([UpdateOne(
                {"id": r["roll_id"], "length_remaining": r["qty"], "unit_cost": r["lama"], "base_unit_cost": r["lama_dasar"], **boleh(r)},
                {"$set": {**tulis(r), "updated_at": now_iso()}}) for r in sisa[i:i + POTONG]], ordered=False)
        baca = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [r["roll_id"] for r in sisa]}})}
        lagi, ubah = [], False
        for r in sisa:
            kini = baca.get(r["roll_id"]) or {}
            if all(_isi(kini, k) == v for k, v in tanda.items()):
                kena.append(r)
            elif float(kini.get("length_remaining") or 0) > 0 and await db.inventory_rolls.find_one({"id": r["roll_id"], **boleh(r)}, {"_id": 1}):
                ubah = ubah or (r["qty"], r["lama"], r["lama_dasar"]) != (float(kini["length_remaining"]), kini.get("unit_cost"), kini.get("base_unit_cost"))
                lagi.append(_segarkan(r, kini))
            else:
                lewat.append({"roll_id": r["roll_id"], "roll_no": r["roll_no"]})
        if not lagi:
            return kena, lewat
        if ubah:
            await db[COLL].update_one({"id": doc["id"]}, {"$set": {kolom: semua or rolls}})
        sisa = lagi
    return kena, lewat + [{"roll_id": r["roll_id"], "roll_no": r["roll_no"]} for r in sisa]


def _isi(d: Dict[str, Any], jalur: str) -> Any:
    for k in jalur.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


async def _teruskan(doc: Dict[str, Any], *, ulang: bool = False) -> Dict[str, Any]:
    """EFEK → JEJAK → JURNAL → SELESAI dari langkah tercatat. `ulang` = panel Posting Gagal: gagal lagi melempar."""
    from services import costing_service, roll_cost_history as rch
    doc = await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}) or doc
    if doc["status"] != "proses":
        return doc
    if not doc.get("efek_pada"):
        h, did, dasar = doc["harga"], doc["id"], _dasar()
        kena, lewat = await _tulis_bersyarat(
            doc, doc["rolls"], kolom="rolls", tanda={"hpp_isi.id": did, "hpp_isi.batal": None},
            boleh=lambda r: {"owner_entity_id": doc["entity_id"], "product_id": r["product_id"], "grade": r.get("grade"), "merge_into": None,
                             "status": dasar["status"], "$and": dasar["$and"]},
            tulis=lambda r: {"unit_cost": _sesudah(r, h), "base_unit_cost": round(float(r["lama_dasar"] or 0) + h, 4), "cost_missing": False,
                             "hpp_isi": {"id": did, "pada": now_iso(), "harga": h, "lama": r["lama"], "lama_dasar": r["lama_dasar"]}})
        await rch.record_banyak([({"id": r["roll_id"], "roll_no": r["roll_no"], "owner_entity_id": doc["entity_id"], "unit_cost": _ongkos(r),
                                   "length_remaining": r["qty"]}, _sesudah(r, h), f"{did}:{r['roll_id']}") for r in kena], ALASAN_JEJAK,
                                actor=doc["created_by"]["name"], ref_type=COLL, ref_id=did, ref_number=doc["nama"])
        costing_service.invalidate_wac_cache()
        doc = await _simpan(did, rolls=kena, dilewati=lewat, efek_pada=now_iso(), **_jumlah(kena, h))
    return await _bukukan(doc, ulang)


async def _bukukan(doc: Dict[str, Any], ulang: bool) -> Dict[str, Any]:
    from services import gl_service as gl
    hasil = await gl.post_durable(COLL, doc["id"], lambda: gl.post_harga_pokok_awal(
        doc_id=doc["id"], entity_id=doc["entity_id"], amount=doc["nilai"], label=f"{doc['nama']} ({doc['jumlah_roll']} roll)", date=doc["tanggal"],
        created_by=doc["created_by"]["name"]), source_type=JURNAL, source_id=doc["id"], raise_on_fail=ulang, tanpa_jurnal=doc["tanpa_jurnal"])
    if hasil["gl_status"] == "failed":
        return await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}) or doc
    return await _simpan(doc["id"], status="selesai")


async def teruskan_yang_putus(entity_id: str) -> int:
    """Isian dan pembatalan PT ini yang berhenti di tengah (server mati, jurnal gagal) dituntaskan lebih dulu."""
    n = 0
    async for d in db[COLL].find({"entity_id": entity_id, "status": {"$in": ["proses", "membatalkan"]}}, {"_id": 0}).sort("created_at", 1):
        await (_teruskan(d) if d["status"] == "proses" else _teruskan_batal(d))
        n += 1
    return n


async def ulang(doc: Dict[str, Any]) -> None:
    """Panel Posting Gagal: teruskan dari langkah tercatat; masih gagal → melempar."""
    async with _kunci_pt(doc["entity_id"]):
        doc = await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}) or doc
        await (_teruskan_batal(doc, ulang=True) if doc["status"] == "membatalkan" else _teruskan(doc, ulang=True))


# ─── Membatalkan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def batalkan(entity_id: str, doc_id: str, *, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    if len(alasan.strip()) < 5:
        raise _tolak(400, "Tulis alasan pembatalannya, paling sedikit 5 huruf.")
    async with _kunci_pt(entity_id):
        doc = await db[COLL].find_one({"id": doc_id, "entity_id": entity_id}, {"_id": 0})
        if not doc:
            raise _tolak(404, "Isian harga pokok ini tidak ditemukan di PT yang sedang dibuka.")
        if doc["status"] == "proses":
            doc = await _teruskan(doc)
        if doc["status"] in ("batal", "membatalkan"):
            return tampil(await _teruskan_batal(doc) if doc["status"] == "membatalkan" else doc)
        if doc["status"] != "selesai":
            raise _tolak(409, "Jurnal isian ini belum terbit. Tuntaskan dulu di Tutup Buku, Posting Gagal, lalu batalkan.")
        from services.persediaan_berjalan import tunggu_pengubah_stok
        await tunggu_pengubah_stok(entity_id)
        rolls, tetap = await _yang_bisa_kembali(doc)
        if not rolls:
            raise _tolak(409, "Tidak ada roll yang bisa dikembalikan: semuanya sudah habis, atau nilainya sudah berubah lewat dokumen lain.")
        from services.adaptasi_service import pembatalan_tanpa_jurnal
        tanpa = await pembatalan_tanpa_jurnal(entity_id, asli_tanpa_jurnal=doc["tanpa_jurnal"], waktu_asli=doc["created_at"])
        jumlah = _jumlah_batal(rolls)
        if not tanpa:
            await _periksa_jurnal(entity_id, jumlah["nilai"], tanggal_buku(), source_type=BALIK)
        doc = await _simpan(doc_id, status="membatalkan", batal={
            "rolls": rolls, "tetap": tetap, "keluar": 0.0, **jumlah, "alasan": alasan.strip()[:300], "tanpa_jurnal": tanpa, "tanggal": tanggal_buku(),
            "oleh": {"id": actor.get("id") or "", "name": actor.get("name") or ""}, "pada": now_iso()}, batal_gl_status="pending", batal_gl_error="")
        return tampil(await _teruskan_batal(doc))


async def _yang_bisa_kembali(doc: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Roll isian ini dan potongannya yang harganya masih persis isian itu dan masih stok, dengan panjangnya sekarang; sisanya
    beserta sebabnya dan panjangnya yang masih ada."""
    from services.gl_service import OWNED_ROLL_STATUSES
    asli = {r["roll_id"]: r for r in doc["rolls"]}
    kini = {r["id"]: r async for r in db.inventory_rolls.find({"$or": [{"id": {"$in": list(asli)}}, {"hpp_isi.id": doc["id"]}]})}
    kembali, tetap = [], []
    for rid in [*asli, *(i for i in kini if i not in asli)]:
        x = kini.get(rid) or {}
        h, sisa = x.get("hpp_isi") or {}, float(x.get("length_remaining") or 0)
        sebab, ada = "", sisa
        if x.get("status") not in OWNED_ROLL_STATUSES or sisa <= 0:
            sebab, ada = "sudah habis atau keluar", 0.0
        elif x.get("owner_entity_id") != doc["entity_id"]:
            sebab = "sudah milik PT lain"
        elif h.get("id") != doc["id"] or h.get("batal") or x.get("unit_cost") != _sesudah(h, doc["harga"]) or x.get("bs_nilai") or x.get("bs_hapus_id"):
            sebab = "nilainya sudah berubah lewat dokumen lain"
        nomor = {"roll_id": rid, "roll_no": x.get("roll_no") or (asli.get(rid) or {}).get("roll_no") or ""}
        if sebab:
            tetap.append({**nomor, "sebab": sebab, "qty": ada})
        else:
            kembali.append(_segarkan({**nomor, "semula": h.get("lama"), "semula_dasar": h.get("lama_dasar")}, x))
    return kembali, tetap


def _jumlah_batal(rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """`nilai` = nilai buku rollnya sekarang dikurangi nilainya sesudah dikembalikan (ongkos perbaikannya tetap)."""
    sesudah = [to_cents(r["qty"] * harga_roll.satuan({"unit_cost": r["semula"], "base_unit_cost": r["semula_dasar"]})) for r in rolls]
    return {"jumlah_roll": len(rolls), "panjang": round(sum(r["qty"] for r in rolls), 2),
            "nilai": from_cents(sum(to_cents(r["qty"] * _ongkos(r)) for r in rolls) - sum(sesudah))}


async def _teruskan_batal(doc: Dict[str, Any], *, ulang: bool = False) -> Dict[str, Any]:
    from services import costing_service, gl_service as gl, roll_cost_history as rch
    doc = await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}) or doc
    b, did = doc.get("batal") or {}, doc["id"]
    if doc["status"] != "membatalkan":
        return doc
    if not b.get("efek_pada"):
        from services.gl_service import OWNED_ROLL_STATUSES
        kena, lewat, sisa = [], [], b["rolls"]
        while sisa:   # roll yang dipotong tepat saat dibatalkan: potongannya ikut dikembalikan
            k, lw = await _tulis_bersyarat(
                doc, sisa, semua=b["rolls"], kolom="batal.rolls", tanda={"hpp_isi.id": did, "hpp_isi.batal": True},
                boleh=lambda r: {"owner_entity_id": doc["entity_id"], "status": {"$in": OWNED_ROLL_STATUSES}, "hpp_isi.id": did,
                                 "hpp_isi.batal": {"$exists": False}, "bs_nilai": {"$exists": False}, "bs_hapus_id": {"$exists": False}, "merge_into": None},
                tulis=lambda r: {"unit_cost": r["semula"], "base_unit_cost": r["semula_dasar"], "cost_missing": True, "hpp_isi.batal": True})
            kena += k
            lewat += lw
            sudah = {r["roll_id"] for r in (*kena, *lewat)}
            sisa = [r for r in (await _yang_bisa_kembali(doc))[0] if r["roll_id"] not in sudah]
            if sisa:
                b = {**b, "rolls": [*kena, *sisa]}
                await _simpan(did, batal=b)
        await rch.record_banyak([({"id": r["roll_id"], "roll_no": r["roll_no"], "owner_entity_id": doc["entity_id"], "unit_cost": _ongkos(r),
                                   "length_remaining": r["qty"]}, harga_roll.satuan({"unit_cost": r["semula"], "base_unit_cost": r["semula_dasar"]}),
                                  f"{did}:batal:{r['roll_id']}") for r in kena], ALASAN_BATAL,
                                actor=b["oleh"]["name"], ref_type=COLL, ref_id=did, ref_number=doc["nama"], note=b["alasan"])
        costing_service.invalidate_wac_cache()
        kembali = {r["roll_id"] for r in kena}
        tetap = [x for x in (await _yang_bisa_kembali(doc))[1] if x["roll_id"] not in kembali]
        jumlah = _jumlah_batal(kena)
        b = {**b, "rolls": kena, "tetap": tetap, **jumlah, "efek_pada": now_iso(),
             "keluar": round(max(doc["panjang"] - jumlah["panjang"] - sum(x["qty"] for x in tetap), 0.0), 2)}
        doc = await _simpan(did, batal=b)
    hasil = await gl.post_durable(COLL, did, lambda: gl.post_harga_pokok_awal(
        doc_id=did, entity_id=doc["entity_id"], amount=b["nilai"], label=f"{doc['nama']} ({b['jumlah_roll']} roll)", date=b["tanggal"],
        created_by=b["oleh"]["name"], balik=True), source_type=BALIK, source_id=did, field="batal_gl_status", raise_on_fail=ulang,
        tanpa_jurnal=b["tanpa_jurnal"])
    if hasil["gl_status"] == "failed":
        return await db[COLL].find_one({"id": did}, {"_id": 0}) or doc
    return await _simpan(did, status="batal")


# ─── Riwayat ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def tampil(d: Dict[str, Any]) -> Dict[str, Any]:
    b = d.get("batal") or {}
    gagal = d.get("gl_error") if d["status"] == "proses" else d.get("batal_gl_error") if d["status"] == "membatalkan" else ""
    return {"id": d["id"], "nama": d["nama"], "satuan": d["satuan"], "harga": d["harga"], "jumlah_roll": d["jumlah_roll"], "panjang": d["panjang"],
            "nilai": d["nilai"], "ongkos": d.get("ongkos") or 0, "mutu": d.get("mutu") or "", "status": d["status"],
            "dijurnal": not d["tanpa_jurnal"], "tanggal": d["tanggal"], "oleh": d["created_by"]["name"],
            "pada": d["created_at"], "journal_entry_id": d.get("journal_entry_id") or "", "galat": gagal or "",
            "dilewati": len(d.get("dilewati") or []),
            "batal": {"oleh": b["oleh"]["name"], "pada": b["pada"], "alasan": b["alasan"], "jumlah_roll": b["jumlah_roll"], "nilai": b["nilai"],
                      "tetap": len(b["tetap"]), "berubah": sum(1 for x in b["tetap"] if x.get("qty")), "keluar": b.get("keluar") or 0} if b else None}


async def riwayat(entity_id: str, *, page: int = 1, page_size: int = 25) -> Dict[str, Any]:
    from pagination import envelope
    q = {"entity_id": entity_id}
    rows = await db[COLL].find(q, {"_id": 0, "rolls": 0, "batal.rolls": 0}).sort([("created_at", -1), ("id", 1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope([tampil(d) for d in rows], await db[COLL].count_documents(q), page, page_size)
