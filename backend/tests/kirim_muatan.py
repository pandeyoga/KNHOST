"""PP-03 — memberangkatkan satu muatan lewat HTTP, seperti orangnya di layar Barang Keluar: lihat isi truknya, susun perjalanannya bila belum
ada, lalu kirim roll yang tampil. Pengganti `POST /outbound/tasks/{id}/dispatch` (kirim per barang) yang ditutup keputusan A08."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import requests

WIB = timezone(timedelta(hours=7))


def kirim_muatan(api: str, headers: dict, order_id: str, warehouse_id: str, *, rencana_id: str = "", logistik: dict = None, izin: dict = None, sebagian: float = 0, timeout: int = 120):
    """`api` = alamat server sampai `/api`. → jawaban mentah; isinya `{shipment_no, lines, qty, shipments: [...]}` bila berhasil. `sebagian` =
    kira-kira jumlah yang dibawa truk ini: roll utuh sampai jumlah itu tercapai, dan paling sedikit satu roll tinggal untuk truk berikutnya."""
    log = logistik or headers
    lingkup = {"warehouse_id": warehouse_id, "rencana_id": rencana_id}

    def lihat(pj=""):
        r = requests.get(f"{api}/outbound/so/{order_id}/loading-check", headers=headers, params={**lingkup, "perjalanan_id": pj}, timeout=timeout)
        assert r.status_code == 200, r.text[:300]
        return r.json()
    st = lihat()
    bagian = []
    for x in (st["rolls"] or st["calon"])[:-1] if sebagian else []:
        if sum(y["panjang"] for y in bagian) < sebagian - 0.01:
            bagian.append(x)
    if st["sj_terbit"]:      # satu truk satu surat jalan: sisanya naik truk berikutnya
        bagian = st["rolls"] or st["calon"]
    if st["perlu_truk"] or st["sj_terbit"]:
        rencana = requests.get(f"{api}/sales-orders/{order_id}/rencana-kirim", headers=log, timeout=timeout).json()["rencana"]
        k = next(x for x in rencana if x["id"] == st["rencana_id"])
        hari = datetime.now(WIB).date().isoformat()
        p = requests.post(f"{api}/logistics/perjalanan", headers=log, timeout=timeout, json={
            "mode": "own_fleet", "vehicle_plate": "B 1 UJI", "driver_name": "Sopir Uji", "tanggal": max(str(k.get("tanggal") or "")[:10], hari), "alasan": "Ikut truk uji",
            "muatan": [{"order_id": order_id, "rencana_id": k["id"], "versi": k["versi"], "baris": [{"line_id": pid, "qty": round(sum(y["panjang"] for y in bagian if y["product_id"] == pid), 2)}
                                                                                           for pid in sorted({y["product_id"] for y in bagian})]}]})
        if p.status_code != 200:
            return p
        st = lihat(p.json()["id"])
    roll = [x["id"] for x in bagian or st["rolls"] or st["calon"]]
    if izin:      # gudang tanpa alat RFID: izin berangkat tanpa cek, untuk roll truk ini saja
        r = requests.post(f"{api}/outbound/so/{order_id}/loading-check/override", headers=izin, timeout=timeout, json={
            **lingkup, "perjalanan_id": st["perjalanan_id"], "roll_ids": roll, "reason": "Uji tanpa alat RFID, muatan dicek manual"})
        if r.status_code != 200:
            return r
    return requests.post(f"{api}/outbound/so/{order_id}/dispatch-batch", headers=headers, json={"roll_ids": roll}, timeout=timeout,
                         params={**{k: v for k, v in lingkup.items() if v}, **({"perjalanan_id": st["perjalanan_id"]} if st["perjalanan_id"] else {})})


class _Sudah:
    status_code = 200

    def __init__(self, isi):
        self.isi, self.text = isi, str(isi)

    def json(self):
        return self.isi

    def raise_for_status(self):
        return None


class _Jawaban:
    """Jawaban `dispatch-batch` dengan bentuk yang dibaca uji lama: `shipment` = surat jalan pertamanya."""

    def __init__(self, r):
        self.r, self.status_code, self.text = r, r.status_code, r.text

    def json(self):
        isi = self.r.json()
        if self.status_code == 200:
            isi = {**isi, "shipment": (isi.get("shipments") or [{}])[0]}
        return isi

    def raise_for_status(self):
        self.r.raise_for_status()


def kirim_tugas(db, api: str, headers: dict, task_id: str, **kw) -> _Jawaban:
    """Berangkatkan muatan yang memuat tugas ini (semua barang yang sudah diambil di gudangnya). `db` = basis data pymongo server itu."""
    t = db.wms_tasks.find_one({"id": task_id}, {"_id": 0, "order_id": 1, "warehouse_id": 1, "status": 1})
    sj = db.shipments.find_one({"task_id": task_id, "status": {"$ne": "cancelled"}}, {"_id": 0}, sort=[("created_at", -1)]) if t["status"] == "dispatched" else None
    if sj:      # barang ini sudah ikut muatan barang lain di gudang yang sama
        return _Jawaban(_Sudah({"shipment_no": sj["shipment_no"], "lines": 1, "qty": sj["qty"], "shipments": [sj]}))
    return _Jawaban(kirim_muatan(api, headers, t["order_id"], t["warehouse_id"], **kw))
