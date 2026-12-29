"""ALUR-KIRIM — memberangkatkan satu muatan lewat HTTP, seperti orangnya di layar: barang yang sudah diambil dibawa ke Transit bila gudangnya lewat
sana, lalu Siap dimuat, Buat pengiriman, foto muat, dan Berangkat (atau Serahkan dengan kode bila diambil pelanggan). Pintu lamanya, `dispatch-batch`
dan `POST /outbound/tasks/{id}/dispatch`, sudah ditutup."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import requests

WIB = timezone(timedelta(hours=7))
FOTO = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def _minta(metode: str, url: str, h: dict, timeout: int, **kw):
    return requests.request(metode, url, headers=h, timeout=timeout, **kw)


def ke_tempat_muat(api: str, h: dict, order_id: str, warehouse_id: str, rencana_id: str = "", timeout: int = 120) -> None:
    """Gudang yang lewat Transit: barang yang sudah diambil dibawa ke sana dan diterima. Gudang yang mengirim langsung: tidak ada yang dikerjakan."""
    url = f"{api}/picking-list/{warehouse_id}/{order_id}/{rencana_id or '-'}"
    r = _minta("GET", url, h, timeout)
    bawa = ((r.json().get("aksi") or {}).get("bawa") or {}).get("roll_ids") if r.status_code == 200 else None
    if bawa:
        b = _minta("POST", f"{url}/bawa", h, timeout, json={"roll_ids": bawa})
        assert b.status_code == 200, b.text[:300]
        t = _minta("POST", f"{api}/bawaan/{b.json()['bawaan']['id']}/tiba", h, timeout, json={"jumlah": len(bawa)})
        assert t.status_code == 200, t.text[:300]


def kirim_muatan(api: str, headers: dict, order_id: str, warehouse_id: str, *, rencana_id: str = "", logistik: dict = None, izin: dict = None, sebagian: float = 0, timeout: int = 120):
    """`api` = alamat server sampai `/api`. → jawaban `{shipment_no, lines, qty, shipments: [...], perjalanan}` bila truknya berangkat, atau jawaban mentah
    langkah yang menolaknya. `logistik` = kepala permintaan yang membuat dan memberangkatkan (bawaan: `headers`). `izin` = yang mengizinkan muatan tanpa cek
    RFID. `sebagian` = kira-kira jumlah yang dibawa truk ini: roll utuh sampai jumlah itu tercapai, dan paling sedikit satu roll tinggal untuk truk
    berikutnya."""
    log = logistik or headers
    tolak, p = buat_truk(api, headers, order_id, warehouse_id, rencana_id=rencana_id, logistik=logistik, izin=izin, sebagian=sebagian, timeout=timeout)
    if tolak is not None:
        return tolak
    r = tekan_utama(api, log, p, timeout)
    if r.status_code != 200:
        return r
    sj = _minta("GET", f"{api}/shipments", log, timeout, params={"order_id": order_id})
    if sj.status_code != 200:
        return sj
    sj = [s for s in sj.json() if s.get("perjalanan_id") == p["id"] and s.get("status") != "cancelled"]
    return _Sudah({"shipment_no": sj[0]["shipment_no"] if sj else "", "lines": len(sj), "qty": round(sum(s["qty"] for s in sj), 2), "shipments": sj, "perjalanan": r.json()})


def buat_truk(api: str, headers: dict, order_id: str, warehouse_id: str, *, rencana_id: str = "", logistik: dict = None, izin: dict = None, sebagian: float = 0, timeout: int = 120):
    """Sampai tinggal menekan tombol utamanya: barangnya di tempat muat, pengirimannya dibuat, izin dan foto muatnya ada. → (jawaban yang menolak, None)
    atau (None, pengirimannya)."""
    log = logistik or headers
    ada = _minta("GET", f"{api}/logistics/perjalanan", log, timeout, params={"status": "disusun", "page_size": 100})
    for x in ada.json()["items"] if ada.status_code == 200 else []:      # sudah dibuat tetapi tadi ditolak berangkat: yang itu yang ditekan lagi
        p = _minta("GET", f"{api}/logistics/perjalanan/{x['id']}", log, timeout).json()
        m = next((m for m in p.get("muatan") or [] if m["order_id"] == order_id and (not rencana_id or m["rencana_id"] == rencana_id) and m.get("rolls")), None)
        if m:
            return _lengkapi(api, log, order_id, rencana_id, p, [y["roll_id"] for y in m["rolls"]], izin, timeout)
    ke_tempat_muat(api, headers, order_id, warehouse_id, rencana_id, timeout)
    r = _minta("GET", f"{api}/logistics/siap-dimuat", log, timeout)
    if r.status_code != 200:
        return r, None
    baris = [{**k, "tempat": t["warehouse_id"], "lewat_gerbang": t["lewat_gerbang"]} for t in r.json()["tempat"] for k in t["kiriman"]
             if k["order_id"] == order_id and not k["surat_lama"] and (not rencana_id or k["rencana_id"] == rencana_id)
             and warehouse_id in {t["warehouse_id"], *(a["warehouse_id"] for a in k["asal"])}]
    if baris:
        k = baris[0]
    else:      # belum ada yang siap: tetap dicoba, supaya penolakannya kalimat server
        r = _minta("GET", f"{api}/sales-orders/{order_id}/rencana-kirim", log, timeout)
        if r.status_code != 200:
            return r, None
        x = next(x for x in r.json()["rencana"] if not rencana_id or x["id"] == rencana_id)
        k = {**x, "rencana_id": x["id"], "tempat": warehouse_id, "rolls": [], "lewat_gerbang": False, "direncanakan": None}
    bagian = []
    for x in k["rolls"][:-1] if sebagian else []:
        if sum(y["panjang"] for y in bagian) < sebagian - 0.01:
            bagian.append(x)
    roll = [x["roll_id"] for x in bagian or k["rolls"]]
    ambil = k["cara"] == "ambil" or (k.get("kurir") or {}).get("jenis") == "kurir_pelanggan"
    muatan = {"order_id": order_id, "rencana_id": k["rencana_id"], "versi": k["versi"], **({"roll_ids": roll} if roll else {})}
    isi = {**({"mode": "diambil"} if ambil else {"mode": "own_fleet", "vehicle_plate": "B 1 UJI", "driver_name": "Sopir Uji"}), "warehouse_id": k["tempat"],
           "tanggal": max(str(k.get("tanggal") or "")[:10], datetime.now(WIB).date().isoformat()), "alasan": "Ikut truk uji", "muatan": [muatan]}
    if k.get("direncanakan"):      # sudah direncanakan naik truk itu: truknya yang diisi, kiriman lain di dalamnya tetap
        url = f"{api}/logistics/perjalanan/{k['direncanakan']['id']}"
        p = _minta("GET", url, log, timeout).json()
        lain = [{"order_id": m["order_id"], "rencana_id": m["rencana_id"], "versi": m.get("versi")} for m in p["muatan"] if (m["order_id"], m["rencana_id"]) != (order_id, k["rencana_id"])]
        r = _minta("PUT", url, log, timeout, json={**isi, "tanggal": p["tanggal"], "versi": p["versi"], "muatan": [muatan, *lain]})
    else:
        r = _minta("POST", f"{api}/logistics/perjalanan", log, timeout, json=isi)
    return (r, None) if r.status_code != 200 else _lengkapi(api, log, order_id, rencana_id, r.json(), roll, izin, timeout)


def _lengkapi(api: str, log: dict, order_id: str, rencana_id: str, p: dict, roll: list, izin: dict, timeout: int):
    """Izin muat bila diminta, dan foto muat untuk truk sendiri."""
    if izin and roll:      # gudang tanpa alat RFID: izin berangkat tanpa cek, untuk roll truk ini saja
        r = _minta("POST", f"{api}/outbound/so/{order_id}/loading-check/override", izin, timeout, json={
            "warehouse_id": p["warehouse_id"], "rencana_id": rencana_id, "perjalanan_id": p["id"], "roll_ids": roll, "reason": "Uji tanpa alat RFID, muatan dicek manual"})
        if r.status_code != 200:
            return r, None
    if p["mode"] == "own_fleet" and not p.get("photos"):
        r = _minta("POST", f"{api}/logistics/perjalanan/{p['id']}/foto", log, timeout, files={"file": ("muat.png", FOTO, "image/png")})
        if r.status_code != 200:
            return r, None
    return None, p


def tekan_utama(api: str, log: dict, p: dict, timeout: int = 120):
    """Tombol utamanya sampai truknya jalan (dua tekan di gudang langsung yang bergerbang), atau barangnya diserahkan dengan kode. → jawaban terakhir."""
    ambil, r = p["mode"] == "diambil", None
    for tahap in (["surat_jalan"] if p["lewat_gerbang"] else []) + ["serahkan" if ambil else "berangkat"]:
        r = _minta("POST", f"{api}/logistics/perjalanan/{p['id']}/{'serahkan' if ambil else 'berangkat'}", log, timeout, json={
            "tahap": tahap, **({"kode": p["kode_ambil"], "nama_pengambil": "Pak Uji"} if ambil else {})})
        if r.status_code != 200:
            break
    return r


class _Sudah:
    status_code = 200

    def __init__(self, isi):
        self.isi, self.text = isi, str(isi)

    def json(self):
        return self.isi

    def raise_for_status(self):
        return None


class _Jawaban:
    """Jawaban `kirim_muatan` dengan bentuk yang dibaca uji lama: `shipment` = surat jalan pertamanya, `detail` = kalimat penolakannya."""

    def __init__(self, r):
        self.r, self.status_code, self.text = r, r.status_code, r.text

    def json(self):
        isi = self.r.json()
        if self.status_code == 200:
            isi = {**isi, "shipment": (isi.get("shipments") or [{}])[0]}
        elif isinstance(isi.get("detail"), dict):
            isi = {**isi, "detail": isi["detail"].get("message", ""), "kode": isi["detail"].get("code", "")}
        return isi

    def raise_for_status(self):
        self.r.raise_for_status()


def kirim_tugas(db, api: str, headers: dict, task_id: str, **kw) -> _Jawaban:
    """Berangkatkan muatan yang memuat tugas ini (semua barang yang sudah diambil di gudangnya). `db` = basis data pymongo server itu."""
    t = db.wms_tasks.find_one({"id": task_id}, {"_id": 0, "order_id": 1, "warehouse_id": 1, "status": 1, "product_id": 1})
    selesai = t["status"] == "dispatched"
    if t["status"] == "cancelled":      # lewat Transit barangnya pindah ke tugas Transit; selesai bila di sana tidak ada sisanya
        selesai = not db.wms_tasks.find_one({"order_id": t["order_id"], "product_id": t["product_id"], "status": {"$nin": ["dispatched", "cancelled"]}}, {"_id": 1})
    sj = db.shipments.find_one({"order_id": t["order_id"], "$or": [{"task_id": task_id}, {"product_id": t["product_id"]}], "status": {"$ne": "cancelled"}}, {"_id": 0},
                               sort=[("created_at", -1)]) if selesai else None
    if sj:      # barang ini sudah ikut muatan barang lain di gudang yang sama
        return _Jawaban(_Sudah({"shipment_no": sj["shipment_no"], "lines": 1, "qty": sj["qty"], "shipments": [sj]}))
    return _Jawaban(kirim_muatan(api, headers, t["order_id"], t["warehouse_id"], **kw))
