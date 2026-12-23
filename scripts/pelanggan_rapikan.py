"""PLG-T13 — rapikan data pelanggan (toko) LAMA agar cocok dengan aturan baru "pelanggan = toko jelas".

    python scripts/pelanggan_rapikan.py                      # baca-saja (bawaan, = --cek): laporan, tidak menulis apa pun
    python scripts/pelanggan_rapikan.py --cek                # sama dengan bawaan
    python scripts/pelanggan_rapikan.py --terapkan           # menulis (data nyata = titik henti H3: hanya pemilik)
    python scripts/pelanggan_rapikan.py --langkah kunci,segmen --json hasil.json

Langkah TULIS (urutan tetap; semuanya idempoten: hanya dokumen yang belum sesuai yang ditulis, putaran kedua = 0 diubah):
  atribusi    pesanan tanpa potret `sales_attribution` diisi dengan rantai YANG SAMA dengan yang dipakai laporan hari ini
              untuk pesanan tanpa potret (`attribute_sales(..., "team_split", owner_at = pemilik toko pada tanggal
              pesanan)`; `merged_from_customer_id` dihormati) + `sales_attribution_sumber: "isi_awal"`. Pesanan pengganti
              retur DILEWATI (komisi memberi 0, `komisi_kb0.kb0`); pesanan yang hasilnya "Tanpa sales" juga dilewati
              (tidak membekukan "tanpa pemilik"; hasil bacanya sama). Wajib sebelum pindah sales massal pertama.
  riwayat     pelanggan tanpa satu pun baris `customer_owner_history` dapat baris `isi_awal` (pemegang & PT kini,
              `valid_from = created_at`, terbuka); `owner_since` diisi bila kosong. Pelanggan `merged`: baris
              TUTUP (`terbuka: False`, `valid_to` = `merged_at`, cadangan `updated_at`, lalu sekarang; `ditutup_karena:
              "gabung"`), seperti yang dibuat alur gabung.
  gabung_beku pelanggan `merged` tanpa `aktivitas_gabung` diberi bekuan belanja pertama (`beku_gabung`, PLG-T12).
  aktivitas   `customer_balance_service.rebuild_all()` (di --cek: dihitung dan dibandingkan, tidak ditulis).
  kunci       `name_key`, `npwp_digits`, `phone` baku (gagal baku → dilaporkan, tidak ditulis), `email` huruf kecil.
  segmen      `segment` kosong/di luar daftar dipetakan dari `type` (Retail/Retailer/Boutique → Retail; Wholesale/
              Wholesaler → Wholesale; Walk-in/Umum → Umum; Distributor; VIP); nilai tak dikenal dilaporkan dan dokumen
              itu tidak disentuh; lalu `$unset type`.
  pembuat     `created_by` → `created_by_id` (cocok `users.id`), `created_by_id`+`created_by_name` (cocok `users.name`),
              atau `created_by_name` saja; `created_by` dibuang.
  usang       `$unset sales_pic, customer_group_id`; buang indeks tak berguna pada `customers` (non-unik, kunci tunggal
              `customer_group_id` atau `code` — `customer_group_id_1`/`code_1`, juga yang berawalan `kn_`); `uq_code` tetap.

LAPORAN SAJA (langkah `laporan`, tidak pernah menulis): calon kembar (nama sama dalam PT & lintas PT, HP sama, NPWP sama),
toko tanpa pemegang, nama tidak sah, toko dengan pesanan hidup 90 hari terakhir di PT ≠ PT pengelola (dampak KP-5).

KODE KELUAR: 0 = selesai tanpa kegagalan; 1 = selesai tetapi ada dokumen yang GAGAL diproses (`gagal` > 0 per langkah,
id dokumen + galat singkat ada di laporan/JSON, rincian `gagal`); 2 = argumen salah (langkah tidak dikenal). Satu dokumen
yang rusak tidak menghentikan langkah: dilaporkan, lalu dokumen lain diteruskan.

Dijalankan di dalam container backend seperti skrip lain (butuh `backend/.env`):
    docker compose -f docker-compose.dev.yml exec backend python /app/scripts/pelanggan_rapikan.py --cek
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

LANGKAH = ("atribusi", "riwayat", "gabung_beku", "aktivitas", "kunci", "segmen", "pembuat", "usang", "laporan")
HARI_KP5 = 90
BATCH = 1000
CONTOH = 10          # contoh per bagian yang dicetak (JSON memuat sampai MAKS_JSON)
MAKS_JSON = 500
ACTOR = {"id": "", "name": "skrip pelanggan_rapikan"}
ALASAN_AWAL = "Isi awal riwayat dari data lama (skrip pelanggan_rapikan)."
REF = "pelanggan_rapikan"

# type lama (huruf kecil) → segmen tertutup. "umum" huruf kecil = Retail, "Umum" kapital = Umum (tabel tugas); lihat `_peta`.
PETA_SEGMEN = {"retail": "Retail", "retailer": "Retail", "boutique": "Retail", "wholesale": "Wholesale",
               "wholesaler": "Wholesale", "walk-in": "Umum", "walkin": "Umum", "walk in": "Umum",
               "distributor": "Distributor", "vip": "VIP"}


def _peta(nilai: Any) -> str:
    """type/segmen lama → segmen tertutup ("" = tidak dikenal). `Umum` (kapital, = segmen) → Umum; `umum` kecil → Retail."""
    teks = str(nilai or "").strip()
    if not teks:
        return ""
    if teks == "Umum":
        return "Umum"
    if teks == "umum":
        return "Retail"
    return PETA_SEGMEN.get(teks.lower(), "")


def _hasil(**kw) -> Dict[str, Any]:
    return {"diperiksa": 0, "diubah": 0, "dilaporkan": 0, "gagal": 0, "rincian": {}, **kw}


def _tambah(h: Dict[str, Any], kunci: str, item: Any) -> None:
    h["rincian"].setdefault(kunci, []).append(item)


async def _coba(h: Dict[str, Any], doc_id: Any, korutin) -> None:
    """Jalankan pekerjaan satu dokumen; galat apa pun dihitung `gagal` + dicatat (id & galat singkat), tidak dilempar."""
    try:
        await korutin
    except Exception as exc:  # noqa: BLE001 — satu dokumen rusak tidak boleh menghentikan langkah
        h["gagal"] += 1
        _tambah(h, "gagal", {"id": str(doc_id or ""), "galat": f"{exc.__class__.__name__}: {str(exc)[:160]}"})


async def _tulis(db, koleksi: str, filt: Dict[str, Any], ops: Dict[str, Any], tulis: bool) -> int:
    """Satu dokumen diubah (1) / akan diubah (1 di --cek). Operasi kosong → 0."""
    if not ops:
        return 0
    if tulis:
        res = await db[koleksi].update_one(filt, ops)
        return int(res.modified_count)
    return 1


def _atau_kosong(*kunci: str) -> Dict[str, Any]:
    return {"$or": [{k: {"$exists": False}} for k in kunci] + [{k: None} for k in kunci] + [{k: []} for k in kunci]}


# ── atribusi ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _atribusi_batch(db, batch: List[Dict[str, Any]], h: Dict[str, Any], tulis: bool) -> None:
    from services.analytics_facts import attribute_sales
    from services.atribusi_sales import pelanggan_asal, pemilik_tanggal_pesanan
    pemilik = await pemilik_tanggal_pesanan(batch)
    cids = sorted({pelanggan_asal(o) for o in batch} - {""})
    cust = {c["id"]: c async for c in db.customers.find({"id": {"$in": cids}}, {"_id": 0, "id": 1,
                                                                                   "assigned_sales_id": 1})}
    uids = sorted({o.get("created_by") or "" for o in batch} - {""})
    users = {u["id"]: u async for u in db.users.find({"id": {"$in": uids}}, {"_id": 0, "id": 1, "role": 1})}
    async def satu(o: Dict[str, Any]) -> None:
        atr = attribute_sales(o, cust.get(pelanggan_asal(o)) or {}, users, "team_split", pemilik.get(o["id"]))
        atr = [(sid, sp) for sid, sp in atr]
        if not atr or all(not sid for sid, _ in atr):
            h["dilaporkan"] += 1
            _tambah(h, "tanpa_sales_dilewati", o.get("number") or o["id"])
            return
        snap = [{"sales_id": sid, "split": round(sp, 6)} for sid, sp in atr]
        filt = {"id": o["id"], **_atau_kosong("sales_attribution")}
        h["diubah"] += await _tulis(db, "sales_orders", filt,
                                    {"$set": {"sales_attribution": snap, "sales_attribution_sumber": "isi_awal"}}, tulis)
    for o in batch:
        await _coba(h, o.get("number") or o["id"], satu(o))


async def langkah_atribusi(db, tulis: bool) -> Dict[str, Any]:
    from services.analytics_facts import snapshot_attribution
    h = _hasil()
    batch: List[Dict[str, Any]] = []
    async for o in db.sales_orders.find(_atau_kosong("sales_attribution"),
                                        {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "merged_from_customer_id": 1,
                                         "created_at": 1, "created_by": 1, "sales_id": 1, "sales_team": 1,
                                         "sales_attribution": 1, "replacement_for_return": 1}):
        if snapshot_attribution(o):
            continue
        h["diperiksa"] += 1
        if o.get("replacement_for_return"):
            h["dilaporkan"] += 1
            _tambah(h, "pengganti_retur_dilewati", o.get("number") or o["id"])
            continue
        batch.append(o)
        if len(batch) >= BATCH:
            await _atribusi_batch(db, batch, h, tulis)
            batch = []
    if batch:
        await _atribusi_batch(db, batch, h, tulis)
    return h


# ── riwayat ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_riwayat(db, tulis: bool) -> Dict[str, Any]:
    from pymongo.errors import DuplicateKeyError
    from core_utils import now_iso
    from services import customer_ownership as co
    h = _hasil()
    punya = set(await db[co.COLL].distinct("customer_id"))
    terbuka = {r["customer_id"]: r.get("valid_from") async for r in db[co.COLL].find({"terbuka": True}, {
        "_id": 0, "customer_id": 1, "valid_from": 1})}
    async def satu(c: Dict[str, Any]) -> None:
        cid = c["id"]
        mulai = co._iso(c.get("created_at")) or now_iso()  # noqa: SLF001
        ubah = False
        if cid not in punya:
            row = co._baris(cid, entity_id=c.get("entity_id") or "", sales_id=c.get("assigned_sales_id") or "",  # noqa: SLF001
                            sales_name=c.get("assigned_sales_name") or "", valid_from=mulai, valid_to=None,
                            kind="isi_awal", reason=ALASAN_AWAL, actor=ACTOR, ref=REF)
            if c.get("status") == "merged":
                # Toko sudah digabung: baris TUTUP (seperti `customer_merge_service._tutup_riwayat`), bukan terbuka.
                # valid_to = `merged_at` → `updated_at` → sekarang; tidak boleh lebih awal dari valid_from.
                tutup = co._iso(c.get("merged_at")) or co._iso(c.get("updated_at")) or now_iso()  # noqa: SLF001
                row.update(valid_to=max(tutup, mulai), terbuka=False, ditutup_karena="gabung",
                           gabung_ke=c.get("merged_into") or "")
            if tulis:
                try:
                    await db[co.COLL].insert_one(dict(row))
                    ubah = True
                except DuplicateKeyError:
                    pass
            else:
                ubah = True
            if row["terbuka"]:
                terbuka[cid] = mulai
        if not c.get("owner_since"):
            ops = {"$set": {"owner_since": terbuka.get(cid) or mulai}}
            if await _tulis(db, "customers", {"id": cid, "owner_since": {"$in": [None, ""]}}, ops, tulis):
                ubah = True
        h["diubah"] += int(ubah)
    async for c in db.customers.find({}, {"_id": 0, "id": 1, "entity_id": 1, "assigned_sales_id": 1,
                                          "assigned_sales_name": 1, "created_at": 1, "owner_since": 1, "status": 1,
                                          "merged_at": 1, "merged_into": 1, "updated_at": 1}):
        h["diperiksa"] += 1
        await _coba(h, c["id"], satu(c))
    return h


# ── gabung_beku ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_gabung_beku(db, tulis: bool) -> Dict[str, Any]:
    from services.customer_activity import beku_gabung
    h = _hasil()
    ids = [c["id"] async for c in db.customers.find({"status": "merged"}, {"_id": 0, "id": 1, "aktivitas_gabung": 1})
           if not c.get("aktivitas_gabung")]
    h["diperiksa"] = await db.customers.count_documents({"status": "merged"})
    async def satu(cid: str) -> None:
        beku = await beku_gabung(cid)
        h["diubah"] += await _tulis(db, "customers", {"id": cid, **_atau_kosong("aktivitas_gabung")},
                                    {"$set": {"aktivitas_gabung": beku}}, tulis)
    for cid in ids:
        await _coba(h, cid, satu(cid))
    return h


# ── aktivitas ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_aktivitas(db, tulis: bool) -> Dict[str, Any]:
    from services import customer_balance_service as cb
    h = _hasil()
    if tulis:
        r = await cb.rebuild_all()
        h["diperiksa"], h["diubah"] = int(r["pairs"]), int(r["changed"])
        return h
    async def satu(cid: str, eid: str) -> None:
        baru = await cb.compute(cid, eid)
        lama = await db[cb.COLL].find_one({"customer_id": cid, "entity_id": eid}, {"_id": 0})
        if cb._beda(baru, lama) or (lama or {}).get("stale"):   # noqa: SLF001
            h["diubah"] += 1
    for cid, eid in await cb._semua_pasangan():   # noqa: SLF001 — --cek: hitung & bandingkan saja, tidak menulis
        h["diperiksa"] += 1
        await _coba(h, f"{cid}/{eid}", satu(cid, eid))
    return h


# ── kunci ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_kunci(db, tulis: bool) -> Dict[str, Any]:
    from services.customer_identity import email_baku, kunci_nama, npwp_digits, phone_baku
    h = _hasil()
    async def satu(c: Dict[str, Any]) -> None:
        sets: Dict[str, Any] = {}
        kn = kunci_nama(c.get("name") or "")
        if (c.get("name_key") or "") != kn:
            sets["name_key"] = kn
        nd = npwp_digits(c.get("npwp") or "")
        if (c.get("npwp_digits") or "") != nd:
            sets["npwp_digits"] = nd
        if c.get("phone"):
            try:
                baku = phone_baku(c["phone"])
                if baku != c["phone"]:
                    sets["phone"] = baku
            except ValueError:
                h["dilaporkan"] += 1
                _tambah(h, "hp_tidak_valid", {"id": c["id"], "nama": c.get("name") or "", "phone": c["phone"]})
        if c.get("email") and email_baku(c["email"]) != c["email"]:
            sets["email"] = email_baku(c["email"])
        h["diubah"] += await _tulis(db, "customers", {"id": c["id"]}, {"$set": sets} if sets else {}, tulis)
    async for c in db.customers.find({}, {"_id": 0, "id": 1, "name": 1, "npwp": 1, "npwp_digits": 1, "phone": 1,
                                          "email": 1, "name_key": 1, "code": 1}):
        h["diperiksa"] += 1
        await _coba(h, c["id"], satu(c))
    return h


# ── segmen ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_segmen(db, tulis: bool) -> Dict[str, Any]:
    from services.customer_identity import SEGMENTS
    h = _hasil()
    async def satu(c: Dict[str, Any]) -> None:
        seg, tipe = c.get("segment"), c.get("type")
        ops: Dict[str, Any] = {}
        if seg not in SEGMENTS:
            baru = _peta(tipe) or _peta(seg)
            if not baru:
                h["dilaporkan"] += 1
                _tambah(h, "segmen_tak_dikenal", {"id": c["id"], "nama": c.get("name") or "", "segment": seg,
                                                  "type": tipe})
                return   # tidak ditulis, `type` dibiarkan
            ops["$set"] = {"segment": baru}
        if "type" in c:
            ops["$unset"] = {"type": ""}
        h["diubah"] += await _tulis(db, "customers", {"id": c["id"]}, ops, tulis)
    async for c in db.customers.find({}, {"_id": 0, "id": 1, "name": 1, "segment": 1, "type": 1}):
        h["diperiksa"] += 1
        await _coba(h, c["id"], satu(c))
    return h


# ── pembuat ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_pembuat(db, tulis: bool) -> Dict[str, Any]:
    h = _hasil()
    async def satu(c: Dict[str, Any]) -> None:
        lama = str(c.get("created_by") or "").strip()
        sets: Dict[str, Any] = {}
        if lama:
            u = await db.users.find_one({"id": lama}, {"_id": 0, "id": 1, "name": 1})
            if u:
                sets = {"created_by_id": u["id"], "created_by_name": u.get("name") or ""}
            else:
                u = await db.users.find_one({"name": lama}, {"_id": 0, "id": 1, "name": 1})
                sets = ({"created_by_id": u["id"], "created_by_name": u.get("name") or lama} if u
                        else {"created_by_name": lama})
            for k in list(sets):   # jangan menimpa isian baru yang sudah ada
                if c.get(k):
                    sets.pop(k)
        ops: Dict[str, Any] = {"$unset": {"created_by": ""}}
        if sets:
            ops["$set"] = sets
        h["diubah"] += await _tulis(db, "customers", {"id": c["id"]}, ops, tulis)
    async for c in db.customers.find({"created_by": {"$exists": True}}, {"_id": 0, "id": 1, "created_by": 1,
                                                                          "created_by_id": 1, "created_by_name": 1}):
        h["diperiksa"] += 1
        await _coba(h, c["id"], satu(c))
    return h


# ── usang ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_usang(db, tulis: bool) -> Dict[str, Any]:
    h = _hasil()
    punya = await db.customers.count_documents({"$or": [{"sales_pic": {"$exists": True}},
                                                         {"customer_group_id": {"$exists": True}}]})
    h["diperiksa"] = await db.customers.count_documents({})
    if punya and tulis:
        res = await db.customers.update_many({}, {"$unset": {"sales_pic": "", "customer_group_id": ""}})
        h["diubah"] += int(res.modified_count)
    else:
        h["diubah"] += punya
    h["rincian"]["indeks_usang"] = []
    for nama, info in (await db.customers.index_information()).items():
        kunci = [k for k, _ in info.get("key") or []]
        if info.get("unique") or len(kunci) != 1 or kunci[0] not in ("customer_group_id", "code"):
            continue
        h["rincian"]["indeks_usang"].append(nama)
        if tulis:
            await db.customers.drop_index(nama)
        h["diubah"] += 1
    return h


# ── laporan (tidak menulis) ──────────────────────────────────────────────────────────────────────────────────────────
def _kelompok(peta: Dict[Any, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [{"kunci": k, "toko": v} for k, v in sorted(peta.items(), key=lambda x: str(x[0])) if len(v) > 1]


async def langkah_laporan(db, tulis: bool) -> Dict[str, Any]:
    from fastapi import HTTPException
    from services.book_date import tanggal_buku
    from services.customer_activity import saring_belanja
    from services.customer_identity import kunci_nama, npwp_digits, periksa_nama_toko, phone_baku
    h = _hasil()
    toko: Dict[str, Dict[str, Any]] = {}
    nama_sama: Dict[Any, List] = {}
    lintas: Dict[Any, List] = {}
    hp: Dict[Any, List] = {}
    npwp: Dict[Any, List] = {}
    tanpa_pemegang, nama_buruk = [], []
    async def satu(c: Dict[str, Any]) -> None:
        if c.get("shared_walk_in") or c.get("status") == "merged":
            return
        ring = {"id": c["id"], "kode": c.get("code") or "", "nama": c.get("name") or "", "pt": c.get("entity_id") or ""}
        kn = kunci_nama(c.get("name") or "")
        if kn:
            nama_sama.setdefault((c.get("entity_id") or "", kn), []).append(ring)
            lintas.setdefault(kn, []).append(ring)
        try:
            if c.get("phone"):
                hp.setdefault(phone_baku(c["phone"]), []).append(ring)
        except ValueError:
            pass
        nd = npwp_digits(c.get("npwp") or "")
        if nd:
            npwp.setdefault(nd, []).append(ring)
        if not c.get("assigned_sales_id"):
            tanpa_pemegang.append(ring)
        try:
            periksa_nama_toko(c.get("name") or "", c.get("pic_name") or "")
        except HTTPException as e:
            nama_buruk.append({**ring, "pic": c.get("pic_name") or "", "kode_galat": e.detail["code"]})
    async for c in db.customers.find({}, {"_id": 0, "id": 1, "code": 1, "name": 1, "pic_name": 1, "entity_id": 1,
                                          "status": 1, "shared_walk_in": 1, "assigned_sales_id": 1, "phone": 1,
                                          "npwp": 1}):
        toko[c["id"]] = c
        h["diperiksa"] += 1
        await _coba(h, c["id"], satu(c))
    lintas_pt = [g for g in _kelompok(lintas) if len({t["pt"] for t in g["toko"]}) > 1]
    h["rincian"]["kembar_nama_dalam_pt"] = _kelompok(nama_sama)
    h["rincian"]["kembar_nama_lintas_pt"] = lintas_pt
    h["rincian"]["kembar_hp"] = _kelompok(hp)
    h["rincian"]["kembar_npwp"] = _kelompok(npwp)
    h["rincian"]["tanpa_pemegang"] = tanpa_pemegang
    h["rincian"]["nama_tidak_sah"] = nama_buruk
    # KP-5: pesanan hidup (definisi belanja) 90 hari terakhir di PT ≠ PT pengelola toko
    batas = tanggal_buku((datetime.now(timezone.utc) - timedelta(days=HARI_KP5)).isoformat())
    per: Dict[Any, int] = {}
    async for o in db.sales_orders.find(saring_belanja(), {"_id": 0, "customer_id": 1, "entity_id": 1,
                                                            "created_at": 1}):
        c = toko.get(o.get("customer_id"))
        if not c or c.get("shared_walk_in") or not o.get("created_at") or not o.get("entity_id"):
            continue
        if o["entity_id"] != (c.get("entity_id") or "") and tanggal_buku(o["created_at"]) >= batas:
            per[(c["id"], o["entity_id"])] = per.get((c["id"], o["entity_id"]), 0) + 1
    h["rincian"]["kp5_pesanan_lintas_pt"] = [
        {"id": cid, "kode": toko[cid].get("code") or "", "nama": toko[cid].get("name") or "",
         "pt_pengelola": toko[cid].get("entity_id") or "", "pt_pesanan": eid, "pesanan": n}
        for (cid, eid), n in sorted(per.items())]
    h["dilaporkan"] = sum(len(v) for k, v in h["rincian"].items() if k != "gagal")
    return h


FUNGSI = {"atribusi": langkah_atribusi, "riwayat": langkah_riwayat, "gabung_beku": langkah_gabung_beku,
          "aktivitas": langkah_aktivitas, "kunci": langkah_kunci, "segmen": langkah_segmen,
          "pembuat": langkah_pembuat, "usang": langkah_usang, "laporan": langkah_laporan}


def _cetak(nama: str, h: Dict[str, Any]) -> None:
    print(f"[{nama}] diperiksa {h['diperiksa']} · diubah {h['diubah']} · dilaporkan {h['dilaporkan']} · "
          f"gagal {h['gagal']}")
    for k, v in h["rincian"].items():
        print(f"  {k}: {len(v)}")
        for x in v[:CONTOH]:
            print(f"    - {json.dumps(x, ensure_ascii=False, default=str)}")
        if len(v) > CONTOH:
            print(f"    … {len(v) - CONTOH} lainnya (lihat --json)")


async def jalankan(argv=None, db=None) -> int:
    ap = argparse.ArgumentParser(description="Rapikan data pelanggan lama (PLG-T13). Bawaan --cek: tidak menulis.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--cek", action="store_true", help="lapor saja (bawaan)")
    g.add_argument("--terapkan", action="store_true", help="menulis, idempoten (data nyata = H3, hanya pemilik)")
    ap.add_argument("--langkah", default=",".join(LANGKAH), help="daftar langkah dipisah koma (bawaan semua)")
    ap.add_argument("--json", dest="json_path", default="", help="tulis hasil lengkap ke berkas JSON ini")
    args = ap.parse_args(argv)
    pilih = [x.strip() for x in args.langkah.split(",") if x.strip()]
    salah = [x for x in pilih if x not in FUNGSI]
    if salah:
        print(f"Langkah tidak dikenal: {', '.join(salah)}. Pilihan: {', '.join(LANGKAH)}")
        return 2
    if db is None:
        from db import db as _db
        db = _db
    tulis = bool(args.terapkan)
    print(("MODE --terapkan: MENULIS." if tulis else "Mode --cek: baca-saja, tidak ada yang ditulis."))
    semua: Dict[str, Any] = {}
    for nama in LANGKAH:   # urutan tetap, apa pun urutan `--langkah`
        if nama in pilih:
            try:
                semua[nama] = await FUNGSI[nama](db, tulis)
            except Exception as exc:  # noqa: BLE001 — langkah runtuh: dicatat, langkah lain tetap jalan
                semua[nama] = _hasil(gagal=1)
                _tambah(semua[nama], "gagal", {"id": "(langkah)", "galat": f"{exc.__class__.__name__}: {str(exc)[:160]}"})
            _cetak(nama, semua[nama])
    if args.json_path:
        isi = {n: {**h, "rincian": {k: v[:MAKS_JSON] for k, v in h["rincian"].items()}} for n, h in semua.items()}
        Path(args.json_path).write_text(json.dumps(isi, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"Hasil ditulis ke {args.json_path}")
    if not tulis:
        print("Mode --cek: tidak ada yang diubah. Pakai --terapkan untuk menulis (data nyata = keputusan pemilik).")
    gagal = sum(h["gagal"] for h in semua.values())
    if gagal:
        print(f"PERHATIAN: {gagal} dokumen/langkah GAGAL (lihat rincian `gagal`); kode keluar 1.")
    return 1 if gagal else 0


def main(argv=None) -> int:
    return asyncio.run(jalankan(argv))


if __name__ == "__main__":
    sys.exit(main())
