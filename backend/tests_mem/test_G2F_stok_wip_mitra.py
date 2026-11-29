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
