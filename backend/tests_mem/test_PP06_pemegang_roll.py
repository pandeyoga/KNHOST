"""PP-06 — satu roll hanya punya satu pemegang.

Hitungan tangan (roll 50 m, modal 4.000 per meter):
  disisihkan untuk toko A      → produksi, antar-PT, makloon, contoh, perbaikan, dan pesanan toko B ditolak; pesanan toko A boleh;
  R1 dipesan utuh lalu ditahan → pesanan 100 memegang R2 + R3, R1 Ditahan, sales dikabari;
  gagal QC di atas truk        → truknya tidak berangkat; surat jalannya dibatalkan → R1 tetap tertahan dan tidak naik surat jalan kedua;
  perbaikan roll menunggu QC   → pulang ke antrean QC, bukan ke stok jual;
  produksi rencana 60          → jadi 40 + 15 = 55, bahan 60 dari roll yang ditandai, HPP (60 × 4.000 + 55 × 1.000) / 55 = 5.363,6364, menunggu QC;
  usulan hapus 2 BS, 1 habis   → yang habis dilewati dengan catatan, yang lain tetap dihapus.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_prn import larik_tapis
from services import pemegang_roll as pg
from services import roll_hold_service as rh
from services import roll_state as rs
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, barang, pesan, sj, uid

pytestmark = pytest.mark.anyio
UJI = {"id": "usr_pp06", "name": "Lestari", "role": "admin"}
ALASAN = "Sudah diperiksa ulang, kainnya bagus"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def rolls(db, pid: str) -> list:
    return [r async for r in db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("roll_no", 1)]


async def satu(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def atur(db, rid: str, **kolom) -> dict:
    from services.roll_service import rebuild_balance
    await db.inventory_rolls.update_one({"id": rid}, {"$set": kolom})
    r = await satu(db, rid)
    await rebuild_balance(r["product_id"], r["warehouse_id"], r["owner_entity_id"])
    return r


async def galat(kerja) -> str:
    """Kalimat galatnya; pekerjaan yang ternyata berhasil = uji gagal."""
    try:
        hasil = await kerja
    except HTTPException as exc:
        return exc.detail if isinstance(exc.detail, str) else exc.detail.get("message") or str(exc.detail)
    except Exception as exc:  # noqa: BLE001 — galat layanan (RepairError, LotError, kekurangan bahan)
        return str(exc)
    raise AssertionError(f"seharusnya ditolak, ternyata: {hasil}")


async def _ke_bs(db, rid: str):
    from services import bs_regrade
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    return await bs_regrade.turunkan_ke_bs(roll_ids=[rid], hasil="roll", alasan="Sobek di tengah", actor=admin, kunci=uid("k"))


# ── PG-923, PG-735: roll sisihan hanya untuk pemiliknya ─────────────────────────────────────────────────────────────
async def _sisihan(db, d, rol=(50,)) -> tuple:
    pid = await barang(db, d, "Kain Sisihan", rol=rol)
    r = (await rolls(db, pid))[0]
    await atur(db, r["id"], earmarked_for={"type": "customer", "id": d["toko"][KSC]["id"], "name": "Toko Sinar", "note": ""})
    return pid, r["id"]


async def test_roll_sisihan_tidak_diambil_pihak_lain(db, d):
    from services import production_service as prod, repair_order_service as ro, roll_service as rol, sample_sale_service as ss, stock_bucket_service as sb
    pid, rid = await _sisihan(db, d)
    semula, w = await satu(db, rid), d["wid"]
    wo = {"id": "wo_x", "entity_id": KSC, "warehouse_id": w}
    for nama, kerja in {
        "antar-PT": rol.reserve_rolls_for_transfer(pid, KSC, 50, "ict_x"),
        "antar-PT pilih roll": rol.reserve_rolls_for_transfer(pid, KSC, 50, "ict_x", roll_ids=[rid]),
        "pesanan toko lain": rol.reserve_specific_rolls([{"roll_id": rid, "take_qty": 0}], {"type": "sales_order", "id": "so_lain"}, pid),
        "potong untuk pesanan toko lain": rol.reserve_specific_rolls([{"roll_id": rid, "take_qty": 20}], {"type": "sales_order", "id": "so_lain"}, pid),
        "makloon menurut jumlah": sb.move_rolls_by_qty(pid, w, KSC, 50, "available", "subcon", {"type": "makloon", "id": "mko_x"}),
        "produksi": prod._consume_material(pid, w, KSC, 50, "wo_x", "op_x"),
        "produksi pilih roll": prod._pilihan_cukup(wo, {"material_product_id": pid, "unit": "meter"}, {"qty": 50, "roll_ids": [rid]}),
        "contoh pesanan toko lain": ss._resolve_roll(pid, "SKU", 2, "meter", rid, "", KSC, "so_lain"),
        "perbaikan": ro.create({"kind": "perbaikan", "roll_ids": [rid]}, UJI, KSC),
    }.items():
        assert await galat(kerja), nama
        assert {k: v for k, v in (await satu(db, rid)).items() if k != "updated_at"} == {k: v for k, v in semula.items() if k != "updated_at"}, nama
    for ke in ("reserved", "subcon", "wip", "hold", "returned_supplier", "consumed"):
        assert await rs.transition(rid, ke, from_="available", reason="uji", ref={"type": "x", "id": "x"}) == 0, f"mesin status menolak ke {ke}"


async def test_roll_sisihan_untuk_pesanan_pemiliknya(klien, db, d):
    pid, rid = await _sisihan(db, d)
    so = await pesan(klien, db, d, [(pid, 50)], jadi=False)
    r = await satu(db, rid)
    assert (r["status"], r["reserved_ref"]["id"], r["earmarked_for"]) == ("reserved", so["id"], None)


async def test_dua_toko_menyisihkan_roll_yang_sama(klien, db, d):
    """Penyisihan kedua dulu menimpa yang pertama tanpa kabar."""
    pid, rid = await _sisihan(db, d)
    lain = {"type": "customer", "id": "cus_lain", "name": "Toko Lain"}
    assert await galat(pg.sisihkan(await satu(db, rid), lain)) == f"Roll {(await satu(db, rid))['roll_no']} sudah disisihkan untuk Toko Sinar. Lepas penyisihannya dulu, atau pilih roll lain."
    basi = {**await satu(db, rid), "earmarked_for": None}      # dibaca sebelum toko pertama menyisihkannya
    assert "baru saja" in await galat(pg.sisihkan(basi, lain))
    assert (await satu(db, rid))["earmarked_for"]["name"] == "Toko Sinar"


# ── satu kalimat di semua layar ─────────────────────────────────────────────────────────────────────────────────────
async def test_sebabnya_kalimat_yang_sama_di_semua_pintu(klien, db, d):
    from services import lot_service, makloon_issue_rolls as mi, manual_issue_service as bkl, repair_order_service as ro
    pid = await barang(db, d, "Kain Dipesan", rol=(50,))
    r, = await rolls(db, pid)
    so = await pesan(klien, db, d, [(pid, 50)], jadi=False)
    r = await satu(db, r["id"])
    satu_kalimat = f"Roll {r['roll_no']} sudah dipesan untuk {so['number']}. Lepas dari pesanan itu dulu."
    assert await bkl.alasan_tidak_tersedia(r) == satu_kalimat
    assert await galat(ro.create({"kind": "perbaikan", "roll_ids": [r["id"]]}, UJI, KSC)) == satu_kalimat
    assert await galat(mi.pick_rolls({"entity_id": KSC}, {"input_product_id": pid}, d["wid"], roll_ids=[r["id"]])) == satu_kalimat
    lot = await lot_service.create_lot(product_id=pid, owner_entity_id=KSC, warehouse_id=d["wid"], actor="uji")
    assert await galat(lot_service.pindahkan_rolls(lot["id"], [r["id"]], reason="Beda shade")) == satu_kalimat
    await atur(db, r["id"], status="wip", reserved_ref=None, repair_open="rpr_x", bucket_ref={"type": "repair", "id": "rpr_x", "number": "RPR-00009"})
    r = await satu(db, r["id"])
    satu_kalimat = f"Roll {r['roll_no']} sedang diperbaiki (RPR-00009). Terima hasilnya di dokumen perbaikan itu dulu."
    assert await bkl.alasan_tidak_tersedia(r) == satu_kalimat == mi.block_reason(r, product_id=pid, warehouse_id=d["wid"], owner_entity_id=KSC)[1]
    assert await galat(_ke_bs(db, r["id"])) == satu_kalimat


# ── PG-309, 319, 415, 411: cara lama ditutup, sisanya tetap bisa dilepas ────────────────────────────────────────────
@pytest.mark.parametrize("alamat,sebut", [("/stock/hold", "per roll"), ("/stock/hold/h1/release", "per roll"), ("/stock/wip/start", "Perbaikan"),
                                          ("/stock/wip/w1/complete", "Perbaikan"), ("/lots/l1/rework", "Perbaikan")])
async def test_cara_lama_ditutup(klien, d, alamat, sebut):
    r = await klien.post(f"/api{alamat}", headers=d["adm"], json={})
    assert r.status_code == 410 and sebut in r.text, r.text


@pytest.mark.parametrize("st", ["hold", "wip"])
async def test_sisa_cara_lama_dilepas_dari_kartu_roll(klien, db, d, st):
    pid = await barang(db, d, "Kain Cara Lama", rol=(50,))
    r, = await rolls(db, pid)
    await atur(db, r["id"], status=st, bucket_ref={"type": st, "id": f"{st}_1", "reason": "titip"})
    r1 = await klien.post(f"/api/inventory/rolls/{r['id']}/release", headers=d["adm"], json={"note": "pendek saja"})
    assert r1.status_code == 400 and "15 huruf" in r1.text, "PG-316: alasannya sepanjang alasan di SPK"
    assert (await klien.post(f"/api/inventory/rolls/{r['id']}/release", headers=d["adm"], json={"note": ALASAN})).status_code == 200
    kini = await satu(db, r["id"])
    assert (kini["status"], kini["bucket_ref"]) == ("available", None)
    b = await db.inventory_balances.find_one({"product_id": pid})
    assert b["available_qty"] == 50


async def test_roll_di_bengkel_tidak_dilepas_sebagai_cara_lama(db, d):
    pid = await barang(db, d, "Kain Bengkel", rol=(50,))
    r, = await rolls(db, pid)
    r = await atur(db, r["id"], status="wip", repair_open="rpr_1", bucket_ref={"type": "repair", "id": "rpr_1"})
    assert not rh.cara_lama(r) and await galat(rh.release_roll(r, ALASAN, UJI))
    assert (await satu(db, r["id"]))["status"] == "wip"


# ── PG-412, 413: hasil perbaikan ────────────────────────────────────────────────────────────────────────────────────
async def _perbaikan(db, d, **kolom) -> tuple:
    from services import repair_order_service as ro
    pid = await barang(db, d, "Kain Diperbaiki", rol=(50,))
    r, = await rolls(db, pid)
    if kolom:
        await atur(db, r["id"], **kolom)
    dok = await ro.create({"kind": "perbaikan", "roll_ids": [r["id"]]}, UJI, KSC)
    await ro.send(dok["id"], UJI)
    assert (await satu(db, r["id"]))["status"] == "wip"
    return pid, r["id"], dok["id"]


async def test_terima_perbaikan_roll_yang_sudah_dipesan_ditolak(db, d):
    """Data lama: rollnya dikeluarkan dari bengkel lewat Stok terinci lalu dipesan. Terima hasil tidak mengubah panjang roll pesanan itu."""
    from services import repair_order_service as ro
    _pid, rid, dok = await _perbaikan(db, d)
    so = {"id": uid("so"), "number": "KSC/SO-PP06", "status": "reserved", "entity_id": KSC}
    await db.sales_orders.insert_one(dict(so))
    semula = await atur(db, rid, status="reserved", reserved_ref={"type": "sales_order", "id": so["id"]})
    pesan_ = await galat(ro.receive(dok, {"lines": [{"roll_id": rid, "qty_out": 44}]}, UJI))
    assert "KSC/SO-PP06" in pesan_, pesan_
    kini = await satu(db, rid)
    assert (kini["status"], kini["length_remaining"], kini["unit_cost"]) == ("reserved", semula["length_remaining"], semula["unit_cost"])


async def test_roll_menunggu_qc_pulang_ke_antrean_qc(db, d):
    from services import repair_order_service as ro
    tugas = uid("wms")
    _pid, rid, dok = await _perbaikan(db, d, status="quarantine", qc_task_id=tugas)
    await ro.receive(dok, {"lines": [{"roll_id": rid, "qty_out": 50}]}, UJI)
    r = await satu(db, rid)
    assert (r["status"], r["qc_task_id"], r.get("repair_open") or "") == ("quarantine", tugas, "")
    lain = await barang(db, d, "Kain Warna Lain", rol=())
    pid2 = await barang(db, d, "Kain Belum QC", rol=(50,))
    r2, = await rolls(db, pid2)
    await atur(db, r2["id"], status="quarantine", qc_task_id=uid("wms"))
    assert "QC" in await galat(ro.create({"kind": "celup_ulang", "roll_ids": [r2["id"]], "target_product_id": lain}, UJI, KSC))


# ── PG-441: roll retur yang belum diputus ───────────────────────────────────────────────────────────────────────────
async def test_roll_retur_belum_diputus_hanya_diputus_di_returnya(db, d):
    from services import repair_order_service as ro
    pid = await barang(db, d, "Kain Retur", rol=(50,))
    r, = await rolls(db, pid)
    await db.sales_returns.insert_one({"id": "ret_pp06", "number": "KSC/RJ-0006", "status": "approved", "entity_id": KSC})
    await atur(db, r["id"], status="quarantine", origin_type="return", return_id="ret_pp06", qc_status="pending")
    for kerja in (ro.create({"kind": "perbaikan", "roll_ids": [r["id"]]}, UJI, KSC), _ke_bs(db, r["id"])):
        assert "KSC/RJ-0006" in await galat(kerja)
    assert [x["id"] for x in await ro.candidate_rolls(KSC, r["roll_no"])] == []
    assert (await satu(db, r["id"]))["status"] == "quarantine"


# ── PG-924, 316, 317: menahan dan melepas ───────────────────────────────────────────────────────────────────────────
async def test_roll_yang_dipesan_utuh_bisa_ditahan_dan_pesanannya_diganti(klien, db, d):
    pid = await barang(db, d, "Kain Sobek", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)])
    r1 = next(r for r in await rolls(db, pid) if (r.get("reserved_ref") or {}).get("id") == so["id"])
    baris = (await klien.get("/api/inventory/rolls", headers=d["h_gdg"], params={"product_id": pid})).json()
    assert next(x for x in baris if x["id"] == r1["id"])["aksi_tahan"]["aksi"] == "hold"
    r = await klien.post(f"/api/inventory/rolls/{r1['id']}/hold", headers=d["h_gdg"], json={"reason": "Sobek di pinggir"})
    assert r.status_code == 200, r.text
    kini = await satu(db, r1["id"])
    pegang = {x["id"] for x in await rolls(db, pid) if (x.get("reserved_ref") or {}).get("id") == so["id"]}
    assert (kini["status"], kini.get("reserved_ref")) == ("blocked", None) and len(pegang) == 2 and r1["id"] not in pegang
    pindah = await barang(db, d, "Kain Pindah", rol=(50,))
    p, = await rolls(db, pindah)
    p = await atur(db, p["id"], status="reserved", reserved_ref={"type": "transfer", "id": "wt_1", "number": "TRF-0001"})
    assert "TRF-0001" in await galat(rh.hold_roll(p, "Sobek di pinggir", UJI)), "yang dipegang pindah gudang diurus di dokumennya"


async def test_semua_daftar_roll_membawa_tombol_tahannya(klien, db, d):
    """Tombolnya mengikuti `aksi_tahan` dari server: daftar yang tidak membawanya kehilangan tombol Tahan."""
    pid, rid = await _sisihan(db, d)
    tugas = uid("wms")
    await db.wms_tasks.insert_one({"id": tugas, "entity_id": KSC, "owner_entity_id": KSC, "flow_type": "inbound", "status": "qc_pending", "product_id": pid, "warehouse_id": d["wid"]})
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"qc_task_id": tugas}})
    for alamat, isi in (("/inventory/rolls", {"product_id": pid}), ("/inventory/rolls", {"product_id": pid, "page": 1, "page_size": 20}), ("/pegging/rolls", {}), (f"/inbound/qc/tasks/{tugas}/rolls", {})):
        r = await klien.get(f"/api{alamat}", headers=d["adm"], params=isi)
        baris = r.json() if isinstance(r.json(), list) else r.json()["items"]
        assert r.status_code == 200 and next(x for x in baris if x["id"] == rid)["aksi_tahan"] == {"aksi": "hold", "minimal": 5}, alamat


async def test_melepas_dari_kartu_roll_membersihkan_antrean_spk(db, d):
    pid = await barang(db, d, "Kain Gagal QC", rol=(50,))
    r, = await rolls(db, pid)
    await db.inspections.insert_one({"id": uid("ins"), "number": "SPK-PP06", "kind": "qc_4point", "status": "done", "entity_id": KSC, "lines": [
        {"id": "l1", "roll_id": r["id"], "hold": True}, {"id": "l2", "roll_id": "roll_lain", "hold": True}]})
    await rh.pasang(r["id"], rh.QC, "QC 4-point GAGAL", UJI, "SPK-PP06")
    await rh.release_roll(await satu(db, r["id"]), ALASAN, UJI)
    spk = await db.inspections.find_one({"number": "SPK-PP06"})
    assert [ln["hold"] for ln in spk["lines"]] == [False, True] and spk["lines"][0]["hold_released_by"] == "Lestari"
    assert (await satu(db, r["id"]))["status"] == "available"


async def test_periksa_acak_lepas_bersama_putusan_spknya(db, d):
    pid = await barang(db, d, "Kain Periksa Acak", rol=(50,))
    r, = await rolls(db, pid)
    i = uid("ins")
    await db.inspections.insert_one({"id": i, "number": "SPK-ACAK", "kind": "random_check", "status": "in_progress", "entity_id": KSC, "lines": [{"id": "l1", "roll_id": r["id"], "hold": True}]})
    await rh.pasang(r["id"], rh.ACAK, "Random check QC SPK-ACAK", UJI, "SPK-ACAK")
    assert "SPK-ACAK" in await galat(rh.release_roll(await satu(db, r["id"]), ALASAN, UJI))
    await db.inspections.update_one({"id": i}, {"$set": {"status": "done"}})      # yang gagal tetap ditahan, lalu diputus orang dari kartu rollnya
    await rh.release_roll(await satu(db, r["id"]), ALASAN, UJI)
    assert (await satu(db, r["id"]))["status"] == "available"


async def test_roll_yang_ditahan_dua_pihak_baru_bebas_sesudah_keduanya(db, d):
    pid = await barang(db, d, "Kain Dua Tahanan", rol=(50,))
    r, = await rolls(db, pid)
    await rh.pasang(r["id"], rh.QC, "QC 4-point GAGAL", UJI)
    await rh.pasang(r["id"], rh.GUDANG, "Basah", UJI)
    await rh.lepas(r["id"], [rh.GUDANG], ALASAN, UJI)
    assert (await satu(db, r["id"]))["status"] == "blocked"
    await rh.lepas(r["id"], [rh.QC], ALASAN, UJI)
    assert (await satu(db, r["id"]))["status"] == "available"


# ── PG-911, 1007: gagal QC ──────────────────────────────────────────────────────────────────────────────────────────
async def test_gagal_qc_di_atas_truk(klien, db, d):
    from services import roll_ditolak_pesanan as rdt
    pid = await barang(db, d, "Kain Di Truk", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)])
    p = await pk.kirim(klien, db, d, so)
    r, = await rolls(db, pid)
    assert r["status"] == "in_transit_sales"
    s, = await sj(db, so["id"])
    assert s["shipment_no"] in await rdt.tahan_gagal_qc(r["id"], "Bolong 12 titik", UJI, "SPK-TRUK")
    kini = await satu(db, r["id"])
    assert kini["status"] == "in_transit_sales" and rh.aktif(kini)[rh.QC]["spk"] == "SPK-TRUK"
    await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"photos": [{"id": "f1", "kind": "load"}], "vehicle_plate": "D 1234 UJI", "driver_name": "Sopir Uji"}})
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"], json={"setuju_kurang": True})
    assert x.status_code == 409 and r["roll_no"] in x.text and s["shipment_no"] in x.text, x.text
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "disusun"
    from services import batal_sj
    await batal_sj.batalkan(s["id"], "Rollnya gagal QC", UJI)
    kini = await satu(db, r["id"])
    assert rh.aktif(kini) and kini["status"] != "in_transit_sales"
    assert "SPK-TRUK" in str(rh.aktif(kini)) and "Gagal QC" in await galat(rdt.periksa_kirim(so["id"], roll_ids=[r["id"]])), "tidak naik surat jalan kedua"


async def test_diizinkan_dikirim_truknya_boleh_berangkat(klien, db, d):
    from services import roll_ditolak_pesanan as rdt
    pid = await barang(db, d, "Kain Diizinkan", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)])
    await pk.kirim(klien, db, d, so, i=1)
    r, = await rolls(db, pid)
    await rdt.tahan_gagal_qc(r["id"], "Bolong 12 titik", UJI, "SPK-IZIN")
    s, = await sj(db, so["id"])
    assert "belum bisa berangkat" in await galat(rdt.periksa_berangkat([s["id"]]))
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    await rdt.izinkan(so["id"], r["id"], "Toko setuju menerima cacatnya", admin)
    await rdt.periksa_berangkat([s["id"]])


async def _spk4(db, rid: str) -> str:
    i = uid("ins")
    await db.inspections.insert_one({"id": i, "number": f"SPK-{i[-6:]}", "kind": "qc_4point", "status": "in_progress", "entity_id": KSC,
                                     "lines": [{"id": "l1", "roll_id": rid, "roll_no": "R", "decision": "tolak", "qc_remark": "Bolong"}]})
    return i


async def test_gagal_4_poin_ditahan_begitu_disimpan(db, d):
    from services import inspection_service as ins
    pid = await barang(db, d, "Kain 4 Poin", rol=(50,))
    r, = await rolls(db, pid)
    i = await _spk4(db, r["id"])
    out = await ins._tahan_saat_disimpan(await db.inspections.find_one({"id": i}, {"_id": 0}), "l1", UJI)
    assert (await satu(db, r["id"]))["status"] == "blocked" and out["lines"][0]["hold"] is True
    await db.inspections.update_one({"id": i}, {"$set": {"lines.0.decision": "lulus"}})
    await ins._tahan_saat_disimpan(await db.inspections.find_one({"id": i}, {"_id": 0}), "l1", UJI)
    assert (await satu(db, r["id"]))["status"] == "available", "hasilnya dikoreksi: tahanan SPK ini saja yang lepas"


# ── PG-416, 1047: hasil produksi ────────────────────────────────────────────────────────────────────────────────────
async def _wo(db, d, rol=(50, 30)) -> tuple:
    from services.roll_service import rebuild_balance
    bahan, jadi = await barang(db, d, "Bahan", rol=rol), await barang(db, d, "Kain Jadi", rol=())
    await rebuild_balance(bahan, d["wid"], KSC)
    wo = uid("wo")
    await db.mfg_work_orders.insert_one({
        "id": wo, "wo_number": f"WO/{wo[-5:]}", "entity_id": KSC, "warehouse_id": d["wid"], "status": "released", "planned_qty": 60, "output_product_id": jadi,
        "output_name": "Kain Jadi", "output_unit": "meter", "overhead_per_unit": 1_000, "created_at": now_iso(),
        "bom_components": [{"material_product_id": bahan, "sku": "BHN", "name": "Bahan", "unit": "meter", "qty_per_unit": 1}]})
    return wo, bahan, jadi


async def test_hasil_produksi_nyata_menunggu_qc(klien, db, d):
    await pk.atur("purchasing.qc_on_receipt", True)
    wo, bahan, jadi = await _wo(db, d, rol=(50, 30, 40))
    tua, _, muda = await rolls(db, bahan)
    tawaran = (await klien.get(f"/api/production/work-orders/{wo}", headers=d["adm"])).json()["roll_bahan"][bahan]
    assert {r["id"] for r in tawaran} == {r["id"] for r in await rolls(db, bahan)}
    kurang = await klien.post(f"/api/production/work-orders/{wo}/complete", headers=d["adm"], json={"bahan": [{"material_product_id": bahan, "roll_ids": [muda["id"]]}]})
    assert kurang.status_code == 400 and "hanya 40" in kurang.text, kurang.text
    r = await klien.post(f"/api/production/work-orders/{wo}/complete", headers=d["adm"], json={
        "hasil": [40, 15], "bahan": [{"material_product_id": bahan, "roll_ids": [muda["id"], tua["id"]]}]})
    assert r.status_code == 200, r.text
    assert [x["length_remaining"] for x in await rolls(db, bahan)] == [30, 30, 0], "roll yang ditandai habis dulu menurut urutannya: 40 lalu 20 dari 50"
    hasil = await rolls(db, jadi)
    assert [(x["length_remaining"], x["status"], x["unit_cost"]) for x in hasil] == [(40, "quarantine", 5363.6364), (15, "quarantine", 5363.6364)]
    assert len({x["lot_id"] for x in hasil}) == 1 and r.json()["produced_qty"] == 55
    tugas = await db.wms_tasks.find_one({"id": hasil[0]["qc_task_id"]})
    spk = await db.inspections.find_one({"task_id": tugas["id"]})
    assert (tugas["status"], tugas["quantity"], len(spk["lines"])) == ("qc_pending", 55, 2)
    dari = await klien.post(f"/api/production/work-orders/{wo}/complete", headers=d["adm"], json={"hasil": [40, 15]})
    assert dari.status_code == 200 and len(await rolls(db, jadi)) == 2, "ditekan lagi: tidak berlipat"


async def test_hasil_produksi_tanpa_qc_langsung_tersedia(klien, db, d):
    await pk.atur("purchasing.qc_on_receipt", False)
    try:
        wo, _bahan, jadi = await _wo(db, d)
        assert (await klien.post(f"/api/production/work-orders/{wo}/complete", headers=d["adm"])).status_code == 200
        assert [(x["length_remaining"], x["status"]) for x in await rolls(db, jadi)] == [(60, "available")]
    finally:
        await pk.atur("purchasing.qc_on_receipt", True)


# ── PG-321, 335: lot ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pindah_lot_beralasan_dan_tercatat(klien, db, d):
    from services import lot_service as ls
    pid = await barang(db, d, "Kain Lot", rol=(50, 50, 50))
    semua = await rolls(db, pid)
    lot = await ls.create_lot(product_id=pid, owner_entity_id=KSC, warehouse_id=d["wid"], actor="uji")
    await ls.attach_rolls(lot["id"], [r["id"] for r in semua])
    alamat = f"/api/lots/{lot['id']}/split"
    x = await klien.post(alamat, headers=d["adm"], json={"roll_ids": [semua[0]["id"]], "reason": ""})
    assert x.status_code == 400 and await db.inventory_lots.count_documents({"product_id": pid}) == 1, "tanpa alasan: tidak ada lot kosong yang tertinggal"
    x = await klien.post(alamat, headers=d["adm"], json={"roll_ids": [semua[0]["id"]], "reason": "Shade lebih tua"})
    assert x.status_code == 200, x.text
    anak = x.json()["child"]
    m = await db.inventory_movements.find_one({"roll_id": semua[0]["id"], "movement_type": "roll_correction"})
    assert (m["lot_move_qty"], m["from_lot_id"], m["to_lot_id"], m["quantity"]) == (50, lot["id"], anak["id"], 0)
    await db.stock_count_sessions.insert_one({"id": uid("reg"), "warehouse_id": d["wid"]})   # sesi lain: tidak membekukan


async def test_pindah_lot_beku_selama_pendaftaran(db, d, monkeypatch):
    from services import lot_service as ls, registration_freeze as rfz

    async def beku(*_a, **_k):
        raise HTTPException(409, detail={"code": rfz.FREEZE_CODE, "message": "sedang dibekukan"})
    pid = await barang(db, d, "Kain Didaftarkan", rol=(50, 50))
    a, b = await rolls(db, pid)
    lot = await ls.create_lot(product_id=pid, owner_entity_id=KSC, warehouse_id=d["wid"], actor="uji")
    monkeypatch.setattr(rfz, "assert_rolls_movable", beku)
    assert "dibekukan" in await galat(ls.pindahkan_rolls(lot["id"], [a["id"]], reason="Beda shade"))
    assert "dibekukan" in await galat(_ke_bs(db, b["id"]))
    assert (await satu(db, b["id"]))["status"] == "available"


# ── PG-849: retur beli memegang rollnya sejak diajukan ──────────────────────────────────────────────────────────────
async def test_roll_retur_beli_ditahan_sejak_diajukan(db, d):
    from schemas_purchasing import PurchaseReturnCreate, PurchaseReturnItem
    from services import purchase_return_service as prs, roll_service as rol
    pid = await barang(db, d, "Kain Klaim", rol=(50, 50))
    a, b = await rolls(db, pid)
    await db.suppliers.insert_one({"id": (sup := uid("sup")), "name": "Pemasok Uji", "status": "active", "entity_id": KSC})

    def isi(ids):
        return PurchaseReturnCreate(supplier_id=sup, warehouse_id=d["wid"], entity_id=KSC, submit_now=True, supplier_flow=True, reason="cacat", notes="", created_by="uji",
                                    bypass_import_policy=True, items=[PurchaseReturnItem(product_id=pid, quantity=50.0 * len(ids), unit="meter", reason="cacat", condition="damaged", roll_ids=ids)])
    ret = await prs.create_purchase_return(isi([a["id"]]), created_by="uji")
    assert ((await satu(db, a["id"]))["status"], (await satu(db, a["id"]))["supplier_return_ref"]["id"]) == ("quarantine", ret["id"])
    assert await galat(rol.reserve_specific_rolls([{"roll_id": a["id"], "take_qty": 0}], {"type": "sales_order", "id": "so_x"}, pid))
    n = await db.purchase_returns.count_documents({})
    pesan_ = await galat(prs.create_purchase_return(isi([b["id"], a["id"]]), created_by="uji"))
    assert pesan_ == f"Retur belum dibuat. Roll {a['roll_no']} (sudah dipegang retur {ret['number']}) tidak bisa ditahan. Lepas dulu dari dokumen itu, atau keluarkan rollnya dari retur ini.", pesan_
    assert await db.purchase_returns.count_documents({}) == n and (await satu(db, b["id"]))["status"] == "available", "semua atau tidak sama sekali"
    await prs.reject_purchase_return(ret["id"], "Kepala", "Pemasok menolak")
    kini = await satu(db, a["id"])
    assert (kini["status"], kini.get("supplier_return_ref")) == ("available", None)


# ── PG-956: usulan hapus BS ─────────────────────────────────────────────────────────────────────────────────────────
async def test_usulan_hapus_bs_melewati_yang_keburu_habis(db, d):
    from services import bs_penghapusan as bh
    pid = await barang(db, d, "Kain BS", rol=(10, 20, 5))
    a, b, c = await rolls(db, pid)

    def dok(*rs_):
        return {"id": uid("bsh"), "number": uid("BSH"), "entity_id": KSC, "status": "menunggu", "alasan": "Lapuk", "total_nilai": 0, "items": [
            {"roll_id": r["id"], "roll_no": r["roll_no"], "product_id": pid, "qty": r["length_remaining"], "unit": "meter", "nilai": 0, "unit_cost": 0,
             "base_unit_cost": None, "status_sebelum": "available"} for r in rs_]}
    satu_, semua = dok(a, b), dok(c)
    await db.bs_penghapusan.insert_many([dict(satu_), dict(semua)])
    for r, x, st in ((a, satu_, "consumed"), (b, satu_, "hold"), (c, semua, "consumed")):
        await atur(db, r["id"], status=st, bs_hapus_id=x["id"], unit_cost=0, base_unit_cost=None, length_remaining=0 if st == "consumed" else r["length_remaining"])
    out = await bh._setujui(await db.bs_penghapusan.find_one({"id": satu_["id"]}, {"_id": 0}), "Setuju", UJI, None)
    assert [it["hasil"] for it in out["items"]] == ["berubah", "dihapus"] and "opname" in out["items"][0]["catatan"], out
    assert (await satu(db, b["id"]))["status"] == "consumed"
    assert "Tolak pengajuan ini" in await galat(bh._setujui(await db.bs_penghapusan.find_one({"id": semua["id"]}, {"_id": 0}), "Setuju", UJI, None))


async def test_roll_sisihan_tidak_diajukan_hapus_atau_diretur(db, d):
    """Di data contoh ada satu: RL-16484 diajukan hapus padahal disisihkan untuk pelanggan."""
    from services import bs_penghapusan as bh, purchase_return_service as prs
    pid, rid = await _sisihan(db, d)
    await atur(db, rid, grade="BS")
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    assert "Toko Sinar" in await galat(bh.ajukan(entity_id=KSC, roll_ids=[rid], alasan="Lapuk semua", actor=admin, kunci=uid("k")))
    item = {"product_id": pid, "quantity": 50, "unit": "meter", "roll_ids": [rid]}
    ret = {"id": uid("pret"), "number": "PRET-X"}
    assert "Toko Sinar" in await galat(prs._consume_return_rolls(item, d["wid"], KSC, ret))
    assert await galat(prs._consume_return_rolls({**item, "roll_ids": []}, d["wid"], KSC, ret)), "per jumlah pun tidak mengambilnya"
    assert (await satu(db, rid))["status"] == "available"


# ── PG-450: membuang barang retur ───────────────────────────────────────────────────────────────────────────────────
async def test_membuang_roll_retur_beralasan():
    """Alasan wajib; foto tidak, seperti sebelum PP-06 (bawaan pemilik di C10)."""
    from services.return_qc2_nasib import _wajib_beralasan
    _wajib_beralasan("Lapuk semua", "RL-1")
    for kosong in ("", "abc"):
        with pytest.raises(HTTPException) as e:
            _wajib_beralasan(kosong, "RL-1")
        assert (e.value.status_code, e.value.detail["code"]) == (400, "ALASAN_WAJIB") and "Tulis alasannya" in e.value.detail["message"]


# ── opname: roll yang dipegang dokumen tidak hilang diam-diam dari dokumennya ───────────────────────────────────────
@pytest.mark.parametrize("pegang,sebut", [
    ({"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_x", "number": "KSC/SO-0077"}}, "KSC/SO-0077"),
    ({"status": "wip", "repair_open": "rpr_1", "bucket_ref": {"type": "repair", "id": "rpr_1", "number": "RPR-00012"}}, "RPR-00012"),
    ({"earmarked_for": {"type": "customer", "id": "cus_1", "name": "Toko Sinar"}}, "Toko Sinar")])
async def test_opname_tidak_menghapus_roll_yang_dipegang(db, d, pegang, sebut):
    from services import stock_count_roll_service as scr, stock_count_service as scs
    pid = await barang(db, d, "Kain Diopname", rol=(50, 30))
    a, b = await rolls(db, pid)
    await atur(db, a["id"], **pegang)
    out = await scs._shortage({"product_id": pid, "owner_entity_id": KSC}, d["wid"], 70, uid("cc"))
    assert out["applied"] == 30 and sebut in " ".join(out["dipegang"]), "yang bebas 30 dikurangkan, 40 tinggal dengan sebabnya"
    assert ((await satu(db, a["id"]))["length_remaining"], (await satu(db, b["id"]))["status"]) == (50, "consumed")
    sesi = {"id": uid("cc"), "warehouse_id": d["wid"], "name": "Opname uji"}
    hilang = await scr.write_off_missing(sesi, {"roll_id": a["id"], "bin_id": a.get("bin_id"), "qty": 50}, "Lestari")
    assert hilang["status"] == "exception" and sebut in hilang["message"], hilang


async def test_opname_memotong_bagian_bebas_roll_yang_dipesan_sebagian(db, d):
    from services import stock_count_service as scs
    pid = await barang(db, d, "Kain Dipesan Sebagian", rol=(50,))
    r, = await rolls(db, pid)
    await atur(db, r["id"], length_reserved=20, length_reservations=[{"id": "rsv_1", "qty": 20, "ref": {"type": "sales_order", "id": "so_y"}}])
    out = await scs._shortage({"product_id": pid, "owner_entity_id": KSC}, d["wid"], 40, uid("cc"))
    assert out["applied"] == 30 and (await satu(db, r["id"]))["length_remaining"] == 20, "20 yang sudah dipesan tetap ada"


# ── data lama: roll yang telanjur dipegang dua pihak ────────────────────────────────────────────────────────────────
def test_penilaian_dua_pemegang():
    import importlib.util
    from pathlib import Path
    berkas = Path(__file__).resolve().parents[2] / "scripts" / "cek_data_2026_12_29_roll_dua_pemegang.py"
    spec = importlib.util.spec_from_file_location("cek_pp06", berkas)
    cek = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cek)
    so, toko = {"type": "sales_order", "id": "so1"}, {"type": "customer", "id": "cus1", "name": "Toko"}

    def nilai(**r):
        return [g for g, _ in cek.nilai({"id": "r", "status": "available", "length_remaining": 50, **r}, {"so1": "cus1", "so2": "cus2"}, {"lot_ulang": "LOT-7"})]
    assert nilai() == nilai(status="reserved", reserved_ref=so) == nilai(earmarked_for=toko) == []
    assert nilai(status="reserved", reserved_ref=so, earmarked_for=toko) == [], "sisihan toko itu sendiri"
    assert nilai(status="reserved", reserved_ref={**so, "id": "so2"}, earmarked_for=toko) == ["dua pemegang"]
    assert nilai(repair_open="rpr1") == ["dipegang tapi bebas"] and nilai(status="reserved", reserved_ref=so, repair_open="rpr1") == ["dua pemegang", "dipegang tapi bebas"]
    assert nilai(lot_id="lot_ulang") == ["dipegang tapi bebas"]
    dua = [{"id": "a", "qty": 30, "ref": so}, {"id": "b", "qty": 15, "ref": {**so, "id": "so2"}}]
    assert nilai(length_reservations=dua) == [], "dua pesanan berbagi satu roll memang boleh selama cukup"
    assert nilai(length_reservations=dua, length_remaining=40) == ["lebih dari isinya"]
    assert nilai(status="wip", bucket_ref={"type": "wip", "id": "w1"}) == ["cara lama"] and nilai(status="consumed", reserved_ref=so, repair_open="x") == []


# ── tinjauan: tahanan QC dicatat per SPK, keputusan orang dihormati ─────────────────────────────────────────────────
def _spk_qc(r: dict) -> list:
    return [x.get("spk") for x in rh.per_spk(rh.aktif(r).get(rh.QC))]


async def _isi(db, i: str, putus: str) -> dict:
    """Menyimpan hasil satu baris, lewat pintu yang sama dengan `inspect_line` sesudah hasilnya tertulis."""
    from services import inspection_service as ins
    lama = (await db.inspections.find_one({"id": i}, {"_id": 0}))["lines"][0]
    await db.inspections.update_one({"id": i}, {"$set": {"lines.0.decision": putus}})
    return await ins._tahan_saat_disimpan(await db.inspections.find_one({"id": i}, {"_id": 0}), "l1", UJI, lama)


@pytest.mark.parametrize("pesanan", ["", "so_qc"])
async def test_tahanan_qc_dicatat_per_spk(db, d, pesanan):
    from services import roll_ditolak_pesanan as rdt
    pid = await barang(db, d, "Kain Dua SPK", rol=(50,))
    r, = await rolls(db, pid)
    a, b = await _spk4(db, r["id"]), await _spk4(db, r["id"])
    na, nb = [(await db.inspections.find_one({"id": i}))["number"] for i in (a, b)]
    if pesanan:                                   # SPK QC pesanan memakai pintu yang sama
        await rdt.tahan_gagal_qc(r["id"], "Bolong", UJI, na, pesanan=pesanan)
        await db.inspections.update_one({"id": a}, {"$set": {"kind": "sales_order", "lines.0.hold": True}})
    else:
        await _isi(db, a, "tolak")
    await _isi(db, b, "tolak")
    assert _spk_qc(await satu(db, r["id"])) == [nb, na] and na in (await satu(db, r["id"]))["hold"]["reason"]
    out = await _isi(db, b, "terima")
    r = await satu(db, r["id"])
    assert (r["status"], _spk_qc(r), out["lines"][0]["hold"]) == ("blocked", [na], False) and na in out["warnings"][0]
    assert (await db.inspections.find_one({"id": a}))["lines"][0]["hold"] is True
    await rh.lepas(r["id"], [rh.QC], ALASAN, UJI, nb)                       # SPK yang tidak menahan apa pun tidak melepas apa pun
    assert (await satu(db, r["id"]))["status"] == "blocked"
    await rh.lepas(r["id"], [rh.QC], ALASAN, UJI, na)
    assert (await satu(db, r["id"]))["status"] == "available"
    assert (await db.inspections.find_one({"id": a}))["lines"][0]["hold_release_reason"] == ALASAN


async def test_tahanan_qc_lama_dikenali_dari_alasannya(db, d):
    pid = await barang(db, d, "Kain QC Lama", rol=(50,))
    r, = await rolls(db, pid)
    await atur(db, r["id"], status="blocked", hold={"held": True, "reason": "QC 4-point GAGAL — SPK KSC/INS-0001: Bolong", "prev_status": "available"})
    assert rh.tahanan_spk(await satu(db, r["id"]), "KSC/INS-0001") and not rh.tahanan_spk(await satu(db, r["id"]), "KSC/INS-000")
    await rh.pasang(r["id"], rh.QC, "QC 4-point GAGAL — SPK B: Bolong", UJI, "B")
    await rh.lepas(r["id"], [rh.QC], ALASAN, UJI, "B")
    assert (await satu(db, r["id"]))["status"] == "blocked"
    await rh.lepas(r["id"], [rh.QC], ALASAN, UJI, "KSC/INS-0001")
    assert (await satu(db, r["id"]))["status"] == "available"


@pytest.mark.parametrize("tercatat", [True, False])
async def test_roll_yang_dilepas_orang_tidak_ditahan_lagi_saat_spk_ditutup(db, d, tercatat):
    """`tercatat=False` = server mati sesudah rollnya lepas, sebelum baris SPK-nya ikut tertulis lepas."""
    from services import inspection_service as ins
    pid = await barang(db, d, "Kain Dilepas Orang", rol=(50,))
    r, = await rolls(db, pid)
    i = await _spk4(db, r["id"])
    await _isi(db, i, "tolak")
    await rh.release_roll(await satu(db, r["id"]), ALASAN, UJI)
    if not tercatat:
        await db.inspections.update_one({"id": i}, {"$set": {"lines.0.hold": True}, "$unset": {"lines.0.hold_released_at": "", "lines.0.hold_released_by": ""}})
    await _isi(db, i, "tolak")                                            # disimpan ulang dengan hasil yang sama
    assert (await satu(db, r["id"]))["status"] == "available"
    await db.inspections.update_one({"id": i}, {"$set": {"status": "done"}})
    await ins._close_qc_4point(await ins._load(i), "tolak", {"id": "u2", "name": "Budi"})
    await db.inspections.update_one({"id": i}, {"$set": {"status": "in_progress"}})
    ln = (await ins._load(i))["lines"][0]
    assert (await satu(db, r["id"]))["status"] == "available" and ln["hold"] is False
    assert (ln["hold_released_by"], ln["hold_release_reason"]) == ("Lestari", ALASAN) and "Lestari" in ln["qc4_result"]
    await _isi(db, i, "terima")
    await _isi(db, i, "tolak")                                            # hasilnya berganti lagi: keputusan baru, ditahan
    assert (await satu(db, r["id"]))["status"] == "blocked"


# ── tinjauan: turunkan ke BS, retur beli, kalimat, pindah gudang ────────────────────────────────────────────────
async def _roll_bs(db, d) -> tuple:
    pid = await barang(db, d, "Kain Jadi Karung", rol=(50,))
    r, = await rolls(db, pid)
    return await atur(db, r["id"], unit_cost=4000, base_unit_cost=4000), {"type": "customer", "id": "cus_bs", "name": "Toko Lain"}


async def _jadi_karung(db, rid: str, kunci: str = ""):
    from services import bs_karung, bs_regrade
    jenis = (await bs_karung.pastikan_jenis_bawaan())["id"]
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    return await bs_regrade.turunkan_ke_bs(roll_ids=[rid], hasil="karung", karung=[{"berat_kg": 20, "product_id": jenis}], alasan="Sobek di tengah", actor=admin, kunci=kunci or uid("k"))


async def test_disisihkan_selagi_diturunkan_ke_karung(db, d, monkeypatch):
    """Yang kalah cepat ditolak sebelum nilainya berubah; yang menang memegang rollnya."""
    from services import bs_nilai
    r, toko = await _roll_bs(db, d)
    asli = bs_nilai.periksa_jurnal

    async def sela(*a, **k):
        await pg.sisihkan(await satu(db, r["id"]), toko)
        return await asli(*a, **k)
    monkeypatch.setattr(bs_nilai, "periksa_jurnal", sela)
    assert "Toko Lain" in await galat(_jadi_karung(db, r["id"]))
    kini = await satu(db, r["id"])
    assert (kini["status"], kini["unit_cost"], kini["earmarked_for"]["id"], kini.get("bs_nilai")) == ("available", 4000, "cus_bs", None)
    assert not await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) and not await db.inventory_movements.count_documents({"roll_id": r["id"], "movement_type": "bs_jadi_kiloan"})
    monkeypatch.undo()
    r, toko = await _roll_bs(db, d)
    turun = bs_nilai.turunkan_nilai

    async def sela2(*a, **k):
        assert "diturunkan ke BS" in await galat(pg.sisihkan(await satu(db, r["id"]), toko))
        return await turun(*a, **k)
    monkeypatch.setattr(bs_nilai, "turunkan_nilai", sela2)
    out = await _jadi_karung(db, r["id"])
    assert (out["rolls"][0]["status"], out["rolls"][0].get("bucket_ref"), len(out["karung"])) == ("consumed", None, 1)


@pytest.mark.parametrize("titik", ["turunkan_nilai", "_konsumsi", "terima_karung"])
async def test_turun_ke_karung_yang_terhenti_diteruskan_sampai_jadi(db, d, monkeypatch, titik):
    """Server mati sebelum nilainya turun, sesudah nilainya nol, atau sebelum karungnya lahir: tidak pernah ada roll seharga nol di stok jual."""
    from services import bs_karung, bs_nilai, bs_regrade, niat
    r, _ = await _roll_bs(db, d)

    async def mati(*a, **k):
        raise SystemExit
    monkeypatch.setattr({"turunkan_nilai": bs_nilai, "_konsumsi": bs_regrade, "terima_karung": bs_karung}[titik], titik, mati)
    kunci = uid("k")
    with pytest.raises(SystemExit):
        await _jadi_karung(db, r["id"], kunci)
    kini = await satu(db, r["id"])
    assert kini["status"] == ("consumed" if titik == "terima_karung" else "hold")
    if kini["status"] == "hold":
        assert "sedang diturunkan ke BS" in await galat(_jadi_karung(db, r["id"]))
    monkeypatch.undo()
    lama = {"updated_at": "2026-12-29T00:00:00+00:00", "created_at": "2026-12-29T00:00:00+00:00"}
    monkeypatch.setattr(niat, "batas_basi", lambda menit=0: "2026-12-01" if menit > 60 else "2999-01-01")
    await db.niat_transaksi.update_one({"doc_id": kunci}, {"$set": lama})
    assert (await niat.sapu())["beres"] >= 1
    assert ((await satu(db, r["id"]))["status"], await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}})) == ("consumed", 1)
    assert (await db.niat_transaksi.find_one({"doc_id": kunci}))["gl_status"] == "posted"
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 1


async def test_turun_ke_karung_gagal_sesudah_nilainya_turun_tetap_ditahan(db, d, monkeypatch):
    from services import bs_regrade
    r, _ = await _roll_bs(db, d)

    async def gagal(*a, **k):
        raise HTTPException(409, "Harganya baru diisi")
    kunci = uid("k")
    monkeypatch.setattr(bs_regrade, "_konsumsi", gagal)
    assert await galat(_jadi_karung(db, r["id"], kunci)) == "Harganya baru diisi"
    kini = await satu(db, r["id"])
    assert (kini["status"], kini["unit_cost"], (await db.niat_transaksi.find_one({"doc_id": kunci}))["gl_status"]) == ("hold", 0, "failed")
    monkeypatch.undo()
    assert (await _jadi_karung(db, r["id"], kunci))["rolls"][0]["status"] == "consumed", "ditekan lagi: diteruskan"


@pytest.mark.parametrize("minta,jadi", [(50.0, 47.0), (20.0, 20.0)])
async def test_retur_beli_mengikuti_panjang_yang_ditahan(db, d, monkeypatch, minta, jadi):
    """Dipotong contoh 3 m sesudah dibaca, sebelum ditahan: 50 − 3 = 47 m × 4.000 = 188.000."""
    from schemas_purchasing import PurchaseReturnCreate, PurchaseReturnItem
    from services import nilai_retur_beli, purchase_return_service as prs
    pid = await barang(db, d, "Kain Klaim Contoh", rol=(50,))
    r, = await rolls(db, pid)
    await db.suppliers.insert_one({"id": (sup := uid("sup")), "name": "Pemasok Uji", "status": "active", "entity_id": KSC})
    asli = nilai_retur_beli.hargai

    async def sela(*a, **k):
        await db.inventory_rolls.update_one({"id": r["id"], "length_remaining": 50}, {"$set": {"length_remaining": 47.0}})
        return await asli(*a, **k)
    monkeypatch.setattr(nilai_retur_beli, "hargai", sela)
    ret = await prs.create_purchase_return(PurchaseReturnCreate(
        supplier_id=sup, warehouse_id=d["wid"], entity_id=KSC, submit_now=True, supplier_flow=True, reason="cacat", notes="", created_by="uji", bypass_import_policy=True,
        items=[PurchaseReturnItem(product_id=pid, quantity=minta, unit="meter", price=4000, reason="cacat", condition="damaged", roll_ids=[r["id"]])]), created_by="uji")
    it = ret["items"][0]
    assert (it["quantity"], it["subtotal"], ret["total_amount"], it["roll_qtys"]) == (jadi, jadi * 4000, jadi * 4000, {r["id"]: 47.0})
    assert "50 menjadi 47" in ret["panjang_disesuaikan"][0] and (await satu(db, r["id"]))["status"] == "quarantine"


async def test_kalimat_penolakan_menyebut_pemegangnya(db, d):
    from services import bs_penghapusan as bh, sample_sale_service as ss
    pid = await barang(db, d, "Kain Bengkel", rol=(50,))
    r, = await rolls(db, pid)
    await atur(db, r["id"], grade="BS", status="wip", repair_open="rpr_9", bucket_ref={"type": "repair", "id": "rpr_9", "number": "RPR-00099"})
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    for kerja in (bh.ajukan(entity_id=KSC, roll_ids=[r["id"]], alasan="Lapuk semua", actor=admin, kunci=uid("k")), ss._resolve_roll(pid, "SKU", 2, "meter", r["id"], "", KSC, "so_x")):
        assert "RPR-00099" in await galat(kerja)
    await atur(db, r["id"], status="quarantine", repair_open="", bucket_ref=None, supplier_return_ref={"id": "pret_9", "no": "KSC/PRET-0009"})
    assert "KSC/PRET-0009" in await galat(ss._resolve_roll(pid, "SKU", 2, "meter", r["id"], "", KSC, "so_x"))


async def test_roll_sisihan_boleh_pindah_gudang(klien, db, d):
    """Pemilik ingin aturan longgar dulu: gudangnya berganti, sisihannya tetap milik toko itu selama dan sesudah perjalanan."""
    from services import roll_service as rol
    pid, rid = await _sisihan(db, d, rol=(50, 50))
    bebas = next(r["id"] for r in await rolls(db, pid) if r["id"] != rid)
    ambil, = await rol.reserve_rolls_for_wh_transfer(pid, d["wid"], KSC, 50, "wt_1")
    assert ambil["id"] == bebas, "tanpa memilih roll, yang tidak disisihkan diambil dulu"
    await rol.reserve_rolls_for_wh_transfer(pid, d["wid"], KSC, 50, "wt_2", roll_ids=[rid])
    pemilik = {"type": "customer", "id": d["toko"][KSC]["id"], "name": "Toko Sinar", "note": ""}
    for langkah, st in ((rol.dispatch_wh_transfer_rolls("wt_2"), "in_transit_transfer"), (rol.receive_wh_transfer_rolls("wt_2", "wh_tujuan"), "available")):
        assert (await satu(db, rid))["earmarked_for"] == pemilik
        await langkah
        assert ((await satu(db, rid))["status"], (await satu(db, rid))["earmarked_for"]) == (st, pemilik)
    assert "Toko Sinar" in await galat(rol.reserve_specific_rolls([{"roll_id": rid, "take_qty": 0}], {"type": "sales_order", "id": "so_lain"}, pid))
    await rol.release_wh_transfer_rolls("wt_1")


async def test_potongan_roll_sisihan_yang_dipindah_membawa_sisihannya(db, d):
    """Bebas 30, sisihan 50, dipindah 60 → potongan 30 dari roll sisihan tetap milik tokonya."""
    from services import roll_service as rol
    pid, rid = await _sisihan(db, d, rol=(50, 30))
    assert (await satu(db, rid))["length_remaining"] == 50
    pegang = await rol.reserve_rolls_for_wh_transfer(pid, d["wid"], KSC, 60, "wt_potong")
    toko = (await satu(db, rid))["earmarked_for"]
    assert sorted((r["length_remaining"], bool(r.get("earmarked_for"))) for r in pegang) == [(30, False), (30, True)]
    await rol.dispatch_wh_transfer_rolls("wt_potong")
    await rol.receive_wh_transfer_rolls("wt_potong", "wh_tujuan")
    tiba = [r for r in await rolls(db, pid) if r["warehouse_id"] == "wh_tujuan"]
    assert [r["earmarked_for"] for r in tiba if r.get("parent_roll_id") == rid] == [toko]


async def test_hold_tanpa_rujukan_bisa_dilepas_dari_kartunya(db, d):
    from services import bs_penghapusan as bh
    pid = await barang(db, d, "Kain Hold Yatim", rol=(50, 30))
    a, b = await rolls(db, pid)
    await atur(db, a["id"], status="hold")
    baris = [await satu(db, a["id"])]
    await rh.tandai_aksi(baris)
    assert baris[0]["aksi_tahan"]["aksi"] == "release"
    await rh.release_roll(baris[0], ALASAN, UJI)
    assert (await satu(db, a["id"]))["status"] == "available"
    dok = {"id": uid("hbs"), "number": "HBS-X", "items": []}
    await atur(db, b["id"], status="hold", bs_hapus_id=dok["id"])
    await bh._lepas_satu(dok, {"roll_id": b["id"], "status_sebelum": "available"}, "Kepala", "ditolak")
    assert ((await satu(db, b["id"]))["status"], (await satu(db, b["id"])).get("bs_hapus_id")) == ("available", None)


async def test_ditolak_selagi_penyapu_menahan_sisanya(db, d, monkeypatch):
    from services import bs_penghapusan as bh
    pid = await barang(db, d, "Kain Usulan Separuh", rol=(50, 30))
    rs_ = [await atur(db, r["id"], grade="BS", unit_cost=0, base_unit_cost=None) for r in await rolls(db, pid)]
    x = {"id": uid("hbs"), "number": uid("HBS"), "entity_id": KSC, "status": "menunggu", "alasan": "Lapuk semua", "updated_at": "2026-12-29T00:00:00", "items": [
        {"roll_id": r["id"], "roll_no": r["roll_no"], "product_id": pid, "qty": r["length_remaining"], "unit": "meter", "nilai": 0, "unit_cost": 0, "base_unit_cost": None,
         "status_sebelum": "available"} for r in rs_]}
    await db.bs_penghapusan.insert_one(dict(x))
    asli = bh._tahan

    async def sela(doc, nama, *, baru):
        await db.bs_penghapusan.update_one({"id": doc["id"]}, {"$set": {"status": "ditolak"}})      # orangnya menolak sesudah penyapu membaca
        await asli(doc, nama, baru=baru)
    monkeypatch.setattr(bh, "_tahan", sela)
    await bh.sapu("2026-12-01", "2999-01-01")
    assert [(r["status"], r.get("bs_hapus_id")) for r in await rolls(db, pid)] == [("available", None)] * 2


async def test_roll_yang_akan_ditahan_penyapu_disebut_dulu(db, d):
    import cek_data_2026_12_29_gagal_qc_belum_ditahan as cek
    from services import inspection_service as ins
    pid = await barang(db, d, "Kain SPK Lama", rol=(50,))
    r, = await rolls(db, pid)
    await atur(db, r["id"], earmarked_for={"type": "customer", "id": "cus_1", "name": "Toko Sinar"})
    i = await _spk4(db, r["id"])
    await db.inspections.update_one({"id": i}, {"$set": {"updated_at": now_iso()}})
    baris = next(x for x in await cek.periksa() if x["roll_no"] == r["roll_no"])
    assert (baris["sebab"], baris["dipakai"]) == ("Bolong", ["Toko Sinar"])
    await ins.sapu_tahan("2026-01-01", "2999-01-01")
    assert (await satu(db, r["id"]))["status"] == "blocked" and not [x for x in await cek.periksa() if x["roll_no"] == r["roll_no"]]


async def test_daftar_ditahan_sama_dengan_saldonya(klien, db, d):
    pid = await barang(db, d, "Kain Daftar Ditahan", rol=(50, 30, 20, 10))
    a, b, c, bebas = await rolls(db, pid)
    await rh.hold_roll(a, "Basah kena hujan", UJI)
    await atur(db, b["id"], status="hold", bs_hapus_id="hbs_1")
    await db.bs_penghapusan.insert_one({"id": "hbs_1", "number": "KSC/HBS-0077", "entity_id": KSC, "status": "menunggu", "items": []})
    await atur(db, c["id"], active_movement={"id": "mv_1", "type": "relokasi"})
    # STOK-1 — daftarnya sekarang bagian Roll dengan keadaan "Belum bisa dipakai"; sebabnya di kolom Untuk
    r = await klien.get("/api/inventory/rolls", headers=d["adm"], params={"product_id": pid, "scope": "stok", "keadaan": "belum_bisa", "page": 1, "page_size": 50})
    daftar = {x["roll_no"]: x for x in r.json()["items"]}
    saldo = await db.inventory_balances.find_one({"product_id": pid})
    assert sum(x["length_remaining"] for x in daftar.values()) == saldo["hold_qty"] + saldo["blocked_qty"] == 100 and bebas["roll_no"] not in daftar
    assert "Basah kena hujan" in daftar[a["roll_no"]]["untuk"] and "KSC/HBS-0077" in daftar[b["roll_no"]]["untuk"] and "perpindahan" in daftar[c["roll_no"]]["untuk"]


async def test_setujui_hapus_roll_sisihan_menyebut_tokonya_dulu(klien, db, d):
    """RL-16484 di data contoh: diajukan hapus sebelum aturan ini, padahal disisihkan."""
    from services import bs_penghapusan as bh
    pid, rid = await _sisihan(db, d, rol=(10,))
    r = await atur(db, rid, grade="BS", unit_cost=0, base_unit_cost=None)
    x = {"id": uid("hbs"), "number": uid("HBS"), "entity_id": KSC, "status": "menunggu", "alasan": "Lapuk semua", "total_nilai": 0, "diajukan_oleh": {"id": "u_x", "name": "Gudang"},
         "items": [{"roll_id": rid, "roll_no": r["roll_no"], "product_id": pid, "qty": 10, "unit": "meter", "nilai": 0, "unit_cost": 0, "base_unit_cost": None, "status_sebelum": "available"}]}
    await db.bs_penghapusan.insert_one(dict(x))
    await atur(db, rid, status="hold", bs_hapus_id=x["id"])
    lihat = (await klien.get(f"/api/bs/penghapusan/{x['id']}", headers=d["adm"])).json()
    assert lihat["items"][0]["disisihkan_untuk"] == "Toko Sinar"
    j = await klien.post(f"/api/bs/penghapusan/{x['id']}/putuskan", headers=d["adm"], json={"setuju": True})
    assert j.status_code == 409 and j.json()["detail"]["code"] == "ROLL_DISISIHKAN" and "Toko Sinar" in j.json()["detail"]["message"]
    assert (await satu(db, rid))["status"] == "hold"
    j = await klien.post(f"/api/bs/penghapusan/{x['id']}/putuskan", headers=d["adm"], json={"setuju": True, "sisihan_dilihat": [rid]})
    kini = await satu(db, rid)
    assert j.status_code == 200 and (kini["status"], kini["earmarked_for"]) == ("consumed", None), j.text
    assert await bh.disisihkan(await bh._ambil(x["id"])) == {}


async def test_saldo_yang_tertinggal_dihitung_ulang_penyapu(db, d, monkeypatch):
    """Menahan hanya satu tulisan, jadi tidak punya kunci yang bisa diteruskan: penyapu menghitung saldonya dari rollnya."""
    from services import niat
    pid = await barang(db, d, "Kain Saldo Tertinggal", rol=(50,))
    r, = await rolls(db, pid)
    await atur(db, r["id"], length_initial=50)      # saldo awalnya dihitung

    async def mati(*a, **k):
        raise SystemExit
    monkeypatch.setattr(rs, "rebuild_segments", mati)
    with pytest.raises(SystemExit):
        await rh.hold_roll(r, "Basah kena hujan", UJI)
    monkeypatch.undo()
    s = await db.inventory_balances.find_one({"product_id": pid})
    assert (s["available_qty"], s["blocked_qty"], (await satu(db, r["id"]))["status"]) == (50, 0, "blocked")
    assert (await niat.sapu())["saldo_dihitung_ulang"] >= 1
    s = await db.inventory_balances.find_one({"product_id": pid})
    assert (s["available_qty"], s["blocked_qty"]) == (0, 50)
    assert (await niat.sapu())["saldo_dihitung_ulang"] == 0
