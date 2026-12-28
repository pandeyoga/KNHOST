"""UJI-HH (18 Des 2026) — siapkan kasus uji handheld C5 "Cek muat SO" di PT Kanda, gudang RCM-WOVEN.

Permintaan pemilik: "buatkan test case yang di handheld … opname, cari dan muat". Opname & Cari roll tidak butuh
persiapan (lihat `README_UJI_HH.md`); skrip ini menyiapkan MUAT: satu SO PT Kanda berisi 3 roll LILYSA bertag
(RL-46582, RL-46583, RL-46584 = label #01–#03, LOT KANDA/LOT-2612-0001, bin A1-01) yang sudah dialokasi & dipick,
sehingga di C5 tugas "Cek muat SO" tampil "Siap muat". TIDAK dikirim (tanpa surat jalan / dispatch).

Alur (semua lewat ENDPOINT RESMI, sesi sementara tanpa sandi — `lilysa_umum.Klien`), tiap langkah oleh perannya:
  1. Toko uji "TOKO UJI HANDHELD · LILYSA (UJI)" dibuat sales PT Kanda (`POST /customers`, pemegang = sales itu,
     tag penanda `UJI-HH-LILYSA-2026-12-18`, tempo NET30). Sudah ada tapi nonaktif → diaktifkan lagi.
  2. SO dibuat sales itu (`POST /sales-orders`, mode roll, 3 roll di atas). Harga = harga daftar produk SAAT INI
     (produk sementara TMP = Rp 0). Harga uji lain = "harga khusus", yang di PT Kanda wajib DUA ORANG (pengaju ≠
     penyetuju) — skrip tidak memainkan kedua orang itu, jadi tidak diajukan.
  3. Admin Sales periksa → Manajer setujui nilai (kontrol `nilai_pesanan` di PT Kanda: satu orang cukup; bila ternyata
     wajib dua orang skrip BERHENTI) → Admin Sales konfirmasi → Admin Gudang rilis tugas (bila tertahan) & scan-pick.
  4. Periksa daftar tugas C5 (`handheld_tasks._list_outbound`, konteks perangkat C5-RCM-WOVEN-1 + akun C5): SO tampil
     siap muat di RCM-WOVEN dengan 3 roll diharapkan.
Penanda: toko dikenali dari tag `UJI-HH-LILYSA-2026-12-18`; SO = pesanan hidup toko itu. Jalan ulang melanjutkan dari
titik berhenti (idempoten). Satu-satunya tulisan langsung ke database: sesi sementara (dihapus di akhir).

  docker exec -w /app/backend kn-backend python scripts/opname_awal/siapkan_uji_muat.py              # CEK (bawaan)
  docker exec -w /app/backend kn-backend python scripts/opname_awal/siapkan_uji_muat.py --terapkan
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402
from lilysa_umum import ApiError, db  # noqa: E402

TANDA = "UJI-HH-LILYSA-2026-12-18"
NAMA_TOKO = "TOKO UJI HANDHELD · LILYSA (UJI)"
ROLL_NO = ("RL-46582", "RL-46583", "RL-46584")
ROLL_ASING = "RL-46585"                       # roll LILYSA ke-4 (bukan daftar SO) untuk uji negatif
C5_KODE = "C5-RCM-WOVEN-1"
TERMIN = "NET30"
AKUN = {"sales": "sales.kanda@kainnusantara.id", "admin_sales": "salesadmin.kanda@kainnusantara.id",
        "manajer": "manager@kainnusantara.id", "gudang": "wh.admin@kainnusantara.id"}
IZIN = {"sales": [("customer", "create"), ("order", "create")],
        "admin_sales": [("order", "verify"), ("order", "confirm")],
        "manajer": [("order", "approve"), ("order", "cancel"), ("customer", "update")],
        "gudang": [("wms", "update"), ("wms", "scan")]}
SUDAH_KIRIM = {"shipped", "partially_shipped", "delivered", "completed", "closed"}


def log(msg: str = "") -> None:
    print(msg, flush=True)


def ekor(epc: str) -> str:
    return f"…{epc[-6:]}" if epc else "-"


# ─── Bacaan keadaan (hanya baca) ─────────────────────────────────────────────────────────────────────────────────────
async def cari_toko() -> Optional[Dict[str, Any]]:
    return await db.customers.find_one({"tags": TANDA, "entity_id": U.PT}, {"_id": 0}, sort=[("created_at", 1)])


async def so_hidup(customer_id: str) -> List[Dict[str, Any]]:
    from services.customer_service import DEAD_STATUSES
    return await db.sales_orders.find({"customer_id": customer_id, "entity_id": U.PT,
                                       "status": {"$nin": sorted(DEAD_STATUSES)}},
                                      {"_id": 0}).sort("created_at", 1).to_list(20)


async def baca_roll(wh_id: str) -> List[Dict[str, Any]]:
    """Ketiga roll uji (PT Kanda, gudang RCM-WOVEN) + EPC tag aktif. Kurang/lebih dari 3 → berhenti."""
    from services.handheld_tasks import epc_map
    rows = await db.inventory_rolls.find(
        {"roll_no": {"$in": list(ROLL_NO)}, "owner_entity_id": U.PT, "warehouse_id": wh_id},
        {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "length_remaining": 1, "unit": 1, "status": 1,
         "bin_id": 1, "reserved_ref": 1, "rfid_tag_id": 1}).to_list(10)
    if sorted(r["roll_no"] for r in rows) != sorted(ROLL_NO):
        raise SystemExit(f"Roll uji di {U.GUDANG_KODE} PT Kanda: ditemukan {[r['roll_no'] for r in rows]} "
                         f"(harus tepat {list(ROLL_NO)}).")
    epc = await epc_map([r["id"] for r in rows])
    for r in rows:
        r["epc"] = epc.get(r["id"], "")
    return sorted(rows, key=lambda r: r["roll_no"])


def ringkas_roll(r: Dict[str, Any], bin_id: str) -> str:
    ref = r.get("reserved_ref") or {}
    return (f"{r['roll_no']} · {r.get('lot')} · {float(r.get('length_remaining') or 0):g} {r.get('unit')} · "
            f"status {r.get('status')}{' · dipegang ' + str(ref.get('number') or ref.get('id')) if ref else ''} · "
            f"{'bin A1-01' if r.get('bin_id') == bin_id else 'BIN LAIN ' + str(r.get('bin_id'))} · EPC {ekor(r['epc'])}")


async def konteks_c5(user: Dict[str, Any]):
    """Konteks yang sama dengan `handheld_core.context` untuk perangkat C5 + akun C5 (tanpa permintaan HTTP)."""
    from entity_scope import allowed_entities_for
    from services import location_scope
    from services.handheld_core import HandheldCtx, device_warehouses
    dev = await db.rfid_devices.find_one({"code": C5_KODE, "type": "handheld"}, {"_id": 0, "api_key": 0,
                                                                                  "api_key_hash": 0})
    if not dev:
        raise SystemExit(f"Perangkat {C5_KODE} tidak ditemukan.")
    whs = await device_warehouses(dev)
    uids = await location_scope.warehouse_ids_for(user)
    whs = whs if uids is None else [w for w in whs if w["id"] in set(uids)]
    return HandheldCtx(dev, user, list(dict.fromkeys(await allowed_entities_for(user))), whs, uids), dev


async def baris_c5(user: Dict[str, Any], order_id: str) -> Optional[Dict[str, Any]]:
    from services.handheld_tasks import _list_outbound
    ctx, _ = await konteks_c5(user)
    return next((r for r in await _list_outbound(ctx, "outbound_so", 300) if r.get("order_id") == order_id), None)


async def pagar_dua_orang() -> List[str]:
    """Langkah yang akan menuntut dua orang berbeda yang dimainkan skrip → alasan berhenti (kosong = aman)."""
    from services import dual_control
    from services.config_resolver import value_of
    out = []
    if await dual_control.butuh_orang_kedua("nilai_pesanan", U.PT, 0.0):
        out.append("persetujuan nilai pesanan PT Kanda wajib dua orang (kontrol.nilai_pesanan)")
    if await value_of("pelanggan.verifikasi_sebelum_order", {"entity_id": U.PT}):
        out.append("pelanggan.verifikasi_sebelum_order menyala: toko uji wajib diverifikasi (kontrol dua orang)")
    return out


# ─── Langkah ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def langkah_toko(k: U.Klien, ak: Dict[str, Dict[str, Any]], terapkan: bool) -> Optional[Dict[str, Any]]:
    c = await cari_toko()
    if c and c.get("status") == "inactive":
        log(f"  1. toko uji {c['name']} NONAKTIF → aktifkan lagi (PATCH status active, oleh {ak['manajer']['email']})")
        if terapkan:
            await k.call("PATCH", f"/customers/{c['id']}", user=ak["manajer"], json={"data": {"status": "active"}})
            c = await cari_toko()
    elif c:
        log(f"  1. toko uji sudah ada: {c['name']} · pemegang {c.get('assigned_sales_name') or c.get('assigned_sales_id')}")
    else:
        log(f"  1. buat toko uji {NAMA_TOKO} oleh {ak['sales']['email']} (tag {TANDA}, tempo {TERMIN})")
        if terapkan:
            out = await k.call("POST", "/customers", user=ak["sales"], json={
                "name": NAMA_TOKO, "pic_name": "Petugas Uji Gudang", "phone": "081218122026", "city": "Bandung",
                "province": "Jawa Barat", "country": "Indonesia", "segment": "Retail", "entity_id": U.PT,
                "address": "Gudang Rancamalang, Bandung — ALAMAT UJI handheld, bukan toko nyata",
                "tags": [TANDA], "alasan_kembar": f"Toko uji handheld C5 (bukan pelanggan nyata) {TANDA}",
                "payment_profile": {"allowed_methods": ["tunai", "tempo"], "default_method": "tempo", "term_days": 30}})
            c = await db.customers.find_one({"id": out["id"]}, {"_id": 0})
    return c


async def langkah_so(k: U.Klien, ak: Dict[str, Dict[str, Any]], c: Optional[Dict[str, Any]],
                     rolls: List[Dict[str, Any]], terapkan: bool) -> Optional[Dict[str, Any]]:
    hidup = await so_hidup(c["id"]) if c else []
    if len(hidup) > 1:
        raise SystemExit(f"Toko uji punya {len(hidup)} pesanan hidup ({[s.get('number') for s in hidup]}) — "
                         "jalankan bersihkan_uji_muat.py dulu.")
    if hidup:
        so = hidup[0]
        log(f"  2. SO uji sudah ada: {so.get('number')} · status {so.get('status')}")
        if so.get("status") in SUDAH_KIRIM:
            raise SystemExit(f"SO {so.get('number')} sudah {so.get('status')} — tidak disentuh.")
        return so
    lain = [r for r in rolls if r.get("reserved_ref") or r.get("status") != "available"]
    if lain:
        raise SystemExit("Roll uji tidak bebas: " + "; ".join(f"{r['roll_no']} {r.get('status')} "
                                                              f"{(r.get('reserved_ref') or {}).get('number', '')}"
                                                              for r in lain))
    q = round(sum(float(r["length_remaining"]) for r in rolls), 2)
    log(f"  2. buat SO PT Kanda oleh {ak['sales']['email']}: {len(rolls)} roll ({q:g} {rolls[0].get('unit')}), "
        f"harga daftar produk, termin {TERMIN}, kirim dari {U.GUDANG_KODE}")
    if not terapkan:
        return None
    from services.analytics_time import now_wib
    so = await k.call("POST", "/sales-orders", user=ak["sales"], json={
        "customer_id": c["id"], "shipping_address_id": ((c.get("addresses") or [{}])[0]).get("id", ""),
        "items": [{"product_id": rolls[0]["product_id"], "quantity": q, "unit": rolls[0].get("unit") or "yard",
                   "purchase_mode": "roll", "qty_rolls": len(rolls),
                   "roll_lines": [{"roll_id": r["id"], "take_qty": r["length_remaining"]} for r in rolls]}],
        "entity_id": U.PT, "payment_term_code": TERMIN, "allow_backorder": False, "confirm_mixed_lot": True,
        "delivery_date": now_wib().date().isoformat()})
    return await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})


async def majukan(k: U.Klien, ak: Dict[str, Dict[str, Any]], oid: str) -> Dict[str, Any]:
    """Periksa (Admin Sales) → setujui nilai (Manajer) → konfirmasi (Admin Sales) → rilis & scan-pick (Admin Gudang)."""
    async def so() -> Dict[str, Any]:
        return await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    s = await so()
    if s["status"] in ("reserved", "waiting_stock", "waiting_approval") and not s.get("verified_at") \
            and not (s.get("verification") or {}).get("verified"):
        log(f"  3a. periksa pesanan oleh {ak['admin_sales']['email']}")
        await k.call("POST", f"/sales-orders/{oid}/review-release", user=ak["admin_sales"],
                     json={"note": f"Pesanan uji handheld C5 (cek muat) — {TANDA}", "hold": True})
        s = await so()
    lain = sorted({p.get("type") for p in s.get("pending_approvals") or []
                   if p.get("status") == "pending" and p.get("type") != "nilai"})
    if lain:
        raise SystemExit(f"SO {s.get('number')} menunggu persetujuan {lain} — diputus orang di Pusat Persetujuan, "
                         "skrip berhenti.")
    if s["status"] in ("reserved", "waiting_stock", "waiting_approval"):
        log(f"  3b. setujui nilai pesanan oleh {ak['manajer']['email']}")
        await k.call("POST", f"/sales-orders/{oid}/approve", user=ak["manajer"],
                     json={"note": f"Pesanan uji handheld C5 — {TANDA}"})
        s = await so()
    if s["status"] == "approved":
        log(f"  3c. konfirmasi pesanan oleh {ak['admin_sales']['email']}")
        await k.call("POST", f"/sales-orders/{oid}/review-release", user=ak["admin_sales"], json={})
        s = await so()
    tugas = await db.wms_tasks.find({"order_id": oid, "flow_type": "outbound"}, {"_id": 0}).to_list(50)
    if not tugas:
        raise SystemExit(f"SO {s.get('number')} status {s.get('status')} {s.get('sub_status') or ''}: belum ada tugas "
                         "ambil gudang — skrip berhenti (periksa tahanan bayar/rilis di ERP).")
    for t in tugas:
        if t.get("status") == "scheduled":
            log(f"  3d. rilis tugas {t.get('id')} oleh {ak['gudang']['email']}")
            await k.call("POST", f"/outbound/tasks/{t['id']}/release", user=ak["gudang"], json={})
        # Sisa ambil = qty tugas − terambil (roll tetap berstatus `committed` sesudah dipick; jalan ulang tidak memindai lagi).
        sisa = float(t.get("quantity") or 0) - float(t.get("picked_qty") or 0)
        if sisa <= 0.01:
            log(f"  3e. tugas {t.get('id')} sudah terambil penuh ({float(t.get('picked_qty') or 0):g} {t.get('unit')}) "
                f"· status {t.get('status')}")
            continue
        sudah = {x.get("roll_id") for x in t.get("scan_log") or [] if x.get("roll_id")}
        for r in await db.inventory_rolls.find({"reserved_ref.id": oid, "product_id": t.get("product_id"),
                                                "warehouse_id": t.get("warehouse_id")},
                                               {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1}
                                               ).sort("roll_no", 1).to_list(50):
            if sisa <= 0.01 or r["id"] in sudah or r["roll_no"] in sudah:
                continue
            log(f"  3e. scan-pick {r['roll_no']} oleh {ak['gudang']['email']}")
            await k.call("POST", f"/outbound/tasks/{t['id']}/scan-pick", user=ak["gudang"], json={},
                         params={"roll_id": r["roll_no"]})
            sisa -= float(r.get("length_remaining") or 0)
    return await so()


# ─── Utama ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def main(a: argparse.Namespace) -> int:
    log(f"[{U.jam()}] UJI-HH siapkan cek muat · DB {os.environ.get('DB_NAME')} · API {a.api} · "
        f"{'TERAPKAN' if a.terapkan else 'CEK (tanpa ubahan)'}")
    wh = await U.gudang()
    b = U.bin_gudang(wh)
    rolls = await baca_roll(wh["id"])
    prod = await db.products.find_one({"id": rolls[0]["product_id"]}, {"_id": 0, "sku": 1, "name": 1, "price": 1})
    if len({r["product_id"] for r in rolls}) != 1 or "LILYSA" not in (prod or {}).get("name", "").upper():
        raise SystemExit(f"Roll uji bukan satu produk LILYSA: {prod}")
    if not all(r["epc"] for r in rolls):
        raise SystemExit("Ada roll uji tanpa tag RFID aktif: " + ", ".join(r["roll_no"] for r in rolls if not r["epc"]))
    log(f"  produk {prod.get('sku')} {prod.get('name')} · harga daftar Rp {float(prod.get('price') or 0):,.0f}")
    for r in rolls:
        log(f"    {ringkas_roll(r, b['bin_id'])}")
    stop = await pagar_dua_orang()
    if stop:
        raise SystemExit("BERHENTI (kontrol dua orang): " + "; ".join(stop))
    ak = {p: await U.cari_akun(e) for p, e in AKUN.items()}
    k = U.Klien(a.api, "siapkan_uji_muat", menit=30)
    try:
        await k.bersihkan_basi()
        for p, u in ak.items():
            await k.masuk(u)
            kurang = [f"{m}.{x}" for m, x in IZIN[p] if not k.boleh(u, m, x)]
            if kurang:
                raise SystemExit(f"Akun {u['email']} ({p}) tidak punya izin {kurang}.")
        ctx, dev = await konteks_c5(ak["gudang"])
        if wh["id"] not in ctx.warehouse_ids or U.PT not in ctx.entity_ids:
            raise SystemExit(f"Akun C5 {ak['gudang']['email']} + {C5_KODE} tidak mencakup {U.GUDANG_KODE}/PT Kanda.")
        log(f"  akun & izin OK · C5 {C5_KODE} ({'aktif' if dev.get('enabled', True) else 'NONAKTIF'}) melayani "
            f"{len(ctx.warehouse_ids)} gudang · akun C5 {ak['gudang']['email']} PT {ctx.entity_ids}")
        c = await langkah_toko(k, ak, a.terapkan)
        so = await langkah_so(k, ak, c, rolls, a.terapkan)
        if not a.terapkan:
            log("  3. periksa → setujui nilai → konfirmasi → rilis & scan-pick 3 roll (tanpa kirim)")
            log("CEK selesai — tidak ada ubahan. Jalankan dengan --terapkan.")
            return 0
        so = await majukan(k, ak, so["id"])
    finally:
        await k.tutup()
    rolls = await baca_roll(wh["id"])
    row = await baris_c5(ak["gudang"], so["id"])
    it = (so.get("items") or [{}])[0]
    log("")
    log(f"=== HASIL [{U.jam()}] ===")
    log(f"SO {so.get('number')} · status {so.get('status')} · toko {so.get('customer_name')} · PT Kanda · kirim "
        f"{so.get('delivery_date') or '-'} · harga Rp {float(it.get('price') or 0):,.0f}/{it.get('unit')} · total "
        f"Rp {float(so.get('grand_total') or 0):,.0f}")
    for r in rolls:
        log(f"  {ringkas_roll(r, b['bin_id'])}")
    if not row:
        log(f"C5: SO TIDAK tampil di daftar 'Cek muat SO' untuk {ak['gudang']['email']} di {C5_KODE}.")
        return 2
    log(f"C5 ({ak['gudang']['email']} · {C5_KODE}): '{row.get('number')}' · {row.get('warehouse_name')} · "
        f"{row.get('status_label')} · siap={row.get('ready')} · {row.get('expected_count')} roll diharapkan · "
        f"{row.get('subtitle')}")
    if not row.get("ready") or row.get("expected_count") != len(ROLL_NO) or row.get("warehouse_id") != wh["id"]:
        log("C5: BELUM SIAP sesuai harapan (siap muat, 3 roll, RCM-WOVEN).")
        return 2
    log("")
    log("Langkah di C5: login " + ak["gudang"]["email"] + " → Beranda → 'Cek muat SO' → pilih " + str(so.get("number"))
        + " (Siap muat) → Mulai sesi → tahan picu dekat label #01–#03 (" + ", ".join(ROLL_NO) + ") → 3 dari 3 cocok "
        "→ Kirim → Selesaikan dokumen (hasil BERSIH). Uji negatif sebelum Selesaikan: pindai juga " + ROLL_ASING +
        " (label #04) → merah 'Bukan daftar kirim · KEMBALIKAN ke rak'. JANGAN dispatch; sesudah uji jalankan "
        "bersihkan_uji_muat.py.")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--terapkan", action="store_true", help="jalankan ubahan (bawaan: cek saja)")
    ap.add_argument("--api", default=U.API_BAWAAN, help="alamat API backend yang berjalan")
    sys.exit(asyncio.run(main(ap.parse_args())))
