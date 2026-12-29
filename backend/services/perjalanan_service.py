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

Roll yang naik truk ini ada di `muatan[].roll` dan hanya ditulis `daftar_muat` (PP-03). Selama surat jalannya berlaku, isi truk tidak bisa
dikurangi di bawah surat jalan itu: batalkan dulu surat jalannya.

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
MODE = {"own_fleet": "Armada sendiri", "expedition": "Ekspedisi"}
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
    return {**p, "status_label": STATUS.get(p.get("status"), p.get("status")), "mode_label": MODE.get(p.get("mode"), "")}


def sebut(p: Dict[str, Any]) -> str:
    """"B 1234 XY · Asep" atau "JNE Reguler · resi …"."""
    isi = (p.get("vehicle_plate"), p.get("driver_name")) if p.get("mode") == "own_fleet" else (
        p.get("courier_name"), p.get("service_level"), f"resi {p['tracking_no']}" if p.get("tracking_no") else "")
    return " · ".join(x for x in isi if x) or MODE.get(p.get("mode"), "")


# ── armada & sopir ──────────────────────────────────────────────────────────────────────────────────────────────────
async def _pengangkut(isi: Dict[str, Any], perjalanan_id: str = "", lama: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Isian kendaraan + sopir, atau ekspedisi + layanan + resi. Sopir dan kendaraan boleh dari PT mana pun, dan boleh yang sedang di
    jalan bila tanggalnya sesudah ia pulang (P1-B). Yang tidak diganti di tanggal yang sama tidak dinilai lagi: berangkatnya yang menunggu."""
    from services import logistics_service as lg
    from services import kendaraan_service
    mode = str(isi.get("mode") or "own_fleet")
    if mode not in MODE:
        raise rk.galat("ARMADA_SALAH", "Pilih armada sendiri atau ekspedisi.")
    out = {"mode": mode, "vehicle_id": "", "vehicle_plate": "", "driver_user_id": "", "driver_name": "", "ekspedisi_id": "",
           "courier_name": "", "service_level": "", "tracking_no": ""}
    if mode == "expedition":
        k = await rk.periksa_kurir({"jenis": "ekspedisi", "ekspedisi_id": isi.get("ekspedisi_id"), "layanan": isi.get("service_level")},
                                   "Perjalanan ini")
        if not k["ekspedisi_id"]:
            raise rk.galat("EKSPEDISI_KOSONG", "Pilih ekspedisinya.")
        return {**out, "ekspedisi_id": k["ekspedisi_id"], "courier_name": k["ekspedisi_nama"], "service_level": k["layanan"],
                "tracking_no": " ".join(str(isi.get("tracking_no") or "").split())[:60]}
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


# ── muatan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _muatan_lain(order_id: str, kecuali: str) -> List[Dict[str, Any]]:
    """Muatan pesanan ini di perjalanan lain yang belum batal."""
    out = []
    async for p in db[COLL].find({"muatan.order_id": order_id, "status": {"$ne": "batal"}, "id": {"$ne": kecuali}},
                                 {"_id": 0, "id": 1, "number": 1, "status": 1, "muatan": 1}):
        out += [{**m, "perjalanan": p["number"], "perjalanan_id": p["id"], "status": p["status"]} for m in p["muatan"] if m["order_id"] == order_id]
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


async def _susun_muatan(masukan: List[Dict[str, Any]], perjalanan_id: str, semula: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Periksa tiap kiriman: ada, dikirim (bukan diambil), belum berangkat, dan tidak dibawa dua truk melebihi isinya.
    Dipanggil di bawah kunci semua pesanannya."""
    from services import rencana_keadaan as keadaan
    from services.papan_kirim import JALAN
    if len(masukan) > MAKS_MUATAN:
        raise rk.galat("MUATAN_TERLALU_BANYAK", f"Paling banyak {MAKS_MUATAN} kiriman dalam satu perjalanan.")
    out: List[Dict[str, Any]] = []
    for urut, m in enumerate(masukan, 1):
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
        if r["cara"] == "ambil":
            raise rk.galat("KIRIMAN_DIAMBIL", f"{nama} diambil sendiri oleh pelanggan, jadi tidak ikut perjalanan.")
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
        lama_ini = next((x for x in semula if x["order_id"] == order["id"] and x["rencana_id"] == r["id"]), None)
        semua_lain = next((x for x in disusun if not x.get("baris")), None)
        gagal, gabungan = await kirim_ulang.cari(order, r["id"])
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
            if minta > sisa + rk.EPS and not tetap:      # truk lain boleh membawa lebih kurang dari satu roll; mengganti sopir tidak menagihnya di sini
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
        out.append({"id": m.get("id") or new_id("mu"), "order_id": order["id"], "order_number": order.get("number", ""),
                    "customer_name": order.get("customer_name", ""), "entity_id": order.get("entity_id", ""),
                    "rencana_id": r["id"], "tujuan": r["alamat_ringkas"], "kota": r["kota"], "baris": baris, "urut": urut,
                    **({"roll": roll} if (roll := (lama_ini or {}).get("roll")) else {}),
                    **({"kirim_ulang": [x["id"] for x in gagal]} if gagal and not baris else {})})
    return out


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


async def simpan(isi: Dict[str, Any], actor: Dict[str, Any], perjalanan_id: str = "", *, id_baru: str = "") -> Dict[str, Any]:
    """Buat atau ubah perjalanan yang belum berangkat. Kiriman yang belum ditetapkan, atau tanggal/kurirnya berbeda dari
    rencana sales, ikut ditetapkan di sini (berbeda → `alasan` wajib dan sales diberi tahu). `id_baru` = id yang sudah ditulis pemanggil di
    niatnya (tombol Kirim, `terbit_sj`), supaya yang diteruskan tidak membuat perjalanan kedua."""
    from services import jemput_retur, location_scope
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
    angkut = await _pengangkut(isi, perjalanan_id, lama)
    async with kunci_pesanan(ids - {""}, "menyusun perjalanan"):
        if lama:      # daftar rollnya bisa bertambah selagi menunggu kunci
            from services.terbit_sj import pastikan_tuntas
            await pastikan_tuntas(perjalanan_id)
            lama = await ambil(perjalanan_id)
            if lama["versi"] != int(isi.get("versi") or 0):      # kiriman lain baru saja ikut truk ini lewat tombol Kirim
                raise rk.galat("STATE_CHANGED", f"Perjalanan {lama['number']} baru saja diubah {lama.get('diubah_oleh') or 'orang lain'}. "
                                                "Muat ulang lalu coba lagi.", 409)
        muatan = await _susun_muatan(masukan, perjalanan_id, (lama or {}).get("muatan") or [])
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
        await _tetapkan_kiriman(muatan, masukan, angkut, tanggal, isi.get("alasan") or "", actor)
        kini = now_iso()
        doc = {**angkut, "tanggal": tanggal or (lama or {}).get("tanggal", ""), "muatan": muatan, "jemput": jemput,
               "entity_ids": sorted({m["entity_id"] for m in (*muatan, *jemput)}), "gudang_ids": await muat_truk.gudang_muatan(muatan),
               "catatan": " ".join(str(isi.get("catatan") or "").split())[:300], "diubah_oleh": actor.get("name", ""), "updated_at": kini}
        if lama:
            hasil = await db[COLL].find_one_and_update(
                {"id": perjalanan_id, "status": "disusun", "versi": lama["versi"]},
                {"$set": doc, "$inc": {"versi": 1}, "$push": {"timeline": _acara("diubah", actor, f"{_isi_truk(muatan, jemput)}, {sebut(angkut)}")}},
                projection={"_id": 0}, return_document=ReturnDocument.AFTER)
            if not hasil:
                raise rk.galat("STATE_CHANGED", "Perjalanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
        else:
            hasil = {"id": id_baru or new_id("pjl"), "number": await next_doc_number(COLL, "number", "JLN-"), "status": "disusun", "versi": 1,
                     "warehouse_id": str(isi.get("warehouse_id") or ""), **doc, "photos": [], "created_by": actor.get("name", ""),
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
    kurir = {"jenis": "armada"} if angkut["mode"] == "own_fleet" else {
        "jenis": "ekspedisi", "ekspedisi_id": angkut["ekspedisi_id"], "layanan": angkut["service_level"]}
    versi_layar = {(m.get("order_id"), m.get("rencana_id")): m.get("versi") for m in masukan}
    for m in muatan:
        order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0})
        r = rk.satu(order, m["rencana_id"])
        mau = await rk.periksa_kurir(kurir, "Perjalanan ini")
        tgl = tanggal or r["tanggal"]
        if r["status"] == rk.FINAL and ((r["tanggal"] == tgl and r["kurir"] == mau) or m["baris"]):
            continue      # dibagi ke beberapa armada: tanggal & kurir tiap armada ada di perjalanannya
        v = versi_layar.get((m["order_id"], m["rencana_id"]))
        await rencana_ubah.tetapkan(m["order_id"], m["rencana_id"], {
            "versi": r["versi"] if v is None else v, "tanggal": tgl, "kurir": mau, "alasan": alasan}, actor, ulang=bool(m.get("kirim_ulang")))


# ── tombol Kirim: ikut perjalanan yang sudah ada (PP-03) ────────────────────────────────────────────────────────────
async def periksa_truk(isi: Dict[str, Any], tanggal: str) -> Dict[str, Any]:
    """Pengangkut yang dipilih di tombol Kirim, sudah lengkap dan boleh dipakai hari ini. Kurang isiannya → kalimat yang menyebut apa."""
    mode = str(isi.get("mode") or "own_fleet")
    if mode == "own_fleet" and not (isi.get("vehicle_id") or " ".join(str(isi.get("vehicle_plate") or "").split())):
        raise rk.galat("TRUK_KOSONG", "Truknya belum dipilih. Pilih kendaraan atau ketik nomor polisinya, lalu kirim lagi.")
    if mode == "own_fleet" and not (isi.get("driver_user_id") or " ".join(str(isi.get("driver_name") or "").split())):
        raise rk.galat("SOPIR_KOSONG", "Sopirnya belum diisi. Pilih akun sopir atau ketik namanya, lalu kirim lagi.")
    if mode == "expedition" and not isi.get("ekspedisi_id"):
        raise rk.galat("EKSPEDISI_KOSONG", "Ekspedisinya belum dipilih. Pilih ekspedisinya, lalu kirim lagi.")
    return await _pengangkut({**isi, "tanggal": tanggal})


def truk_sama(p: Dict[str, Any], isi: Dict[str, Any]) -> bool:
    """Truk dan sopir yang sama: menurut nomor polisinya, dan akun sopirnya atau namanya bila diketik."""
    from services.kendaraan_service import kunci_plat
    if not kunci_plat(p.get("vehicle_plate")) or kunci_plat(p.get("vehicle_plate")) != kunci_plat(isi.get("vehicle_plate")):
        return False
    if p.get("driver_user_id") and isi.get("driver_user_id"):
        return p["driver_user_id"] == isi["driver_user_id"]
    return " ".join(str(p.get("driver_name") or "").lower().split()) == " ".join(str(isi.get("driver_name") or "").lower().split())


async def belum_berangkat(warehouse_id: str, tanggal: str, pts: Optional[Iterable[str]]) -> List[Dict[str, Any]]:
    """Perjalanan armada sendiri dari gudang ini hari itu yang belum berangkat, untuk tombol Kirim. `pts` = PT yang boleh diurus penekannya:
    perjalanan yang membawa barang PT lain tidak ditawarkan, karena ia tidak bisa memberangkatkannya."""
    q: Dict[str, Any] = {"status": "disusun", "mode": "own_fleet", "warehouse_id": warehouse_id or "__none__", "tanggal": tanggal, "vehicle_plate": {"$nin": ["", None]}}
    rows = await db[COLL].find(q, {"_id": 0, "id": 1, "number": 1, "vehicle_id": 1, "vehicle_plate": 1, "driver_user_id": 1, "driver_name": 1, "entity_ids": 1,
                                   "muatan.order_id": 1, "muatan.rencana_id": 1}).sort("number", 1).to_list(None)
    boleh = None if pts is None else set(pts)
    return [p for p in rows if len(p["muatan"]) < MAKS_MUATAN and (boleh is None or set(p.get("entity_ids") or []) <= boleh)]


async def ikutkan(perjalanan_id: str, masukan: Dict[str, Any], actor: Dict[str, Any], *, alasan: str, muatan_id: str) -> Dict[str, Any]:
    """Satu kiriman naik ke perjalanan yang sudah ada dan belum berangkat, di bawah kunci pesanannya sendiri: kiriman lain di truk itu tidak
    disentuh. Yang sudah ada di sana (susulan) ditambah jumlahnya. `muatan_id` sudah tertulis di niatnya, jadi aman diulang."""
    p = await ambil(perjalanan_id)
    ini = next((m for m in p["muatan"] if m["order_id"] == masukan["order_id"] and m["rencana_id"] == masukan["rencana_id"]), None)
    if ini and ini["id"] == muatan_id:
        return p
    if p["status"] != "disusun":
        raise rk.galat("TRUK_BERANGKAT", f"Perjalanan {p['number']} baru saja {STATUS[p['status']].lower()}. Muat ulang, lalu kirim dengan truk lain atau perjalanan baru.", 409)
    if ini and (ini.get("baris") or []) == masukan["baris"]:
        return p
    m, = await _susun_muatan([masukan], perjalanan_id, [ini] if ini else [])
    await _tetapkan_kiriman([m], [masukan], p, p["tanggal"], alasan, actor)
    kini = now_iso()
    umum = {"updated_at": kini, "diubah_oleh": actor.get("name", "")}
    if ini:
        res = await db[COLL].update_one({"id": perjalanan_id, "status": "disusun", "muatan.id": ini["id"]}, {
            "$set": {"muatan.$.baris": m["baris"], **umum}, "$inc": {"versi": 1}, "$push": {"timeline": _acara("susulan", actor, f"{m['order_number']}: barang susulan ikut")}})
    else:
        baru = {**m, "id": muatan_id, "urut": max([x.get("urut") or 0 for x in p["muatan"]], default=0) + 1}
        res = await db[COLL].update_one(
            {"id": perjalanan_id, "status": "disusun", f"muatan.{MAKS_MUATAN - 1}": {"$exists": False},
             "muatan": {"$not": {"$elemMatch": {"order_id": m["order_id"], "rencana_id": m["rencana_id"]}}}},
            {"$push": {"muatan": baru, "timeline": _acara("kiriman_ikut", actor, f"{m['order_number']} ikut truk ini")}, "$inc": {"versi": 1}, "$set": umum,
             "$addToSet": {"entity_ids": m["entity_id"], "gudang_ids": {"$each": await muat_truk.gudang_muatan([m])}}})
    if not res.matched_count:
        raise rk.galat("TRUK_BERANGKAT", f"Perjalanan {p['number']} baru saja berangkat atau isinya diubah. Muat ulang lalu kirim lagi.", 409)
    if not ini:
        await _catat_di_pesanan(p, [m], "masuk_perjalanan", muatan_id, actor, f"{sebut(p)}{', ' + p['tanggal'] if p['tanggal'] else ''}.")
    return await ambil(perjalanan_id)


async def batal_ikut(perjalanan_id: str, muatan_id: str, semula: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> None:
    """Kebalikan `ikutkan`, untuk kiriman yang surat jalannya tidak jadi terbit: perjalanannya kembali seperti sebelum ia ikut."""
    if semula:
        await db[COLL].update_one({"id": perjalanan_id, "status": "disusun", "muatan.id": semula["id"]}, {
            "$set": {"muatan.$.baris": semula["baris"], "updated_at": now_iso()}, "$inc": {"versi": 1}})
        return
    p = await db[COLL].find_one({"id": perjalanan_id, "status": "disusun", "muatan.id": muatan_id}, {"_id": 0})
    if not p:
        return
    m = next(x for x in p["muatan"] if x["id"] == muatan_id)
    sisa = [x for x in p["muatan"] if x["id"] != muatan_id]
    res = await db[COLL].update_one({"id": perjalanan_id, "status": "disusun", "versi": p["versi"]}, {
        "$pull": {"muatan": {"id": muatan_id}}, "$inc": {"versi": 1}, "$push": {"timeline": _acara("kiriman_keluar", actor, f"{m['order_number']}: surat jalannya tidak jadi terbit")},
        "$set": {"updated_at": now_iso(), "entity_ids": sorted({x["entity_id"] for x in (*sisa, *(p.get("jemput") or []))}), "gudang_ids": await muat_truk.gudang_muatan(sisa)}})
    if not res.modified_count:      # kiriman lain baru saja ikut atau rollnya dipindai: dibaca lagi
        return await batal_ikut(perjalanan_id, muatan_id, semula, actor)
    await _catat_di_pesanan(p, [m], "keluar_perjalanan", f"{muatan_id}:batal", actor, "surat jalannya tidak jadi terbit.")


async def truk_terakhir(warehouse_id: str) -> Optional[Dict[str, Any]]:
    """Truk dan sopir yang terakhir dipakai gudang ini, isian awal tombol Kirim (PP-03). `halangan` = kenapa tidak bisa dipakai hari ini
    (masih di jalan, sudah tidak aktif): disebut, tidak dipilihkan."""
    from services import kendaraan_service
    from services import logistics_service as lg
    from services.book_date import tanggal_buku
    p = await db[COLL].find_one({"mode": "own_fleet", "status": {"$ne": "batal"}, "vehicle_plate": {"$nin": ["", None]},
                                 "$or": [{"warehouse_id": warehouse_id}, {"warehouse_id": {"$in": ["", None]}, "gudang_ids": warehouse_id}]},
                                {"_id": 0, "mode": 1, "vehicle_id": 1, "vehicle_plate": 1, "driver_user_id": 1, "driver_name": 1}, sort=[("created_at", -1)])
    if not p:
        return None
    try:
        if p.get("vehicle_id"):
            await kendaraan_service.boleh_dipakai(p["vehicle_id"], tanggal=tanggal_buku())
        if p.get("driver_user_id"):
            await lg.sopir_sah(p["driver_user_id"])
            await lg.sopir_kosong(p["driver_user_id"], tanggal=tanggal_buku())
    except ValueError as exc:
        return {**p, "halangan": str(exc)}
    return {**p, "halangan": ""}


async def batalkan_kosong(perjalanan_id: str, sebab: str, actor: Dict[str, Any]) -> None:
    """Perjalanan yang disusun bersama surat jalannya, tetapi surat jalannya tidak jadi terbit: tidak ditinggal kosong. Dipanggil `terbit_sj`
    sambil memegang kunci pesanan."""
    p = await db[COLL].find_one({"id": perjalanan_id, "status": "disusun"}, {"_id": 0})
    if not p:
        return
    res = await pintu_status.tulis(COLL, {"id": perjalanan_id, "status": "disusun"}, {
        "$set": {"status": "batal", "alasan_batal": sebab, "updated_at": now_iso()}, "$inc": {"versi": 1}, "$push": {"timeline": _acara("batal", actor, sebab)}})
    if res.modified_count:
        await _catat_di_pesanan(p, p["muatan"], "perjalanan_batal", "batal", actor, f"{sebab}.")


async def _samakan_pengiriman(p: Dict[str, Any]) -> None:
    """Pengiriman yang sudah lahir dari perjalanan ini (surat jalannya sudah terbit) memakai kendaraan & sopir yang baru."""
    await db.logistics_deliveries.update_many({"perjalanan_id": p["id"], "status": {"$in": ["prepared", "loaded"]}}, {"$set": {
        **{k: p[k] for k in ("mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "courier_name",
                             "service_level", "tracking_no")}, "eta": p["tanggal"], "updated_at": now_iso()}})


async def keluarkan(order_id: str, rencana_id: str, actor: Dict[str, Any], sebab: str) -> List[str]:
    """Cabut satu kiriman dari semua perjalanan yang masih disusun. → nomor perjalanannya."""
    out = []
    async for p in db[COLL].find({"status": "disusun", "muatan": {"$elemMatch": {"order_id": order_id, "rencana_id": rencana_id}}},
                                 {"_id": 0, "id": 1, "number": 1, "muatan": 1, "versi": 1}):
        m = next(x for x in p["muatan"] if x["order_id"] == order_id and x["rencana_id"] == rencana_id)
        await db[COLL].update_one({"id": p["id"], "status": "disusun"}, {
            "$pull": {"muatan": {"order_id": order_id, "rencana_id": rencana_id}}, "$inc": {"versi": 1},
            "$set": {"updated_at": now_iso(), "diubah_oleh": actor.get("name", "")},
            "$push": {"timeline": _acara("kiriman_keluar", actor, f"{m['order_number']}: {sebab}")}})
        await _catat_di_pesanan(p, [m], "keluar_perjalanan", f"{rencana_id}:{p['versi']}", actor, f"{sebab}.")
        out.append(p["number"])
    return out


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
            "$push": {"timeline": _acara("batal", actor, alasan)}})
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
        syarat.append(cari)
    dasar = {"$and": syarat}
    counts = {r["_id"]: r["n"] async for r in db[COLL].aggregate([{"$match": dasar}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    saring = {"$and": [*syarat, {"status": status}]} if status else dasar
    total = await db[COLL].count_documents(saring)
    rows = await db[COLL].find(saring, {"_id": 0, "timeline": 0}).sort([("tanggal", -1), ("number", -1), ("id", -1)]).skip(
        (page - 1) * page_size).limit(page_size).to_list(page_size)
    dibawa = [p for p in rows if p.get("driver_user_id") == aku["driver_user_id"] and any(j.get("status") == "dibawa" for j in p.get("jemput") or [])]
    if dibawa:   # G4-B — sopir tetap melihat barang retur yang masih ia bawa, juga sesudah semua tujuannya didatangi
        from services import jemput_retur
        for p, isi in zip(dibawa, await jemput_retur.lengkapi(dibawa)):
            p["jemput"] = isi["jemput"]
    asal = await sebut_gudang(rows)
    return {**envelope([_ringkas(label({**(p if p.get("driver_user_id") == aku["driver_user_id"] else muat_truk.saring(p, ctx.allowed_entity_ids, pesanan)), **asal[p["id"]]}))
                        for p in rows], total, page, page_size), "counts": counts}


def _ringkas(p: Dict[str, Any]) -> Dict[str, Any]:
    return {**{k: v for k, v in p.items() if k not in ("photos",)}, "muatan": [{k: v for k, v in m.items() if k != "roll"} for m in p.get("muatan") or []], "armada": sebut(p), "jumlah_kiriman": len(p.get("muatan") or []),
            "jemput": p.get("jemput") or [], "jumlah_jemput": len(p.get("jemput") or []),
            "jumlah_foto": len(p.get("photos") or []), "kota": list(dict.fromkeys(m["kota"] for m in p.get("muatan") or [] if m.get("kota")))}


async def gudang_siap(m: Dict[str, Any]) -> List[str]:
    """Gudang yang barang kiriman ini sudah diambil dan belum berangkat."""
    from services.shipment_service import NON_DISPATCHABLE
    order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0, "rencana_kirim": 1}) or {}
    q = {"order_id": m["order_id"], "flow_type": "outbound", "status": {"$nin": list(NON_DISPATCHABLE)},
         **({"rencana_id": m["rencana_id"]} if rk.dipecah(order) else {})}
    return list(dict.fromkeys([t["warehouse_id"] async for t in db.wms_tasks.find(q, {"_id": 0}).sort("warehouse_id", 1)
                               if float(t.get("picked_qty") or 0) - float(t.get("shipped_qty") or 0) > rk.EPS]))


async def rinci(perjalanan_id: str, *, pts: Optional[Iterable[str]] = None, pesanan: Optional[List[str]] = None) -> Dict[str, Any]:
    """Perjalanan + tiap kirimannya: keadaan barang, surat jalan yang dibawa armada INI, dan pengirimannya. `pts` dan `pesanan`
    membatasi yang ditampilkan ke PT dan pesanan pembacanya (`muat_truk.saring`)."""
    from services import rencana_keadaan as keadaan
    from services import shipment_load_service as sls
    p = await ambil(perjalanan_id)
    p = muat_truk.saring({**p, **(await sebut_gudang([p]))[perjalanan_id]}, pts, pesanan)
    disusun = p["status"] == "disusun"
    oids = list(dict.fromkeys(m["order_id"] for m in p["muatan"]))
    orders = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": oids}}, {"_id": 0})}
    per = await keadaan.banyak(orders.values())
    semua = await db.logistics_deliveries.find({"perjalanan_id": perjalanan_id}, {"_id": 0}).sort(_URUT_KIRIM).to_list(MAKS_MUATAN * 4)
    ulang = {d["id"] for m in p["muatan"] if disusun for d in await kirim_ulang.siap_diambil(m, perjalanan_id)}
    pindah = {i for d in semua if d.get("digantikan") for i in d.get("shipment_ids") or []}
    sj: Dict[tuple, List[Dict[str, Any]]] = {}
    async for s in db.shipments.find({"$or": [{"perjalanan_id": perjalanan_id}, {"logistics_id": {"$in": list(ulang)}}, {"id": {"$in": list(pindah)}}],
                                      "order_id": {"$in": oids}, "status": {"$nin": list(sls.INACTIVE)}}, {"_id": 0}):
        sj.setdefault((s["order_id"], s.get("rencana_id") or ""), []).append(s)
    status = {d["id"]: d["status"] async for d in db.logistics_deliveries.find(
        {"id": {"$in": [s["logistics_id"] for rows in sj.values() for s in rows if s.get("logistics_id")]}}, {"_id": 0, "id": 1, "status": 1})}
    kirim = [d for d in semua if d["status"] != "cancelled" and ((pts is None and pesanan is None) or muat_truk.pengiriman_terlihat(d, p))]
    from services.work_labels import entity_names
    pt = await entity_names(m.get("entity_id") for m in p["muatan"])   # sopir bisa membawa barang PT di luar penugasannya
    muatan = []
    for m in sorted(p["muatan"], key=lambda x: x.get("urut") or 0):
        m = {k: v for k, v in m.items() if k != "roll"}      # daftarnya tampil lewat `isi_truk`
        r = next((x for x in per.get(m["order_id"]) or [] if x["id"] == m["rencana_id"]), None)
        surat = [{**{k: x[k] for k in ("id", "shipment_no", "qty_text", "qty_rolls", "created_at", "logistics_id")},
                  "dikirim_ulang": x["logistics_id"] in ulang, "pindah": x["id"] in pindah,
                  "bisa_dibatalkan": x["id"] not in pindah and status.get(x["logistics_id"], "prepared") in ("prepared", "loaded", "failed"),
                  "barang": [{k: b.get(k) for k in ("product_name", "sku", "qty", "unit", "rolls")} for b in x["products"]]}
                 for x in (sls.summarize(g) for g in sls.group_docs(sj.get((m["order_id"], m["rencana_id"]), [])))]
        baca = {**r, **({"keadaan": r["sisa"]["keadaan"], "keadaan_label": r["sisa"]["keadaan_label"]} if disusun and r["sisa"] else {})} if r else {}
        jadi = None if disusun else muat_truk.hasil(m, semua)
        if jadi:      # riwayat truk ini, bukan keadaan kiriman itu sekarang
            baca.update({"keadaan": jadi["keadaan"], "keadaan_label": keadaan.KEADAAN[jadi["keadaan"]]})
        muatan.append({**m, "entity_name": pt.get(m.get("entity_id"), ""), "ada": bool(r), **{k: baca[k] for k in (
            "keadaan", "keadaan_label", "versi", "jumlah", "tanggal", "kalimat", "alamat_ringkas", "ke", "dari", "status", "gagal") if k in baca},
                       "hasil": jadi, "barang": _barang_muatan(m, r, disusun), "semua_barang": _barang_muatan({}, r, disusun), "surat_jalan": surat,
                       "isi_truk": await _isi_roll(orders.get(m["order_id"]), m, perjalanan_id, sj.get((m["order_id"], m["rencana_id"]), [])) if disusun else [],
                       "kurang": (m.get("kurang") or []) if not disusun else await muat_truk.kurang(m, perjalanan_id) if surat else []})
    from services import logistics_service as lg
    from services import jemput_retur, ongkir_service
    return {**_ringkas(label(p)), "jemput": (await jemput_retur.lengkapi([p]))[0]["jemput"], "timeline": p.get("timeline") or [], "photos": [{k: f[k] for k in ("id", "kind", "filename", "at", "by")} for f in p["photos"]],
            "muatan": muatan, "pengiriman": [{k: v for k, v in lg._enrich(d).items() if k not in ("timeline", "pickup_code", "shipping_cost")} for d in kirim],
            "belum_tuntas": p["status"] == "berangkat" and (any(d["status"] in BELUM_JALAN and not d.get("departed_at") for d in semua) or any(
                s.get("logistics_status") in BELUM_JALAN and status.get(s.get("logistics_id")) == "in_transit" for rows in sj.values() for s in rows)),
            "bisa_catat_ongkir": bool(muatan and await ongkir_service.kiriman_truk(perjalanan_id)),
            "siap_berangkat": disusun and bool(muatan or p.get("jemput")) and all(m["surat_jalan"] for m in muatan)}


async def _isi_roll(order: Optional[Dict[str, Any]], m: Dict[str, Any], perjalanan_id: str, sj: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """PP-03 — roll yang akan tertulis di surat jalan muatan ini, per gudang yang surat jalannya belum terbit. Layar mengirim daftar yang
    sama saat menekan Terbitkan, jadi roll yang ditambah orang lain sesudahnya tidak ikut diam-diam."""
    from services.handheld_tasks import wh_names
    r = rk.satu(order, m["rencana_id"]) if order else None
    if not r:
        return []
    terbit = {s.get("warehouse_id") for s in sj if s.get("daftar_truk") and s.get("perjalanan_id") == perjalanan_id}
    gudang = [w for w in await gudang_siap(m) if w not in terbit]
    nama, barang = await wh_names(gudang), {b["product_id"]: b["product_name"] for b in r["baris"]}
    out = []
    from services.terbit_sj import terhenti
    for w in gudang:
        macet = await terhenti(order["id"], w, r["id"])
        if macet and macet["perjalanan_id"] == perjalanan_id:      # server mati di tengah: rollnya sudah keluar, dan tombol Terbitkan melanjutkannya
            rolls = await db.inventory_rolls.find({"id": {"$in": macet["roll_ids"]}}, {"_id": 0}).sort("roll_no", 1).to_list(None)
            x = {"rolls": rolls, "sumber": "terhenti", "calon": rolls}
        else:
            x = await daftar_muat.isi(order, r, w, perjalanan_id)
        jumlah: Dict[str, float] = {}
        for z in x["rolls"]:
            jumlah[z.get("unit") or ""] = round(jumlah.get(z.get("unit") or "", 0.0) + float(z.get("length_remaining") or 0), 2)
        out.append({"warehouse_id": w, "gudang": nama.get(w, ""), "sumber": x["sumber"], "calon": len(x["calon"]) - len(x["rolls"]), "jumlah": [{"qty": q, "unit": u} for u, q in jumlah.items()],
                    "rolls": [{"id": z["id"], "roll_no": z.get("roll_no") or "", "product_name": barang.get(z["product_id"], ""), "panjang": round(float(z.get("length_remaining") or 0), 2),
                               "satuan": z.get("unit") or ""} for z in x["rolls"]]})
    return out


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


async def berangkat(perjalanan_id: str, actor: Dict[str, Any], *, setuju_kurang: bool = False) -> Dict[str, Any]:
    """Semua kiriman di truk ini berangkat bersama. Mengulang sesudah terhenti di tengah hanya meneruskan yang belum.
    Isinya kurang dari rencana → 409 `KURANG_MUAT` beserta daftarnya, sampai petugasnya setuju (`setuju_kurang`)."""
    from services import fleet_service, kendaraan_service
    from services import logistics_service as lg
    p = await ambil(perjalanan_id)
    if p["status"] in ("selesai", "batal"):
        raise rk.galat("STATE_CHANGED", f"Perjalanan ini sudah {STATUS[p['status']].lower()}.", 409)
    if p["mode"] == "own_fleet" and not (p["vehicle_plate"] and p["driver_name"]):
        raise rk.galat("ARMADA_KOSONG", "Isi kendaraan dan sopirnya dulu.")
    if p["mode"] == "expedition" and not p["tracking_no"]:
        raise rk.galat("RESI_KOSONG", "Isi nomor resi ekspedisinya dulu.")
    if p["muatan"] and not p["photos"]:
        raise rk.galat("FOTO_MUAT_KOSONG", "Ambil foto muat dulu sebelum berangkat.")
    armada = (p["vehicle_id"], p["driver_user_id"])
    async with kunci_pesanan({m["order_id"] for m in p["muatan"]}, "memberangkatkan truk"), kendaraan_service.pegang_armada(*armada):
        p = await ambil(perjalanan_id)
        if (p["vehicle_id"], p["driver_user_id"]) != armada:      # diganti selagi menunggu: yang dipegang bukan lagi armadanya
            raise rk.galat("STATE_CHANGED", f"Perjalanan {p['number']} baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
        kirim = await pengiriman(perjalanan_id)
        ada = {(o, d.get("rencana_id") or "") for d in kirim for o in lg.order_ids_of(d)}
        ulang = []
        for m in p["muatan"]:
            gagal = await kirim_ulang.siap_diambil(m, perjalanan_id)
            ulang += gagal
            ada |= {(m["order_id"], m["rencana_id"])} if gagal else set()
        tanpa_sj = [m for m in p["muatan"] if (m["order_id"], m["rencana_id"]) not in ada]
        if tanpa_sj or not (kirim or ulang or p.get("jemput")):
            sebut_ = ", ".join(dict.fromkeys(m["order_number"] for m in tanpa_sj)) or p["number"]
            raise rk.galat("SJ_BELUM_TERBIT", f"Surat jalan {sebut_} belum terbit. Terbitkan dulu, atau keluarkan kirimannya dari "
                                              "perjalanan ini.", 409)
        from services import roll_ditolak_pesanan   # PP-06 (PG-911) — sebelum perjalanannya tercatat berangkat
        await roll_ditolak_pesanan.periksa_berangkat([s for d in kirim if d["status"] in ("prepared", "loaded") for s in d.get("shipment_ids") or []])
        try:
            if p["vehicle_id"]:
                await kendaraan_service.boleh_dipakai(p["vehicle_id"], perjalanan_id)
            await lg.sopir_kosong(p["driver_user_id"], "", perjalanan_id)
        except ValueError as exc:
            raise rk.galat("ARMADA_SALAH", str(exc), 409)
        if p["status"] == "disusun":
            await _tidak_melebihi_jatah(p)
            tertinggal = {m["id"]: x for m in p["muatan"] if (x := await muat_truk.kurang(m, perjalanan_id))}
            if tertinggal and not setuju_kurang:
                daftar_ = [{"order_id": m["order_id"], "order_number": m["order_number"], "customer_name": m["customer_name"], **x}
                           for m in p["muatan"] for x in tertinggal.get(m["id"], [])]
                raise rk.galat("KURANG_MUAT", f"Ada barang yang belum dimuat: {muat_truk.sebut_kurang(daftar_)}. Bila tetap berangkat, sisanya kembali "
                                              "ke papan Rencana kirim.", 409, kurang=daftar_)
            res = await pintu_status.tulis(COLL, {"id": perjalanan_id, "status": "disusun", "versi": p["versi"]}, {      # kiriman yang baru ikut tidak tertimpa
                "$set": {"status": "berangkat", "berangkat_pada": now_iso(), "updated_at": now_iso(),
                         "muatan": [{**m, **({"kurang": tertinggal[m["id"]]} if m["id"] in tertinggal else {})} for m in p["muatan"]]},
                "$inc": {"versi": 1}, "$push": {"timeline": {"$each": [_acara("berangkat", actor, sebut(p)), *(
                    _acara("kurang_muat", actor, f"{m['order_number']}: {muat_truk.sebut_kurang(tertinggal[m['id']])} tidak ikut")
                    for m in p["muatan"] if m["id"] in tertinggal)]}}})
            if not res.modified_count:
                raise rk.galat("STATE_CHANGED", f"Perjalanan {p['number']} baru saja diubah orang lain. Muat ulang lalu coba lagi.", 409)
        for d in ulang:
            await kirim_ulang.ambil_alih(d, p, actor)
        kirim = await pengiriman(perjalanan_id) if ulang else kirim
        for d in kirim:
            foto = [f for f in p["photos"] if f.get("kind") == "load" and not any(x["id"] == f["id"] for x in d.get("photos") or [])]
            if foto and d["status"] in ("prepared", "loaded"):
                await db.logistics_deliveries.update_one({"id": d["id"]}, {"$push": {"photos": {"$each": foto}}})
            try:
                if d["status"] == "prepared":
                    await lg.transition(d["id"], {"to": "loaded"}, actor.get("name", ""))
                if d["status"] in ("prepared", "loaded"):
                    await lg.transition(d["id"], {"to": "in_transit"}, actor.get("name", ""))
            except ValueError as exc:
                raise rk.galat("BERANGKAT_TERTAHAN", f"{d['number']}: {exc}", 409)
        jalan = [d["id"] for d in await pengiriman(perjalanan_id) if d["status"] == "in_transit"]
        if jalan:      # surat jalan yang belum ikut mencatat keberangkatannya karena server terhenti
            await db.shipments.update_many({"logistics_id": {"$in": jalan}, "logistics_status": {"$in": BELUM_JALAN}}, {"$set": {"logistics_status": "in_transit"}})
        if p["vehicle_id"] and (jalan or not kirim):      # hanya menjemput retur: tidak ada pengiriman yang menandai kendaraannya
            await fleet_service.mark_on_trip(p["vehicle_id"], perjalanan_id)
    return label(await ambil(perjalanan_id))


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


async def ikut_berangkat(perjalanan_id: str, oleh: str) -> None:
    """PP-03 — truknya diberangkatkan dari kartu Pengiriman, bukan dari perjalanannya: begitu semua kirimannya jalan, perjalanannya ikut
    berangkat. Yang belum bersurat jalan atau belum jalan menahannya tetap `disusun`."""
    p = await ambil(perjalanan_id)
    if p["status"] != "disusun":
        return
    kirim = await pengiriman(perjalanan_id)
    ada = {(o, d.get("rencana_id") or "") for d in kirim for o in d.get("order_ids") or [d.get("order_id")]}
    if not kirim or any(d["status"] in BELUM_JALAN and not d.get("departed_at") for d in kirim) or any((m["order_id"], m["rencana_id"]) not in ada for m in p["muatan"]):
        return
    tertinggal = {m["id"]: x for m in p["muatan"] if (x := await muat_truk.kurang(m, perjalanan_id))}
    await pintu_status.tulis(COLL, {"id": perjalanan_id, "status": "disusun", "versi": p["versi"]}, {
        "$set": {"status": "berangkat", "berangkat_pada": now_iso(), "updated_at": now_iso(),
                 "muatan": [{**m, **({"kurang": tertinggal[m["id"]]} if m["id"] in tertinggal else {})} for m in p["muatan"]]},
        "$inc": {"versi": 1}, "$push": {"timeline": _acara("berangkat", {"name": oleh}, f"{sebut(p)}, dicatat dari kartu Pengiriman")}})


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
