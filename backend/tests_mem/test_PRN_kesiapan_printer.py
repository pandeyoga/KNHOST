"""PRN-ERP (18 Des 2026) — kesiapan printer label RFID CP30EN sebelum dicolok pertama kali (sisi ERP).

Temuan: `.superpowers/sdd/2026-12-18-kesiapan-printer-reader/audit-printer.md`; kontrak bersama connector ↔ ERP:
`kontrak-perbaikan-printer.md` (K-A … K-E). Database tiruan: `array_filters` lewat `pembantu_prn.larik_tapis()`;
klaim atomik / balapan sungguhan diuji di `backend/tests/test_prep_f_printer.py` (MongoDB asli).

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_PRN_kesiapan_printer.py
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from pembantu_prn import gudang, item, job_rfid, larik_tapis, printer, roll, uid

KSC = "ent_ksc"
LEWAT = "2000-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def _larik():
    with larik_tapis():
        yield


def _jam(detik_lalu: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=detik_lalu)).isoformat()


async def _dev(db, dev):
    return await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})


async def _klaim(db, dev, inst=None, contract=True):
    from services import rfid_printer_protocol as prn
    return await prn.claim_jobs(await _dev(db, dev), 5, inst, contract=contract)


async def _tag(db, tid):
    return await db.rfid_tags.find_one({"id": tid}, {"_id": 0}) or {}


# ═══ Label 70 × 22 — susunan "6 baris terpisah" (pemilik 18 Des) ══════════════════════════════════════════════════
# Data nyata dari salinan produksi (kn_salin_prod_b): template_name / warna / kode warna / kode lama / grade terisi.
def _snap(**kw):
    """Contoh data nyata; asal dikosongkan supaya harapan judul 6 baris tetap (asal diuji terpisah, PRN-LABEL3).
    KODE Task 7 (P-12) — grade A tidak pernah ditulis; contoh memakai grade B pada kode lama (kode tanpa grade) supaya
    tata letak "Grade …" rata kanan tetap teruji."""
    from services import rfid_label_template as tpl
    return {**tpl.sample_snapshot(), "origin_text": "", "grade": "B", **kw}


VARIAN = [("001", "BIRU", "WP7243"), ("005", "KHAKI", "WP7246"), ("002", "CREAM", "WP7244"), ("004", "PINK", "WP7245")]
KASUS = {   # nama kasus → (snapshot, judul yang diharapkan @203 dpi, baris warna yang diharapkan)
    "charity": (_snap(), "CHARITY EMBRO PRINT 18398 / ST 04", "Warna 001 BIRU"),
    "jacquard_warna_berspasi": (_snap(template_name="JACQUARD ALEEZA DGT D# 13523 / RGL KSMR 02 B", color="   ",
                                      color_code=""), "JACQUARD ALEEZA..13523 / RGL KSMR 02 B", "Warna -"),
    "ceruty_warna_bergaris": (_snap(template_name="CERUTY DIGITAL PRINT 1278 / 1248 / ER 778",
                                    color="1 / A / BIRU DENIM", color_code=""),
                              "CERUTY DIGITAL PRINT 1278..1248 / ER 778", "Warna 1 / A / BIRU DENIM"),
    "kode_warna_tanpa_warna": (_snap(color="", color_code="003"), "CHARITY EMBRO PRINT 18398 / ST 04", "Warna 003 -"),
}


def _baris(lay):
    return [e for e in lay["elements"] if e["type"] == "text"]


def _periksa_tata_letak(lay, s):
    """Tidak tumpang-tindih (kotak perkiraan semua teks, termasuk rata kanan & angka besar), dalam media, huruf ≥ batas
    terbaca (EPC boleh 18/14), teks muat lebarnya, kolom teks di kanan QR."""
    from services import rfid_label_template as tpl
    teks = _baris(lay)
    W, H, m = lay["width_dots"], lay["height_dots"], round(8 * s)
    boxes = [(e, tpl.text_box(e)) for e in teks]
    for i, (ea, a) in enumerate(boxes):
        for eb, b in boxes[i + 1:]:
            assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]), (ea, eb)
    for e, (x1, y1, x2, y2) in boxes:
        lim = (18, 14) if e["role"] == "epc" else (20, 16)
        assert e["h"] >= round(lim[0] * s) and e["w"] >= round(lim[1] * s), e
        assert len(e["text"]) * e["w"] * 0.62 <= e["width"] + 1, e
        assert x2 <= W - m + 1 and y2 <= H - m // 2, e
    qr = lay["elements"][0]
    assert all(b[0] >= qr["x"] + qr["size"] for _, b in boxes)          # kolom teks di kanan QR


@pytest.mark.parametrize("dpi", [203, 300])
def test_PRN_label_6_baris_tanpa_tumpang_tindih(dpi):
    """203 dpi: slot 8 + 26 + 20 + 20 + 22 + 20 + 20 + 5 × 5 = 161 ≤ 176 dot; 300 dpi ×300/203 → 238 ≤ 260. Kolom teks
    405 dot (596 @300) → w16: 405 // 9,92 = 40 huruf; baris warna = 405 − "Grade B" 70 − jeda 20 = 315 → 31 huruf.
    KODE Task 7 — grade A (atau grade yang dibawa kode) tidak ditulis: baris warna memakai lebar penuh."""
    from services import rfid_label_template as tpl
    from services.zpl_text import zpl_field
    s = dpi / 203
    prof = tpl.normalize_profile({"dpi": dpi})
    for nama, (snap, judul, warna) in KASUS.items():
        lay = tpl.layout(snap, prof)
        _periksa_tata_letak(lay, s)
        b = {e["role"]: e for e in _baris(lay)}
        assert list(b) == ["title", "grade", "color", "codes", "roll_no", "qty_big", "lot", "epc"], nama
        assert (b["title"]["text"], b["color"]["text"], b["grade"]["text"]) == (judul, warna, "Grade B"), nama
        assert b["codes"]["text"] == "KSC \u00b7 WP7243 \u00b7 KNPRT0085-X-BIRX-XA-XX-XX"
        assert (b["roll_no"]["text"], b["lot"]["text"], b["qty_big"]["text"], b["epc"]["text"]) == (
            "Roll RL-2611-000123", "LOT 7", "52,5 yd", "EPC ..12345678")
        assert b["grade"]["y"] == b["color"]["y"] and b["grade"]["align"] == "right"
        assert b["qty_big"]["y"] == b["lot"]["y"] and b["qty_big"]["align"] == "right"
        for k in ("grade", "qty_big"):                                   # rata ke tepi kanan area cetak
            assert b[k]["x"] + b[k]["block_w"] == lay["width_dots"] - round(8 * s)
        assert b["qty_big"]["h"] == (56 if dpi == 203 else 83)            # ±7 mm: 176−4−116 / 260−6−171
        z = tpl.render_zpl(snap, prof)
        for e in _baris(lay):                                            # ZPL = tata letak = pratinjau, lewat ^FH_
            fb = f"^FB{e['block_w']},1,0,R,0" if e.get("align") == "right" else ""
            assert f"^FO{e['x']},{e['y']}^A0N,{e['h']},{e['w']}{fb}^FH_^FD{zpl_field(e['text'], e['max_chars'])}^FS" in z
        assert "_C2_B7" in z and "\u00b7" not in z                     # "·" dikirim ter-escape (^CI28 UTF-8)
    # varian warna produk yang sama: baris 1 sama, baris 2/3 membedakan
    labels = [tpl.layout(_snap(color_code=k, color=c, legacy_sku=l, sku=f"KNPRT0085-X-{c[:3]}X-XA-XX-XX"), prof)
              for k, c, l in VARIAN]
    assert len({next(e["text"] for e in _baris(x) if e["role"] == "title") for x in labels}) == 1
    assert len({next(e["text"] for e in _baris(x) if e["role"] == "color") for x in labels}) == 4
    for kw in ({"grade": "A"}, {"grade": "B", "sku": "KF-PR26000085-L-ABC-001-B"}, {"grade": "B", "grade_kode": "B"}):
        b = {e["role"]: e for e in _baris(tpl.layout(_snap(**kw), prof))}   # grade A / terbaca dari kode
        assert "grade" not in b and b["color"]["width"] == lay["width_dots"] - b["color"]["x"] - round(8 * s), kw
    jac = tpl.layout(KASUS["jacquard_warna_berspasi"][0], prof)
    assert "title" in jac["truncated"] and any("dipotong" in w for w in jac["warnings"])
    assert not tpl.layout(KASUS["charity"][0], prof)["warnings"]


def test_PRN_label_kode_pt_dan_kode_lama():
    """Kode lama hanya unik per PT → hanya dicetak bersama kode PT; tanpa kode lama "PT · SKU"; terlalu panjang → SKU
    dipotong di UJUNG (awal SKU tetap). Data nyata terpanjang: KANDA · KI0193 · KNKNT0005-I-10XX-XA-XX-XX (41 > 40)."""
    from services import rfid_label_template as tpl
    prof = tpl.normalize_profile(None)

    def kode(**kw):
        return next(e for e in _baris(tpl.layout(_snap(**kw), prof)) if e["role"] == "codes")
    assert kode(legacy_sku="")["text"] == "KSC \u00b7 KNPRT0085-X-BIRX-XA-XX-XX"
    assert kode(pt_code="")["text"] == "KNPRT0085-X-BIRX-XA-XX-XX"                 # tanpa PT: kode lama TIDAK dicetak
    k = kode(pt_code="KANDA", legacy_sku="KI0193", sku="KNKNT0005-I-10XX-XA-XX-XX")
    assert k["cut"] and len(k["text"]) <= 40 and k["text"].endswith("..")
    assert k["text"].startswith("KANDA \u00b7 KI0193 \u00b7 KNKNT0005-I-10XX")
    w = next(e for e in _baris(tpl.layout(_snap(color="BLUE BLACK GARMENT", color_code="11 - 832/428"), prof))
             if e["role"] == "color")
    assert w["cut"] and w["text"].startswith("Warna 11") and w["text"].endswith("GARMENT") and len(w["text"]) <= 31


def test_PRN_label_snapshot_lama_tetap_rapi():
    """Item job sebelum susunan 6 baris (`label` tanpa `label_v`): judul = nama produk (potong tengah menjaga varian),
    baris 2 hanya grade, baris 3 hanya SKU; baris yang datanya tidak ada dilewati — tidak ada celah kosong."""
    from services import rfid_label_template as tpl
    from services import rfid_print_service as rps
    for dpi in (203, 300):
        s = dpi / 203
        prof = tpl.normalize_profile({"dpi": dpi})
        lama = {"product_name": "CHARITY EMBRO PRINT 18398 / ST 04 KHAKI A", "sku": "KNPRT0085-X-KHKX-XA-XX-XX",
                "roll_no": "RL-2611-000123", "lot": "LOT-1", "qty": 12, "unit": "yard", "grade": "B",
                "epc": "E2" + "0" * 14 + "12345678"}
        lay = tpl.layout(lama, prof)
        _periksa_tata_letak(lay, s)
        b = {e["role"]: e for e in _baris(lay)}
        assert list(b) == ["title", "grade", "codes", "roll_no", "qty_big", "lot", "epc"]   # tanpa "Warna -" palsu
        assert [e["role"] for e in _baris(tpl.layout({**lama, "grade": "A"}, prof))] == [
            "title", "codes", "roll_no", "qty_big", "lot", "epc"]   # KODE Task 7 — grade A tidak ditulis: baris dilewati
        assert (b["lot"]["text"], b["qty_big"]["text"]) == ("LOT-1", "12 yd")
        assert b["title"]["text"].endswith("ST 04 KHAKI A") and "18398" in b["title"]["text"]
        assert b["codes"]["text"] == "KNPRT0085-X-KHKX-XA-XX-XX"
        kosong = tpl.layout({"product_name": "Kain lama", "roll_no": "RL-9", "qty": 1, "unit": "m"}, prof)
        _periksa_tata_letak(kosong, s)
        ys = [e["y"] for e in _baris(kosong)]
        assert [e["role"] for e in _baris(kosong)] == ["title", "roll_no", "qty_big", "lot", "epc"]
        assert next(e["text"] for e in _baris(kosong) if e["role"] == "lot") == "LOT-000000"
        erp = tpl.layout({"product_name": "Kain", "roll_no": "RL-7", "lot": "KANDA/LOT-2612-0007", "qty": 2, "unit": "m"},
                         prof)                                           # snapshot lama berisi nomor lot ERP: tidak dicetak
        assert next(e["text"] for e in _baris(erp) if e["role"] == "lot") == "LOT-000000"
        assert ys[1] == ys[0] + round(26 * s) + round(5 * s)                        # dirapatkan, bukan celah
        legacy_item = {"product_name": "Kain lama", "sku": "SKU-L", "roll_no": "RL-8", "qty": 3, "unit": "m",
                       "epc": "E2" + "0" * 22}                                # item tanpa `label` sama sekali
        assert "^FDSKU-L^FS" in rps.render_item("rfid_tag", legacy_item, prof)


def test_PRN_label_potong_tengah_tanpa_varian_dan_angka_koma():
    from services import rfid_label_template as tpl
    t, cut = tpl.cut_middle("Kain Batik Tulis Mega Mendung Premium Super Panjang Sekali Warna Biru Laut", 40)
    assert cut and len(t) <= 40 and t.startswith("Kain Batik Tulis") and t.endswith("Warna Biru Laut") and ".." in t
    assert tpl.cut_middle("pendek", 40) == ("pendek", False)
    assert tpl.cut_end("KNPRT0085-X-BIRX-XA-XX-XX", 12) == ("KNPRT0085-..", True)
    assert [tpl.format_qty_id(q) for q in (52.5, 50, 1234.5, 0.25, 0)] == ["52,5", "50", "1.234,5", "0,25", "0"]
    snap = {**tpl.sample_snapshot(), "qty": 52.5, "unit": "yard"}
    z = tpl.render_zpl(snap, tpl.normalize_profile(None))
    assert ",1,0,R,0^FH_^FD52,5 yd^FS" in z and "52.5" not in z and "yard" not in z
    # lot panjang: dipotong di kolom kirinya, angka besar tetap utuh dan tidak tertimpa
    lay = tpl.layout({**snap, "lot_text": "LOT-SUPPLIER-SANGAT-PANJANG-2026-12-0001"}, tpl.normalize_profile(None))
    lq = next(e for e in lay["elements"] if e.get("role") == "lot")
    big = next(e for e in lay["elements"] if e.get("role") == "qty_big")
    assert lq["cut"] and big["text"] == "52,5 yd" and tpl.text_box(lq)[2] < tpl.text_box(big)[0]


def test_PRN_label_qr_58x40_menyusut_warna_dan_kode_lama():
    """58 × 40: kolom teks x 200..448 = 248 dot. Dulu nomor roll @34 (≈21 dot/huruf → 11 huruf) & nama (18 huruf @22)
    meluber melewati tepi label → ujung hilang. Susunan 6 baris: + "Warna …" (y 160) + "PT · kode lama" (y 192),
    ukuran label tetap 464 × 320."""
    from services import rfid_print_service as rps
    r = {"roll_no": "RL-2612-000123", "length_remaining": 52.5, "unit": "yard", "grade": "A", "lot": "LOT-2612-0042"}
    snap = _snap(color_code="005", color="KHAKI", legacy_sku="WP7246")
    lines = {ln["role"]: ln for ln in rps.qr_label_lines(r, "CHARITY EMBRO PRINT 18398 / ST 04 KHAKI A", snap)}
    assert list(lines) == ["roll_no", "name", "qty", "lot", "color", "codes"]
    prev = None
    for ln in lines.values():
        assert len(ln["text"]) * ln["w"] * 0.62 <= 248 + 1, ln
        assert ln["y"] + ln["h"] <= 320 and (prev is None or ln["y"] >= prev["y"] + prev["h"]), ln
        prev = ln
    assert lines["roll_no"]["text"] == "RL-2612-000123" and lines["roll_no"]["h"] < 34      # utuh, huruf diperkecil
    assert lines["name"]["text"].endswith("18398 / ST 04") and ".." in lines["name"]["text"]
    assert (lines["qty"]["text"], lines["color"]["text"], lines["codes"]["text"]) == (
        "52,5 yard Grade B", "Warna 005 KHAKI", "KSC \u00b7 WP7246")
    qty_a = {ln["role"]: ln for ln in rps.qr_label_lines(r, "", {**snap, "grade": "A"})}["qty"]["text"]
    assert qty_a == "52,5 yard", qty_a                                  # KODE Task 7 — grade A tidak pernah ditulis
    z = rps.generate_qr_zpl(r, "", snap)
    assert "^PW464" in z and "^LL320" in z and "^FDQA,RL-2612-000123^FS" in z and "^RFW" not in z
    assert "Warna 005 KHAKI" in z and "KSC _C2_B7 WP7246" in z
    lama = {ln["role"] for ln in rps.qr_label_lines(r, "CHARITY EMBRO PRINT 18398 / ST 04 KHAKI A")}
    assert lama == {"roll_no", "name", "qty", "lot"}                    # snapshot lama: tanpa baris baru


async def test_PRN_label_data_dibekukan_saat_job_dibuat(db):
    """Job baru mengambil produk lewat `roll.product_id` (template_name, warna, kode warna, kode lama, grade) + kode PT
    pemilik roll, lalu menyimpannya di `items[].label`; mengubah produk SESUDAHNYA tidak mengubah label."""
    from services import rfid_print_service as rps
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "name": "JACQUARD ALEEZA DGT D# 13523 / RGL KSMR 02 B MERAH A",
                                  "template_name": "JACQUARD ALEEZA DGT D# 13523 / RGL KSMR 02 B",
                                  "source_name": "SUMBER", "color": "MERAH", "color_code": "007",
                                  "legacy_sku": "WJ1352", "grade": "A", "sku": "KNJCQ0013-X-MRHX-XA-XX-XX"})
    wh = await gudang(db)
    r = await roll(db, wh, KSC, product_id=pid, grade="")
    job = await job_rfid(db, wh, KSC, rolls=[r])
    lab = (await item(db, job["id"]))["label"]
    assert lab["label_v"] == 3 and lab["pt_code"] == "KSC" and lab["grade"] == "A"          # grade roll kosong → produk
    assert (lab["lot_text"], lab["qty_big"], lab["origin_text"]) == ("LOT-000000", "25,5 yd", "")   # lot ERP tidak
    assert (lab["template_name"], lab["color"], lab["color_code"], lab["legacy_sku"]) == (
        "JACQUARD ALEEZA DGT D# 13523 / RGL KSMR 02 B", "MERAH", "007", "WJ1352")
    z = (await item(db, job["id"]))["zpl"]
    assert "Warna 007 MERAH" in z and "KSC _C2_B7 WJ1352 _C2_B7 KNJCQ0013" in z and "Grade" not in z   # grade A
    assert lab["grade_kode"] == ""                                   # KODE Task 7 — kode lama tanpa sumbu grade
    await db.products.update_one({"id": pid}, {"$set": {"color": "BIRU", "template_name": "LAIN"}})
    from services import rfid_label_template as tpl
    again = rps.render_item("rfid_tag", await item(db, job["id"]), tpl.normalize_profile({"dpi": 300}))
    assert "Warna 007 MERAH" in again and "LAIN" not in again                # render ulang (300 dpi) dari snapshot
    qr = await rps.create_qr_label_job([r["id"]], [KSC], "Uji PRN")      # job BARU = data produk saat itu
    assert "Warna 007 BIRU" in qr["items"][0]["zpl"] and "KSC _C2_B7 WJ1352" in qr["items"][0]["zpl"]
    assert "^FDLAIN^FS" in qr["items"][0]["zpl"]
    tanpa = await roll(db, wh, KSC, product_id="prod_tidak_ada")           # produk hilang → bentuk lama, tetap tercetak
    lab2 = (await item(db, (await job_rfid(db, wh, KSC, rolls=[tanpa]))["id"]))["label"]
    assert "label_v" not in lab2


# ═══ K5 orientasi · P9 "anggap chip tertulis" ═══════════════════════════════════════════════════════════════════════
def test_PRN_K5_orientasi_M5_tanpa_anggap_tertulis_I1_tanpa_rv_saja():
    from services import rfid_label_template as tpl
    from services import rfid_printer_protocol as prn
    snap = tpl.sample_snapshot()
    assert "^PO" not in tpl.render_zpl(snap, tpl.normalize_profile(None))            # bawaan: setelan printer
    assert "^POI" in tpl.render_zpl(snap, tpl.normalize_profile({"orientation": "i"}))
    with pytest.raises(ValueError):
        tpl.normalize_profile({"orientation": "R"})
    for mode in ("N", "P", "E"):   # M5 — "anggap chip tertulis" ditolak untuk label RFID, mode galat apa pun
        with pytest.raises(ValueError, match="tidak tersedia untuk label RFID"):
            tpl.normalize_profile({"confirm_without_readback": True, "rfid_error_mode": mode})
    with pytest.raises(ValueError, match="RVE saja"):                     # I1 — ^RVE tanpa EPC bukan bukti chip
        tpl.normalize_profile({"encode_report": "rv"})
    for ok in ("hv", "hv+rv", "none"):
        assert tpl.normalize_profile({"encode_report": ok})["encode_report"] == ok
    assert tpl.expected_responses(tpl.normalize_profile({"encode_report": "none"}), True)["confirm_without_readback"] is False
    # profil lama tersimpan dengan opsi yang kini ditolak: dimatikan / ^HV ditambahkan, sisa profil (300 dpi) TETAP
    p = prn.device_profile({"printer_profile": {"dpi": 300, "confirm_without_readback": True, "rfid_error_mode": "E",
                                                "encode_report": "rv"}})
    assert (p["dpi"], p["confirm_without_readback"], p["encode_report"]) == (300, False, "hv+rv")
    # M13 — geser kiri ^LS (negatif = kanan), darkness/kecepatan
    z = tpl.render_zpl(snap, tpl.normalize_profile({"label_shift_dots": -12, "darkness": 5, "print_speed": 3}))
    assert "^LS-12" in z and "^MD5" in z and "^PR3" in z
    assert tpl.layout(snap, tpl.normalize_profile({"label_shift_dots": 20}))["label_shift_dots"] == 20
    with pytest.raises(ValueError):
        tpl.normalize_profile({"label_shift_dots": 300})


async def test_PRN_P9_profil_ditolak_lewat_layar(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer(db, wh)
    url = f"/api/rfid/printers/{dev['id']}/profile"
    for prof in ({"confirm_without_readback": True}, {"confirm_without_readback": True, "rfid_error_mode": "E"},
                 {"encode_report": "rv"}):
        r = await klien.put(url, headers=kepala_admin, json={"profile": prof})
        assert r.status_code == 400 and "label RFID" in r.text, (prof, r.text)
    r = await klien.put(url, headers=kepala_admin, json={"profile": {"orientation": "I", "encode_report": "hv+rv",
                                                                     "darkness": 4, "label_shift_dots": -8}})
    assert r.status_code == 200 and r.json()["profile"]["orientation"] == "I" and r.json()["profile"]["darkness"] == 4


# ═══ P6 — ZPL yang keluar ke layar/unduhan tanpa blok chip ═══════════════════════════════════════════════════════════
async def test_PRN_P6_unduh_dan_contoh_tanpa_blok_chip(db, klien, kepala_admin):
    wh = await gudang(db)
    job = await job_rfid(db, wh, KSC, 2)
    it = await item(db, job["id"])
    assert f"^RFW,H^FD{it['epc']}^FS" in it["zpl"]                       # yang dikirim connector tetap menulis chip
    r = await klien.get(f"/api/rfid/print-jobs/{job['id']}/zpl", headers=kepala_admin)
    assert r.status_code == 200, r.text
    z = r.text
    for cmd in ("^RS", "^RFW", "^RFR", "^HV", "^RVE"):
        assert cmd not in z, cmd
    assert z.count("^XA") == 2 and z.count("^FXTANPA CHIP") == 2 and it["roll_no"] in z
    assert r.headers["x-kn-zpl-chip"] == "removed" and "tanpa-chip" in r.headers["content-disposition"]
    pv = await klien.post("/api/rfid/printers/label-preview", headers=kepala_admin, json={})
    assert pv.status_code == 200 and pv.json()["layout"]["rfid"] is True
    assert "^RFW" not in pv.json()["zpl"] and "E20000000000000012345678" not in pv.json()["zpl"]
    assert "tanpa blok chip" in pv.json()["zpl_note"]
    pj = await klien.post("/api/rfid/printers/label-preview", headers=kepala_admin,
                          json={"job_id": job["id"], "item_id": it["item_id"]})
    assert pj.status_code == 200 and "^RFW" not in pj.json()["zpl"] and it["roll_no"] in pj.json()["zpl"]


# ═══ B1 — kemampuan bawaan ["rfid"], migrasi, pilihan di profil ═════════════════════════════════════════════════════
async def test_PRN_B1_printer_baru_hanya_rfid_dan_tidak_klaim_qr(db, klien, kepala_admin):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    r = await klien.post("/api/rfid/devices", headers=kepala_admin,
                         json={"name": "CP30EN baru", "type": "printer", "warehouse_id": wh})
    assert r.status_code == 200 and r.json()["capabilities"] == ["rfid"], r.text
    assert prn._caps({}) == ["rfid"]
    qr = await rps.create_qr_label_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji PRN")
    tag = await job_rfid(db, wh, KSC, 1)
    dev = await printer(db, wh)                                          # perangkat lama tanpa field capabilities
    out = await _klaim(db, dev, "inst-a")
    assert [j["id"] for j in out["jobs"]] == [tag["id"]]                 # QR 58 × 40 (lebih tua) TIDAK diklaim
    assert (await db.rfid_print_jobs.find_one({"id": qr["id"]})).get("lease") is None


async def test_PRN_B1_migrasi_kemampuan_sekali_dan_nilai_eksplisit_tetap(db):
    from services import rfid_printer_protocol as prn
    await db.migrations.delete_many({"id": prn.CAPS_MIGRATION})
    wh = await gudang(db)
    lama = await printer(db, wh)
    dua = await printer(db, wh, capabilities=["rfid", "qr"])
    gate = {"id": uid("rdev"), "type": "gate", "warehouse_id": wh}
    await db.rfid_devices.insert_one(dict(gate))
    res = await prn.migrate_printer_capabilities()
    assert lama["id"] in res["devices"] and dua["id"] not in res["devices"]
    assert (await _dev(db, lama))["capabilities"] == ["rfid"]
    assert (await _dev(db, dua))["capabilities"] == ["rfid", "qr"]
    assert "capabilities" not in (await db.rfid_devices.find_one({"id": gate["id"]}, {"_id": 0}))
    assert (await prn.migrate_printer_capabilities()) == {"skipped": True}
    assert await db.migrations.count_documents({"id": prn.CAPS_MIGRATION}) == 1


async def test_PRN_B1_profil_menyimpan_kemampuan_dan_audit(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer(db, wh)
    url = f"/api/rfid/printers/{dev['id']}/profile"
    g = await klien.get(url, headers=kepala_admin)
    assert g.json()["capabilities"] == ["rfid"]
    assert (await klien.put(url, headers=kepala_admin, json={"profile": {}, "capabilities": []})).status_code == 400
    r = await klien.put(url, headers=kepala_admin, json={"profile": {}, "capabilities": ["rfid", "qr", "x"]})
    assert r.status_code == 200 and r.json()["capabilities"] == ["rfid", "qr"]
    a = await db.audit_logs.find_one({"action": "rfid_printer_profile_updated", "entity_id": dev["id"]}, {"_id": 0})
    assert a and a["after"]["capabilities"] == ["rfid", "qr"] and a["before"]["capabilities"] == ["rfid"]


# ═══ K-A — pembatalan item/job pending ══════════════════════════════════════════════════════════════════════════════
async def test_PRN_KA_batal_label_menunggu_lewat_layar(db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 3)
    jd = (await _klaim(db, dev, "inst-a"))["jobs"][0]
    att, rev0 = jd["lease"]["attempt_id"], jd["revision"]
    items = (await db.rfid_print_jobs.find_one({"id": job["id"]}))["items"]
    s = await prn.start_items(await _dev(db, dev), job["id"], att, [items[0]["item_id"]], rev0, "inst-a")
    assert [a["item_id"] for a in s["accepted"]] == [items[0]["item_id"]]
    url = f"/api/rfid/print-jobs/{job['id']}/cancel"
    staf = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "scan", "print"]})))
    assert (await klien.post(url, headers=staf, json={"reason": "salah pilih roll"})).status_code == 403
    assert (await klien.post(url, headers=kepala_admin, json={"reason": "x"})).status_code == 422
    r = await klien.post(url, headers=kepala_admin, json={"reason": "salah pilih roll uji"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert sorted(body["cancelled"]) == sorted(i["item_id"] for i in items[1:])        # yang sudah mulai: tidak
    assert sorted(body["retired_epcs"]) == sorted(i["epc"] for i in items[1:])
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert [i["status"] for i in j["items"]] == ["started", "cancelled", "cancelled"]
    assert j["revision"] == rev0 + 1 and j["items"][1]["resolution"]["action"] == "cancel"
    assert j["items"][1]["resolution"]["note"] == "salah pilih roll uji" and j["items"][1]["resolution"]["by"]
    assert j["status"] == "printing" and j["counts"]["cancelled"] == 2
    for it in items[1:]:
        t = await _tag(db, it["tag_id"])
        assert (t["status"], t["retire_reason"]) == ("retired", "print_cancelled")
        assert (await db.inventory_rolls.find_one({"id": it["roll_id"]}))["rfid_tag_id"] is None
        ev = {e["event"] async for e in db.rfid_tag_events.find({"tag_id": it["tag_id"]})}
        assert {"encoded", "retired", "print_cancelled"} <= ev
    assert await db.audit_logs.find_one({"action": "rfid_print_items_cancelled", "entity_id": job["id"]})
    st = await prn.attempt_state(await _dev(db, dev), job["id"], att)                  # K-A: status per item + revisi
    assert [i["status"] for i in st["items"]] == ["started", "cancelled", "cancelled"] and st["revision"] == rev0 + 1
    s2 = await prn.start_items(await _dev(db, dev), job["id"], att, [items[1]["item_id"]], None, "inst-a")
    assert s2["rejected"][0]["code"] == "ITEM_NOT_PENDING" and not s2["accepted"]
    v = (await _klaim(db, dev, "inst-a"))["jobs"][0]
    assert [i["printable"] for i in v["items"]] == [False, False, False]
    again = await klien.post(url, headers=kepala_admin, json={"reason": "batal lagi saja"})
    assert again.status_code == 409


async def test_PRN_KA_semua_batal_job_cancelled_dan_tag_lama_tetap(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r_lama = await roll(db, wh, KSC)
    tid = uid("rtag")                                                    # roll sudah punya tag aktif → dipakai ulang
    await db.rfid_tags.insert_one({"id": tid, "epc": "E2" + uid("x")[-10:].upper().replace("_", "0").rjust(22, "A"),
                                   "status": "active", "roll_id": r_lama["id"], "owner_entity_id": KSC})
    await db.inventory_rolls.update_one({"id": r_lama["id"]}, {"$set": {"rfid_tag_id": tid, "tracking_mode": "rfid"}})
    job = await job_rfid(db, wh, KSC, rolls=[r_lama, await roll(db, wh, KSC)])
    items = (await db.rfid_print_jobs.find_one({"id": job["id"]}))["items"]
    assert [i["tag_born"] for i in items] == [False, True]
    res = await rps.cancel_items(job["id"], actor="Uji", note="job uji lama dibersihkan", scope_ids=[KSC])
    assert res["job_status"] == "cancelled" and len(res["cancelled"]) == 2 and res["retired_epcs"] == [items[1]["epc"]]
    assert (await _tag(db, tid))["status"] == "active"                    # chip lama mungkin sudah tertempel
    ev = await db.rfid_tag_events.find_one({"tag_id": tid, "event": "print_cancelled"}, {"_id": 0})
    assert ev and ev["tag_kept"] is True and ev["epc_retired"] is False
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["status"] == "cancelled" and "lease" not in j and j["review_open"] == 0
    dev = await printer(db, wh)
    assert job["id"] not in [x["id"] for x in (await _klaim(db, dev))["jobs"]]


# ═══ K-B — keputusan atas item bukan pending tidak menaikkan revisi ═════════════════════════════════════════════════
async def test_PRN_KB_putusan_item_tidak_pasti_tanpa_version_conflict(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 2)
    jd = (await _klaim(db, dev))["jobs"][0]
    att, rev = jd["lease"]["attempt_id"], jd["revision"]
    i0, i1 = jd["items"]
    d = await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [i0["item_id"]], rev)
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("res"), "item_id": i0["item_id"],
                                                  "print_status": "unknown", "encode_status": "unknown",
                                                  "evidence": {"source": "uji"}}])
    await rps.resolve_item(job["id"], i0["item_id"], [KSC], "Admin Uji", "confirm_failed", "label VOID dimusnahkan")
    assert (await db.rfid_print_jobs.find_one({"id": job["id"]}))["revision"] == rev
    s = await prn.start_items(d, job["id"], att, [i1["item_id"]], rev)   # dulu: 409 VERSION_CONFLICT → klaim panas
    assert [a["item_id"] for a in s["accepted"]] == [i1["item_id"]]


# ═══ K10 — render ulang per item ════════════════════════════════════════════════════════════════════════════════════
async def test_PRN_K10_render_per_item_tidak_menimpa_item_lain(db):
    wh = await gudang(db)
    dev = await printer(db, wh, printer_profile={"dpi": 300})
    job = await job_rfid(db, wh, KSC, 2)
    keputusan = {"action": "confirm_failed", "by": "Operator lain", "note": "diputus bersamaan"}
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"items.1.status": "failed",
                                                                     "items.1.resolution": keputusan}})
    jd = (await _klaim(db, dev))["jobs"][0]
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert "^PW827" in j["items"][0]["zpl"] and "^PW559" in j["items"][1]["zpl"]    # hanya item pending dirender
    assert j["items"][1]["resolution"] == keputusan and j["items"][1]["status"] == "failed"
    assert j["revision"] == 2 and jd["revision"] == 2 and jd["items"][0]["zpl"] == j["items"][0]["zpl"]


# ═══ K-C — 404 JOB_NOT_FOUND untuk job/attempt di luar gudang printer ═══════════════════════════════════════════════
async def test_PRN_KC_job_gudang_lain_dan_attempt_asing_404(db):
    from services import rfid_printer_protocol as prn
    wh, wh2 = await gudang(db), await gudang(db)
    dev, lain = await printer(db, wh), await printer(db, wh2)
    job = await job_rfid(db, wh, KSC, 1)
    att = (await _klaim(db, dev))["jobs"][0]["lease"]["attempt_id"]
    it = await item(db, job["id"])
    dl = await _dev(db, lain)
    calls = [prn.attempt_state(dl, job["id"], att), prn.renew_lease(dl, job["id"], att),
             prn.start_items(dl, job["id"], att, [it["item_id"]]),
             prn.report_results(dl, job["id"], att, [{"result_event_id": "r1", "item_id": it["item_id"],
                                                      "print_status": "confirmed", "encode_status": "confirmed"}]),
             prn.attempt_state(await _dev(db, dev), job["id"], "patt_tidak_pernah_ada"),
             prn.start_items(await _dev(db, dev), "rpj_tidak_ada", att, [it["item_id"]])]
    for c in calls:
        with pytest.raises(HTTPException) as e:
            await c
        assert e.value.status_code == 404 and e.value.detail["code"] == "JOB_NOT_FOUND", e.value.detail
        assert e.value.detail["retryable"] is False
    with pytest.raises(HTTPException) as e:                              # kontrak lama (ACK job) tidak berubah
        await prn.legacy_ack(dl, job["id"], att)
    assert e.value.status_code == 403


# ═══ K-D — satu instance connector per printer ══════════════════════════════════════════════════════════════════════
async def test_PRN_KD_instance_kedua_tidak_diberi_job_dan_konflik_hilang(db):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    j1, j2 = await job_rfid(db, wh, KSC, 1), await job_rfid(db, wh, KSC, 1)
    a = await _klaim(db, dev, "inst-A")
    assert [j["id"] for j in a["jobs"]] == [j1["id"], j2["id"]] and not a["instance_blocked"]
    b = await _klaim(db, dev, "inst-B")
    assert b["jobs"] == [] and b["instance_blocked"] is True
    blk = next(c for c in b["conflicts"] if c["code"] == "INSTANCE_BLOCKED")
    assert blk["instance_id"] == "inst-A" and "Instance lain" in blk["message"]
    assert (await _dev(db, dev))["connector_conflict"]["instance_id"] == "inst-B"
    assert [j["redelivered"] for j in (await _klaim(db, dev, "inst-A"))["jobs"]] == [True, True]   # redelivery A tetap
    # A selesai (tanpa lease) tetapi masih hidup (< 120 dtk) → B tetap ditolak; telemetri B = konflik
    await db.rfid_print_jobs.update_many({"id": {"$in": [j1["id"], j2["id"]]}}, {"$unset": {"lease": ""}})
    j3 = await job_rfid(db, wh, KSC, 1)
    assert (await _klaim(db, dev, "inst-B"))["instance_blocked"] is True
    await prn.telemetry(await _dev(db, dev), {"instance_id": "inst-A", "connector": {"host": "PC-A"},
                                              "printer": {"state": "printing"}})
    t = await prn.telemetry(await _dev(db, dev), {"instance_id": "inst-B", "connector": {"host": "PC-B"},
                                                  "printer": {"state": "paper_out"}})
    assert t["conflict"] and t["instance_blocked"]
    d = await _dev(db, dev)                                               # M2 — kesehatan milik pemilik tidak ditimpa
    assert (d["connector_health"]["host"], d["printer_health"]["state"]) == ("PC-A", "printing")
    # A berhenti (terakhir terlihat > 120 dtk) → B mengambil alih
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"connector_owner.seen_at": _jam(300)}})
    b2 = await _klaim(db, dev, "inst-B")
    assert not b2["instance_blocked"] and j3["id"] in [j["id"] for j in b2["jobs"]]
    assert (await _dev(db, dev))["connector_owner"]["instance_id"] == "inst-B"
    # tanda konflik hilang sendiri sesudah 10 menit tanpa konflik baru (hanya satu instance terlihat)
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"connector_conflict.at": _jam(601)}})
    t2 = await prn.telemetry(await _dev(db, dev), {"instance_id": "inst-B", "connector": {}, "printer": {"state": "ready"}})
    assert not t2["conflict"] and "connector_conflict" not in (await _dev(db, dev))


# ═══ P7 — bukti chip hanya dari perangkat ═══════════════════════════════════════════════════════════════════════════
async def test_PRN_P7_epc_ketik_atau_simulasi_bukan_bukti(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 1)
    jd = (await _klaim(db, dev))["jobs"][0]
    it, att, d = jd["items"][0], jd["lease"]["attempt_id"], await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [it["item_id"]])
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": it["item_id"],
                                                  "print_status": "confirmed", "encode_status": "unknown"}])
    sid = uid("rvs")
    await db.rfid_verify_sessions.insert_one({"id": sid, "kind": "print_verify", "status": "open",
                                              "scanned_epcs": [it["epc"]], "manual_epcs": [it["epc"]],
                                              "scan_sources": ["manual"], "updated_at": _jam(0)})
    await db.rfid_reads.insert_one({"id": uid("rr"), "epc": it["epc"], "timestamp": _jam(0), "simulated": True})

    async def sukses():
        return await rps.resolve_item(job["id"], it["item_id"], [KSC], "Admin Uji", "confirm_success",
                                      "C5 membaca EPC", "c72_scan")
    with pytest.raises(HTTPException) as e:
        await sukses()
    assert e.value.status_code == 400 and "tidak dihitung sebagai bukti chip" in e.value.detail
    fu = {r["item_id"]: r for r in await rps.follow_up_items([KSC], wh)}
    assert fu[it["item_id"]]["device_read"] is None
    await db.rfid_verify_sessions.update_one({"id": sid}, {"$addToSet": {"proof_epcs": it["epc"],
                                                                         "scan_sources": "device"}})
    fu = {r["item_id"]: r for r in await rps.follow_up_items([KSC], wh)}
    assert fu[it["item_id"]]["device_read"]["ref"] == sid
    out = await sukses()
    assert out["status"] == "confirmed" and (await _tag(db, it["tag_id"]))["status"] == "active"


# ═══ B3 / K9 / K-E — C5 "Verifikasi cetak" memuat job bermasalah; label tindak lanjut = "periksa" ═══════════════════
async def test_PRN_KE_daftar_c5_dan_sesi_periksa(db):
    from services import handheld_tasks as ht
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    from services.handheld_core import HandheldCtx
    wh = await gudang(db)
    dev = await printer(db, wh)
    d = await _dev(db, dev)

    async def cetak(n, hasil):   # hasil per label: (print, encode) atau None = biarkan started
        job = await job_rfid(db, wh, KSC, n)
        jd = next(j for j in (await _klaim(db, dev))["jobs"] if j["id"] == job["id"])
        att = jd["lease"]["attempt_id"]
        await prn.start_items(d, job["id"], att, [i["item_id"] for i in jd["items"]])
        rows = [{"result_event_id": uid("r"), "item_id": i["item_id"], "print_status": h[0], "encode_status": h[1]}
                for i, h in zip(jd["items"], hasil) if h]
        if rows:
            await prn.report_results(d, job["id"], att, rows)
        return job, jd["items"]
    ok, gagal, ragu = ("confirmed", "confirmed"), ("confirmed", "failed"), ("unknown", "unknown")
    partial, pt_items = await cetak(2, [ok, gagal])
    review, rv_items = await cetak(2, [ragu, ragu])
    campur, _ = await cetak(2, [ok, ragu])
    macet, mc_items = await cetak(1, [None])
    await db.rfid_print_jobs.update_one({"id": macet["id"]}, {"$set": {"lease.expires_at": LEWAT}})
    jalan, _ = await cetak(1, [None])                                   # lease masih hidup → bukan tugas
    # job cetak ulang TEKS lama (sebelum KODE Task 8 — kini cetak ulang roll ber-tag hidup = ganti tag) tetap ada di data:
    # tidak pernah tugas C5
    teks = {"id": uid("rpj"), "kind": "text_reprint", "status": "printed", "warehouse_id": wh, "owner_entity_id": KSC,
            "job_number": "PJ-TEKS-LAMA", "created_at": _jam(1),
            "items": [{**{k: pt_items[0][k] for k in ("roll_id", "roll_no", "epc")}, "item_id": uid("rpi"),
                       "tag_id": None, "display_tag_id": pt_items[0]["tag_id"], "status": "confirmed"}]}
    await db.rfid_print_jobs.insert_one(dict(teks))
    status = {j["id"]: (await db.rfid_print_jobs.find_one({"id": j["id"]}))["status"]
              for j in (partial, review, campur, macet, jalan)}
    assert status == {partial["id"]: "partial", review["id"]: "needs_review", campur["id"]: "needs_review",
                      macet["id"]: "printing", jalan["id"]: "printing"}
    ctx = HandheldCtx(device={"id": dev["id"]}, user={"id": "u_prn", "name": "Operator Uji"}, entity_ids=[KSC],
                      warehouses=[{"id": wh, "name": "Gudang PRN"}], user_warehouse_ids=None)
    tugas = {t["doc_id"]: t for t in await ht._list_print(ctx, "print_verify", 50)}
    assert set(tugas) == {partial["id"], review["id"], campur["id"], macet["id"]}   # K9: cetak ulang teks tidak; lease hidup tidak
    assert tugas[review["id"]]["check_count"] == 2 and "perlu diperiksa" in tugas[review["id"]]["subtitle"]
    assert tugas[review["id"]]["status_label"] == "Perlu diperiksa"
    # sesi periksa saja (semua label tidak pasti): baris "periksa", selesai = bacaan PERANGKAT saja
    snap = await ht.expected(ctx, "print_verify", review["id"], start=True)
    assert len(snap["rows"]) == 2 and all(r["check"] and r["product_name"].startswith("Periksa") for r in snap["rows"])
    sid = snap["session_id"]
    await rps.scan_session(sid, [rv_items[1]["epc"]], [KSC], ["print_verify"], "manual", "Admin")     # ketik ≠ bukti
    await rps.scan_session(sid, [rv_items[0]["epc"]], [KSC], ["print_verify"], "device", "Operator", dev["id"])
    rows = {r["epc"]: r["state"] for r in (await ht.expected(ctx, "print_verify", review["id"]))["rows"]}
    assert rows == {rv_items[0]["epc"]: "done", rv_items[1]["epc"]: "pending"}
    prog = await rps._verify_progress(sid)
    assert (prog["expected_count"], prog["check_count"], prog["check_read"], prog["missing"], prog["extra"]) == (
        0, 2, [rv_items[0]["epc"]], [], [])
    done = await rps.complete_verify(sid, [KSC])
    assert done["result"] == "checked"
    j = await db.rfid_print_jobs.find_one({"id": review["id"]}, {"_id": 0})
    assert j["status"] == "needs_review" and not j.get("last_verify") and not j.get("verify_covered_items")
    assert j["items"][0]["check_read"]["session_id"] == sid and "check_read" not in j["items"][1]
    assert j["items"][0]["status"] == "unknown"                         # bukti untuk operator, BUKAN sukses otomatis
    out = await rps.resolve_item(review["id"], rv_items[0]["item_id"], [KSC], "Admin", "confirm_success",
                                 "C5 membaca EPC di sesi periksa", "c72_scan")
    assert out["status"] == "confirmed"
    with pytest.raises(HTTPException):                                  # label kedua hanya diketik → tidak ada bukti
        await rps.resolve_item(review["id"], rv_items[1]["item_id"], [KSC], "Admin", "confirm_success",
                               "dicoba tanpa bacaan perangkat", "c72_scan")
    # job "printer berhenti" (started, lease habis) bisa diperiksa dari web juga
    s2 = await rps.start_verify(macet["id"], [KSC], "Admin")
    assert [e.get("check_reason") for e in s2["expected"]] == ["stale_started"]
    # sesi campuran: label terkonfirmasi menentukan hasil; label periksa yang belum terbaca tidak membuat "bermasalah"
    s3 = await rps.start_verify(campur["id"], [KSC], "Admin")
    main = [e["epc"] for e in s3["expected"] if not e.get("check")]
    assert len(main) == 1 and s3["check_count"] == 1
    await rps.scan_session(s3["id"], main, [KSC], ["print_verify"], "device", "Operator", dev["id"])
    assert (await rps.complete_verify(s3["id"], [KSC]))["result"] == "clean"
    assert (await db.rfid_print_jobs.find_one({"id": campur["id"]}))["status"] == "needs_review"   # label ragu tetap


# ═══ P8 — roll keluar dari stok fisik: tag hidup pensiun, item cetak antre batal ════════════════════════════════════
async def test_PRN_P8_jadi_karung_memensiunkan_pending_print_dan_membatalkan_label(db):
    from pembantu_bsk import HARI, produk, roll as roll_bsk
    from services import bs_regrade
    jenis = await produk(db, "BS Kiloan PRN", base_unit="kg", grade="BS", bs_kiloan=True)
    a = await roll_bsk(db, KSC, "A", 60, 10_000.0)
    job = await job_rfid(db, a["warehouse_id"], KSC, rolls=[a])
    it = await item(db, job["id"])
    assert (await _tag(db, it["tag_id"]))["status"] == "pending_print"
    await bs_regrade.turunkan_ke_bs(roll_ids=[a["id"]], hasil="karung", alasan="Belang parah di tengah roll",
                                    actor=AKTOR_UJI, kunci=uid("k"), karung=[{"berat_kg": 20, "product_id": jenis}],
                                    hari_ini=HARI)
    t = await _tag(db, it["tag_id"])
    assert (t["status"], t["retire_reason"]) == ("retired", "bs_jadi_kiloan")
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["rfid_tag_id"] is None
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["items"][0]["status"] == "cancelled" and j["items"][0]["resolution"]["reason"] == "roll_retired"
    assert j["status"] == "cancelled"
    assert await db.rfid_tag_events.find_one({"tag_id": it["tag_id"], "event": "retired"})


async def test_PRN_P8_penghapusan_bs_memensiunkan_tag_hidup(db):
    from pembantu_bsk import HARI, roll as roll_bsk
    from services import bs_penghapusan
    x = await roll_bsk(db, KSC, "BS", 10, 10_000.0)
    job = await job_rfid(db, x["warehouse_id"], KSC, rolls=[x])
    it = await item(db, job["id"])
    doc = await bs_penghapusan.ajukan(entity_id=KSC, roll_ids=[x["id"]], alasan="Karung BS lapuk tidak laku dijual",
                                      actor=AKTOR_UJI, kunci=uid("k"), hari_ini=HARI)
    hasil = await bs_penghapusan.putuskan(doc["id"], setuju=True, alasan="", actor=AKTOR_UJI, hari_ini=HARI)
    assert hasil["status"] == "selesai"
    t = await _tag(db, it["tag_id"])
    assert (t["status"], t["retire_reason"]) == ("retired", "bs_dihapus")
    assert (await item(db, job["id"]))["status"] == "cancelled"
    assert (await db.inventory_rolls.find_one({"id": x["id"]}))["rfid_tag_id"] is None


async def test_PRN_P8_start_menolak_roll_bukan_stok_dan_tag_pensiun_tidak_hidup_lagi(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 2)
    jd = (await _klaim(db, dev))["jobs"][0]
    att, rev, (i0, i1) = jd["lease"]["attempt_id"], jd["revision"], jd["items"]
    d = await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [i0["item_id"]], rev)          # label 1 sedang dicetak
    await db.inventory_rolls.update_one({"id": i1["roll_id"]}, {"$set": {"status": "consumed", "length_remaining": 0}})
    s = await prn.start_items(d, job["id"], att, [i1["item_id"]], rev)
    assert s["rejected"][0]["code"] == "ROLL_NOT_PHYSICAL" and not s["accepted"]
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["items"][1]["status"] == "cancelled" and j["items"][1]["resolution"]["reason"] == "roll_not_physical"
    assert j["revision"] == rev                                          # printer tahu dari jawaban start
    assert (await _tag(db, i1["tag_id"]))["status"] == "retired"
    # roll label 1 jadi karung SELAGI dicetak: tag pensiun; hasil "terkonfirmasi" tidak menghidupkannya lagi
    await rps.retire_roll_identity(i0["roll_id"], "bs_jadi_kiloan", "Uji", note="roll jadi karung saat dicetak")
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": i0["item_id"],
                                                  "print_status": "confirmed", "encode_status": "confirmed"}])
    assert (await _tag(db, i0["tag_id"]))["status"] == "retired"
    assert await db.rfid_tag_events.find_one({"tag_id": i0["tag_id"], "event": "printed_after_retire"})
    assert not await db.rfid_tag_events.find_one({"tag_id": i0["tag_id"], "event": "activated"})


# ═══ K7 — cetak ulang divalidasi sebelum keputusan ditulis ══════════════════════════════════════════════════════════
async def test_PRN_K7_cetak_ulang_roll_bukan_stok_ditolak_tanpa_menulis_keputusan(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 1)
    jd = (await _klaim(db, dev))["jobs"][0]
    it, att, d = jd["items"][0], jd["lease"]["attempt_id"], await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [it["item_id"]])
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": it["item_id"],
                                                  "print_status": "confirmed", "encode_status": "failed"}])
    await db.inventory_rolls.update_one({"id": it["roll_id"]}, {"$set": {"status": "consumed", "length_remaining": 0}})
    with pytest.raises(HTTPException) as e:
        await rps.resolve_item(job["id"], it["item_id"], [KSC], "Admin", "reprint", "label VOID, cetak ulang")
    assert e.value.status_code == 400 and "tidak lagi stok fisik" in e.value.detail
    x = await item(db, job["id"])
    assert x["status"] == "failed" and not x.get("resolution")            # keputusan belum ditulis
    assert (await _tag(db, it["tag_id"]))["status"] == "pending_print"     # tag belum dipensiunkan
    ok = await rps.resolve_item(job["id"], it["item_id"], [KSC], "Admin", "close", "roll sudah habis terpakai")
    assert ok["status"] == "failed" and (await _tag(db, it["tag_id"]))["status"] == "retired"


# ═══ K11 — ACK tingkat job dari printer kontrak kn-printer-1 bukan bukti chip ═══════════════════════════════════════
async def test_PRN_K11_ack_lama_printer_kontrak_baru_tanpa_bukti_chip(db):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    baru, lama = await printer(db, wh), await printer(db, wh)
    await prn.agent_config(await _dev(db, baru))                         # connector kn-printer-1 memuat config
    assert (await _dev(db, baru))["printer_contract"] == prn.CONTRACT
    for dev, harap_enc, harap_tag in ((baru, "unverified", "pending_print"), (lama, "confirmed", "active")):
        await db.rfid_print_jobs.update_many({"warehouse_id": wh, "status": "queued"}, {"$set": {"status": "failed"},
                                                                                      "$unset": {"lease": ""}})
        job = await job_rfid(db, wh, KSC, 1)
        att = (await _klaim(db, dev, contract=False))["jobs"][0]["lease"]["attempt_id"]   # GET /pending lama
        assert (await prn.legacy_ack(await _dev(db, dev), job["id"], att))["status"] == "printed"
        it = await item(db, job["id"])
        assert (it["status"], it["encode_status"]) == ("confirmed", harap_enc)
        assert (await _tag(db, it["tag_id"]))["status"] == harap_tag


# ═══ Putaran review independen (18 Des) — I2, M2, M4, M7–M11, M14, M17 ═════════════════════════════════════════════
async def _tandai_tercetak(db, wh, n=1):
    from services import rfid_print_service as rps
    job = await job_rfid(db, wh, KSC, n)
    await rps.mark_printed(job["id"], [KSC], "Admin Uji")
    return job, (await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0}))["items"]


async def test_PRN_I2_epc_tempel_bukan_bukti_verifikasi_cetak(db):
    """Ruling pengendali (PREP-F §9.3 + K-E): EPC ditempel/diketik = catatan. "Tandai Tercetak" → tempel EPC → hasil
    bermasalah, `manual_only`, tag TETAP pending_print, roll TIDAK "Tag Terverifikasi", identitas potong tidak ditandai.
    Bacaan perangkat → bersih, tag aktif, journey tag_verified."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    job, items = await _tandai_tercetak(db, wh, 2)
    epcs = [i["epc"] for i in items]
    s = await rps.start_verify(job["id"], [KSC], "Admin")
    prog = await rps.scan_session(s["id"], epcs, [KSC], ["print_verify"], "manual", "Admin")
    assert (prog["matched_count"], prog["missing"], prog["manual_only"]) == (0, sorted(epcs), sorted(epcs))
    done = await rps.complete_verify(s["id"], [KSC])
    assert done["result"] == "with_issues" and done["manual_only"] == sorted(epcs)
    for it in items:
        assert (await _tag(db, it["tag_id"]))["status"] == "pending_print"
        r = await db.inventory_rolls.find_one({"id": it["roll_id"]}, {"_id": 0})
        assert (r.get("journey") or {}).get("stage") != "tag_verified" and not (r.get("journey") or {}).get("verified_tag_id")
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert all(i["encode_status"] == "unverified" for i in j["items"]) and j["status"] == "verified_with_issues"
    # ulang dengan bacaan perangkat (satu label) → hanya label itu yang aktif; sisanya tetap kurang
    s2 = await rps.start_verify(job["id"], [KSC], "Admin")
    await rps.scan_session(s2["id"], epcs[:1], [KSC], ["print_verify"], "device", "Operator", "rdev_uji")
    await rps.scan_session(s2["id"], epcs[1:], [KSC], ["print_verify"], "manual", "Admin")
    d2 = await rps.complete_verify(s2["id"], [KSC])
    assert (d2["result"], d2["missing"], d2["manual_only"]) == ("with_issues", [epcs[1]], [epcs[1]])
    assert [(await _tag(db, i["tag_id"]))["status"] for i in items] == ["active", "pending_print"]
    r0 = await db.inventory_rolls.find_one({"id": items[0]["roll_id"]}, {"_id": 0})
    assert r0["journey"]["stage"] == "tag_verified" and r0["journey"]["verified_tag_id"] == items[0]["tag_id"]


async def test_PRN_M4_selesai_verifikasi_tidak_menutup_job_yang_masih_dicetak(db, monkeypatch):
    """Sesi dibuka saat lease habis (label 1 started basi, label 2 terkonfirmasi, label 3 pending); connector kembali.
    Status yang ditulis `complete_verify` SENDIRI (sebelum `refresh_job`) tidak boleh terminal — dulu sesaat `verified`
    → start/renew connector dijawab JOB_CLOSED. `refresh_job` dimatikan supaya tulisan itu yang teramati."""
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 3)
    jd = (await _klaim(db, dev))["jobs"][0]
    att, d = jd["lease"]["attempt_id"], await _dev(db, dev)
    i0, i1, i2 = jd["items"]
    await prn.start_items(d, job["id"], att, [i0["item_id"], i1["item_id"]])
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": i1["item_id"],
                                                  "print_status": "confirmed", "encode_status": "confirmed"}])
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"lease.expires_at": LEWAT}})
    s = await rps.start_verify(job["id"], [KSC], "Admin")
    await rps.scan_session(s["id"], [i1["epc"], i0["epc"]], [KSC], ["print_verify"], "device", "Op", dev["id"])

    async def diam(job_id):
        return await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0})
    monkeypatch.setattr(rps, "refresh_job", diam)
    done = await rps.complete_verify(s["id"], [KSC])
    assert done["result"] == "clean"
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["status"] == "printing" and j["last_verify"]["result"] == "clean", j["status"]


async def test_PRN_M8_batal_dengan_label_gagal_belum_diputus_tetap_perlu_ditinjau(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 2)
    jd = (await _klaim(db, dev))["jobs"][0]
    att, d, (i0, i1) = jd["lease"]["attempt_id"], await _dev(db, dev), jd["items"]
    await prn.start_items(d, job["id"], att, [i0["item_id"]])
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": i0["item_id"],
                                                  "print_status": "confirmed", "encode_status": "failed"}])
    res = await rps.cancel_items(job["id"], actor="Admin", note="sisa job dibatalkan", scope_ids=[KSC])
    assert res["job_status"] == "failed"                                 # bukan "cancelled" yang tersembunyi
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["review_open"] == 1
    await rps.resolve_item(job["id"], i0["item_id"], [KSC], "Admin", "close", "label VOID dimusnahkan")
    assert (await db.rfid_print_jobs.find_one({"id": job["id"]}))["status"] == "cancelled"


async def test_PRN_M7_M9_job_lama_dibatalkan_dan_rincian_tanpa_zpl_chip(db, klien, kepala_admin):
    wh = await gudang(db)
    jid = uid("rpj")
    await db.rfid_print_jobs.insert_one({   # job sebelum PREP-F: item tanpa item_id / status
        "id": jid, "job_number": "PJ-LAMA-1", "kind": "rfid_tag", "status": "queued", "warehouse_id": wh,
        "owner_entity_id": KSC, "created_at": now_iso_(),
        "items": [{"roll_id": "r_lama_1", "roll_no": "RL-LAMA-1", "epc": "E2" + "1" * 22, "zpl": "^XA^RFW,H^FDX^FS^XZ"}]})
    g = await klien.get(f"/api/rfid/print-jobs/{jid}", headers=kepala_admin)
    assert g.status_code == 200 and all("zpl" not in i for i in g.json()["items"])          # M9
    r = await klien.post(f"/api/rfid/print-jobs/{jid}/cancel", headers=kepala_admin,
                         json={"reason": "job uji lama sisa UAT", "item_ids": None})
    assert r.status_code == 200 and len(r.json()["cancelled"]) == 1 and r.json()["job_status"] == "cancelled", r.text
    job = await job_rfid(db, wh, KSC, 1)
    c = await klien.get(f"/api/rfid/print-jobs/{job['id']}", headers=kepala_admin)
    assert "zpl" not in c.json()["items"][0] and "^RFW" in (await item(db, job["id"]))["zpl"]


def now_iso_():
    from core_utils import now_iso
    return now_iso()


async def test_PRN_M10_bukti_perangkat_per_epc_tidak_terdorong_bacaan_lain(db):
    from services import rfid_print_service as rps
    ramai, sepi = "E2" + "A" * 22, "E2" + "B" * 22
    await db.rfid_reads.insert_many([{"id": uid("rr"), "epc": ramai, "timestamp": _jam(i), "source": "device"}
                                     for i in range(1100)])
    await db.rfid_reads.insert_one({"id": uid("rr"), "epc": sepi, "timestamp": _jam(5000), "source": "device"})
    out = await rps._device_reads({ramai: _jam(100000), sepi: _jam(100000)})
    assert set(out) == {ramai, sepi} and out[sepi]["source"] == "rfid_read"
    idx = await db.rfid_verify_sessions.index_information()
    assert "prep_f_proof_epcs" in idx and "prn_reads_epc_ts" in await db.rfid_reads.index_information()


def test_PRN_M11_ekor_warna_grade_dan_presisi_kg():
    from services import rfid_label_template as tpl
    t, cut = tpl.cut_middle("KATUN TOYOBO SUPER HALUS PREMIUM IMPOR / MERAH MAROON TUA SEKALI / A", 40)
    assert cut and t.endswith("MERAH MAROON TUA SEKALI / A") and len(t) <= 40      # dulu "…IMPO..A" (warna hilang)
    assert tpl._fmt_qty(12.345, "kg") == "12,345 kg" and tpl._fmt_qty(52.5, "yard") == "52,5 yard"
    assert tpl._fmt_qty(1234.5678, "m") == "1.234,57 m" and tpl._fmt_qty(3, "roll") == "3 roll"
    lay = tpl.layout({**tpl.sample_snapshot(), "qty": 12.345, "unit": "kg", "kata": "Karung", "qty_big": ""},
                     tpl.normalize_profile(None))                          # tanpa qty_big beku → dihitung dari qty
    assert next(e for e in lay["elements"] if e.get("role") == "qty_big")["text"] == "12,345 kg"


async def test_PRN_M14_job_label_qr_tanpa_printer_qr_diberi_peringatan(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    await printer(db, wh, capabilities=["rfid"])
    j = await rps.create_qr_label_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji PRN")
    assert "Label QR 58" in j["printer_warning"]
    await printer(db, wh, capabilities=["rfid", "qr"])
    j2 = await rps.create_qr_label_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji PRN")
    assert "printer_warning" not in j2


async def test_PRN_M17_daftar_c5_disaring_di_kueri_dan_progres_dari_bukti_perangkat(db):
    from services import handheld_tasks as ht
    from services import rfid_print_service as rps
    from services.handheld_core import HandheldCtx
    wh = await gudang(db)
    tua, items = await _tandai_tercetak(db, wh, 2)                        # layak (printed), dibuat lebih dulu
    for k in range(12):   # job BARU berstatus `printing` dengan lease hidup = belum layak (dulu memenuhi kueri status,
        j = await job_rfid(db, wh, KSC, 1)          # 9 terbaru diambil lalu semua dibuang → job lama tidak tampil)
        await db.rfid_print_jobs.update_one({"id": j["id"]}, {"$set": {
            "status": "printing", "lease": {"device_id": "x", "attempt_id": "a", "expires_at": "2999-01-01T00:00:00+00:00"}}})
    ctx = HandheldCtx(device={"id": "dev_c5"}, user={"id": "u_prn2", "name": "Op"}, entity_ids=[KSC],
                      warehouses=[{"id": wh, "name": "G"}], user_warehouse_ids=None)
    tugas = {t["doc_id"]: t for t in await ht._list_print(ctx, "print_verify", 3)}   # limit 3 × 3 = 9 < 12
    assert tua["id"] in tugas
    s = await rps.start_verify(tua["id"], [KSC], "Admin")
    await rps.scan_session(s["id"], [items[0]["epc"]], [KSC], ["print_verify"], "manual", "Admin")
    await rps.scan_session(s["id"], [items[1]["epc"]], [KSC], ["print_verify"], "device", "Op", "dev_c5")
    tugas = {t["doc_id"]: t for t in await ht._list_print(ctx, "print_verify", 3)}
    assert tugas[tua["id"]]["done_count"] == 1                           # EPC tempel tidak dihitung
    rows = {r["epc"]: r["state"] for r in (await ht.expected(ctx, "print_verify", tua["id"]))["rows"]}
    assert rows == {items[0]["epc"]: "pending", items[1]["epc"]: "done"}


async def test_PRN_M2_pemilik_connector_diambil_alih_atomik(db):
    """Dua instance baru bersamaan tanpa pemilik: hanya SATU yang menjadi pemilik (update bersyarat)."""
    import asyncio
    from datetime import datetime, timezone
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    now = datetime.now(timezone.utc)
    hasil = await asyncio.gather(*[prn._seen_instance(dev["id"], f"inst-{k}", now) for k in range(4)])
    assert sum(1 for h in hasil if h is None) == 1
    pemilik = (await _dev(db, dev))["connector_owner"]["instance_id"]
    assert all(h["instance_id"] == pemilik for h in hasil if h is not None)


# ═══ Salinan EPC di roll (`inventory_rolls.rfid_epc`) ikut tag yang tertaut — temuan gladi opname 18 Des ═════════════
async def test_PRN_salinan_epc_roll_ikut_tag(db):
    """Tautan tag ↔ roll menyalin EPC ke `rfid_epc` roll; tag dipensiunkan → salinan dikosongkan; ganti tag (EPC baru)
    → salinan = EPC tag baru, bukan EPC lama yang sudah pensiun (dulu tertinggal sesudah cetak ulang EPC baru)."""
    from services import rfid_print_service as rps
    from services import rfid_service
    from pembantu_prn import cetak, printer_siap
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    tag = await rfid_service.encode_tag(r["id"], [KSC], epc=await rps.allocate_epc(), actor_name="Uji PRN")
    assert (await db.inventory_rolls.find_one({"id": r["id"]}))["rfid_epc"] == tag["epc"]
    await rfid_service.retire_tag(tag["id"], [KSC])
    doc = await db.inventory_rolls.find_one({"id": r["id"]})
    assert doc["rfid_tag_id"] is None and doc["rfid_epc"] == ""
    tag2 = await rfid_service.encode_tag(r["id"], [KSC], epc=await rps.allocate_epc(), actor_name="Uji PRN")
    with larik_tapis():
        await rps.replace_tag(r["id"], [KSC], "Uji PRN", sorted(rps.REPLACE_REASONS)[0], "label rusak saat uji")
        # G1-B — salinan tetap EPC lama sampai label barunya terkonfirmasi tercetak
        assert (await db.inventory_rolls.find_one({"id": r["id"]}))["rfid_epc"] == tag2["epc"]
        await cetak(db, dev)
    doc = await db.inventory_rolls.find_one({"id": r["id"]})
    baru = await db.rfid_tags.find_one({"id": doc["rfid_tag_id"]})
    assert baru and baru["epc"] != tag2["epc"] and doc["rfid_epc"] == baru["epc"]



# ═══ PRN-LABEL3 — angka besar kanan bawah, LOT persis, asal terpisah (pemilik, label v3) ═══════════════════════════
def test_PRN_LABEL3_lot_persis_cadangan():
    """dye_lot (Excel/opname, persis) → registration.lot → supplier_lot → "LOT-000000"; nomor lot ERP (dan salinan
    backfill `dye_lot = lot`) tidak pernah dicetak."""
    from services import rfid_print_service as rps
    erp = "KANDA/LOT-2612-0007"
    assert rps.roll_lot_text({"lot": erp, "dye_lot": "LOT 7"}) == "LOT 7"
    assert rps.roll_lot_text({"lot": erp, "dye_lot": "  lot   7b "}) == "lot 7b"                # persis, spasi dirapikan
    assert rps.roll_lot_text({"lot": erp, "dye_lot": erp, "registration": {"lot": "LOT 9"}}) == "LOT 9"
    assert rps.roll_lot_text({"lot": erp, "dye_lot": erp, "supplier_lot": "SL-889"}) == "SL-889"
    assert rps.roll_lot_text({"lot": erp, "dye_lot": "CST/LOT-2609-0001"}) == "LOT-000000"    # pola lot ERP
    assert rps.roll_lot_text({"lot": "", "dye_lot": "", "supplier_lot": ""}) == "LOT-000000"


@pytest.mark.parametrize("dpi", [203, 300])
def test_PRN_LABEL3_angka_besar_ekstrem_dan_asal_tidak_bertumpuk(dpi):
    """Contoh terpanjang pemilik "83,5 yd", "25,345 kg", "1.234,5 m" + judul panjang + asal + lot panjang: tidak ada
    kotak teks yang beririsan, angka besar ±7 mm rata kanan (^FB R), teks kiri baris LOT/EPC berhenti sebelum angka."""
    from services import rfid_label_template as tpl
    s = dpi / 203
    prof = tpl.normalize_profile({"dpi": dpi})
    for q, u, big in ((83.5, "yard", "83,5 yd"), (25.345, "kg", "25,345 kg"), (1234.5, "meter", "1.234,5 m"),
                      (55, "yard", "55 yd")):
        assert tpl.qty_big_text(q, u) == big
        for lot in ("LOT 7", "LOT-SUPPLIER-SANGAT-PANJANG-2026-12-0001"):
            snap = {**tpl.sample_snapshot(), "template_name": "JACQUARD ALEEZA DGT D# 13523 / RGL KSMR 02 B",
                    "origin_text": "IMPORT", "qty": q, "unit": u, "qty_big": big, "lot_text": lot}
            lay = tpl.layout(snap, prof)
            _periksa_tata_letak(lay, s)
            b = {e["role"]: e for e in _baris(lay)}
            assert b["qty_big"]["text"] == big and b["origin"]["text"] == "IMPORT"
            assert b["qty_big"]["h"] >= round(50 * s)                         # tetap besar (bukan disusutkan habis)
            assert tpl.text_box(b["title"])[2] < tpl.text_box(b["origin"])[0]  # judul berhenti sebelum asal
            for k in ("lot", "epc"):
                assert tpl.text_box(b[k])[2] < tpl.text_box(b["qty_big"])[0], (k, b[k])
            z = tpl.render_zpl(snap, prof)
            assert f"^FB{b['qty_big']['block_w']},1,0,R,0^FH_^FD{big}^FS" in z
            assert f"^FB{b['origin']['block_w']},1,0,R,0^FH_^FDIMPORT^FS" in z
    tanpa = tpl.layout({**tpl.sample_snapshot(), "origin_text": ""}, prof)      # asal tidak diketahui → tidak dicetak
    assert "origin" not in {e["role"] for e in _baris(tanpa)}
    assert [tpl.origin_text(v) for v in ("Lokal", "lokal", "Impor", "IMPORT", "Belum diketahui", "")] == [
        "LOKAL", "LOKAL", "IMPORT", "IMPORT", "", ""]


async def test_PRN_LABEL3_snapshot_job_baru_lot_angka_asal_dari_induk(db):
    """Job baru: nama induk & asal dibaca dari INDUK (nama induk yang diganti tercetak walau salinan `template_name`
    produk belum diperbarui); asal produk didahulukan; lot persis dari dye_lot; angka besar satuan singkat."""
    from services import rfid_print_service as rps
    tid, pid = uid("ptpl"), uid("prd")
    await db.product_templates.insert_one({"id": tid, "name": "LILYSA", "origin": "lokal", "status": "active"})
    await db.products.insert_one({"id": pid, "name": "LILYSA LOKAL 2 HITAM A", "template_id": tid,
                                  "template_name": "LILYSA LOKAL", "color": "HITAM", "color_code": "2", "grade": "A",
                                  "sku": "TMP-SY6T-2HITAM-A", "variant_attrs": {"origin": "Lokal"}})
    wh = await gudang(db)
    r = await roll(db, wh, KSC, product_id=pid, qty=55, dye_lot="LOT 7", lot="KANDA/LOT-2612-0007")
    job = await job_rfid(db, wh, KSC, rolls=[r])
    it = await item(db, job["id"])
    lab = it["label"]
    assert (lab["label_v"], lab["template_name"], lab["origin_text"], lab["lot_text"], lab["qty_big"]) == (
        3, "LILYSA", "LOKAL", "LOT 7", "55 yd")
    z = it["zpl"]
    assert "^FDLILYSA^FS" in z and ",1,0,R,0^FH_^FDLOKAL^FS" in z and ",1,0,R,0^FH_^FD55 yd^FS" in z
    assert "^FDLOT 7^FS" in z and "KANDA/LOT" not in z and "LOT-2612" not in z
    tanpa_asal = uid("prd")                                              # asal tidak diketahui → tidak dicetak
    await db.products.insert_one({"id": tanpa_asal, "name": "KAIN X", "template_name": "KAIN X", "sku": "X-1",
                                  "origin": "belum diketahui"})
    r2 = await roll(db, wh, KSC, product_id=tanpa_asal, supplier_lot="SL-1")
    lab2 = (await item(db, (await job_rfid(db, wh, KSC, rolls=[r2]))["id"]))["label"]
    assert (lab2["origin_text"], lab2["lot_text"]) == ("", "SL-1")
