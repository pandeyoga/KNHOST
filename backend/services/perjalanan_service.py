"""G4-A — perjalanan: satu truk (atau satu serahan ke ekspedisi) yang membawa beberapa kiriman, boleh dari beberapa PT.

Koleksi `perjalanan_kirim` (nomor JLN-…): tanggal, armada/ekspedisi, sopir, dan `muatan[]` = kiriman yang dibawanya
(`order_id` + `rencana_id`). Satu kiriman boleh dibagi ke beberapa perjalanan; tiap muatan lalu menyebut jumlahnya (`baris`).
Muatan tanpa `baris` = semua sisa kiriman itu.

Status: disusun → berangkat → selesai (semua kirimannya selesai), atau batal. Surat jalan tetap terbit per PT per armada
(`services/terbit_sj.py`) dan tiap tujuan tetap punya satu pengiriman logistik (`logistics_deliveries.perjalanan_id`), jadi
tanda terima, gagal kirim, dan kabar ke sales tetap per toko.

Kiriman yang GAGAL di truk lain boleh dimuat lagi dengan surat jalan yang sama (`muatan[].kirim_ulang`, `services/kirim_ulang.py`).
Truk yang isinya kurang dari rencananya baru berangkat sesudah petugasnya menyetujui daftar yang tertinggal (`services/muat_truk.py`).

Gudang asal (`warehouse_id`) = yang dipilih petugasnya, atau terisi sendiri dari surat jalan pertamanya (`isi_gudang`,
`gudang_otomatis`). Yang masih kosong terlihat oleh semua petugas gudang.

Roll yang naik truk ini ada di `muatan[].roll` (ditulis di sini saat pengirimannya dibuat, lalu hanya oleh `daftar_muat` selagi dimuat). Selama
surat jalannya berlaku, isi truk tidak bisa dikurangi di bawah surat jalan itu: batalkan dulu surat jalannya.

ALUR-KIRIM — "Buat pengiriman" memilih roll yang sudah ada di tempat muatnya (Transit, atau gudang yang mengirim langsung) dan memberi nomor surat
jalan (`muatan[].surat`), supaya bisa dicetak dan dibawa sopir. Belum mencatat apa pun. Stok keluar, penjualan, dan tagihan dicatat saat
`berangkat` (truk sendiri dan ekspedisi) atau `serahkan` (diambil pelanggan, memakai kode), lewat `terbit_sj.berlakukan`. Nomor yang batal sebelum
berlaku tercatat di `surat_batal`. Surat jalan versi lama yang belum diangkut boleh ikut (`muatan[].surat_lama`); berangkat tidak mencatatnya dua kali.

Menulis muatan selalu di bawah kunci semua pesanan yang terlibat, dan jumlahnya dihitung ulang di dalam kunci: dua orang
yang memuat kiriman yang sama ke dua truk tidak bisa sama-sama berhasil melebihi isinya.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services import daftar_muat, kirim_ulang, muat_truk, pintu_status
from services import rencana_kirim as rk
from services.doc_events import catat_di_pesanan
from services.pesanan_tuntas import kunci_pesanan

logger = logging.getLogger(__name__)
COLL = "perjalanan_kirim"
BELUM_JALAN = ["prepared", "loaded"]      # pengiriman yang belum berangkat
STATUS = {"disusun": "Disusun", "berangkat": "Dalam perjalanan", "selesai": "Selesai", "batal": "Dibatalkan"}
DIAMBIL = "diambil"
MODE = {"own_fleet": "Armada sendiri", "expedition": "Ekspedisi", DIAMBIL: "Diambil pelanggan"}
MAKS_MUATAN = 60


def _acara(aksi: str, actor: Dict[str, Any], isi: str = "") -> Dict[str, Any]:
    return {"id": new_id("evt"), "aksi": aksi, "oleh": actor.get("name", ""), "pada": now_iso(), "isi": isi}


async def _catat_di_pesanan(p: Dict[str, Any], muatan: Iterable[Dict[str, Any]], kejadian: str, kunci: Any, actor: Dict[str, Any],
                            catatan: str) -> None:
    """Kejadian perjalanan di riwayat tiap pesanan yang dibawanya: satu baris per pesanan, walau kirimannya lebih dari satu."""
    per: Dict[str, List[str]] = {}
    for m in muatan:
        per.setdefault(m["order_id"], []).append(m.get("tujuan") or "")
    for oid, tujuan in per.items():
        ke = "; ".join(x for x in dict.fromkeys(tujuan) if x)
        await catat_di_pesanan(oid, kejadian, f"{p['id']}:{kunci}", f"{p['number']}: {catatan}" + (f" Tujuan {ke}." if ke else ""), aktor=actor)


async def ambil(perjalanan_id: str) -> Dict[str, Any]:
    p = await db[COLL].find_one({"id": perjalanan_id or "__none__"}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Perjalanan tidak ditemukan.")
    return p


# ── pagar: dipakai pintunya dan obrolannya ──────────────────────────────────────────────────────────────────────────
async def pagari(p: Dict[str, Any], ctx: Any, *, ubah: bool = False, gudang_barang: bool = False) -> Optional[List[str]]:
    """Perjalanan milik beberapa PT: boleh dibuka bila salah satu PT-nya terjangkau; mengubahnya butuh semua PT-nya. Sopirnya sendiri
    selalu boleh membukanya. Petugas gudang membuka perjalanan gudangnya dan yang membawa barang gudangnya; mengubahnya hanya dari
    gudang perjalanannya, kecuali `gudang_barang` (menerbitkan surat jalan barangnya sendiri) atau gudang asalnya terisi sendiri. Belum
    punya gudang asal: gudang barang di dalamnya yang mengubahnya.
    Hasilnya id pesanan yang boleh tampil bagi akun bercakupan "milik saya"; `None` = semua muatannya."""
    from services.lingkup_gudang import boleh_di_gudang, wajib_di_gudang
    if not ubah and p.get("driver_user_id") and p["driver_user_id"] == ctx.user.get("id"):
        return None
    pts, boleh = set(p.get("entity_ids") or []), set(ctx.allowed_entity_ids)
    if pts and not (pts <= boleh if ubah else pts & boleh):
        raise HTTPException(status_code=404 if not pts & boleh else 403, detail=(
            "Perjalanan tidak ditemukan." if not pts & boleh else "Perjalanan ini membawa barang PT di luar tugas Anda, jadi tidak bisa Anda ubah."))
    if p.get("warehouse_id") and not ((gudang_barang or not ubah or p.get("gudang_otomatis")) and any(
            [await boleh_di_gudang(ctx, w) for w in await muat_truk.gudang_muatan(p.get("muatan") or [])])):
        await wajib_di_gudang(ctx, p["warehouse_id"], "mengurus perjalanan dari gudang ini")
    elif ubah and not p.get("warehouse_id"):
        await _wajib_gudang_barangnya(p, ctx)
    saya = None if ubah else await pesanan_terlihat(ctx.user)
    if saya is not None and not any(m["order_id"] in saya for m in p.get("muatan") or []):
        raise HTTPException(status_code=403, detail="Perjalanan ini tidak membawa pesanan Anda.")
    return saya


async def _wajib_gudang_barangnya(p: Dict[str, Any], ctx: Any) -> None:
    """P1-B — perjalanan tanpa gudang asal dinilai dari gudang barang kirimannya; tanpa barang (hanya menjemput
    retur) dari lokasi pembuatnya. Tidak diketahui sama sekali (data lama): hanya pemegang semua lokasi."""
    from services.lingkup_gudang import boleh_di_gudang, lingkup_gudang, wajib_di_gudang
    if await lingkup_gudang(ctx) is None:
        return
    gudang = await muat_truk.gudang_muatan(p.get("muatan") or []) or p.get("gudang_ids") or p.get("gudang_pembuat") or []
    if any([await boleh_di_gudang(ctx, w) for w in gudang]):
        return
    if gudang:
        await wajib_di_gudang(ctx, gudang[0], "mengurus perjalanan yang membawa barang gudang ini")
    raise HTTPException(status_code=403, detail="Perjalanan ini belum punya gudang asal, jadi hanya bisa diubah petugas yang memegang semua lokasi.")


async def isi_gudang(perjalanan_id: str) -> None:
    """Gudang asal mengikuti surat jalan pertamanya; kosong lagi bila semuanya dibatalkan sebelum berangkat. Yang dipilih petugasnya
    dan yang sudah berangkat tidak diganti. Aman diulang; nomor versinya tetap, jadi layar yang sedang terbuka tidak ditolak."""
    p = await db[COLL].find_one({"id": perjalanan_id or "__none__"}, {"_id": 0, "id": 1, "status": 1, "muatan": 1, "warehouse_id": 1, "gudang_otomatis": 1})
    semula = (p or {}).get("warehouse_id") or ""
    if not p or (semula and (not p.get("gudang_otomatis") or p["status"] != "disusun")):
        return
    wid = (await muat_truk.gudang_asal([{**p, "warehouse_id": ""}])).get(p["id"], "")
    if wid != semula:
        await db[COLL].update_one({"id": p["id"], "$or": [{"warehouse_id": {"$in": ["", None]}}, {"gudang_otomatis": True}]},
                                  {"$set": {"warehouse_id": wid, "gudang_otomatis": True}})


async def isi_gudang_sj(baris: Iterable[Dict[str, Any]]) -> None:
    """`isi_gudang` untuk semua perjalanan yang membawa surat jalan ini, termasuk yang memuatnya lagi sesudah gagal kirim."""
    baris = list(baris)
    ids = {s["perjalanan_id"] for s in baris if s.get("perjalanan_id")}
    kirim = sorted({s["logistics_id"] for s in baris if s.get("logistics_id")})
    ids |= set(await db[COLL].distinct("id", {"status": "disusun", "muatan.kirim_ulang": {"$in": kirim}})) if kirim else set()
    for pid in sorted(ids):
        await isi_gudang(pid)


async def sebut_gudang(ps: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """{perjalanan: gudang asalnya untuk ditampilkan}. Perjalanan lama yang kosong dibaca dari surat jalannya, datanya tidak diubah."""
    from services.handheld_tasks import wh_names
    asal = await muat_truk.gudang_asal(ps)
    nama = await wh_names(list(asal.values()))
    return {p["id"]: {"warehouse_id": asal.get(p["id"], ""), "gudang_asal": nama.get(asal.get(p["id"], ""), "")} for p in ps}


def label(p: Dict[str, Any]) -> Dict[str, Any]:
    kurir = p.get("mode") == "expedition" and p.get("status") == "berangkat"
    return {**p, "status_label": "Dibawa kurir" if kurir else STATUS.get(p.get("status"), p.get("status")), "mode_label": MODE.get(p.get("mode"), "")}


def sebut(p: Dict[str, Any]) -> str:
    """"B 1234 XY · Asep" atau "JNE Reguler · resi …"."""
    isi = (p.get("vehicle_plate"), p.get("driver_name")) if p.get("mode") == "own_fleet" else (
        p.get("courier_name"), p.get("service_level"), f"resi {p['tracking_no']}" if p.get("tracking_no") else "")
    return " · ".join(x for x in isi if x) or MODE.get(p.get("mode"), "")


# ── armada & sopir ──────────────────────────────────────────────────────────────────────────────────────────────────
async def _pengangkut(isi: Dict[str, Any], perjalanan_id: str = "", lama: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Isian kendaraan + sopir, atau ekspedisi (layanan dan resinya per surat jalan: `_beri_layanan`, `kirim_ekspedisi.isi_resi`). Sopir dan kendaraan boleh dari PT mana pun, dan boleh yang sedang di
    jalan bila tanggalnya sesudah ia pulang (P1-B). Yang tidak diganti di tanggal yang sama tidak dinilai lagi: berangkatnya yang menunggu."""
    from services import logistics_service as lg
    from services import kendaraan_service
    mode = str(isi.get("mode") or "own_fleet")
    if mode not in MODE:
        raise rk.galat("ARMADA_SALAH", "Pilih truk sendiri, ekspedisi, atau diambil pelanggan.")
    out = {"mode": mode, "vehicle_id": "", "vehicle_plate": "", "driver_user_id": "", "driver_name": "", "ekspedisi_id": "",
           "courier_name": "", "service_level": "", "tracking_no": ""}
    if mode == DIAMBIL:
        return out
    if mode == "expedition":
        k = await rk.periksa_kurir({"jenis": "ekspedisi", "ekspedisi_id": isi.get("ekspedisi_id")}, "Perjalanan ini")
        if not k["ekspedisi_id"]:
            raise rk.galat("EKSPEDISI_KOSONG", "Pilih ekspedisinya.")
        # resi yang terlanjur diisi di pengiriman versi lama tetap dibawa ke surat jalannya selama ekspedisinya sama
        return {**out, "ekspedisi_id": k["ekspedisi_id"], "courier_name": k["ekspedisi_nama"],
                "tracking_no": (lama or {}).get("tracking_no") or "" if (lama or {}).get("ekspedisi_id") == k["ekspedisi_id"] else ""}
    lama = lama or {}
    tgl = str(isi.get("tanggal") or lama.get("tanggal") or "")[:10]

    def tetap(kolom: str) -> bool:
        return bool(lama) and lama.get(kolom) == isi.get(kolom) and lama.get("tanggal") == tgl
    try:
        if isi.get("vehicle_id"):
            v = await kendaraan_service.boleh_dipakai(str(isi["vehicle_id"]), perjalanan_id, tanggal=kendaraan_service.BEBAS if tetap("vehicle_id") else tgl)
            out.update({"vehicle_id": v["id"], "vehicle_plate": v["plate"]})
        else:      # PP-03 — truk sewaan: nomor polisinya diketik, karena tidak ada di daftar kendaraan kita
            out["vehicle_plate"] = " ".join(str(isi.get("vehicle_plate") or "").upper().split())[:20]
        if not isi.get("driver_user_id"):
            out["driver_name"] = " ".join(str(isi.get("driver_name") or "").split())[:60]
        else:
            u = await lg.sopir_sah(str(isi["driver_user_id"]))
            if not tetap("driver_user_id"):
                await lg.sopir_kosong(u["id"], "", perjalanan_id, tanggal=tgl)
            out.update({"driver_user_id": u["id"], "driver_name": u.get("name", "")})
    except ValueError as exc:
        raise rk.galat("ARMADA_SALAH", str(exc))
    return out


async def _beri_layanan(muatan: List[Dict[str, Any]], masukan: List[Dict[str, Any]], angkut: Dict[str, Any], bersama: str) -> None:
    """C4 — layanan ekspedisi tiap surat jalan, jadi satu serahan ke kurir boleh berisi Reguler dan Kilat. Tidak disebut di layar = pilihan
    salesnya bila ekspedisinya sama. `bersama` = layanan untuk semua kiriman yang tidak menyebut sendiri."""
    angkut["service_level"] = ""
    for m, x in zip(muatan, masukan):
        m.pop("layanan", None)
        if angkut["mode"] != "expedition":
            continue
        layanan = x.get("layanan") if x.get("layanan") is not None else bersama or None
        if layanan is None:
            order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}) if m["order_id"] else None
            sales = (rk.satu(order, m["rencana_id"]) or {}).get("kurir") or {} if order else {}
            layanan = sales.get("layanan") if sales.get("ekspedisi_id") == angkut["ekspedisi_id"] else ""
        m["layanan"] = (await rk.periksa_kurir({"jenis": "ekspedisi", "ekspedisi_id": angkut["ekspedisi_id"], "layanan": layanan}, m["order_number"] or "Kiriman ini"))["layanan"]
    if len({m.get("layanan") for m in muatan}) == 1:
        angkut["service_level"] = muatan[0].get("layanan") or ""


def layanan(p: Dict[str, Any], m: Dict[str, Any]) -> str:
    """Layanan satu surat jalan; pengiriman dari sebelum layanannya per surat jalan memakai layanan pengirimannya."""
    return str(m["layanan"] if "layanan" in m else p.get("service_level") or "")


async def perkiraan_tiba(p: Dict[str, Any], m: Dict[str, Any]) -> str:
    """Truk sendiri tiba di hari berangkatnya. Lewat ekspedisi ditambah hari terlama layanannya, supaya tidak tampil terlambat sebelum waktunya."""
    from datetime import date, timedelta

    from services import ekspedisi_service
    tgl = p.get("tanggal") or ""
    lama = (await ekspedisi_service.lama_layanan()).get((p.get("ekspedisi_id") or "", layanan(p, m))) if p.get("mode") == "expedition" and tgl else None
    return (date.fromisoformat(tgl) + timedelta(days=lama)).isoformat() if lama else tgl


# ── muatan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _muatan_lain(order_id: str, kecuali: str) -> List[Dict[str, Any]]:
    """Muatan pesanan ini di perjalanan lain yang belum batal."""
    out = []
    async for p in db[COLL].find({"muatan.order_id": order_id, "status": {"$ne": "batal"}, "id": {"$ne": kecuali}},
                                 {"_id": 0, "id": 1, "number": 1, "status": 1, "muatan": 1}):
        out += [{**m, "perjalanan": p["number"], "perjalanan_id": p["id"], "status": p["status"]} for m in p["muatan"] if m["order_id"] == order_id and not m.get("surat_lama")]
    return out


async def _sudah_keluar(order_id: str, rencana_id: str, kecuali: Iterable[str], *, satu: bool, ulang: Iterable[str] = ()) -> Dict[str, float]:
    """{barang: jumlah satuan stok} kiriman ini yang surat jalannya sudah terbit di luar perjalanan yang masih disusun.
    `ulang` = pengiriman gagal yang dibawa lagi, jadi barangnya tidak dihitung keluar."""
    out: Dict[str, float] = {}
    async for s in db.shipments.find({"order_id": order_id, **({} if satu else {"rencana_id": rencana_id}),
                                      "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0, "product_id": 1, "qty": 1, "perjalanan_id": 1,
                                                                                   "logistics_id": 1}):
        if s.get("logistics_id") not in set(ulang) and (not s.get("perjalanan_id") or s["perjalanan_id"] not in set(kecuali)):
            out[s["product_id"]] = round(out.get(s["product_id"], 0.0) + float(s.get("qty") or 0), 2)
    return out


async def _susun_muatan(masukan: List[Dict[str, Any]], perjalanan_id: str, semula: List[Dict[str, Any]], *, mode: str = "own_fleet", tempat: str = "", oleh: str = "") -> List[Dict[str, Any]]:
    """Periksa tiap kiriman: ada, caranya cocok (dikirim atau diambil), belum berangkat, dan tidak dibawa dua truk melebihi isinya. `roll_ids` =
    roll yang dipilih di Siap dimuat; tanpa itu rollnya tetap seperti semula. Dipanggil di bawah kunci semua pesanannya."""
    from services import rencana_keadaan as keadaan
    from services.papan_kirim import JALAN
    if len(masukan) > MAKS_MUATAN:
        raise rk.galat("MUATAN_TERLALU_BANYAK", f"Paling banyak {MAKS_MUATAN} kiriman dalam satu perjalanan.")
    out: List[Dict[str, Any]] = []
    if mode == DIAMBIL and len(masukan) != 1:
        raise rk.galat("SATU_KIRIMAN", "Barang yang diambil pelanggan diserahkan satu kiriman satu kode. Pilih satu kiriman.")
    for urut, m in enumerate(masukan, 1):
        if m.get("surat_lama"):
            out.append({**await _muatan_lama(m, perjalanan_id, semula, mode), "urut": urut})
            continue
        order = await db.sales_orders.find_one({"id": m.get("order_id")}, {"_id": 0})
        r = next((x for x in rk.baca(order) if x["id"] == m.get("rencana_id")), None) if order else None
        if not r:
            raise rk.galat("KIRIMAN_HILANG", "Ada kiriman yang sudah berubah atau dihapus sales. Muat ulang daftarnya.", 409)
        nama = f"{order.get('number', '')} · {order.get('customer_name', '')}"
        if any(x["order_id"] == order["id"] and x["rencana_id"] == r["id"] for x in out):
            raise rk.galat("KIRIMAN_KEMBAR", f"{nama} terpilih dua kali.")
        if order.get("status") in ("cancelled", "expired", "rejected"):
            raise rk.galat("PESANAN_MATI", f"{nama} sudah batal.", 409)
        if order.get("status") not in (*JALAN, "shipped"):     # Keep, menunggu persetujuan, atau sudah sampai
            raise rk.galat("PESANAN_BELUM_SAH", f"{nama} " + ("semua barangnya sudah diterima." if order.get("status") in ("delivered", "done", "completed", "closed")
                                                              else "belum disahkan, jadi barangnya belum boleh dimuat."), 409)
        if r["cara"] == "ambil" and mode != DIAMBIL:
            raise rk.galat("CARA_BEDA", f"{nama} diambil sendiri oleh pelanggan. Pilih Diambil pelanggan, atau ubah dulu cara kirimnya.")
        await keadaan.pastikan_belum_berangkat(order, r["id"])
        per = {b["line_id"]: b for b in r["baris"]}
        baris = []
        for b in m.get("baris") or []:
            asal, q = per.get(str(b.get("line_id") or "")), round(float(b.get("qty") or 0), 4)
            if not asal or q < 0:
                raise rk.galat("MUATAN_SALAH", f"{nama}: ada barang yang tidak termasuk kiriman ini. Muat ulang.")
            if q > 0:
                baris.append({"line_id": asal["line_id"], "qty": q})
        if m.get("baris") and not baris:
            raise rk.galat("MUATAN_KOSONG", f"{nama}: isi jumlah yang dibawa armada ini.")
        if len(baris) == len(per) and all(abs(x["qty"] - float(per[x["line_id"]]["qty"])) <= rk.EPS for x in baris):
            baris = []                                        # membawa semuanya: tidak perlu menyebut jumlah
        lain = [x for x in await _muatan_lain(order["id"], perjalanan_id) if x["rencana_id"] == r["id"]]
        termuat = await daftar_muat.termuat(order["id"], r["id"], [perjalanan_id, *(x["perjalanan_id"] for x in lain)])
        # PP-03 — truk yang surat jalannya sudah terbit hanya mengunci yang benar-benar dimuatnya (dihitung `_sudah_keluar`); sisanya bebas disusun
        disusun = [x for x in lain if x["status"] == "disusun" and x["perjalanan_id"] not in termuat]
        lama_ini = next((x for x in semula if x["order_id"] == order["id"] and x["rencana_id"] == r["id"] and not x.get("surat_lama")), None)
        rolls = None
        if m.get("roll_ids") is not None and not (perjalanan_id in termuat and {x["roll_id"] for x in ((lama_ini or {}).get("roll") or {}).get(tempat) or []} == set(m["roll_ids"])):
            if perjalanan_id in termuat:
                raise rk.galat("SJ_SUDAH_TERBIT", f"Surat jalan {nama} untuk pengiriman ini sudah berlaku, jadi rollnya tidak bisa diganti. Batalkan dulu surat jalannya.", 409)
            rolls, baris = await _dari_roll(order, r, list(m["roll_ids"]), tempat, perjalanan_id, nama)
        semua_lain = next((x for x in disusun if not x.get("baris")), None)
        gagal, gabungan = await kirim_ulang.cari(order, r["id"])
        if gagal and mode == DIAMBIL:
            raise rk.galat("GAGAL_LALU_DIAMBIL", f"{nama} pernah gagal dikirim ({gagal[0]['number']}) dan barangnya masih memakai surat jalan itu. Tetapkan dulu kirimannya "
                                                 "menjadi ambil sendiri, lalu serahkan dari pengiriman itu.", 409)
        if lama_ini and _tetap_menurut_sj(lama_ini, baris, r, termuat.get(perjalanan_id)):      # isinya sudah tertulis di surat jalannya
            out.append({**lama_ini, "id": m.get("id") or lama_ini["id"], "order_number": order.get("number", ""), "customer_name": order.get("customer_name", ""),
                        "tujuan": r["alamat_ringkas"], "kota": r["kota"], "baris": baris, "urut": urut})
            continue
        if disusun and ((semua_lain and not (lama_ini and baris and perjalanan_id not in termuat)) or not (baris or gagal)):
            raise rk.galat("SUDAH_DIMUAT", f"{nama} sudah masuk perjalanan {(semua_lain or disusun[0])['perjalanan']}. Untuk membaginya ke "
                                           "dua armada, isi jumlah yang dibawa masing-masing.", 409)
        keluar = await _sudah_keluar(order["id"], r["id"], {x["perjalanan_id"] for x in disusun} | {perjalanan_id} - {""}, satu=not rk.dipecah(order),
                                     ulang=() if baris else [x["id"] for x in gagal])
        sisa_semua = 0.0
        for b in per.values():
            dibawa = sum(float(x["qty"]) for y in disusun for x in y.get("baris") or [] if x["line_id"] == b["line_id"])
            faktor = b["qty_dasar"] / float(b["qty"]) if float(b["qty"]) else 1.0
            pakai = min(keluar.get(b["product_id"], 0.0), b["qty_dasar"])
            keluar[b["product_id"]] = round(keluar.get(b["product_id"], 0.0) - pakai, 2)
            sisa = max(0.0, float(b["qty"]) - dibawa - pakai / faktor)
            sisa_semua += sisa
            minta = sum(x["qty"] for x in baris if x["line_id"] == b["line_id"])
            tetap = any(y["line_id"] == b["line_id"] and y["qty"] >= minta - rk.EPS for y in (lama_ini or {}).get("baris") or [])
            # truk lain boleh membawa lebih kurang dari satu roll; mengganti sopir tidak menagihnya di sini. Roll yang dipilih memang ada dan belum di truk
            # mana pun, jadi rencana jumlah truk lain tidak menahannya (roll tidak dipotong demi pas dengan rencananya)
            if minta > sisa + rk.EPS and not tetap and not rolls:
                di = ", ".join(dict.fromkeys(y["perjalanan"] for y in lain))
                if gagal:
                    raise rk.galat("GAGAL_DIBAWA_UTUH", f"{nama} gagal kirim. Barangnya dibawa utuh menurut surat jalannya, jadi pilih Bawa "
                                                        "semuanya. Untuk membaginya, batalkan dulu surat jalannya.", 409)
                raise rk.galat("MUATAN_LEBIH", f"{nama}: {b['product_name']} tinggal {round(sisa, 2):g} {b['unit']} yang belum dimuat"
                               + (f" ({di})." if di else "."), 409)
        if sisa_semua <= rk.EPS and not (perjalanan_id and lama_ini):
            if gabungan:
                raise rk.galat("GAGAL_GABUNGAN", f"{nama} gagal kirim bersama kiriman lain ({gabungan[0]['number']}). Batalkan surat jalannya "
                                                 "dulu, lalu terbitkan lagi untuk truk ini.", 409)
            raise rk.galat("SUDAH_DIKIRIM", f"{nama}: semua barangnya sudah dikirim.", 409)
        out.append({"id": m.get("id") or (lama_ini or {}).get("id") or new_id("mu"), "order_id": order["id"], "order_number": order.get("number", ""),
                    "customer_name": order.get("customer_name", ""), "entity_id": order.get("entity_id", ""),
                    "rencana_id": r["id"], "tujuan": r["alamat_ringkas"], "kota": r["kota"], "baris": baris, "urut": urut,
                    **_isi_surat(lama_ini or {}, rolls, tempat, oleh),
                    # yang gagal diantar ikut truk ini dengan surat jalan lamanya, juga bila bersamanya ada barang baru yang dipilih rollnya
                    **({"kirim_ulang": [x["id"] for x in gagal]} if gagal and (rolls or not baris) else {})})
    return out


def _isi_surat(lama: Dict[str, Any], rolls: Optional[List[str]], tempat: str, oleh: str) -> Dict[str, Any]:
    """Roll dan surat jalan muatan ini sesudah disimpan. Rollnya diganti → surat yang sudah dicetak menjadi cetakan berikutnya, nomornya tetap."""
    tetap = {k: lama[k] for k in ("roll", "surat", "dipilih") if lama.get(k)}
    if rolls is None:
        return tetap
    if not rolls:
        return {k: v for k, v in tetap.items() if k == "surat"}
    ada = {x["roll_id"]: x for x in (lama.get("roll") or {}).get(tempat) or []}
    if set(ada) == set(rolls):
        return tetap
    s = lama.get("surat")
    return {"roll": {tempat: [ada.get(i) or {"roll_id": i, "oleh": oleh, "pada": now_iso(), "cara": "pilih"} for i in rolls]}, "dipilih": rolls,
            **({"surat": {**s, "cetakan": int(s.get("cetakan") or 1) + 1}} if s else {})}


async def _dari_roll(order: Dict[str, Any], r: Dict[str, Any], roll_ids: List[str], tempat: str, perjalanan_id: str, nama: str) -> Any:
    """(roll yang sah, jumlah per baris pesanannya) dari roll yang dipilih di Siap dimuat. Rollnya harus sudah ada di tempat muatnya, belum di
    pengiriman lain, dan tidak sedang ditahan."""
    from services.loading_check_service import roll_siap
    from services.roll_ditolak_pesanan import periksa_kirim
    minta = list(dict.fromkeys(roll_ids))
    if not minta:
        return [], []
    siap = {x["id"]: x for x in await roll_siap(order["id"], tempat, r["id"], so=order)}
    lain = {x["roll_id"]: t for t in await daftar_muat.truk(order, r["id"], tempat) if t["perjalanan_id"] != perjalanan_id for isi in t["roll"].values() for x in isi}
    salah = [i for i in minta if i not in siap or i in lain]
    if salah:
        no = [x.get("roll_no") or x["id"] async for x in db.inventory_rolls.find({"id": {"$in": salah}}, {"_id": 0, "id": 1, "roll_no": 1})] or salah
        di = next((lain[i]["number"] for i in salah if i in lain), "")
        raise rk.galat("SUDAH_DIMUAT" if di else "ROLL_BERUBAH", f"{nama}: roll {', '.join(no[:5])} " + (f"sudah masuk pengiriman {di}." if di else "tidak lagi siap dimuat di sini.") + " Muat ulang daftarnya.", 409)
    await periksa_kirim(order["id"], tempat, minta)
    muat: Dict[str, float] = {}
    for i in minta:
        muat[siap[i]["product_id"]] = muat.get(siap[i]["product_id"], 0.0) + float(siap[i]["length_remaining"])
    baris = []
    for b in r["baris"]:
        q = min(muat.get(b["product_id"], 0.0), float(b["qty_dasar"]))
        muat[b["product_id"]] = muat.get(b["product_id"], 0.0) - q
        if q > rk.EPS:
            baris.append({"line_id": b["line_id"], "qty": round(float(b["qty"]) * q / float(b["qty_dasar"]), 4)})
    return minta, baris


async def _muatan_lama(m: Dict[str, Any], perjalanan_id: str, semula: List[Dict[str, Any]], mode: str) -> Dict[str, Any]:
    """Surat jalan versi lama (atau kirim balik retur) yang sudah berlaku tetapi belum diangkut: ikut pengiriman ini apa adanya."""
    no = str(m["surat_lama"])
    ada = next((x for x in semula if (x.get("surat_lama") or {}).get("shipment_no") == no), None)
    if ada:
        return ada
    sj = await db.shipments.find({"shipment_no": no, "logistics_id": {"$in": [None, ""]}, "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0}).to_list(None)
    if not sj:
        raise rk.galat("SURAT_LAMA_BERUBAH", f"{no} sudah diangkut pengiriman lain atau dibatalkan. Muat ulang daftarnya.", 409)
    if await db[COLL].find_one({"status": "disusun", "id": {"$ne": perjalanan_id}, "muatan.surat_lama.shipment_no": no}, {"_id": 1}):
        raise rk.galat("SUDAH_DIMUAT", f"{no} sudah masuk pengiriman lain. Muat ulang daftarnya.", 409)
    oid = sj[0].get("order_id") or sj[0].get("ref_order_id") or ""
    order = await db.sales_orders.find_one({"id": oid}, {"_id": 0}) or {}
    ambil = (sj[0].get("fulfillment_method") or order.get("fulfillment_method") or "kirim") == "ambil"
    if ambil != (mode == DIAMBIL):
        raise rk.galat("CARA_BEDA", f"{no} tercatat {'diambil pelanggan' if ambil else 'dikirim'}. Buat pengirimannya terpisah.")
    ke = sj[0].get("ship_to") or {}
    return {"id": new_id("mu"), "order_id": oid, "order_number": sj[0].get("order_number") or order.get("number", ""), "customer_name": order.get("customer_name") or sj[0].get("customer_name", ""),
            "entity_id": sj[0].get("entity_id", ""), "rencana_id": sj[0].get("rencana_id") or (rk.id_pasti(order) if order else ""), "tujuan": "" if ambil else rk.ringkas_alamat(ke), "kota": ke.get("city") or "", "baris": [],
            "surat_lama": {"shipment_no": no, "shipment_ids": [s["id"] for s in sj]},
            "surat": {"nomor": no, "batch_id": sj[0].get("batch_id") or "", "delivery_id": new_id("lgs"), "cetakan": 1, "lama": True}}


async def _beri_nomor(muatan: List[Dict[str, Any]], oleh: str) -> None:
    """Nomor surat jalan lahir begitu rollnya dipilih, supaya bisa dicetak. Satu kiriman satu PT satu nomor."""
    from services.shipment_service import _next_shipment_no
    for m in muatan:
        if m.get("roll") and not m.get("surat"):
            m["surat"] = {"nomor": await _next_shipment_no(m["entity_id"]), "batch_id": new_id("shb"), "delivery_id": new_id("lgs"), "cetakan": 1, "dibuat_pada": now_iso(), "oleh": oleh}


def _surat_batal(m: Dict[str, Any], sebab: str, actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Catatan nomor yang batal sebelum berlaku, jadi lompatan nomornya ada penjelasannya."""
    s = m.get("surat")
    return [{"nomor": s["nomor"], "order_id": m["order_id"], "order_number": m["order_number"], "sebab": sebab, "pada": now_iso(), "oleh": actor.get("name", "")}] if s and not s.get("lama") else []


def _tetap_menurut_sj(lama: Dict[str, Any], baris: List[Dict[str, Any]], r: Dict[str, Any], termuat: Optional[Dict[str, float]]) -> bool:
    """Truk ini sudah punya surat jalan, dan isinya tidak diubah atau tidak melebihi yang tertulis di surat jalannya: tidak ada lagi yang
    diperebutkan dengan truk lain. Mengganti sopirnya tetap bisa walau sisanya sudah disusun ke truk berikutnya."""
    if not termuat:
        return False
    if {b["line_id"]: b["qty"] for b in lama.get("baris") or []} == {b["line_id"]: b["qty"] for b in baris}:
        return True
    return bool(baris) and all(q <= termuat.get(pid, 0.0) + rk.EPS for pid, q in daftar_muat.jatah(r, baris).items())


async def _tidak_di_bawah_sj(lama: Dict[str, Any], muatan: List[Dict[str, Any]]) -> None:
    """PP-03 (PG-976) — jumlah yang dibawa tidak boleh lebih kecil daripada surat jalan yang sudah terbit untuk truk ini."""
    for m in muatan:
        sj = await daftar_muat.terbit(m["order_id"], m["rencana_id"], [lama["id"]])
        if not sj or not m["baris"]:
            continue
        r = rk.satu(await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}), m["rencana_id"])
        semula = next((x for x in lama["muatan"] if x["order_id"] == m["order_id"] and x["rencana_id"] == m["rencana_id"]), {}).get("baris") or []
        dulu, baru = daftar_muat.jatah(r, semula), daftar_muat.jatah(r, m["baris"])
        per: Dict[str, List[Any]] = {}
        for s in sj:
            per.setdefault(s["product_id"], [0.0, s.get("unit") or "", s["shipment_no"]])[0] += float(s.get("qty") or 0)
        for pid, (jumlah, satuan, nomor) in per.items():
            turun = not semula or baru.get(pid, 0.0) < dulu.get(pid, 0.0) - rk.EPS
            if turun and jumlah > baru.get(pid, 0.0) + rk.EPS:
                from core_utils import qty_num_id
                raise rk.galat("SJ_SUDAH_TERBIT", f"Surat jalan {nomor} ({m['order_number']}) untuk truk ini memuat {qty_num_id(round(jumlah, 2))} {satuan}. Batalkan dulu surat "
                                                  "jalannya, baru kurangi isi truknya.", 409)


def _isi_truk(muatan: List[Any], jemput: List[Any]) -> str:
    return f"{len(muatan)} kiriman" + (f" dan {len(jemput)} jemput retur" if jemput else "")


async def simpan(isi: Dict[str, Any], actor: Dict[str, Any], perjalanan_id: str = "") -> Dict[str, Any]:
    """"Buat pengiriman", satu-satunya pintunya: buat atau ubah pengiriman yang belum berangkat. Kiriman yang belum ditetapkan, atau tanggal/kurirnya
    berbeda dari rencana sales, ikut ditetapkan di sini (berbeda → `alasan` wajib dan sales diberi tahu). Muatan yang menyebut rollnya langsung
    mendapat nomor surat jalan; tanpa roll = merencanakan saja."""
    from services import jemput_retur, location_scope, logistics_service
    lama = await ambil(perjalanan_id) if perjalanan_id else None
    if lama and lama["status"] != "disusun":
        raise rk.galat("SUDAH_BERANGKAT", f"Perjalanan {lama['number']} {STATUS[lama['status']].lower()}, jadi tidak bisa diubah.", 409)
    if lama and int(isi.get("versi") or 0) != lama["versi"]:
        raise rk.galat("STATE_CHANGED", f"Perjalanan {lama['number']} baru saja diubah {lama.get('diubah_oleh') or 'orang lain'}. "
                                        "Muat ulang lalu coba lagi.", 409)
    masukan = list(isi.get("muatan") or [])
    semula = (lama or {}).get("jemput") or []
    mau_jemput = [j["return_id"] for j in semula] if isi.get("jemput") is None else list(isi["jemput"])
    ids = {str(m.get("order_id") or "") for m in masukan} | {m["order_id"] for m in (lama or {}).get("muatan") or []}
    ids |= set(await jemput_retur.pesanan_dari(mau_jemput)) | set(await _terhenti(perjalanan_id))
    berisi = any(m.get("roll_ids") or m.get("surat_lama") for m in masukan)
    tempat = str(isi.get("warehouse_id") or (lama or {}).get("warehouse_id") or "")
    if any(m.get("roll_ids") for m in masukan):
        await periksa_tempat(tempat, lama)
    if berisi:
        _pengangkut_lengkap(isi)
    angkut = await _pengangkut(isi, perjalanan_id, lama)
    for oid in dict.fromkeys(str(m["order_id"]) for m in masukan if m.get("roll_ids")):
        await _boleh_dimuat(oid)
    async with kunci_pesanan(ids - {""}, "menyusun perjalanan"):
        if lama:      # daftar rollnya bisa bertambah selagi menunggu kunci
            from services.terbit_sj import pastikan_tuntas
            await pastikan_tuntas(perjalanan_id)
            lama = await ambil(perjalanan_id)
            if lama["versi"] != int(isi.get("versi") or 0):      # kiriman lain baru saja ikut truk ini lewat tombol Kirim
                raise rk.galat("STATE_CHANGED", f"Perjalanan {lama['number']} baru saja diubah {lama.get('diubah_oleh') or 'orang lain'}. "
                                                "Muat ulang lalu coba lagi.", 409)
        muatan = await _susun_muatan(masukan, perjalanan_id, (lama or {}).get("muatan") or [], mode=angkut["mode"], tempat=tempat, oleh=actor.get("name", ""))
        if lama:
            await _tidak_di_bawah_sj(lama, muatan)
        jemput = await jemput_retur.susun(mau_jemput, perjalanan_id, semula)
        if not muatan and not jemput:
            raise rk.galat("MUATAN_KOSONG", "Pilih paling sedikit satu kiriman atau satu barang retur yang dijemput.")
        if jemput and angkut["mode"] != "own_fleet":
            raise rk.galat("JEMPUT_ARMADA", "Barang retur hanya bisa dijemput armada sendiri.")
        keluar = [m for m in (lama or {}).get("muatan") or [] if not any(
            x["order_id"] == m["order_id"] and x["rencana_id"] == m["rencana_id"] for x in muatan)]
        for m in keluar:
            if await db.shipments.find_one({"perjalanan_id": perjalanan_id, "order_id": m["order_id"], "rencana_id": {"$in": [m["rencana_id"], "", None]},
                                            "status": {"$nin": ["cancelled", "void"]}}, {"_id": 1}):
                raise rk.galat("SJ_SUDAH_TERBIT", f"Surat jalan {m['order_number']} untuk armada ini sudah terbit. Batalkan dulu "
                                                  "surat jalannya, baru keluarkan dari perjalanan.", 409)
        tanggal = str(isi.get("tanggal") or "")[:10]
        await _beri_layanan(muatan, masukan, angkut, str(isi.get("service_level") or ""))
        await _tetapkan_kiriman(muatan, masukan, angkut, tanggal, isi.get("alasan") or "", actor)
        await _beri_nomor(muatan, actor.get("name", ""))
        kini = now_iso()
        doc = {**angkut, "tanggal": tanggal or (lama or {}).get("tanggal", ""), "muatan": muatan, "jemput": jemput,
               "entity_ids": sorted({m["entity_id"] for m in (*muatan, *jemput)}), "gudang_ids": await muat_truk.gudang_muatan(muatan),
               "catatan": " ".join(str(isi.get("catatan") or "").split())[:300], "diubah_oleh": actor.get("name", ""), "updated_at": kini,
               **({"kode_ambil": (lama or {}).get("kode_ambil") or logistics_service.gen_pickup_code()} if angkut["mode"] == DIAMBIL else {}),
               **({"warehouse_id": tempat, "gudang_otomatis": False} if any(m.get("roll") for m in muatan) else {}),
               "surat_batal": [*((lama or {}).get("surat_batal") or []), *(x for m in keluar for x in _surat_batal(m, "Dikeluarkan dari pengiriman", actor))]}
        if lama:
            hasil = await db[COLL].find_one_and_update(
                {"id": perjalanan_id, "status": "disusun", "versi": lama["versi"]},
                {"$set": doc, "$inc": {"versi": 1}, "$push": {"timeline": _acara("diubah", actor, f"{_isi_truk(muatan, jemput)}, {sebut(angkut)}")}},
                projection={"_id": 0}, return_document=ReturnDocument.AFTER)
            if not hasil:
                raise rk.galat("STATE_CHANGED", "Perjalanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
        else:
            hasil = {"id": new_id("pjl"), "number": await next_doc_number(COLL, "number", "JLN-"), "status": "disusun", "versi": 1,
                     "warehouse_id": tempat, **doc, "photos": [], "created_by": actor.get("name", ""),
                     "gudang_pembuat": sorted(await location_scope.warehouse_ids_for(actor) or []),
                     "created_at": kini, "timeline": [_acara("dibuat", actor, f"{_isi_truk(muatan, jemput)}, {sebut(angkut)}")]}
            await db[COLL].insert_one(dict(hasil))
    await _samakan_pengiriman(hasil)
    await isi_gudang(hasil["id"])      # yang dikirim ulang sudah punya surat jalan
    semula_ = {(m["order_id"], m["rencana_id"]) for m in (lama or {}).get("muatan") or []}
    angkutan = f"{sebut(hasil)}{', ' + hasil['tanggal'] if hasil['tanggal'] else ''}."
    await _catat_di_pesanan(hasil, [m for m in muatan if (m["order_id"], m["rencana_id"]) not in semula_], "masuk_perjalanan",
                            hasil["versi"], actor, angkutan)
    if lama and (sebut(lama), lama.get("tanggal")) != (sebut(hasil), hasil["tanggal"]):
        await _catat_di_pesanan(hasil, [m for m in muatan if (m["order_id"], m["rencana_id"]) in semula_], "perjalanan_diubah",
                                hasil["versi"], actor, f"kini {angkutan}")
    await _catat_di_pesanan(hasil, keluar, "keluar_perjalanan", hasil["versi"], actor, "tidak jadi ikut armada ini.")
    return label(hasil)


async def _terhenti(perjalanan_id: str) -> List[str]:
    from services.terbit_sj import pesanan_terhenti
    return await pesanan_terhenti(perjalanan_id) if perjalanan_id else []


async def _tetapkan_kiriman(muatan: List[Dict[str, Any]], masukan: List[Dict[str, Any]], angkut: Dict[str, Any], tanggal: str, alasan: str, actor: Dict[str, Any]) -> None:
    """Tanggal dan kurir kiriman mengikuti perjalanan yang membawanya. Menetapkan memeriksa versi kiriman yang dilihat layar: orang kedua
    mendapat 409, bukan menimpa."""
    from services import rencana_ubah
    kurir = {"jenis": "kurir_pelanggan"} if angkut["mode"] == DIAMBIL else {"jenis": "armada"} if angkut["mode"] == "own_fleet" else {
        "jenis": "ekspedisi", "ekspedisi_id": angkut["ekspedisi_id"]}
    versi_layar = {(m.get("order_id"), m.get("rencana_id")): m.get("versi") for m in masukan}
    for m in muatan:
        if m.get("surat_lama"):
            continue      # suratnya sudah berlaku: alamat dan caranya ikut surat itu
        order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0})
        r = rk.satu(order, m["rencana_id"])
        if r["cara"] == "ambil":
            continue      # diambil sendiri: tidak ada kurir yang ditetapkan
        mau = await rk.periksa_kurir({**kurir, "layanan": m.get("layanan") or ""}, "Perjalanan ini")
        tgl = tanggal or r["tanggal"]
        if r["status"] == rk.FINAL and r["tanggal"] == tgl and r["kurir"] == mau:
            continue
        if r["status"] == rk.FINAL and _sebagian(m, r):      # dibagi ke beberapa armada: tanggal & kurir tiap armada ada di perjalanannya
            if not rk.melengkapi(r["kurir"], mau) and len(" ".join(alasan.split())) < rencana_ubah.MIN_ALASAN:      # C4
                raise rk.galat("ALASAN_WAJIB", f"{m['order_number']}: kurirnya berbeda dari yang ditetapkan. Isi alasannya (minimal {rencana_ubah.MIN_ALASAN} huruf).")
            continue
        v = versi_layar.get((m["order_id"], m["rencana_id"]))
        await rencana_ubah.tetapkan(m["order_id"], m["rencana_id"], {
            "versi": r["versi"] if v is None else v, "tanggal": tgl, "kurir": mau, "alasan": alasan}, actor, ulang=bool(m.get("kirim_ulang")))


def _sebagian(m: Dict[str, Any], r: Dict[str, Any]) -> bool:
    """Pengiriman ini hanya membawa sebagian barang kirimannya. Roll yang dipilih tetap menulis jumlahnya walau isinya seluruh kiriman."""
    bawa = {b["line_id"]: float(b["qty"]) for b in m.get("baris") or []}
    return bool(bawa) and any(bawa.get(b["line_id"], 0.0) < float(b["qty"]) - rk.EPS for b in r["baris"])


async def periksa_tempat(tempat: str, lama: Optional[Dict[str, Any]]) -> None:
    """Tempat muatnya gedung Transit atau gudang yang mengirim langsung, dan satu pengiriman dimuat di satu tempat."""
    from services import jalur_kirim
    if not tempat:
        raise rk.galat("TEMPAT_MUAT_KOSONG", "Pilih dulu tempat muatnya.")
    berisi = any(isi for m in (lama or {}).get("muatan") or [] for isi in (m.get("roll") or {}).values())
    if berisi and lama.get("warehouse_id") == tempat:
        return      # termasuk truk dari versi sebelumnya yang sudah berisi di gudang penyimpanan: dipakai terus sampai berangkat atau barangnya dibawa
    j = await jalur_kirim.satu(tempat)
    if j["cara"] != jalur_kirim.LANGSUNG:
        raise rk.galat("ROLL_BUKAN_DI_SINI", f"Barang {j['gudang']} dimuat di {j['transit_nama']}. Bawa dulu ke sana.", 409)
    if berisi and lama.get("warehouse_id"):
        raise rk.galat("ROLL_BUKAN_DI_SINI", "Satu pengiriman dimuat di satu tempat. Buat pengiriman sendiri untuk barang di tempat lain.", 409)


def _pengangkut_lengkap(isi: Dict[str, Any]) -> None:
    """Isian pengangkut untuk pengiriman yang sudah berisi barang. Kurang → kalimat yang menyebut apa."""
    mode = str(isi.get("mode") or "own_fleet")
    if mode == "own_fleet" and not (isi.get("vehicle_id") or " ".join(str(isi.get("vehicle_plate") or "").split())):
        raise rk.galat("TRUK_KOSONG", "Truknya belum dipilih. Pilih kendaraan atau ketik nomor polisinya.")
    if mode == "own_fleet" and not (isi.get("driver_user_id") or " ".join(str(isi.get("driver_name") or "").split())):
        raise rk.galat("SOPIR_KOSONG", "Sopirnya belum diisi. Pilih akun sopir atau ketik namanya.")
    if mode == "expedition" and not isi.get("ekspedisi_id"):
        raise rk.galat("EKSPEDISI_KOSONG", "Ekspedisinya belum dipilih.")


async def _boleh_dimuat(order_id: str) -> None:
    """Barang yang ditahan syarat bayar atau sedang diajukan batal tidak dibuatkan pengiriman. Dinilai sekali lagi saat berangkat."""
    from services import so_cancel_service, syarat_kirim
    from services.niat import _pesan
    try:
        await so_cancel_service.assert_not_pending(order_id)
        await syarat_kirim.pastikan_kirim(order_id)
    except HTTPException as exc:
        o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "number": 1}) or {}
        raise rk.galat("KIRIMAN_DITAHAN", f"{o.get('number', '')}: {_pesan(exc)}", 409, order_id=order_id)


async def _samakan_pengiriman(p: Dict[str, Any]) -> None:
    """Pengiriman yang sudah lahir dari perjalanan ini (surat jalannya sudah terbit) memakai kendaraan, sopir, atau ekspedisi yang baru. Resinya milik
    ekspedisi yang lama, jadi hanya kosong bila ekspedisinya diganti."""
    belum = {"perjalanan_id": p["id"], "status": {"$in": ["prepared", "loaded"]}}
    await db.logistics_deliveries.update_many({**belum, "ekspedisi_id": {"$nin": [p.get("ekspedisi_id") or "", None]}}, {"$set": {"tracking_no": ""}})
    await db.logistics_deliveries.update_many(belum, {"$set": {
        **{k: p[k] for k in ("mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "ekspedisi_id", "courier_name",
                             "service_level")}, "eta": p["tanggal"], "updated_at": now_iso()}})
    for m in p["muatan"]:
        if p["mode"] == "expedition" and m.get("surat"):
            await db.logistics_deliveries.update_one({**belum, "id": m["surat"]["delivery_id"]}, {"$set": {"service_level": layanan(p, m), "eta": await perkiraan_tiba(p, m)}})


async def keluarkan(order_id: str, rencana_id: str, actor: Dict[str, Any], sebab: str) -> List[str]:
    """Cabut satu kiriman dari semua perjalanan yang masih disusun. → nomor perjalanannya."""
    out = []
    async for p in db[COLL].find({"status": "disusun", "muatan": {"$elemMatch": {"order_id": order_id, "rencana_id": rencana_id}}},
                                 {"_id": 0, "id": 1, "number": 1, "muatan": 1, "versi": 1}):
        m = next(x for x in p["muatan"] if x["order_id"] == order_id and x["rencana_id"] == rencana_id)
        await db[COLL].update_one({"id": p["id"], "status": "disusun"}, {
            "$pull": {"muatan": {"order_id": order_id, "rencana_id": rencana_id}}, "$inc": {"versi": 1},
            "$set": {"updated_at": now_iso(), "diubah_oleh": actor.get("name", "")},
            "$push": {"timeline": _acara("kiriman_keluar", actor, f"{m['order_number']}: {sebab}"), "surat_batal": {"$each": _surat_batal(m, sebab, actor)}}})
        await _catat_di_pesanan(p, [m], "keluar_perjalanan", f"{rencana_id}:{p['versi']}", actor, f"{sebab}.")
        out.append(p["number"])
    return out


async def keluarkan_pesanan(order_id: str, actor: Dict[str, Any], sebab: str) -> int:
    """Pesanannya tidak jadi: semua kirimannya keluar dari pengiriman yang belum berangkat. Pengiriman yang jadi kosong ikut batal. → banyaknya."""
    n = 0
    for p in await db[COLL].find({"status": "disusun", "muatan.order_id": order_id}, {"_id": 0}).to_list(None):
        for m in p["muatan"]:
            if m["order_id"] == order_id and not m.get("surat_lama"):
                n += len(await keluarkan(order_id, m["rencana_id"], actor, sebab))
        await pintu_status.tulis(COLL, {"id": p["id"], "status": "disusun", "muatan": [], "jemput": {"$in": [None, []]}}, {
            "$set": {"status": "batal", "alasan_batal": sebab, "updated_at": now_iso()}, "$inc": {"versi": 1}, "$push": {"timeline": _acara("batal", actor, sebab)}})
    return n


async def rencana_berubah(order: Dict[str, Any], rencana_ids: Iterable[str], actor: Dict[str, Any]) -> None:
    """Sales mengubah kiriman yang sudah ditetapkan logistik: keluar dari perjalanan dan logistik diberi tahu."""
    nomor: List[str] = []
    for rid in rencana_ids:
        nomor += await keluarkan(order["id"], rid, actor, "rencananya diubah sales")
    from services import notification_service as notif
    try:
        await notif.create_addressed(
            roles=("warehouse", "wh_admin"), entity_id=order.get("entity_id"), notif_type="rencana_kirim_berubah",
            title=f"Kiriman {order.get('number', '')} diubah sales",
            body=f"{order.get('customer_name', '')}: rencana kirimnya berubah sesudah ditetapkan"
                 + (f" dan dikeluarkan dari {', '.join(dict.fromkeys(nomor))}" if nomor else "") + ". Tetapkan ulang di papan Rencana kirim.",
            severity="warning", link="logistics", ref=f"{order['id']}:rencana:{order.get('rencana_versi', 0)}")
    except Exception as exc:  # noqa: BLE001 — kabar tidak menggagalkan perubahannya
        logger.warning("[perjalanan] kabar perubahan rencana gagal: %s", exc)


async def batal(perjalanan_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from input_rules import require_reason
    alasan = require_reason(alasan, label="Alasan membatalkan perjalanan")
    p = await ambil(perjalanan_id)
    if p["status"] == "batal":
        return label(p)
    async with kunci_pesanan({m["order_id"] for m in p["muatan"]} | set(await _terhenti(perjalanan_id)), "membatalkan perjalanan"):
        from services.terbit_sj import pastikan_tuntas
        p = await ambil(perjalanan_id)
        await pastikan_tuntas(perjalanan_id)
        if await db.shipments.find_one({"perjalanan_id": perjalanan_id, "status": {"$nin": ["cancelled", "void"]}}, {"_id": 1}):
            raise rk.galat("SJ_SUDAH_TERBIT", "Surat jalan untuk perjalanan ini sudah terbit. Batalkan dulu surat jalannya.", 409)
        res = await pintu_status.tulis(COLL, {"id": perjalanan_id, "status": "disusun", "versi": p["versi"]}, {      # kiriman yang baru ikut tidak ikut batal
            "$set": {"status": "batal", "alasan_batal": alasan, "updated_at": now_iso()}, "$inc": {"versi": 1},
            "$push": {"timeline": _acara("batal", actor, alasan), "surat_batal": {"$each": [x for m in p["muatan"] for x in _surat_batal(m, alasan, actor)]}}})
        if not res.modified_count:
            raise rk.galat("STATE_CHANGED", "Perjalanan ini sudah berangkat atau baru saja diubah. Muat ulang.", 409)
        await _catat_di_pesanan(p, p["muatan"], "perjalanan_batal", "batal", actor, f"{alasan}.")
    return label(await ambil(perjalanan_id))


# ── siapa boleh membuka ─────────────────────────────────────────────────────────────────────────────────────────────
async def saring_akun(user: Dict[str, Any], gudang: Optional[List[str]]) -> Dict[str, Any]:
    """Perjalanan yang membawa barang PT tempat akun ini bertugas (dan dari gudangnya bila akunnya terikat gudang)."""
    from entity_scope import allowed_entities_for
    out: Dict[str, Any] = {"entity_ids": {"$in": await allowed_entities_for(user)}, **(di_gudang(gudang) if gudang is not None else {})}
    saya = await pesanan_terlihat(user)
    return {"$or": [out if saya is None else {**out, "muatan.order_id": {"$in": saya}}, {"driver_user_id": user.get("id") or "__none__"}]}


async def pesanan_terlihat(user: Dict[str, Any]) -> Optional[List[str]]:
    """Akun bercakupan "milik saya" (sales) hanya melihat kiriman pesanannya; None = tidak dibatasi. Pengantar melihat seluas PT-nya,
    kecuali dipersempit ke tugasnya lewat pengaturan (`tugas_sopir`)."""
    from services import owner_scope, tugas_sopir
    from services.data_scope import own_scoped
    if not own_scoped(user) or (await tugas_sopir.pengantar(user) and not await tugas_sopir.hanya_tugasnya(user)):
        return None
    return await owner_scope.pesanan_saya(user)


async def untuk_pembaca(p: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    """Isi perjalanan untuk pencetak ini, sama dengan layarnya: sopirnya melihat semua, akun lain hanya PT dan pesanannya."""
    from entity_scope import allowed_entities_for
    if p.get("driver_user_id") and p["driver_user_id"] == (user or {}).get("id"):
        return p
    return muat_truk.saring(p, await allowed_entities_for(user), await pesanan_terlihat(user))


def di_gudang(gudang: List[str]) -> Dict[str, Any]:
    """Perjalanan yang diurus gudang ini, atau yang mengambil barang dari gudang ini."""
    return {"$or": [{"warehouse_id": {"$in": [*gudang, ""]}}, {"gudang_ids": {"$in": gudang}}]}


async def pastikan_boleh_dibuka(user: Dict[str, Any], p: Dict[str, Any]) -> None:
    from entity_scope import allowed_entities_for
    from services import location_scope
    if p.get("driver_user_id") and p["driver_user_id"] == user.get("id"):
        return
    if p.get("entity_ids") and not set(p["entity_ids"]) & set(await allowed_entities_for(user)):
        raise HTTPException(status_code=404, detail="Perjalanan tidak ditemukan.")
    saya = await pesanan_terlihat(user)
    if saya is not None and not {m["order_id"] for m in p.get("muatan") or []} & set(saya):
        raise HTTPException(status_code=403, detail="Perjalanan ini tidak membawa pesanan Anda.")
    gudang = await location_scope.warehouse_ids_for(user)
    if gudang is not None and p.get("warehouse_id") and not {p["warehouse_id"], *(p.get("gudang_ids") or [])} & set(gudang):
        raise HTTPException(status_code=404, detail="Perjalanan tidak ditemukan.")


# ── pembaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def daftar(ctx: Any, *, status: str = "", dari: str = "", sampai: str = "", q: str = "", page: int = 1, page_size: int = 25,
                 pesanan: Optional[List[str]] = None, saya: bool = False) -> Dict[str, Any]:
    """Perjalanan yang membawa barang PT & gudang yang terjangkau, tanggal terbaru dulu. `counts` = jumlah per status.
    `pesanan` = batasi ke perjalanan yang membawa pesanan ini. Yang sopirnya pembaca sendiri selalu ikut; `saya` = hanya itu."""
    from pagination import build_search, envelope
    from services.lingkup_gudang import gudang_dilihat
    aku = {"driver_user_id": (ctx.user or {}).get("id") or "__none__"}
    syarat: List[Dict[str, Any]] = [{"entity_ids": {"$in": list(ctx.allowed_entity_ids)}}]
    if getattr(ctx, "saring_pt", ""):   # T-41 — saringan PT pemilik di menu gudang
        syarat.append({"entity_ids": ctx.saring_pt})
    elif not ctx.view_all and not ctx.lintas_pt_gudang:
        syarat.append({"entity_ids": ctx.active_entity_id})
    if pesanan is not None:
        syarat.append({"muatan.order_id": {"$in": pesanan}})
    gudang = gudang_dilihat(ctx)
    if gudang is not None:
        syarat.append(di_gudang(gudang))
    syarat = [aku if saya else {"$or": [{"$and": syarat}, aku]}]
    if dari or sampai:
        syarat.append({"tanggal": {**({"$gte": dari} if dari else {}), **({"$lte": sampai} if sampai else {})}})
    cari = build_search(q, ["number", "vehicle_plate", "driver_name", "courier_name", "tracking_no", "muatan.order_number", "muatan.customer_name"])
    if cari:
        resi = build_search(q, ["tracking_no"])      # C4 — resinya tercatat di tiap surat jalan
        syarat.append({"$or": [cari, {"id": {"$in": [i for i in await db.logistics_deliveries.distinct("perjalanan_id", {"$and": [resi, {"mode": "expedition"}]}) if i]}}]})
    dasar = {"$and": syarat}
    counts = {r["_id"]: r["n"] async for r in db[COLL].aggregate([{"$match": dasar}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    saring = {"$and": [*syarat, {"status": {"$in": [s.strip() for s in status.split(",") if s.strip()]}}]} if status else dasar
    total = await db[COLL].count_documents(saring)
    rows = await db[COLL].find(saring, {"_id": 0, "timeline": 0}).sort([("tanggal", -1), ("number", -1), ("id", -1)]).skip(
        (page - 1) * page_size).limit(page_size).to_list(page_size)
    dibawa = [p for p in rows if p.get("driver_user_id") == aku["driver_user_id"] and any(j.get("status") == "dibawa" for j in p.get("jemput") or [])]
    if dibawa:   # G4-B — sopir tetap melihat barang retur yang masih ia bawa, juga sesudah semua tujuannya didatangi
        from services import jemput_retur
        for p, isi in zip(dibawa, await jemput_retur.lengkapi(dibawa)):
            p["jemput"] = isi["jemput"]
    asal = await sebut_gudang(rows)
    from services import jalur_kirim, terbit_sj
    macet, jalur = await terbit_sj.truk_terhenti([p["id"] for p in rows]), await jalur_kirim.semua()

    def tombol(p: Dict[str, Any]) -> Dict[str, Any]:
        langkah = "" if p["status"] != "disusun" else "surat_jalan" if jalur_kirim.untuk_truk(jalur.get(p.get("warehouse_id") or "")).get("lewat_gerbang") and p["id"] not in terbit else "serahkan" if p["mode"] == DIAMBIL else "berangkat"
        return {"terhenti": p["id"] in macet, "tombol": {"label": "Lanjutkan" if p["id"] in macet else label_tombol(p["mode"], langkah)}}
    terbit = set(await db.shipments.distinct("perjalanan_id", {"perjalanan_id": {"$in": [p["id"] for p in rows if p["status"] == "disusun"]}, "status": {"$nin": ["cancelled", "void"]}}))
    return {**envelope([_ringkas(label({**tombol(p), **(p if p.get("driver_user_id") == aku["driver_user_id"] else muat_truk.saring(p, ctx.allowed_entity_ids, pesanan)), **asal[p["id"]]}))
                        for p in rows], total, page, page_size), "counts": counts}


def _ringkas(p: Dict[str, Any]) -> Dict[str, Any]:
    return {**{k: v for k, v in p.items() if k not in ("photos", "kode_ambil", "kode_salah")}, "muatan": [{k: v for k, v in m.items() if k not in ("roll", "dipilih")} for m in p.get("muatan") or []], "armada": sebut(p), "jumlah_roll": sum(len(isi) for m in p.get("muatan") or [] for isi in (m.get("roll") or {}).values()), "jumlah_kiriman": len(p.get("muatan") or []),
            "jemput": p.get("jemput") or [], "jumlah_jemput": len(p.get("jemput") or []),
            "jumlah_foto": len(p.get("photos") or []), "kota": list(dict.fromkeys(m["kota"] for m in p.get("muatan") or [] if m.get("kota")))}


async def rinci(perjalanan_id: str, *, pts: Optional[Iterable[str]] = None, pesanan: Optional[List[str]] = None, lihat_kode: bool = False) -> Dict[str, Any]:
    """Perjalanan + tiap kirimannya: keadaan barang, surat jalan yang dibawa armada INI, dan pengirimannya. `pts` dan `pesanan`
    membatasi yang ditampilkan ke PT dan pesanan pembacanya (`muat_truk.saring`)."""
    from services import posisi_kirim
    from services import rencana_keadaan as keadaan
    from services import shipment_load_service as sls
    p = await ambil(perjalanan_id)
    p = muat_truk.saring({**p, **(await sebut_gudang([p]))[perjalanan_id]}, pts, pesanan)
    disusun = p["status"] == "disusun"
    oids = list(dict.fromkeys(m["order_id"] for m in p["muatan"]))
    orders = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": oids}}, {"_id": 0})}
    per = await keadaan.banyak(orders.values())
    posisi = await posisi_kirim.banyak(orders.values())      # C6 — seluruh pesanannya, bukan isi truk ini saja
    semua = await db.logistics_deliveries.find({"perjalanan_id": perjalanan_id}, {"_id": 0}).sort(_URUT_KIRIM).to_list(MAKS_MUATAN * 4)
    ulang = {d["id"] for m in p["muatan"] if disusun for d in await kirim_ulang.siap_diambil(m, perjalanan_id)}
    pindah = {i for d in semua if d.get("digantikan") for i in d.get("shipment_ids") or []}
    lama = {i for m in p["muatan"] for i in (m.get("surat_lama") or {}).get("shipment_ids") or []}
    baru = await surat_dan_tombol(p, lihat_kode=lihat_kode)
    sj: Dict[tuple, List[Dict[str, Any]]] = {}
    async for s in db.shipments.find({"$or": [{"perjalanan_id": perjalanan_id}, {"logistics_id": {"$in": list(ulang)}}, {"id": {"$in": list(pindah | lama)}}],
                                      "$and": [{"$or": [{"order_id": {"$in": oids}}, {"id": {"$in": list(lama)}}]}], "status": {"$nin": list(sls.INACTIVE)}}, {"_id": 0}):
        punya = next((m for m in p["muatan"] if s["id"] in ((m.get("surat_lama") or {}).get("shipment_ids") or [])), None)
        sj.setdefault((punya["order_id"], punya["rencana_id"]) if punya else (s["order_id"], s.get("rencana_id") or ""), []).append(s)
    status = {d["id"]: d["status"] async for d in db.logistics_deliveries.find(
        {"id": {"$in": [s["logistics_id"] for rows in sj.values() for s in rows if s.get("logistics_id")]}}, {"_id": 0, "id": 1, "status": 1})}
    kirim = [d for d in semua if d["status"] != "cancelled" and ((pts is None and pesanan is None) or muat_truk.pengiriman_terlihat(d, p))]
    from services.work_labels import entity_names
    pt = await entity_names(m.get("entity_id") for m in p["muatan"])   # sopir bisa membawa barang PT di luar penugasannya
    muatan = []
    for m in sorted(p["muatan"], key=lambda x: x.get("urut") or 0):
        m = {**{k: v for k, v in m.items() if k not in ("roll", "surat", "dipilih")}, **baru["per_muatan"][m["id"]]}
        r = next((x for x in per.get(m["order_id"]) or [] if x["id"] == m["rencana_id"]), None)
        surat = [{**{k: x[k] for k in ("id", "shipment_no", "qty_text", "qty_rolls", "created_at", "logistics_id")},
                  "dikirim_ulang": x["logistics_id"] in ulang, "pindah": x["id"] in pindah,
                  **_dibawa_kurir(p, x["id"], semua),
                  "bisa_dibatalkan": x["id"] not in pindah and status.get(x["logistics_id"], "prepared") in ("prepared", "loaded", "failed"),
                  "barang": [{k: b.get(k) for k in ("product_name", "sku", "qty", "unit", "rolls")} for b in x["products"]]}
                 for x in (sls.summarize(g) for g in sls.group_docs(sj.get((m["order_id"], m["rencana_id"]), [])))]
        baca = {**r, **({"keadaan": r["sisa"]["keadaan"], "keadaan_label": r["sisa"]["keadaan_label"]} if disusun and r["sisa"] else {})} if r else {}
        jadi = None if disusun else muat_truk.hasil(m, semua)
        if jadi:      # riwayat truk ini, bukan keadaan kiriman itu sekarang
            baca.update({"keadaan": jadi["keadaan"], "keadaan_label": keadaan.KEADAAN[jadi["keadaan"]]})
        muatan.append({**m, "entity_name": pt.get(m.get("entity_id"), ""), "ada": bool(r), "posisi": posisi_kirim.ringkas(posisi.get(m["order_id"])), **{k: baca[k] for k in (
            "keadaan", "keadaan_label", "versi", "jumlah", "tanggal", "kalimat", "alamat_ringkas", "ke", "dari", "status", "gagal") if k in baca},
                       **({"layanan": layanan(p, m), "ditanggung": (r or {}).get("ongkir", {}).get("ditanggung") or "kn"} if p["mode"] == "expedition" else {}), "hasil": jadi, "barang": _barang_muatan(m, r, disusun), "semua_barang": _barang_muatan({}, r, disusun), "surat_jalan": surat,
                       "kurang": (m.get("kurang") or []) if not disusun else await muat_truk.kurang(m, perjalanan_id) if surat else []})
    from services import logistics_service as lg
    from services import jemput_retur, ongkir_service
    return {**_ringkas(label(p)), "jemput": (await jemput_retur.lengkapi([p]))[0]["jemput"], "timeline": p.get("timeline") or [], "photos": [{k: f[k] for k in ("id", "kind", "filename", "at", "by")} for f in p["photos"]],
            "muatan": muatan, "pengiriman": [{k: v for k, v in lg._enrich(d).items() if k not in ("timeline", "pickup_code", "shipping_cost")} for d in kirim],
            "belum_tuntas": p["status"] == "berangkat" and await _belum_jalan(perjalanan_id),
            "bisa_catat_ongkir": bool(muatan and not ongkir_service.tanpa_ongkir(p) and await ongkir_service.kiriman_truk(perjalanan_id)),
            # C4 — keadaannya saja, tanpa nominal: rincian ini juga dibuka orang yang tidak mengurus ongkir
            "ongkir": "" if p["mode"] != "expedition" else "langsung" if muatan and all(m["ditanggung"] == rk.LANGSUNG for m in muatan) else "tercatat" if await ongkir_service.per_pengiriman([d["id"] for d in semua]) else "belum",
            "siap_berangkat": baru["tombol"]["boleh"], **{k: v for k, v in baru.items() if k != "per_muatan"}}


def _dibawa_kurir(p: Dict[str, Any], sj_id: str, kirim: List[Dict[str, Any]]) -> Dict[str, Any]:
    """C4 — resi dan sampainya satu surat jalan yang dibawa ekspedisi."""
    d = next((d for d in kirim if d["status"] != "cancelled" and sj_id in (d.get("shipment_ids") or [])), None) if p["mode"] == "expedition" else None
    return {"kirim": {"id": d["id"], "status": d["status"], "tracking_no": d.get("tracking_no") or "", "sampai": (d.get("pod") or {}).get("received_at") or "",
                      "bisa_resi": not d.get("digantikan")}} if d else {}


def _barang_muatan(m: Dict[str, Any], r: Optional[Dict[str, Any]], disusun: bool) -> List[Dict[str, Any]]:
    """Barang yang direncanakan naik armada ini (muatan tanpa jumlah = seluruh sisa kiriman yang belum berangkat)."""
    per = {b["line_id"]: b for b in (r or {}).get("belum_berangkat" if disusun else "baris") or []}
    pilih = {b["line_id"]: b["qty"] for b in m.get("baris") or []}
    return [{"line_id": k, "product_name": b["product_name"], "sku": b["sku"], "unit": b["unit"], "qty": pilih.get(k, b["qty"])}
            for k, b in per.items() if not pilih or k in pilih]


# ── berangkat, foto, selesai ────────────────────────────────────────────────────────────────────────────────────────
_URUT_KIRIM = [("route_order", 1), ("created_at", 1)]


async def pengiriman(perjalanan_id: str) -> List[Dict[str, Any]]:
    """Pengiriman yang masih berlaku di perjalanan ini; yang surat jalannya dibatalkan tidak ikut."""
    return await db.logistics_deliveries.find({"perjalanan_id": perjalanan_id, "status": {"$ne": "cancelled"}}, {"_id": 0}).sort(
        _URUT_KIRIM).to_list(MAKS_MUATAN * 2)


async def simpan_foto(p: Dict[str, Any], filename: str, content_type: str, data: bytes, actor: Dict[str, Any], *, kind: str = "load",
                      note: str = "Foto muat") -> Dict[str, Any]:
    """Simpan berkas fotonya → catatan foto (belum ditulis ke perjalanannya)."""
    from services import storage_service as storage
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not ct.startswith("image/"):
        raise HTTPException(status_code=400, detail="Foto harus berupa gambar (JPG, PNG, atau WEBP).")
    path = storage.build_path("logistics", storage.ext_of(filename))
    await storage.put_object(path, data, ct)
    return {"id": new_id("pho"), "kind": kind, "filename": filename, "path": path, "content_type": ct, "size": len(data),
            "note": f"{note} {p['number']}", "by": actor.get("name", ""), "at": now_iso()}


async def foto_muat(perjalanan_id: str, filename: str, content_type: str, data: bytes, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Satu foto muat berlaku untuk semua kiriman di perjalanan itu."""
    p = await ambil(perjalanan_id)
    if p["status"] != "disusun":
        raise rk.galat("SUDAH_BERANGKAT", "Perjalanan ini sudah berangkat, foto muatnya tidak bisa ditambah.", 409)
    foto = await simpan_foto(p, filename, content_type, data, actor)
    await db[COLL].update_one({"id": perjalanan_id}, {"$push": {"photos": foto, "timeline": _acara("foto", actor, "Foto muat")},
                                                      "$set": {"updated_at": now_iso()}})
    return foto


async def berangkat(perjalanan_id: str, actor: Dict[str, Any], *, tahap: str = "berangkat", setuju_kurang: bool = False, roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Truknya berangkat, atau barangnya diserahkan ke kurir ekspedisi: saat itulah semua surat jalannya berlaku. `tahap="surat_jalan"` = gudang
    langsung yang bergerbang: suratnya berlaku dulu di dalam gudang, truknya berangkat sesudah barangnya lewat gerbang dan naik.
    Isinya kurang dari yang dipilih → 409 `KURANG_MUAT` beserta daftarnya, sampai petugasnya setuju (`setuju_kurang`). `roll_ids` = roll yang tampil di
    layarnya: orang lain baru saja menambah atau menurunkan roll → 409 `DAFTAR_BERUBAH`, supaya yang ditekan sama dengan yang dilihat."""
    p = await ambil(perjalanan_id)
    if p["mode"] == DIAMBIL:
        raise rk.galat("CARA_BEDA", "Barang ini diambil pelanggan. Serahkan dengan kodenya.", 409)
    return await _melangkah(p, actor, tahap if tahap == "surat_jalan" else "berangkat", setuju_kurang=setuju_kurang, roll_ids=roll_ids)


async def serahkan(perjalanan_id: str, actor: Dict[str, Any], *, kode: str = "", nama: str = "", no_identitas: str = "", catatan: str = "", tahap: str = "serahkan",
                   roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Barang yang menunggu diambil diserahkan ke pelanggan atau kurirnya. Kodenya harus cocok; surat jalannya berlaku saat itu juga."""
    p = await ambil(perjalanan_id)
    if p["mode"] != DIAMBIL:
        raise rk.galat("CARA_BEDA", "Pengiriman ini diantar, bukan diambil pelanggan. Tekan Berangkat.", 409)
    if tahap == "surat_jalan":
        return await _melangkah(p, actor, tahap, roll_ids=roll_ids)
    if p["status"] == "disusun":
        if len(" ".join(nama.split())) < 2:
            raise rk.galat("PENGAMBIL_KOSONG", "Isi nama orang yang mengambil barangnya.")
        if "".join(kode.upper().replace("-", "").split()) != (p.get("kode_ambil") or "-"):
            await db[COLL].update_one({"id": p["id"]}, {"$inc": {"kode_salah": 1}, "$push": {"timeline": _acara("kode_salah", actor, f"Kode salah oleh {' '.join(nama.split())}")}})
            raise rk.galat("KODE_SALAH", "Kodenya tidak cocok, jadi barang belum boleh diserahkan. Minta pelanggan menunjukkan kode dari sales.")
    return await _melangkah(p, actor, "serahkan", roll_ids=roll_ids, serah={"pickup_code": p.get("kode_ambil") or "", "picker_name": " ".join(nama.split())[:80], "picker_id_no": no_identitas.strip()[:60], "note": catatan.strip()[:300]})


async def _melangkah(p: Dict[str, Any], actor: Dict[str, Any], tahap: str, *, setuju_kurang: bool = False, serah: Optional[Dict[str, Any]] = None, roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Semua pesanan di truk dikunci bersama, semua syaratnya dinilai, isi truknya ditulis sebagai satu niat, baru roll pertama keluar. Yang terhenti di
    tengah diteruskan lebih dulu. Ditekan dua kali atau oleh dua orang: yang kedua mendapat keadaan sesudah yang pertama."""
    from services import kendaraan_service, terbit_sj
    from services.shipment_service import TUNGGU_KIRIM
    pid, armada = p["id"], (p["vehicle_id"], p["driver_user_id"])
    if p["status"] == "batal":
        raise rk.galat("STATE_CHANGED", f"Pengiriman {p['number']} sudah dibatalkan.", 409)
    ids = await terbit_sj.satu_truk({m["order_id"] for m in p["muatan"]} | set(await _terhenti(pid)))
    async with kunci_pesanan(ids, "memberangkatkan truk", tunggu=TUNGGU_KIRIM, terbit=False), kendaraan_service.pegang_armada(*armada):
        for oid in ids:
            for isi, jadi in await terbit_sj.bereskan(oid, actor):
                if isi.get("kembali") and not jadi:
                    raise terbit_sj.dikembalikan(isi)      # yang dilihat penekannya bukan lagi keadaan sekarang
        p = await ambil(pid)
        if p["status"] == "batal":      # dibatalkan, atau semua kirimannya keluar, selagi menunggu: truknya tidak jalan
            raise rk.galat("STATE_CHANGED", f"Pengiriman {p['number']} sudah dibatalkan.", 409)
        if (p["vehicle_id"], p["driver_user_id"]) != armada:      # diganti selagi menunggu: yang dipegang bukan lagi armadanya
            raise rk.galat("STATE_CHANGED", f"Pengiriman {p['number']} baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
        if p["status"] != "disusun":
            if p["status"] == "berangkat" and await _belum_jalan(pid):      # dari versi sebelumnya: truknya tercatat berangkat, sebagian kirimannya belum
                await selesaikan_tahap({"perjalanan_id": pid, "tahap": "berangkat"}, actor)
            return label(await ambil(pid))
        p = await _bertempat(p)
        baru = await _belum_berlaku(p)
        if tahap == "surat_jalan" and not baru and await _surat_terbit(p):      # ditekan lagi, orang kedua, atau baru saja dituntaskan di atas
            return label(p)
        if roll_ids is not None:
            await _sama_dengan_layar(p, baru, roll_ids)
        await _boleh_melangkah(p, tahap, baru)
        kelompok, tahan = [], []
        for m in baru:
            k = await terbit_sj.rancang(p, m)
            try:
                from services.loading_check_service import dispatch_guard
                await dispatch_guard(m["order_id"], p["warehouse_id"], m["rencana_id"], "", pid, roll_ids=[i for b in k["baris"] for i in b["roll_ids"]], terbit_dulu=tahap == "surat_jalan")
            except HTTPException as exc:
                tahan.append(_sebab_muatan(m, exc))
            kelompok.append(k)
        if tahap != "surat_jalan":      # yang suratnya sudah berlaku di tahap sebelumnya atau dikirim ulang juga berangkat sekarang: syarat bayarnya dinilai lagi
            from services import syarat_kirim
            for m in (m for m in p["muatan"] if m["id"] not in {b["id"] for b in baru}):
                try:
                    await syarat_kirim.pastikan_kirim(m["order_id"])
                except HTTPException as exc:
                    tahan.append({**_sebab_muatan(m, exc), "kode": "bayar"})
                    continue
                try:      # barangnya naik truk sesudah suratnya terbit: ceknya dinilai sekarang
                    from services.loading_check_service import pastikan_naik
                    if m.get("roll") and not m.get("surat_lama"):
                        await pastikan_naik(m["order_id"], p["warehouse_id"], m["rencana_id"], pid)
                except HTTPException as exc:
                    tahan.append(_sebab_muatan(m, exc))
        if tahan:
            raise _ditahan(tahan)
        kurang = {}
        if tahap != "surat_jalan":
            await _armada_siap(p)
            kurang = await _kurang(p, baru)
            if kurang and not setuju_kurang:
                daftar_ = [{"order_id": m["order_id"], "order_number": m["order_number"], "customer_name": m["customer_name"], **x} for m in p["muatan"] for x in kurang.get(m["id"], [])]
                raise rk.galat("KURANG_MUAT", f"Ada barang yang belum dimuat: {muat_truk.sebut_kurang(daftar_)}. Bila tetap berangkat, sisanya kembali ke Siap dimuat.", 409, kurang=daftar_)
        try:
            await terbit_sj.berlakukan(p, kelompok, actor, tahap=tahap, serah=serah, kurang=kurang)
        except HTTPException as exc:
            raise await _sebut_muatannya(exc, baru, kelompok) from exc
    return label(await ambil(pid))


def _sebab_muatan(m: Dict[str, Any], exc: HTTPException) -> Dict[str, Any]:
    from services.niat import _pesan
    d = exc.detail if isinstance(exc.detail, dict) else {}
    return {"muatan_id": m["id"], "order_id": m["order_id"], "order_number": m["order_number"], "sebab": _pesan(exc), "kode": d.get("code", ""), **({"roll_ids": d["roll_ids"]} if d.get("roll_ids") else {})}


def _ditahan(tahan: List[Dict[str, Any]]) -> HTTPException:
    # cek yang masih berjalan diselesaikan atau dibatalkan, bukan kirimannya yang dikeluarkan
    lanjut = "" if all(x["kode"] == "CEK_BERJALAN" for x in tahan) else " Selesaikan dulu, atau keluarkan kirimannya dari pengiriman ini."
    return rk.galat("KIRIMAN_DITAHAN", "; ".join(f"{x['order_number']}: {x['sebab'].rstrip('.')}" for x in tahan) + "." + lanjut, 409, muatan=tahan)


async def _sebut_muatannya(exc: HTTPException, muatan: List[Dict[str, Any]], kelompok: List[Dict[str, Any]]) -> HTTPException:
    """Roll yang ditahan tepat selagi truknya diberangkatkan: penolakannya menyebut kirimannya, sama seperti yang ketahuan sebelum rollnya bergerak."""
    d = exc.detail if isinstance(exc.detail, dict) else {}
    if d.get("code") != "ROLL_DITOLAK":
        return exc
    punya = {m["id"]: [i for b in k["baris"] for i in b["roll_ids"]] for m, k in zip(muatan, kelompok)}
    kena = set(await db.inventory_rolls.distinct("id", {"id": {"$in": [i for v in punya.values() for i in v]}, "roll_no": {"$in": d.get("rolls") or []}}))
    tahan = [{"muatan_id": m["id"], "order_id": m["order_id"], "order_number": m["order_number"], "sebab": d["message"], "kode": "ROLL_DITOLAK"} for m in muatan if kena & set(punya[m["id"]])]
    return _ditahan(tahan) if tahan else exc


async def _bertempat(p: Dict[str, Any]) -> Dict[str, Any]:
    """Perjalanan dari versi sebelumnya yang berisi roll tanpa gudang asal: tempat muatnya = gudang rollnya, supaya gerbang dan cek muatnya dinilai."""
    di = {w for m in p["muatan"] if not m.get("surat_lama") for w, isi in (m.get("roll") or {}).items() if isi}
    if p.get("warehouse_id") or not di:
        return p
    if len(di) > 1:
        raise rk.galat("ROLL_BUKAN_DI_SINI", "Isi pengiriman ini dari beberapa gudang. Satu pengiriman dimuat di satu tempat: buat pengiriman sendiri untuk tiap gudang.", 409)
    await periksa_tempat(next(iter(di)), None)
    await db[COLL].update_one({"id": p["id"], "warehouse_id": {"$in": ["", None]}}, {"$set": {"warehouse_id": next(iter(di)), "gudang_otomatis": True}})
    return await ambil(p["id"])


async def _sama_dengan_layar(p: Dict[str, Any], baru: List[Dict[str, Any]], roll_ids: List[str]) -> None:
    """Roll yang suratnya sudah berlaku tidak dinilai lagi: isinya terkunci, dan layarnya boleh menyebutnya atau tidak (tahap kedua gudang bergerbang)."""
    kini = {x["roll_id"] for m in baru for isi in m["roll"].values() for x in isi}
    lihat = set(roll_ids) - ({x["roll_id"] for m in p["muatan"] for isi in (m.get("roll") or {}).values() for x in isi} - kini)
    if kini == lihat:
        return
    no = {r["id"]: r.get("roll_no") or r["id"] async for r in db.inventory_rolls.find({"id": {"$in": list(kini ^ lihat)}}, {"_id": 0, "id": 1, "roll_no": 1})}
    sebut_ = lambda ids: ", ".join(sorted(no.get(i, i) for i in ids)[:5])  # noqa: E731
    raise rk.galat("DAFTAR_BERUBAH", "Muatannya baru saja berubah: " + "; ".join(x for x in (f"{sebut_(kini - lihat)} baru ditambah" if kini - lihat else "", f"{sebut_(lihat - kini)} tidak lagi di sini" if lihat - kini else "") if x)
                   + ". Periksa lagi, lalu tekan sekali lagi.", 409)


async def _belum_jalan(perjalanan_id: str) -> bool:
    """Truknya tercatat berangkat, tetapi ada pengiriman atau surat jalannya yang belum ikut (servernya mati di tengah, di versi lama)."""
    if await db.logistics_deliveries.find_one({"perjalanan_id": perjalanan_id, "status": {"$in": BELUM_JALAN}, "departed_at": {"$in": [None, ""]}}, {"_id": 1}):
        return True
    jalan = await db.logistics_deliveries.distinct("id", {"perjalanan_id": perjalanan_id, "status": "in_transit"})
    return bool(jalan and await db.shipments.find_one({"logistics_id": {"$in": jalan}, "logistics_status": {"$in": BELUM_JALAN}, "status": {"$nin": ["cancelled", "void"]}}, {"_id": 1}))


async def _surat_terbit(p: Dict[str, Any]) -> set:
    """{(pesanan, kiriman)} yang surat jalannya untuk truk ini sudah berlaku."""
    out = set()
    async for s in db.shipments.find({"perjalanan_id": p["id"], "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0, "order_id": 1, "rencana_id": 1}):
        out |= {(m["order_id"], m["rencana_id"]) for m in p["muatan"] if m["order_id"] == s["order_id"] and s.get("rencana_id") in (m["rencana_id"], "", None)}
    return out


async def _belum_berlaku(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    sudah = await _surat_terbit(p)
    out = [m for m in p["muatan"] if m.get("roll") and not m.get("surat_lama") and (m["order_id"], m["rencana_id"]) not in sudah]
    tanpa = [m for m in out if not m.get("surat")]
    if tanpa:      # rollnya dipilih sebelum nomornya lahir bersama pengirimannya
        await _beri_nomor(tanpa, "")
        for m in tanpa:
            await db[COLL].update_one({"id": p["id"], "muatan.id": m["id"]}, {"$set": {"muatan.$.surat": m["surat"]}})
    return out


async def _boleh_melangkah(p: Dict[str, Any], tahap: str, baru: List[Dict[str, Any]]) -> None:
    """Tahapnya memang tahap berikutnya, dan tiap kiriman di truk punya isi."""
    lewat = await _lewat_gerbang(p)
    if tahap == "surat_jalan" and not lewat:
        raise rk.galat("TAHAP_SALAH", "Di sini surat jalannya berlaku saat berangkat. Tekan tombol utamanya.", 409)
    if tahap != "surat_jalan" and lewat and baru:
        raise rk.galat("SURAT_BELUM_BERLAKU", "Terbitkan surat jalannya dulu, sebelum barangnya lewat gerbang.", 409)
    sudah = await _surat_terbit(p)
    kosong = [m for m in p["muatan"] if not m.get("surat_lama") and m not in baru and (m["order_id"], m["rencana_id"]) not in sudah and not await kirim_ulang.siap_diambil(m, p["id"])]
    if kosong or not (p["muatan"] or p.get("jemput")):
        raise rk.galat("ISI_KOSONG", f"{', '.join(dict.fromkeys(m['order_number'] for m in kosong)) or p['number']}: belum ada barang yang dimuat. Pilih rollnya, atau keluarkan kirimannya dari pengiriman ini.", 409)


async def _jalur_muat(p: Dict[str, Any]) -> Dict[str, Any]:
    from services import jalur_kirim
    return jalur_kirim.untuk_truk((await jalur_kirim.semua([p["warehouse_id"]])).get(p["warehouse_id"]) if p.get("warehouse_id") else None)


async def _lewat_gerbang(p: Dict[str, Any]) -> bool:
    return (await _jalur_muat(p)).get("lewat_gerbang", False)


async def _armada_siap(p: Dict[str, Any]) -> None:
    from services import kendaraan_service, roll_ditolak_pesanan
    from services import logistics_service as lg
    if p["mode"] == "own_fleet":
        if not (p.get("vehicle_plate") and p.get("driver_name")):
            raise rk.galat("ARMADA_KOSONG", "Isi kendaraan dan sopirnya dulu.")
        if p["muatan"] and not p.get("photos"):
            raise rk.galat("FOTO_MUAT_KOSONG", "Ambil foto muat dulu sebelum berangkat.")
        try:
            if p["vehicle_id"]:
                await kendaraan_service.boleh_dipakai(p["vehicle_id"], p["id"])
            await lg.sopir_kosong(p["driver_user_id"], "", p["id"])
        except ValueError as exc:
            raise rk.galat("ARMADA_SALAH", str(exc), 409)
    # PP-06 (PG-911) — surat jalan yang sudah berlaku lebih dulu: rollnya bisa ditahan sesudahnya
    await roll_ditolak_pesanan.periksa_berangkat([s for d in await pengiriman(p["id"]) if d["status"] in BELUM_JALAN for s in d.get("shipment_ids") or []]
                                                 + [i for m in p["muatan"] for i in (m.get("surat_lama") or {}).get("shipment_ids") or []])
    await _tidak_melebihi_jatah(p)


async def _kurang(p: Dict[str, Any], baru: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{muatan: barang yang dipilih untuk truk ini tetapi tidak naik}."""
    out = {m["id"]: x for m in p["muatan"] if m not in baru and not m.get("surat_lama") and (x := await muat_truk.kurang(m, p["id"]))}
    for m in baru:
        naik = {x["roll_id"] for isi in m["roll"].values() for x in isi}
        tinggal = [i for i in m.get("dipilih") or [] if i not in naik]
        per: Dict[str, Dict[str, Any]] = {}
        order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}) if tinggal else None
        nama = {b["product_id"]: b["product_name"] for b in (rk.satu(order, m["rencana_id"]) or {}).get("baris") or []} if order else {}
        async for r in db.inventory_rolls.find({"id": {"$in": tinggal}}, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "length_remaining": 1, "unit": 1}):
            x = per.setdefault(r["product_id"], {"product_id": r["product_id"], "product_name": nama.get(r["product_id"], ""), "qty": 0.0, "unit": r.get("unit") or "", "rolls": []})
            x["qty"] = round(x["qty"] + float(r["length_remaining"]), 2)
            x["rolls"].append({"roll_no": r.get("roll_no") or "", "diambil": True, "panjang": round(float(r["length_remaining"]), 2)})
        if per:
            out[m["id"]] = list(per.values())
    return out


async def selesaikan_tahap(isi: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Semua surat jalannya sudah berlaku: truknya tercatat berangkat (atau barangnya diserahkan) beserta semua kirimannya. Bagian terakhir niat
    `terbit_sj`, jadi aman diulang dan tidak menilai syarat lagi."""
    from services import fleet_service, terbit_sj
    from services import logistics_service as lg
    p = await ambil(isi["perjalanan_id"])
    for m in p["muatan"]:
        if m.get("surat_lama"):
            sj = await db.shipments.find({"id": {"$in": m["surat_lama"]["shipment_ids"]}, "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0}).to_list(None)
            if sj:
                await terbit_sj.pengiriman({"delivery_id": m["surat"]["delivery_id"], "perjalanan_id": p["id"], "rencana_id": m["rencana_id"]}, sj, actor)
    if p["status"] == "disusun":
        kurang = isi.get("kurang") or {}
        for m in p["muatan"]:
            for d in await kirim_ulang.siap_diambil(m, p["id"]):
                await kirim_ulang.ambil_alih(d, {**p, "service_level": layanan(p, m), "tanggal": await perkiraan_tiba(p, m)}, actor)
        await pintu_status.tulis(COLL, {"id": p["id"], "status": "disusun"}, {
            "$set": {"status": "berangkat", "berangkat_pada": now_iso(), "updated_at": now_iso(), "muatan": [{**m, **({"kurang": kurang[m["id"]]} if m["id"] in kurang else {})} for m in p["muatan"]]},
            "$inc": {"versi": 1}, "$push": {"timeline": {"$each": [_acara("diserahkan" if isi["tahap"] == "serahkan" else "berangkat", actor, (isi.get("serah") or {}).get("picker_name") or sebut(p)), *(
                _acara("kurang_muat", actor, f"{m['order_number']}: {muat_truk.sebut_kurang(kurang[m['id']])} tidak ikut") for m in p["muatan"] if m["id"] in kurang)]}}})
    for d in await pengiriman(p["id"]):
        if d["mode"] == "self_pickup":
            if d["status"] == "prepared" and isi["tahap"] == "serahkan":
                await lg.pickup_handover(d["id"], isi["serah"], actor.get("name", ""))
            continue
        foto = [f for f in p["photos"] if f.get("kind") == "load" and not any(x["id"] == f["id"] for x in d.get("photos") or [])]
        if foto and d["status"] in BELUM_JALAN:
            await db.logistics_deliveries.update_one({"id": d["id"]}, {"$push": {"photos": {"$each": foto}}})
        for ke, dari in (("loaded", ("prepared",)), ("in_transit", BELUM_JALAN)):
            if d["status"] in dari:
                await lg.transition(d["id"], {"to": ke}, actor.get("name", ""), dinilai=True)
    jalan = [d["id"] for d in await pengiriman(p["id"]) if d["status"] == "in_transit"]
    if jalan:      # surat jalan yang belum ikut mencatat keberangkatannya karena server terhenti
        await db.shipments.update_many({"logistics_id": {"$in": jalan}, "logistics_status": {"$in": BELUM_JALAN}}, {"$set": {"logistics_status": "in_transit"}})
    if p["vehicle_id"] and (jalan or not p["muatan"]):      # hanya menjemput retur: tidak ada pengiriman yang menandai kendaraannya
        await fleet_service.mark_on_trip(p["vehicle_id"], p["id"])
    await segarkan(p["id"])


async def surat_dibatalkan(baris: List[Dict[str, Any]], isi: Dict[str, Any]) -> None:
    """Surat jalan yang sudah berlaku dibatalkan (`batal_sj`) sebelum truknya berangkat: nomornya tercatat batal, dan bila rollnya masih di daftar
    muat, penggantinya mendapat nomor baru. Aman diulang."""
    for pid in sorted({s["perjalanan_id"] for s in baris if s.get("perjalanan_id")}):
        p = await db[COLL].find_one({"id": pid, "status": "disusun", "muatan.surat.nomor": isi["shipment_no"]}, {"_id": 0})
        m = next((m for m in (p or {}).get("muatan") or [] if (m.get("surat") or {}).get("nomor") == isi["shipment_no"]), None)
        if not m:
            continue
        ganti = {**m, "surat": None}
        await _beri_nomor([ganti], isi.get("oleh", ""))
        await db[COLL].update_one({"id": pid, "status": "disusun", "muatan": {"$elemMatch": {"id": m["id"], "surat.nomor": isi["shipment_no"]}}}, {
            "$set": {"muatan.$.surat": ganti["surat"], "updated_at": now_iso()}, "$push": {"surat_batal": {"$each": _surat_batal(m, isi["alasan"], {"name": isi.get("oleh", "")})}}})


async def keluarkan_muatan(perjalanan_id: str, muatan_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Satu kiriman tidak jadi ikut: nomor suratnya batal, barangnya kembali Siap dimuat. Kiriman terakhir → pengirimannya batal."""
    from input_rules import require_reason
    from services.terbit_sj import pastikan_tuntas
    alasan = require_reason(alasan, label="Alasan mengeluarkan kiriman")
    p = await ambil(perjalanan_id)
    async with kunci_pesanan({m["order_id"] for m in p["muatan"]} | set(await _terhenti(perjalanan_id)), "mengeluarkan kiriman"):
        await pastikan_tuntas(perjalanan_id)
        p = await ambil(perjalanan_id)
        m = next((m for m in p["muatan"] if m["id"] == muatan_id), None)
        if not m:
            return label(p)
        if p["status"] != "disusun":
            raise rk.galat("SUDAH_BERANGKAT", f"Pengiriman {p['number']} {STATUS[p['status']].lower()}, jadi isinya tidak bisa diubah.", 409)
        if (m["order_id"], m["rencana_id"]) in await _surat_terbit(p) and not m.get("surat_lama"):
            raise rk.galat("SJ_SUDAH_TERBIT", f"Surat jalan {m['order_number']} untuk pengiriman ini sudah berlaku. Batalkan dulu surat jalannya.", 409)
        sisa = [x for x in p["muatan"] if x["id"] != muatan_id]
        if not sisa and not p.get("jemput"):
            return await batal(perjalanan_id, alasan, actor)
        res = await db[COLL].update_one({"id": perjalanan_id, "status": "disusun", "versi": p["versi"]}, {
            "$pull": {"muatan": {"id": muatan_id}}, "$inc": {"versi": 1}, "$set": {"updated_at": now_iso(), "diubah_oleh": actor.get("name", ""), "entity_ids": sorted({x["entity_id"] for x in (*sisa, *(p.get("jemput") or []))}),
                                                                                  "gudang_ids": await muat_truk.gudang_muatan(sisa)},
            "$push": {"timeline": _acara("kiriman_keluar", actor, f"{m['order_number']}: {alasan}"), "surat_batal": {"$each": _surat_batal(m, alasan, actor)}}})
        if not res.modified_count:
            raise rk.galat("STATE_CHANGED", "Pengiriman ini baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
        await _catat_di_pesanan(p, [m], "keluar_perjalanan", f"{muatan_id}:keluar", actor, f"{alasan}.")
    return label(await ambil(perjalanan_id))


# ── yang ditampilkan ke orang yang memberangkatkan ──────────────────────────────────────────────────────────────────
async def surat_dan_tombol(p: Dict[str, Any], *, lihat_kode: bool = False) -> Dict[str, Any]:
    """Surat jalan tiap muatan, yang menahannya, dan satu tombol berikutnya. Tombolnya mengikuti aturan `_melangkah`, jadi yang tertulis boleh memang boleh."""
    from services import roll_ditolak_pesanan, siap_dimuat, so_cancel_service, syarat_kirim, terbit_sj
    from services.dispatch_payment_gate import holds_for_orders
    jalur, sudah = await _jalur_muat(p), await _surat_terbit(p)
    lewat = jalur.get("lewat_gerbang", False)
    macet = (await terbit_sj.truk_terhenti([p["id"]])).get(p["id"], "")
    ids = [x["roll_id"] for m in p["muatan"] for isi in (m.get("roll") or {}).values() for x in isi]
    buku = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [*ids, *(i for m in p["muatan"] for i in m.get("dipilih") or [])]}}, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "length_remaining": 1, "unit": 1, "rfid_tag_id": 1})}
    oids = [m["order_id"] for m in p["muatan"]]
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": oids}}, {"_id": 0})}
    disusun = p["status"] == "disusun"
    bayar = await syarat_kirim.tanda_kirim(oids, await holds_for_orders(oids)) if disusun and oids else {}
    batal_, ditolak = await so_cancel_service.held_orders(oids), await roll_ditolak_pesanan.tanda_banyak(ids)
    from services import loading_check_service as lcs
    cek = await lcs.untuk_pengiriman(p, pesanan, buku) if disusun else {}
    out, belum = {}, []
    for m in p["muatan"]:
        o, berlaku = pesanan.get(m["order_id"]) or {}, (m["order_id"], m["rencana_id"]) in sudah or bool(m.get("surat_lama"))
        naik = [x for isi in (m.get("roll") or {}).values() for x in isi]
        nama = {b["product_id"]: b["product_name"] for b in (rk.satu(o, m["rencana_id"]) or {}).get("baris") or []} if o else {}
        rolls = [{"roll_id": i, "roll_no": r.get("roll_no") or "", "product_id": r.get("product_id"), "product_name": nama.get(r.get("product_id"), ""), "lot": r.get("lot") or "", "panjang": round(float(r.get("length_remaining") or 0), 2),
                  "satuan": r.get("unit") or "", "dimuat": bool(x), "terkunci": bool(x) and berlaku, "dipindai": bool(x and (x.get("cara") in ("alat", "pindai") or i in cek.get(m["id"], {}).get("cocok", ()))), "ditolak": ditolak.get(i)}
                 for i in dict.fromkeys([*(m.get("dipilih") or []), *(x["roll_id"] for x in naik)]) if (r := buku.get(i)) for x in [next((x for x in naik if x["roll_id"] == i), None)]]
        jumlah: Dict[str, float] = {}
        for r in rolls:
            if r["dimuat"]:
                jumlah[r["satuan"]] = round(jumlah.get(r["satuan"], 0.0) + r["panjang"], 2)
        s = m.get("surat")
        kunci = (p.get("warehouse_id") or "", m["order_id"], m["rencana_id"])
        # Yang suratnya sudah berlaku atau dikirim ulang: barangnya tidak diperiksa lagi, bayarnya tetap (dinilai lagi oleh `_melangkah`)
        tahan = None if not disusun or not o else await siap_dimuat._tahan(
            o, kunci, [{**buku[x["roll_id"]]} for x in naik if x["roll_id"] in buku], bayar.get(m["order_id"]), m["order_id"] in batal_, ditolak) if naik and not berlaku else (
            siap_dimuat.tahan_bayar(o, kunci, bayar.get(m["order_id"])))
        out[m["id"]] = {"surat_ulang": sorted({n for d in await kirim_ulang.siap_diambil(m, p["id"]) for n in d.get("shipment_nos") or []}) if disusun and m.get("kirim_ulang") else [], "surat": {"nomor": s["nomor"], "cetakan": s.get("cetakan") or 1, "berlaku": berlaku, "lama": bool(s.get("lama")), "cetak": "" if s.get("lama") else f"/api/pdf/render/surat_jalan_siap/{m['id']}",
                                  "roll": sum(1 for r in rolls if r["dimuat"]), "jumlah": [{"qty": q, "unit": u} for u, q in jumlah.items()]} if s else None, "rolls": rolls, "tahan": tahan, "cek": cek.get(m["id"], {}).get("sesi"),
                        "tanpa_tag": None if berlaku else cek.get(m["id"], {}).get("tanpa_tag")}
        if not berlaku and not naik and not await kirim_ulang.siap_diambil(m, p["id"]):
            belum.append(m["order_number"])
    baru = any(m.get("roll") and not m.get("surat_lama") and (m["order_id"], m["rencana_id"]) not in sudah for m in p["muatan"])
    aksi = "" if not disusun else "surat_jalan" if lewat and baru else "serahkan" if p["mode"] == DIAMBIL else "berangkat"
    tertahan = [f"{m['order_number']}: {out[m['id']]['tahan']['kalimat']}" for m in p["muatan"] if out[m["id"]]["tahan"]]
    tertahan += [f"{m['order_number']}: {x}" for m in p["muatan"] for x in [cek[m["id"]]["sesi"] and cek[m["id"]]["kalimat"] or (out[m["id"]]["tanpa_tag"] or {}).get("kalimat")] if x] if cek else []
    sebab = ("" if macet or not aksi else f"{', '.join(dict.fromkeys(belum))}: belum ada barang yang dimuat." if belum else tertahan[0] if tertahan else
             "Isi kendaraan dan sopirnya dulu." if aksi == "berangkat" and p["mode"] == "own_fleet" and not (p.get("vehicle_plate") and p.get("driver_name")) else
             "Ambil foto muat dulu." if aksi == "berangkat" and p["mode"] == "own_fleet" and p["muatan"] and not p.get("photos") else "")
    return {"per_muatan": out, "lewat_gerbang": lewat, "peringatan_gerbang": jalur.get("peringatan", "") if disusun else "", "terhenti": bool(macet), "surat_batal": p.get("surat_batal") or [],
            "kode_ambil": (p.get("kode_ambil") or "") if lihat_kode else "", "kode_ambil_tersembunyi": bool(p.get("kode_ambil")) and not lihat_kode,
            "tombol": {"aksi": macet or aksi, "label": "Lanjutkan" if macet else label_tombol(p["mode"], aksi), "boleh": bool(macet or aksi) and not sebab, "sebab": sebab}}


def label_tombol(mode: str, aksi: str) -> str:
    return {"surat_jalan": "Terbitkan surat jalan", "serahkan": "Serahkan dengan kode", "berangkat": "Diserahkan ke kurir" if mode == "expedition" else "Berangkat"}.get(aksi, "")


async def _tidak_melebihi_jatah(p: Dict[str, Any]) -> None:
    """PP-03 (PG-976) — surat jalan yang memuat jauh lebih banyak daripada yang direncanakan naik truk ini (isi truknya dikurangi sesudah
    surat jalannya terbit, di versi lama) tidak dibawa berangkat."""
    from core_utils import qty_num_id
    for m in p["muatan"]:
        if not m.get("baris"):
            continue
        order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}) or {}
        r = rk.satu(order, m["rencana_id"]) if order else None
        batas = daftar_muat.jatah(r, m["baris"]) if r else {}
        for pid, b in batas.items():
            sj = [s for s in await db.shipments.find({"perjalanan_id": p["id"], "order_id": m["order_id"], "rencana_id": {"$in": [m["rencana_id"], "", None]}, "product_id": pid,
                                                      "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0, "shipment_no": 1, "qty": 1, "unit": 1, "rolls": 1}).to_list(None)]
            jumlah = round(sum(float(s.get("qty") or 0) for s in sj), 2)
            if daftar_muat.melebihi(jumlah, b, [float(x.get("length") or 0) for s in sj for x in s.get("rolls") or []]):
                raise rk.galat("LEBIH_JATAH", f"{m['order_number']}: surat jalan {', '.join(dict.fromkeys(s['shipment_no'] for s in sj))} memuat {qty_num_id(jumlah)} {sj[0].get('unit') or ''}, "
                                              f"sedangkan truk ini direncanakan membawa {qty_num_id(b)}. Batalkan surat jalannya lalu terbitkan lagi, atau ubah jumlahnya di perjalanan.", 409)


async def masih_di_jalan(perjalanan_id: str) -> bool:
    """Masih ada kiriman yang diantar, atau barang retur yang belum dijemput, di perjalanan yang sudah berangkat."""
    return bool(await db.logistics_deliveries.find_one({"perjalanan_id": perjalanan_id, "status": "in_transit"}, {"_id": 1})
                or await db[COLL].find_one({"id": perjalanan_id, "status": "berangkat", "jemput.status": "rencana"}, {"_id": 1}))


async def segarkan(perjalanan_id: Optional[str]) -> None:
    """Dipanggil sesudah satu kirimannya diterima/gagal: tidak ada lagi yang di jalan → perjalanan selesai."""
    if not perjalanan_id or await masih_di_jalan(perjalanan_id) or await db.logistics_deliveries.find_one(
            {"perjalanan_id": perjalanan_id, "status": {"$in": ["prepared", "loaded"]}}, {"_id": 1}):
        return
    await pintu_status.tulis(COLL, {"id": perjalanan_id, "status": "berangkat"}, {
        "$set": {"status": "selesai", "selesai_pada": now_iso(), "updated_at": now_iso()}, "$inc": {"versi": 1}})


async def selesai_di_jalan(perjalanan_id: str) -> None:
    """Sesudah satu titik jemput dicatat: tidak ada pekerjaan lagi → kendaraannya lepas dan perjalanannya selesai."""
    from services import fleet_service
    p = await ambil(perjalanan_id)
    if p.get("vehicle_id") and not await masih_di_jalan(perjalanan_id):
        await fleet_service.release(perjalanan_id)
    await segarkan(perjalanan_id)
