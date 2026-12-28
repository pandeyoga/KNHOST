// CR-T3 — label izin kredit bersama (tanpa komponen berat, aman diimpor daftar & uji).
import { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";

/** Memutus izin kredit: satu kiriman untuk daftar izin dan "Beri izin kredit" di pesanan (C5). `kunci` dari `useIntentKey`. */
export const putusIzinKredit = (id, isi, kunci) => moneyPost(`${API}/credit-overrides/${id}/decision`, isi, kunci);

export const SCOPE_LABEL = { pesanan: "Pesanan ini", pelanggan: "Pelanggan ini" };
export const scopeLabel = (row) => SCOPE_LABEL[row?.scope === "pesanan" ? "pesanan" : "pelanggan"];
