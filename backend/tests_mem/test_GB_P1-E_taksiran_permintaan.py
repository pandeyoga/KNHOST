"""P1-E butir 1 (X-1) — taksiran nilai Permintaan Internal = harga jual × jumlah, sama dengan yang tampil di formulirnya,
di semua tempat dokumen itu terbaca (daftar, rincian, ringkasan, meja Admin Sales, linimasa, kabar), termasuk dokumen lama.

Hitungan tangan: 3 yard × harga jual 43.000 = 129.000. Harga pokok 30.960 tidak pernah ikut.
"""
from __future__ import annotations

import json
import uuid

import pytest

import nominal_registry as nreg
from services import internal_request_service as svc, nominal

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
JUAL, POKOK, QTY = 43000.0, 30960.0, 3
BOCOR = ("30960", "92880", "30.960", "92.880", "92,880")


def _bersih(isi) -> None:
    teks = json.dumps(isi, ensure_ascii=False)
    for a in BOCOR:
        assert a not in teks, f"{a} ada di {teks[:600]}"


@pytest.fixture(scope="module")
async def barang(db):
    pid = f"p_p1e_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": "P1E-BAMBU", "name": "Bambu P1E", "base_unit": "yard", "status": "active",
                                  "price": JUAL, "harga_pokok": POKOK})
    return pid


@pytest.fixture
def ada_stok(monkeypatch):
    async def _ada(pid, ent):
        return {"own_available": 0.0, "group_available": 50.0, "other_entities_available": 50.0, "by_entity": {KANDA: 50.0}}
    monkeypatch.setattr(svc, "availability", _ada)


async def _lama(db, sales, barang) -> dict:
    """Permintaan yang dibuat sebelum aturan ini: nilainya masih dari harga pokok."""
    nilai = POKOK * QTY
    d = {"id": f"pin_{uuid.uuid4().hex[:8]}", "number": f"KSC/PIN-L{uuid.uuid4().hex[:4]}", "entity_id": KSC, "requester_entity_name": "KSC",
         "items": [{"product_id": barang, "sku": "P1E-BAMBU", "product_name": "Bambu P1E", "unit": "yard", "quantity": QTY, "est_value": nilai}],
         "est_value": nilai, "est_value_basis": "HPP/harga master × jumlah — TAKSIRAN, harga final memakai kontrak internal",
         "reason": "dokumen lama", "status": "submitted", "requested_by": sales["name"], "requested_by_id": sales["id"], "availability_snapshot": [],
         "timeline": [{"event": "submitted", "label": "Permintaan internal diajukan", "note": "1 barang · taksiran Rp 92.880 · dokumen lama"},
                      {"event": "converted", "label": "Jadi transaksi antar-PT", "note": "KDN/ICT-1 ⇄ KSC/ICT-1 · Rp 92.880"}],
         "created_at": "2026-12-01T03:00:00+00:00"}
    await db.internal_requests.insert_one(dict(d))
    return d


async def test_permintaan_baru_ditaksir_dari_harga_jual(klien, db, akun, sesi, barang, ada_stok):
    sales = await akun("sales", entitas=(KSC,))
    h = await sesi(sales, entitas=KSC)
    r = await klien.post("/api/internal-requests", headers=h, json={"items": [{"product_id": barang, "quantity": QTY}], "reason": "stok toko habis"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["est_value"] == JUAL * QTY and d["items"][0]["est_value"] == JUAL * QTY
    _bersih(d)
    assert all("Rp" not in str(t.get("note") or "") for t in d["timeline"])
    kabar = await db.notifications.find({"type": "internal_request_submitted", "ref": d["id"]}, {"_id": 0}).to_list(None)
    assert kabar
    _bersih(kabar)
    disimpan = await db.internal_requests.find_one({"id": d["id"]}, {"_id": 0})
    _bersih(disimpan)


async def test_barang_tanpa_harga_jual_tidak_jatuh_ke_harga_pokok(klien, db, akun, sesi, ada_stok):
    pid = f"p_p1e_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": "P1E-KOSONG", "name": "Belum berharga", "base_unit": "yard", "status": "active", "price": 0, "harga_pokok": POKOK})
    h = await sesi(await akun("sales", entitas=(KSC,)), entitas=KSC)
    r = await klien.post("/api/internal-requests", headers=h, json={"items": [{"product_id": pid, "quantity": QTY}], "reason": "stok toko habis"})
    assert r.status_code == 200 and r.json()["est_value"] == 0, r.text


async def test_permintaan_lama_dibaca_dengan_taksiran_harga_jual(klien, db, akun, sesi, barang, kepala_admin):
    sales = await akun("sales", entitas=(KSC,))
    h, lama = await sesi(sales, entitas=KSC), await _lama(db, sales, barang)
    rinci = (await klien.get(f"/api/internal-requests/{lama['id']}", headers=h)).json()
    assert rinci["est_value"] == JUAL * QTY and rinci["items"][0]["est_value"] == JUAL * QTY
    _bersih(rinci)
    assert "dokumen lama" in rinci["timeline"][0]["note"] and "ICT-1" in rinci["timeline"][1]["note"]
    daftar = (await klien.get("/api/internal-requests", headers=h)).json()
    _bersih(daftar)
    assert daftar["summary"]["open_value"] == JUAL * QTY
    sumber = await klien.get(f"/api/internal-requests/{lama['id']}/sources", headers=kepala_admin)
    _bersih(sumber.json()["request"])
    meja = (await klien.get("/api/sales-admin/desk", headers=kepala_admin)).json()
    baris = next(r for q in meja["queues"] if q["id"] == "permintaan_internal" for r in q.get("items") or q.get("rows") if r["ref_id"] == lama["id"])
    assert baris["value"] == JUAL * QTY


async def test_kabar_lama_bernilai_tertutup_bagi_pembaca_tanpa_izin_harga_pokok(akun, peran_tanpa_acuan):
    note = {"type": "internal_request_submitted", "title": "Permintaan internal KSC/PIN-1", "body": "Ani meminta 1 barang, taksiran Rp 92.880."}
    tanpa = await akun(await peran_tanpa_acuan({"internal_request": ["view", "convert"], "nominal": ["harga_jual"]}, label="Tanpa harga pokok"), entitas=(KSC,))
    dengan = await akun("manager", entitas=(KSC,))
    assert "92.880" not in (await nominal.kabar_untuk(tanpa, note))["body"]
    assert "92.880" in (await nominal.kabar_untuk(dengan, note))["body"]


async def test_perkiraan_dari_harga_modal_pt_lain_hanya_untuk_pemegang_izin(klien, db, akun, sesi, peran_tanpa_acuan, barang, ada_stok, monkeypatch, kepala_admin):
    async def _harga(*a, **k):
        return {"unit_price": POKOK, "source": "at_cost", "contract_id": ""}

    async def _atur(key, ent):
        return "at_cost"
    monkeypatch.setattr(svc.ics, "_resolve_price", _harga)
    monkeypatch.setattr(svc.ics, "_config", _atur)
    lama = await _lama(db, await akun("sales", entitas=(KSC,)), barang)
    u = await akun(await peran_tanpa_acuan({"internal_request": ["view", "convert"], "nominal": ["harga_jual"]}, label="Pemilih sumber"), entitas=(KSC, KANDA))
    r = await klien.get(f"/api/internal-requests/{lama['id']}/sources", headers=await sesi(u, entitas=KSC))
    assert r.status_code == 200, r.text
    _bersih(r.json())
    assert all(c["price_hidden"] and c["price_preview"] is None for c in r.json()["candidates"])
    r = await klien.get(f"/api/internal-requests/{lama['id']}/sources", headers=kepala_admin)
    assert any(c["price_preview"] == POKOK * QTY and not c["price_hidden"] for c in r.json()["candidates"])


async def test_tanpa_izin_harga_jual_taksirannya_disamarkan(klien, db, akun, sesi, peran_tanpa_acuan, barang):
    assert nominal.jalur_untuk("/api/internal-requests/pin_1") in nreg.JENIS
    u = await akun(await peran_tanpa_acuan({"internal_request": ["view"]}, label="Tanpa harga jual"), entitas=(KSC,))
    lama = await _lama(db, u, barang)
    d = (await klien.get(f"/api/internal-requests/{lama['id']}", headers=await sesi(u, entitas=KSC))).json()
    assert d["est_value"] == nreg.MASK and d["items"][0]["est_value"] == nreg.MASK and d["items"][0]["quantity"] == QTY
