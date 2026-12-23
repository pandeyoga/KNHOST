"""KODE-GRADE-A (P-14, keputusan pemilik 24 Des 2026) — kode varian grade A yang BELUM berakhiran grade diberi akhiran -A.

Sejak 24 Des 2026 setiap kode varian berakhiran grade, termasuk A: `KF-WV26000001-L-ABC-002-A` (dulu `…-002`). Skrip ini
mengganti kode varian LAMA tanpa akhiran DI TEMPAT (`product_id` tetap; roll, saldo, dokumen, tag tetap tertaut):

  * Cakupan: produk ber-`sku` kode varian format baru (`kode_produk_service.KODE_RE`, ada segmen warna) TANPA akhiran.
    - grade produk (`grade` / `variant_attrs.grade`) A atau kosong → kode baru = kode + `-A`;
    - grade produk BUKAN A tetapi kodenya tanpa akhiran → TIDAK diubah, dilaporkan (`GRADE_BUKAN_A` / `GRADE_BEDA`).
  * `products.sku` diganti; kode lama (HURUF BESAR) masuk `kode_lama[]` (tetap bisa dicari/dipindai/diimpor);
    `updated_at` diperbarui; penanda langkah `kode_grade_a` {kode_lama, kode_baru, at, aktor, selesai}.
  * Salinan operasional SKU diperbarui lewat `kode_migrasi_service._perbarui_salinan` (rfid_tags, inventory_lots, harga
    PT/pelanggan, barang pemasok, pesanan khusus, spesifikasi MD, sampel, kontrak, resep, tarif komisi), plus salinan
    `inventory_rolls.sku` bila ada. Tanda label yang SUDAH ada (`inventory_rolls.label_cetak_ulang.kode_baru` = kode lama
    produk ini) diarahkan ke kode baru supaya padam saat label kode baru tercetak.
  * Dokumen historis TIDAK diubah: job cetak & riwayat cetak label, sesi verifikasi, kunci idempoten, mutasi, dokumen
    transaksi, jejak audit lama.
  * Label fisik TIDAK ditandai cetak ulang (pemilik: label lama dibiarkan; QR label = nomor roll, chip tetap; kode lama
    tanpa akhiran tetap dibaca grade A).
  * Satu audit per produk: `ganti_kode_produk`, source `script`, alasan = keputusan pemilik 24 Des.
  * Bentrok: kode baru sudah dipakai produk LAIN sebagai `sku` atau `kode_lama` → tidak diubah, dilaporkan (`BENTROK`);
    kode lama sudah tercatat sebagai kode lama produk lain (indeks unik `uq_kode_lama`) → `KODE_LAMA_GANDA`.
    Produk yang sedang diproses (`saga_lock`) atau rollnya sedang pindah varian grade (`ganti_varian_op`) dilewati
    (`SEDANG_DIPROSES`) — jalankan ulang sesudahnya.
  * Idempoten: jalan ulang tidak mengubah apa pun; jalan yang terhenti di tengah (sku sudah diganti, salinan/audit belum)
    dilanjutkan dari penanda `kode_grade_a.selesai = false`.

Pemakaian (di kontainer backend, dari `/app/backend`; database dari env `MONGO_URL` + `DB_NAME` / `backend/.env`):

  python scripts/kode_grade_a_akhiran.py                      # UJI COBA (bawaan) — hanya membaca, cetak rencana
  python scripts/kode_grade_a_akhiran.py --terapkan           # MENULIS (sesudah deploy/backup.sh; produksi HANYA atas
                                                              #   perintah pemilik)
  python - --terapkan < scripts/kode_grade_a_akhiran.py       # lewat stdin, mis. `docker exec -i … python -`
  Pilihan: --aktor "Nama pelaku" (bawaan "Claude (perintah pemilik 24 Des 2026)") · --json BERKAS (laporan lengkap).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    ROOT = Path(__file__).resolve().parents[1]
except NameError:   # dijalankan lewat stdin (`python -`): folder kerja = /app/backend
    ROOT = Path.cwd()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pymongo.errors import DuplicateKeyError  # noqa: E402

from core_utils import now_iso  # noqa: E402
from db import db  # noqa: E402

AKSI_AUDIT = "ganti_kode_produk"
SUMBER = "script"
AKTOR_BAWAAN = "Claude (perintah pemilik 24 Des 2026)"
ALASAN = ("Keputusan pemilik 24 Des 2026 (P-14): grade A masuk kode — kode varian grade A diberi akhiran -A di tempat "
          "(product_id tetap; kode lama tanpa akhiran tetap bisa dicari dan dibaca grade A; label fisik lama dibiarkan)")
TANDA = "kode_grade_a"
#: Prasaring Mongo: kode varian format baru TANPA akhiran grade (diperiksa lagi dengan `urai_kode`).
POLA_TANPA_AKHIRAN = r"^\s*[A-Za-z]{2}-[A-Za-z]{2}\d{8}-[LIli]-[A-Za-z0-9]{3}-\d{3}\s*$"
_PROJ = {"_id": 0, "id": 1, "sku": 1, "name": 1, "grade": 1, "variant_attrs": 1, "kode_lama": 1, "saga_lock": 1,
         "status": 1, "template_id": 1, TANDA: 1}
CONTOH = 3


def _grade(v: Any) -> str:
    import domain_registry as dr
    t = str(v or "").strip()
    return (dr.normalize_grade(t)["value"] or t.upper()) if t else ""


def grade_produk(p: Dict[str, Any]) -> set:
    """Himpunan grade (dinormalkan) yang tercatat di produk: `grade` dan `variant_attrs.grade` (kosong diabaikan)."""
    va = p.get("variant_attrs") if isinstance(p.get("variant_attrs"), dict) else {}
    return {g for g in (_grade(p.get("grade")), _grade(va.get("grade"))) if g}


async def _peta_pt() -> Dict[str, Dict[str, str]]:
    """Kode produk PT (sekarang & lama) → {id, nama}."""
    out: Dict[str, Dict[str, str]] = {}
    async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "legal_name": 1, "short_name": 1,
                                                  "kode_produk": 1, "kode_produk_lama": 1}):
        nama = e.get("short_name") or e.get("legal_name") or e["id"]
        for k in [e.get("kode_produk")] + list(e.get("kode_produk_lama") or []):
            k = str(k or "").strip().upper()
            if k and k not in out:
                out[k] = {"id": e["id"], "nama": nama}
    return out


async def _masalah_produk(p: Dict[str, Any], lama: str, baru: str) -> Optional[Dict[str, str]]:
    """Penghalang ganti kode satu produk (None = boleh diganti). Hanya membaca."""
    grades = grade_produk(p)
    if len(grades) > 1:
        return {"kode": "GRADE_BEDA", "pesan": f"grade produk tidak seragam ({', '.join(sorted(grades))}) — rapikan dulu"}
    if grades and grades != {"A"}:
        g = next(iter(grades))
        return {"kode": "GRADE_BUKAN_A", "pesan": (f"grade produk {g} tetapi kodenya tanpa akhiran grade — tidak diubah "
                                                   "otomatis; periksa varian ini (kode seharusnya …-" + g + ")")}
    lain = await db.products.find_one({"id": {"$ne": p["id"]}, "$or": [{"sku": baru}, {"kode_lama": baru}]},
                                      {"_id": 0, "id": 1, "sku": 1, "name": 1})
    if lain:
        return {"kode": "BENTROK", "pesan": (f"kode {baru} sudah dipakai produk lain {lain.get('sku')} "
                                             f"({lain.get('name') or lain['id']}) sebagai SKU/kode lama")}
    # `products.kode_lama` unik (indeks `uq_kode_lama`): kode lama ini sudah tercatat sebagai kode lama produk lain.
    ganda = await db.products.find_one({"id": {"$ne": p["id"]}, "kode_lama": lama.strip().upper()},
                                       {"_id": 0, "id": 1, "sku": 1, "name": 1})
    if ganda:
        return {"kode": "KODE_LAMA_GANDA", "pesan": (f"kode {lama} sudah tercatat sebagai kode lama produk lain "
                                                     f"{ganda.get('sku')} ({ganda.get('name') or ganda['id']})")}
    if p.get("saga_lock"):
        return {"kode": "SEDANG_DIPROSES", "pesan": "produk sedang diproses (saga_lock) — jalankan ulang nanti"}
    roll = await db.inventory_rolls.find_one({"$or": [{"ganti_varian_op.dari": p["id"]}, {"ganti_varian_op.ke": p["id"]}]},
                                             {"_id": 0, "roll_no": 1, "id": 1})
    if roll:
        return {"kode": "SEDANG_DIPROSES", "pesan": (f"roll {roll.get('roll_no') or roll['id']} sedang pindah varian "
                                                     "grade — jalankan ulang sesudah selesai")}
    return None


async def _salinan_roll(pid: str, lama: str, baru: str) -> Dict[str, int]:
    """Salinan `inventory_rolls.sku` (bila ada) + tanda label yang sudah ada yang menunjuk kode lama produk ini."""
    from services.kode_produk_service import kode_setara
    r = await db.inventory_rolls.update_many({"product_id": pid, "sku": {"$exists": True, "$nin": [baru, None, ""]}},
                                             {"$set": {"sku": baru}})
    tanda = padam = 0
    async for roll in db.inventory_rolls.find({"product_id": pid, "label_cetak_ulang.kode_baru": lama},
                                              {"_id": 0, "id": 1, "label_cetak_ulang": 1}):
        cas = {"id": roll["id"], "label_cetak_ulang.kode_baru": lama}
        if kode_setara((roll.get("label_cetak_ulang") or {}).get("kode_lama")) == baru:   # label tercetak = kode ini
            padam += (await db.inventory_rolls.update_one(cas, {"$unset": {"label_cetak_ulang": ""}})).modified_count
        else:
            tanda += (await db.inventory_rolls.update_one(
                cas, {"$set": {"label_cetak_ulang.kode_baru": baru}})).modified_count
    return {"inventory_rolls:sku": r.modified_count, "inventory_rolls:label_cetak_ulang/kode_baru": tanda,
            "inventory_rolls:label_cetak_ulang_padam": padam}


async def _selesaikan(pid: str, lama: str, baru: str, aktor: str, pt_id: str) -> Dict[str, int]:
    """Langkah sesudah `sku` diganti (idempoten): salinan, audit (sekali), penanda selesai."""
    from dependencies import audit
    from services import kode_migrasi_service as kms
    salinan = await kms._perbarui_salinan(pid, baru)
    salinan.update(await _salinan_roll(pid, lama, baru))
    if not await kms._sudah_diaudit(pid, baru):
        await audit(aktor, AKSI_AUDIT, "products", pid,
                    {"kode_lama": lama, "kode_baru": baru, "sebab": "grade_a_akhiran", "keputusan": "P-14 (24 Des 2026)",
                     "salinan": salinan, "label_ditandai": 0},
                    reason=ALASAN, before={"sku": lama}, scope_entity_id=pt_id, source=SUMBER)
    await db.products.update_one({"id": pid, f"{TANDA}.kode_baru": baru},
                                 {"$set": {f"{TANDA}.selesai": True, f"{TANDA}.selesai_at": now_iso()}})
    return salinan


def _baris(p: Dict[str, Any], lama: str, baru: str, pt: str, pt_info: Dict[str, str]) -> Dict[str, Any]:
    return {"product_id": p["id"], "nama": p.get("name") or "", "pt": pt, "pt_nama": pt_info.get("nama", ""),
            "kode_lama": lama, "kode_baru": baru, "status": p.get("status") or "active"}


async def sisa_tanpa_akhiran() -> List[Dict[str, Any]]:
    """Produk berkode varian format baru yang (masih) belum berakhiran grade. Hanya membaca."""
    from services import kode_produk_service as kps
    out = []
    async for p in db.products.find({"sku": {"$regex": POLA_TANPA_AKHIRAN}}, {"_id": 0, "id": 1, "sku": 1, "name": 1,
                                                                             "grade": 1}):
        d = kps.urai_kode(str(p.get("sku") or "").strip().upper())
        if d and d["warna"] and not d["grade"]:
            out.append({"product_id": p["id"], "sku": p.get("sku"), "nama": p.get("name") or "",
                        "grade": p.get("grade") or ""})
    return sorted(out, key=lambda x: str(x["sku"]))


async def jalankan(*, terapkan: bool = False, aktor: str = AKTOR_BAWAAN) -> Dict[str, Any]:
    """Uji coba (bawaan, hanya membaca) atau terapkan. → laporan `{mode, database, ringkasan, per_pt, contoh, rencana,
    diubah, dilanjutkan, masalah, sisa}`."""
    from services import kode_produk_service as kps
    peta_pt = await _peta_pt()
    rencana: List[Dict[str, Any]] = []
    diubah: List[Dict[str, Any]] = []
    dilanjutkan: List[Dict[str, Any]] = []
    masalah: List[Dict[str, Any]] = []
    per_pt: Dict[str, Dict[str, Any]] = {}

    def hitung(pt: str, kunci: str) -> None:
        row = per_pt.setdefault(pt, {"pt": pt, "pt_nama": (peta_pt.get(pt) or {}).get("nama", ""), "kandidat": 0,
                                     "diubah": 0, "dilanjutkan": 0, "masalah": 0})
        row[kunci] += 1

    # 1. Jalan sebelumnya yang terhenti sesudah `sku` diganti → lanjutkan (salinan + audit + penanda).
    async for p in db.products.find({f"{TANDA}.selesai": False}, _PROJ):
        t = p.get(TANDA) or {}
        lama, baru = str(t.get("kode_lama") or ""), str(t.get("kode_baru") or "")
        d = kps.urai_kode(baru)
        if not (lama and baru and d and p.get("sku") == baru):
            masalah.append({**_baris(p, lama, baru, (d or {}).get("pt", ""), {}), "masalah": "PENANDA_RUSAK",
                            "pesan": f"penanda {TANDA} tidak cocok dengan SKU sekarang {p.get('sku')} — periksa manual"})
            continue
        pt = d["pt"]
        baris = _baris(p, lama, baru, pt, peta_pt.get(pt) or {})
        if terapkan:
            baris["salinan"] = await _selesaikan(p["id"], lama, baru, t.get("aktor") or aktor,
                                                 (peta_pt.get(pt) or {}).get("id", ""))
        dilanjutkan.append(baris)
        hitung(pt, "dilanjutkan")

    # 2. Kode varian format baru tanpa akhiran grade.
    calon = [p async for p in db.products.find({"sku": {"$regex": POLA_TANPA_AKHIRAN}}, _PROJ)]
    for p in sorted(calon, key=lambda x: str(x.get("sku") or "")):
        lama = str(p.get("sku") or "")
        d = kps.urai_kode(lama.strip().upper())
        if not (d and d["warna"] and not d["grade"]):
            continue
        pt = d["pt"]
        info = peta_pt.get(pt) or {}
        baru = kps.kode_varian(f"{d['pt']}-{d['kat']}{d['yy']}{d['urut']}-{d['asal']}-{d['sup']}", int(d["warna"]), "A")
        hitung(pt, "kandidat")
        hal = await _masalah_produk(p, lama, baru)
        if hal:
            masalah.append({**_baris(p, lama, baru, pt, info), "masalah": hal["kode"], "pesan": hal["pesan"]})
            hitung(pt, "masalah")
            continue
        baris = _baris(p, lama, baru, pt, info)
        rencana.append(baris)
        if not terapkan:
            continue
        kode_lama = p.get("kode_lama")
        ubah: Dict[str, Any] = {"$set": {"sku": baru, "updated_at": now_iso(), TANDA: {
            "kode_lama": lama, "kode_baru": baru, "at": now_iso(), "aktor": aktor, "selesai": False}}}
        if isinstance(kode_lama, list):
            ubah["$addToSet"] = {"kode_lama": lama.strip().upper()}
        else:   # tidak ada / bukan larik (data lama) → larik baru berisi kode lama (dan nilai teks lama bila ada)
            ubah["$set"]["kode_lama"] = sorted({lama.strip().upper(), str(kode_lama or "").strip().upper()} - {""})
        try:
            res = await db.products.update_one({"id": p["id"], "sku": lama, "saga_lock": {"$exists": False}}, ubah)
        except DuplicateKeyError as exc:   # indeks unik `sku` / `kode_lama`: dipakai produk lain sejak diperiksa
            rencana.pop()
            masalah.append({**baris, "masalah": "BENTROK", "pesan": f"ditolak indeks unik: {str(exc)[:160]}"})
            hitung(pt, "masalah")
            continue
        if not res.modified_count:
            rencana.pop()
            masalah.append({**baris, "masalah": "SEDANG_DIPROSES",
                            "pesan": "produk berubah bersamaan / sedang diproses — jalankan ulang"})
            hitung(pt, "masalah")
            continue
        baris["salinan"] = await _selesaikan(p["id"], lama, baru, aktor, info.get("id", ""))
        diubah.append(baris)
        hitung(pt, "diubah")

    sisa = await sisa_tanpa_akhiran()
    contoh = [f"{b['kode_lama']} → {b['kode_baru']}  ({b['nama']}, PT {b['pt']})"
              for b in (diubah if terapkan else rencana)[:CONTOH]]
    return {"mode": "terapkan" if terapkan else "uji_coba", "database": getattr(db, "name", ""), "aktor": aktor,
            "ringkasan": {"kandidat": sum(r["kandidat"] for r in per_pt.values()), "akan_diubah": len(rencana),
                          "diubah": len(diubah), "dilanjutkan": len(dilanjutkan), "masalah": len(masalah),
                          "sisa_tanpa_akhiran": len(sisa)},
            "per_pt": [per_pt[k] for k in sorted(per_pt)], "contoh": contoh, "rencana": rencana, "diubah": diubah,
            "dilanjutkan": dilanjutkan, "masalah": masalah, "sisa": sisa}


def cetak(lap: Dict[str, Any]) -> None:
    uji = lap["mode"] == "uji_coba"
    print(f"Kode varian grade A → akhiran -A (P-14, 24 Des 2026) · database {lap['database']} · "
          f"{'UJI COBA — tidak ada yang ditulis' if uji else 'TERAPKAN'}")
    r = lap["ringkasan"]
    print(f"  kandidat (kode varian tanpa akhiran): {r['kandidat']} · {'akan diubah' if uji else 'diubah'}: "
          f"{r['akan_diubah'] if uji else r['diubah']} · dilanjutkan (jalan terhenti): {r['dilanjutkan']} · "
          f"masalah: {r['masalah']}")
    print("  per PT:")
    for row in lap["per_pt"] or [{"pt": "-", "pt_nama": "tidak ada", "kandidat": 0, "diubah": 0, "dilanjutkan": 0,
                                  "masalah": 0}]:
        print(f"    {row['pt']:<3} {row['pt_nama'][:28]:<28} kandidat {row['kandidat']:>5} · diubah {row['diubah']:>5} · "
              f"dilanjutkan {row['dilanjutkan']:>3} · masalah {row['masalah']:>3}")
    print("  contoh:")
    for c in lap["contoh"] or ["(tidak ada)"]:
        print(f"    {c}")
    if lap["masalah"]:
        print("  masalah (TIDAK diubah):")
        for m in lap["masalah"][:50]:
            print(f"    [{m['masalah']}] {m['kode_lama']} ({m['nama']}): {m['pesan']}")
        if len(lap["masalah"]) > 50:
            print(f"    … dan {len(lap['masalah']) - 50} lainnya (lihat --json)")
    print(f"  sisa kode varian tanpa akhiran {'saat ini' if uji else 'sesudah terapkan'}: {r['sisa_tanpa_akhiran']}")
    for s in lap["sisa"][:10]:
        print(f"    {s['sku']} ({s['nama']}, grade {s['grade'] or '-'})")
    if uji and r["akan_diubah"]:
        print("  Untuk menerapkan: jalankan deploy/backup.sh dulu, lalu ulangi dengan --terapkan.")


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("--terapkan", action="store_true", help="MENULIS perubahan (bawaan: uji coba, hanya membaca)")
    p.add_argument("--aktor", default=AKTOR_BAWAAN, help=f"nama pelaku di jejak audit (bawaan: {AKTOR_BAWAAN})")
    p.add_argument("--json", default="", metavar="BERKAS", help="tulis laporan lengkap ke berkas JSON")
    a = p.parse_args(argv)
    lap = asyncio.run(jalankan(terapkan=a.terapkan, aktor=(a.aktor or AKTOR_BAWAAN).strip()))
    cetak(lap)
    if a.json:
        Path(a.json).write_text(json.dumps(lap, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"  laporan lengkap: {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
