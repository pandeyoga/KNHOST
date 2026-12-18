"""GLADI SAJA — BUKAN UNTUK PRODUKSI. Menolak berjalan bila DB_NAME tidak berawalan `kn_gladi_`.

Pengganti tangan MANUSIA di gladi OPNAME-LILYSA (salinan produksi `kn_gladi_opname`), supaya alur bisa diuji ujung ke
ujung tanpa layar:
  langkah2             — langkah 2 "Setujui nilai & jurnal seluruh sesi" oleh akun Finance uji (orang BERBEDA dari
                         penyetuju hitungan), dengan alasan biaya nol. Di produksi langkah ini milik PEMILIK di layar.
  cetak-ulang-pertama  — keputusan operator "Cetak ulang" atas label pertama yang tidak pasti (gladi skenario gagal).
  kembalikan-hapus-baris — "Kembalikan" sesi sesudah langkah 1 + batalkan satu baris (uji jalan ulang skrip 1).
Sesi sementara bertanda sama dengan skrip produksi (`opname_lilysa_sesi` = "gladi"), dihapus di akhir.

  docker exec -e DB_NAME=kn_gladi_opname ... python scripts/opname_awal/gladi_bukan_produksi.py langkah2 --api ...
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if not (os.environ.get("DB_NAME") or "").startswith("kn_gladi_"):
    raise SystemExit(f"DITOLAK: skrip gladi hanya untuk DB kn_gladi_* (DB_NAME={os.environ.get('DB_NAME')!r}).")

import lilysa_umum as U  # noqa: E402
from lilysa_umum import db  # noqa: E402


async def langkah2(k: U.Klien, a: argparse.Namespace) -> None:
    s = await U.cari_sesi()
    if not s:
        raise SystemExit("sesi bertanda tidak ada")
    user = await U.cari_akun(a.akun or "finance@kainnusantara.id")
    await k.masuk(user)
    ca = (s.get("registration") or {}).get("count_approval") or {}
    print(f"langkah 2 oleh {user.get('name')} ({user.get('email')}, {user.get('role')}) · sesi {s.get('number')} "
          f"{U.label_status(s)} · hitungan disetujui {ca.get('by')}")
    out = await k.call("POST", f"/registration/sessions/{s['id']}/approve", user=user, json={
        "group_keys": [], "reason": "GLADI langkah 2: nilai & jurnal pendaftaran LILYSA disetujui Finance uji",
        "zero_cost_reason": "GLADI: harga pokok LILYSA belum diketahui (kode & HPP menyusul revisi pemilik)"})
    print(json.dumps({"complete": out.get("complete"), "results": out.get("results"),
                      "status": (out.get("session") or {}).get("status"),
                      "freeze": (out.get("session") or {}).get("freeze")}, indent=1, default=str, ensure_ascii=False))


async def cetak_ulang_pertama(k: U.Klien, a: argparse.Namespace) -> None:
    data = U.muat_data()
    s = await U.cari_sesi()
    ln = await db.initial_registration_lines.find_one({"session_id": s["id"], "note": data["roll"][0]["catatan"]},
                                                      {"_id": 0})
    rid = ((ln or {}).get("result") or {}).get("roll_id")
    job = await db.rfid_print_jobs.find_one({"items.roll_id": rid}, {"_id": 0, "items.zpl": 0},
                                            sort=[("created_at", -1)])
    it = next(i for i in job["items"] if i["roll_id"] == rid)
    user = await U.cari_akun(a.akun)
    await k.masuk(user)
    print(f"putuskan {job['job_number']} item {it['item_id']} ({it.get('status')}) → cetak ulang oleh "
          f"{user.get('name')}")
    out = await k.call("POST", f"/rfid/print-jobs/{job['id']}/items/{it['item_id']}/resolve", user=user, json={
        "action": "reprint",
        "note": "GLADI: label pertama tidak pasti (tanpa balasan ^HV) — label dimusnahkan, cetak ulang",
        "evidence_type": "visual_check", "evidence_ref": "gladi"})
    print(json.dumps(out, indent=1, default=str, ensure_ascii=False))


async def kembalikan_hapus_baris(k: U.Klien, a: argparse.Namespace) -> None:
    """Uji 'jalan ulang melanjutkan': sesi dikembalikan ke Berjalan (langkah 1 gugur) dan SATU baris dibatalkan —
    skrip 1 berikutnya harus menambah tepat baris itu lagi, mengajukan, dan menyetujui hitungan ulang."""
    data = U.muat_data()
    s = await U.cari_sesi()
    user = await U.cari_akun(a.akun)
    await k.masuk(user)
    out = await k.call("POST", f"/registration/sessions/{s['id']}/return", user=user,
                       json={"reason": "GLADI: uji jalan ulang skrip 1 sesudah sesi dikembalikan"})
    print(f"kembalikan {s.get('number')} → {out.get('status')} · count_approval "
          f"{'ada' if (out.get('registration') or {}).get('count_approval') else 'gugur'}")
    note = data["roll"][-1]["catatan"]
    ln = await db.initial_registration_lines.find_one({"session_id": s["id"], "note": note, "status": "draft"},
                                                      {"_id": 0})
    await k.call("DELETE", f"/registration/sessions/{s['id']}/lines/{ln['id']}", user=user)
    print(f"baris dibatalkan: {note}")


async def main(a: argparse.Namespace) -> None:
    k = U.Klien(a.api, "gladi", menit=15)
    aksi = {"langkah2": langkah2, "cetak-ulang-pertama": cetak_ulang_pertama,
            "kembalikan-hapus-baris": kembalikan_hapus_baris}[a.aksi]
    try:
        await aksi(k, a)
    finally:
        await k.tutup()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="GLADI SAJA (DB kn_gladi_*): pengganti tangan manusia di gladi LILYSA")
    ap.add_argument("aksi", choices=["langkah2", "cetak-ulang-pertama", "kembalikan-hapus-baris"])
    ap.add_argument("--api", default=U.API_BAWAAN)
    ap.add_argument("--akun", default="")
    asyncio.run(main(ap.parse_args()))
