"""G8-B — asisten obrolan: hanya mengusulkan, mati tanpa sakelar/kunci/izin, isi obrolan berpagar, jawaban model diperiksa bentuknya."""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.anyio


class Tiruan:
    name = "tiruan"
    jawab = "{}"
    dikirim = ""

    async def short_text(self, *, model, instructions, content, max_output_tokens):
        self.dikirim = content
        return self.jawab, {"input_tokens": 10, "output_tokens": 5}

    def price_of(self, _model):
        return None


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    d = {}
    for nama, peran in (("mgr", "manager"), ("gudang", "warehouse"), ("ani", "sales")):
        d[nama] = await akun(peran)
        d[f"h_{nama}"] = await sesi(d[nama])
    return d


async def test_asisten(klien, o, db):
    from services import ai_provider
    t = (await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={"title": "Stok opname", "assignee_id": o["ani"]["id"]})).json()
    url = f"/api/kerja/obrolan/tugas/{t['id']}"
    await klien.post(url, headers=o["h_ani"], data={"teks": "Rak 3 belum dihitung"})
    assert (await klien.get(url, headers=o["h_mgr"])).json()["asisten"] is None, "sakelar mati = tombol tidak ada"
    assert (await klien.post(f"{url}/asisten", headers=o["h_mgr"])).status_code == 409

    from services.config_resolver import set_value
    await set_value("ai.enabled", True, actor="uji", reason="uji asisten")
    assert (await klien.post(f"{url}/asisten", headers=o["h_mgr"])).status_code == 409, "tanpa kunci"
    m = Tiruan()
    ai_provider.set_test_provider(m)
    try:
        assert (await klien.get(url, headers=o["h_mgr"])).json()["asisten"] == {"boleh_menugaskan": True}
        assert (await klien.post(f"{url}/asisten", headers=o["h_gudang"])).status_code == 404, "bukan tugasnya"
        m.jawab = "Berikut:\n" + json.dumps({"ringkasan": "Rak 3 belum dihitung.", "usulan": [
            {"judul": "Hitung rak 3", "orang": o["ani"]["name"], "tenggat": "2026-12-30", "catatan": "x"},
            {"judul": "Cek gudang", "orang": "Orang Lain", "tenggat": "besok"}, {"judul": ""}, "ngawur"]})
        sebelum = await db.todo_tasks.count_documents({})
        j = (await klien.post(f"{url}/asisten", headers=o["h_mgr"])).json()
        assert j["ringkasan"] == "Rak 3 belum dihitung."
        assert [(u["title"], u["assignee_id"], u["due_date"]) for u in j["usulan"]] == [
            ("Hitung rak 3", o["ani"]["id"], "2026-12-30"), ("Cek gudang", "", "")]
        assert await db.todo_tasks.count_documents({}) == sebelum, "asisten tidak membuat tugas"
        assert "Rak 3 belum dihitung" in m.dikirim
        m.jawab = "maaf"
        assert (await klien.post(f"{url}/asisten", headers=o["h_mgr"])).status_code == 409
        assert await db.ai_usage_log.count_documents({"feature": "kerja_asisten"}) == 2
    finally:
        ai_provider.set_test_provider(None)
        await set_value("ai.enabled", False, actor="uji", reason="pulihkan sesudah uji asisten")
