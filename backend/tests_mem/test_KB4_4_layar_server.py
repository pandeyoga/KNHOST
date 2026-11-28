"""KB-4 Tugas 4b — bagian server untuk layar uang muka: antrean Pusat Persetujuan + Aturan Persetujuan untuk usulan pindah
saldo uang muka pemasok, tautan layar (Posting Gagal, butir tutup buku), menu di katalog akses, label sumber jurnal.

Rancangan: `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` §5.4–§5.6. Pola Kas & Bank 1 (pindah saldo kas
per rekening, `test_KB1_6_layar_server.py` U3/U4/U7): baris `QUEUES` + umur tunggu, jenis `approval_kinds` satu jenjang
ber-izin pintu (`accounting.manage`), `guard_door` di kedua pintu keputusan. Ditinggalkan Tugas 3 karena invarian D
(`verify_approval_queues`) mewajibkan view antrean dirender `AppViewRouter.jsx` — layarnya lahir di tugas ini.
"""
from __future__ import annotations

import itertools

import pytest

from pembantu import pt_uji

pytestmark = pytest.mark.anyio

PENYIAP = {"id": "usr_kb44_siap", "name": "Sinta Penyiap KB44", "role": "finance", "email": "sinta.kb44@uji.id"}
PENYETUJU = {"id": "usr_kb44_setuju", "name": "Bayu Penyetuju KB44", "role": "finance", "email": "bayu.kb44@uji.id"}
_urut = itertools.count(1)


async def _pt() -> str:
    """PT uji kosong (buku pembantu uang muka pemasok 0 → usulan bertotal 0, tanpa penahan)."""
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji(f"KB44P{next(_urut)}")
    invalidate_status_cache()
    return eid


# ── U1 — antrean Persetujuan Menunggu menghitung usulan pindah saldo uang muka pemasok yang menunggu ─────────────────
async def test_KB4_4_U1_antrean_pindah_uang_muka_pemasok(db):
    import approval_kinds
    from services import approval_backlog_service as abl
    from services import supplier_advance_cutover_service as cut
    eid = await _pt()
    usulan = await cut.siapkan(eid, PENYIAP)
    assert usulan["status"] == "menunggu", usulan
    out = await abl.backlog(eid, with_oldest=True, oldest_limit=50)
    per = {r["key"]: r for r in out["all_items"]}
    q = per["pindah_uang_muka_pemasok"]
    assert (q["count"], q["view"], q["label"]) == (1, "uang-muka-pemasok",
                                                  "Pindah saldo uang muka pemasok menunggu persetujuan"), q
    tua = [r for r in out["oldest"] if r["id"] == usulan["id"]]
    assert len(tua) == 1 and tua[0]["key"] == "pindah_uang_muka_pemasok", out["oldest"]
    assert (tua[0]["number"], tua[0]["title"]) == (usulan["label"], PENYIAP["name"]), tua
    # Jenis dokumen Aturan Persetujuan: izin pintu yang sama, satu jenjang (pintu diputus satu orang) — pola KB-1.
    k = approval_kinds.APPROVAL_KINDS["pindah_uang_muka_pemasok"]
    assert (k["queue_key"], k["permissions"], k["max_levels"], k["group"]) == \
        ("pindah_uang_muka_pemasok", ("accounting.manage",), 1, "Keuangan")
    # Sesudah diputus: tidak menunggu lagi.
    await cut.tolak(usulan["id"], "uji tolak KB44", PENYETUJU)
    per = {r["key"]: r for r in (await abl.backlog(eid))["all_items"]}
    assert per["pindah_uang_muka_pemasok"]["count"] == 0


# ── U2 — Aturan Persetujuan berlaku di kedua pintu (bawaan: semua pemegang `accounting.manage`) ──────────────────────
async def test_KB4_4_U2_aturan_persetujuan_berlaku_di_pintu(klien, db, akun, sesi, peran_tanpa_acuan):
    from services import supplier_advance_cutover_service as cut
    eid = await _pt()
    peran = await peran_tanpa_acuan({"accounting": ["view", "manage"]}, label="KB44 Akuntansi Kelola")
    rekan = await sesi(await akun(peran, entitas=(eid,)), entitas=eid)
    u = await cut.siapkan(eid, PENYIAP)
    # Admin membatasi pemutus pindah saldo uang muka pemasok PT ini ke Admin saja → peran lain ditolak dengan kalimat aturan.
    await db.approval_policies.insert_one({
        "id": "apl_kb44_pum", "doc_kind": "pindah_uang_muka_pemasok", "entity_id": eid, "level": 1,
        "label": "Persetujuan", "min_amount": 0, "max_amount": None, "roles": ["admin"], "any_holder": False, "sort": 1,
        "active": True, "source": "uji"})
    for aksi, isi in (("setujui", {"sidik": u["sidik"]}), ("tolak", {"alasan": "uji aturan KB44"})):
        r = await klien.post(f"/api/uang-muka-pemasok/pindah/{u['id']}/{aksi}", headers=rekan, json=isi)
        assert r.status_code == 403, (aksi, r.text)
        assert "Peran Anda belum tercantum di Aturan Persetujuan" in r.json()["detail"], r.text
    assert (await db.supplier_advance_cutovers.find_one({"id": u["id"]}, {"_id": 0}))["status"] == "menunggu"
    await db.approval_policies.delete_one({"id": "apl_kb44_pum"})
    r = await klien.post(f"/api/uang-muka-pemasok/pindah/{u['id']}/setujui", headers=rekan, json={"sidik": u["sidik"]})
    assert r.status_code == 200 and r.json()["status"] == "disetujui", r.text


# ── U3 — tautan layar: Posting Gagal → layar pindah saldo; butir tutup buku → Kas Kecil bagian Uang muka terbuka ──────
async def test_KB4_4_U3_tautan_layar_dan_label_jurnal(db):
    from services import closing_checklist as ceklis
    from services import gl_service as gl
    from services import posting_registry as reg
    assert reg.KINDS["pindah_uang_muka_pemasok"]["link"]["view"] == "uang-muka-pemasok"
    tautan = {key: link for key, _label, link, _bulanan, _fn in ceklis.CHECKS}
    # Kas Kecil memilih bagiannya lewat `preset.bagian` (sama dengan "Dana tetap"), bukan kunci preset baru.
    assert tautan["uang_muka_cocok"] == {"view": "petty-cash", "preset": {"bagian": "uang-muka-terbuka"}}
    assert gl.journal_source_label(gl.SOURCE_PINDAH_UANG_MUKA_PEMASOK) == "Pindah Saldo Uang Muka Pemasok"


# ── U4 — katalog akses: tab tersembunyi Pindah saldo uang muka pemasok = Akuntansi tingkat kelola ────────────────────
async def test_KB4_4_U4_menu_katalog_akses(db):
    import access_modules as am
    assert "uang-muka-pemasok" in am.MODULE_BY_ID["accounting"]["nav"]
    assert am.VIEW_ACTION_REQUIREMENTS["uang-muka-pemasok"] == [("accounting", "manage")]
    # Tingkat lihat Akuntansi tidak membuka layar yang semua rutenya `accounting.manage` (pola `kas-per-rekening`).
    assert "uang-muka-pemasok" in am.nav_for_levels({"accounting": "manage"})["add"]
