"""G3-C T4 — meja & pelacak per kelompok nominal (12-NM-01, NM-04, DP-08; M36 b).

Peran uji: kustom TANPA ACUAN berizin kerja Admin Sales (`order.view`, `order.confirm`) tanpa `nominal.harga_jual`.
Hitungan tangan: dua SO terbuka Rp2.220.000 + Rp3.330.000 = total antrean Rp5.550.000 → tersamar semua (total hanya
dikirim bila semua baris terlihat); subjudul tidak memuat angka sehingga kotak cari tidak bisa menemukannya.
"""
from __future__ import annotations

import ast
import json
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
MASK = "••••"
BACKEND = Path(__file__).resolve().parents[1]


async def _so(db, total: float) -> dict:
    sid = f"so_g3c_t4_{uuid.uuid4().hex[:6]}"
    so = {"id": sid, "number": f"SO-G3C4-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "cus_g3c_t4",
          "customer_name": "Toko Meja", "customer_city": "Bandung", "sales_name": "Sales Uji", "status": "approved",
          "order_type": "regular", "grand_total": total, "total_amount": total, "paid_total": 0.0,
          "created_at": "2026-11-27T00:00:00+00:00", "updated_at": "2026-11-27T00:00:00+00:00",
          "items": [{"product_id": "p_g3c4", "product_name": "Kain Meja", "quantity": 4, "unit": "yard",
                     "price": total / 4, "line_total": total}]}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _sesi_peran(peran_tanpa_acuan, akun, sesi, izin, label):
    rid = await peran_tanpa_acuan(izin, label=label)
    return await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)


async def test_G3C_T4_U1_meja_admin_sales_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    a, b = await _so(db, 2220000.0), await _so(db, 3330000.0)
    h = await _sesi_peran(peran_tanpa_acuan, akun, sesi, {"order": ["view", "confirm"]}, "Meja Tanpa Harga Uji")
    r = await klien.get("/api/sales-admin/desk", headers=h)
    assert r.status_code == 200, r.text
    assert r.headers.get("x-kn-nominal-hidden") == "harga_jual"
    teks = json.dumps(r.json(), ensure_ascii=False)
    for angka in ("2220000", "3330000", "5550000", "2.220.000", "555000"):
        assert angka not in teks, angka
    q = next(q for q in r.json()["queues"] if q["id"] == "perlu_verifikasi")
    mine = [x for x in q["rows"] if x["ref_id"] in (a["id"], b["id"])]
    assert len(mine) == 2 and all(x["value"] == MASK for x in mine)
    assert q["total_value"] == MASK and q["value_masked"] is True and q["count"] >= 2   # jumlah baris tetap angka
    assert all(x["title"] == "Toko Meja" and x["number"].startswith("SO-G3C4") for x in mine)


async def test_G3C_T4_U2_meja_berizin_utuh(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db, 1110000.0)
    h = await _sesi_peran(peran_tanpa_acuan, akun, sesi, {"order": ["view", "confirm"], "nominal": ["harga_jual"]},
                          "Meja Berharga Uji")
    r = await klien.get("/api/sales-admin/desk", headers=h)
    assert r.status_code == 200 and "x-kn-nominal-hidden" not in r.headers
    q = next(q for q in r.json()["queues"] if q["id"] == "perlu_verifikasi")
    row = next(x for x in q["rows"] if x["ref_id"] == so["id"])
    assert row["value"] == 1110000.0 and isinstance(q["total_value"], float) and "value_masked" not in q


async def test_G3C_T4_U3_pelacak_so_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db, 4440000.0)
    h = await _sesi_peran(peran_tanpa_acuan, akun, sesi, {"order": ["view"]}, "Pelacak Tanpa Harga Uji")
    r = await klien.get("/api/desks/so-tracker?desk=sales_admin", headers=h)
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["rows"] if x["id"] == so["id"])
    assert row["grand_total"] == MASK and isinstance(row["age_days"], int) and row["status"] == "approved"
    assert "4440000" not in json.dumps(r.json())


# ─── Penjaga: setiap antrean meja terdaftar kelompoknya (12-NM-01 "wajib, dijaga ratchet") ──────────────────────────
#: Berkas pembangun meja → fungsi → meja. Fungsi baru pembangun antrean di berkas ini WAJIB ditambahkan di sini.
PEMBANGUN = {
    "services/work_desk_service.py": {"sales_admin_desk": "sales_admin", "finance_desk": "finance", "md_desk": "md",
                                      "warehouse_admin_desk": "warehouse_admin",
                                      # G3-A — pembangun bersama (Meja Keuangan/Meja Saya; Meja MD/Meja Saya)
                                      "opname_kas_queue": "finance", "makloon_queues": "md"},
    "services/role_desk_service.py": {"*": "me"},
    "routers/sample_orders.py": {"sample_desk": "sample"},
}


def _antrean_di(rel: str):
    tree = ast.parse((BACKEND / rel).read_text(encoding="utf-8"))
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for n in ast.walk(fn):
                if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "_queue" and n.args \
                        and isinstance(n.args[0], ast.Constant):
                    yield fn.name, n.args[0].value


def test_G3C_T4_U4_setiap_antrean_meja_terdaftar():
    import nominal_registry as nr
    from services.desk_queue_access import QUEUE_PERMISSIONS
    belum = []
    for meja, tabel in QUEUE_PERMISSIONS.items():
        belum += [(meja, q) for q in tabel if (meja, q) not in nr.ANTREAN]
    for rel, peta in PEMBANGUN.items():
        for fn, qid in _antrean_di(rel):
            meja = peta.get(fn) or peta.get("*") or ("finance" if fn.startswith("_keu_") else None)   # `_keu_*` = potongan Meja Keuangan
            if fn == "return_receipt_qc_queue" or fn == "escalation_queue":
                meja = "me"
            assert meja, f"{rel}:{fn} membangun antrean '{qid}' — daftarkan fungsi meja di PEMBANGUN & ANTREAN"
            if (meja, qid) not in nr.ANTREAN:
                belum.append((meja, qid))
    assert not belum, f"antrean meja tanpa kelompok nominal (nominal_registry.ANTREAN): {sorted(set(belum))}"
