/** Status PKP pemasok, pemasok non-produk, dan mitra makloon. "Bukan PKP" → tagihannya tidak boleh memuat PPN (server: `isi_tagihan.pajak`). */
export const PILIHAN_PKP = [{ value: "", label: "Belum diisi" }, { value: "pkp", label: "PKP (boleh memungut PPN)" }, { value: "non_pkp", label: "Bukan PKP (tanpa PPN)" }];
export const labelPkp = (v) => ({ pkp: "PKP", non_pkp: "Bukan PKP" }[v] || "");
