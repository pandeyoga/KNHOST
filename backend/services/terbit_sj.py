"""ALUR-KIRIM (C1) — surat jalan mulai berlaku: satu-satunya saat barang pesanan keluar dari stok.

Nomornya sudah ada sejak pengirimannya dibuat (`perjalanan_kirim.muatan[].surat`), supaya bisa dicetak dan dibawa sopir. Selama itu belum ada
yang dicatat: tidak ada dokumen `shipments`, tidak ada stok keluar, tidak ada penjualan atau tagihan. Dokumennya baru ditulis di sini, saat:

  Berangkat                truk sendiri, atau diserahkan ke kurir ekspedisi (`perjalanan_service.berangkat`)
  Serahkan dengan kode     barang yang diambil pelanggan (`perjalanan_service.serahkan`)

Gudang yang mengirim langsung dan bergerbang (Soreang): suratnya diberlakukan lebih dulu di dalam gudang (`tahap` = `surat_jalan`), karena
gerbang hanya meluluskan barang yang surat jalannya sudah berlaku. Truknya berangkat sesudahnya, di pintu yang sama.

  rancang(...)     baca saja: daftar roll tiap kiriman di truk (`daftar_muat`) → isi surat jalannya
  berlakukan(...)  semua surat jalan satu truk sekaligus, boleh dari beberapa pesanan dan beberapa PT
  lanjutkan(...)   pelanjut proses yang mati di tengah (jenis niat `terbit_sj`)

Yang tertulis di surat jalan = roll di daftar muatnya, sama persis dengan yang dilihat penekan tombolnya.

SEMUA ATAU TIDAK. Seluruh isi truk diperiksa dulu, lalu semua roll semua pesanannya keluar bersama (`roll_service.angkat_roll`), baru surat
jalan pertama ditulis. Satu barang belum boleh jalan → tidak ada satu roll pun yang bergerak dan tidak ada yang dibukukan.

TAHAN MATI. Rancangan lengkap (roll, nomor, id surat jalan) ditulis sebagai satu niat untuk seluruh truk, lalu semua tugas gudangnya dikunci,
baru roll pertama bergerak. Siapa pun yang kemudian mengunci salah satu pesanannya (`pesanan_tuntas`, yang ikut mengunci pesanan lain di truk
itu) menuntaskan dulu yang terhenti lewat `bereskan`: yang rollnya sudah keluar diteruskan sampai truknya berangkat, yang belum menggerakkan
satu roll pun dibatalkan. Isi rollnya berubah selagi terhenti (opname, ditahan) sehingga tidak bisa diteruskan: yang sudah keluar dikembalikan
(`_urungkan`), jadi tidak ada yang buntu.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id
from db import db
from services import daftar_muat as dm
from services import rencana_kirim as rk
from services.pesanan_tuntas import kunci_pesanan

JENIS = "terbit_sj"
EPS = 0.01
BERJALAN = ("pending", "failed")
BERANGKAT, SURAT, SERAHKAN = "berangkat", "surat_jalan", "serahkan"      # tahap yang ditekan


# ── isi satu kiriman untuk surat jalannya ───────────────────────────────────────────────────────────────────────────
async def kiriman_tugas(task: Dict[str, Any]) -> Dict[str, Any]:
    """Potret kiriman untuk surat jalan tugas ini: alamat, cara, dan id kiriman."""
    from services.alamat_cetak import potret_alamat, potret_kiriman
    order = await db.sales_orders.find_one({"id": task.get("order_id") or "__none__"}, {"_id": 0})
    r = rk.satu(order, task.get("rencana_id") or "") if order else None
    if not r:
        return {"ship_to": await potret_kiriman(task.get("order_id") or ""), "rencana_id": task.get("rencana_id") or "",
                "fulfillment_method": (order or {}).get("fulfillment_method") or "kirim"}
    pelanggan = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0, "addresses": 1, "pic_name": 1, "phone": 1,
                                                                               "contacts": 1})
    return {"ship_to": potret_alamat(r["alamat"], pelanggan), "rencana_id": r["id"], "fulfillment_method": r["cara"],
            "rencana_tanggal": r["tanggal"]}


async def digantikan_oleh(task_id: str, rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Surat jalan batal terakhir yang rollnya dibawa surat jalan baru ini; {} bila rollnya memang roll lain."""
    lama = await db.shipments.find_one({"task_id": task_id, "status": "cancelled", "rolls.roll_id": {"$in": [x["roll_id"] for x in rolls or []]}},
                                       {"_id": 0, "id": 1, "shipment_no": 1}, sort=[("batal.pada", -1)])
    return {"menggantikan": lama} if lama else {}


# ── isi tiap truk ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _tugas(order: Dict[str, Any], warehouse_id: str) -> Dict[str, Dict[str, Any]]:
    from services.shipment_service import NON_DISPATCHABLE
    rows = await db.wms_tasks.find({"order_id": order["id"], "warehouse_id": warehouse_id, "flow_type": "outbound",
                                    "status": {"$nin": list(NON_DISPATCHABLE)}}, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(None)
    return {t["id"]: t for t in rows}


def _baris(rolls: List[Dict[str, Any]], tugas: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Roll satu truk → satu baris surat jalan per tugas ambil."""
    per: Dict[str, List[Dict[str, Any]]] = {}
    for x in rolls:
        per.setdefault(x["task_id"], []).append(x)
    out = []
    for tid, isi in per.items():
        t = tugas.get(tid)
        if not t:
            raise rk.galat("TUGAS_BERUBAH", f"Tugas ambil roll {isi[0].get('roll_no') or isi[0]['id']} baru saja berubah. Muat ulang lalu coba lagi.", 409)
        out.append({"task_id": tid, "product_id": t["product_id"], "product_name": t.get("product_name", ""), "roll_ids": [x["id"] for x in isi],
                    "rolls": [_roll(x) for x in isi], "satuan": t.get("unit") or "", "qty": round(sum(float(x.get("length_remaining") or 0) for x in isi), 2)})
    urut = list(tugas)
    return sorted(out, key=lambda b: urut.index(b["task_id"]))


def _roll(x: Dict[str, Any]) -> Dict[str, Any]:
    return {"roll_id": x["id"], "roll_no": x.get("roll_no") or "", "lot": x.get("lot") or "", "panjang": round(float(x.get("length_remaining") or 0), 2),
            "satuan": x.get("unit") or ""}


async def rancang(p: Dict[str, Any], m: Dict[str, Any]) -> Dict[str, Any]:
    """Isi surat jalan satu kiriman di truk ini → satu `kelompok` niat. Rollnya = daftar muatnya; ada yang tidak lagi bisa dibawa → 409 yang
    menyebut rollnya, tidak dilewati diam-diam."""
    order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}) or {}
    r = rk.satu(order, m["rencana_id"]) if order else None
    if not r:
        raise rk.galat("KIRIMAN_HILANG", f"Kiriman {m.get('order_number', '')} sudah berubah. Keluarkan dari pengiriman ini, lalu pilih lagi.", 409)
    wid = p["warehouse_id"]
    isi_ = await dm.isi(order, r, wid, p["id"])
    daftar = [x["roll_id"] for x in ((isi_["ini"] or {}).get("roll") or {}).get(wid) or []]
    if not daftar:
        raise rk.galat("ISI_KOSONG", f"{m.get('order_number', '')}: belum ada roll yang dimuat. Pilih rollnya, atau keluarkan dari pengiriman ini.", 409)
    if len(isi_["rolls"]) != len(daftar):
        ada = {x["id"] for x in isi_["rolls"]}
        no = [x.get("roll_no") or x["id"] async for x in db.inventory_rolls.find({"id": {"$in": [i for i in daftar if i not in ada]}}, {"_id": 0, "id": 1, "roll_no": 1})]
        raise rk.galat("ROLL_BERUBAH", f"{m.get('order_number', '')}: roll {', '.join(no[:5])} tidak lagi siap dimuat. Ubah isi pengirimannya, lalu coba lagi.", 409)
    dm.periksa_jatah(isi_, isi_["rolls"])
    s = m["surat"]
    return {"id": s["batch_id"], "delivery_id": s["delivery_id"], "nomor": s["nomor"], "order_id": order["id"], "order_number": order.get("number", ""), "entity_id": order.get("entity_id") or "", "warehouse_id": wid,
            "rencana_id": r["id"], "perjalanan_id": p["id"], "daftar_truk": True, "baris": [
                {"task_id": b["task_id"], "product_id": b["product_id"], "roll_ids": b["roll_ids"], "qty": b["qty"], "shipment_id": new_id("shp")} for b in _baris(isi_["rolls"], await _tugas(order, wid))]}


async def tolak_per_tugas(task: Dict[str, Any]) -> None:
    """Kirim per barang sudah ditutup (A08): surat jalan satu truk, atau satu pengambilan sendiri, memuat seluruh isinya sekaligus. Dipakai
    "maju satu tahap" di layar tugas gudang, yang hanya memindahkan tahap kerja dan tidak menerbitkan surat jalan."""
    if task.get("order_id"):
        raise rk.galat("LEWAT_TRUK", "Barang pesanan berangkat bersama pengirimannya. Buka Pengiriman, bagian Siap dimuat.", 409)


# ── memberlakukan ───────────────────────────────────────────────────────────────────────────────────────────────────
async def berlakukan(p: Dict[str, Any], kelompok: List[Dict[str, Any]], actor: Dict[str, Any], *, tahap: str, serah: Optional[Dict[str, Any]] = None, kurang: Optional[Dict[str, Any]] = None) -> None:
    """Surat jalan `kelompok` berlaku, lalu truknya melangkah ke `tahap`. Dipanggil `perjalanan_service` sambil memegang kunci semua pesanannya, dan
    sesudah semua syaratnya lolos. `kelompok` kosong = surat jalannya sudah berlaku semua; yang tersisa hanya keberangkatannya."""
    from services import niat as _niat
    await _semua_boleh(kelompok)
    n = await _niat.mulai(JENIS, p["id"], entity_id=(kelompok[0]["entity_id"] if kelompok else next(iter(p.get("entity_ids") or []), "")), number=p["number"], actor=actor, isi={
        "perjalanan_id": p["id"], "tahap": tahap, "order_ids": sorted({m["order_id"] for m in p["muatan"]}), "kelompok": kelompok, "serah": serah or {}, "kurang": kurang or {}})
    try:
        await _jalankan(n, actor)
    except Exception as exc:
        if not await _urungkan(n, exc):
            await _tandai_gagal(n, exc)
            await _niat.gagal(n, exc)
        raise


def _kelompok(n: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kelompok niat ini, masing-masing menyebut pesanan dan gudangnya. Niat dari versi sebelumnya menyebutnya sekali di atas."""
    isi = n["isi"]
    return [{**k, "order_id": k.get("order_id") or isi.get("order_id"), "warehouse_id": k.get("warehouse_id") or isi.get("warehouse_id"), "entity_id": k.get("entity_id") or n.get("entity_id") or "",
             "nomor": k.get("nomor") or (n.get("langkah") or {}).get(f"nomor_{i}") or ""} for i, k in enumerate(isi["kelompok"])]


def _menyangkut(order_ids: Iterable[str]) -> Dict[str, Any]:
    ids = list(order_ids)
    return {"jenis": JENIS, "gl_status": {"$in": list(BERJALAN)}, "$or": [{"isi.order_ids": {"$in": ids}}, {"isi.order_id": {"$in": ids}}]}


async def satu_truk(order_ids: Iterable[str]) -> List[str]:
    """Pesanan lain di truk yang penerbitannya terhenti bersama pesanan-pesanan ini. Yang mengunci salah satunya mengunci semuanya sekaligus, jadi
    truknya bisa dituntaskan utuh dan dua orang tidak saling menunggu."""
    from services import niat as _niat
    ids = [i for i in order_ids if i]
    out = set(ids)
    if ids:
        async for n in db[_niat.COLL].find(_menyangkut(ids), {"_id": 0, "isi.order_ids": 1}):
            out |= set(n["isi"].get("order_ids") or [])
    return sorted(out)


async def bereskan(order_id: str, actor: Optional[Dict[str, Any]] = None) -> List[Tuple[Dict[str, Any], bool]]:
    """Tuntaskan penerbitan truk pesanan ini yang prosesnya mati → `[(isi niatnya, jadi atau tidak)]`. Tidak jadi: belum ada roll yang bergerak,
    atau isi rollnya berubah selagi terhenti sehingga yang sudah keluar dikembalikan (`isi.kembali`). Dipanggil sambil memegang kunci semua
    pesanan truknya: pemilik niatnya pasti sudah mati, umurnya tidak dilihat. Tidak pernah buntu selama surat jalannya belum tertulis."""
    from services import niat as _niat
    from services.kunci_pesanan import dipegang
    out: List[Tuple[Dict[str, Any], bool]] = []
    for n in await db[_niat.COLL].find(_menyangkut([order_id]), {"_id": 0}).sort("created_at", 1).to_list(None):
        if any(not dipegang(i) for i in n["isi"].get("order_ids") or [n["isi"].get("order_id")]):      # truknya baru saja mulai diberangkatkan orang lain
            raise rk.galat("SAGA_IN_PROGRESS", "Truk yang membawa pesanan ini sedang diberangkatkan. Tunggu sebentar lalu coba lagi.", 409)
        jadi = False
        if n["isi"]["kelompok"] and await _utuh(_kelompok(n)):
            await _tutup_bila_utuh(await _niat.ambil(n["id"], mati=True))
        else:
            try:
                await _niat.lanjutkan(n["id"], actor, mati=True)
                jadi = True
            except HTTPException:
                kini = await db[_niat.COLL].find_one({"id": n["id"]}, {"_id": 0}) or {}
                if kini.get("gl_status") in BERJALAN:
                    raise
                n = kini
        out.append((n["isi"], jadi))
    return out


def dikembalikan(isi: Dict[str, Any]) -> HTTPException:
    x = isi["kembali"]
    return rk.galat("ROLL_DIKEMBALIKAN", f"Truknya tidak jadi diberangkatkan dan {x['roll']} roll sudah tercatat kembali di gudang. {x['sebab'].rstrip('.')}. "
                                         "Periksa isi pengirimannya, lalu coba lagi.", 409)


def _sj(kelompok: List[Dict[str, Any]]) -> List[str]:
    return [b["shipment_id"] for k in kelompok for b in k["baris"]]


async def _utuh(kelompok: List[Dict[str, Any]]) -> bool:
    """Belum ada roll yang bergerak dan belum ada surat jalannya. Kunci tugas gudang saja belum mengubah apa pun."""
    return not (await db.shipments.find_one({"batch_id": {"$in": [k["id"] for k in kelompok]}}, {"_id": 1})
                or await db.inventory_rolls.find_one({"ship_ref": {"$in": _sj(kelompok)}}, {"_id": 1}))


async def _tugas_terkunci(kelompok: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return await db.wms_tasks.find({"saga_lock.niat.shipment_id": {"$in": _sj(kelompok)}}, {"_id": 0, "id": 1, "saga_lock": 1}).to_list(None)


async def _tutup_bila_utuh(n: Dict[str, Any]) -> bool:
    """Masih utuh: kunci tugasnya dilepas dan niatnya ditutup, jadi boleh diulang dari awal dengan isi yang lain."""
    from services import atomic_claim as saga
    from services import niat as _niat
    kelompok = _kelompok(n)
    if not kelompok or not await _utuh(kelompok):
        return False
    for t in await _tugas_terkunci(kelompok):
        await saga.release("wms_tasks", t["id"], t[saga.LOCK]["token"])
    await _niat.tutup(n, batal=True)
    return True


async def _urungkan(n: Dict[str, Any], exc: Exception) -> bool:
    """Ditolak aturan sebelum satu surat jalan pun tertulis (mis. opname memotong rollnya selagi terhenti): roll yang sudah keluar dikembalikan
    ke gudang, jadi "Lanjutkan" dan pembatal tidak pernah buntu. False = sudah ada surat jalannya, atau galatnya bukan penolakan (basis data
    putus): diteruskan lagi nanti. Sejak `isi.kembali` tertulis, siapa pun yang meneruskannya hanya mengembalikan."""
    from services import niat as _niat
    from services.roll_service import turunkan_roll
    if await _tutup_bila_utuh(n):
        return True
    kelompok = _kelompok(n)
    if not kelompok and isinstance(exc, HTTPException) and await db.perjalanan_kirim.find_one({"id": n["isi"].get("perjalanan_id"), "status": "disusun"}, {"_id": 1}):
        await _niat.tutup(n, batal=True)      # suratnya sudah berlaku sejak tadi, dan truknya belum tercatat berangkat: boleh diubah lalu ditekan lagi
        return True
    if not kelompok or not isinstance(exc, HTTPException) or await db.shipments.find_one({"batch_id": {"$in": [k["id"] for k in kelompok]}}, {"_id": 1}):
        return False
    if not n["isi"].get("kembali"):
        n["isi"]["kembali"] = {"sebab": _niat._pesan(exc), "roll": await db.inventory_rolls.count_documents({"ship_ref": {"$in": _sj(kelompok)}})}
        await db[_niat.COLL].update_one({"id": n["id"]}, {"$set": {"isi.kembali": n["isi"]["kembali"]}})
    for oid in dict.fromkeys(k["order_id"] for k in kelompok):
        await turunkan_roll(oid, _sj([k for k in kelompok if k["order_id"] == oid]), f"Truknya tidak jadi berangkat: {n['isi']['kembali']['sebab']}")
    return await _tutup_bila_utuh(n)


async def _tandai_gagal(n: Dict[str, Any], exc: Exception) -> None:
    """Rollnya sudah keluar tetapi surat jalannya belum lengkap: tugas yang masih terkunci menyebut sebabnya di Kunci Saga."""
    from services import atomic_claim as saga
    from services.niat import _pesan
    for t in await _tugas_terkunci(_kelompok(n)):
        if not t[saga.LOCK].get("failed_at"):
            await saga.mark_failed("wms_tasks", t["id"], f"surat jalan satu truk terhenti: {_pesan(exc)}", t[saga.LOCK]["token"])


async def terhenti(order_id: str, warehouse_id: str, rencana_id: str = "") -> Optional[Dict[str, Any]]:
    """Surat jalan yang rollnya sudah keluar tetapi belum selesai ditulis, untuk layar muat: tombolnya melanjutkan, bukan mati."""
    from services import niat as _niat
    async for n in db[_niat.COLL].find(_menyangkut([order_id]), {"_id": 0}):
        for k in _kelompok(n):
            if k["order_id"] == order_id and k["warehouse_id"] == warehouse_id and (not rencana_id or k["rencana_id"] == rencana_id) and not await _utuh([k]):
                return {"perjalanan_id": k["perjalanan_id"], "roll_ids": [i for b in k["baris"] for i in b.get("roll_ids") or []]}
    return None


async def truk_terhenti(perjalanan_ids: Iterable[str]) -> Dict[str, str]:
    """{perjalanan: tahap} yang keberangkatannya belum tuntas, untuk layar pengiriman."""
    from services import niat as _niat
    return {n["isi"].get("perjalanan_id") or n["isi"]["kelompok"][0].get("perjalanan_id"): n["isi"].get("tahap") or BERANGKAT async for n in db[_niat.COLL].find(
        {"jenis": JENIS, "gl_status": {"$in": list(BERJALAN)}, "$or": [{"isi.perjalanan_id": {"$in": list(perjalanan_ids)}}, {"isi.kelompok.perjalanan_id": {"$in": list(perjalanan_ids)}}]}, {"_id": 0, "isi": 1})}


async def pesanan_terhenti(perjalanan_id: str) -> List[str]:
    """Pesanan yang penerbitannya untuk truk ini belum tuntas. Yang mengubah truknya mengunci pesanan-pesanan ini juga, jadi yang terhenti
    dituntaskan lebih dulu, bukan menahannya."""
    from services import niat as _niat
    out = set()
    async for n in db[_niat.COLL].find({"jenis": JENIS, "gl_status": {"$in": list(BERJALAN)}, "$or": [{"isi.perjalanan_id": perjalanan_id or "__none__"}, {"isi.kelompok.perjalanan_id": perjalanan_id or "__none__"}]}, {"_id": 0}):
        out |= {k["order_id"] for k in _kelompok(n)} | set(n["isi"].get("order_ids") or [])
    return sorted(x for x in out if x)


async def pastikan_tuntas(perjalanan_id: str) -> None:
    """Isi truk tidak diubah selagi keberangkatannya terhenti di tengah: rollnya mungkin sudah keluar."""
    if await truk_terhenti([perjalanan_id]):
        raise rk.galat("MASIH_DIPROSES", "Truk ini sedang diberangkatkan. Tunggu sebentar, lalu tekan Lanjutkan bila belum selesai.", 409)


async def _semua_boleh(kelompok: List[Dict[str, Any]]) -> None:
    """Syarat yang dinilai per tugas dan per PT, untuk seluruh isi truk sekaligus dan sebelum apa pun ditulis (PG-981)."""
    from services import atomic_claim as saga
    from services import registration_freeze as _rfz
    from services.book_date import periksa_periode_dokumen_409
    for pt in dict.fromkeys(k["entity_id"] for k in kelompok):
        await periksa_periode_dokumen_409(pt, None, jenis="surat jalan")
    mati = await db.sales_orders.find_one({"id": {"$in": [k["order_id"] for k in kelompok]}, "$or": [{"status": "cancelled"}, {"saga_lock.action": "order_cancel"}]}, {"_id": 0, "number": 1})
    if mati:
        raise HTTPException(status_code=409, detail=f"Pesanan {mati.get('number', '')} sedang atau sudah dibatalkan. Barangnya jangan dikirim.")
    for b in (x for k in kelompok for x in k["baris"]):
        t = await db.wms_tasks.find_one({"id": b["task_id"]}, {"_id": 0})
        if t.get(saga.LOCK):
            raise rk.galat("TUGAS_DIPAKAI", f"Tugas gudang {t.get('product_name', '')} sedang diproses. Coba lagi sebentar lagi.", 409)
        siap = round(min(float(t.get("quantity") or 0), float(t.get("picked_qty") or 0)) - float(t.get("shipped_qty") or 0), 2)
        if b["qty"] > siap + EPS:
            panjang = await _memanjang(t, b["roll_ids"])
            if panjang:
                raise rk.galat("ROLL_MEMANJANG", f"{t.get('product_name', 'Barang')}: {panjang}. Lepas centangnya, atau batalkan pindaiannya di daftar ambil lalu ambil "
                                                 "roll lain. Bila roll itu tetap dikirim, minta sales menambah jumlah pesanannya dulu.", 409)
            raise rk.galat("LEBIH_DARI_DIAMBIL", f"{t.get('product_name', 'Barang')}: yang tercatat diambil {siap:g} {t.get('unit') or ''}, roll yang dipilih {b['qty']:g}. "
                                                 "Pilih roll yang memang diambil.", 409)
        await _rfz.assert_task_movable(t, "pengiriman outbound")


async def _memanjang(t: Dict[str, Any], roll_ids: List[str]) -> str:
    """Roll yang sesudah diambil diukur ulang lebih panjang (opname): disebut, karena jumlahnya kini melebihi pesanannya."""
    from core_utils import qty_num_id
    ambil = {e.get("roll_id"): float(e.get("actual_qty") or 0) for e in t.get("scan_log") or [] if e.get("scan_type") == "pick"}
    rows = await db.inventory_rolls.find({"id": {"$in": [i for i in roll_ids if i in ambil]}}, {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1, "unit": 1}).to_list(None)
    return ", ".join(f"roll {r.get('roll_no') or r['id']} kini {qty_num_id(r['length_remaining'])} {r.get('unit') or ''}, saat diambil {qty_num_id(ambil[r['id']])}"
                     for r in rows if float(r["length_remaining"]) > ambil[r["id"]] + EPS)[:300]


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    ids = n["isi"].get("order_ids") or [n["isi"]["order_id"]]
    async with kunci_pesanan(ids, "meneruskan keberangkatan truk", terbit=False):
        try:
            if n["isi"].get("kembali"):      # mati selagi mengembalikan rollnya
                raise dikembalikan(n["isi"])
            await _jalankan(n, actor)
        except Exception as exc:
            if not await _urungkan(n, exc):
                await _tandai_gagal(n, exc)
            raise


def _muat(k: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    return {"shipment_id": b["shipment_id"], "roll_ids": b["roll_ids"], "perjalanan_id": k["perjalanan_id"], "daftar_truk": bool(k.get("daftar_truk") and k["perjalanan_id"])}


async def _siapkan(n: Dict[str, Any], actor: Dict[str, Any], klaim: Dict[str, Dict[str, Any]]) -> None:
    """Sebelum roll pertama bergerak: semua tugas gudang di truk ini dikunci beserta niatnya. Sejak itu pembatal mana pun melihat barangnya
    sedang dikirim. `klaim` diisi tugas yang dikunci proses ini."""
    from services import niat as _niat
    from services.shipment_service import _next_shipment_no, klaim_kirim
    milik = {t["id"] for t in await _tugas_terkunci(_kelompok(n))}      # dikunci percobaan sebelumnya
    for i, k in enumerate(_kelompok(n)):
        if not k["nomor"]:      # niat dari versi sebelumnya
            await _niat.catat(n, **{f"nomor_{i}": await _next_shipment_no(k["entity_id"])})
            k["nomor"] = n["langkah"][f"nomor_{i}"]
        for b in k["baris"]:      # satu tugas di dua kiriman: kunci pertamanya sudah menahan pembatal, yang kedua menguncinya lagi pada gilirannya
            if not (b.get("roll_ids") and b.get("qty")) or b["task_id"] in milik or await db.shipments.find_one({"id": b["shipment_id"]}, {"_id": 1}):
                continue
            task = await db.wms_tasks.find_one({"id": b["task_id"]}, {"_id": 0})
            if await _masih_perlu(task, b):
                milik.add(b["task_id"])
                klaim[b["shipment_id"]] = await klaim_kirim(task, b["qty"], actor.get("name", ""), k["nomor"], k["id"], _muat(k, b))


async def _masih_perlu(task: Optional[Dict[str, Any]], b: Dict[str, Any]) -> bool:
    """Baris ini masih harus terbit. Tidak lagi bila rollnya keluar lewat surat jalan lain, atau isinya diganti roll lain (G3-C), selagi
    proses ini terhenti. Roll yang sudah keluar untuk baris ini: surat jalannya WAJIB ada."""
    from services.shipment_service import picked_roll_ids
    if await db.inventory_rolls.find_one({"ship_ref": b["shipment_id"]}, {"_id": 1}):
        return True
    if b["roll_ids"] and not set(b["roll_ids"]) & {*picked_roll_ids(task or {}), (task or {}).get("roll_id")}:
        return False
    return bool(task) and round(float(task.get("picked_qty") or 0) - float(task.get("shipped_qty") or 0), 2) > EPS


async def _satu_baris(k: Dict[str, Any], b: Dict[str, Any], nomor: str, actor: Dict[str, Any], klaim: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    from services import atomic_claim as saga
    from services.shipment_service import dispatch_task, jalankan_klaim, sesudah_kirim
    ada = await db.shipments.find_one({"id": b["shipment_id"]}, {"_id": 0})
    task = await db.wms_tasks.find_one({"id": b["task_id"]}, {"_id": 0})
    if (((task or {}).get(saga.LOCK) or {}).get("niat") or {}).get("shipment_id") == b["shipment_id"]:
        # dikunci proses ini, atau oleh proses yang mati: kunci pesanannya di tangan, jadi kunci tugasnya diambil alih tanpa menunggu
        milik = klaim.get(b["shipment_id"]) or await saga.ambil_alih("wms_tasks", b["task_id"], "dispatch", paksa=True)
        if not milik:
            raise rk.galat("TUGAS_DIPAKAI", f"Tugas gudang {task.get('product_name', '')} sedang diproses. Coba lagi sebentar lagi.", 409)
        return (await jalankan_klaim(milik))[1]
    if ada:
        if "pending" in (ada.get("gl_status"), ada.get("billing_status")):      # server mati sesudah surat jalannya tertulis: jurnal dan tagihannya dituntaskan sekarang
            await sesudah_kirim(ada, actor.get("name", ""))
        return await db.shipments.find_one({"id": b["shipment_id"]}, {"_id": 0})
    if not await _masih_perlu(task, b):
        return None
    _t, shp = await dispatch_task(task, b["qty"], actor.get("name", ""), shipment_no=nomor, batch_id=k["id"], muat=_muat(k, b))
    return shp


async def _angkat(n: Dict[str, Any], actor: Dict[str, Any], klaim: Dict[str, Dict[str, Any]]) -> None:
    """Semua roll semua pesanan keluar bersama sebelum surat jalan pertama ditulis. Meneruskan proses yang mati: yang sudah keluar dilewati, dan
    baris yang surat jalannya sudah ada tidak disentuh lagi. Baris dari versi lama yang tidak menyebut rollnya diurus `ship_order_rolls`."""
    from services.roll_service import angkat_roll
    baris = [(k, b) for k in _kelompok(n) for b in k["baris"] if b.get("roll_ids") and b.get("qty") and b.get("product_id")]
    ada = {s["id"] async for s in db.shipments.find({"id": {"$in": [b["shipment_id"] for _k, b in baris]}}, {"_id": 0, "id": 1})}
    per: Dict[str, List[Dict[str, Any]]] = {}
    for k, b in baris:
        if b["shipment_id"] not in ada:
            per.setdefault(k["order_id"], []).append({**b, "warehouse_id": k["warehouse_id"]})
    if per:
        await angkat_roll(per, sebelum=lambda: _siapkan(n, actor, klaim))


async def _jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import niat as _niat
    from services import perjalanan_service
    from services.shipment_service import _next_shipment_no, catat_terbit
    klaim: Dict[str, Dict[str, Any]] = {}
    semua: List[Dict[str, Any]] = []
    await _angkat(n, actor, klaim)
    for i, k in enumerate(_kelompok(n)):
        if not k["nomor"]:
            await _niat.catat(n, **{f"nomor_{i}": await _next_shipment_no(k["entity_id"])})
            k["nomor"] = n["langkah"][f"nomor_{i}"]
        baris = [x for x in [await _satu_baris(k, b, k["nomor"], actor, klaim) for b in k["baris"]] if x]
        if not baris:
            continue
        await _tautkan_pengganti(baris)
        if k["perjalanan_id"]:
            await pengiriman(k, baris, actor)
        await catat_terbit(baris)
        semua += baris
    await perjalanan_service.isi_gudang_sj(semua)
    if n["isi"].get("tahap") in (BERANGKAT, SERAHKAN):
        await perjalanan_service.selesaikan_tahap(n["isi"], actor)
    await _niat.tutup(n)


async def _tautkan_pengganti(baris: List[Dict[str, Any]]) -> None:
    """Surat jalan batal menyebut penggantinya, dan sebaliknya."""
    for s in baris:
        lama = s.get("menggantikan")
        if lama:
            await db.shipments.update_one({"id": lama["id"], "status": "cancelled"}, {"$addToSet": {
                "batal.pengganti": {"id": s["id"], "shipment_no": s["shipment_no"]}}})


async def pengiriman(k: Dict[str, Any], baris: List[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pengiriman logistik satu tujuan di perjalanan ini: yang dibuka sopir atau kurir, dan tempat bukti terimanya. Id-nya tetap, jadi mengulang
    tidak membuat yang kedua."""
    from services import logistics_service as lg
    from services import perjalanan_service
    ada = await db.logistics_deliveries.find_one({"id": k["delivery_id"]}, {"_id": 0})
    if ada:
        return ada
    if any(s.get("logistics_id") and s["logistics_id"] != k["delivery_id"] for s in baris):
        return None
    p = await perjalanan_service.ambil(k["perjalanan_id"])
    # pengaitan surat jalan yang tertinggal dari percobaan sebelumnya dilepas dulu, supaya klaimnya bisa diulang
    await db.shipments.update_many({"logistics_id": k["delivery_id"]}, {"$set": {"logistics_id": None}})
    try:
        return await lg.create_delivery({
            **{f: p.get(f) or "" for f in ("vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "courier_name",
                                           "service_level", "tracking_no", "ekspedisi_id")},
            "mode": "self_pickup" if p["mode"] == "diambil" else p["mode"], "pickup_code": p.get("kode_ambil") or "",
            "id": k["delivery_id"], "perjalanan_id": p["id"], "rencana_id": k["rencana_id"], "eta": p.get("tanggal") or "",
            "shipment_ids": [s["id"] for s in baris]}, actor, baris[0].get("entity_id") or "", armada_bersama=True)
    except ValueError as exc:
        raise rk.galat("PENGIRIMAN_GAGAL", str(exc), 409)
