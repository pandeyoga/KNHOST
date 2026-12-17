"""RQC-T9 — pembantu uji draf klaim retur ke pemasok/makloon (dipakai Task 9 dan sesudahnya; jangan disalin).

Fungsi biasa, bukan fixture. Pelengkap `pembantu_rqc.py` (penuh), `pembantu_rqc_qc.py` (SPK QC retur) dan
`pembantu_rqc_nasib.py` (terapkan nasib).

* `KLAIM` — awalan API klaim (`/api/sales-returns-claims`).
* `so_pemasok(db, dunia, rolls)` — SO Toko Sari ketiga (lunas, PPN 11 %, Surat Jalan GDJ berpotret 30.000/yd) dengan
  roll yang SEMUANYA berasal dari PO "Pemasok Uji" (harga baris 32.000/yd); roll digabung ke `dunia["rolls"]` (dipakai
  `buat_qc2`), SO di `dunia["so"]["C"]`.
* `asal_pemasok(db, dunia, kode)` — roll dunia `kode` diberi asal PO "Pemasok Uji" (`supplier_id`, `po_id`).
* `sampai_qc(klien, h_sales, h, dunia, isian, complaint_code="warna_beda")` — retur qc2 atas roll `isian` (kode →
  isian baris SPK) disetujui, diambil sales, diterima langsung di RCM, uang diproses Store Credit, baris SPK terisi.
  → id retur.
* `klaim_retur(ret_id)` — klaim retur ini (semua status), urut dibuat.
* `periksa`, `teruskan`, `batal` — `POST /api/sales-returns-claims/{id}/check|forward|cancel`. → respons mentah.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

from db import db as _db
from pembantu_rqc import _so_terkirim, ambil, buat_qc2, pindai, proses_uang, setujui
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

KLAIM = "/api/sales-returns-claims"


def _w(dunia: Dict[str, Any]) -> Dict[str, Any]:
    return {"entity_id": dunia["entity_id"], "tag": dunia["tag"], "produk": dunia["produk"],
            "sku": f"RQC-{dunia['tag']}", "gdj": dunia["gdj"], "rekening": dunia["rekening"]}


def _asal(dunia: Dict[str, Any]) -> Dict[str, Any]:
    return {"supplier_id": dunia["pemasok"], "po_id": dunia["po"],
            "acquired": {"via": "purchase_receipt", "ref_id": dunia["po"]}}


async def so_pemasok(db, dunia: Dict[str, Any], rolls: Sequence[Tuple[str, float]]) -> Dict[str, Any]:
    so = await _so_terkirim(db, _w(dunia), dunia["sari"], [(nama, panjang, _asal(dunia)) for nama, panjang in rolls])
    dunia["rolls"].update(so["rolls"])
    dunia["so"]["C"] = so
    return so


async def asal_pemasok(db, dunia: Dict[str, Any], kode: str) -> None:
    await db.inventory_rolls.update_one({"id": dunia["rolls"][kode]["id"]},
                                        {"$set": {k: v for k, v in _asal(dunia).items() if k != "acquired"}})


async def sampai_qc(klien, h_sales, h, dunia: Dict[str, Any], isian: Dict[str, Dict[str, Any]],
                    complaint_code: str = "warna_beda") -> str:
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in isian], complaint_code=complaint_code)
    rid = ret["id"]
    await setujui(klien, h, rid)
    spk = (await tugaskan(klien, h, (await spk_retur(rid))["id"]))["id"]
    nos = [dunia["rolls"][k]["roll_no"] for k in isian]
    await ambil(klien, h_sales, rid, nos)
    await pindai(klien, h, rid, "received", nos, dunia["rcm"])
    r = await proses_uang(klien, h, rid, {dunia["rolls"][k]["id"]: "store_credit" for k in isian})
    assert r.status_code == 200, r.text
    for k, baris in isian.items():
        r = await isi_baris(klien, h, spk, dunia["rolls"][k]["id"], **baris)
        assert r.status_code == 200, r.text
    return rid


async def klaim_retur(ret_id: str) -> List[Dict[str, Any]]:
    return await _db.return_supplier_claims.find({"return_id": ret_id}, {"_id": 0}).sort("created_at", 1).to_list(20)


async def periksa(klien, h, claim_id: str, harga: Optional[Dict[str, float]] = None, ongkir: Optional[float] = None,
                  note: str = "diperiksa Finance uji RQC"):
    body: Dict[str, Any] = {"lines": [{"roll_id": r, "unit_price": p} for r, p in (harga or {}).items()], "note": note}
    if ongkir is not None:
        body["ongkir_amount"] = ongkir
    return await klien.post(f"{KLAIM}/{claim_id}/check", headers=h, json=body)


async def teruskan(klien, h, claim_id: str, mode: str, reference: str = "", warehouse_id: str = ""):
    return await klien.post(f"{KLAIM}/{claim_id}/forward", headers=h,
                            json={"mode": mode, "reference": reference, "warehouse_id": warehouse_id})


async def batal(klien, h, claim_id: str, reason: str):
    return await klien.post(f"{KLAIM}/{claim_id}/cancel", headers=h, json={"reason": reason})
