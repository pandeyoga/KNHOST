"""GRG (greige keluar per yard) — pembantu fixture bersama, dibuat Task 1, dipakai semua tugas GRG
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md`).

* `dunia_grg` (fixture modul) — FIXTURE SISIP: gudang `wh_grg_<t>` dengan rak `A-01`, `A-02`, `B-01`; produk greige
  (`stage="grey"`, `base_unit="yard"`); produk hasil (`stage="pfd"`); mitra celup (berlaku semua PT) + kontrak per PT
  (KSC dan Kanda); perangkat C5 `C5-GRG` di gudang itu (lewat API) dan operator peran `warehouse` (PT KSC).
* `roll(db, d, panjang, …)` — FIXTURE SISIP: satu roll utuh + tag RFID aktif (EPC acak `E2A0…`); saldo stok dibangun
  ulang. Mengembalikan `{id, roll_no, epc, length}`.
* `spk(klien, h, d, qty, …)` — ALUR API: SPK satu langkah bahan greige `qty` yard di gudang dunia, mitra terisi,
  `steps[0].input_qty == qty`.

Langkah SPK memakai tahap master `pfd` ("PFD — Pre-treatment untuk celup") di mitra celup: tahap master `celup` menuntut
bahan bertahap PFD (MP-T2, `_assert_stage_chain`), jadi greige tidak bisa langsung masuk langkah `celup`.

Urutan pakai yang aman: buat roll DULU, baru SPK. SPK `process_only` mengunci bahan FIFO saat lahir (FIX-9); roll yang
dikunci SPK itu sendiri boleh dikirim, roll yang dikunci SPK lain (mis. SPK kasus sebelumnya yang kirimnya ditolak)
tidak. Tanggal tidak dibaca dari jam: `received_date` dan `created_at` roll diturunkan dari `received` + nomor urut.
"""
from __future__ import annotations

import itertools
import uuid
from typing import Any, Dict

import pytest
from pembantu_batas import order_tanpa_batas

KSC, KANDA = "ent_ksc", "ent_kanda"
RAK = ("A-01", "A-02", "B-01")
KODE_C5 = "C5-GRG"
_URUT = itertools.count(1)


def uid(awal: str) -> str:
    return f"{awal}_grg_{uuid.uuid4().hex[:8]}"


async def kirim_lewat_jalan_lama(klien, h, o, body: Dict[str, Any]) -> None:
    """PP-03 (A23) — tombol kirim langsung kini ditolak selama langkahnya punya daftar kirim. Keadaan "sudah dikirim lewat jalan lain"
    tinggal ada pada data dari sebelum aturan itu; keadaan itulah yang ditulis di sini, sesudah pintunya terbukti menolak."""
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=h, json=body)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ADA_DAFTAR_KIRIM", r.text
    from services.makloon_order_service import issue_step
    await issue_step(o["id"], body["step_seq"], from_warehouse_id=body["from_warehouse_id"], roll_ids=body["roll_ids"], dari_daftar=True)


def epc_acak() -> str:
    """EPC kanonik 24 hex (`E2A0` + 20 hex acak)."""
    return f"E2A0{uuid.uuid4().hex[:20]}".upper()


def _waktu(tanggal: str, n: int) -> str:
    """Waktu tetap untuk fixture: pukul 10.00 WIB tanggal itu + `n` mikrodetik (urutan pembuatan tetap terbaca)."""
    return f"{tanggal}T03:00:00.{n % 1_000_000:06d}+00:00"


@pytest.fixture(scope="module")
async def dunia_grg(db, klien, kepala_admin, akun, sesi) -> Dict[str, Any]:
    """Kunci yang dikembalikan: `t`, `wh`, `wh_code`, `bins` ({kode rak: id bin}), `g` (greige), `g_sku`, `hasil`,
    `mitra`, `mitra_name`, `kontrak` ({PT: id kontrak}), `perangkat` ({id, key, code}), `operator` (dokumen akun
    peran `warehouse`), `kepala_c5` (header operator + `X-Device-Key`)."""
    t = uuid.uuid4().hex[:6]
    d: Dict[str, Any] = {"t": t, "wh": f"wh_grg_{t}", "wh_code": f"GRG-{t}", "g": f"prod_grg_{t}_greige",
                         "g_sku": f"GRG-GREIGE-{t}", "hasil": f"prod_grg_{t}_hasil", "mitra": f"mak_grg_{t}",
                         "mitra_name": f"Pencelup GRG {t}"}
    d["bins"] = {kode: f"bin_grg_{t}_{kode}" for kode in RAK}
    zona = {}
    for kode in RAK:
        z, rak = kode[0], kode.split("-")[0]
        zn = zona.setdefault(z, {"id": f"zone_grg_{t}_{z}", "name": f"Zona {z}", "code": z, "racks": []})
        rk = next((r for r in zn["racks"] if r["code"] == rak), None)
        if rk is None:
            rk = {"id": f"rack_grg_{t}_{rak}", "name": f"Rak {rak}", "code": rak, "bins": []}
            zn["racks"].append(rk)
        rk["bins"].append({"id": d["bins"][kode], "code": kode, "name": kode})
    await db.warehouses.insert_one({
        "id": d["wh"], "code": d["wh_code"], "name": f"Gudang Uji GRG {t}", "roles": ["storage"],
        "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True, "zones": list(zona.values()),
        "created_at": _waktu("2026-11-01", 0)})
    for pid, sku, nama, tahap in ((d["g"], d["g_sku"], f"Greige GRG {t}", "grey"),
                                  (d["hasil"], f"GRG-HASIL-{t}", f"Hasil PFD GRG {t}", "pfd")):
        await db.products.insert_one({"id": pid, "sku": sku, "name": nama, "stage": tahap, "fabric_type": "woven",
                                      "gramasi": 120, "lebar": 1.5, "base_unit": "yard", "status": "active",
                                      "lifecycle": "produksi", "created_at": _waktu("2026-11-01", 0)})
    await db.makloons.insert_one({"id": d["mitra"], "name": d["mitra_name"], "process_types": ["pre_treatment", "celup"],
                                  "entity_id": "all", "status": "active", "lead_time_days": 7})
    d["kontrak"] = {}
    for ent, awalan in ((KSC, "KSC"), (KANDA, "KND")):
        kid = f"sct_grg_{t}_{awalan.lower()}"
        await db.supplier_contracts.insert_one({
            "id": kid, "contract_number": f"{awalan}/SCT-GRG-{t}", "contract_type": "makloon",
            "partner_kind": "makloon", "partner_id": d["mitra"], "process_type": "pre_treatment",
            "tariff_basis": "yard", "tariff_rate": 1_000, "shrinkage_pct": 2, "lead_time_days": 7,
            "status": "active", "entity_id": ent, "tariff_qty_source": "output"})
        d["kontrak"][ent] = kid
    r = await klien.post("/api/handheld/devices", headers=kepala_admin, json={
        "name": f"C5 Uji GRG {t}", "warehouse_id": d["wh"], "code": KODE_C5, "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    d["perangkat"] = {"id": r.json()["device"]["id"], "key": r.json()["api_key"], "code": KODE_C5}
    d["operator"] = await akun("warehouse", entitas=(KSC,))
    d["kepala_c5"] = {"Authorization": (await sesi(d["operator"]))["Authorization"],
                      "X-Device-Key": d["perangkat"]["key"]}
    return d


async def roll(db, d: Dict[str, Any], panjang: float, *, tag: bool = True, length_verified=None, unit: str = "yard",
               received: str = "2026-11-01", bin_code: str = "A-01", status: str = "available",
               entity: str = KSC, produk: str = "", gudang: str = "") -> Dict[str, Any]:
    """Satu roll utuh `panjang` (satuan `unit`) produk `produk` (bawaan greige dunia) di `gudang` (bawaan gudang dunia),
    rak `bin_code`, milik `entity`. `tag=True` → tag RFID `active` ber-EPC acak; `length_verified` None = field tidak
    ditulis (roll lama), True/False = ditulis apa adanya."""
    from services.roll_service import rebuild_balance
    n = next(_URUT)
    rid = uid("roll")
    pid, wh = produk or d["g"], gudang or d["wh"]
    nomor = f"RG-{d['t']}-{n:04d}"
    waktu = _waktu(received, n)
    doc: Dict[str, Any] = {
        "id": rid, "roll_no": nomor, "product_id": pid, "warehouse_id": wh, "owner_entity_id": entity,
        "entity_id": entity, "unit": unit, "status": status, "length_initial": float(panjang),
        "length_remaining": float(panjang), "unit_cost": 10_000.0, "base_unit_cost": 10_000.0, "grade": "A",
        "lot": f"LOT-GRG-{d['t']}-{n:04d}", "stage": "grey", "location_type": "warehouse_bin",
        "bin_id": (d.get("bins") or {}).get(bin_code, ""), "bin_code": bin_code, "earmarked_for": None,
        "reserved_ref": None, "rfid_tag_id": None, "tracking_mode": "barcode", "received_date": waktu,
        "created_at": waktu, "updated_at": waktu}
    if length_verified is not None:
        doc["length_verified"] = bool(length_verified)
    epc = ""
    if tag:
        epc, tid = epc_acak(), uid("rtag")
        await db.rfid_tags.insert_one({
            "id": tid, "epc": epc, "roll_id": rid, "product_id": pid, "roll_no": nomor, "lot": doc["lot"],
            "owner_entity_id": entity, "warehouse_id": wh, "status": "active", "encoded_at": waktu,
            "encoded_by": "uji GRG"})
        doc.update({"rfid_tag_id": tid, "tracking_mode": "rfid"})
    await db.inventory_rolls.insert_one(doc)
    await rebuild_balance(pid, wh, entity)
    return {"id": rid, "roll_no": nomor, "epc": epc, "length": float(panjang)}


async def spk(klien, h: Dict[str, str], d: Dict[str, Any], qty: float, *, entity: str = "") -> Dict[str, Any]:
    """SPK satu langkah (PFD di mitra celup dunia) bahan greige `qty` yard dari gudang dunia ke gudang dunia.
    `entity` kosong = PT header `h` (bawaan KSC); diisi → header `X-Entity-Id` ditimpa."""
    ent = entity or h.get("X-Entity-Id") or KSC
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers={**h, "X-Entity-Id": ent}, json={
        "mode": "process_only", "material_product_id": d["g"], "material_qty": qty, "material_unit": "yard",
        "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "manual_material_reason": "uji GRG",
        "purpose": {"kind": "stok"},
        "steps": [{"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mitra"],
                   "contract_id": d["kontrak"][ent], "output_product_id": d["hasil"]}]})
    assert r.status_code == 200, r.text
    o = r.json()
    s1 = o["steps"][0]
    assert (s1["input_product_id"], float(s1["input_qty"]), s1["makloon_id"]) == (d["g"], float(qty), d["mitra"]), s1
    return o


async def produk_baru(db, d: Dict[str, Any]) -> Dict[str, Any]:
    """Salinan dunia `d` dengan produk greige BARU (`g`, `g_sku`) — mengisolasi satu kasus dari roll kasus lain di modul
    yang sama (kueri saran roll mencakup SEMUA roll produk × gudang × PT). Produk hasil, mitra, kontrak, gudang tetap."""
    pid = uid("prod")
    sku = pid.upper().replace("_", "-")
    await db.products.insert_one({"id": pid, "sku": sku, "name": f"Greige {pid}", "stage": "grey", "fabric_type": "woven",
                                  "gramasi": 120, "lebar": 1.5, "base_unit": "yard", "status": "active",
                                  "lifecycle": "produksi", "created_at": _waktu("2026-11-01", 0)})
    return {**d, "g": pid, "g_sku": sku}

