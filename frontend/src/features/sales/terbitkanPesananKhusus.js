import axios, { API } from "../../services/apiClient";

/** Pesanan khusus yang harganya sudah dikunci menjadi pesanan penjualan; satu pengirim untuk rincian dan panel harga. → { special_order, sales_order } */
export const terbitkanPesananKhusus = async (id) => (await axios.post(`${API}/special-orders/${id}/convert-to-so`, {})).data;
