"""PRN-CEPAT (24 Des 2026) — tampilan job untuk connector printer membawa `source` & `reason_code`.

Connector ≥ 0.2.2-cepat men-`start` label baru per kelompok (K label), tetapi job GANTI TAG / cetak ulang tetap satu per label
supaya label pengganti yang batal dikirim tidak melebar. Ia mengenali job itu dari `source` ("retag"/"reprint") atau
`reason_code` di jawaban klaim — dulu ERP tidak mengirim keduanya.

Sengaja tanpa database: jalur buat/klaim job memasang indeks sekali per proses, sehingga uji lain (mis. PRN M10 yang memeriksa
indeks) menjadi bergantung urutan bila uji ini memakai jalur itu lebih dulu.
"""
from __future__ import annotations


def _view(**job):
    from services import rfid_label_template as tpl
    from services import rfid_printer_protocol as prn
    return prn._job_view({"id": "rpj_uji", "kind": "rfid_tag", "items": [], **job}, tpl.normalize_profile(None),
                         redelivered=False)


def test_job_barang_masuk_membawa_source_tanpa_reason_code():
    v = _view(source="manual_receipt:bmm_uji")
    assert v["source"] == "manual_receipt:bmm_uji" and v["reason_code"] == ""


def test_job_ganti_tag_membawa_tanda_retag():
    v = _view(source="retag", reason_code="data_changed")
    assert v["source"] == "retag" and v["reason_code"] == "data_changed"
    assert _view(source="reprint")["source"] == "reprint"


def test_job_lama_tanpa_source():
    v = _view()
    assert v["source"] == "" and v["reason_code"] == ""
