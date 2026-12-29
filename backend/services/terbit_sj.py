"""G4-A — menerbitkan surat jalan: satu nomor per KIRIMAN per TRUK (surat jalan selalu milik satu PT, PT pesanannya).

  rancang(...)     baca saja: roll yang sudah diambil, per truk, menurut daftar roll truknya (`daftar_muat`)
  terbitkan(...)   terbitkan SATU truk; pengiriman logistiknya lahir bersama surat jalannya
  lanjutkan(...)   pelanjut proses yang mati di tengah (jenis niat `terbit_sj`)

PP-03 — yang tertulis di surat jalan = roll di daftar truk itu, sama persis dengan yang dilihat penekan tombolnya. Sistem tidak pernah
membagi roll ke beberapa truk sendiri. Layar wajib menyebut truknya (kiriman yang diantar) dan daftar rollnya; roll yang diambil rekan
sesudahnya, atau milik truk lain, tidak ikut. Yang tertinggal di gudang disebut di jawabannya. Barang yang diambil sendiri atau dijemput
kurir pelanggan tidak punya truk kita: rollnya dipilih saat diserahkan, boleh sebagian.

SATU TOMBOL (`susun`). Kiriman yang diantar dan belum punya truk: tombol Kirim menyebut truk dan sopirnya, lalu perjalanannya disusun,
daftar rollnya dicatat, dan surat jalannya terbit di niat yang sama. Perjalanan yang sudah disusun logistik selalu dipakai, tidak diganti.
Truk dan sopir yang sama hari itu dan belum berangkat → kirimannya ikut perjalanan itu, juga susulan pesanan yang sama (surat jalannya
sendiri). Ekspedisi tidak meminta truk; `diambil` = kurirnya diganti jadi dijemput pelanggan, tanpa perjalanan. Surat jalannya tidak jadi
terbit → perjalanan yang disusunnya ikut batal, atau kirimannya keluar lagi dari truk yang diikutinya.

SEMUA ATAU TIDAK. Seluruh isi truk diperiksa dulu, lalu semua rollnya keluar bersama (`roll_service.angkat_roll`), baru surat jalannya
ditulis. Satu barang belum boleh jalan → tidak ada satu roll pun yang bergerak dan tidak ada yang dibukukan.

TAHAN MATI. Rancangan lengkap (roll, id surat jalan) ditulis sebagai niat, lalu nomor surat jalannya dicatat dan semua tugas gudangnya
dikunci, baru roll pertama bergerak. Siapa pun yang kemudian mengunci pesanannya (membatalkan pesanan, pindaian, sisa, atau truknya;
`pesanan_tuntas`) menuntaskan dulu yang terhenti lewat `bereskan`: yang rollnya sudah keluar diteruskan sampai surat jalannya terbit, yang
belum menggerakkan satu roll pun dibatalkan. Isi rollnya berubah selagi terhenti (opname, ditahan) sehingga tidak bisa diteruskan: yang
sudah keluar dikembalikan (`_urungkan`), jadi tidak ada yang buntu. Dua klik: yang kedua menunggu kunci pesanan, lalu diberi tahu bahwa surat jalan truk itu
sudah terbit.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id
from db import db
from services import daftar_muat as dm
from services import rencana_kirim as rk
from services.pesanan_tuntas import kunci_pesanan

JENIS = "terbit_sj"
DIAMBIL = "diambil"      # pilihan di tombol Kirim: barangnya diserahkan ke pelanggan atau kurirnya di gudang
EPS = 0.01
BERJALAN = ("pending", "failed")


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


async def rancang(order_id: str, warehouse_id: str, *, rencana_id: str = "", perjalanan_id: str = "", roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """→ `{kelompok: [{rencana_id, perjalanan_id, armada, sumber, baris: [{task_id, roll_ids, qty, …}]}], sisa, belum, entity_id, order_number}`.

    `roll_ids` = roll yang dilihat penekan tombol, untuk satu truk; tanpa itu isi daftar truknya sekarang. `belum` = truk yang rollnya
    belum dipilih; `sisa` = roll yang sudah diambil tetapi tidak ikut kelompok mana pun dan tidak di daftar truk lain."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    from services.loading_check_service import roll_siap
    semua = rk.baca(order)
    tugas = await _tugas(order, warehouse_id)
    kelompok: List[Dict[str, Any]] = []
    sisa: List[Dict[str, Any]] = []
    belum: List[Dict[str, Any]] = []
    for r in semua:
        if rencana_id and len(semua) > 1 and r["id"] != rencana_id:
            continue
        siap = await roll_siap(order_id, warehouse_id, r["id"], so=order)
        if not siap:
            continue
        truk = await dm.truk(order, r["id"], warehouse_id)
        if perjalanan_id and not any(t["perjalanan_id"] == perjalanan_id for t in truk):
            continue
        ikut = set()
        for t in [x for x in truk if (not x["terbit"] if not perjalanan_id else x["perjalanan_id"] == perjalanan_id)] or [None]:
            isi = await dm.isi(order, r, warehouse_id, t["perjalanan_id"] if t else "", siap=siap)
            rolls = await dm.periksa(isi, roll_ids) if roll_ids is not None else isi["rolls"]
            if roll_ids is None and isi["sumber"] == dm.BELUM:
                belum.append({"rencana_id": r["id"], **(dm.ringkas_truk([t])[0] if t else {})})
                continue
            ikut |= {x["id"] for x in rolls}
            if rolls:
                kelompok.append({"rencana_id": r["id"], "perjalanan_id": t["perjalanan_id"] if t else "", "armada": t["armada"] if t else "", "sumber": isi["sumber"],
                                 "baris": _baris(rolls, tugas)})
        di_truk = {x["roll_id"] for t in truk for z in t["roll"].values() for x in z} - ikut
        sisa += [{**_roll(x), "task_id": x["task_id"], "product_name": (tugas.get(x["task_id"]) or {}).get("product_name", "")} for x in siap
                 if x["id"] not in ikut and x["id"] not in di_truk]
    if not kelompok and not sisa and not belum:
        raise HTTPException(status_code=400, detail="Tidak ada tugas pesanan ini di gudang ini yang siap dikirim.")
    return {"kelompok": kelompok, "sisa": sisa, "belum": belum, "entity_id": order.get("entity_id") or "", "order_number": order.get("number", "")}


async def tolak_per_tugas(task: Dict[str, Any]) -> None:
    """Kirim per barang sudah ditutup (A08): surat jalan satu truk, atau satu pengambilan sendiri, memuat seluruh isinya sekaligus. Dipakai
    "maju satu tahap" di layar tugas gudang, yang hanya memindahkan tahap kerja dan tidak menerbitkan surat jalan."""
    if task.get("order_id"):
        raise rk.galat("LEWAT_TRUK", "Surat jalan pesanan ini terbit sekaligus dengan barang lain di muatannya. Buka Barang Keluar, pilih muatannya, lalu berangkatkan.", 409)


# ── menerbitkan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def _sasaran(order_id: str, warehouse_id: str, rencana_id: str, perjalanan_id: str, susun: Optional[Dict[str, Any]] = None) -> tuple:
    """(kiriman, truk) yang dimaksud layar. Kiriman yang diantar kita wajib punya truk; beberapa truk wajib dipilih (A08). `susun` = truk yang
    dipilih di tombol Kirim karena kirimannya belum masuk perjalanan mana pun → truk ""."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    r = rk.satu(order, rencana_id)
    if not r:
        raise rk.galat("PILIH_KIRIMAN", "Pesanan ini dikirim ke beberapa tujuan. Pilih kiriman yang sedang dimuat.", 409)
    semua = await dm.truk(order, r["id"], warehouse_id)
    if susun and not perjalanan_id and r["cara"] == "kirim":
        ada = [t for t in semua if not t["terbit"]]
        if ada:
            raise rk.galat("TRUK_BERUBAH", f"Kiriman ini baru saja disusun ke {ada[0]['armada'] or ada[0]['number']} ({ada[0]['number']}). Muat ulang, periksa truknya, lalu kirim lagi.", 409)
        return r["id"], ""
    pj = dm.pilih_truk(r, semua, perjalanan_id)
    if pj:
        await dm.pastikan_belum_terbit(order_id, r["id"], pj, warehouse_id)
    return r["id"], pj


async def terbitkan(order_id: str, warehouse_id: str, actor: Dict[str, Any], *, rencana_id: str = "", perjalanan_id: str = "",
                    roll_ids: Optional[List[str]] = None, cek_muat: bool = False, susun: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`cek_muat` (wajib bagi pemanggil dari layar): truk dan daftar rollnya harus disebut, dan semua syarat berangkat (bayar, QC, serah
    terima potongan, label, cek muat, izin) dinilai di dalam kunci pesanan atas roll itu saja. `susun` = truk dan sopir (isian perjalanan)
    untuk kiriman yang belum punya truk; diabaikan bila truknya sudah disebut."""
    from services import niat as _niat
    from services.shipment_service import TUNGGU_KIRIM   # G6-B — dua gudang satu pesanan: yang kedua menunggu gilirannya
    async with kunci_pesanan(order_id, "menerbitkan surat jalan", tunggu=TUNGGU_KIRIM, terbit=False):
        # Kunci pesanan sudah di tangan, jadi proses sebelumnya pasti mati: teruskan yang itu, jangan buat yang kedua.
        for isi, hasil in await bereskan(order_id, actor):
            if isi.get("kembali") and isi["warehouse_id"] == warehouse_id and cek_muat:
                raise _dikembalikan(isi)      # yang dilihat penekannya bukan lagi keadaan sekarang
            if hasil and isi["warehouse_id"] == warehouse_id and (not cek_muat or any(
                    (k["perjalanan_id"] == perjalanan_id or (susun and {i for b in k["baris"] for i in b["roll_ids"]} == set(roll_ids or []))) and (not rencana_id or k["rencana_id"] == rencana_id)
                    for k in isi["kelompok"])):
                return hasil      # truk yang sama; truk lain yang ditekan orang ini tetap diterbitkan di bawah
        from services import loading_check_service as lcs
        if cek_muat:
            rencana_id, perjalanan_id = await _sasaran(order_id, warehouse_id, rencana_id, perjalanan_id, susun)
            if susun and not perjalanan_id and susun.get("mode") != DIAMBIL:
                from services import perjalanan_service
                from services.book_date import tanggal_buku
                susun = {**susun, **await perjalanan_service.periksa_truk(susun, tanggal_buku())}
                if susun.get("ikut") and not any(p["id"] == susun["ikut"] and perjalanan_service.truk_sama(p, susun) for p in await _sejalan(
                        {"warehouse_id": warehouse_id, "tanggal": tanggal_buku()}, actor)):
                    raise rk.galat("TRUK_BERUBAH", "Perjalanan yang mau diikuti baru saja berangkat atau truknya diganti. Muat ulang, periksa truknya, lalu kirim lagi.", 409)
            if roll_ids is None:
                raise rk.galat("ROLL_BELUM_DIPILIH", "Daftar roll yang naik belum disebut. Muat ulang layar ini, periksa rollnya, lalu terbitkan lagi.", 409)
        r = await rancang(order_id, warehouse_id, rencana_id=rencana_id, perjalanan_id=perjalanan_id, roll_ids=roll_ids)
        if not r["kelompok"]:
            raise rk.galat("TIDAK_ADA_MUATAN", dm.SEBUT_BELUM if r["belum"] else "Tidak ada roll yang siap dimuat ke truk yang dipilih.")
        naik = [i for k in r["kelompok"] for b in k["baris"] for i in b["roll_ids"]]
        if cek_muat:
            await lcs.dispatch_guard(order_id, warehouse_id, rencana_id, "", perjalanan_id, naik)
        else:      # G3-C — roll yang ditahan tetap diperiksa sebelum nomor surat jalan pertama dipakai
            from services.roll_ditolak_pesanan import periksa_kirim
            await periksa_kirim(order_id, warehouse_id, naik)
        baru = await _perjalanan_baru(order_id, warehouse_id, r["kelompok"][0], susun) if cek_muat and susun and not perjalanan_id else None
        kelompok = [{"id": new_id("shb"), "rencana_id": k["rencana_id"], "perjalanan_id": k["perjalanan_id"] or (baru or {}).get("id", ""), "delivery_id": new_id("lgs"), "daftar_truk": True,
                     "baris": [{"task_id": b["task_id"], "product_id": b["product_id"], "roll_ids": b["roll_ids"], "qty": b["qty"], "shipment_id": new_id("shp")}
                               for b in k["baris"]]} for k in r["kelompok"]]
        await _semua_boleh(order_id, r["entity_id"], kelompok)
        n = await _niat.mulai(JENIS, order_id, entity_id=r["entity_id"], number=r["order_number"], actor=actor, isi={
            "order_id": order_id, "warehouse_id": warehouse_id, "kelompok": kelompok, **({"susun": baru} if baru else {}),
            "sisa": [{k: x.get(k) for k in ("roll_id", "roll_no", "product_name", "panjang", "satuan")} for x in r["sisa"]]})
        try:
            return await _jalankan(n, actor)
        except Exception as exc:
            if not await _urungkan(n, exc):
                await _tandai_gagal(n, exc)
                await _niat.gagal(n, exc)
            raise


async def _perjalanan_baru(order_id: str, warehouse_id: str, k: Dict[str, Any], susun: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Isian perjalanan yang lahir bersama surat jalan ini; None = kirimannya tidak perlu truk. Jumlahnya = roll yang dipilih, jadi yang
    ditinggal tetap bebas untuk truk berikutnya; semuanya terbawa → seluruh sisa kiriman. `ikut` = perjalanan yang dipilih di layar;
    kosong dan tidak minta `baru` → dicari saat ditulis (`_susun_truk`)."""
    from services import kirim_ulang
    from services.book_date import tanggal_buku
    from services.rencana_keadaan import satu_pesanan
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    r = next(x for x in await satu_pesanan(order) if x["id"] == k["rencana_id"])
    if r["cara"] != "kirim":
        return None
    if susun.get("mode") == DIAMBIL:
        return {"mode": DIAMBIL, "id": "", "alasan": "Diambil pelanggan di gudang"} if dm.perlu_truk(r) else None
    muat: Dict[str, float] = {}
    for b in k["baris"]:
        muat[b["product_id"]] = muat.get(b["product_id"], 0.0) + float(b["qty"])
    baris, penuh = [], True
    for b in r["belum_dimuat"]:
        q = min(muat.get(b["product_id"], 0.0), float(b["qty_dasar"]))
        muat[b["product_id"]] = muat.get(b["product_id"], 0.0) - q
        penuh = penuh and q >= float(b["qty_dasar"]) - EPS
        if q > EPS:
            baris.append({"line_id": b["line_id"], "qty": round(float(b["qty"]) * q / float(b["qty_dasar"]), 4)})
    gagal, _ = await kirim_ulang.cari(order, r["id"])
    hari = tanggal_buku()
    lewat = " lewat ekspedisi" if susun.get("mode") == "expedition" else ""
    return {"id": new_id("pjl"), "muatan_id": new_id("mu"), "ikut": susun.get("ikut") or "", "baru": bool(susun.get("baru")), "tanggal": hari, "warehouse_id": warehouse_id,
            "baris": [] if penuh and not gagal else baris, "rolls": baris, "alasan": f"Barangnya siap dan berangkat {'lebih awal' if (r.get('tanggal') or '') > hari else 'hari ini'} dari gudang{lewat}",
            **{f: susun.get(f) or "" for f in ("mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "ekspedisi_id", "service_level", "tracking_no")}}


async def _susun_truk(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Langkah pertama tombol Kirim: perjalanannya, atau ikut perjalanan truk dan sopir yang sama hari itu yang belum berangkat. Id-nya
    ditulis di niat sebelum perjalanannya disentuh, jadi meneruskan tidak membuat yang kedua. Mencari sampai menulis berlangsung di bawah
    kunci truknya: dua orang yang menekan bersamaan untuk truk yang sama mendapat satu perjalanan."""
    from services import kendaraan_service, perjalanan_service, rencana_ubah
    s, k = n["isi"].get("susun"), n["isi"]["kelompok"][0]
    if not s or (s["id"] and s["id"] != s.get("ikut") and await db.perjalanan_kirim.find_one({"id": s["id"]}, {"_id": 1})):
        return
    if await db.shipments.find_one({"batch_id": k["id"]}, {"_id": 1}):      # diteruskan sesudah surat jalannya mulai tertulis: truknya sudah beres
        return
    order = await db.sales_orders.find_one({"id": n["isi"]["order_id"]}, {"_id": 0})
    r = rk.satu(order, k["rencana_id"])
    if not r:
        raise rk.galat("KIRIMAN_HILANG", "Kiriman ini sudah berubah. Muat ulang daftarnya.", 409)
    if s["mode"] == DIAMBIL:      # kirimannya menjadi "dijemput pelanggan" lebih dulu, jadi surat jalannya tidak meminta truk
        if dm.perlu_truk(r):
            await rencana_ubah.tetapkan(order["id"], r["id"], {"versi": r["versi"], "kurir": {"jenis": "kurir_pelanggan"}, "alasan": s["alasan"]}, actor)
        return
    orang = {**(await db.users.find_one({"id": actor.get("id") or "__none__"}, {"_id": 0, "password_hash": 0}) or {}), **actor}
    muatan = {"order_id": order["id"], "rencana_id": r["id"], "versi": r["versi"]}
    if s["mode"] != "own_fleet" or "muatan_id" not in s:      # ekspedisi: tiap kiriman punya resinya sendiri; atau niat dari versi sebelumnya
        await perjalanan_service.simpan({**s, "muatan": [{**muatan, "baris": s["baris"]}]}, orang, id_baru=s["id"])
        return
    async with kendaraan_service.pegang_truk(s["warehouse_id"], s["tanggal"], s["vehicle_plate"]):
        if not s["ikut"] and not s["baru"]:
            s["ikut"] = next((p["id"] for p in await _sejalan(s, orang) if perjalanan_service.truk_sama(p, s)), "")
        if not s["ikut"]:
            await perjalanan_service.simpan({**s, "muatan": [{**muatan, "baris": s["baris"]}]}, orang, id_baru=s["id"])
            return
        if s["id"] != s["ikut"]:
            await _catat_ikut(n, order["id"], r)
        await perjalanan_service.ikutkan(s["ikut"], {**muatan, "baris": s["baris"]}, orang, alasan=s["alasan"], muatan_id=s["muatan_id"])


async def _sejalan(s: Dict[str, Any], orang: Dict[str, Any]) -> List[Dict[str, Any]]:
    from entity_scope import allowed_entities_for
    from services import perjalanan_service
    return await perjalanan_service.belum_berangkat(s["warehouse_id"], s["tanggal"], await allowed_entities_for(orang) if orang.get("role") else None)


async def _catat_ikut(n: Dict[str, Any], order_id: str, r: Dict[str, Any]) -> None:
    """Niatnya menunjuk perjalanan yang diikuti. Susulan pesanan yang sama: jumlahnya = yang sudah dimuat truk itu ditambah roll ini, tidak
    kurang dari jatahnya semula; keadaan sebelumnya disimpan supaya bisa dikembalikan."""
    from services import niat as _niat
    s, k = n["isi"]["susun"], n["isi"]["kelompok"][0]
    p = await db.perjalanan_kirim.find_one({"id": s["ikut"]}, {"_id": 0, "muatan": 1}) or {"muatan": []}
    ini = next((m for m in p["muatan"] if m["order_id"] == order_id and m["rencana_id"] == r["id"]), None)
    if ini:
        s["semula"] = {"id": ini["id"], "baris": ini.get("baris") or []}
        sudah = (await dm.termuat(order_id, r["id"], [s["ikut"]])).get(s["ikut"], {})
        jatah, baru, per = {b["line_id"]: float(b["qty"]) for b in ini.get("baris") or []}, {b["line_id"]: float(b["qty"]) for b in s["rolls"]}, {}
        for b in r["baris"]:
            faktor = float(b["qty_dasar"]) / float(b["qty"]) if float(b["qty"]) else 1.0
            pakai = min(sudah.get(b["product_id"], 0.0), float(b["qty_dasar"]))
            sudah[b["product_id"]] = sudah.get(b["product_id"], 0.0) - pakai
            per[b["line_id"]] = max(jatah.get(b["line_id"], 0.0), pakai / faktor + baru.get(b["line_id"], 0.0))
        s["baris"] = [{"line_id": i, "qty": round(q, 4)} for i, q in per.items() if q > EPS] if ini.get("baris") else []
    s["id"] = k["perjalanan_id"] = s["ikut"]
    await db[_niat.COLL].update_one({"id": n["id"]}, {"$set": {"isi.susun": s, "isi.kelompok.0.perjalanan_id": s["id"]}})


async def bereskan(order_id: str, actor: Optional[Dict[str, Any]] = None) -> List[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]]:
    """Tuntaskan penerbitan pesanan ini yang prosesnya mati → `[(isi niatnya, hasilnya)]`. Hasil None = tidak jadi: belum ada roll yang
    bergerak, atau isi rollnya berubah selagi terhenti sehingga yang sudah keluar dikembalikan (`isi.kembali`). Dipanggil sambil memegang
    kunci pesanan: pemilik niatnya pasti sudah mati, umurnya tidak dilihat. Tidak pernah buntu selama surat jalannya belum tertulis."""
    from services import niat as _niat
    out: List[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]] = []
    for n in await db[_niat.COLL].find({"jenis": JENIS, "isi.order_id": order_id, "gl_status": {"$in": list(BERJALAN)}}, {"_id": 0}).sort("created_at", 1).to_list(None):
        hasil = None
        if await _utuh(n["isi"]["kelompok"]):
            await _tutup_bila_utuh(await _niat.ambil(n["id"], mati=True))
        else:
            try:
                hasil = await _niat.lanjutkan(n["id"], actor, mati=True)
            except HTTPException:
                kini = await db[_niat.COLL].find_one({"id": n["id"]}, {"_id": 0}) or {}
                if kini.get("gl_status") in BERJALAN:
                    raise
                n = kini
        out.append((n["isi"], hasil))
    return out


def _dikembalikan(isi: Dict[str, Any]) -> HTTPException:
    x = isi["kembali"]
    return rk.galat("ROLL_DIKEMBALIKAN", f"Surat jalannya tidak jadi dibuat dan {x['roll']} roll sudah tercatat kembali di gudang. {x['sebab'].rstrip('.')}. "
                                         "Periksa daftar rollnya, lalu tekan Kirim lagi.", 409)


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
    if not await _utuh(n["isi"]["kelompok"]):
        return False
    for t in await _tugas_terkunci(n["isi"]["kelompok"]):
        await saga.release("wms_tasks", t["id"], t[saga.LOCK]["token"])
    s = n["isi"].get("susun") or {}
    if s.get("id"):
        from services import perjalanan_service
        if s["id"] == s.get("ikut"):
            await perjalanan_service.batal_ikut(s["id"], s["muatan_id"], s.get("semula"), n.get("actor") or {})
        else:
            await perjalanan_service.batalkan_kosong(s["id"], "Surat jalannya tidak jadi terbit", n.get("actor") or {})
    await _niat.tutup(n, batal=True)
    return True


async def _urungkan(n: Dict[str, Any], exc: Exception) -> bool:
    """Penerbitannya ditolak aturan sebelum satu surat jalan pun tertulis (mis. opname memotong rollnya selagi terhenti): roll yang sudah
    keluar dikembalikan ke gudang, jadi "Lanjutkan" dan pembatal tidak pernah buntu. False = sudah ada surat jalannya, atau galatnya bukan
    penolakan (basis data putus): diteruskan lagi nanti. Sejak `isi.kembali` tertulis, siapa pun yang meneruskannya hanya mengembalikan."""
    from services import niat as _niat
    from services.roll_service import turunkan_roll
    if await _tutup_bila_utuh(n):
        return True
    kelompok = n["isi"]["kelompok"]
    if not isinstance(exc, HTTPException) or await db.shipments.find_one({"batch_id": {"$in": [k["id"] for k in kelompok]}}, {"_id": 1}):
        return False
    if not n["isi"].get("kembali"):
        n["isi"]["kembali"] = {"sebab": _niat._pesan(exc), "roll": await db.inventory_rolls.count_documents({"ship_ref": {"$in": _sj(kelompok)}})}
        await db[_niat.COLL].update_one({"id": n["id"]}, {"$set": {"isi.kembali": n["isi"]["kembali"]}})
    await turunkan_roll(n["isi"]["order_id"], _sj(kelompok), f"Surat jalannya tidak jadi dibuat: {n['isi']['kembali']['sebab']}")
    return await _tutup_bila_utuh(n)


async def _tandai_gagal(n: Dict[str, Any], exc: Exception) -> None:
    """Rollnya sudah keluar tetapi surat jalannya belum lengkap: tugas yang masih terkunci menyebut sebabnya di Kunci Saga."""
    from services import atomic_claim as saga
    from services.niat import _pesan
    for t in await _tugas_terkunci(n["isi"]["kelompok"]):
        if not t[saga.LOCK].get("failed_at"):
            await saga.mark_failed("wms_tasks", t["id"], f"surat jalan satu truk terhenti: {_pesan(exc)}", t[saga.LOCK]["token"])


async def terhenti(order_id: str, warehouse_id: str, rencana_id: str = "") -> Optional[Dict[str, Any]]:
    """Surat jalan yang rollnya sudah keluar tetapi belum selesai ditulis, untuk layar muat: tombolnya melanjutkan, bukan mati."""
    from services import niat as _niat
    async for n in db[_niat.COLL].find({"jenis": JENIS, "isi.order_id": order_id, "isi.warehouse_id": warehouse_id, "gl_status": {"$in": list(BERJALAN)}}, {"_id": 0}):
        for k in n["isi"]["kelompok"]:
            if (not rencana_id or k["rencana_id"] == rencana_id) and not await _utuh([k]):
                return {"perjalanan_id": k["perjalanan_id"], "roll_ids": [i for b in k["baris"] for i in b.get("roll_ids") or []]}
    return None


async def pesanan_terhenti(perjalanan_id: str) -> List[str]:
    """Pesanan yang penerbitannya untuk truk ini belum tuntas, juga yang belum sempat tercatat di muatannya (server mati selagi ikut). Yang
    mengubah truknya mengunci pesanan-pesanan ini juga, jadi yang terhenti dituntaskan lebih dulu, bukan menahannya."""
    from services import niat as _niat
    return await db[_niat.COLL].distinct("isi.order_id", {"jenis": JENIS, "isi.kelompok.perjalanan_id": perjalanan_id or "__none__", "gl_status": {"$in": list(BERJALAN)}})


async def pastikan_tuntas(perjalanan_id: str) -> None:
    """Isi truk tidak diubah selagi penerbitan surat jalannya terhenti di tengah: rollnya mungkin sudah keluar."""
    from services import niat as _niat
    if await db[_niat.COLL].find_one({"jenis": JENIS, "isi.kelompok.perjalanan_id": perjalanan_id, "gl_status": {"$in": list(BERJALAN)}}, {"_id": 1}):
        raise rk.galat("MASIH_DIPROSES", "Surat jalan truk ini sedang diterbitkan. Tunggu sebentar, lalu tekan Terbitkan surat jalan sekali lagi bila belum selesai.", 409)


async def _semua_boleh(order_id: str, entity_id: str, kelompok: List[Dict[str, Any]]) -> None:
    """Syarat yang dinilai per tugas dan per PT, untuk seluruh isi truk sekaligus dan sebelum apa pun ditulis (PG-981)."""
    from services import atomic_claim as saga
    from services import registration_freeze as _rfz
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(entity_id, None, jenis="surat jalan")
    if await db.sales_orders.find_one({"id": order_id, "$or": [{"status": "cancelled"}, {"saga_lock.action": "order_cancel"}]}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Pesanan ini sedang atau sudah dibatalkan. Barangnya jangan dikirim.")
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


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    async with kunci_pesanan(n["isi"]["order_id"], "meneruskan surat jalan", terbit=False):
        try:
            if n["isi"].get("kembali"):      # mati selagi mengembalikan rollnya
                raise _dikembalikan(n["isi"])
            return await _jalankan(n, actor)
        except Exception as exc:
            if not await _urungkan(n, exc):
                await _tandai_gagal(n, exc)
            raise


def _muat(k: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    return {"shipment_id": b["shipment_id"], "roll_ids": b["roll_ids"], "perjalanan_id": k["perjalanan_id"], "daftar_truk": bool(k.get("daftar_truk") and k["perjalanan_id"])}


async def _siapkan(n: Dict[str, Any], actor: Dict[str, Any], klaim: Dict[str, Dict[str, Any]]) -> None:
    """Sebelum roll pertama bergerak: nomor surat jalannya dicatat, lalu semua tugas gudang di muatan ini dikunci beserta niatnya. Sejak itu
    pembatal mana pun melihat barangnya sedang dikirim. `klaim` diisi tugas yang dikunci proses ini."""
    from services.shipment_service import _next_shipment_no, klaim_kirim
    from services import niat as _niat
    milik = {t["id"] for t in await _tugas_terkunci(n["isi"]["kelompok"])}      # dikunci percobaan sebelumnya
    for i, k in enumerate(n["isi"]["kelompok"]):
        if not (n.get("langkah") or {}).get(f"nomor_{i}"):
            await _niat.catat(n, **{f"nomor_{i}": await _next_shipment_no(n["entity_id"])})
        for b in k["baris"]:      # satu tugas di dua truk: kunci pertamanya sudah menahan pembatal, truk kedua menguncinya lagi pada gilirannya
            if not (b.get("roll_ids") and b.get("qty")) or b["task_id"] in milik or await db.shipments.find_one({"id": b["shipment_id"]}, {"_id": 1}):
                continue
            task = await db.wms_tasks.find_one({"id": b["task_id"]}, {"_id": 0})
            if await _masih_perlu(task, b):
                milik.add(b["task_id"])
                klaim[b["shipment_id"]] = await klaim_kirim(task, b["qty"], actor.get("name", ""), n["langkah"][f"nomor_{i}"], k["id"], _muat(k, b))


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
    """Semua roll keluar bersama sebelum surat jalan pertama ditulis. Meneruskan proses yang mati: yang sudah keluar dilewati, dan baris
    yang surat jalannya sudah ada tidak disentuh lagi. Baris dari versi lama yang tidak menyebut rollnya diurus `ship_order_rolls`."""
    from services.roll_service import angkat_roll
    baris = [b for k in n["isi"]["kelompok"] for b in k["baris"] if b.get("roll_ids") and b.get("qty") and b.get("product_id")]
    ada = {s["id"] async for s in db.shipments.find({"id": {"$in": [b["shipment_id"] for b in baris]}}, {"_id": 0, "id": 1})}
    sisa = [{**b, "warehouse_id": n["isi"]["warehouse_id"]} for b in baris if b["shipment_id"] not in ada]
    if sisa:
        await angkat_roll(n["isi"]["order_id"], sisa, sebelum=lambda: _siapkan(n, actor, klaim))
    for k in n["isi"]["kelompok"]:      # daftar truknya = roll surat jalannya, juga bila tadinya "semua yang sudah diambil"
        if k.get("daftar_truk") and k["perjalanan_id"]:
            sudah = [x["roll_id"] for s in await dm.terbit(n["isi"]["order_id"], k["rencana_id"], [k["perjalanan_id"]]) if s.get("warehouse_id") == n["isi"]["warehouse_id"] for x in s.get("rolls") or []]
            await dm.tetapkan(n["isi"]["order_id"], k["rencana_id"], k["perjalanan_id"], n["isi"]["warehouse_id"],
                              [*sudah, *(i for b in k["baris"] for i in b["roll_ids"])], (n.get("actor") or {}).get("name") or "", "surat_jalan", lunak=True)


async def _jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    from services import perjalanan_service
    from services.shipment_service import _next_shipment_no, catat_terbit
    hasil: List[Dict[str, Any]] = []
    klaim: Dict[str, Dict[str, Any]] = {}
    await _susun_truk(n, actor)
    await _angkat(n, actor, klaim)
    for i, k in enumerate(n["isi"]["kelompok"]):
        nomor = (n.get("langkah") or {}).get(f"nomor_{i}")
        if not nomor:
            nomor = await _next_shipment_no(n["entity_id"])
            await _niat.catat(n, **{f"nomor_{i}": nomor})
        baris = [x for x in [await _satu_baris(k, b, nomor, actor, klaim) for b in k["baris"]] if x]
        if not baris:
            continue
        await _tautkan_pengganti(baris)
        kirim = await _pengiriman(k, baris, actor) if k["perjalanan_id"] else None
        baris = [{**x, "logistics_id": kirim["id"]} for x in baris] if kirim else baris
        truk = await db.perjalanan_kirim.find_one({"id": k["perjalanan_id"]}, {"_id": 0, "number": 1, "mode": 1, "muatan.id": 1}) if k["perjalanan_id"] else None
        await catat_terbit(baris)
        hasil.append({"shipment_no": nomor, "batch_id": k["id"], "rencana_id": k["rencana_id"], "perjalanan_id": k["perjalanan_id"],
                      "perjalanan_nomor": (truk or {}).get("number", ""), "ikut": len((truk or {}).get("muatan") or []) - 1 if (n["isi"].get("susun") or {}).get("ikut") else 0, "cara": (truk or {}).get("mode", ""),
                      "logistics_number": (kirim or {}).get("number", ""), "lines": len(baris),
                      "qty": round(sum(float(x.get("qty") or 0) for x in baris), 2), "unit": baris[0].get("unit", ""),
                      "shipments": baris})
    await perjalanan_service.isi_gudang_sj(s for h in hasil for s in h["shipments"])
    await _niat.tutup(n)
    semua = [s for h in hasil for s in h["shipments"]]
    kepala = hasil[0] if hasil else {"shipment_no": "", "batch_id": "", "unit": ""}
    return {"shipment_no": kepala["shipment_no"], "batch_id": kepala["batch_id"], "lines": len(semua), "unit": kepala["unit"],
            "qty": round(sum(h["qty"] for h in hasil), 2), "shipments": semua, "surat_jalan": hasil, "sisa": n["isi"].get("sisa") or []}


async def _tautkan_pengganti(baris: List[Dict[str, Any]]) -> None:
    """Surat jalan batal menyebut penggantinya, dan sebaliknya."""
    for s in baris:
        lama = s.get("menggantikan")
        if lama:
            await db.shipments.update_one({"id": lama["id"], "status": "cancelled"}, {"$addToSet": {
                "batal.pengganti": {"id": s["id"], "shipment_no": s["shipment_no"]}}})


async def _pengiriman(k: Dict[str, Any], baris: List[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pengiriman logistik satu tujuan di perjalanan ini. Id-nya tetap, jadi mengulang tidak membuat yang kedua."""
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
            **{f: p.get(f) or "" for f in ("mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "courier_name",
                                           "service_level", "tracking_no", "ekspedisi_id")},
            "id": k["delivery_id"], "perjalanan_id": p["id"], "rencana_id": k["rencana_id"], "eta": p.get("tanggal") or "",
            "shipment_ids": [s["id"] for s in baris]}, actor, baris[0].get("entity_id") or "", armada_bersama=True)
    except ValueError as exc:
        raise rk.galat("PENGIRIMAN_GAGAL", str(exc), 409)
