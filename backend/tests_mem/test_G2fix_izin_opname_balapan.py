"""G2-fix putaran tambahan (tinjauan ulang Z-I3) — opname dibukukan sendiri: balapan, Aturan Persetujuan, jalur cadangan.

* Balapan (Important, probe peninjau `test_zz_probe_opname_race.py`): dua Hitung bersamaan untuk SATU rekening, selisih
  sama-sama −3.000 dalam toleransi. Dulu keduanya lolos "satu opname menunggu per rekening" (cek & sisip tidak atomik) dan
  keduanya dibukukan sendiri → dua kas Rp3.000, saldo buku 994.000 padahal uang fisik 997.000. Kini pembukuan sendiri
  memegang klaim per REKENING (`bank_accounts`, `atomic_claim`) dan, di bawah klaim itu, menolak bila ada opname lain di
  rekening itu yang disimpan/berubah sesudah saldo buku opname ini dipotret (`potret_pada`) → opname itu menunggu orang
  kedua. Hasil: paling banyak satu kas, saldo buku = uang fisik bila dibukukan.
* Aturan Persetujuan `cash_count` tersimpan yang menyebut pemutus tertentu untuk nominal itu → tidak dibukukan sendiri.
* Jalur cadangan: penghitung yang memegang `cash.approve` (dan tercantum di aturan) menyetujui selisih dalam toleransi
  lewat Setujui (kontrol dua orang tidak menuntut orang kedua di bawah toleransi).

Fixture: PT uji baru per kasus, rekening Kas Kasir saldo awal Rp1.000.000; peran kasir Tanpa Acuan.
"""
from __future__ import annotations

import asyncio
import itertools
import uuid

import pytest

from pembantu import AKTOR_UJI, pt_uji

pytestmark = pytest.mark.anyio
URL = "/api/cash-counts"
_urut = itertools.count(1)


async def _pt(akun, sesi, peran_tanpa_acuan, izin=("view", "create")):
    from schemas_finance import BankAccountCreate
    from services import bank_service
    from services.entity_lifecycle_service import invalidate_status_cache
    kode = f"G2FXRR{next(_urut)}"
    eid = await pt_uji(kode)
    invalidate_status_cache()
    acc = await bank_service.create_account(BankAccountCreate(name=f"Kas Kasir {kode}", account_type="cash",
                                                              cash_type="kas_kasir", entity_id=eid,
                                                              opening_balance=1_000_000), AKTOR_UJI)
    rid = await peran_tanpa_acuan({"cash": list(izin)}, label=f"Kasir {kode}")
    kasir = await akun(rid, entitas=(eid,))
    return {"id": eid, "rek": acc["id"], "rid": rid, "kasir": kasir, "h": await sesi(kasir, entitas=eid)}


async def _kas_opname(db, eid):
    return await db.cash_transactions.find({"ref_type": "cash_count", "entity_id": eid, "status": {"$ne": "void"}},
                                           {"_id": 0}).to_list(10)


async def test_G2fix_Z_I3r_dua_hitung_bersamaan_paling_banyak_satu_kas(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                       monkeypatch):
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    asli = ccs.saldo_buku

    async def lambat(a):   # jendela balapan: potret saldo diperlambat (pola probe peninjau)
        v = await asli(a)
        await asyncio.sleep(0.05)
        return v
    monkeypatch.setattr(ccs, "saldo_buku", lambat)

    async def kirim():
        return await klien.post(URL, headers={**pt["h"], "Idempotency-Key": uuid.uuid4().hex},
                                json={"account_id": pt["rek"], "jumlah_fisik": 997_000, "catatan": "balapan"})
    r1, r2 = await asyncio.gather(kirim(), kirim())
    monkeypatch.setattr(ccs, "saldo_buku", asli)
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    kas = await _kas_opname(db, pt["id"])
    assert len(kas) <= 1, kas
    saldo = await ccs.saldo_buku(await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0}))
    assert saldo == (997_000.0 if kas else 1_000_000.0), (saldo, kas)
    status = sorted(r.json()["status"] for r in (r1, r2))
    assert status in (["disetujui", "menunggu_persetujuan"], ["menunggu_persetujuan", "menunggu_persetujuan"]), status
    for r in (r1, r2):
        if r.json()["status"] == "menunggu_persetujuan":
            assert r.json()["terbit_error"], r.json()        # alasan tidak dibukukan sendiri tertulis
    assert await db.cash_count_locks.count_documents({"_id": pt["rek"]}) == 0   # kunci rekening dilepas


async def test_G2fix_Z_I3r_kunci_rekening_hidup_menunggu_basi_diambil_alih(klien, db, akun, sesi, peran_tanpa_acuan):
    """FIXTURE kunci rekening: hidup (baru) → opname menunggu orang kedua dengan alasan "sedang dibukukan"; basi (lebih
    dari 300 detik, proses mati) → diambil alih, opname dibukukan sendiri."""
    from core_utils import now_iso
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    await db.cash_count_locks.insert_one({"_id": pt["rek"], "token": "lk_uji", "oleh": "uji", "mulai": now_iso()})
    d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert (d["status"], d["terbit_error"]) == ("menunggu_persetujuan", ccs.PESAN_REKENING_SIBUK), d
    r = await klien.post(f"{URL}/{d['id']}/reject", headers=await sesi("admin@kainnusantara.id", entitas=pt["id"]),
                         json={"alasan": "uji kunci rekening"})
    assert r.status_code == 200, r.text
    await db.cash_count_locks.update_one({"_id": pt["rek"]}, {"$set": {"mulai": "2026-01-01T00:00:00+00:00"}})
    d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert (d["status"], d.get("dibukukan_sendiri")) == ("disetujui", True), d
    assert await db.cash_count_locks.count_documents({"_id": pt["rek"]}) == 0


async def test_G2fix_Z_I3r_opname_lain_sesudah_potret_tidak_dibukukan_sendiri(klien, db, akun, sesi,
                                                                              peran_tanpa_acuan):
    """Berurutan tanpa balapan: opname A dibukukan sendiri, opname B dihitung sesudahnya → B dibukukan (potretnya sudah
    memuat kas A). Fixture: opname C (rekening sama) berubah SESUDAH potret D → D menunggu orang kedua."""
    from core_utils import now_iso
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    b = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 995_000})).json()
    assert (a["status"], b["status"], b["saldo_buku"], b["selisih"]) == ("disetujui", "disetujui", 997_000.0, -2_000.0)
    # D: sisip langsung (FIXTURE, menunggu) dengan potret lama, lalu opname lain di rekening itu berubah sesudahnya
    doc = {**(await db.cash_counts.find_one({"id": b["id"]}, {"_id": 0})), "id": f"opk_g2fxrr_{uuid.uuid4().hex[:6]}",
           "number": "OPK-UJI-D", "status": "menunggu_persetujuan", "potret_pada": "2026-01-01T00:00:00+00:00",
           "cash_id": "", "cash_number": "", "perlakuan": "", "dibukukan_sendiri": False}
    await db.cash_counts.insert_one(dict(doc))
    await db.cash_counts.update_one({"id": b["id"]}, {"$set": {"updated_at": now_iso()}})
    alasan = await ccs._bukukan_sendiri(doc, pt["kasir"], 5_000.0)
    assert alasan and b["number"] in alasan, alasan
    assert (await db.cash_counts.find_one({"id": doc["id"]}, {"_id": 0}))["status"] == "menunggu_persetujuan"


async def test_G2fix_Z_I3p_aturan_persetujuan_tersimpan_dihormati_dan_jalur_cadangan(klien, db, akun, sesi,
                                                                                     peran_tanpa_acuan):
    """Aturan Persetujuan `cash_count` PT menyebut peran kasir itu sendiri untuk semua nilai → selisih −3.000 (dalam
    toleransi) TIDAK dibukukan sendiri: menunggu. Kasir memegang `cash.approve` → Setujui sendiri lolos (dalam toleransi
    tidak butuh orang kedua; peran tercantum di aturan) → kas Rp3.000, saldo 997.000."""
    from services import approval_policy_service as aps
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan, izin=("view", "create", "approve"))
    rid = f"apl_g2fxrr_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row("cash_count", pt["id"], 1, [pt["rid"]], setara=False),
                                           "id": rid, "version": 1})
    try:
        d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
        assert (d["status"], d["cash_id"]) == ("menunggu_persetujuan", ""), d
        assert "Aturan Persetujuan" in d["terbit_error"], d["terbit_error"]
        assert await _kas_opname(db, pt["id"]) == []
        r = await klien.post(f"{URL}/{d['id']}/approve", headers=pt["h"], json={"perlakuan": "selisih_kas"})
        assert r.status_code == 200 and r.json()["status"] == "disetujui", r.text
        assert not r.json().get("dibukukan_sendiri") and r.json()["disetujui_oleh_id"] == pt["kasir"]["id"]
        assert [k["amount"] for k in await _kas_opname(db, pt["id"])] == [3_000.0]
        acc = await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0})
        assert await ccs.saldo_buku(acc) == 997_000.0
    finally:
        await db.approval_policies.delete_one({"id": rid})


async def test_G2fix_Z_I3p_aturan_hanya_di_atas_nilai_tidak_menahan(klien, db, akun, sesi, peran_tanpa_acuan):
    """Aturan tersimpan hanya untuk selisih ≥ Rp4.000 (peran Admin) → selisih −3.000 tidak tercakup → tetap dibukukan
    sendiri; teks bantuan toleransi menyebut Aturan Persetujuan."""
    import config_registry as reg
    from services import approval_policy_service as aps
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    rid = f"apl_g2fxrr_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row("cash_count", pt["id"], 1, ["admin"], setara=False,
                                                      min_amount=4_000), "id": rid, "version": 1})
    try:
        d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
        assert (d["status"], d.get("dibukukan_sendiri")) == ("disetujui", True), d
    finally:
        await db.approval_policies.delete_one({"id": rid})
    assert "Aturan Persetujuan" in reg.require("kontrol.selisih_kas.batas_nominal")["help"]
