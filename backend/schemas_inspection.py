"""FASE I — skema masukan **INSPEKSI & QC SEBAGAI DOKUMEN** (`<ENT>/INS-#####`).

Skema di sini sengaja TIPIS: ia hanya menerima apa yang diketik petugas. Angka
turunan (poin cacat, grade, ringkasan dokumen) TIDAK boleh masuk dari luar — itu
dihitung `qc_inspection_service` dan diringkas `inspection_service`, karena begitu
satu angka turunan bisa dikirim klien, lahir sumber kebenaran kedua yang tidak
pernah cocok dengan roll-nya (kelas cacat §3.4 rencana MD-ERP).
"""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from schemas_purchasing import RollDefectInput


class InspectionCreate(BaseModel):
    """Buat SPK inspeksi manual (jalur otomatisnya: penerimaan PO → `qc_pending`)."""
    kind: str = Field(..., description="po_receipt | makloon_output | return_customer | "
                                      "return_supplier | replacement")
    ref_doc_type: str = ""
    ref_doc_id: str = ""
    task_id: str = ""
    line_code: str = ""
    spk_date: str = ""
    assigned_to: str = ""
    bagian: str = ""
    baseline_sample_id: str = ""
    remark: str = ""
    roll_ids: List[str] = []    # L05 LN-050-T02 — roll PENGGANTI (kind=replacement)


class InspectionAssign(BaseModel):
    assigned_to: str = ""
    bagian: str = ""
    spk_date: str = ""


class FotoBaris(BaseModel):
    """G3-C — satu foto pemeriksaan dari HP. `id` = tanda foto dari HP; foto yang sudah pernah diterima cukup `id`-nya."""
    id: str = Field("", max_length=80)
    name: str = Field("", max_length=200)
    type: str = Field("", max_length=80)
    data: str = ""


class InspectionLineInspect(BaseModel):
    """Hasil pemeriksaan SATU baris (satu roll, atau satu barang retur).

    `defects` dipakai mesin 4-point yang SUDAH ADA; `color_result`/`handfeel_result`
    adalah yang baru di FASE I — pembanding terhadap sample yang di-ACC.
    """
    defects: List[RollDefectInput] = []
    gsm_actual: Optional[float] = None
    width_actual: Optional[float] = None
    inspect_length_yard: Optional[float] = None   # L05 LN-051 — panjang diinspeksi (yard), tanpa batas 150
    color_result: str = ""          # sesuai | beda_shade | tolak
    handfeel_result: str = ""       # sesuai | beda | tolak
    handfeel_score: Optional[float] = None    # 1..5
    delta_e: Optional[float] = None
    decision: str = ""              # terima | terima_sebagian | turun_grade | tolak
    remark: str = ""
    supplier_lot: str = ""
    dye_lot: str = ""
    shade_ref: str = ""
    # P05 IMP-16 — bagian yang diisi: md_quality (warna/handfeel) | qc (4-point/ukur) | "" = keduanya
    part: str = ""
    # L05 LN-052 KLX-02 — grade diisi user (form manual); kosong = saran sistem dari total poin.
    grade: str = ""
    # Trial 22 Okt (F5) — kolom kertas "DATA HASIL INSPECT": pembagian yard per grade (A / A1 / B) & perbaikan.
    yard_split: Optional[Dict[str, float]] = None
    repair_note: str = ""
    # 23 Okt — SPK retur pelanggan: kondisi hasil QC (ok | minor | damaged) & qty aktual hasil ukur per roll.
    condition: str = ""
    actual_qty: Optional[float] = None
    # RQC — SPK retur pemeriksaan dua tahap (`flow="qc2"`, RQC-T7): usulan nasib (stok | potong | buang), rentang cacat
    # dari–sampai (yard) + perlakuan potongan (bs | dispose) untuk `potong`, penyebab, catatan temuan pelanggan.
    # Retur lama mengabaikannya (`return_qc2_bandung.validate_line_extras` hanya dipanggil untuk retur qc2).
    fate: str = ""
    cut_from: Optional[float] = None
    cut_to: Optional[float] = None
    cut_treatment: str = ""
    cause: str = ""
    finding: str = ""
    # G3-C — semua foto roll ini untuk bagian yang diisi (None = foto tidak disentuh; `services/inspection_foto.py`).
    photos: Optional[List[FotoBaris]] = None
    # G3-C — tanda hasil yang sudah dilihat pengirim (`services/hasil_baris.py`); None = layar yang tidak mengirimnya.
    seen: Optional[List[str]] = Field(None, max_length=50)


class QcFourPointCreate(BaseModel):
    """Trial 22 Okt (E9) — SPK QC 4-point tersendiri: dari SPK MD Quality, tugas penerimaan, atau daftar roll."""
    inspection_id: str = ""
    task_id: str = ""
    roll_ids: List[str] = []
    remark: str = ""
    assigned_to: str = ""
    # G3-C — tombol Periksa di HP: kedatangan yang sudah pernah punya SPK 4 poin memakai SPK itu, juga bila sudah selesai.
    hanya_pertama: bool = False


class RandomCheckCreate(BaseModel):
    """P05 IMP-16 — random check QC atas roll yang sudah di stok (roll ditahan selama dicek)."""
    warehouse_id: str = ""
    product_id: str = ""
    count: int = Field(3, ge=1, le=30)
    remark: str = ""
    scan_code: str = ""     # L05 LN-050-T03 — mulai dari scan roll fisik (QR/roll no/EPC)


class InspectionFinish(BaseModel):
    decision: str = Field(..., description="terima | terima_sebagian | turun_grade | tolak")
    remark: str = ""
    # F-14 — SPK penerimaan PO memutus karantina: tindakan untuk roll ditolak + roll mana yang ditolak (sebagian)
    reject_disposition: str = Field("", description="return (retur supplier + Nota Debit) | damaged (rusak)")
    rejected_roll_ids: List[str] = Field(default_factory=list)
    # FIX-6 (D2) — disposisi `return`: replace (ganti barang) | bill_cut (potong tagihan) + alasan K-14.
    return_remedy: str = ""
    return_remedy_reason: str = ""


class InspectionReason(BaseModel):
    """Alasan WAJIB (buka kembali dokumen · lepas tahanan roll)."""
    reason: str = ""


class ReturnMilestoneInput(BaseModel):
    """FASE I.F — tonggak waktu retur dari lembar pemilik (satu titik per panggilan)."""
    milestone: str = Field(..., description="shipped_to_store | shipped_to_customer | "
                                           "goods_arrived")
    at: str = ""                    # kosong = hari ini
    note: str = ""


class ReturnComplaintInput(BaseModel):
    """FASE I.F — kode keluhan pelanggan (master `complaint-reasons`) + catatannya."""
    complaint_code: str = ""
    complaint_note: str = ""
