"""G4-B — kabar saat barang retur berpindah: hanya ketika keadaannya berubah, dan hanya kepada yang menunggu atau harus
bertindak.

  dibawa sopir/ekspedisi  → sales pemilik pesanan (menunggu); gudang tujuan bila tujuannya sudah diketahui (harus menerima)
  berangkat antar gudang  → gudang tujuan (harus memindai) dan sales pemilik pesanan
  tiba di gudang          → sales pemilik pesanan
  tidak terambil          → pengatur pengiriman (harus menjadwalkan ulang); salesnya sudah dikabari `jemput_niat`
  ditolak, terjadwal      → sopirnya (tidak jadi menjemput)
  ditolak, di truk        → sopirnya (harus mengembalikan ke pelanggan atau menyerahkan ke gudang)
  disetujui, dijemput     → pengatur pengiriman (harus menjadwalkan)
  kembali / hilang        → sales pemilik pesanan
  selesai diperiksa       → pemutus tujuan barang (harus memutuskan) dan sales pemilik pesanan
  semua barang diputus    → sales pemilik pesanan
  ditolak, truk sudah jalan → yang mencatat jurnal ongkirnya (harus memutus dibayar atau dibatalkan)
  retur ke pemasok        → pembuatnya; gudangnya bila barangnya harus diterima kembali

Yang melakukan langkahnya tidak dikabari. Satu retur, satu tahap, satu tempat = satu kabar per orang, walau rollnya dipindai
satu per satu; jumlah roll di kabar "tiba" ikut diperbarui. Giliran saat STATUS retur berubah tetap milik `turn_notification_service`, tugas "Periksa barang retur" milik
`tugas_otomatis`; keduanya tidak diulang di sini. Gagal memberi kabar tidak membatalkan langkahnya.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import notification_service as ns
from services import posisi_retur as pr
from services.lingkup_gudang import bekerja_per_gudang
from services.notification_audience import resolve_recipients
from services.pdf_resolvers import fmt_date

logger = logging.getLogger(__name__)

JENIS = "posisi_retur"
LAYAR = {pr.JUAL: "returns", pr.BELI: "purchase-returns"}


async def _sales(ret: Dict[str, Any]) -> List[str]:
    """Sales pemilik pesanan asal (semua anggota timnya) dan pembuat returnya."""
    so = await db.sales_orders.find_one({"id": ret.get("order_id") or "__none__"},
                                        {"_id": 0, "sales_team": 1, "sales_id": 1, "created_by": 1}) or {}
    ids = {str(m.get("sales_id") or "") for m in so.get("sales_team") or []} | {str(so.get(k) or "") for k in ("sales_id", "created_by")}
    return sorted((ids | {str(ret.get("created_by_id") or "")}) - {""})


async def _akun(nama: str) -> List[str]:
    """Akun bernama ini (jejak pindai menyimpan nama pelakunya)."""
    return [u["id"] async for u in db.users.find({"name": nama}, {"_id": 0, "id": 1})] if nama else []


async def _petugas(ret: Dict[str, Any], izin: Tuple[str, str], gudang: str) -> List[str]:
    """Petugas gudang ini yang memegang izinnya. Pemegang izin yang tidak bekerja per gudang (mis. Finance) hanya dikabari bila
    gudangnya belum punya petugas."""
    orang = await resolve_recipients(permission=izin, entity_id=ret.get("entity_id"), kerja_gudang=True, warehouse_id=gudang)
    return [u["id"] for u in [u for u in orang if bekerja_per_gudang(u)] or orang]


async def _kirim(jenis: str, ret: Dict[str, Any], tahap: str, judul: str, isi: str, *, kecuali: Iterable[str] = (), severity: str = "info",
                 **penerima: Any) -> None:
    await ns.create_addressed(entity_id=ret.get("entity_id"), notif_type=JENIS, title=judul, body=isi[:400], severity=severity,
                              link=LAYAR[jenis], ref=f"{ret['id']}:{tahap}", dedupe_scope="ever", exclude_users=tuple(kecuali), **penerima)


def _di_gudang(ret: Dict[str, Any], gudang: str) -> Tuple[int, int]:
    """(roll yang ditunggu, roll yang sudah tiba di gudang ini)."""
    rolls, lokasi = pr._rolls(ret), ret.get("roll_locations") or {}
    return len(rolls), sum(1 for r in rolls if (lokasi.get(r) or {}).get("stage") in ("received", "arrived") and lokasi[r].get("warehouse_id") == gudang)


def _tiba(posisi: Dict[str, Any]) -> str:
    return f" Kira-kira tiba {fmt_date(posisi['tiba']['tanggal'])}." if posisi.get("tiba") else ""


async def pindai(ret: Dict[str, Any], event: Dict[str, Any]) -> None:
    """Sesudah satu pindai tercatat (`return_journey_service.scan`). `ret` = dokumen sesudah pindai."""
    try:
        tahap, nomor, toko = event["stage"], ret.get("number", ""), ret.get("customer_name", "")
        roll = f"{len(event.get('roll_ids') or [])} roll"
        kecuali, sales = await _akun(event.get("by", "")), await _sales(ret)
        posisi = await pr.satu(pr.JUAL, ret)
        gudang = ""
        if tahap in ("picked_up", "handover"):
            h = event.get("holder") or {}
            siapa = pr.sebut_pengantar(h)
            kecuali.append(h.get("user_id") or "")
            kunci, judul = f"{tahap}:{siapa}", f"Barang retur {nomor} dibawa {siapa}"
            isi = f"{toko}: {roll}" + (f" ke {posisi['tujuan']}" if posisi["tujuan"] else "") + f".{_tiba(posisi)}"
            p = await db.perjalanan_kirim.find_one({"number": event.get("doc_ref") or "__none__"}, {"_id": 0, "warehouse_id": 1}) or {}
            gudang = p.get("warehouse_id") or ""
        elif tahap == "dispatched":
            gudang = event["to_warehouse_id"]
            kunci, judul = f"{tahap}:{gudang}", f"Barang retur {nomor} menuju {event['to_warehouse_name']}"
            isi = f"{toko}: {roll} dari {event['warehouse_name']}.{_tiba(posisi)}"
        elif tahap in ("received", "arrived"):
            kunci, judul = f"tiba:{event['warehouse_id']}", f"Barang retur {nomor} tiba di {event['warehouse_name']}"
            semua, ada = _di_gudang(ret, event["warehouse_id"])
            isi = f"{toko}: {ada} dari {semua} roll sudah diterima gudang." if ada < semua else f"{toko}: {ada} roll sudah diterima gudang."
            await db.notifications.update_many({"type": JENIS, "ref": {"$regex": f"^{re.escape(ret['id'])}:{re.escape(kunci)}#"}}, {"$set": {"body": isi}})
        elif tahap == "returned":
            kunci, judul, isi = tahap, f"Barang retur {nomor} dikembalikan ke pelanggan", f"{toko}: {roll}. {event.get('note', '')}".strip()
        elif tahap == "found":
            kunci, judul, isi = tahap, f"Barang retur {nomor} yang hilang sudah ketemu", f"{toko}: {roll}. {event.get('note', '')}".strip()
        else:
            kunci, judul, isi = tahap, f"Barang retur {nomor} hilang di perjalanan", f"{toko}: {roll}. {event.get('note', '')}".strip()
        if gudang:
            await _kirim(pr.JUAL, ret, f"{kunci}:gudang", judul, f"{isi} Pindai barangnya saat tiba.", kecuali=[*kecuali, *sales],
                         also_users=tuple(await _petugas(ret, ("wms", "scan"), gudang)), warehouse_id=gudang)
        await _kirim(pr.JUAL, ret, kunci, judul, isi, kecuali=kecuali, also_users=tuple(sales),
                     severity="warning" if tahap == "lost" else "info")
    except Exception as exc:  # noqa: BLE001 — pindainya sudah tercatat
        logger.warning("[kabar_retur] kabar pindai %s gagal: %s", ret.get("number"), exc)


async def perlu_dijemput(ret: Dict[str, Any], actor: Optional[Dict[str, Any]] = None, *, ulang: str = "") -> None:
    """Pengatur pengiriman harus menjadwalkan penjemputan; `ulang` = nomor perjalanan yang tidak berhasil mengambilnya."""
    plan = ret.get("return_plan") or {}
    if plan.get("cara") != "dijemput" and (ret.get("return_shipment") or {}).get("method") != "pickup_fleet":
        return
    kota = (plan.get("address") or {}).get("city") or ""
    try:
        await _kirim(pr.JUAL, ret, f"jemput:{ulang}" if ulang else "jemput",
                     f"Jadwalkan {'ulang ' if ulang else ''}jemput barang retur {ret.get('number', '')}",
                     f"{ret.get('customer_name', '')}" + (f", {kota}" if kota else "")
                     + (f". Diminta tanggal {fmt_date(plan['date'])}." if plan.get("date") else "."),
                     kecuali=[(actor or {}).get("id") or ""], permission=("logistics", "manage"), severity="warning" if ulang else "info")
    except Exception as exc:  # noqa: BLE001 — persetujuan / catatan sopirnya sudah tersimpan
        logger.warning("[kabar_retur] kabar jemput %s gagal: %s", ret.get("number"), exc)


async def tidak_dijemput(ret: Dict[str, Any], p: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Returnya ditolak selagi baru terjadwal: sopirnya tidak perlu lagi ke tokonya untuk barang ini."""
    await _sopir(ret, p, actor, f"batal_jemput:{p['id']}", f"Retur {ret.get('number', '')} tidak jadi dijemput",
                 f"{ret.get('customer_name', '')}: returnya ditolak. Barangnya sudah keluar dari perjalanan {p.get('number', '')}.")


async def kembalikan(ret: Dict[str, Any], p: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Returnya ditolak selagi barangnya di truk."""
    await _sopir(ret, p, actor, f"kembalikan:{p['id']}", f"Kembalikan barang retur {ret.get('number', '')}",
                 f"{ret.get('customer_name', '')}: returnya ditolak. Kembalikan barangnya ke pelanggan, atau serahkan dulu ke gudang.")


async def _sopir(ret: Dict[str, Any], p: Dict[str, Any], actor: Dict[str, Any], tahap: str, judul: str, isi: str) -> None:
    if not p.get("driver_user_id"):
        return
    try:
        await _kirim(pr.JUAL, ret, tahap, judul, isi, kecuali=[str(actor.get("id") or "")], also_users=(p["driver_user_id"],), severity="warning")
    except Exception as exc:  # noqa: BLE001 — penolakannya sudah tersimpan
        logger.warning("[kabar_retur] kabar sopir %s gagal: %s", ret.get("number"), exc)


async def tinjau_ongkir(ret: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Returnya ditolak sesudah truknya jalan: yang mencatat jurnal ongkir memutuskan ongkirnya dibayar atau dibatalkan."""
    try:
        await _kirim(pr.JUAL, ret, "tinjau_ongkir", f"Tinjau ongkir retur {ret.get('number', '')}", f"{ret.get('customer_name', '')}: {ret['logistics_costs']['tinjau']}",
                     kecuali=[str(actor.get("id") or "")], permission=("sales_return", "post_logistics"), severity="warning")
    except Exception as exc:  # noqa: BLE001 — penolakannya sudah tersimpan
        logger.warning("[kabar_retur] kabar ongkir %s gagal: %s", ret.get("number"), exc)


async def diperiksa(return_id: str, actor: Dict[str, Any]) -> None:
    """QC selesai memeriksa: pemutus barang retur harus memutuskan tujuannya, sales pemilik pesanan menunggu."""
    try:
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
        nomor, isi, saya = ret.get("number", ""), f"{ret.get('customer_name', '')}: hasil pemeriksaannya sudah ada.", str(actor.get("id") or "")
        sales = await _sales(ret)
        await _kirim(pr.JUAL, ret, "diperiksa:putus", f"Putuskan tujuan barang retur {nomor}", isi, kecuali=[saya, *sales],
                     permission=("sales_return", "treat_cutloss"))
        await _kirim(pr.JUAL, ret, "diperiksa", f"Barang retur {nomor} sudah diperiksa", isi, kecuali=[saya], also_users=tuple(sales))
    except Exception as exc:  # noqa: BLE001 — pemeriksaannya sudah tersimpan
        logger.warning("[kabar_retur] kabar pemeriksaan %s gagal: %s", return_id, exc)


async def selesai(return_id: str, actor: Dict[str, Any]) -> None:
    """Semua barang satu retur sudah diputus tujuannya: sales pemilik pesanan berhenti menunggu."""
    try:
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
        posisi = await pr.satu(pr.JUAL, ret)
        if posisi["kunci"] == "tuntas":
            await _kirim(pr.JUAL, ret, "selesai", f"Barang retur {ret.get('number', '')} selesai", f"{ret.get('customer_name', '')}: {posisi['teks']}.",
                         kecuali=[str(actor.get("id") or "")], also_users=tuple(await _sales(ret)))
    except Exception as exc:  # noqa: BLE001 — keputusannya sudah tersimpan
        logger.warning("[kabar_retur] kabar selesai %s gagal: %s", return_id, exc)


# Nama pemasoknya tidak ditulis: kabar ini juga sampai ke akun yang tidak boleh melihatnya (`services/nama_pemasok.py`).
_BELI = {"dikirim": "Retur {no} dikirim ke pemasok", "diterima": "Retur {no} diterima pemasok", "ditolak": "Retur {no} ditolak pemasok",
         "kembali": "Barang retur {no} kembali di gudang"}


async def beli(ret: Dict[str, Any], tahap: str, actor: Dict[str, Any]) -> None:
    """Retur ke pemasok berpindah: `dikirim` | `diterima` | `ditolak` | `kembali`."""
    try:
        posisi = await pr.satu(pr.BELI, ret)
        judul = _BELI[tahap].format(no=ret.get("number", ""))
        sisa = len(pr.menunggu_kembali(ret)) if tahap == "diterima" else 0
        g = await db.warehouses.find_one({"id": ret.get("warehouse_id") or "__none__"}, {"_id": 0, "name": 1}) or {}
        menunggu = len(pr.menunggu_kembali(ret))
        kembali = f"Sudah diterima {g.get('name') or 'gudang'}." + (f" {menunggu} roll lagi masih di pemasok." if menunggu else "")
        isi = {"dikirim": ("Diambil pemasok" if ret.get("ship_method") == "supplier_pickup" else posisi["pemegang"]) + f".{_tiba(posisi)}", "ditolak": f"{ret.get('supplier_reject_reason') or ''} Barangnya harus diterima kembali.".strip(),
               "diterima": f"{sisa} roll ditolak dan harus diterima kembali." if sisa else "Nota debitnya sudah terbit."}.get(tahap, kembali)
        nama = str(ret.get("supplier_name") or "").strip()
        isi = re.sub(re.escape(nama), "pemasok", isi, flags=re.I) if nama else isi      # alasan yang diketik orang bisa menyebutnya
        pembuat = [str(ret.get("created_by_id") or "")] if ret.get("created_by_id") else await _akun(ret.get("created_by", ""))
        saya = [str(actor.get("id") or "")]
        await _kirim(pr.BELI, ret, tahap, judul, isi, kecuali=saya, also_users=tuple(pembuat),
                     severity="warning" if tahap == "ditolak" or sisa else "info")
        if tahap == "ditolak" or sisa:
            await _kirim(pr.BELI, ret, f"{tahap}:gudang", judul, isi, kecuali=[*saya, *pembuat],
                         also_users=tuple(await _petugas(ret, ("purchase_return", "create"), ret.get("warehouse_id") or "")),
                         warehouse_id=ret.get("warehouse_id") or "", severity="warning")
    except Exception as exc:  # noqa: BLE001 — langkahnya sudah tersimpan
        logger.warning("[kabar_retur] kabar retur beli %s gagal: %s", ret.get("number"), exc)
