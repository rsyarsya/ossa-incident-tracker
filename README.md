<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/ossa-wordmark-dark.png">
    <img src="docs/brand/ossa-wordmark.png" alt="OSSA" width="280">
  </picture>
</p>

<h1 align="center">Corporate Security Incident Tracker</h1>

<p align="center">Proyek Komputasi Awan Week 14 di AWS Academy</p>

<p align="center">
  <a href="#arsitektur">Arsitektur</a>&emsp;
  <a href="#bukti-pengujian-aws">Bukti AWS</a>&emsp;
  <a href="#kontrak-api">Kontrak API</a>&emsp;
  <a href="#menjalankan-tes">Tes lokal</a>&emsp;
  <a href="docs/deployment.md">Panduan deployment</a>
</p>

OSSA dirancang untuk membantu tim keamanan mencatat dan menindaklanjuti insiden lintas departemen. Pelapor masuk dengan akun sendiri, mengisi laporan, lalu memilih kategori. Aplikasi menetapkan departemen dari akun pelapor. Analis menggunakan laporan tersebut untuk menetapkan tingkat keparahan, penanggung jawab, dan status kasus.

Demo **Track C** memverifikasi pembuatan, pembacaan, perubahan status, dan penghapusan insiden fiktif melalui AWS Lambda dan Amazon S3 di sandbox AWS Academy Cloud Foundations.

## Arsitektur

CloudFront menyediakan endpoint HTTPS dan meneruskan permintaan ke Lambda gateway web `ossa-track-c-web-demo`. Gateway menampilkan portal `/lapor` dan `/tim-it`, memeriksa sesi dan peran akun, lalu menandatangani panggilan API dengan SigV4. REST API berjalan pada Lambda `ossa-list-incidents` dengan Function URL `AWS_IAM`.

Kedua Lambda berjalan di `us-east-1` dan memakai `LabRole` dari sandbox. Lambda API menyimpan satu objek JSON per insiden pada prefix `incidents/` di bucket S3 privat. CloudWatch Logs mencatat invokasi kedua fungsi. Pengujian dari CloudShell dapat langsung memanggil Function URL API dengan SigV4.

Diagram berikut menunjukkan arsitektur rilis final, termasuk akses lampiran, SNS, dan audit objek.

[![Arsitektur serverless Track C dan hubungan IAM pada OSSA](docs/diagrams/track-c-final.png)](docs/diagrams/track-c-final.png)

## Bukti pengujian AWS

Demo awal dijalankan pada **26 November 2026**. Kedua ID pada respons cocok dengan nama file dan isi data contoh di repo. Uji CRUD berikutnya juga lulus dari CloudShell. [Hasil uji CRUD](docs/evidence/README.md#uji-crud)

| Pemeriksaan | Hasil | Tangkapan layar |
| --- | --- | --- |
| Objek Amazon S3 | Dua file JSON tersedia di `incidents/` | [Daftar objek](docs/evidence/01-s3-objects.png) |
| Tes fungsi Lambda | Handler mengembalikan status `200` dan kedua ID | [Respons Lambda](docs/evidence/02-lambda-test-200.png) |
| Akses melalui Function URL | HTTP `200` dengan SigV4 dan HTTP `403` tanpa tanda tangan | [Output CloudShell](docs/evidence/03-function-url-auth.png) |

[Ringkasan bukti pengujian](docs/evidence/README.md) · [Bukti Week 14 dan hasil deploy ulang](docs/evidence/week14-track-c.md)

## Lampiran screenshot

Pelapor dapat melampirkan satu PNG atau JPEG hingga 5 MB. Browser mengunggah langsung ke S3 privat dengan izin sementara. Lambda memvalidasi dan mengolah gambar, lalu akun IT dapat meminta preview berumur pendek. Percobaan ulang upload memakai nomor laporan yang sama. [Bukti rilis final](docs/evidence/final-track-c.md)

## Kontrak API

| Endpoint | Fungsi | HTTP sukses | Status |
| --- | --- | --- | --- |
| `GET /incidents` | Mengembalikan daftar insiden dalam array `items` | `200` | Teruji di AWS Academy |
| `POST /incidents` | Membuat laporan insiden | `201` | Teruji di AWS Academy |
| `PATCH /incidents/{id}` | Memperbarui triase insiden | `200` | Teruji di AWS Academy |
| `DELETE /incidents/{id}` | Menghapus insiden uji | `204` | Teruji di AWS Academy |

`POST` menerima `title`, `description`, `department`, dan `category`. `PATCH` menerima `severity`, `assignee`, atau `status`. Urutan status adalah `new`, `investigating`, lalu `resolved`. `POST` dan `PATCH` mengembalikan objek insiden, termasuk ID-nya.

## Menjalankan tes

Jalankan perintah ini dari root repo dengan Python 3.11 atau lebih baru.

```bash
python -m unittest discover -s tests -v
```

Tes memakai dua insiden fiktif dan tiruan klien S3. Untuk mengulang demo di sandbox AWS Academy, ikuti [panduan deployment](docs/deployment.md).

Untuk menjalankan Incident API Track B secara lokal dengan Docker dan MySQL, gunakan [panduan dan bukti B1](docs/evidence/track-b/README.md).

## Struktur repositori

| Lokasi | Isi |
| --- | --- |
| [`handler.py`](handler.py) | Handler Lambda untuk API insiden |
| [`demo_web/`](demo_web/) | Gateway autentikasi dan frontend portal pelapor serta tim IT |
| [`samples/`](samples/) | Dua berkas JSON dengan data insiden fiktif |
| [`tests/`](tests/) | Pengujian lokal handler |
| [`docs/deployment.md`](docs/deployment.md) | Konfigurasi Lambda, S3, dan langkah uji dari CloudShell |

## Siklus hidup sandbox

Sandbox AWS Academy Cloud Foundations menghapus resource saat sesi berakhir. Simpan bukti di luar lab sebelum mengakhiri sesi. URL CloudFront dapat berubah saat deploy ulang. Gunakan alamat dari distribusi pada sesi yang sedang aktif.
