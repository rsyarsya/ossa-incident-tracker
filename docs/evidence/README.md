# Bukti pengujian OSSA

Pengujian memakai data fiktif di AWS Academy Cloud Foundations, region `us-east-1`. Portal Track C terintegrasi dengan Track A pada pengujian tugas. Track B memakai sesi lab dan database tersendiri.

| Track | Bukti akhir | Tanggal |
| --- | --- | --- |
| **C · Portal dan API insiden** | [CRUD, akses peran, lampiran, SNS, dan audit](final-track-c.md) | 3 Desember 2026 |
| **A · Tugas dan riwayat** | [Integrasi portal IT, persistensi, dan pemulihan](track-a/README.md) | 4 Desember 2026 |
| **B · Incident API dan Reporting** | [B1–B4, distribusi image lewat S3, dan pemulihan di EC2](track-b/README.md) | 4–5 Desember 2026 |

[Diagram AWS final](../diagrams/ossa-final-aws-architecture.png) · [Bukti Week 14 Track C](week14-track-c.md)

## Demo awal Track C

Demo dijalankan pada 26 November 2026 di sandbox AWS Academy Cloud Foundations, region `us-east-1`. Fungsi `ossa-list-incidents` membaca dua objek JSON yang berisi data fiktif.

| Pemeriksaan | Hasil | Bukti |
| --- | --- | --- |
| Objek contoh di Amazon S3 | Dua file JSON tersedia di `ossa-incidents-482731/incidents/` | [Daftar objek S3](01-s3-objects.png) |
| Pemanggilan dari tab Test AWS Lambda | Eksekusi berhasil, handler mengembalikan `statusCode: 200` dan dua ID | [Respons Lambda](02-lambda-test-200.png) |
| `GET /incidents` melalui Function URL `AWS_IAM` | HTTP 200 dengan SigV4, HTTP 403 tanpa tanda tangan | [Hasil pengujian CloudShell](03-function-url-auth.png) |

Kedua ID yang muncul pada respons sama dengan ID pada nama objek dan berkas contoh di repo.

- `00000000-0000-4000-8000-000000000001`
- `00000000-0000-4000-8000-000000000002`

Tangkapan layar dipotong untuk menampilkan bagian yang mendukung hasil uji dan mengeluarkan identitas sesi, nomor akun, serta alamat Function URL.

## Uji CRUD

Pada 2 Desember 2026, skrip dari [panduan deployment](../deployment.md) dijalankan dari CloudShell di sandbox `us-east-1`. Permintaan yang ditandatangani melewati Function URL `AWS_IAM` dan Lambda memakai `LabRole` untuk mengakses bucket privat.

```text
GET 200
POST 201
PATCH 200
GET 200
DELETE 204
GET 200
GET anonim 403
Uji CRUD lulus.
```

Kedua insiden contoh terdeteksi pada awal uji. `GET` setelah `PATCH` menunjukkan insiden fiktif berstatus `investigating`. Setelah `DELETE`, isi daftar kembali sama dengan sebelum uji.

## Uji browser dengan login

Pada 2 Desember 2026, halaman `ossa-track-c-web-demo` dibuka lewat HTTPS. Halaman meneruskan operasi insiden ke Function URL Track C dengan SigV4.

1. Login dengan kode demo menampilkan dua insiden contoh.
2. Formulir **Lapor insiden** membuat insiden fiktif dan menampilkannya di daftar.
3. **Mulai selidiki** mengubah status ke `investigating`. Status terbaca kembali setelah halaman dimuat ulang.
4. **Hapus** menghilangkan insiden uji. Kedua insiden contoh tetap tampil.
5. **Keluar** menampilkan kembali formulir login.

### Portal pelapor dan tim IT

Pada 2 Desember 2026, akun `finance-demo` mengirim satu laporan dari `/lapor` dan menerima nomor referensi. Di sesi browser terpisah, akun `it-demo` membuka `/tim-it` dan melihat laporan dengan referensi yang sama serta identitas pelapor. Akun IT menyimpan status `investigating`, tingkat keparahan `high`, dan penanggung jawab. Ketiga nilai terbaca setelah halaman dimuat ulang. Setelah laporan uji dihapus, dua insiden contoh kembali tampil sebagai isi antrean.

Keempat akun demo berhasil masuk di portal masing-masing. Login di portal yang salah mendapat `401`. Permintaan pelapor untuk membaca antrean dan permintaan akun IT untuk membuat laporan mendapat `403`.

### Akses melalui CloudFront

CloudFront mengalihkan `http://` ke `https://` dengan `301`. Halaman HTTPS mengembalikan `200` dan permintaan anonim ke API insiden mengembalikan `401`. Uji browser memakai dua sesi untuk mengirim laporan dari portal pelapor dan mencocokkan nomor referensinya di portal tim IT. Pada uji lanjutan, tim IT memperbarui status, tingkat keparahan, dan penanggung jawab pada nomor referensi uji yang sama. Perubahan terbaca setelah halaman dimuat ulang. Penghapusan berdasarkan nomor referensi tersebut menghilangkan laporan uji dan kedua insiden contoh masih tampil.
