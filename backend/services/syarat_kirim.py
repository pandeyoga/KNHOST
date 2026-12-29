"""C5 — satu pintu syarat bayar: sebelum tugas gudang lahir dan sebelum surat jalan terbit, di SEMUA jalur.

Catatan pemilik 28 Des 2026: CBD harus lunas, tempo dengan DP harus sudah bayar DP, dan pelanggan yang menunggak sesudah pesanan
dibuat ditahan; Finance bisa memberi izin beralasan. Dulu pesanan khusus dan sisa pesanan yang stoknya baru datang melewatinya.

HITUNGANNYA BUKAN DI SINI. CBD dan DP: `dispatch_payment_gate.evaluate`. Menunggak: `credit_gate.evaluate` (batas harinya
`ar.overdue_block_days`, sama dengan saat pesanan dibuat). Pesanan contoh: gerbang bayar Meja Sample. Berkas ini menggabungkan
jawabannya, menandai yang tertahan, dan menurunkan tugasnya begitu syaratnya terpenuhi.

PP-28 — GERBANG YANG SAMA UNTUK SEMUA PEMICU. Selain syarat bayar, di titik lepas ke gudang juga dinilai (`putusan`): pesanannya sedang
diajukan batal atau tutup sisa, dan masih ada persetujuan (nilai, harga khusus, kredit) yang belum diputus atau ditolak. Dulu pesanan khusus
masuk gudang tanpa melihat keduanya begitu barangnya diterima, dan sisa pesanan tetap turun selagi pembatalannya diputus. Pesanan yang
belum menahan barang sama sekali juga tidak masuk gudang (`BelumAdaBarang`): dulu ia berstatus dilepas dengan nol tugas.

PEMANGGILNYA
  pastikan_lepas    `so_lifecycle_service.lepas_ke_gudang`: pesanan masuk gudang (biasa, contoh, khusus, stok yang baru tiba)
  tahan_tugas       `fulfillment_status.create_outbound_tasks_for_order`: tugas susulan pesanan yang sudah di gudang (sisa pesanan,
                    koreksi, pecah kiriman, roll pindah gudang)
  pastikan_tugas    `fulfillment_status.lahirkan_tugas`: tombol "Buat tugas ambil" dan kelanjutan yang tertahan
  pastikan_kirim    `perjalanan_service` saat barangnya dimuat ke pengiriman, dan `loading_check_service.dispatch_guard` di dalam kunci
                    pesanan saat Berangkat, Diserahkan ke kurir, atau Serahkan

TANDANYA di pesanan. Belum masuk gudang: `pay_hold` dan `credit_hold` yang sudah ada. Barangnya sudah dipesan tetapi tugasnya belum
lahir: `tugas_tertahan = {sejak, sebab[], alokasi[], lengkap}`. Syaratnya terpenuhi (uang masuk, izin): tandanya diganti `lepas_lanjut` dalam
satu tulisan, lalu `lanjutkan` menurunkan tugasnya. Server mati di antaranya: `sapu` (dipanggil `niat.sapu`) meneruskan.

Penjaga: `scripts/guardrails/verify_syarat_kirim.py` (INV-SYARAT-KIRIM-01).
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Set

from fastapi import HTTPException

from core_utils import now_iso
from db import db

logger = logging.getLogger(__name__)
BAYAR, KREDIT, CONTOH = "bayar", "kredit", "contoh"
BATAL, PERSETUJUAN = "batal", "persetujuan"
#: Menunggu keputusan orang dalam, bukan uang: pesanannya tidak dinaikkan statusnya dan tidak ditandai menunggu bayar.
MENUNGGU_PUTUSAN = (BATAL, PERSETUJUAN)
SISTEM = {"id": "", "name": "Sistem", "role": "system"}
MATI = ("cancelled", "expired", "rejected", "done")
#: Pesanan yang masih bisa melahirkan tugas gudang. Yang sisanya sudah ditutup (`closed_short`) tidak menunggu apa pun lagi walau statusnya "terkirim",
#: tetapi surat jalannya bisa dibatalkan lalu dikirim ulang (`BISA_KIRIM`): tahan kreditnya tetap dinilai ulang dan dilepas.
BISA_KIRIM = {"status": {"$nin": list(MATI)}}
HIDUP = {**BISA_KIRIM, "closed_short": {"$in": [None, False, {}]}}
LANJUT, TERTAHAN = "lepas_lanjut", "tugas_tertahan"

#: Yang dibaca orang gudang: sebab dan jalannya, tanpa angka uang.
JUDUL = {BAYAR: "Belum dibayar", CONTOH: "Contoh belum dibayar", "TELAT": "Pelanggan menunggak", "LEWAT_PLAFON": "Batas kredit pelanggan terlampaui",
         "BLOKIR_MANUAL": "Pelanggan sedang diblokir", KREDIT: "Ditahan kredit",
         BATAL: "Sedang diajukan batal", PERSETUJUAN: "Belum disetujui"}
#: Lencana di baris daftar: pendek supaya tidak terpotong di layar 1100 (sebab lengkapnya di rincian tugasnya).
LENCANA = {BAYAR: "Belum dibayar", CONTOH: "Belum dibayar", "TELAT": "Menunggak", "LEWAT_PLAFON": "Lewat batas", "BLOKIR_MANUAL": "Diblokir", KREDIT: "Ditahan kredit",
           BATAL: "Diajukan batal", PERSETUJUAN: "Belum disetujui"}
KALIMAT = {
    BAYAR: "Pesanan ini belum dibayar sesuai syarat bayarnya. Tunggu Finance mencatat pembayarannya, atau minta Finance memberi izin kirim tanpa lunas.",
    CONTOH: "Pembayaran contoh ini belum disetujui Finance atau Admin Sample.",
    "TELAT": "Pelanggan ini punya tagihan telat {hari} hari. Tunggu pembayarannya dicatat, atau minta Finance memberi izin kredit untuk pesanan ini.",
    "LEWAT_PLAFON": "Batas kredit pelanggan ini terlampaui. Tunggu pembayarannya dicatat, atau minta Finance memberi izin kredit untuk pesanan ini.",
    "BLOKIR_MANUAL": "Pelanggan ini sedang diblokir. Minta Finance atau Manajer membuka blokirnya di Meja Kredit.",
    KREDIT: "Pesanan ini ditahan kredit. Minta Finance memeriksanya di Meja Kredit.",
    BATAL: "Pesanan ini sedang diajukan batal atau tutup sisa. Barangnya disiapkan bila permintaannya ditolak atau ditarik.",
    PERSETUJUAN: "Pesanan ini masih menunggu keputusan persetujuan. Barangnya disiapkan begitu disetujui."}


class BelumAdaBarang(HTTPException):
    """409: semua barangnya masih Pending, jadi belum ada yang bisa diambil gudang. Ditangkap "Periksa & lepas" (bukan galat): pesanannya
    dilepas sendiri begitu barangnya ditahan."""

    def __init__(self, order: Dict[str, Any]) -> None:
        super().__init__(status_code=409, detail=(
            f"Barang pesanan {order.get('number') or 'ini'} belum ada yang ditahan, jadi belum bisa dilepas ke gudang. Tunggu barangnya "
            "datang, atau tekan Pesan ulang barangnya di rincian pesanan."))


class Tertahan(HTTPException):
    """409 berisi sebab dan jalannya. `sebab` = daftar kode (`bayar`, `kredit`, `contoh`, `batal`, `persetujuan`)."""

    def __init__(self, sebab: List[str], pesan: str) -> None:
        super().__init__(status_code=409, detail=pesan)
        self.sebab = sebab


# ── penilaian ───────────────────────────────────────────────────────────────────────────────────────────────────────
def putusan(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """PP-28 — keputusan orang dalam yang belum memperbolehkan pesanan ini ke gudang. Persetujuannya dinilai selama pesanannya belum
    masuk gudang; sesudah itu perubahan nilainya punya persetujuannya sendiri."""
    from services import so_approvals
    from services.fulfillment_status import PRE_FULFILL
    from services.so_cancel_service import MESSAGE_HELD
    out = []
    if (order.get("cancel_request") or {}).get("status") == "pending":
        out.append({"kode": BATAL, "pesan": MESSAGE_HELD, "order": order})
    if order.get("status") in PRE_FULFILL and not so_approvals.all_approved(order):
        ditolak = so_approvals.summarize(order)["has_rejected"]
        out.append({"kode": PERSETUJUAN, "order": order, "pesan": (
            f"Pesanan {order.get('number') or ''} belum bisa dilepas ke gudang: " + (
                "ada permintaan persetujuan yang ditolak. Ajukan ulang atau lanjut harga normal di rincian pesanan." if ditolak
                else "masih ada persetujuan yang belum diputus. Putuskan di Pusat Persetujuan."))})
    return out


def barang_ada(order: Dict[str, Any]) -> bool:
    """Ada yang bisa diambil gudang, atau barangnya tidak sedang ditunggu (pesanan lama tanpa catatan pembagian, contoh, barang antar-PT)."""
    from services.fulfillment_status import open_backorder_qty
    return bool(order.get("order_type") == "sample" or any(float(a.get("quantity") or 0) > 0.01 for a in order.get("allocations") or [])
                or any(i.get("is_sample") or float(i.get("intercompany_pending_qty") or 0) > 0.01 for i in order.get("items") or [])
                or open_backorder_qty(order) <= 0.01)


async def periksa(order: Optional[Dict[str, Any]], titik: str, actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """`[]` = boleh. Selain itu `[{kode, pesan, order}]`; yang gagal di gerbang kredit sekaligus ditandai `credit_hold`."""
    from services import credit_gate as cg
    from services import dispatch_payment_gate as dpg
    if not order:
        return []
    contoh = order.get("order_type") == "sample"
    if contoh and order.get("sample_billing") == "paid" and order.get("sample_payment_status") != "approved" and (
            titik == cg.LEPAS_GUDANG or order.get("sample_payment_status") == "reapproval_required"):
        return [{"kode": CONTOH, "order": order, "pesan": (
            "Sample tertahan: tagihan berubah melewati toleransi sesudah dipotong — menunggu persetujuan ulang pembayaran oleh "
            "Finance/Admin Sample (Meja Sample)." if order.get("sample_payment_status") == "reapproval_required" else
            f"{order.get('number')} sample berbayar — pembayaran belum disetujui Finance/Admin Sample.")}]
    out = putusan(order) if titik == cg.LEPAS_GUDANG else []
    if contoh and titik == cg.LEPAS_GUDANG:
        return out
    st = await dpg.evaluate(order)
    if st["blocked"]:
        out.append({"kode": BAYAR, "pesan": st["message"], "order": order, "st": st})
    ditahan = await cg.tertahan(order, titik, actor)
    if ditahan:
        out.append({"kode": KREDIT, "pesan": cg.pesan_ditahan(ditahan), "order": ditahan})
    return out


async def _muat(order_id: str) -> Dict[str, Any]:
    return await db.sales_orders.find_one({"id": order_id or "-"}, {"_id": 0}) or {}


def _kode_kredit(order: Dict[str, Any]) -> tuple:
    alasan = (order.get("credit_hold_info") or {}).get("reasons") or []
    r = next((x for x in alasan if x.get("code") in KALIMAT), {})
    kode = r.get("code") or KREDIT
    return (kode, int(r.get("hari") or 0)) if kode != "TELAT" or r.get("hari") else (KREDIT, 0)


def sebab_kredit(order: Dict[str, Any]) -> str:
    """Kata sebabnya di tengah kalimat: "pelanggan menunggak", mengikuti alasan yang tersimpan di pesanannya."""
    kode = [r.get("code") for r in (order.get("credit_hold_info") or {}).get("reasons") or [] if r.get("code") in KALIMAT]
    return " dan ".join(JUDUL[k][0].lower() + JUDUL[k][1:] for k in kode) or "menunggu izin kredit"


def untuk_gudang(order: Dict[str, Any], sebab: Iterable[str], st: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """`{judul, kalimat}` tanpa angka uang. `st` = hasil `dispatch_payment_gate.evaluate`: uang yang sudah diserahkan tetapi belum dihitung (belum
    cocok dengan mutasi bank, giro belum cair, tunai masih di sales) disebut, supaya orangnya tahu yang ditunggu."""
    from services.dispatch_payment_gate import sebab_tanpa_angka
    judul, kalimat = [], []
    for s in sebab:
        kode, hari = _kode_kredit(order) if s == KREDIT else (s, 0)
        judul.append(JUDUL[kode])
        uang = sebab_tanpa_angka(st) if s == BAYAR and st else ""
        kalimat.append(f"Pembayaran pesanan ini belum bisa dihitung: {uang}. Minta Finance menyelesaikannya, atau memberi izin kirim tanpa lunas." if uang else KALIMAT[kode].format(hari=hari))
    return {"judul": ". ".join(judul), "kalimat": " ".join(kalimat)}


# ── sebelum tugas gudang lahir ──────────────────────────────────────────────────────────────────────────────────────
async def pastikan_lepas(order_id: str, dari: List[str], actor: Dict[str, Any]) -> None:
    """Dipanggil di dalam kunci pesanan, tepat sebelum pesanannya masuk gudang."""
    from services import pay_hold_service as phs
    from services.credit_gate import LEPAS_GUDANG
    order = await _muat(order_id)
    if order.get("status") not in dari:   # transisinya yang menolak, dengan kalimatnya sendiri
        return
    sebab = {s["kode"]: s for s in await periksa(order, LEPAS_GUDANG, actor)}
    if BATAL in sebab:   # ditangkap "Periksa & lepas": ditunda sampai permintaannya diputus
        from services.so_cancel_service import DiajukanBatal
        raise DiajukanBatal()
    if PERSETUJUAN in sebab:
        raise Tertahan(list(sebab), sebab[PERSETUJUAN]["pesan"])
    if not barang_ada(order):
        raise BelumAdaBarang(order)
    if not sebab:
        return
    if BAYAR in sebab:
        await phs.start(order, actor)
    if set(sebab) == {BAYAR}:
        raise phs.MenungguBayar()
    raise Tertahan(list(sebab), (sebab.get(CONTOH) or sebab[KREDIT])["pesan"])


async def belum_boleh(order: Dict[str, Any], actor_name: str) -> List[Dict[str, Any]]:
    """Barang tambahan pesanan yang sudah di gudang: sebabnya belum boleh disiapkan, `[]` = boleh."""
    from services.credit_gate import LEPAS_GUDANG
    return await periksa(order, LEPAS_GUDANG, {"id": "", "name": actor_name})


async def tahan_tugas(order: Dict[str, Any], alokasi: Iterable[str], actor_name: str) -> bool:
    """Tugas susulan pesanan yang sudah di gudang: True = belum boleh lahir (pesanannya ditandai), False = boleh."""
    sebab = await belum_boleh(order, actor_name)
    if sebab:
        await tandai(order["id"], [s["kode"] for s in sebab], alokasi)
    return bool(sebab)


async def pastikan_tugas(order: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """409 beserta jalannya, tanpa angka uang: yang menekan orang gudang."""
    from services.credit_gate import LEPAS_GUDANG
    sebab = await periksa(order, LEPAS_GUDANG, actor)
    if not sebab:
        return
    kode = [s["kode"] for s in sebab]
    await tandai(order["id"], kode, [])
    g = untuk_gudang(sebab[-1]["order"], kode, next((s["st"] for s in sebab if s.get("st")), None))   # yang terakhir: tanda kreditnya, bila ada, sudah tertulis di sana
    raise Tertahan(kode, f"Tugas ambil {order.get('number') or ''} belum bisa dibuat. {g['kalimat']}".replace("  ", " "))


async def tandai(order_id: str, sebab: List[str], alokasi: Iterable[str], lengkap: bool = True) -> None:
    """Barangnya sudah dipesan, tugas gudangnya menunggu syarat bayar. `lengkap=False` = penandanya ditulis lebih dulu dan masih ada
    langkah sesudahnya (pesanan khusus); yang terputus di antaranya diulang `sapu`."""
    now, ids = now_iso(), sorted({a for a in alokasi if a})
    hidup = {"id": order_id, **HIDUP}
    if not (await db.sales_orders.update_one({**hidup, TERTAHAN: None}, {"$set": {
            TERTAHAN: {"sejak": now, "sebab": sebab, "alokasi": ids, "lengkap": lengkap}, "updated_at": now}})).modified_count:
        await db.sales_orders.update_one({**hidup, TERTAHAN: {"$ne": None}}, {
            "$set": {f"{TERTAHAN}.sebab": sebab, f"{TERTAHAN}.lengkap": lengkap}, "$addToSet": {f"{TERTAHAN}.alokasi": {"$each": ids}}})
    await _segarkan(order_id)


async def penahanan_lengkap(order_id: str) -> None:
    """Langkah sesudah penandanya sudah semua (`tandai(..., lengkap=False)`). Uang atau izin yang masuk di antaranya belum melihat pesanan
    ini tertahan, jadi dinilai sekali lagi sekarang."""
    if (await db.sales_orders.update_one({"id": order_id, TERTAHAN: {"$ne": None}}, {"$set": {f"{TERTAHAN}.lengkap": True}})).matched_count:
        await nilai_ulang(await _muat(order_id))


def berakhir(order: Dict[str, Any]) -> bool:
    """Tidak ada lagi barang pesanan ini yang akan disiapkan: pasangan `HIDUP`."""
    return order.get("status") in MATI or bool(order.get("closed_short"))


async def cabut_bila_berakhir(saring: Dict[str, Any], ubah: Dict[str, Any]) -> Dict[str, Any]:
    """Isi tulisan pesanan, ditambah pencabutan semua tanda tahannya bila tulisan itu mengakhiri pesanannya (dibatalkan, kedaluwarsa, sisanya
    ditutup, selesai). Dipanggil `alokasi_pesanan.simpan_pesanan`, pintu semua akhir itu: satu tulisan, jadi tidak ada tanda yang tertinggal.
    PP-28 — yang belum berakhir: batas tahannya ikut (`_batas_ikut`)."""
    isi = ubah.get("$set") or {}
    if not berakhir(isi):
        return await _batas_ikut(saring, ubah)
    so = await db.sales_orders.find_one(saring, {"_id": 0, "credit_hold": 1, "credit_hold_info": 1, TERTAHAN: 1, LANJUT: 1}) or {}
    cabut = {k: "" for k in (TERTAHAN, LANJUT) if so.get(k) is not None}
    out = {**ubah, **({"$unset": {**(ubah.get("$unset") or {}), **cabut}} if cabut else {})}
    if so.get("credit_hold"):
        riwayat = {**(so.get("credit_hold_info") or {}), "released_at": now_iso(), "released_by": "Sistem", "release_reason": "Pesanannya berakhir",
                   "release_result": "", "override_id": ""}
        out["$set"] = {**isi, "credit_hold": False, "credit_hold_info": None}
        out["$push"] = {**(ubah.get("$push") or {}), "credit_hold_history": riwayat}
    return out


def khusus_siap(order: Dict[str, Any]) -> bool:
    """Pesanan khusus yang barangnya sudah pernah datang dan siap diturunkan, lalu rollnya dilepas orang: begitu ditahan lagi, jalurnya sama
    dengan saat barangnya datang (pesanan khusus tidak menunggu "Periksa & lepas")."""
    return bool(order.get("source_special_order_id")) and any(e.get("siap") for e in order.get("reservation_releases") or [])


def _dilepas_orang(order: Dict[str, Any]) -> bool:
    """Masih ada barang yang rollnya dilepas orang dan belum ditahan atau dipesan lagi."""
    return any(b.get("stok_sejak") and b.get("status") != "fulfilled" and float(b.get("backorder_qty") or 0) > 0.01 for b in order.get("backorders") or [])


#: Selama ini penyapu membiarkan orang memilih barang berikutnya sesudah barang pertama pesanannya ditahan lagi (menit).
MEMILIH_MENIT = 10


def _sedang_dipilih(order: Dict[str, Any]) -> bool:
    """Baru sebagian barang yang dilepas sudah ditahan lagi, dan belum lama: menurunkannya sekarang mengirim pesanan setengah tanpa disengaja."""
    sejak = str((order.get(LANJUT) or {}).get("sejak") or "")
    return bool(sejak) and _dilepas_orang(order) and sejak > (datetime.now(timezone.utc) - timedelta(minutes=MEMILIH_MENIT)).isoformat()


def _tinggal_barangnya(order: Dict[str, Any]) -> bool:
    """Sudah boleh turun sendiri begitu barangnya ada: disetujui, sudah diperiksa Admin Sales, atau pesanan khusus yang siap."""
    rel = order.get("release") or {}
    return order.get("status") == "approved" or khusus_siap(order) or bool(rel.get("requested") and not rel.get("hold"))


_KOLOM_BATAS = {"_id": 0, "id": 1, "status": 1, "entity_id": 1, "order_type": 1, "pending_approvals": 1, "pay_hold": 1, "reservation_expires_at": 1,
                "allocations.quantity": 1, "backorders": 1, "source_special_order_id": 1, "release": 1, "reservation_releases.siap": 1,
                "created_at": 1, "tahan_ke": 1, "tahan_sejak": 1, "status_history.stage": 1, "status_history.status": 1, "status_history.timestamp": 1}


async def _batas_ikut(saring: Dict[str, Any], ubah: Dict[str, Any]) -> Dict[str, Any]:
    """PP-28 — batas waktu yang berganti karena tulisan ini, di tulisan yang sama. Yang menentukan HASIL AKHIRNYA (pesanannya memegang roll
    atau tidak), bukan pintu atau bentuk tulisannya: barang datang, pesan ulang, Ganti roll, Rencana pemenuhan, dan koreksi pesanan sama.
      * barangnya mulai ditahan (pesanan Pending terisi, draf dihidupkan), atau mulai dan selesai menunggu manajer: `masa_tahan.ubahan`;
      * pesanan yang tidak memegang apa pun lalu memegang roll: batas bayarnya mulai sekarang, dan lepas otomatisnya diteruskan sesaat
        sesudahnya (tandanya `lepas_lanjut`, jadi server yang mati di antaranya diteruskan `sapu`). Selagi masih ada barang lain yang dilepas
        dan belum dipilih lagi, orangnya dibiarkan memilih: yang meneruskan barang terakhirnya, atau `sapu` sesudah `MEMILIH_MENIT`."""
    from services import masa_tahan
    isi, tambah = ubah.get("$set") or {}, (ubah.get("$push") or {}).get("allocations")
    if not (tambah is not None or "allocations" in isi or isi.get("status") in masa_tahan.BERBATAS or ("pending_approvals" in isi and "status" not in isi)):
        return ubah
    lama = await db.sales_orders.find_one(saring, _KOLOM_BATAS)
    if not lama:
        return ubah
    tambah = tambah.get("$each", [tambah]) if isinstance(tambah, dict) else tambah or []
    baru = {**lama, **isi, "allocations": [*(isi.get("allocations", lama.get("allocations")) or []), *tambah]}
    ikut: Dict[str, Any] = await masa_tahan.ubahan(lama, baru)
    pegang, mulai = masa_tahan.memegang(baru["allocations"]), False
    if pegang and not masa_tahan.memegang(lama.get("allocations")):
        mulai = True
        ikut.update(masa_tahan.hitung_lagi(lama))
        if (lama.get("pay_hold") or {}).get("since") and not lama["pay_hold"].get("due_at") and not lama.get("source_special_order_id"):
            from services.pay_hold_service import due_at
            ikut["pay_hold.due_at"] = (await due_at(lama.get("entity_id"))).isoformat()
    if pegang and (mulai or _dilepas_orang(lama) and not _dilepas_orang(baru)) and _tinggal_barangnya(baru):
        ikut.update(tanda_lanjut("barangnya sudah ditahan"))
        if not _dilepas_orang(baru):
            menyusul(lambda oid: lanjutkan_aman(oid, SISTEM, "barangnya sudah ditahan"), [lama["id"]])
    return {**ubah, "$set": {**isi, **ikut}} if ikut else ubah


async def _segarkan(order_id: str) -> None:
    from services.credit_gate import _segarkan_tahap
    await _segarkan_tahap(order_id)


async def bereskan(order_id: str) -> None:
    """Tugasnya sudah lahir: tandanya dicabut."""
    res = await db.sales_orders.update_one({"id": order_id, "$or": [{TERTAHAN: {"$ne": None}}, {LANJUT: {"$ne": None}}]},
                                           {"$unset": {TERTAHAN: "", LANJUT: ""}})
    if res.modified_count:
        await _segarkan(order_id)


# ── yang boleh menyusul di latar ────────────────────────────────────────────────────────────────────────────────────
#: Sekali uang masuk atau izin diputus: sebanyak ini pesanan (tertua dulu) turun sebelum dijawab, sisanya menyusul di latar.
LANGSUNG = 3
#: Jeda sebelum yang di latar mulai (detik): jawabannya terkirim dulu, tidak berebut dengannya.
JEDA_LATAR = 1.0
LATAR: Set[asyncio.Task] = set()


def menyusul(kerja: Callable[[str], Awaitable[Any]], order_ids: List[str]) -> None:
    """`kerja(pesanan)` satu per satu di latar, di luar konteks permintaannya (kunci dan pelakunya sudah bukan miliknya). Server mati sebelum
    selesai: pesanannya masih bertanda, jadi diteruskan `sapu`."""
    async def jalan() -> None:
        from services import pegangan
        await asyncio.sleep(JEDA_LATAR)
        for oid in order_ids:
            try:
                with pegangan.lingkup():
                    await kerja(oid)
            except Exception as exc:  # noqa: BLE001 — satu pesanan tidak menahan yang lain; `sapu` mengulang
                logger.warning("[C5] %s belum turun di latar, diulang penyapu: %s", oid, getattr(exc, "detail", exc))
    if order_ids:
        t = asyncio.get_running_loop().create_task(jalan(), context=contextvars.Context())
        LATAR.add(t)
        t.add_done_callback(LATAR.discard)


# ── sebelum surat jalan terbit ──────────────────────────────────────────────────────────────────────────────────────
async def pastikan_kirim(order_id: Optional[str]) -> None:
    """Dipanggil sebelum surat jalan disusun dan sekali lagi di dalam kunci pesanannya: kwitansi yang dibatalkan atau izin yang dicabut di
    antaranya tetap menahan barangnya."""
    from services.credit_gate import SURAT_JALAN
    if not order_id:
        return
    order = await _muat(order_id)
    sebab = await periksa(order, SURAT_JALAN)
    if not sebab:
        return
    kode = [s["kode"] for s in sebab]
    if kode[0] == CONTOH:
        raise Tertahan(kode, sebab[0]["pesan"])
    # kalimatnya sama dengan yang tampil di Siap dimuat; rincian pembayarannya dibaca di pesanannya
    kalimat = untuk_gudang(sebab[-1]["order"], kode, next((s["st"] for s in sebab if s.get("st")), None))["kalimat"]
    raise Tertahan(kode, kalimat if kode[0] != KREDIT else f"Pesanan {order.get('number') or order['id']} ditahan kredit. {kalimat}")


# ── begitu syaratnya terpenuhi ──────────────────────────────────────────────────────────────────────────────────────
def tanda_lanjut(sebab: str) -> Dict[str, Any]:
    """Isi `$set` tulisan yang membuka tahanannya."""
    return {LANJUT: {"sejak": now_iso(), "sebab": sebab}}


def tertunda(order: Optional[Dict[str, Any]]) -> bool:
    return bool((order or {}).get(TERTAHAN))


async def lanjutkan(order_id: str, actor: Optional[Dict[str, Any]], why: str) -> bool:
    """Tugas yang menunggu syarat bayar turun sekarang. Aman diulang dan aman bersamaan: pintu yang membuat tugasnya berkunci dan hanya
    membuat yang belum ada. → True bila ada yang turun oleh panggilan ini."""
    from services import so_release_service as rel
    from services.fulfillment_status import PRE_FULFILL, lahirkan_tugas
    so = await _muat(order_id)
    if not so or berakhir(so):
        await bereskan(order_id)
        return False
    pelaku = actor or SISTEM
    khusus = so["status"] in PRE_FULFILL and khusus_siap(so) and bool(so.get("allocations"))
    if not so.get(TERTAHAN) and not khusus:   # belum masuk gudang: jalur lepas otomatis yang sama dengan sesudah ACC
        turun = rel.dilepas(await rel.auto_release(order_id, pelaku, why=why))
        kini = await _muat(order_id)
        if turun or not rel.tinggal_lepas(kini):   # menunggu orang (Admin Sales, Manajer) atau syarat lain: punya pemicunya sendiri
            await db.sales_orders.update_one({"id": order_id}, {"$unset": {LANJUT: ""}})
        return turun
    try:
        if so["status"] in PRE_FULFILL:   # pesanan khusus: barangnya sudah dipesan, pesanannya belum masuk gudang
            from services.special_order_phase2 import lanjut_kirim
            if so["status"] == "approved":   # PP-28 — server mati sesudah disetujui, sebelum roll dan saldonya mengikuti
                from services.roll_service import set_order_rolls_status
                await set_order_rolls_status(order_id, "committed")
            turun = await lanjut_kirim(so)
            if not turun:   # tertahan lagi: yang membuka sebabnya yang meneruskan
                await db.sales_orders.update_one({"id": order_id}, {"$unset": {LANJUT: ""}})
            return turun
        return bool(await lahirkan_tugas(order_id, pelaku))
    except Tertahan:           # syarat yang lain masih menahan
        await db.sales_orders.update_one({"id": order_id}, {"$unset": {LANJUT: ""}})
        return False


async def lanjutkan_aman(order_id: str, actor: Optional[Dict[str, Any]], why: str) -> bool:
    """Untuk kait uang masuk dan putusan izin: tidak pernah menggagalkan keduanya. Yang gagal di sini diulang `sapu`."""
    try:
        return await lanjutkan(order_id, actor, why)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[C5] tugas gudang %s sesudah %s belum turun: %s", order_id, why, getattr(exc, "detail", exc))
        return False


async def nilai_ulang(so: Dict[str, Any]) -> bool:
    """Satu pesanan yang tertahan atau terputus: masih tertahan = hanya dibaca; sudah boleh = tugasnya turun. → True bila turun atau lepas."""
    from services import credit_gate as cg
    from services import pay_hold_service as phs
    from services.fulfillment_status import PRE_FULFILL
    if so.get(TERTAHAN) and putusan(so):   # menunggu keputusan orang dalam: yang memutusnya yang meneruskan
        return False
    if so.get(TERTAHAN) and so["status"] in PRE_FULFILL and (so["status"] != "approved" or not so[TERTAHAN].get("lengkap")):
        return await lanjutkan_aman(so["id"], SISTEM, "meneruskan yang terputus selagi menahannya")
    if so.get("credit_hold"):
        res = await cg.evaluate(customer_id=so.get("customer_id", ""), entity_id=so.get("entity_id", ""), checkpoint=cg.PERIKSA_ULANG, order=so)
        return res["result"] in (cg.LOLOS, cg.PERINGATAN) and bool((await cg.recheck_order(so, SISTEM, "Syarat kreditnya sudah terpenuhi"))["released"])
    if phs.ditahan(so):
        return bool(await phs.clear_if_paid(so["id"], SISTEM, why="syarat bayarnya sudah terpenuhi"))
    return await lanjutkan_aman(so["id"], SISTEM, "syarat bayarnya terpenuhi")


async def sapu() -> int:
    """Penyapu berkala (`niat.sapu`): pesanan yang syaratnya sudah terpenuhi tetapi tugasnya belum turun, karena servernya mati di antaranya
    atau syaratnya berubah tanpa kabar. Yang masih tertahan hanya dibaca. → yang turun."""
    from services import lepas_reservasi
    n = 0
    try:
        n += await lepas_reservasi.teruskan_pesan_ulang()   # PP-28 — "Pesan ulang barangnya" yang servernya mati sebelum barangnya dibagikan
    except Exception as exc:  # noqa: BLE001 — dicoba lagi putaran berikutnya
        logger.warning("[PP-28] pesan ulang belum bisa diteruskan: %s", getattr(exc, "detail", exc))
    q = {**BISA_KIRIM, "$or": [{LANJUT: {"$ne": None}}, {TERTAHAN: {"$ne": None}}, {"credit_hold": True},
                               {"status": "approved", "pay_hold": {"$ne": None}}]}
    for so in await db.sales_orders.find(q, {"_id": 0}).to_list(None):
        if _sedang_dipilih(so):
            continue
        try:
            n += await nilai_ulang(so)
        except Exception as exc:  # noqa: BLE001 — satu pesanan tidak menahan yang lain; dicoba lagi putaran berikutnya
            logger.warning("[C5] penyapu: %s belum bisa dinilai: %s", so.get("number") or so.get("id"), getattr(exc, "detail", exc))
    return n


# ── yang dilihat gudang ─────────────────────────────────────────────────────────────────────────────────────────────
async def tanda_kirim(order_ids: Iterable[str], holds: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """`{pesanan: {label, judul, kalimat, sebagian, bayar}}` untuk pesanan yang surat jalannya sedang ditahan; `sebagian` = ada tugasnya
    yang belum turun, `holds` = `dispatch_payment_gate.holds_for_orders` bila pemanggil sudah menghitungnya. Baca saja: pelanggan yang
    baru menunggak diketahui saat dilepas atau saat hendak dikirim."""
    from services import dispatch_payment_gate as dpg
    ids = [i for i in dict.fromkeys(order_ids) if i]
    cache: Dict = {}
    out: Dict[str, Dict[str, Any]] = {}
    async for o in db.sales_orders.find({"id": {"$in": ids}}, {**dpg.PROJ, "credit_hold": 1, "credit_hold_info": 1, TERTAHAN: 1}):
        st = (holds or {}).get(o["id"]) or await dpg.evaluate(o, cache)
        sebab = ([BAYAR] if st["blocked"] else []) + ([KREDIT] if o.get("credit_hold") else [])
        if sebab:
            g = untuk_gudang(o, sebab, st)
            out[o["id"]] = {**g, "label": LENCANA[_kode_kredit(o)[0] if sebab[0] == KREDIT else sebab[0]], "sebagian": bool(o.get(TERTAHAN)), "bayar": st["blocked"]}
    return out


async def catatan_meja(order_ids: Iterable[str]) -> Dict[str, Dict[str, str]]:
    """`{pesanan: {lencana, catatan}}` untuk baris meja gudang: "tertahan bayar CBD" (F-10) atau sebab kreditnya, tanpa angka uang."""
    from services import dispatch_payment_gate as dpg
    ids = list(order_ids)
    holds = await dpg.holds_for_orders(ids)
    out = {}
    for oid, t in (await tanda_kirim(ids, holds)).items():
        out[oid] = {"lencana": "tertahan bayar", "catatan": f"tertahan bayar {holds[oid]['term_code'] or 'termin'}"} if t["bayar"] else {
            "lencana": "ditahan kredit", "catatan": f"ditahan: {t['judul'].lower()}"}
    return out


async def belum_turun(saring: Dict[str, Any], gudang: Optional[List[str]]) -> List[Dict[str, Any]]:
    """Pesanan yang barangnya sudah dipesan di gudang tetapi tugas ambilnya menunggu syarat bayar. `gudang` = gudang pembacanya."""
    from services.muat_data import produk_untuk
    rows = await db.sales_orders.find({**saring, TERTAHAN: {"$ne": None}, **HIDUP}, {
        "_id": 0, "id": 1, "number": 1, "customer_name": 1, "entity_id": 1, "allocations": 1, TERTAHAN: 1, "credit_hold_info": 1,
        "source_special_order_id": 1}).sort([("created_at", 1), ("id", 1)]).to_list(None)
    punya: Dict[str, set] = {}
    async for t in db.wms_tasks.find({"order_id": {"$in": [o["id"] for o in rows]}, "flow_type": "outbound"}, {"_id": 0, "order_id": 1, "allocation_id": 1}):
        punya.setdefault(t["order_id"], set()).add(t.get("allocation_id"))
    per = {}
    for o in rows:
        dipilih = set(o[TERTAHAN].get("alokasi") or [])
        per[o["id"]] = [a for a in o.get("allocations") or [] if (a.get("id") in dipilih or a.get("id") not in punya.get(o["id"], set()))
                        and (gudang is None or a.get("warehouse_id") in gudang)]
    produk = await produk_untuk(a.get("product_id") for v in per.values() for a in v)
    out = []
    for o in rows:
        barang: Dict[tuple, float] = {}
        for a in per[o["id"]]:
            p = produk.get(a.get("product_id")) or {}
            k = (p.get("name") or a.get("product_name") or "Barang", p.get("base_unit") or "", a.get("warehouse_name") or "")
            barang[k] = round(barang.get(k, 0.0) + float(a.get("quantity") or 0), 2)
        if barang:
            out.append({"order_id": o["id"], "order_number": o.get("number", ""), "customer_name": o.get("customer_name", ""), "entity_id": o.get("entity_id", ""),
                        "khusus": bool(o.get("source_special_order_id")), "sejak": o[TERTAHAN].get("sejak", ""), **untuk_gudang(o, o[TERTAHAN].get("sebab") or [BAYAR]),
                        "barang": [{"nama": n, "jumlah": q, "satuan": u, "gudang": w} for (n, u, w), q in barang.items()]})
    return out
