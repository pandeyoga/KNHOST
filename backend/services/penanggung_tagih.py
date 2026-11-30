"""G2-B (10-DP-02, DP-03; keputusan pemilik M2, O1-6) — SATU aturan "penanggung jawab tagih" pesanan.

Sisa tagihan pesanan ditagih PEMILIK pesanan (keadaan saat pesanan dibuat, M2): PIC tim pesanan (`sales_team`, dipotret
saat checkout) → sales pesanan (`sales_id`) → pesanan tanpa tim & tanpa sales: sales pelanggan sekarang. Bila pemilik
itu sudah NONAKTIF, tagihan pindah ke sales pelanggan sekarang (`customers.assigned_sales_id`) — O1-6. Anggota tim
lain (co-sales) tidak menagih, tetapi MELIHAT tagihan itu dan diberi tahu bila ada bayaran (M2, O1-6).

Dipakai: daftar tagih & pengingat (`customer_service.collection_worklist` → Meja Admin Sales "Jatuh tempo"), buka
pesanan & Lapor Bayar (`sales_ownership.assert_may_open_tagih`), notifikasi batas bayar & bayar masuk mutasi
(`notification_service`). Komisi tidak memakai aturan ini (komisi = potret atribusi, `komisi_kb0`). Kartu pihak
(rencana Bagian 1) memakai fungsi yang sama.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from db import db

PERAN_PJ = "penanggung_jawab"
PERAN_CO = "co_sales"


def pemilik_pesanan(o: Dict[str, Any]) -> str:
    """PIC tim pesanan → anggota pertama → `sales_id` pesanan → "" (pesanan tanpa tim & tanpa sales)."""
    team = [m for m in (o.get("sales_team") or []) if m.get("sales_id")]
    if team:
        pic = next((m for m in team if m.get("role") == "pic"), team[0])
        return str(pic["sales_id"])
    return str(o.get("sales_id") or "")


def anggota_tim(o: Dict[str, Any]) -> List[str]:
    return [str(m["sales_id"]) for m in (o.get("sales_team") or []) if m.get("sales_id")]


class Penilai:
    """Penilai penanggung jawab tagih untuk banyak pesanan: pelanggan & status akun dimuat sekali."""

    def __init__(self, pelanggan: Optional[Dict[str, Dict[str, Any]]] = None):
        self._cust: Dict[str, Dict[str, Any]] = dict(pelanggan or {})
        self._aktif: Dict[str, bool] = {}

    async def muat(self, orders: Iterable[Dict[str, Any]]) -> None:
        orders = list(orders)
        cids = sorted({o.get("customer_id") or "" for o in orders} - set(self._cust) - {""})
        if cids:
            async for c in db.customers.find({"id": {"$in": cids}}, {"_id": 0, "id": 1, "assigned_sales_id": 1}):
                self._cust[c["id"]] = c
        uids = set()
        for o in orders:
            uids.update(anggota_tim(o))
            uids.add(pemilik_pesanan(o))
            uids.add((self._cust.get(o.get("customer_id") or "") or {}).get("assigned_sales_id") or "")
        uids = sorted(uids - set(self._aktif) - {""})
        if uids:
            ada = {u["id"]: u.get("status") == "active"
                   async for u in db.users.find({"id": {"$in": uids}}, {"_id": 0, "id": 1, "status": 1})}
            self._aktif.update({u: ada.get(u, False) for u in uids})

    def aktif(self, uid: str) -> bool:
        return bool(uid) and self._aktif.get(uid, False)

    def penanggung_jawab(self, o: Dict[str, Any]) -> str:
        pic_pel = (self._cust.get(o.get("customer_id") or "") or {}).get("assigned_sales_id") or ""
        pemilik = pemilik_pesanan(o)
        if not pemilik:
            return pic_pel
        if self.aktif(pemilik) or not pic_pel:
            return pemilik
        return pic_pel

    def pengamat(self, o: Dict[str, Any]) -> List[str]:
        """Co-sales aktif yang melihat & diberi tahu (selain penanggung jawab)."""
        pj = self.penanggung_jawab(o)
        return [u for u in dict.fromkeys(anggota_tim(o)) if u != pj and self.aktif(u)]

    def peran(self, o: Dict[str, Any], ids: Iterable[str]) -> str:
        """`penanggung_jawab` / `co_sales` / "" untuk pelaku dengan id pemilik `ids`."""
        ids = set(ids)
        if self.penanggung_jawab(o) in ids:
            return PERAN_PJ
        if ids & set(anggota_tim(o)):
            return PERAN_CO
        return ""


async def penanggung_jawab(o: Dict[str, Any]) -> str:
    p = Penilai()
    await p.muat([o])
    return p.penanggung_jawab(o)


async def penerima_kabar(o: Dict[str, Any]) -> List[str]:
    """Penanggung jawab tagih + co-sales aktif — penerima notifikasi pembayaran pesanan."""
    p = Penilai()
    await p.muat([o])
    return [u for u in dict.fromkeys([p.penanggung_jawab(o), *p.pengamat(o)]) if u]


def penerima_lama(o: Dict[str, Any]) -> List[str]:
    """Penerima sebelum aturan penanggung jawab tagih (anggota tim, sales pesanan, sales pelanggan yang dicatat di
    pesanan) — cadangan bila penilai galat, supaya notifikasi pembayaran tidak pernah hilang karena galat baca."""
    return [u for u in dict.fromkeys([*anggota_tim(o), str(o.get("sales_id") or ""),
                                      str(o.get("assigned_sales_id") or "")]) if u]


async def penerima_kabar_aman(o: Dict[str, Any]) -> List[str]:
    """G2-fix (tinjauan akhir uang I-1, M-4) — SATU pintu "siapa diberi tahu soal pembayaran pesanan": `penerima_kabar`;
    galat → `penerima_lama` (dicatat di log). Dipakai notifikasi pembayaran pesanan: instruksi bayar berubah, batas bayar
    segera habis, bayar masuk lewat mutasi, putusan Lapor Bayar."""
    import logging
    try:
        return await penerima_kabar(o)
    except Exception as exc:  # noqa: BLE001 — pemberitahuan tidak boleh hilang karena galat baca
        logging.getLogger(__name__).warning("[penanggung_tagih] penerima kabar %s gagal, pakai penerima lama: %s",
                                            (o or {}).get("id"), exc)
        return penerima_lama(o or {})
