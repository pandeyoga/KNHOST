"""KODE — baris warna label tidak dobel (pemilik 22 Des: label tercetak "Warna HITAM HITAM", "BW BW").

Kode format baru → nomor warna dari kode (`Warna 001 HITAM`); kode lama → kode warna hanya bila bukan nama warna
yang ditulis ulang."""
from services import rfid_label_template as tpl


def _snap(sku, color_code, color):
    return {"label_v": tpl.LABEL_V, "sku": sku, "color_code": color_code, "color": color, "template_name": "SNOWY SILKY",
            "roll_no": "RL-1", "qty": 99, "unit": "yard", "lot_text": "000000"}


def test_kode_baru_pakai_nomor_warna_dari_kode():
    assert tpl.label_content(_snap("CS-WV26000001-L-JHY-001", "HITAM", "HITAM"))["color"] == "Warna 001 HITAM"
    assert tpl.label_content(_snap("CS-WV26000001-L-JHY-002", "BW", "BW"))["color"] == "Warna 002 BW"
    assert tpl.label_content(_snap("CS-WV26000001-L-JHY-003", "10960", "10 - 960"))["color"] == "Warna 003 10 - 960"
    assert tpl.label_content(_snap("CS-WV26000002-L-BAG-001-B", "MOCCA", "MOCCA"))["color"] == "Warna 001 MOCCA"


def test_kode_lama_tanpa_dobel_bila_kode_sama_dengan_nama():
    assert tpl.label_content(_snap("TMP-SY6T-HITAM-A", "HITAM", "HITAM"))["color"] == "Warna HITAM"
    assert tpl.label_content(_snap("TMP-SY6T-X", "10960", "10 - 960"))["color"] == "Warna 10 - 960"


def test_kode_lama_kode_warna_berbeda_tetap_tercetak():
    assert tpl.label_content(_snap("KNPRT0085-X", "001", "BIRU"))["color"] == "Warna 001 BIRU"
    assert tpl.label_content(_snap("TMP-SY6T-2HITAM-A", "2HITAM", "2 HITAM"))["color"] == "Warna 2 HITAM"


def test_tata_letak_tidak_memuat_teks_dobel():
    prof = tpl.normalize_profile({"dpi": 300, "label_width_mm": 70, "label_height_mm": 22, "media_rfid": True})
    lay = tpl.layout(_snap("CS-WV26000001-L-JHY-001", "HITAM", "HITAM"), prof, rfid=False)
    teks = [e["text"] for e in lay["elements"] if e["type"] == "text"]
    assert "Warna 001 HITAM" in teks
    assert not any("HITAM HITAM" in t for t in teks)
