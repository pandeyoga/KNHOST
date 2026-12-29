"""PP-03 — roll di muatan ini belum bertag atau belum dicek muat, dan orang gudangnya tidak berwenang mengizinkannya: izinnya diminta.

Kabarnya untuk pemegang `wms.approve` di PT dan gudang itu, beserta daftar rollnya, dan izinnya bisa diberikan langsung dari notifikasinya.
Yang memberi izin tetap pintu yang sama (`loading_check_service.override`): alasan wajib, hanya untuk roll yang disebut, tercatat di audit.
Aturan tag dan gerbang RFID tidak berubah.

Permintaan terakhir tersimpan di pesanannya (`izin_muat_diminta.<gudang>.<kiriman>`), jadi terlihat dari HP lain dan hilang begitu izinnya
diberikan atau rollnya berganti."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk

IZIN = ("wms", "approve")
AKSI = "izin_muat"
SEKALI_SEBUT = 12


def rujukan(order_id: str, warehouse_id: str, rencana_id: str, perjalanan_id: str) -> str:
    """Isi `action_id` notifikasinya: muatan mana yang dimintakan izin, untuk tombol Beri izin di lonceng."""
    return ":".join((order_id, warehouse_id, rencana_id, perjalanan_id))


def diminta(order: Optional[Dict[str, Any]], warehouse_id: Optional[str], rencana_id: str) -> Optional[Dict[str, Any]]:
    """Permintaan yang masih menunggu untuk kiriman ini di gudang ini: `{pada, oleh, rolls: [{id, roll_no}], perjalanan_id, penerima}`."""
    return (((order or {}).get("izin_muat_diminta") or {}).get(warehouse_id or "") or {}).get(rencana_id or "") or None


def _sebut(nomor: List[str]) -> str:
    return ", ".join(nomor[:SEKALI_SEBUT]) + (f", dan {len(nomor) - SEKALI_SEBUT} lagi" if len(nomor) > SEKALI_SEBUT else "")


async def minta(order_id: str, warehouse_id: str, rencana_id: str, perjalanan_id: str, roll_ids: Iterable[str], actor: Dict[str, Any]) -> Dict[str, Any]:
    """→ permintaan yang tercatat. Ditekan lagi untuk roll yang sama = mengingatkan; yang belum dibaca tidak dikirim dua kali."""
    from services import loading_check_service as lcs
    from services import notification_service as notif
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    r = rk.satu(order, rencana_id) if order else None
    if not r:
        raise rk.galat("KIRIMAN_HILANG", "Kiriman ini sudah berubah. Muat ulang daftarnya.", 409)
    minta_ = set(roll_ids)
    rolls = [x for x in await lcs.roll_siap(order_id, warehouse_id, r["id"], so=order) if x["id"] in minta_]
    if not rolls or len(rolls) != len(minta_):
        raise rk.galat("DAFTAR_BERUBAH", "Daftar rollnya sudah berubah. Muat ulang, lalu minta izinnya lagi." if rolls or minta_ else "Centang dulu roll yang dimintakan izin.", 409)
    nomor = sorted(x.get("roll_no") or x["id"] for x in rolls)
    tanpa = await lcs.tanpa_label(rolls)
    gudang = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "name": 1}) or {}
    kunci = rujukan(order_id, warehouse_id, r["id"], perjalanan_id)
    kirim = await notif.create_addressed(
        permission=IZIN, exclude_users=(actor.get("id") or "",), entity_id=order.get("entity_id"), warehouse_id=warehouse_id, notif_type="izin_muat",
        title=f"Izin kirim diminta: {order.get('number', '')}",
        body=f"{actor.get('name', 'Petugas gudang')} di {gudang.get('name', 'gudang')} minta izin mengirim {len(rolls)} roll untuk {order.get('customer_name', '')} tanpa cek muat"
             + (f", {len(tanpa)} di antaranya belum bertag" if tanpa else "") + f": {_sebut(nomor)}.",
        severity="warning", link="wms-outbound", ref=f"{kunci}:izin:{len(rolls)}", action_type=AKSI, action_id=kunci, doc_type="sales_order", doc_id=order_id)
    lama = diminta(order, warehouse_id, r["id"]) or {}
    sama = {x["id"] for x in lama.get("rolls") or []} == minta_
    catat = {"pada": now_iso(), "oleh": actor.get("name", ""), "oleh_id": actor.get("id", ""), "perjalanan_id": perjalanan_id, "rolls": [{"id": x["id"], "roll_no": x.get("roll_no") or ""} for x in rolls],
             "penerima": len(kirim) or (lama.get("penerima", 0) if sama else 0)}
    await db.sales_orders.update_one({"id": order_id}, {"$set": {f"izin_muat_diminta.{warehouse_id}.{r['id']}": catat}})
    return catat


async def diberikan(order: Dict[str, Any], warehouse_id: Optional[str], rencana_id: str, roll_ids: Iterable[str], alasan: str, oleh: str) -> None:
    """Dipanggil begitu izinnya tercatat: permintaannya ditutup, tombol di lonceng orang lain padam, dan peminta diberi tahu."""
    from services import notification_service as notif
    m = diminta(order, warehouse_id, rencana_id)
    if not m:
        return
    boleh = set(roll_ids)
    n = sum(x["id"] in boleh for x in m["rolls"])
    if not n:
        return
    await db.sales_orders.update_one({"id": order["id"]}, {"$unset": {f"izin_muat_diminta.{warehouse_id}.{rencana_id}": ""}})
    await notif.resolve_action(AKSI, rujukan(order["id"], warehouse_id or "", rencana_id, m.get("perjalanan_id") or ""), outcome="diizinkan", actor=oleh)
    if m.get("oleh_id"):
        await notif.create_notification(
            notif_type="izin_muat_diberikan", title=f"Izin kirim diberikan: {order.get('number', '')}", body=f"{oleh} mengizinkan {n} roll dikirim: {alasan}. Buka muatannya, lalu tekan Kirim.",
            severity="info", link="wms-outbound", entity_id=order.get("entity_id"), recipient_role="", recipient_user=m["oleh_id"], ref=f"{order['id']}:izin_diberikan:{m['pada']}", doc_type="sales_order", doc_id=order["id"])


# ── ALUR-KIRIM: yang menahan bukan rollnya, tetapi bayarnya ─────────────────────────────────────────────────────────
#: pemutusnya sudah ada (`dispatch-payment-release` untuk CBD dan DP, izin kredit untuk yang menunggak); ini hanya mengabari orangnya
IZIN_BAYAR = {"bayar": ("order", "release_unpaid"), "kredit": ("credit_override", "approve")}


def bayar_diminta(order: Optional[Dict[str, Any]], warehouse_id: Optional[str], rencana_id: str) -> Optional[Dict[str, Any]]:
    """Permintaan izin bayar terakhir untuk kiriman ini: `{pada, oleh, penerima}`."""
    return (((order or {}).get("izin_bayar_diminta") or {}).get(warehouse_id or "") or {}).get(rencana_id or "") or None


async def minta_bayar(order_id: str, warehouse_id: str, rencana_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Barangnya sudah di tempat muat tetapi ditahan syarat bayar: pemegang wewenang pengecualiannya di PT itu dikabari. Isinya kalimat gudang
    (tanpa angka uang); yang memutuskan melihat angkanya di pesanannya."""
    from services import notification_service as notif
    from services import syarat_kirim
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    r = rk.satu(order, rencana_id) if order else None
    if not r:
        raise rk.galat("KIRIMAN_HILANG", "Kiriman ini sudah berubah. Muat ulang daftarnya.", 409)
    tahan = (await syarat_kirim.tanda_kirim([order_id])).get(order_id)
    if not tahan:
        raise rk.galat("TIDAK_DITAHAN", "Kiriman ini tidak lagi ditahan. Muat ulang daftarnya.", 409)
    gudang = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "name": 1}) or {}
    kini = now_iso()
    kirim = await notif.create_addressed(
        permission=IZIN_BAYAR["bayar" if tahan["bayar"] else "kredit"], exclude_users=(actor.get("id") or "",), entity_id=order.get("entity_id"), notif_type="izin_bayar_diminta",
        title=f"Izin kirim diminta: {order.get('number', '')}", body=f"Barang {order.get('customer_name', '')} sudah menunggu di {gudang.get('name', 'gudang')}. {tahan['kalimat']} Diminta {actor.get('name', 'petugas')}.",
        severity="warning", link="orders", ref=f"{order_id}:{r['id']}:izin_bayar:{kini[:13]}", doc_type="sales_order", doc_id=order_id)
    catat = {"pada": kini, "oleh": actor.get("name", ""), "penerima": len(kirim) or (bayar_diminta(order, warehouse_id, r["id"]) or {}).get("penerima", 0)}
    await db.sales_orders.update_one({"id": order_id}, {"$set": {f"izin_bayar_diminta.{warehouse_id}.{r['id']}": catat}})
    return catat
