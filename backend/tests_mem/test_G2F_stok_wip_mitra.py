"""G2-F — stok WIP di mitra terlacak & terpantau (docs/superpowers/plans/2026-11-29-g2-f-stok-wip-mitra.md).

Sumber: docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md §3 (N10-03 tenggat & peringatan, N10-05 rantai
lintas SPK, N10-06 catatan progres) dan §2 (nilai WIP akrual: nilai di mitra = bahan dikirim + jasa yang sudah diterima);
keputusan O10-1/O10-2 dan tambahan pemilik 4 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`). PT uji
`ent_ksc`, admin seed.

Fixture = disisipkan langsung (dicatat sebagai fixture): master produk/mitra/kontrak/rute, roll bahan, tanggal tenggat
yang dimundurkan. Alur = lewat API (buat/kirim SPK, teruskan, catat progres, daftar posisi, rantai) atau lewat fungsi
layanan utuh yang dipanggil API (`receive_step`, job pengingat).
"""
import datetime as _dt
import uuid
from contextlib import contextmanager
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_batas import order_tanpa_batas

KSC = "ent_ksc"
KANDA = "ent_kanda"
KG_YD = 0.164592   # GSM 120 × lebar 1,5 m → 120 × 1,5 ÷ 1000 × 0,9144 kg per yard


def uid(awalan: str) -> str:
    return f"{awalan}_g2f_{uuid.uuid4().hex[:8]}"


def tambah_hari(tgl: str, n: int) -> str:
    return (_dt.date.fromisoformat(tgl) + _dt.timedelta(days=n)).isoformat()


def hari_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()


def dekat(a, b, tol=0.01):
    return abs(float(a) - float(b)) <= tol


# ═══ Fixture rantai — benang (kg) → tenun → greige (yd) → PFD → celup → jadi (yd) ══════════════════════════════════
# Kontrak: tenun susut 3 % lead time 5 hari; PFD susut 2 % lead time 0 (mitra Pretreat 3 hari); celup susut 4 % lead
# time 7 hari. Tarif 1.000 per satuan hasil. Mitra tenun lead time 0; mitra "Tanpa Waktu" dan kontraknya lead time 0.

@pytest.fixture(scope="module")
async def rantai(db, klien, kepala_admin):
    t = uuid.uuid4().hex[:6]
    d = {k: f"{k}_g2f_{t}" for k in ("tpl", "y", "g", "p", "v", "mA", "mB", "mC", "m0", "kA", "kB", "kC", "k0",
                                      "wh")}
    d["t"] = t
    await db.warehouses.insert_one({"id": d["wh"], "code": f"G2F-{t}", "name": "Gudang Uji G2F", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                                    "zones": [], "created_at": now_iso()})
    await db.product_templates.insert_one({"id": d["tpl"], "name": f"Artikel G2F {t}", "stage": "finished",
                                           "status": "active", "created_at": now_iso()})
    for key, stage, unit, gsm, lebar, tpl in (("y", "yarn", "kg", 0, 0, ""), ("g", "grey", "yard", 120, 1.5, ""),
                                              ("p", "pfd", "yard", 120, 1.5, ""),
                                              ("v", "finished", "yard", 120, 1.5, d["tpl"])):
        await db.products.insert_one({"id": d[key], "sku": f"G2F-{key.upper()}-{t}", "name": f"G2F {stage} {key}",
                                      "stage": stage, "fabric_type": "woven", "gramasi": gsm, "lebar": lebar,
                                      "template_id": tpl, "base_unit": unit, "status": "active",
                                      "lifecycle": "produksi", "created_at": now_iso()})
    await db.makloons.insert_many([
        {"id": d["mA"], "name": f"Penenun G2F {t}", "process_types": ["tenun"], "entity_id": KSC, "status": "active",
         "lead_time_days": 0},
        {"id": d["mB"], "name": f"Pretreat G2F {t}", "process_types": ["pre_treatment"], "entity_id": KSC,
         "status": "active", "lead_time_days": 3},
        {"id": d["mC"], "name": f"Pencelup G2F {t}", "process_types": ["celup"], "entity_id": KSC, "status": "active",
         "lead_time_days": 9},
        {"id": d["m0"], "name": f"Tanpa Waktu G2F {t}", "process_types": ["tenun"], "entity_id": KSC,
         "status": "active", "lead_time_days": 0}])
    for k, mitra, proses, susut, lead in (("kA", "mA", "tenun", 3, 5), ("kB", "mB", "pre_treatment", 2, 0),
                                          ("kC", "mC", "celup", 4, 7), ("k0", "m0", "tenun", 3, 0)):
        await db.supplier_contracts.insert_one({
            "id": d[k], "contract_number": f"KSC/SCT-{k}-{t}", "contract_type": "makloon", "partner_kind": "makloon",
            "partner_id": d[mitra], "process_type": proses, "tariff_basis": "yard", "tariff_rate": 1_000,
            "shrinkage_pct": susut, "lead_time_days": lead, "status": "active", "entity_id": KSC,
            "tariff_qty_source": "output"})
    r = await klien.post(f"/api/product-templates/{d['tpl']}/routes", headers=kepala_admin, json={
        "name": "Benang sampai jadi", "steps": [
            {"kind": "makloon", "stage_code": "tenun", "input_product_id": d["y"], "output_product_id": d["g"],
             "partner_id": d["mA"], "contract_id": d["kA"]},
            {"kind": "makloon", "stage_code": "pfd", "input_product_id": d["g"], "output_product_id": d["p"],
             "partner_id": d["mB"], "contract_id": d["kB"]},
            {"kind": "makloon", "stage_code": "celup", "input_product_id": d["p"], "partner_id": d["mC"],
             "contract_id": d["kC"]}]})
    assert r.status_code == 200, r.text
    return d


def langkah_tenun(d, *, mitra="mA", kontrak="kA"):
    return {"stage_code": "tenun", "process_type": "tenun", "makloon_id": d[mitra], "contract_id": d[kontrak],
            "output_product_id": d["g"]}


def langkah_pfd(d):
    return {"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"],
            "output_product_id": d["p"]}


def langkah_celup(d):
    return {"stage_code": "celup", "process_type": "celup", "makloon_id": d["mC"], "contract_id": d["kC"],
            "output_product_id": d["v"]}


def tiga_langkah(d):
    return [langkah_tenun(d), langkah_pfd(d), langkah_celup(d)]


async def roll_bahan(db, d, material, qty, unit="kg", unit_cost=40_000.0, entity=KSC) -> str:
    """Fixture: satu roll bahan utuh (cadangan bahan SPK mengunci roll utuh — FIX-9)."""
    from services.roll_service import rebuild_balance
    rid = uid("roll")
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": f"R-{rid[-8:]}", "product_id": material, "warehouse_id": d["wh"], "owner_entity_id": entity,
        "entity_id": entity, "unit": unit, "status": "available", "length_initial": float(qty),
        "length_remaining": float(qty), "unit_cost": unit_cost, "base_unit_cost": unit_cost, "grade": "A",
        "lot": f"LOT-{rid[-6:]}", "created_at": now_iso()})
    await rebuild_balance(material, d["wh"], entity)
    return rid


async def buat_spk(klien, h, d, *, material, qty, steps, unit="kg", **lain):
    from db import db
    await roll_bahan(db, d, material, qty, unit)
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers=h, json={
        "mode": "process_only", "material_product_id": material, "material_qty": qty, "material_unit": unit,
        "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "manual_material_reason": "uji G2-F",
        "purpose": {"kind": "stok"}, "steps": steps, **lain})
    assert r.status_code == 200, r.text
    return r.json()


async def kirim(klien, h, d, mko, seq, **lain):
    r = await klien.post(f"/api/makloon-orders/{mko}/issue", headers=h,
                         json={"step_seq": seq, "from_warehouse_id": d["wh"], **lain})
    assert r.status_code == 200, r.text
    return r.json()


@contextmanager
def filter_larik():
    """Penyesuai database tiruan: mongomock belum mendukung `array_filters`. Bentuk yang dipakai `receive_step`
    (`steps.$[s].x` + satu penanda) dan `forward_step` (`steps.$[a].x` + `steps.$[b].y`, dua penanda bersaringan satu
    medan) diterapkan di salinan dokumen lalu ditulis ulang utuh — semantik MongoDB sama untuk satu unsur per penanda.
    Operator selain `$set`/`$push` ditolak (bukan tebakan)."""
    import mongomock.collection as mc
    asli = mc.Collection.update_one

    def update_one(self, filter, update, upsert=False, bypass_document_validation=False, collation=None,
                   array_filters=None, hint=None, session=None, let=None):
        if not array_filters:
            return asli(self, filter, update, upsert=upsert, bypass_document_validation=bypass_document_validation,
                        collation=collation, hint=hint, session=session, let=let)
        penanda: Dict[str, tuple] = {}
        for af in array_filters:
            if len(af) != 1:
                raise NotImplementedError(f"penyesuai uji hanya satu medan per penanda: {af}")
            (kunci, nilai), = af.items()
            p, medan = kunci.split(".", 1)
            penanda[p] = (medan, nilai)
        doc = self.find_one(filter)
        if doc is None:
            return asli(self, {"_id": "__tidak_ada__"}, {"$set": {"x": 1}})
        for op, isi in update.items():
            if op not in ("$set", "$push"):
                raise NotImplementedError(f"penyesuai uji: operator {op}")
            for jalur, v in isi.items():
                if ".$[" not in jalur:
                    tgt, akhir = doc, jalur.split(".")
                    for k in akhir[:-1]:
                        tgt = tgt.setdefault(k, {})
                    if op == "$set":
                        tgt[akhir[-1]] = v
                    else:
                        tgt.setdefault(akhir[-1], []).append(v)
                    continue
                larik, sisa = jalur.split(".$[", 1)
                p, medan_ubah = sisa.split("].", 1)
                medan, nilai = penanda[p]
                for el in doc.get(larik) or []:
                    if el.get(medan) == nilai:
                        if op == "$set":
                            el[medan_ubah] = v
                        else:
                            el.setdefault(medan_ubah, []).append(v)
        return mc.Collection.replace_one(self, {"_id": doc["_id"]}, doc)

    mc.Collection.update_one = update_one
    try:
        yield
    finally:
        mc.Collection.update_one = asli


async def terima(db, mko, seq, qty, **lain):
    """Terima hasil langkah `seq` lewat `receive_step` UTUH (pintu yang dipakai API terima)."""
    from services.makloon_order_service import receive_step
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    with filter_larik():
        await receive_step(mko, seq, {"actual_output_qty": qty, "output_warehouse_id": order["target_warehouse_id"],
                                      "rolls": [{"lot": f"LOT-{mko[-6:]}-{seq}", "length": qty, "grade": "A"}],
                                      **lain}, actor_name="Uji G2-F")
    return await db.makloon_orders.find_one({"id": mko}, {"_id": 0})


async def akan_datang(d, mko):
    from services.stock_figures import incoming_rows
    return [r for r in await incoming_rows([d["v"]], sources=("makloon",)) if r["doc_id"] == mko]


def langkah_ke(o, seq):
    return next(s for s in o["steps"] if int(s["seq"]) == int(seq))


# ═══ Task 1 — tenggat langkah saat kirim + ETA dari tenggat/janji ════════════════════════════════════════════════════

async def test_G2F_T1_U1_tenggat_dari_lead_time_kontrak_lalu_mitra(klien, kepala_admin, db, rantai):
    """Kirim langkah 1 hari ini → tenggat = hari ini + 5 (lead time kontrak tenun), dasar "kontrak". Langkah 1 diterima,
    langkah 2 dikirim → kontrak PFD lead time 0 → lead time mitra Pretreat 3 hari → tenggat hari ini + 3, dasar "mitra".
    Mitra & kontrak tanpa lead time → tanpa tenggat (perilaku hari ini). Langkah yang belum dikirim tidak bertenggat."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    assert not langkah_ke(o, 1).get("due_date")
    o = await kirim(klien, kepala_admin, d, o["id"], 1)
    s1 = langkah_ke(o, 1)
    assert (s1["due_date"], s1["due_lead_days"], s1["due_basis"]) == (tambah_hari(hari_ini(), 5), 5, "kontrak"), s1
    assert not langkah_ke(o, 2).get("due_date")
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert langkah_ke(simpan, 1)["due_date"] == tambah_hari(hari_ini(), 5)
    await terima(db, o["id"], 1, 5421.89)
    o = await kirim(klien, kepala_admin, d, o["id"], 2)
    s2 = langkah_ke(o, 2)
    assert (s2["due_date"], s2["due_lead_days"], s2["due_basis"]) == (tambah_hari(hari_ini(), 3), 3, "mitra"), s2

    o0 = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100,
                        steps=[langkah_tenun(d, mitra="m0", kontrak="k0")])
    o0 = await kirim(klien, kepala_admin, d, o0["id"], 1)
    s = langkah_ke(o0, 1)
    assert s.get("due_date", "") == "" and s.get("due_basis", "") == "" and s.get("due_lead_days", 0) == 0, s


async def test_G2F_T1_U2_teruskan_mitra_ke_mitra_juga_bertenggat(klien, kepala_admin, db, rantai):
    """Teruskan hasil langkah 1 langsung ke mitra langkah 2 (`/steps/1/forward`, dipakai MD) = terima + kirim: langkah 2
    ikut bertenggat hari ini + 3 (mitra Pretreat), sama dengan kirim biasa."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    with filter_larik():
        r = await klien.post(f"/api/makloon-orders/{o['id']}/steps/1/forward", headers=kepala_admin,
                             json={"actual_output_qty": 5400})
    assert r.status_code == 200, r.text
    s2 = langkah_ke(r.json(), 2)
    assert s2["status"] == "issued" and s2["forwarded_from"]["seq"] == 1
    assert (s2["due_date"], s2["due_basis"]) == (tambah_hari(hari_ini(), 3), "mitra"), s2


async def test_G2F_T1_U3_eta_akan_datang_dari_tenggat_dan_janji(klien, kepala_admin, db, rantai):
    """ETA hasil akhir ("barang akan datang", pembantu G1-D `perkiraan_tiba`):
    - langkah 1 dikirim, tenggatnya (fixture) dimajukan ke hari ini + 2 → ETA = +2 + lead langkah 2 (3) + langkah 3 (7)
      = +12, dasar tetap `perkiraan_lead_time` (dulu hari kirim + 5 + 3 + 7 = +15 walau tenggat berubah);
    - janji kirim mitra langkah 1 = hari ini + 4 → ETA = +4 + 3 + 7 = +14, dasar `janji_mitra`;
    - langkah terakhir bertenggat (fixture) → tenggat itu; janji di langkah terakhir menang atas tenggatnya."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    row = (await akan_datang(d, o["id"]))[0]
    assert (row["eta"], row["eta_basis"]) == (tambah_hari(hari_ini(), 15), "perkiraan_lead_time"), row
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 1},
                                       {"$set": {"steps.$.due_date": tambah_hari(hari_ini(), 2)}})
    row = (await akan_datang(d, o["id"]))[0]
    assert (row["eta"], row["eta_basis"]) == (tambah_hari(hari_ini(), 12), "perkiraan_lead_time"), row
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 1},
                                       {"$set": {"steps.$.promised_date": tambah_hari(hari_ini(), 4)}})
    row = (await akan_datang(d, o["id"]))[0]
    assert (row["eta"], row["eta_basis"]) == (tambah_hari(hari_ini(), 14), "janji_mitra"), row
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 3}, {"$set": {"steps.$.due_date": "2026-12-24"}})
    row = (await akan_datang(d, o["id"]))[0]
    assert (row["eta"], row["eta_basis"]) == ("2026-12-24", "tenggat"), row
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 3},
                                       {"$set": {"steps.$.promised_date": "2026-12-28"}})
    row = (await akan_datang(d, o["id"]))[0]
    assert (row["eta"], row["eta_basis"]) == ("2026-12-28", "janji_mitra"), row


# ═══ Task 2 — catat progres mitra (izin `makloon_order.update`) ═══════════════════════════════════════════════════════

def url_progres(mko, seq):
    return f"/api/makloon-wip/{mko}/steps/{seq}/progress"


async def spk_di_mitra(klien, h, d, qty=1000):
    o = await buat_spk(klien, h, d, material=d["y"], qty=qty, steps=tiga_langkah(d))
    return await kirim(klien, h, d, o["id"], 1)


async def test_G2F_T2_U1_peran_tanpa_acuan_mencatat_progres_dan_janji(klien, kepala_admin, db, rantai, akun, sesi,
                                                                     peran_tanpa_acuan):
    """MD/Admin Gudang (O10-2) — peran kustom Tanpa Acuan berizin `makloon_order.view` + `update` mencatat "60 %, 1.200 kg
    sudah ditenun, janji kirim hari ini + 4". Langkah menyimpan catatan (pelaku, persen, qty, janji) + ringkasannya; Riwayat
    SPK memuat kalimatnya; ETA akan datang mengikuti janji: +4 + 3 + 7 = +14 (dasar janji mitra)."""
    d = rantai
    o = await spk_di_mitra(klien, kepala_admin, d)
    rid = await peran_tanpa_acuan({"makloon_order": ["view", "update"]}, label="Pencatat Progres G2F")
    u = await akun(rid)
    h = await sesi(u)
    janji = tambah_hari(hari_ini(), 4)
    r = await klien.post(url_progres(o["id"], 1), headers=h, json={
        "progress_pct": 60, "qty_done": 1200, "promised_date": janji, "note": "Mesin tenun kedua menyusul"})
    assert r.status_code == 200, r.text
    s1 = langkah_ke(r.json(), 1)
    assert (s1["progress_pct"], s1["promised_date"]) == (60, janji)
    (cat,) = s1["progress_notes"]
    assert (cat["pct"], cat["qty_done"], cat["promised_date"], cat["by"], cat["note"]) == (
        60, 1200.0, janji, u["name"], "Mesin tenun kedua menyusul"), cat
    assert cat["by_id"] == u["id"] and cat["at"] and s1["progress_at"] == cat["at"]
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    ev = [t for t in simpan["timeline"] if t.get("event") == "progress"]
    assert len(ev) == 1 and "progres 60%" in ev[0]["note"] and "janji kirim" in ev[0]["note"], ev
    assert u["name"] in ev[0]["note"] and "Mesin tenun kedua menyusul" in ev[0]["note"]
    row = (await akan_datang(d, o["id"]))[0]
    assert (row["eta"], row["eta_basis"]) == (tambah_hari(hari_ini(), 14), "janji_mitra"), row
    # catatan kedua: hanya persen → janji tetap yang lama, dua catatan tersimpan berurutan
    r = await klien.post(url_progres(o["id"], 1), headers=h, json={"progress_pct": 80, "note": ""})
    assert r.status_code == 200, r.text
    s1 = langkah_ke(r.json(), 1)
    assert (s1["progress_pct"], s1["promised_date"], len(s1["progress_notes"])) == (80, janji, 2)


async def test_G2F_T2_U2_tanpa_izin_ditolak(klien, kepala_admin, db, rantai, akun, sesi, peran_tanpa_acuan,
                                            peran_manajer_kosong, peran_sopir):
    """Manajer Kosong (acuan Manajer, semua modul "Tidak ada") → 403; Tanpa Acuan `makloon_order.view` saja → 403 dengan
    kalimat manusia (tanpa kode izin); Sopir → 403. Langkah tidak berubah."""
    d = rantai
    o = await spk_di_mitra(klien, kepala_admin, d, qty=200)
    hanya_lihat = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Lihat Makloon G2F")
    for peran in (await peran_manajer_kosong(), hanya_lihat, peran_sopir):
        h = await sesi(await akun(peran))
        r = await klien.post(url_progres(o["id"], 1), headers=h, json={"progress_pct": 10, "note": "uji"})
        assert r.status_code == 403, (peran, r.text)
        assert "makloon_order" not in r.json()["detail"], r.text
    s1 = langkah_ke(await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0}), 1)
    assert not s1.get("progress_notes")


async def test_G2F_T2_U3_validasi(klien, kepala_admin, db, rantai):
    """Langkah belum dikirim → 409 (progres hanya untuk kain yang sedang di mitra); persen 120 → 422; janji kirim
    sebelum tanggal kirim → 400; tanpa isian apa pun → 400; SPK tidak ada → 404."""
    d = rantai
    o = await spk_di_mitra(klien, kepala_admin, d, qty=300)
    r = await klien.post(url_progres(o["id"], 2), headers=kepala_admin, json={"progress_pct": 10})
    assert r.status_code == 409 and "langkah 2" in r.json()["detail"].lower(), r.text
    r = await klien.post(url_progres(o["id"], 1), headers=kepala_admin, json={"progress_pct": 120})
    assert r.status_code == 422, r.text
    r = await klien.post(url_progres(o["id"], 1), headers=kepala_admin,
                         json={"promised_date": tambah_hari(hari_ini(), -1)})
    assert r.status_code == 400 and "janji kirim" in r.json()["detail"].lower(), r.text
    r = await klien.post(url_progres(o["id"], 1), headers=kepala_admin, json={"note": "  "})
    assert r.status_code == 400, r.text
    r = await klien.post(url_progres("mko_tidak_ada", 1), headers=kepala_admin, json={"progress_pct": 5})
    assert r.status_code == 404, r.text
    s1 = langkah_ke(await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0}), 1)
    assert not s1.get("progress_notes")


# ═══ Task 3 — posisi WIP di mitra ═════════════════════════════════════════════════════════════════════════════════════

async def posisi(klien, h, **params):
    r = await klien.get("/api/makloon-wip", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def baris_spk(j, mko, seq=None):
    return [x for x in j["items"] if x["mko_id"] == mko and (seq is None or x["seq"] == seq)]


async def test_G2F_T3_U1_baris_posisi_kirim_dan_kembali_sebagian(klien, kepala_admin, db, rantai):
    """1.000 kg benang @ Rp 40.000 (satu roll) dikirim ke penenun hari ini → satu baris: dikirim 1.000 kg / 1 roll, sisa di
    mitra 1.000 kg / 1 roll, umur 0 hari, tenggat +5 (kontrak, "aman": 5 > 2 hari peringatan), nilai di mitra
    1.000 × 40.000 = Rp 40.000.000 = nilai bahan dikirim, jasa diterima 0, estimasi hasil langkah = estimasi SPK
    (970 kg ÷ 0,164592 = 5.893,361 yd). Kiriman sebagian ditahan 2.000 yd / 2 roll (fixture) → kembali 2.000 yd / 2 roll;
    sisa di mitra tidak berubah (bahan baru dikonsumsi saat kiriman akhir)."""
    d = rantai
    o = await spk_di_mitra(klien, kepala_admin, d)
    j = await posisi(klien, kepala_admin, q=o["mko_number"])
    (b,) = baris_spk(j, o["id"])
    assert (b["seq"], b["step_count"], b["stage_label"], b["makloon_id"]) == (1, 3, langkah_ke(o, 1)["stage_label"],
                                                                              d["mA"])
    assert (b["dikirim_qty"], b["dikirim_roll"], b["sisa_qty"], b["sisa_roll"], b["input_unit"]) == (
        1000.0, 1, 1000.0, 1, "kg"), b
    assert (b["kembali_qty"], b["kembali_roll"], b["umur_hari"], b["kirim_tanggal"]) == (0.0, 0, 0, hari_ini())
    assert (b["due_date"], b["due_basis"], b["sisa_hari"], b["status_tenggat"]) == (
        tambah_hari(hari_ini(), 5), "kontrak", 5, "aman"), b
    assert (b["nilai_di_mitra"], b["nilai_bahan_dikirim"], b["jasa_diterima"]) == (40_000_000.0, 40_000_000.0, 0.0)
    assert dekat(b["estimasi_hasil"], 5893.361) and b["output_unit"] == "yard"
    assert b["posisi"].startswith(f"Di Penenun G2F {d['t']} · langkah 1/3 · 0 hari · tenggat ")
    assert j["nilai_terlihat"] is True and j["ringkasan"]["baris"] == 1 and j["ringkasan"]["aman"] == 1
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 1}, {"$set": {"steps.$.partial_receipts": [
        {"grn_id": uid("grn"), "grn_number": "GRN-UJI", "out_qty": 2000.0, "posted": False, "warehouse_id": d["wh"],
         "rolls": [{"lot": "L1", "length": 1000.0}, {"lot": "L2", "length": 1000.0}]}]}})   # fixture: ditahan
    (b,) = baris_spk(await posisi(klien, kepala_admin, q=o["mko_number"]), o["id"])
    assert (b["kembali_qty"], b["kembali_roll"], b["sisa_qty"], b["sisa_roll"]) == (2000.0, 2, 1000.0, 1), b


async def test_G2F_T3_U2_nilai_di_mitra_bahan_plus_jasa_diterima(klien, kepala_admin, db, rantai):
    """Akrual (§2.2 audit, O9-1): langkah 1 diterima 5.421,89 yd, jasa tenun Rp 1.000/yd = Rp 5.421.890 → nilai greige =
    40.000.000 + 5.421.890 = Rp 45.421.890 walau penenun belum dibayar. Roll greige itu dikirim ke langkah 2 → baris
    langkah 2: nilai di mitra = 5.421,89 × 8.377,5012 (biaya per yard roll, disimpan 4 desimal: 45.421.890 ÷ 5.421,89)
    = Rp 45.421.889,98 — angka yang sama dengan jurnal kirim langkah 2 (Dr 1-1350); langkah 1 tidak lagi di daftar.
    G2-fix (tinjauan akhir makloon I3, rencana T3 "bahan + jasa") — rincian dipisah: jasa = 45.421.889,98 ×
    5.421.890 ÷ 45.421.890 = Rp 5.421.890,00; bahan = 45.421.889,98 − 5.421.890,00 = Rp 39.999.999,98 (dulu "bahan"
    = nilai roll yang sudah memuat jasa)."""
    d = rantai
    o = await spk_di_mitra(klien, kepala_admin, d)
    o = await terima(db, o["id"], 1, 5421.89)
    roll_ids = [x["roll_id"] for x in langkah_ke(o, 1)["lots"]]
    await kirim(klien, kepala_admin, d, o["id"], 2, roll_ids=roll_ids)
    j = await posisi(klien, kepala_admin, q=o["mko_number"])
    assert baris_spk(j, o["id"], 1) == []
    (b,) = baris_spk(j, o["id"], 2)
    assert (b["dikirim_qty"], b["sisa_qty"], b["sisa_roll"], b["input_unit"]) == (5421.89, 5421.89, 1, "yard"), b
    assert (b["nilai_di_mitra"], b["nilai_bahan_dikirim"]) == (45_421_889.98, 39_999_999.98), b
    assert b["jasa_diterima"] == 5_421_890.0
    assert (b["due_date"], b["due_basis"]) == (tambah_hari(hari_ini(), 3), "mitra")


async def test_G2F_T3_U3_buku_besar_sejalan_dan_nilai_tersembunyi(klien, kepala_admin, db, rantai, akun, sesi,
                                                                  peran_tanpa_acuan):
    """Informasi (rekonsiliasi penuh = MK-1): baris PT KSC = Σ nilai roll di mitra + jasa murni tertunda vs saldo akun WIP
    makloon (1-1350). Kirim 250 kg @ 40.000 → saldo akun dan nilai di mitra sama-sama naik Rp 10.000.000; selisih tidak
    berubah; selisih = saldo − (nilai + tertunda). Peran berizin lihat makloon tanpa izin lihat HPP: nilai tidak dikirim
    (None), ringkasan per mitra tanpa nilai, baris buku besar tidak ada; dengan `costing.view` nilai terlihat."""
    d = rantai
    sebelum = next(x for x in (await posisi(klien, kepala_admin))["buku_besar"] if x["entity_id"] == KSC)
    assert sebelum["akun"] == "1-1350"
    o = await spk_di_mitra(klien, kepala_admin, d, qty=250)
    j = await posisi(klien, kepala_admin)
    sesudah = next(x for x in j["buku_besar"] if x["entity_id"] == KSC)
    assert dekat(sesudah["saldo_akun"] - sebelum["saldo_akun"], 10_000_000)
    assert dekat(sesudah["nilai_di_mitra"] - sebelum["nilai_di_mitra"], 10_000_000)
    assert dekat(sesudah["selisih"], sebelum["selisih"])
    assert dekat(sesudah["selisih"], sesudah["saldo_akun"] - sesudah["nilai_di_mitra"] - sesudah["jasa_murni_tertunda"])

    lihat = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau Makloon G2F")
    h = await sesi(await akun(lihat))
    j = await posisi(klien, h, q=o["mko_number"])
    (b,) = baris_spk(j, o["id"])
    assert j["nilai_terlihat"] is False and j["buku_besar"] is None
    assert (b["nilai_di_mitra"], b["nilai_bahan_dikirim"], b["jasa_diterima"]) == (None, None, None)
    assert all(m["nilai_di_mitra"] is None for m in j["per_mitra"])
    assert b["sisa_qty"] == 250.0   # qty tetap terlihat
    # G3-C (M41 b) — izin lihat HPP berlaku bersama kelompok nominal harga pokok (peran kustom baru diberi eksplisit).
    hpp = await peran_tanpa_acuan({"makloon_order": ["view"], "costing": ["view"], "nominal": ["harga_pokok"]},
                                  label="Pantau Makloon HPP G2F")
    h2 = await sesi(await akun(hpp))
    (b,) = baris_spk(await posisi(klien, h2, q=o["mko_number"]), o["id"])
    assert b["nilai_di_mitra"] == 10_000_000.0
    r = await klien.get("/api/makloon-wip", headers=await sesi(await akun("driver")))
    assert r.status_code == 403, r.text


async def _spk_fixture(db, d, *, nomor, mitra, nama_mitra, kirim_hari_lalu=0, tenggat=None, entity=KSC, qty=300.0):
    """Fixture: SPK satu langkah berstatus di mitra + satu roll `subcon` (qty kg × Rp 1.000)."""
    mko = uid("mko")
    kirim = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=kirim_hari_lalu)).isoformat()
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": nomor, "entity_id": entity, "status": "in_process", "line_code": "",
        "final_output_name": "Greige uji", "timeline": [], "created_at": now_iso(), "steps": [{
            "seq": 1, "status": "issued", "issue_ref": f"{mko}:1", "issued_at": kirim, "makloon_id": mitra,
            "makloon_name": nama_mitra, "stage_label": "Tenun", "input_name": "Benang uji", "input_unit": "kg",
            "input_qty": qty, "output_unit": "yard", "expected_output_qty": qty * 5, "material_value": qty * 1000,
            "due_date": tenggat or "", "due_basis": "kontrak" if tenggat else ""}]})
    await db.inventory_rolls.insert_one({
        "id": uid("roll"), "roll_no": f"RS-{mko[-6:]}", "product_id": d["y"], "warehouse_id": d["wh"],
        "owner_entity_id": entity, "entity_id": entity, "unit": "kg", "status": "subcon", "length_initial": qty,
        "length_remaining": qty, "unit_cost": 1000.0, "lot": f"LS-{mko[-6:]}", "created_at": now_iso(),
        "bucket_ref": {"type": "subcon", "id": f"{mko}:1", "mko_id": mko, "step": 1}})
    return mko


async def test_G2F_T3_U4_saring_urut_per_mitra_dan_cakupan_pt(klien, kepala_admin, db, rantai):
    """Fixture: mitra X dua SPK (kirim 9 hari lalu tenggat kemarin = lewat; kirim 2 hari lalu tenggat +1 = mendekati
    karena ≤ 2 hari), mitra Y satu SPK tanpa tenggat (kirim 4 hari lalu), dan satu SPK PT KANDA (tidak terlihat dari sesi
    KSC). Saring `tenggat=lewat` → hanya X-1; `makloon_id=X` → 2 baris; urut umur → X-1 (9), Y (4), X-2 (2); urut tenggat →
    X-1 (−1), X-2 (+1), Y (tanpa, terakhir). Ringkasan per mitra X: 2 SPK, sisa 300 + 200 = 500 kg, 2 roll,
    Rp 500.000, 1 lewat."""
    d = rantai
    t = d["t"]
    mx, my = f"mX_g2f_{t}", f"mY_g2f_{t}"
    x1 = await _spk_fixture(db, d, nomor=f"U4X1-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", kirim_hari_lalu=9,
                            tenggat=tambah_hari(hari_ini(), -1))
    x2 = await _spk_fixture(db, d, nomor=f"U4X2-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", kirim_hari_lalu=2,
                            tenggat=tambah_hari(hari_ini(), 1), qty=200.0)
    y1 = await _spk_fixture(db, d, nomor=f"U4Y1-{t}", mitra=my, nama_mitra=f"Mitra Y {t}", kirim_hari_lalu=4)
    kd = await _spk_fixture(db, d, nomor=f"U4KD-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", entity=KANDA)
    j = await posisi(klien, kepala_admin, q=f"U4")
    ids = [x["mko_id"] for x in j["items"]]
    assert kd not in ids and set(ids) == {x1, x2, y1}, ids
    assert ids == [x1, y1, x2]   # urut bawaan: umur terlama dulu
    st = {x["mko_id"]: x["status_tenggat"] for x in j["items"]}
    assert st == {x1: "lewat", x2: "mendekati", y1: "tanpa"}
    assert (j["ringkasan"]["lewat"], j["ringkasan"]["mendekati"], j["ringkasan"]["tanpa"]) == (1, 1, 1)
    assert [x["mko_id"] for x in (await posisi(klien, kepala_admin, q="U4", tenggat="lewat"))["items"]] == [x1]
    assert [x["mko_id"] for x in (await posisi(klien, kepala_admin, q="U4", sort="tenggat"))["items"]] == [x1, x2, y1]
    j = await posisi(klien, kepala_admin, makloon_id=mx)
    assert {x["mko_id"] for x in j["items"]} == {x1, x2}
    (px,) = [m for m in j["per_mitra"] if m["makloon_id"] == mx]
    assert (px["spk"], px["sisa"], px["sisa_roll"], px["nilai_di_mitra"], px["lewat"]) == (
        2, [{"unit": "kg", "qty": 500.0}], 2, 500_000.0, 1), px
    assert [x["mko_id"] for x in (await posisi(klien, kepala_admin, q=f"Mitra Y {t}"))["items"]] == [y1]
    semua = await posisi(klien, kepala_admin, entity_id="all", q="U4")
    assert kd in [x["mko_id"] for x in semua["items"]]


# ═══ Task 4 — rantai lintas SPK ═══════════════════════════════════════════════════════════════════════════════════════

async def rantai_spk(klien, h, mko):
    r = await klien.get(f"/api/makloon-wip/rantai/{mko}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_G2F_T4_U1_spk_tenun_lalu_spk_celup_satu_rantai(klien, kepala_admin, db, rantai):
    """O10-3 (SPK terpisah per tahap): SPK A benang → greige (tenun) diterima 5.893 yd (estimasi 5.893,361, dalam
    toleransi) → roll greige (asal A; karantina QC diputus lolos — fixture). SPK B greige → PFD → jadi mengirim roll itu
    ke Pretreat. Rantai dibaca dari roll (bukan tebakan produk): rantai A = rantai B = [A tingkat 0, B tingkat 1]; posisi
    B "Di Pretreat … · langkah 1/2 · 0 hari · tenggat …", A "Selesai". Baris posisi langkah B memuat induk A."""
    from services.roll_service import rebuild_balance
    d = rantai
    a = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=[langkah_tenun(d)])
    await kirim(klien, kepala_admin, d, a["id"], 1)
    a = await terima(db, a["id"], 1, 5893)
    assert a["status"] == "completed", a["status"]
    roll_a = [x["roll_id"] for x in langkah_ke(a, 1)["lots"]]
    await db.inventory_rolls.update_many({"id": {"$in": roll_a}}, {"$set": {"status": "available"}})   # fixture: QC lolos
    await rebuild_balance(d["g"], d["wh"], KSC)
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
        "mode": "process_only", "material_product_id": d["g"], "material_qty": 5893, "material_unit": "yard",
        "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "manual_material_reason": "uji G2-F rantai",
        "purpose": {"kind": "stok"}, "steps": [langkah_pfd(d), langkah_celup(d)]})
    assert r.status_code == 200, r.text
    b = r.json()
    await kirim(klien, kepala_admin, d, b["id"], 1, roll_ids=roll_a)
    for asal in (a["id"], b["id"]):
        j = await rantai_spk(klien, kepala_admin, asal)
        assert [(n["mko_id"], n["tingkat"]) for n in j["nodes"]] == [(a["id"], 0), (b["id"], 1)], j
        assert j["tersambung"] is True
        na, nb = j["nodes"]
        assert na["anak"] == [b["id"]] and nb["induk"] == [a["id"]]
        assert na["posisi"] == "Selesai"
        assert nb["posisi"].startswith(f"Di Pretreat G2F {d['t']} · langkah 1/2 · 0 hari · tenggat "), nb["posisi"]
        assert [s["stage_label"] for s in nb["langkah"]] == [s["stage_label"] for s in b["steps"]]
    (row,) = baris_spk(await posisi(klien, kepala_admin, q=b["mko_number"]), b["id"])
    assert row["rantai"] == {"induk": [{"mko_id": a["id"], "mko_number": a["mko_number"]}], "anak": []}, row["rantai"]


async def test_G2F_T4_U2_teruskan_dalam_satu_spk_bukan_rantai(klien, kepala_admin, db, rantai):
    """Teruskan langkah 1 → 2 di dalam SPK yang sama: roll langkah 2 berasal dari SPK itu sendiri → bukan induk dirinya;
    rantai = satu node, `tersambung` false; baris langkah 2 tanpa induk/anak. SPK tanpa hubungan apa pun juga satu node."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=500, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    with filter_larik():
        r = await klien.post(f"/api/makloon-orders/{o['id']}/steps/1/forward", headers=kepala_admin,
                             json={"actual_output_qty": 2700})
    assert r.status_code == 200, r.text
    j = await rantai_spk(klien, kepala_admin, o["id"])
    assert [n["mko_id"] for n in j["nodes"]] == [o["id"]] and j["tersambung"] is False
    assert j["nodes"][0]["induk"] == [] and j["nodes"][0]["anak"] == []
    (row,) = baris_spk(await posisi(klien, kepala_admin, q=o["mko_number"]), o["id"])
    assert row["seq"] == 2 and row["rantai"] == {"induk": [], "anak": []}
    r = await klien.get("/api/makloon-wip/rantai/mko_tidak_ada", headers=kepala_admin)
    assert r.status_code == 404, r.text


# ═══ Task 5 — peringatan mendekati / lewat tenggat ══════════════════════════════════════════════════════════════════

K_PERINGATAN = "makloon.peringatan_sebelum_tenggat_hari"


async def simpan_cfg(klien, h, key, value, scope_type="global", scope_id=""):
    r = await klien.put("/api/config/values", headers=h, json={"items": [
        {"key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id, "reason": "uji G2-F"}]})
    assert r.status_code == 200, r.text


async def pulihkan_cfg(klien, h, key, *pt):
    for eid in pt:
        r = await klien.post("/api/config/values/clear", headers=h,
                             json={"key": key, "scope_type": "entity", "scope_id": eid, "reason": "pulihkan"})
        assert r.status_code == 200, r.text
    r = await klien.post("/api/config/values/reset", headers=h,
                         json={"key": key, "scope_type": "global", "reason": "pulihkan"})
    assert r.status_code == 200, r.text


async def jalankan_job():
    from services import scheduler_service as sch
    return await sch.JOB_MAP["makloon_tenggat_reminder"]["fn"]()


async def notif_spk(db, mko, user_id=None):
    q: Dict[str, Any] = {"type": "makloon_tenggat", "ref": {"$regex": f"^mko_tenggat:{mko}:"}}
    if user_id:
        q["recipient_user"] = user_id
    return await db.notifications.find(q, {"_id": 0}).to_list(100)


async def test_G2F_T5_U1_job_terdaftar_dan_penerima_bawaan(db):
    """Job harian `makloon_tenggat_reminder` terdaftar (pengingat "makloon_tenggat", ambang kunci peringatan); bawaan
    penerima = semua pemegang izin `makloon_order.update` (bukan nama peran)."""
    from services import reminder_policy as rp
    from services import scheduler_service as sch
    job = sch.JOB_MAP["makloon_tenggat_reminder"]
    assert job["kind"] == "daily" and job["link"] == "makloon-wip"
    assert sch.JOB_REMINDERS["makloon_tenggat_reminder"] == ("makloon_tenggat",)
    assert sch.JOB_THRESHOLDS["makloon_tenggat_reminder"] == (K_PERINGATAN,)
    assert "makloon_tenggat" in rp.PENGINGAT
    assert await rp.recipients_for("makloon_tenggat", KSC) == {
        "reminder": "makloon_tenggat", "mode": "izin", "roles": [], "permission": "makloon_order.update"}


async def test_G2F_T5_U2_mendekati_dan_lewat_ke_pemegang_izin_sekali(klien, kepala_admin, db, rantai, akun,
                                                                     peran_tanpa_acuan):
    """Tenggat +2 (bawaan peringatan 2 hari) → "mendekati"; tenggat kemarin → "lewat". Pemegang `makloon_order.update`
    (peran kustom tanpa acuan) menerima masing-masing satu; pemegang `view` saja tidak menerima. Job dua kali → tetap satu
    per orang per jenis. Tenggat +3 (di luar 2 hari) tidak diperingatkan."""
    d = rantai
    t = d["t"]
    urus = await akun(await peran_tanpa_acuan({"makloon_order": ["view", "update"]}, label="Urus Makloon U2 G2F"))
    lihat = await akun(await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Lihat Makloon U2 G2F"))
    dekat_ = await _spk_fixture(db, d, nomor=f"T5D-{t}", mitra="mT5", nama_mitra="Pencelup T5",
                                tenggat=tambah_hari(hari_ini(), 2))
    lewat = await _spk_fixture(db, d, nomor=f"T5L-{t}", mitra="mT5", nama_mitra="Pencelup T5", kirim_hari_lalu=6,
                               tenggat=tambah_hari(hari_ini(), -1))
    aman = await _spk_fixture(db, d, nomor=f"T5A-{t}", mitra="mT5", nama_mitra="Pencelup T5",
                              tenggat=tambah_hari(hari_ini(), 3))
    for _ in range(2):
        res = await jalankan_job()
        assert res["scanned"] >= 3, res
    (n1,) = await notif_spk(db, dekat_, urus["id"])
    (n2,) = await notif_spk(db, lewat, urus["id"])
    assert n1["ref"] == f"mko_tenggat:{dekat_}:1:dekat:{tambah_hari(hari_ini(), 2)}#{urus['id']}"
    assert n1["title"] == f"Makloon mendekati tenggat — T5D-{t} langkah 1"
    assert "Tenun di Pencelup T5" in n1["body"] and "2 hari lagi" in n1["body"] and "300 kg" in n1["body"], n1["body"]
    assert n2["title"] == f"Makloon lewat tenggat — T5L-{t} langkah 1" and "lewat 1 hari" in n2["body"]
    assert (n1["severity"], n2["severity"], n1["link"], n2["entity_id"]) == ("info", "warning", "makloon-wip", KSC)
    assert await notif_spk(db, aman) == []
    assert await notif_spk(db, dekat_, lihat["id"]) == [] and await notif_spk(db, lewat, lihat["id"]) == []


async def test_G2F_T5_U3_hari_peringatan_per_pt(klien, kepala_admin, db, rantai, akun, peran_tanpa_acuan):
    """KSC 0 hari → tenggat +2 di KSC tidak diperingatkan (hanya lewat yang dikirim); KANDA tetap bawaan 2 → tenggat +2
    di KANDA diperingatkan ke pemegang izin yang bertugas di KANDA. KSC 5 → tenggat +4 di KSC diperingatkan."""
    d = rantai
    t = d["t"]
    rid = await peran_tanpa_acuan({"makloon_order": ["view", "update"]}, label="Urus Makloon U3 G2F")
    u_ksc = await akun(rid)
    u_kd = await akun(rid, entitas=(KANDA,))
    try:
        await simpan_cfg(klien, kepala_admin, K_PERINGATAN, 0, "entity", KSC)
        ksc2 = await _spk_fixture(db, d, nomor=f"T5K2-{t}", mitra="mT5b", nama_mitra="Mitra T5b",
                                  tenggat=tambah_hari(hari_ini(), 2))
        kd2 = await _spk_fixture(db, d, nomor=f"T5KD-{t}", mitra="mT5b", nama_mitra="Mitra T5b", entity=KANDA,
                                 tenggat=tambah_hari(hari_ini(), 2))
        await jalankan_job()
        assert await notif_spk(db, ksc2) == []
        (n,) = await notif_spk(db, kd2, u_kd["id"])
        assert n["entity_id"] == KANDA and await notif_spk(db, kd2, u_ksc["id"]) == []
        await simpan_cfg(klien, kepala_admin, K_PERINGATAN, 5, "entity", KSC)
        ksc4 = await _spk_fixture(db, d, nomor=f"T5K4-{t}", mitra="mT5b", nama_mitra="Mitra T5b",
                                  tenggat=tambah_hari(hari_ini(), 4))
        await jalankan_job()
        assert len(await notif_spk(db, ksc4, u_ksc["id"])) == 1
        j = await posisi(klien, kepala_admin, q=f"T5K4-{t}")
        assert j["items"][0]["status_tenggat"] == "mendekati" and j["hari_peringatan"][KSC] == 5
    finally:
        await pulihkan_cfg(klien, kepala_admin, K_PERINGATAN, KSC)


async def test_G2F_T5_U4_tabel_penerima_bisa_diubah(klien, kepala_admin, db, rantai, akun):
    """Tabel penerima pengingat (`notif.reminder_recipients`) baris "makloon_tenggat" → mode peran Gudang: pengingat
    dikirim ke peran itu (bawaan KP-T7: satu peran = `recipient_role`), bukan lagi per pemegang izin."""
    from services import reminder_policy as rp
    d = rantai
    t = d["t"]
    bawaan = [dict(r) for r in rp.BAWAAN_PENERIMA if r["reminder"] != "makloon_tenggat"]
    try:
        await simpan_cfg(klien, kepala_admin, "notif.reminder_recipients",
                         bawaan + [{"reminder": "makloon_tenggat", "mode": "peran", "roles": ["warehouse"],
                                    "permission": ""}])
        mko = await _spk_fixture(db, d, nomor=f"T5R-{t}", mitra="mT5c", nama_mitra="Mitra T5c",
                                 tenggat=tambah_hari(hari_ini(), -2))
        await jalankan_job()
        (n,) = await notif_spk(db, mko)
        assert (n["recipient_role"], n["recipient_user"]) == ("warehouse", None), n
    finally:
        await pulihkan_cfg(klien, kepala_admin, "notif.reminder_recipients")


# ═══ Task 6 — skor mitra tepat waktu (peta dampak) ═══════════════════════════════════════════════════════════════════

async def test_G2F_T6_U1_skor_mitra_tepat_waktu(db, rantai):
    """Kinerja mitra (docstring lama menyebut "on-time" tanpa menghitungnya): mitra dengan langkah diterima bertenggat —
    satu diterima sebelum tenggat (tepat), satu sesudah (terlambat) — dan satu langkah diterima tanpa tenggat (tidak
    dihitung) → `due_steps` 2, `on_time_steps` 1, `on_time_rate` 0,5. Mitra tanpa langkah bertenggat → rasio `None`."""
    from services.makloon_service import compute_makloon_scorecard
    d = rantai
    mk, mk0 = f"mOT_g2f_{d['t']}", f"mOT0_g2f_{d['t']}"
    await db.makloons.insert_many([{"id": mk, "name": "Mitra Tepat Waktu", "entity_id": KSC, "status": "active"},
                                   {"id": mk0, "name": "Mitra Tanpa Tenggat", "entity_id": KSC, "status": "active"}])

    def langkah(mitra, due, diterima):
        return {"seq": 1, "makloon_id": mitra, "status": "received", "input_qty": 100, "actual_output_qty": 95,
                "expected_output_qty": 95, "due_date": due, "received_at": diterima}
    await db.makloon_orders.insert_many([
        {"id": uid("mko"), "mko_number": "OT1", "entity_id": KSC, "status": "completed", "created_at": now_iso(),
         "steps": [langkah(mk, "2026-11-10", "2026-11-10T09:00:00+00:00")]},     # 10 Nov 16.00 WIB = tepat
        {"id": uid("mko"), "mko_number": "OT2", "entity_id": KSC, "status": "completed", "created_at": now_iso(),
         "steps": [langkah(mk, "2026-11-10", "2026-11-10T18:00:00+00:00")]},     # 11 Nov 01.00 WIB = terlambat
        {"id": uid("mko"), "mko_number": "OT3", "entity_id": KSC, "status": "completed", "created_at": now_iso(),
         "steps": [langkah(mk, "", "2026-11-20T03:00:00+00:00")]},
        {"id": uid("mko"), "mko_number": "OT4", "entity_id": KSC, "status": "completed", "created_at": now_iso(),
         "steps": [langkah(mk0, "", "2026-11-20T03:00:00+00:00")]}])
    m = (await compute_makloon_scorecard(mk))["metrics"]
    assert (m["due_steps"], m["on_time_steps"], m["on_time_rate"]) == (2, 1, 0.5), m
    m0 = (await compute_makloon_scorecard(mk0))["metrics"]
    assert (m0["due_steps"], m0["on_time_steps"], m0["on_time_rate"]) == (0, 0, None), m0
