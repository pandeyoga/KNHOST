"""UJI-HH (18 Des 2026) — bersihkan kasus uji "Cek muat SO" buatan `siapkan_uji_muat.py`.

  1. Sesi cek muat C5 yang masih TERBUKA untuk SO uji dibatalkan (`POST /outbound/loading-check/{id}/cancel`, Admin
     Gudang, alasan K-14).
  2. Setiap pesanan hidup toko uji (tag `UJI-HH-LILYSA-2026-12-18`) DIBATALKAN (`POST /sales-orders/{id}/cancel`,
     Manajer, alasan tercatat) → reservasi lepas, roll `available`; tag RFID tidak disentuh. Jawaban 202 (pembatalan
     menunggu persetujuan orang lain) → skrip berhenti dan melapor, tidak memutus sendiri. Pesanan yang sudah dikirim →
     tidak disentuh (berhenti).
  3. Batal sesudah pindai-ambil = ERP mengosongkan bin roll (antrean "kembalikan ke rak") → roll dicatat kembali ke
     A1-01 (`POST /inventory/putaway`, Admin Gudang). Roll uji tidak pernah keluar dari rak; bila dipindah saat uji,
     kembalikan fisiknya ke A1-01 DULU.
  4. Toko uji dinonaktifkan (`PATCH /customers/{id}` status inactive). ERP tidak punya hapus pelanggan; toko nonaktif
     tidak bisa dipesan dan tersembunyi dari daftar aktif.
  Periksa akhir: ketiga roll available, tanpa pemegang, di bin A1-01, tag aktif sama; tidak ada sesi cek muat terbuka.
Bawaan = CEK. Aman diulang. Satu-satunya tulisan langsung ke database: sesi sementara (dihapus di akhir).

  docker exec -w /app/backend kn-backend python scripts/opname_awal/bersihkan_uji_muat.py              # CEK
  docker exec -w /app/backend kn-backend python scripts/opname_awal/bersihkan_uji_muat.py --terapkan
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402
import siapkan_uji_muat as S  # noqa: E402
from lilysa_umum import db  # noqa: E402

log = S.log


async def main(a: argparse.Namespace) -> int:
    log(f"[{U.jam()}] UJI-HH bersihkan cek muat · DB {os.environ.get('DB_NAME')} · API {a.api} · "
        f"{'TERAPKAN' if a.terapkan else 'CEK (tanpa ubahan)'}")
    wh = await U.gudang()
    b = U.bin_gudang(wh)
    tag_awal = {r["roll_no"]: r.get("rfid_tag_id") for r in await S.baca_roll(wh["id"])}
    c = await S.cari_toko()
    if not c:
        log("  toko uji tidak ada — tidak ada yang dibersihkan.")
    hidup = await S.so_hidup(c["id"]) if c else []
    for so in hidup:
        if so.get("status") in S.SUDAH_KIRIM:
            raise SystemExit(f"SO {so.get('number')} sudah {so.get('status')} — tidak dibatalkan skrip; urus di ERP.")
    rc = 0
    k = U.Klien(a.api, "bersihkan_uji_muat", menit=30)
    try:
        await k.bersihkan_basi()
        mgr = await U.cari_akun(S.AKUN["manajer"])
        await k.masuk(mgr)
        gdg = await U.cari_akun(S.AKUN["gudang"])
        await k.masuk(gdg)
        for so in hidup:
            async for ss in db.rfid_verify_sessions.find({"kind": "loading_check", "order_id": so["id"],
                                                         "status": "open"}, {"_id": 0, "id": 1}):
                log(f"  1. batalkan sesi cek muat C5 {ss['id']} yang masih terbuka oleh {gdg['email']}")
                if a.terapkan:
                    await k.call("POST", f"/outbound/loading-check/{ss['id']}/cancel", user=gdg,
                                 json={"reason": f"Uji handheld C5 selesai, pesanan uji dibatalkan ({S.TANDA})"})
            log(f"  2. batalkan SO {so.get('number')} (status {so.get('status')}) oleh {mgr['email']}")
            if a.terapkan:
                out = await k.call("POST", f"/sales-orders/{so['id']}/cancel", user=mgr,
                                   json={"reason": f"Pesanan uji handheld C5 selesai diuji — dibatalkan ({S.TANDA})"})
                if (out or {}).get("request") and (out.get("request") or {}).get("status") == "pending":
                    log(f"     pembatalan MENUNGGU persetujuan orang lain ({out.get('message')}) — berhenti.")
                    return 2
        if not hidup and c:
            log("  2. tidak ada SO hidup toko uji.")
        # Batal sesudah pindai-ambil = ERP mengosongkan bin (antrean "kembalikan ke rak", `return_to_rack`). Roll uji
        # TIDAK pernah keluar dari rak A1-01, jadi dicatat kembali ke A1-01 lewat Penempatan Rak resmi.
        for r in await S.baca_roll(wh["id"]):
            if r.get("status") == "available" and not r.get("reserved_ref") and not r.get("bin_id"):
                log(f"  3. tempatkan {r['roll_no']} kembali ke bin A1-01 oleh {gdg['email']} (POST /inventory/putaway)")
                if a.terapkan:
                    await k.call("POST", "/inventory/putaway", user=gdg,
                                 json={"roll_id": r["id"], "bin_id": b["bin_id"]})
            elif not a.terapkan and r.get("reserved_ref"):
                log(f"  3. {r['roll_no']}: sesudah batal, bila bin dikosongkan ERP → tempatkan kembali ke A1-01 "
                    f"oleh {gdg['email']}")
        if c and c.get("status") != "inactive":
            log(f"  4. nonaktifkan toko uji {c['name']} oleh {mgr['email']}")
            if a.terapkan:
                await k.call("PATCH", f"/customers/{c['id']}", user=mgr, json={"data": {"status": "inactive"}})
        elif c:
            log(f"  4. toko uji {c['name']} sudah nonaktif.")
    finally:
        await k.tutup()
    if not a.terapkan:
        log("CEK selesai — tidak ada ubahan. Jalankan dengan --terapkan.")
        return 0
    log("")
    log(f"=== HASIL [{U.jam()}] ===")
    for r in await S.baca_roll(wh["id"]):
        ok = (r.get("status") == "available" and not r.get("reserved_ref") and r.get("bin_id") == b["bin_id"]
              and r.get("rfid_tag_id") == tag_awal[r["roll_no"]] and r["epc"])
        rc = rc if ok else 2
        log(f"  {'OK ' if ok else 'PERIKSA '}{S.ringkas_roll(r, b['bin_id'])}")
    for so in hidup:
        s = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0, "number": 1, "status": 1})
        n = await db.rfid_verify_sessions.count_documents({"kind": "loading_check", "order_id": so["id"],
                                                           "status": "open"})
        t = await db.wms_tasks.distinct("status", {"order_id": so["id"], "flow_type": "outbound"})
        log(f"  SO {s.get('number')} · status {s.get('status')} · tugas gudang {t} · sesi cek muat terbuka {n}"
            + (" — PERIKSA" if n else ""))
    c = await S.cari_toko()
    if c:
        log(f"  toko uji {c['name']} · status {c.get('status')}")
    return rc


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--terapkan", action="store_true", help="jalankan ubahan (bawaan: cek saja)")
    ap.add_argument("--api", default=U.API_BAWAAN, help="alamat API backend yang berjalan")
    sys.exit(asyncio.run(main(ap.parse_args())))
