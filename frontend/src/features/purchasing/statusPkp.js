/** Status PKP pemasok, pemasok non-produk, dan mitra makloon: satu isian. "Bukan PKP" → PO-nya tanpa PPN (server: `supplier_service.pajak_pemasok`)
    dan tagihannya tidak boleh memuat PPN (`isi_tagihan.pajak`). */
export const PILIHAN_PKP = [{ value: "", label: "Belum diisi" }, { value: "pkp", label: "PKP (boleh memungut PPN)" }, { value: "non_pkp", label: "Bukan PKP (tanpa PPN)" }];
export const labelPkp = (v) => ({ pkp: "PKP", non_pkp: "Bukan PKP" }[v] || "");
