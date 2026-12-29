"""G4-A — isian pintu rencana kirim, perjalanan, ekspedisi, dan ongkir."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from schemas import RencanaKirimIn


class UbahRencanaIn(BaseModel):
    """Sales: seluruh daftar kiriman pesanan sekaligus. `versi` = versi yang dilihat layar."""
    versi: int = 0
    rencana: List[RencanaKirimIn] = Field(min_length=1, max_length=20)
    alasan: str = Field("", max_length=300)


class TetapkanIn(BaseModel):
    """Logistik: pengiriman final satu kiriman. Yang tidak diisi (null) tetap seperti rencana sales."""
    versi: int = 0
    cara: Optional[str] = None
    address_id: Optional[str] = None
    lokasi_ambil: Optional[str] = None
    tanggal: Optional[str] = None
    kurir: Optional[Dict[str, Any]] = None
    ongkir: Optional[Dict[str, Any]] = None
    alasan: str = Field("", max_length=300)


class BarisMuatanIn(BaseModel):
    line_id: str
    qty: float = Field(ge=0, le=10_000_000)


class MuatanIn(BaseModel):
    id: str = ""
    order_id: str
    rencana_id: str
    versi: Optional[int] = None
    baris: List[BarisMuatanIn] = Field(default_factory=list, max_length=200)   # kosong = seluruh sisa kiriman itu
    roll_ids: Optional[List[str]] = Field(None, max_length=5000)   # roll yang dipilih di Siap dimuat; null = tidak berubah (atau belum dipilih)
    surat_lama: str = Field("", max_length=60)   # nomor surat jalan versi lama yang belum diangkut
    layanan: Optional[str] = Field(None, max_length=60)   # layanan ekspedisi surat jalan ini; null = pilihan salesnya


class PerjalananIn(BaseModel):
    versi: int = 0
    tanggal: str = ""
    mode: str = "own_fleet"
    vehicle_id: str = ""
    driver_user_id: str = ""
    vehicle_plate: str = Field("", max_length=20)      # truk sewaan; diabaikan bila `vehicle_id` diisi
    driver_name: str = Field("", max_length=60)        # sopir tanpa akun; diabaikan bila `driver_user_id` diisi
    ekspedisi_id: str = ""
    service_level: str = ""                            # layanan untuk kiriman yang tidak menyebut layanannya sendiri
    warehouse_id: str = ""
    catatan: str = Field("", max_length=300)
    alasan: str = Field("", max_length=300)
    muatan: List[MuatanIn] = Field(default_factory=list, max_length=60)
    jemput: Optional[List[str]] = Field(None, max_length=60)      # id retur yang dijemput sekalian; null = tidak berubah


class AlasanIn(BaseModel):
    alasan: str = Field("", max_length=300)


class BerangkatIn(BaseModel):
    """`setuju_kurang` = petugas sudah melihat daftar barang yang tidak ikut dan tetap memberangkatkan truknya. `tahap` = tombol yang ditekan:
    `surat_jalan` hanya di gudang langsung yang bergerbang."""
    setuju_kurang: bool = False
    tahap: str = Field("berangkat", pattern="^(berangkat|surat_jalan)$")
    roll_ids: Optional[List[str]] = Field(None, max_length=20000)   # roll yang tampil di layar; berbeda dari yang tercatat = diminta melihat lagi


class SerahkanIn(BaseModel):
    """Barang yang diambil pelanggan diserahkan ke orang yang menunjukkan kodenya."""
    kode: str = Field("", max_length=20)
    nama_pengambil: str = Field("", max_length=80)
    no_identitas: str = Field("", max_length=60)
    catatan: str = Field("", max_length=300)
    tahap: str = Field("serahkan", pattern="^(serahkan|surat_jalan)$")
    roll_ids: Optional[List[str]] = Field(None, max_length=20000)


class ResiIn(BaseModel):
    """`dilihat` = resi yang tampil di layarnya, supaya yang baru diisi orang lain tidak tertimpa."""
    id: str
    resi: str = Field("", max_length=60)
    dilihat: str = Field("", max_length=60)


class IsiResiIn(BaseModel):
    isian: List[ResiIn] = Field(min_length=1, max_length=200)


class SampaiIn(BaseModel):
    ids: List[str] = Field(min_length=1, max_length=200)
    tanggal: str = ""
    penerima: str = Field("", max_length=80)
    catatan: str = Field("", max_length=300)


class EkspedisiIn(BaseModel):
    nama: Optional[str] = Field(None, max_length=120)
    layanan: Optional[List[Dict[str, Any]]] = None
    supplier_id: Optional[str] = None
    kontak_nama: Optional[str] = None
    telepon: Optional[str] = None
    catatan: Optional[str] = None
    aktif: Optional[bool] = None


class BagiOngkirIn(BaseModel):
    id: str
    amount: float = Field(ge=0, le=10_000_000_000)
    ditanggung: str = ""


class OngkirIn(BaseModel):
    """Ongkir nyata satu perjalanan/pengiriman. `bagi` kosong = dibagi server sebanding jumlah barang."""
    jenis: str = "perjalanan"
    sumber_id: str
    amount: float = Field(ge=0, le=10_000_000_000)
    tanggal: str = ""
    nomor_tagihan: str = Field("", max_length=60)
    catatan: str = Field("", max_length=300)
    bagi: List[BagiOngkirIn] = Field(default_factory=list, max_length=200)


class TagihanOngkirIn(BaseModel):
    supplier_id: str = ""
    expense_account_code: str = ""
    nomor_tagihan: str = Field("", max_length=60)
    tanggal: str = ""
    jatuh_tempo: str = ""


class KasOngkirIn(BaseModel):
    account_id: str
    category: str
    tanggal: str = ""


class TagihPelangganIn(BaseModel):
    baris_id: str
    amount: Optional[float] = Field(None, ge=0, le=10_000_000_000)


class BatalTagihIn(BaseModel):
    baris_id: str
    alasan: str = Field("", max_length=300)
