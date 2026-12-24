"""G2-C (SSOT-13) — PPh manual di rekap = PPh yang dicatat, dan masa yang sudah dilaporkan tidak berubah."""
import copy

import pytest

pytestmark = pytest.mark.anyio
E, MASA = "ent_ksc", "2026-10"


async def _tarif(db, monkeypatch, tarif: float, aktif: bool = True):
    from services import tax_center_service as svc
    asli = svc.get_effective_settings

    async def palsu(ent=None):
        s = copy.deepcopy(await asli(ent))
        for b in s["tax"]["pph_items"]:
            if b["code"] == "pph23":
                b.update(rate=tarif, enabled=aktif)
        return s
    monkeypatch.setattr(svc, "get_effective_settings", palsu)


async def _rekap(klien, h, ent=E):
    r = await klien.get("/api/tax/summary", headers=h, params={"entity_id": ent, "period": MASA})
    assert r.status_code == 200, r.text
    return r.json()["pph"]


def _butir(pph, kode="pph23"):
    return next((i for i in pph["items"] if i["code"] == kode), None)


async def test_tarif_dari_server_dan_rekap_dari_rekaman(klien, db, kepala_admin, monkeypatch):
    await _tarif(db, monkeypatch, 2.0)
    # Layar yang mengirim tarif lain (atau tidak mengirim) tidak menentukan pajaknya.
    r = await klien.post("/api/tax/pph-records", headers=kepala_admin,
                         json={"entity_id": E, "period": MASA, "code": "pph23", "rate": 9, "dpp": 10_000_000})
    assert r.status_code == 200 and (r.json()["rate"], r.json()["amount"]) == (2.0, 200_000), r.text
    # Tarif berubah: yang sudah dicatat tetap 2%, catatan baru memakai 4%.
    await _tarif(db, monkeypatch, 4.0)
    b = _butir(await _rekap(klien, kepala_admin))
    assert (b["dpp"], b["amount"], b["tarif_rekaman"]) == (10_000_000, 200_000, [2.0])
    await klien.post("/api/tax/pph-records", headers=kepala_admin, json={"entity_id": E, "period": MASA, "code": "pph23", "dpp": 1_000_000})
    b = _butir(await _rekap(klien, kepala_admin))
    assert (b["amount"], b["tarif_rekaman"]) == (240_000, [2.0, 4.0])


async def test_rekaman_lama_tanpa_tarif_tetap_terhitung(klien, db, kepala_admin, monkeypatch):
    await _tarif(db, monkeypatch, 2.0)
    await db.tax_pph_records.insert_one({"id": "pphr_lama", "entity_id": "ent_kanda", "period": MASA, "code": "pph23", "rate": 0.0,
                                         "dpp": 500_000, "amount": 0.0, "created_at": "2026-10-05T03:00:00+00:00"})
    assert _butir(await _rekap(klien, kepala_admin, "ent_kanda"))["amount"] == 10_000


async def test_masa_dilaporkan_tidak_berubah(klien, db, kepala_admin, monkeypatch):
    await db.sales_orders.insert_one({"id": "so_pph_a", "entity_id": E, "status": "confirmed", "order_date": "2026-10-10",
                                      "net_subtotal": 40_000_000})
    r = await klien.post(f"/api/tax/periods/{MASA}/lock", headers=kepala_admin, json={"entity_id": E, "note": "SPT"})
    assert r.status_code == 200, r.text
    awal = await _rekap(klien, kepala_admin)
    assert awal["dibekukan"] and awal["total"] == r.json()["snapshot"]["pph_total"] and not any(i["editable"] for i in awal["items"])
    # Sesudah dilaporkan: tarif berubah, butirnya dimatikan, pesanan bulan itu bertambah — rekapnya tetap.
    await _tarif(db, monkeypatch, 15.0, aktif=False)
    await db.sales_orders.insert_one({"id": "so_pph_b", "entity_id": E, "status": "confirmed", "order_date": "2026-10-11",
                                      "net_subtotal": 90_000_000})
    kini = await _rekap(klien, kepala_admin)
    assert kini.pop("hitungan_kini") != awal["total"] and "hitungan_kini" not in awal   # selisihnya disebut, bukan disembunyikan
    assert kini == awal
    # Semua PT = angka beku PT ini + hitungan PT yang belum melaporkan.
    semua = await _rekap(klien, kepala_admin, "all")
    assert _butir(semua)["amount"] >= _butir(awal)["amount"]
    # Dibuka lagi (dengan alasan): kembali dihitung.
    r = await klien.post(f"/api/tax/periods/{MASA}/unlock", headers=kepala_admin, json={"entity_id": E, "reason": "pembetulan SPT"})
    assert r.status_code == 200 and r.json()["history"][0]["pph"]["total"] == awal["total"]
    kini = await _rekap(klien, kepala_admin)
    assert "dibekukan" not in kini and _butir(kini) is None


async def test_pph_omzet_menyebut_asal_angkanya(klien, db, kepala_admin):
    from services import tax_center_service as svc
    out = await svc.compute_pph(E, MASA, [{"code": "pph_final", "name": "PPh final", "rate": 0.5, "basis": "omzet", "enabled": True}])
    assert "pesanan" in out["items"][0]["keterangan"] and "buku besar" in out["items"][0]["keterangan"]
