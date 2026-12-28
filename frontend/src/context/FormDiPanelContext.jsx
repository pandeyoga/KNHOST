/**
 * FormDiPanelContext — form yang biasanya berupa jendela (`FormModal`) digambar DI TEMPAT, di panel pekerjaan Meja Peran.
 *
 * Form, pemeriksaan, dan pintu simpannya tetap satu: komponen dialognya sama persis dengan yang dibuka dari layar lain, hanya
 * bingkainya yang berbeda. Isinya mengalir di badan panel; tombol dan galatnya pindah ke kaki panel (`kaki`, `galat` = elemen tujuan).
 *
 *   <FormDiPanelContext.Provider value={{ kaki, galat }}><VerifyOrderDialog … /></FormDiPanelContext.Provider>
 *
 * Isian yang belum disimpan dijaga `utils/penjagaIsian`: form mendaftarkan dirinya, dan semua jalan keluar bertanya "Buang isian?" lewat sana.
 * `titipGalat(idForm, teks, tampil)` = penolakan terakhir form itu, supaya tetap terbaca bila formnya diganti (mis. PR yang keburu disetujui rekan).
 * `rapat` = isi form mengatur jarak tepinya sendiri (bagian bergaris selebar panel).
 * Jendela yang dibuka DARI form itu (mis. harga internal) dibungkus `JendelaBiasa` supaya tetap menjadi jendela.
 */
import { createContext, useContext } from "react";

export const FormDiPanelContext = createContext(null);
export const useFormDiPanel = () => useContext(FormDiPanelContext);
export const JendelaBiasa = ({ children }) => <FormDiPanelContext.Provider value={null}>{children}</FormDiPanelContext.Provider>;
