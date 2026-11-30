"""G2-D T3 (4c; audit 09-NL-04, 08 §5 butir 3) — keputusan "butuh orang kedua" dipotret di dokumen saat diajukan.

Satu bentuk potret (`dual_control.potret_keputusan`) yang disimpan dokumen dan dipakai pemutus lewat
`periksa/tolak_bila_pelaku_sama(..., dua_orang=dua_orang_dari(potret))`, sehingga mengubah batas di Pusat Pengaturan
sesudah diajukan tidak menggeser keputusan dokumen itu. Logika `dual_control` (jumlah orang, batas, putus sendiri) tidak
berubah. Pemasangan pertama: pengajuan kas keluar manual (PKK) — alur lewat API `POST /api/cash-transactions`.

Bawaan yang dipakai (registry): `kontrol.kas_keluar_manual` min_orang "1", batas Rp 1.000.000 ("di atas" = lebih dari);
`kontrol.pindah_saldo_kas` min_orang "2" tanpa nominal.
"""
from __future__ import annotations

import itertools

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI, pt_uji

pytestmark = pytest.mark.anyio

_urut = itertools.count(1)


async def _atur(key, nilai, eid):
    from services import config_resolver as resolver
    await resolver.set_value(key, nilai, scope_type="entity", scope_id=eid, reason="uji G2D T3", actor="uji")


async def test_T3_U1_potret_batas_nominal():
    from services import dual_control as dc
    eid = await pt_uji(f"G2DT3A{next(_urut)}")
    p = await dc.potret_keputusan("kas_keluar_manual", eid, 1_500_000)
    assert {k: p[k] for k in ("aksi", "dua_orang", "min_orang", "batas_nominal", "nominal", "sebab")} == {
        "aksi": "kas_keluar_manual", "dua_orang": True, "min_orang": "1", "batas_nominal": 1_000_000.0,
        "nominal": 1_500_000.0, "sebab": "batas_nominal"}
    assert p["dinilai_pada"]
    p = await dc.potret_keputusan("kas_keluar_manual", eid, 1_000_000)          # = batas → tidak di atas
    assert (p["dua_orang"], p["sebab"]) == (False, "")


async def test_T3_U2_potret_jumlah_orang_dan_tanpa_nominal():
    from services import dual_control as dc
    eid = await pt_uji(f"G2DT3B{next(_urut)}")
    await _atur("kontrol.kas_keluar_manual.min_orang", "2", eid)
    p = await dc.potret_keputusan("kas_keluar_manual", eid, 10)
    assert (p["dua_orang"], p["min_orang"], p["sebab"]) == (True, "2", "jumlah_orang")
    p = await dc.potret_keputusan("pindah_saldo_kas", eid)                       # bawaan "2", tanpa nominal
    assert (p["dua_orang"], p["batas_nominal"], p["sebab"]) == (True, None, "jumlah_orang")
    # Pemanggil yang menilai aturan tambahan (mis. batas harian, T11) menyebut sebabnya sendiri.
    p = await dc.potret_keputusan("kas_keluar_manual", eid, 10, dua_orang=True, sebab="batas_harian")
    assert (p["dua_orang"], p["sebab"]) == (True, "batas_harian")


async def test_T3_U3_pemutus_memakai_potret_bukan_pengaturan_sekarang():
    from services import dual_control as dc
    eid = await pt_uji(f"G2DT3C{next(_urut)}")
    potret = await dc.potret_keputusan("kas_keluar_manual", eid, 1_500_000)
    assert dc.dua_orang_dari(potret) is True and dc.dua_orang_dari(None) is None and dc.dua_orang_dari({}) is None
    await _atur("kontrol.kas_keluar_manual.batas_nominal", 5_000_000, eid)      # batas dinaikkan sesudah diajukan
    # O0-1 (G2-C1): di PT uji tanpa pemegang izin lain pengaju boleh memutus sendiri — dimatikan supaya yang teruji
    # adalah potretnya, bukan jalan "satu-satunya pemegang izin".
    await _atur("kontrol.satu_pemegang_boleh_sendiri", False, eid)
    pengaju = {"id": "usr_g2dt3", "name": "Pengaju T3", "role": "finance", "email": "t3@uji.id"}
    dok = {"id": "x", "entity_id": eid, "created_by_id": pengaju["id"]}
    sekarang = await dc.periksa("kas_keluar_manual", dok, pengaju, eid, nominal=1_500_000, pengaju=[pengaju["id"]])
    assert sekarang["dua_orang"] is False                                         # dinilai sekarang: tidak perlu
    with pytest.raises(HTTPException) as e:                                       # dinilai dari potret: tetap dua orang
        await dc.tolak_bila_pelaku_sama("kas_keluar_manual", dok, pengaju, eid, nominal=1_500_000,
                                        pengaju=[pengaju["id"]], dua_orang=dc.dua_orang_dari(potret))
    assert e.value.status_code == 403


async def test_T3_U4_pengajuan_kas_keluar_menyimpan_potret(klien, akun, sesi, peran_tanpa_acuan):
    from schemas_finance import BankAccountCreate
    from services import bank_service
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji(f"G2DT3D{next(_urut)}")
    rek = await bank_service.create_account(BankAccountCreate(name="BCA G2D T3", account_type="bank", entity_id=eid,
                                                              opening_balance=50_000_000), AKTOR_UJI)
    invalidate_status_cache()
    rid = await peran_tanpa_acuan({"cash": ["view", "create"]}, label="G2D T3 Kas")
    u = await akun(rid, entitas=(eid,))
    h = await sesi(u, entitas=eid)
    r = await klien.post("/api/cash-transactions", headers=h, json={
        "cash_type": "kas_besar", "direction": "out", "amount": 1_500_000, "category": "operasional",
        "description": "uji potret", "account_id": rek["id"]})
    assert r.status_code == 202, r.text
    p = r.json()["request"]
    kp = p["kontrol_potret"]
    assert {k: kp[k] for k in ("aksi", "dua_orang", "min_orang", "batas_nominal", "nominal", "sebab")} == {
        "aksi": "kas_keluar_manual", "dua_orang": True, "min_orang": "1", "batas_nominal": 1_000_000.0,
        "nominal": 1_500_000.0, "sebab": "batas_nominal"}
