# Bukti verifikasi Week 14

Uji dijalankan di AWS Academy Cloud Foundations, region `us-east-1`, pada 2 Desember 2026 pukul 22.44 WIB. Endpoint API diakses dari CloudShell dengan SigV4. Uji memakai satu laporan Finance fiktif.

## CloudWatch dan kontrol akses

| Pemeriksaan | Hasil |
| --- | --- |
| `GET /incidents` tanpa SigV4 | HTTP `403` |
| `/aws/lambda/ossa-list-incidents` | Enam log `REPORT` terbaca pada sampel. Durasi invokasi yang ditampilkan `389.34 ms`. |
| `/aws/lambda/ossa-track-c-web-demo` | Enam log `REPORT` terbaca pada sampel. Durasi invokasi yang ditampilkan `1.72 ms`. |

## Failure dan recovery

1. `POST /incidents` mengembalikan `201` untuk insiden uji `3a942354-e7af-4893-a839-01209724d236`.
2. `PATCH` dari `new` langsung ke `resolved` ditolak dengan `409`. `GET` mengonfirmasi status tetap `new`.
3. `PATCH` ke `investigating` berhasil dengan `200`. `GET` mengembalikan insiden dan status yang baru.

Skenario ini menguji penolakan transisi status dan pemulihan alur dengan permintaan yang valid.

## Persistensi pada lingkungan Lambda baru

| Pemeriksaan | Sebelum | Setelah inisialisasi |
| --- | --- | --- |
| Target invokasi | Function URL versi `$LATEST` | Invoke langsung versi `1` yang baru dipublikasikan |
| ID | `3a942354-e7af-4893-a839-01209724d236` | ID sama |
| Status | `investigating` | `investigating` |
| SHA-256 objek S3 | `503772effcf014f674032aa70c39bd74463e7c05ed1d8bbdbdab2a71ac3cc74e` | SHA-256 sama |

Respons AWS mengonfirmasi `ExecutedVersion: 1` dengan `Init Duration: 91.49 ms`. Seluruh objek yang dikembalikan handler sama sebelum dan sesudah inisialisasi. Uji memakai bucket S3 yang sama sepanjang proses. Setelah verifikasi, `DELETE` mengembalikan `204` dan `GET` mengonfirmasi ID uji telah hilang.

## Deploy ulang dan verifikasi pada 3 Desember 2026

Lab baru di `us-east-1` menggunakan distribusi CloudFront `E2TX0K38U7Z8SI`. Endpoint `https://d2phg6ucdt1id3.cloudfront.net` terverifikasi pada sesi tersebut. Alamat bergantung pada siklus hidup sandbox.

| Pemeriksaan | Hasil |
| --- | --- |
| CloudFront | `Deployed`, HTTP dialihkan ke HTTPS dengan `301` |
| Beranda, portal pelapor, dan portal IT | Ketiga halaman merespons `200` lewat HTTPS |
| AWS IAM dan akses aplikasi | Function URL API tanpa SigV4 `403`, API gateway tanpa sesi `401`, pelapor tidak dapat membaca antrean atau mengubah triase `403` |
| Login dengan akun terpisah | Pelapor Finance dan tim IT masing-masing mendapat `200` saat login dan pembacaan sesi |
| CRUD dari endpoint CloudFront | Create `201`, Read `200`, Update `200`, Delete `204`. Kedua data contoh tetap tersedia setelah penghapusan |
| Recovery | Transisi `new → resolved` mengembalikan `409`. Percobaan ulang `new → investigating` berhasil dengan `200` |
| S3 dan CloudWatch | Keempat pengaturan S3 Block Public Access aktif. Log `REPORT` terambil untuk kedua fungsi |
| Tes lokal | `python -m unittest discover -s tests -v`. Sepuluh tes lulus |

Uji persistensi memakai laporan fiktif terpisah dengan ID `ac689551-a3dd-4102-a449-12d9d6ed78de`. Lambda versi `2` mengembalikan `ExecutedVersion=2` dan `Init Duration: 79.30 ms`. Laporan tetap berstatus `investigating`, objek dari API identik, dan SHA-256 objek S3 sebelum dan sesudah inisialisasi sama, yaitu `d23d777c01bca128e9351828a67224df147a1eb770534ea5ae26da226284519d`. Penghapusan laporan uji menghasilkan `204` dan pembacaan ulang mengonfirmasi ID itu sudah hilang.

CloudWatch pada lab ini mencatat invokasi contoh berdurasi `7416.70 ms` untuk API dan `9.72 ms` untuk gateway. Angka tersebut berasal dari dua invokasi contoh yang berbeda.

- [Konfigurasi AWS di CloudShell](04-week14-aws-resources.jpg)
- [Portal HTTPS pada sesi baru](05-week14-live-portal.jpg)
- [Output uji persistensi ulang](06-week14-persistence.jpg)
- [Laporan dari rekaman browser tersimpan di S3 pada 2 Desember](07-week14-s3-record.jpg)



## Security dan observability pada lab aktif

Verifikasi ulang pada 3 Desember 2026 di `us-east-1`, untuk sesi yang memakai URL `https://d1db9oqthn4s94.cloudfront.net`.

| Pemeriksaan | Hasil |
| --- | --- |
| Execution role | Kedua fungsi memakai `LabRole`. Trust policy role mengizinkan `lambda.amazonaws.com`. |
| Function URL API inti | `AWS_IAM`. `GET /incidents` dengan SigV4 menghasilkan `200` dan dua laporan contoh. Permintaan tanpa tanda tangan menghasilkan `403`. |
| Akses dari web | Function URL gateway memakai `NONE` untuk melayani halaman login. Izin publik `lambda:InvokeFunction` dibatasi oleh `lambda:InvokedViaFunctionUrl`. `GET /api/incidents` tanpa sesi lewat CloudFront menghasilkan `401`. Uji sebelumnya pada sesi ini mengonfirmasi pelapor mendapat `403` saat membaca antrean atau mengubah triase. |
| S3 | Keempat pengaturan Block Public Access bernilai `true`. |
| Security group | Kedua fungsi berjalan tanpa konfigurasi VPC proyek. |
| CloudWatch API | Log `REPORT` pada 08.01.05 WIB menunjukkan durasi `459.02 ms`. Sepuluh record `REPORT` terambil pada sampel. |
| CloudWatch gateway | Log `REPORT` pada 08.04.57 WIB menunjukkan durasi `29.35 ms`. Dua puluh delapan record `REPORT` terambil pada sampel. |

**Batasan IAM sandbox.** Panduan AWS Academy Cloud Foundations menyediakan akses IAM baca-saja dan mengarahkan pengguna Lambda untuk memilih `LabRole` yang sudah tersedia. Pengecualiannya adalah pembuatan service-linked role. `LabRole` mencakup kebijakan lab serta kebijakan terkelola untuk SSM dan ECR. Pemisahan execution role per fungsi memerlukan akun dengan izin mengelola role IAM. Dalam akun tersebut, gateway memerlukan izin untuk memanggil API inti dan menulis log. API inti memerlukan izin menulis log, membaca daftar bucket OSSA, dan mengelola objek di prefix `incidents/`.
