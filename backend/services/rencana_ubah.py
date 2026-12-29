"""G4-A — mengubah rencana kirim: oleh sales sampai gudang mulai menyiapkan, oleh logistik sampai truk berangkat.

  ubah(...)       sales: membagi, menggabung, atau mengganti tujuan. Kiriman yang barangnya sudah mulai diambil gudang tidak
                  bisa diubah lagi, kiriman lainnya masih bisa.
  tetapkan(...)   logistik: alamat, cara, tanggal, dan kurir FINAL satu kiriman. Berbeda dari rencana sales → alasan wajib
                  dan sales diberi tahu.

DUA ORANG BERSAMAAN. Tiap simpan membawa versi yang dilihat layar; kalah → 409 dan tidak ada yang ditulis. Pindai gudang
dihentikan lebih dulu (`rencana_ditahan` pada tugas, padam sendiri), baru diperiksa apakah sudah ada yang diambil: gudang
yang lebih dulu menang, sales mendapat 409.

TAHAN MATI. Isi baru ditulis sebagai niat bersama klaim pesanan (`saga_lock` aksi `rencana_ubah`); proses yang mati diteruskan
`lanjutkan` dari niat itu: rencana, roll, lalu tugas gudang. Tiap langkah aman diulang.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import alokasi_pesanan as ap
from services import hak_roll
from services import rencana_kirim as rk
from services import rencana_tugas as rt
from services.doc_events import catat_di_pesanan, sedang_ditulis
from services.fulfillment_status import PRE_FULFILL
from services.pesanan_tuntas import kunci_pesanan

AKSI = "rencana_ubah"
TAHAN_DETIK = 60
MATI = ("cancelled", "expired", "rejected")
SELESAI = ("shipped", "dispatched", "delivered", "completed", "closed", "done")
MIN_ALASAN = 5


def _bentrok(pesan: str) -> HTTPException:
    return rk.galat("STATE_CHANGED", pesan, 409)


async def _baca(order_id: str, *, ulang: bool = False) -> Dict[str, Any]:
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    if order.get("status") in MATI:
        raise rk.galat("PESANAN_MATI", "Pesanan ini sudah batal, jadi kirimannya tidak bisa diubah.", 409)
    if order.get("status") in SELESAI and not (ulang and order["status"] == "shipped"):
        raise rk.galat("SUDAH_DIKIRIM", "Semua barang pesanan ini sudah dikirim, jadi kirimannya tidak bisa diubah.", 409)
    return order


async def _pelanggan(order: Dict[str, Any]) -> Dict[str, Any]:
    return await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}


# ── menahan pindai gudang selama rencana diubah ─────────────────────────────────────────────────────────────────────
async def _tahan_tugas(order_id: str, alokasi: Iterable[str]) -> None:
    """Tugas yang belum dikerjakan ditahan sebentar; ada yang sudah mulai → 409 dan tidak ada yang ditahan."""
    ids = [x for x in alokasi if x]
    if not ids:
        return
    sampai = (datetime.now(timezone.utc) + timedelta(seconds=TAHAN_DETIK)).isoformat()
    q = {"order_id": order_id, "flow_type": "outbound", "allocation_id": {"$in": ids}}
    await db.wms_tasks.update_many({**q, "status": {"$in": list(rt.BELUM_MULAI)}, "picked_qty": {"$in": [0, 0.0, None]}},
                                   {"$set": {"rencana_ditahan": sampai}})
    if set(ids) & await rt.alokasi_mulai(order_id):
        await lepas_tahan(order_id)
        raise rk.galat("GUDANG_MULAI", "Gudang baru saja mulai menyiapkan barang kiriman ini, jadi perubahannya tidak "
                                       "disimpan. Muat ulang untuk melihat keadaannya.", 409)


async def lepas_tahan(order_id: str) -> None:
    await db.wms_tasks.update_many({"order_id": order_id, "rencana_ditahan": {"$exists": True}}, {"$unset": {"rencana_ditahan": ""}})


# ── roll di luar kota tempat ambil ──────────────────────────────────────────────────────────────────────────────────
async def _roll_jauh(order: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    """{barang: {gudang: jumlah}} yang harus dilepas karena barang itu kini diambil sendiri di kota lain."""
    from services import pesanan_ganti_kota as ganti_kota
    ctx = await ap.dari_pesanan(order)
    out: Dict[str, Dict[str, float]] = {}
    for pid, rolls in (await ganti_kota._dipegang(order["id"])).items():
        luar = await ap.gudang_luar(ctx, pid)
        for r in rolls:
            if r["warehouse_id"] in luar:
                out.setdefault(pid, {})
                out[pid][r["warehouse_id"]] = round(out[pid].get(r["warehouse_id"], 0.0) + r["qty"], 2)
    return out


def _nama_barang(order: Dict[str, Any], pid: str) -> str:
    it = next((i for i in order.get("items") or [] if i.get("product_id") == pid), {})
    return it.get("product_name") or it.get("sku") or "Barang ini"


async def _pindahkan_roll(order: Dict[str, Any], jauh: Dict[str, Dict[str, float]], sasaran: Dict[str, float], nama: str) -> None:
    """Lepas roll kota lain, cari gantinya di kota tempat ambil; yang tidak ada jadi Pending. `sasaran` = jumlah yang harus
    dipegang sesudahnya, jadi mengulang langkah ini tidak menambah cadangan."""
    from services import so_override_service as mesin
    from services.roll_service import release_order_rolls_partial
    for pid, gudang in jauh.items():
        for wid, qty in gudang.items():
            await release_order_rolls_partial(order["id"], pid, wid, qty)
    ctx = await ap.dari_pesanan(order)
    for pid, mau in sasaran.items():
        kurang = round(mau - mesin._qty(await mesin._held(order["id"], pid)), 2)
        if kurang > rt.EPS:
            await mesin._reserve(ctx, order, pid, kurang)
    items = [dict(i) for i in order.get("items") or []]
    susunan = await mesin._susun_alokasi(ctx, order, items, set(sasaran), nama)
    await ap.simpan_pesanan({"id": order["id"]}, {"$set": {**susunan, "items": items, "updated_at": now_iso()}})


# ── menerapkan (dipakai juga pelanjut) ──────────────────────────────────────────────────────────────────────────────
async def _simpan(order: Dict[str, Any], baru: List[Dict[str, Any]], actor: Dict[str, Any], *, alokasi: Iterable[str],
                  jauh: Dict[str, Dict[str, float]], kabar: List[str]) -> Dict[str, Any]:
    """`kabar` = [nama kejadian, kalimatnya] untuk riwayat pesanannya."""
    from services import atomic_claim as saga
    from services import so_override_service as mesin
    versi = int(order.get("rencana_versi") or 0)
    sasaran = {pid: mesin._qty(await mesin._held(order["id"], pid)) for pid in jauh}
    await _tahan_tugas(order["id"], alokasi)
    try:
        doc = await saga.claim(
            "sales_orders", order["id"], AKSI, actor=actor.get("name", ""),
            precondition={"rencana_versi": versi if versi else {"$in": [0, None]}, "status": order.get("status")},
            detail={"code": "STATE_CHANGED", "message": "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi."},
            niat={"rencana": baru, "versi": versi + 1, "oleh": actor.get("name", ""), "jauh": jauh, "sasaran": sasaran,
                  "kabar": kabar})
    except Exception:
        await lepas_tahan(order["id"])
        raise
    return await _terapkan(doc)


async def _simpan_jadwal(order: Dict[str, Any], baru: List[Dict[str, Any]], actor: Dict[str, Any], kabar: List[str]) -> Dict[str, Any]:
    """Semua barangnya sudah keluar gudang dan gagal kirim: hanya tanggal dan kurirnya yang berganti. Tugas gudang, alokasi,
    dan status pesanannya tidak disentuh, jadi cukup satu tulisan."""
    from services import atomic_claim as saga
    versi = int(order.get("rencana_versi") or 0)
    with sedang_ditulis("sales_orders", {"id": order["id"]}):   # tanggal kirim pesanannya ikut berganti: tulisan dan catatannya satu
        hasil = await ap.simpan_pesanan({"id": order["id"], "status": order["status"], saga.LOCK: {"$exists": False}, "rencana_versi": versi if versi else {"$in": [0, None]}}, {
            "$set": {"rencana_kirim": baru, "rencana_versi": versi + 1, **rk.kepala([r for r in baru if r["status"] != rk.BATAL]), "updated_at": now_iso()}})
        if not hasil:
            raise _bentrok("Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi.")
        await catat_di_pesanan(order["id"], kabar[0], f"rencana:{versi + 1}", kabar[1], aktor=actor.get("name", ""))
    return hasil


async def _terapkan(doc: Dict[str, Any]) -> Dict[str, Any]:
    from services import atomic_claim as saga
    from services import so_override_service as mesin
    niat, oid = doc[saga.LOCK]["niat"], doc["id"]
    with sedang_ditulis("sales_orders", {"id": oid}):   # tanggal kirim pesanannya ikut berganti: tulisan dan catatannya satu
        if int(doc.get("rencana_versi") or 0) != niat["versi"]:
            await ap.simpan_pesanan({"id": oid}, {"$set": {
                "rencana_kirim": niat["rencana"], "rencana_versi": niat["versi"],
                **rk.kepala([r for r in niat["rencana"] if r["status"] != rk.BATAL]), "updated_at": now_iso()}})
        if niat.get("kabar"):
            await catat_di_pesanan(oid, niat["kabar"][0], f"rencana:{niat['versi']}", niat["kabar"][1], aktor=niat["oleh"])
    order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    if niat["sasaran"]:
        jauh = {p: g for p, g in (await _roll_jauh(order)).items() if p in niat["sasaran"]}
        async with hak_roll.boleh_dipegang_lagi(oid):
            await _pindahkan_roll(order, jauh, niat["sasaran"], niat["oleh"])
    if order.get("status") not in PRE_FULFILL:
        await mesin._regen_tasks(oid, niat["oleh"])
    elif rk.dipecah(order):
        await rt.bagi(oid)
    await db.sales_orders.update_one({"id": oid, f"{saga.LOCK}.token": doc[saga.LOCK]["token"]},
                                     saga.finish_set({"updated_at": now_iso()}))
    await lepas_tahan(oid)
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut niat: perubahan rencana yang prosesnya mati."""
    from services.pesanan_tuntas import ambil_yang_mati
    async with kunci_pesanan(doc["id"], "meneruskan perubahan rencana kirim", kecuali=doc["id"]):
        return await _terapkan(await ambil_yang_mati("sales_orders", doc, AKSI, doc["id"]))


# ── sales ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _catat(r: Dict[str, Any], aksi: str, actor: Dict[str, Any], alasan: str = "", semula: str = "") -> None:
    r["versi"] = int(r.get("versi") or 0) + 1
    r["riwayat"] = [*(r.get("riwayat") or []), {
        "pada": now_iso(), "oleh": actor.get("name", ""), "aksi": aksi, "isi": rk.kalimat(r),
        **({"alasan": alasan} if alasan else {}), **({"semula": semula} if semula else {})}][-50:]


def _kalimat_ubah(lama: List[Dict[str, Any]], baru: List[Dict[str, Any]], alasan: str) -> str:
    semula, jadi = [rk.kalimat(r) for r in lama], [rk.kalimat(r) for r in baru]
    if len(jadi) > 1:
        isi = f"Jadi {len(jadi)} kiriman. " + " ".join(f"{i}: {x}." for i, x in enumerate(jadi, 1))
    elif semula == jadi:
        isi = f"{jadi[0]}. Tujuan dan tanggalnya tetap."
    else:
        isi = f"{jadi[0]}. Semula {semula[0] if len(semula) == 1 else f'{len(semula)} kiriman'}."
    return isi + (f" Alasan: {alasan}." if alasan else "")


def _bersih(r: Dict[str, Any]) -> Dict[str, Any]:
    """Bentuk simpan: tanpa isian hasil hitung."""
    return {**{k: v for k, v in r.items() if k != "turunan"},
            "baris": [{"line_id": b["line_id"], "qty": b["qty"]} for b in r["baris"]]}


async def ubah(order_id: str, masukan: List[Dict[str, Any]], versi: int, actor: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    """Ganti seluruh daftar kiriman pesanan (sales). → pesanan sesudahnya."""
    async with kunci_pesanan(order_id, "mengubah rencana kirim"):
        order = await _baca(order_id)
        from services import so_cancel_service   # PP-27 (PG-034)
        await so_cancel_service.assert_not_pending(order_id)
        if int(order.get("rencana_versi") or 0) != int(versi or 0):
            raise _bentrok("Rencana kirim pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi.")
        if order.get("order_type") == "sample" and len(masukan) > 1:
            raise rk.galat("SAMPLE_TIDAK_DIPECAH", "Pesanan sample dikirim sekaligus.")
        if not masukan:
            raise rk.galat("KIRIMAN_KOSONG", "Pesanan harus punya paling sedikit satu kiriman.")
        mulai = await rt.rencana_mulai(order)
        lama = rk.baca(order, mulai)
        baru = await rk.susun(masukan, customer=await _pelanggan(order), items=order.get("items") or [],
                              entity_id=order.get("entity_id") or "", kota=order.get("fulfillment_city") or "",
                              site_id=order.get("fulfillment_site_id") or "", lama=lama, actor=actor)
        per = {r["id"]: r for r in baru}
        for i, r in enumerate(lama, 1):
            if r["id"] in mulai and not (r["id"] in per and rk.isi_sama(r, per[r["id"]])):
                raise rk.galat("GUDANG_MULAI", f"Barang {f'kiriman {i}' if len(lama) > 1 else 'pesanan ini'} sudah mulai "
                               "disiapkan gudang, jadi tidak bisa diubah lagi dari sini. Minta logistik bila alamat atau "
                               "tanggalnya harus diganti.", 409, rencana_id=r["id"])
        asal = {r["id"]: r for r in lama}
        kena = {r["id"] for r in lama if r["id"] not in per}
        for r in baru:
            a = asal.get(r["id"])
            if a and rk.isi_sama(a, r):
                continue
            kena.add(r["id"])
            if a:
                r.update({"status": rk.RENCANA, "final": None})      # yang sudah ditetapkan logistik ditetapkan ulang
                _catat(r, "diubah", actor, alasan, rk.kalimat(a))
        if not kena:
            return order
        calon = {**order, **rk.kepala(baru), "rencana_kirim": baru}
        jauh = await _roll_jauh(calon)
        for pid in jauh:
            it = next((i for i in order.get("items") or [] if i.get("product_id") == pid), {})
            if it.get("purchase_mode") == "roll":
                raise rk.galat("ROLL_KOTA_LAIN", f"{_nama_barang(order, pid)} dibeli per roll dan rollnya ada di kota lain. "
                               "Ganti dulu rollnya lewat Ganti Roll, baru ubah jadi ambil sendiri.", 409)
        beku = {a.get("id") for a in order.get("allocations") or [] if a.get("rencana_id") in mulai} if len(lama) > 1 else set()
        dilepas = [r for r in lama if r["id"] in kena and r["status"] == rk.FINAL]
        hasil = await _simpan(order, [_bersih(r) for r in baru], actor, jauh=jauh,
                              kabar=["rencana_kirim", _kalimat_ubah(lama, baru, " ".join(str(alasan or "").split())[:200])],
                              alokasi=[a.get("id") for a in order.get("allocations") or [] if a.get("id") not in beku])
    if dilepas:
        from services import perjalanan_service
        await perjalanan_service.rencana_berubah(hasil, [r["id"] for r in dilepas], actor)
    return hasil


# ── logistik ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def tetapkan(order_id: str, rencana_id: str, isi: Dict[str, Any], actor: Dict[str, Any], *, ulang: bool = False) -> Dict[str, Any]:
    """Alamat, cara, tanggal, dan kurir final satu kiriman. `isi.versi` = versi kiriman yang dilihat layar. `ulang` = barangnya
    gagal kirim dan dibawa truk lain: tanggal dan kurirnya boleh berganti walau seluruh pesanannya sudah keluar gudang."""
    from services import rencana_keadaan as keadaan
    from services.so_override_service import notify_sales
    async with kunci_pesanan(order_id, "menetapkan pengiriman"):
        order = await _baca(order_id, ulang=ulang)
        mulai = await rt.rencana_mulai(order)
        lama = rk.baca(order, mulai)
        r = next((x for x in lama if x["id"] == rencana_id), None)
        if not r:
            raise _bentrok("Kiriman ini sudah tidak ada di pesanannya. Sales mungkin baru mengubahnya. Muat ulang.")
        if int(isi.get("versi") or 0) != r["versi"]:
            siapa = (r["riwayat"][-1] if r["riwayat"] else {}).get("oleh") or "orang lain"
            raise _bentrok(f"Kiriman ini baru saja diubah {siapa}. Muat ulang untuk melihat isinya.")
        await keadaan.pastikan_belum_berangkat(order, rencana_id)
        sebutan = "Kiriman ini"
        tujuan = await rk.periksa_tujuan({**{k: r.get(k) for k in ("cara", "address_id", "lokasi_ambil", "tanggal")},
                                          **{k: v for k, v in isi.items() if v is not None}}, sebutan, await _pelanggan(order),
                                         kota=order.get("fulfillment_city") or "", site_id=order.get("fulfillment_site_id") or "", lama=r)
        kurir = await rk.periksa_kurir((isi.get("kurir") if isi.get("kurir") is not None else r["kurir"])
                                       if tujuan["cara"] == "kirim" else {}, sebutan)
        mau = isi.get("ongkir") if isi.get("ongkir") is not None else r["ongkir"]
        if kurir["jenis"] != "ekspedisi" and (isi.get("ongkir") is None or tujuan["cara"] != "kirim") and mau.get("ditanggung") == rk.LANGSUNG:
            mau = {**mau, "ditanggung": "kn"}      # C4 — tidak lagi lewat ekspedisi: tidak ada kurir yang bisa dibayar pelanggan
        ongkir = rk.periksa_ongkir(mau, sebutan, kurir)
        beban = "" if ongkir["ditanggung"] == r["ongkir"]["ditanggung"] else f" Ongkir: {rk.PENANGGUNG[ongkir['ditanggung']]}."
        jadi = {**r, **tujuan, "kurir": kurir, "ongkir": ongkir}
        berubah = not rk.isi_sama({**r, "kurir": kurir if rk.melengkapi(r["kurir"], kurir) else r["kurir"],
                                   "tanggal": tujuan["tanggal"] if not r["tanggal"] else r["tanggal"]}, jadi)
        alasan = " ".join(str(isi.get("alasan") or "").split())[:300]
        if berubah and len(alasan) < MIN_ALASAN:
            raise rk.galat("ALASAN_WAJIB", "Pengirimannya berbeda dari rencana sales. Isi alasannya (minimal 5 huruf), "
                                           "supaya sales bisa memberi tahu toko.")
        if tujuan["cara"] == "ambil" and r["cara"] != "ambil":
            await _barang_di_kota(order, r, tujuan["kota"])
        semula = rk.kalimat(r)
        jadi.update({"status": rk.FINAL, "final": {"oleh": actor.get("name", ""), "oleh_id": actor.get("id", ""),
                                                   "pada": now_iso(), **({"semula": semula, "alasan": alasan} if berubah else {})}})
        _catat(jadi, "ditetapkan", actor, alasan if berubah else "", semula if berubah else "")
        baru = [_bersih(jadi if x["id"] == rencana_id else x) for x in lama]
        ke = f"Kiriman {[x['id'] for x in lama].index(rencana_id) + 1}: " if len(lama) > 1 else ""
        kabar = ["kirim_ditetapkan", f"{ke}{rk.kalimat(jadi)}.{beban}" + (f" Semula {semula}. Alasan: {alasan}." if berubah else "")]
        if order["status"] == "shipped":
            hasil = await _simpan_jadwal(order, baru, actor, kabar)
        else:
            hasil = await _simpan(order, baru, actor, jauh={}, alokasi=[], kabar=kabar)
            await keadaan.ikutkan(hasil, rencana_id, actor)
    if berubah:
        await notify_sales(hasil, actor, f"Pengiriman pesanan {hasil.get('number', '')} diubah logistik",
                           f"Semula: {semula}. Menjadi: {rk.kalimat(jadi)}.{beban} Alasan: {alasan}.")
    return hasil


async def _barang_di_kota(order: Dict[str, Any], r: Dict[str, Any], kota: str) -> None:
    """Kirim → ambil sendiri: semua barang kiriman itu harus sudah ada di kota tempat ambilnya."""
    from services.kota import nama_kota
    luar = await ap.gudang_di_luar(kota)
    satu = not rk.dipecah(order)
    jauh = [a for a in order.get("allocations") or [] if (satu or a.get("rencana_id") == r["id"]) and a.get("warehouse_id") in luar
            and float(a.get("quantity") or 0) > rt.EPS]
    if jauh:
        di = " dan ".join(dict.fromkeys(luar[a["warehouse_id"]] for a in jauh))
        raise rk.galat("BARANG_DI_KOTA_LAIN", f"{_nama_barang(order, jauh[0]['product_id'])} ada di {di}, bukan di {nama_kota(kota)}. "
                       "Pilih tempat ambil di kota itu, atau minta sales memecah kirimannya.", 409)
