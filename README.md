<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/ossa-wordmark-dark.png">
    <img src="docs/brand/ossa-wordmark.png" alt="OSSA" width="280">
  </picture>
</p>

# OSSA — Corporate Security Incident Tracker

Proyek Komputasi Awan di AWS Academy Cloud Foundations. OSSA membantu pelapor mengirim insiden keamanan dan membantu tim IT melakukan triase, menindaklanjuti tugas, serta meninjau riwayat perubahan. Implementasi Track A, B, dan C telah diuji dalam sesi AWS Academy di `us-east-1` hingga 5 Desember 2026.

[Arsitektur](#arsitektur-aws) · [Bukti pengujian](#bukti-pengujian-aws) · [Menjalankan proyek](#menjalankan-proyek) · [Struktur repositori](#struktur-repositori)

## Alur penggunaan

1. Pelapor masuk ke `/lapor` dan mengirim laporan. Portal menentukan departemen dari akun pelapor dan memberikan nomor referensi. Pelapor dapat menyertakan satu lampiran PNG atau JPEG hingga 5 MB.
2. Tim IT membuka antrean di `/tim-it`, meninjau lampiran, lalu menetapkan tingkat keparahan, penanggung jawab, dan status insiden. Status bergerak dari `new` ke `investigating`, lalu `resolved`.
3. Tim IT membuat tugas tindak lanjut dan melihat riwayat statusnya. Insiden dengan tugas terbuka belum bisa ditutup. Tindakan **Hapus** pada tugas memindahkannya ke **Arsip** dan mempertahankan detail serta riwayat. Untuk tugas duplikat yang masih terbuka, petugas mengisi alasan pembatalan sebelum mengarsipkannya.

## Arsitektur AWS

[![Diagram arsitektur final OSSA di AWS untuk Track A, B, dan C](docs/diagrams/ossa-final-aws-architecture.png)](docs/diagrams/ossa-final-aws-architecture.png)

| Track | Implementasi yang diuji |
| --- | --- |
| **C · Portal dan API insiden** | CloudFront meneruskan HTTPS ke Lambda gateway. Gateway memeriksa sesi dan peran, lalu memanggil Function URL API insiden dengan SigV4 dan `AWS_IAM`. API menyimpan data insiden di S3 privat. Browser memakai akses sementara untuk upload dan preview IT. Gateway memvalidasi dan mengodekan ulang gambar, S3 mengirim event `ready/` ke SNS, CloudTrail mencatat aktivitas objek lampiran, dan CloudWatch menampung log Lambda. |
| **A · Tugas, Arsip, dan riwayat** | Gateway Track C memanggil Lambda bridge melalui invokasi bertanda tangan. Bridge mengakses API tugas di IP privat EC2 melalui TCP 8000. API menyimpan tugas dan riwayat di RDS MySQL privat dengan TLS. Security group EC2 hanya menerima port aplikasi dari SG bridge, dan SG RDS hanya menerima TCP 3306 dari SG EC2. |
| **B · Incident API dan Triage Reporting** | Dua container Docker berjalan di satu EC2 pada sesi lab terpisah. Reporting mengambil insiden dari FastAPI melalui Docker bridge dan menghitung kasus terbuka per tingkat keparahan. FastAPI mengakses RDS MySQL privat melalui TLS. EC2 mengunduh image dari S3 privat, memverifikasi SHA-256, lalu menjalankan `docker load`. |

## Bukti pengujian AWS

| Track | Hasil yang dibuktikan | Bukti |
| --- | --- | --- |
| **C** | CRUD lewat portal, akses berdasarkan peran, upload dan preview lampiran, event SNS, serta audit objek S3. | [Rilis final Track C](docs/evidence/final-track-c.md) |
| **A** | Integrasi di portal IT, Arsip dan riwayat status, penolakan penutupan saat masih ada tugas terbuka, serta data tetap tersedia setelah reboot EC2 dan pemulihan koneksi RDS. | [Bukti A1–A4](docs/evidence/track-a/README.md) |
| **B** | Hasil API cocok dengan query SQL di RDS. Saat container API dihentikan dan dibuat ulang, respons Reporting berubah dari `200` ke `503` lalu kembali `200`, dengan data dan hasil triase tetap sama setelah pulih. | [Bukti B1–B4](docs/evidence/track-b/README.md) · [Log pemulihan di EC2](docs/evidence/track-b/B4-s3-ec2-recovery.log) |

**Batas izin AWS Academy.** AWS menolak `ecr:CreateRepository` karena kebijakan IAM berbasis identitas pada role lab tidak mengizinkan aksi tersebut. Uji distribusi Track B menggunakan arsip image di S3 privat dan memverifikasi checksum serta ID image setelah `docker load`. Verifikasi push dan pull berdasarkan digest ECR masih memerlukan repositori privat dengan izin yang sesuai. [Log penolakan ECR](docs/evidence/track-b/B2-aws.log#L4-L9) · [Log distribusi S3](docs/evidence/track-b/B2-s3-distribution.log)

[Indeks bukti lengkap dan pengujian awal](docs/evidence/README.md)

## Menjalankan proyek

| Tujuan | Panduan |
| --- | --- |
| Menjalankan Incident API dan Reporting secara lokal dengan Docker Compose dan MySQL | [Track B · Demo lokal](docs/evidence/track-b/README.md#mengulang-b3) |
| Menyiapkan portal, API insiden, dan lampiran di AWS Academy | [Deployment Track C](docs/deployment.md) |
| Mengaktifkan tugas dan Arsip di portal IT | [Deployment Track A](docs/track-a-deployment.md) |
| Menjalankan container, RDS, dan verifikasi pemulihan di EC2 | [Deployment Track B](docs/track-b-deployment.md) |

Untuk tes lokal, jalankan dari root repo dengan Python 3.12 dalam virtual environment. Tes MySQL Track A berjalan ketika `OSSA_TEST_MYSQL=1` dan database uji sudah disiapkan sesuai panduan deployment.

```sh
python -m pip install -r track_a/requirements.txt Pillow==12.2.0
python -m unittest discover -s tests -v
```

Resource AWS Academy mengikuti masa berlaku sesi lab. Setelah deploy ulang, gunakan URL CloudFront dari distribusi pada sesi yang aktif.

## Kontrak inti API insiden

| Endpoint Track C | Hasil |
| --- | --- |
| `GET /incidents` | `200` dengan daftar insiden di `items` |
| `POST /incidents` | `201` dengan objek insiden baru |
| `GET /incidents/{id}` | `200` dengan detail insiden |
| `PATCH /incidents/{id}` | `200` dengan hasil perubahan triase atau status |
| `DELETE /incidents/{id}` | `204` setelah penghapusan yang diizinkan |

`POST` menerima `title`, `description`, `department`, dan `category`. `PATCH` menerima `severity`, `assignee`, atau `status`. Saat integrasi Track A aktif, gunakan portal IT untuk penutupan dan penghapusan insiden agar aturan tugas tetap berlaku. [Uji API](docs/deployment.md) · [Bukti kontrol penutupan](docs/evidence/track-a/aws-2026-12-04/A3-direct-guard.txt)

## Struktur repositori

| Lokasi | Isi |
| --- | --- |
| [`handler.py`](handler.py) dan [`demo_web/`](demo_web/) | API insiden Lambda dan portal pelapor serta tim IT |
| [`track_a/`](track_a/) | API tugas, bridge Lambda, migrasi MySQL, dan skrip deployment |
| [`track_b/`](track_b/) | FastAPI, Triage Reporting, Docker Compose, dan skrip verifikasi |
| [`scripts/`](scripts/) | Skrip pembuatan paket deployment portal dan Track A |
| [`tests/`](tests/) dan [`samples/`](samples/) | Pengujian regresi dan data insiden fiktif |
| [`docs/`](docs/) | Diagram, panduan deployment, dan bukti pengujian |
