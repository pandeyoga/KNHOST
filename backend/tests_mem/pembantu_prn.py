"""PRN-ERP — pembantu uji printer CP30EN (kesiapan sebelum dicolok) di database tiruan.

* `larik_tapis()` — penyesuai mongomock: `array_filters` (multi-medan, operator apa pun yang dikenal mongomock) pada
  `update_one` dan `find_one_and_update`. Penanda `$[x]` diganti INDEKS setiap unsur larik yang lolos syarat `x`
  (dinilai `mongomock.filtering.filter_applies` pada unsur itu) — semantik MongoDB: unsur yang tidak lolos tidak
  disentuh; field lain di update tetap ditulis. Dokumen dicari dengan saringan asli (termasuk `$elemMatch`).
  Batas: satu proses uji (tanpa balapan) — klaim atomik sungguhan diuji di `backend/tests/test_prep_f_printer.py`.
* Pembuat data: gudang, printer, roll, job lewat layanan asli (`create_print_job`).
"""
from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from core_utils import now_iso


def uid(p: str) -> str:
    return f"{p}_prn_{uuid.uuid4().hex[:10]}"


@contextmanager
def larik_tapis():
    import mongomock.collection as mc
    from mongomock import filtering

    asli_uo, asli_fau = mc.Collection.update_one, mc.Collection.find_one_and_update
    penanda = re.compile(r"^\$\[(\w+)\]$")

    def _syarat(array_filters) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for af in array_filters or []:
            for kunci, nilai in af.items():
                nama, medan = kunci.split(".", 1)
                out.setdefault(nama, {})[medan] = nilai
        return out

    def _jalur(doc, jalur: str, syarat) -> List[str]:
        hasil = [([], doc)]
        for bag in jalur.split("."):
            m = penanda.match(bag)
            baru = []
            for awal, cur in hasil:
                if m:
                    for i, el in enumerate(cur if isinstance(cur, list) else []):
                        if filtering.filter_applies(syarat[m.group(1)], el):
                            baru.append((awal + [str(i)], el))
                elif isinstance(cur, list) and bag.isdigit():
                    baru.append((awal + [bag], cur[int(bag)] if int(bag) < len(cur) else None))
                else:
                    baru.append((awal + [bag], cur.get(bag) if isinstance(cur, dict) else None))
            hasil = baru
        return [".".join(a) for a, _ in hasil]

    def _konkret(doc, update, array_filters):
        syarat = _syarat(array_filters)
        out: Dict[str, Dict[str, Any]] = {}
        for op, isi in update.items():
            baris: Dict[str, Any] = {}
            for j, v in isi.items():
                for k in (_jalur(doc, j, syarat) if "$[" in j else [j]):
                    baris[k] = v
            if baris:
                out[op] = baris
        return out

    def update_one(self, filter, update, upsert=False, bypass_document_validation=False, collation=None,
                   array_filters=None, hint=None, session=None, let=None):
        if not array_filters:
            return asli_uo(self, filter, update, upsert=upsert, bypass_document_validation=bypass_document_validation,
                           collation=collation, hint=hint, session=session, let=let)
        doc = self.find_one(filter)
        if doc is None:
            return asli_uo(self, {"_id": "__tidak_ada__"}, {"$set": {"_": 1}})
        upd = _konkret(doc, update, array_filters)
        if not upd:
            from pymongo.results import UpdateResult
            return UpdateResult({"n": 1, "nModified": 0}, acknowledged=True)
        return asli_uo(self, {"_id": doc["_id"]}, upd)

    def find_one_and_update(self, filter, update, projection=None, sort=None, upsert=False, return_document=False,
                            **kwargs):
        af = kwargs.pop("array_filters", None)
        if not af:
            return asli_fau(self, filter, update, projection=projection, sort=sort, upsert=upsert,
                            return_document=return_document, **kwargs)
        doc = next(iter(self.find(filter, sort=sort).limit(1)), None) if sort else self.find_one(filter)
        if doc is None:
            return None
        return asli_fau(self, {"_id": doc["_id"]}, _konkret(doc, update, af), projection=projection,
                        return_document=return_document, **kwargs)

    mc.Collection.update_one, mc.Collection.find_one_and_update = update_one, find_one_and_update
    try:
        yield
    finally:
        mc.Collection.update_one, mc.Collection.find_one_and_update = asli_uo, asli_fau


async def gudang(db, kode: str = "") -> str:
    wid = uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": f"Gudang PRN {kode or wid[-4:]}", "code": f"PRN{wid[-5:]}",
                                    "roles": ["storage"], "sharing_mode": "shared", "active": True})
    return wid


async def printer(db, wh: str, **extra) -> Dict[str, Any]:
    dev = {"id": uid("rdev"), "code": uid("PRN"), "name": f"CP30EN uji {uuid.uuid4().hex[:4]}", "type": "printer",
           "warehouse_id": wh, "enabled": True, "status": "offline", **extra}
    await db.rfid_devices.insert_one(dict(dev))
    return dev


async def printer_siap(db, wh: str, state: str = "ready", **extra) -> Dict[str, Any]:
    """Printer RFID gudang `wh` ber-connector AKTIF (heartbeat sekarang) dengan laporan kesehatan segar `state`
    (`ready` = siap; mis. `paper_out`/`paused` = tidak siap). Gerbang ganti tag (KODE perbaikan I-1) menuntut `ready`."""
    return await printer(db, wh, capabilities=["rfid"], last_heartbeat=now_iso(),
                         printer_health={"at": now_iso(), "state": state, "checked_at": now_iso()}, **extra)


async def roll(db, wh: str, entity: str, *, status: str = "available", qty: float = 25.5,
               **extra) -> Dict[str, Any]:
    prod = await db.products.find_one({}, {"_id": 0, "id": 1}) or {}
    r = {"id": uid("roll"), "roll_no": f"RL-PRN-{uuid.uuid4().hex[:6].upper()}", "warehouse_id": wh, "status": status,
         "owner_entity_id": entity, "product_id": prod.get("id") or "prod_uji", "length_remaining": qty,
         "length_initial": qty, "unit": "yard", "lot": "LOT-PRN", "grade": "A", "created_at": now_iso(), **extra}
    await db.inventory_rolls.insert_one(dict(r))
    return r


async def job_rfid(db, wh: str, entity: str, n: int = 1, rolls: Optional[List[Dict[str, Any]]] = None
                   ) -> Dict[str, Any]:
    from services import rfid_print_service as rps
    rolls = rolls or [await roll(db, wh, entity) for _ in range(n)]
    return await rps.create_print_job([r["id"] for r in rolls], [entity], "Uji PRN")


async def item(db, job_id: str, idx: int = 0) -> Dict[str, Any]:
    return (await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0}))["items"][idx]


async def nyalakan(db, dev: Dict[str, Any], state: str = "ready") -> None:
    """Printer (connector) hidup lagi dan melapor `state`."""
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {
        "last_heartbeat": now_iso(), "printer_health": {"at": now_iso(), "state": state, "checked_at": now_iso()}}})


async def cetak(db, dev: Dict[str, Any], hasil: str = "confirmed", *, maks: int = 60) -> List[str]:
    """Printer `dev` mengerjakan semua job yang diberikan ERP kepadanya lewat kontrak connector (klaim → mulai → hasil per
    label) → id job yang dikerjakan. `hasil` untuk cetak & tulis chip (`confirmed` | `failed` | `unknown`)."""
    from services import rfid_printer_protocol as prn
    selesai: List[str] = []
    for _ in range(maks):
        d = await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})
        jobs = (await prn.claim_jobs(d, 1, None, contract=True))["jobs"]
        if not jobs:
            break
        j = jobs[0]
        att = j["lease"]["attempt_id"]
        for it in j["items"]:
            s = await prn.start_items(d, j["id"], att, [it["item_id"]])
            if it["item_id"] not in {a["item_id"] for a in s["accepted"]}:
                continue
            chip = hasil if it.get("epc") and j.get("kind") == "rfid_tag" else "not_applicable"
            await prn.report_results(d, j["id"], att, [{"result_event_id": uid("res"), "item_id": it["item_id"],
                                                        "print_status": hasil, "encode_status": chip}])
        selesai.append(j["id"])
    return selesai


async def tag_aktif(db, r: Dict[str, Any], **extra) -> Dict[str, Any]:
    """Tag AKTIF yang chip-nya sudah terbukti (label roll itu pernah tercetak) — EPC-nya tidak boleh dicetak lagi."""
    from services import rfid_service
    tid, epc = uid("rtag"), rfid_service.generate_epc()
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": "active", "roll_id": r["id"],
                                   "owner_entity_id": r["owner_entity_id"], "warehouse_id": r["warehouse_id"],
                                   "epc_source": "system", "activated_at": now_iso(), "encoded_at": now_iso(),
                                   "label_pending": False, **extra})
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc,
                                                                  "tracking_mode": "rfid"}})
    return {"id": tid, "epc": epc}
