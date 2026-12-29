"""NOMOR-ROLL-1 (keputusan pemilik 29 Des 2026) — nomor roll dimulai lagi dari RL-00001.

  * Yang diganti HANYA roll yang belum pernah punya label: status `available`, nomor `RL-<angka>`, tanpa tag (sekarang
    maupun dulu, `rfid_tags.roll_id`), tanpa catatan cetak (`roll_label_prints`), tidak ada di job cetak mana pun, tidak
    dicadangkan, dan belum pernah dipotong. Urutannya sama dengan urutan nomor lama. Roll yang labelnya sudah tercetak
    TIDAK diubah: nomor (juga isi QR) di label fisik harus tetap cocok.
  * `id` roll tetap, jadi saldo, mutasi, dokumen barang masuk, dan riwayat tetap tertaut (semuanya merujuk ID roll).
    Kolom lain tidak disentuh kecuali `updated_at`.
  * Penghitung `number_sequences` (ROLL, RL-) disetel ke jumlah roll yang diganti → barang masuk berikutnya melanjutkan.
    `roll_service.next_roll_no` melompati nomor yang sudah dipakai roll lain (label lama RL-46582 dst.).
  * Satu audit per roll (`ubah_nomor_roll`, source `script`) memuat nomor lama dan baru.
  * Rencana disimpan di `migrations` (id `nomor_roll_dari_1_2026_12_29`) SEBELUM menulis: jalan yang terhenti dilanjutkan
    dengan pasangan nomor yang sama; jalan yang sudah selesai ditolak.

Pemakaian (di kontainer backend, dari `/app/backend`):

  python scripts/nomor_roll_dari_1.py              # UJI COBA (bawaan) — hanya membaca
  python scripts/nomor_roll_dari_1.py --terapkan   # MENULIS (sesudah deploy/backup.sh, HANYA atas perintah pemilik)
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core_utils import now_iso  # noqa: E402
from db import db  # noqa: E402

MIGRASI_ID = "nomor_roll_dari_1_2026_12_29"
AKTOR_BAWAAN = "Claude (perintah pemilik 29 Des 2026)"
ALASAN = "Keputusan pemilik 29 Des 2026: nomor roll dimulai lagi dari 1 untuk roll yang belum punya label"
PENGHITUNG = {"entity_id": "_global", "doc_type": "ROLL", "prefix": "RL-"}
POLA = re.compile(r"^RL-(\d+)$")


def _nomor(n: int) -> str:
    return f"RL-{n:05d}"


async def calon_roll() -> List[Dict[str, Any]]:
    """Roll yang belum pernah punya label, urut nomor lama. Hanya membaca."""
    bertag = set(await db.rfid_tags.distinct("roll_id"))
    tercetak = set(await db.roll_label_prints.distinct("roll_id"))
    di_job = set(await db.rfid_print_jobs.distinct("items.roll_id"))
    berpotongan = {str(s["doc_type"]).split(":", 1)[1] async for s in db.number_sequences.find(
        {"doc_type": {"$regex": "^ROLL_CHILD:"}}, {"_id": 0, "doc_type": 1})}
    out = []
    async for r in db.inventory_rolls.find({"status": "available"}, {
            "_id": 0, "id": 1, "roll_no": 1, "owner_entity_id": 1, "rfid_tag_id": 1, "reserved_ref": 1}):
        no = str(r.get("roll_no") or "")
        if (not POLA.match(no) or r.get("rfid_tag_id") or r.get("reserved_ref") or no in berpotongan
                or r["id"] in bertag or r["id"] in tercetak or r["id"] in di_job):
            continue
        out.append(r)
    return sorted(out, key=lambda r: int(POLA.match(r["roll_no"]).group(1)))


async def jalankan(*, terapkan: bool = False, aktor: str = AKTOR_BAWAAN) -> Dict[str, Any]:
    from dependencies import audit
    mig = await db.migrations.find_one({"id": MIGRASI_ID}, {"_id": 0})
    if mig and mig.get("selesai"):
        return {"mode": "sudah_selesai", "pasangan": mig["pasangan"], "diubah": 0, "masalah": []}
    seq = await db.number_sequences.find_one(PENGHITUNG, {"_id": 0, "last_no": 1})
    if mig:
        pasangan = mig["pasangan"]
    else:
        pasangan = [{"id": r["id"], "pt": r.get("owner_entity_id") or "", "lama": r["roll_no"], "baru": _nomor(i)}
                    for i, r in enumerate(await calon_roll(), 1)]
    masalah: List[str] = []
    if not pasangan:
        masalah.append("tidak ada roll yang belum berlabel")
    if not seq:
        masalah.append("penghitung nomor roll tidak ditemukan")
    ids, baru = {p["id"] for p in pasangan}, [p["baru"] for p in pasangan]
    async for r in db.inventory_rolls.find({"roll_no": {"$in": baru}}, {"_id": 0, "id": 1, "roll_no": 1}):
        if r["id"] not in ids or not mig:
            masalah.append(f"nomor {r['roll_no']} sudah dipakai")
    lap = {"mode": "terapkan" if terapkan else "uji_coba", "pasangan": pasangan, "diubah": 0, "masalah": masalah,
           "penghitung": (seq or {}).get("last_no")}
    if masalah or not terapkan:
        return lap
    if not mig:
        await db.migrations.insert_one({"id": MIGRASI_ID, "pasangan": pasangan, "penghitung_lama": seq["last_no"],
                                        "selesai": False, "aktor": aktor, "applied_at": now_iso()})
        # Penghitung dulu: barang yang masuk bersamaan langsung melanjutkan sesudah nomor yang dipesan di sini.
        await db.number_sequences.update_one(PENGHITUNG, {"$set": {"last_no": len(pasangan), "updated_at": now_iso()}})
    bertag = set(await db.rfid_tags.distinct("roll_id"))
    for p in pasangan:
        if p["id"] in bertag:   # baru diberi tag/dicetak sesudah rencana dibuat → nomornya sudah ada di label
            if not await db.inventory_rolls.find_one({"id": p["id"], "roll_no": p["baru"]}, {"_id": 1}):
                masalah.append(f"{p['lama']} baru diberi tag, nomornya dibiarkan")
            continue
        res = await db.inventory_rolls.update_one(
            {"id": p["id"], "roll_no": p["lama"], "rfid_tag_id": None}, {"$set": {"roll_no": p["baru"], "updated_at": now_iso()}})
        lap["diubah"] += res.modified_count
        if not res.modified_count and not await db.inventory_rolls.find_one({"id": p["id"], "roll_no": p["baru"]}, {"_id": 1}):
            masalah.append(f"{p['lama']} berubah bersamaan, nomornya dibiarkan")
            continue
        if not await db.audit_logs.find_one({"action": "ubah_nomor_roll", "entity_id": p["id"]}, {"_id": 1}):
            await audit(aktor, "ubah_nomor_roll", "inventory_roll", p["id"], {"roll_no": p["baru"]}, reason=ALASAN,
                        before={"roll_no": p["lama"]}, scope_entity_id=p["pt"], source="script")
    await db.migrations.update_one({"id": MIGRASI_ID}, {"$set": {"selesai": True, "selesai_at": now_iso(),
                                                                 "masalah": masalah}})
    return lap


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--terapkan", action="store_true", help="MENULIS perubahan (bawaan: uji coba, hanya membaca)")
    ap.add_argument("--aktor", default=AKTOR_BAWAAN)
    a = ap.parse_args(argv)
    lap = asyncio.run(jalankan(terapkan=a.terapkan, aktor=a.aktor))
    ps = lap["pasangan"]
    print(f"Nomor roll dari 1 · database {getattr(db, 'name', '')} · {lap['mode']} · {len(ps)} roll · diubah {lap['diubah']}")
    for p in ps[:3] + (ps[-2:] if len(ps) > 3 else []):
        print(f"  {p['lama']} -> {p['baru']}")
    for m in lap["masalah"]:
        print(f"  MASALAH: {m}")
    return 1 if lap["masalah"] else 0


if __name__ == "__main__":
    sys.exit(main())
