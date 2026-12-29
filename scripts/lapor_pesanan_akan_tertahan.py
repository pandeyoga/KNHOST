#!/usr/bin/env python3
"""C5 — pesanan berjalan yang akan tertahan begitu versi "syarat bayar di semua jalur" dipasang. HANYA MEMBACA.

    python scripts/lapor_pesanan_akan_tertahan.py                    # semua PT, hanya yang baru tertahan karena versi ini
    python scripts/lapor_pesanan_akan_tertahan.py --pt ent_x         # satu PT
    python scripts/lapor_pesanan_akan_tertahan.py --semua            # juga yang hari ini memang sudah tertahan
    python scripts/lapor_pesanan_akan_tertahan.py --csv daftar.csv   # sekaligus disimpan sebagai berkas

Tiga bagian, terpisah: (1) dibayar GIRO yang belum cair, tertahan lagi sampai cair (PP-28, keputusan pemilik C19); (2) menunggak atau belum bayar;
(3) hanya sebagai bahan keputusan, TIDAK tertahan: yang akan ikut tertahan bila sakelar "Tagihan bergiro tetap telat sampai cair" dinyalakan.
Yang barangnya sudah berangkat semua tidak disebut.

Isinya: nomor, pelanggan, PT, sebabnya, telat berapa hari, dan sudah di gudang atau belum, supaya Finance bisa menagih atau menyiapkan izinnya
lebih dulu. Dijalankan dengan kode versi BARU terhadap basis data yang masih dipakai versi lama (`MONGO_URL`, `DB_NAME`; cukup akun baca).
Penilaiannya fungsi yang sama dengan pintunya (`dispatch_payment_gate.evaluate`, `credit_gate.evaluate`); saldonya dihitung dari dokumen tanpa
disimpan, dan setiap tulisan ke basis data ditolak skrip ini. Menjalankannya pada DATA NYATA = keputusan pemilik (`00_ATURAN_EKSEKUSI.md` §6).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

KOLOM = ("nomor", "pelanggan", "pt", "sebab", "telat_hari", "di_gudang", "jalan_keluar", "baru")
GIRO, TUNGGAK, ANDAI = "giro", "tunggak", "andai"
BAGIAN = {GIRO: "Dibayar giro yang belum cair: tertahan sampai gironya cair, atau diizinkan dengan alasan",
          TUNGGAK: "Menunggak atau belum dibayar",
          ANDAI: "Tidak tertahan. Akan ikut tertahan bila sakelar \"Tagihan bergiro tetap telat sampai cair\" dinyalakan"}
JUDUL = {"nomor": "Nomor", "pelanggan": "Pelanggan", "pt": "PT", "sebab": "Sebabnya", "telat_hari": "Telat (hari)", "di_gudang": "Di gudang",
         "jalan_keluar": "Jalan keluarnya", "baru": "Baru"}
DI_GUDANG = {"confirmed": "sudah", "partially_picked": "sudah, sebagian diambil", "picked": "sudah, siap dikirim", "partially_shipped": "sudah, sebagian terkirim"}
TULISAN = ("insert_one", "insert_many", "update_one", "update_many", "replace_one", "delete_one", "delete_many", "find_one_and_update",
           "find_one_and_replace", "find_one_and_delete", "bulk_write", "create_index", "create_indexes", "drop", "rename")


def tolak_tulisan(koleksi: Any) -> None:
    """Semua tulisan lewat koleksi basis data ini gagal, dari kode mana pun."""
    def gagal(nama):
        def _(*_a, **_k):
            raise RuntimeError(f"Skrip ini hanya membaca; `{nama}` ditolak.")
        return _
    for nama in TULISAN:
        setattr(type(koleksi), nama, gagal(nama))


async def lapor(pt: str = "", semua: bool = False) -> List[Dict[str, Any]]:
    """Baris menurut `KOLOM` + `bagian` (`BAGIAN`), yang paling lama telat dulu. `semua=False`: hanya yang hari ini belum tertahan."""
    from db import db
    from services import credit_gate as cg
    from services import customer_balance_service as cbs
    from services import dispatch_payment_gate as dpg
    from services.fulfillment_status import PRE_FULFILL
    from services.group_partner_service import entity_short
    from services.syarat_kirim import BAYAR, KREDIT, JUDUL as SEBAB
    q: Dict[str, Any] = {"status": {"$in": [*(PRE_FULFILL - {"draft"}), *DI_GUDANG]}, "order_type": {"$ne": "sample"}, **({"entity_id": pt} if pt else {})}
    nama_pt = {e["id"]: entity_short(e) async for e in db.business_entities.find({}, {"_id": 0})}
    saldo: Dict[tuple, Dict[str, Any]] = {}
    TAHAN = (cg.TAHAN, cg.TOLAK)
    cache: Dict[str, Any] = {}
    out = []
    for so in await db.sales_orders.find(q, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(None):
        belum = so["status"] in PRE_FULFILL
        pasangan = (so.get("customer_id") or "", so.get("entity_id") or "")
        if pasangan not in saldo:
            saldo[pasangan] = cbs.with_days(await cbs.compute(*pasangan)) or {}
        st = await dpg.evaluate(so, cache)
        bayar, giro = st["blocked"], bool(st["blocked"] and st["shortfall"] <= st["paid_giro_pending"] + dpg.EPS)   # PP-28 (C19) — tertahan hanya karena gironya belum cair
        tanya = {"customer_id": pasangan[0], "entity_id": pasangan[1], "checkpoint": cg.LEPAS_GUDANG if belum else cg.SURAT_JALAN, "order": so,
                 "saldo": saldo[pasangan]}
        kredit = await cg.evaluate(**tanya)
        alasan = [r["code"] for r in kredit["reasons"] if r["result"] in TAHAN] if kredit["result"] in TAHAN else []
        if so.get("credit_hold") and not alasan:
            alasan = [r.get("code") for r in (so.get("credit_hold_info") or {}).get("reasons") or []] or [KREDIT]
        bagian = GIRO if giro and not alasan else TUNGGAK
        if not bayar and not alasan:
            kredit = await cg.evaluate(**tanya, giro_telat=True) if saldo[pasangan].get("giro_outstanding") else kredit
            if kredit["result"] not in TAHAN:
                continue
            alasan, bagian = [r["code"] for r in kredit["reasons"] if r["result"] in TAHAN], ANDAI
        # Hari ini: pesanan CBD/DP biasa sudah menunggu bayar sebelum ke gudang, dan surat jalannya sudah ditahan; pesanan khusus langsung disiapkan.
        baru = bool(alasan and not so.get("credit_hold")) or bool(bayar and belum and so.get("source_special_order_id")) or giro
        if not baru and not semua:
            continue
        jalan = (["gironya cair, atau izin kirim tanpa lunas" if giro else "pesanan ini dibayar, atau izin kirim tanpa lunas"] if bayar else []) + (
            ["blokirnya dibuka"] if "BLOKIR_MANUAL" in alasan else ["gironya cair, atau izin kredit" if bagian == ANDAI else "tagihan telatnya dibayar, atau izin kredit"] if alasan else [])
        out.append({"nomor": so.get("number") or so["id"], "pelanggan": so.get("customer_name") or "", "pt": nama_pt.get(pasangan[1], pasangan[1]),
                    "sebab": ", ".join((["Giro belum cair" if giro else SEBAB[BAYAR]] if bayar else []) + [SEBAB.get(k, SEBAB[KREDIT]) for k in alasan]),
                    "telat_hari": kredit["overdue"].get("days", 0) if "TELAT" in alasan else 0,
                    "di_gudang": "belum, menunggu barang" if so["status"] == "waiting_stock" else "belum" if belum else DI_GUDANG[so["status"]],
                    "jalan_keluar": "; ".join(jalan), "baru": "ya" if baru else "tidak", "bagian": bagian})
    return sorted(out, key=lambda r: (list(BAGIAN).index(r["bagian"]), r["baru"] != "ya", -r["telat_hari"], r["pt"], r["pelanggan"], r["nomor"]))


async def jalankan(argv=None) -> int:
    p = argparse.ArgumentParser(description="Pesanan berjalan yang akan tertahan syarat bayar sesudah versi C5 dipasang (hanya membaca).")
    p.add_argument("--pt", default="", help="id satu PT")
    p.add_argument("--semua", action="store_true", help="juga yang hari ini memang sudah tertahan")
    p.add_argument("--csv", default="", help="simpan juga ke berkas ini")
    a = p.parse_args(argv)
    from db import db
    tolak_tulisan(db.sales_orders)
    rows = await lapor(a.pt, a.semua)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Bagian", *(JUDUL[k] for k in KOLOM)])
            w.writerows([[BAGIAN[r["bagian"]], *(r[k] for k in KOLOM)] for r in rows])
    for bagian, judul in BAGIAN.items():
        isi = [r for r in rows if r["bagian"] == bagian]
        di = sum(r["di_gudang"].startswith("sudah") for r in isi)
        print(f"\n== {judul}\n   {len(isi)} pesanan, {len({r['pelanggan'] for r in isi})} pelanggan · belum di gudang {len(isi) - di} · sudah di gudang {di}")
        lebar = {k: max(len(JUDUL[k]), *(len(str(r[k])) for r in isi)) if isi else 0 for k in KOLOM}
        for r in [JUDUL, *isi] if isi else ():
            print("  ".join(str(r[k]).ljust(lebar[k]) for k in KOLOM).rstrip())
    print("\nTidak ada yang ditulis.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(jalankan()))
