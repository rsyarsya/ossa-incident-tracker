# Track B · B1 lokal

Pada 4 Desember 2026, container FastAPI membaca dan menulis ke MySQL 8.4 di jaringan Docker Compose lokal. `GET /incidents` dan `SELECT id FROM incidents ORDER BY id` mengembalikan dua UUID yang sama dengan data fiktif di [samples](../../../samples/). Pemeriksa juga mencocokkan semua field pada kedua sampel.

| Pengujian | Hasil |
| --- | --- |
| Membangun image `ossa-incident-api:b1` | [Log build Docker](B1-build.log) |
| Membuat, membaca, mengubah, dan menghapus insiden uji | HTTP 201, 200, 200, dan 204. [Log pengujian HTTP dan SQL](B1-contract.log) |
| Melewati atau membalik urutan status | HTTP 409. Setelah perubahan ditolak, data awal tetap terbaca. |
| Input salah dan ID yang sudah dihapus | HTTP 400 untuk input salah, 404 untuk PATCH dan DELETE sesudah penghapusan. |

## Mengulang B1

Gunakan Docker Engine dengan Compose v2 dan Python 3. Dari root repo, tentukan `OSSA_B1_DB_PASSWORD` di shell yang sama. Simpan nilainya secara lokal untuk menjalankan ulang database dengan volume yang sama. Contoh untuk volume baru di PowerShell:

```powershell
$env:OSSA_B1_DB_PASSWORD = python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Di Bash atau WSL:

```sh
export OSSA_B1_DB_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

1. Bangun image dan nyalakan database.

   ```sh
   docker compose -f track_b/compose.yaml build api
   docker compose -f track_b/compose.yaml up -d --wait db
   ```

2. Buat tabel `incidents`, isi sampel yang belum ada, lalu nyalakan API. Seed bisa diulang dan mempertahankan perubahan pada baris yang sudah ada.

   ```sh
   docker compose -f track_b/compose.yaml run --rm api python -m track_b.seed
   docker compose -f track_b/compose.yaml up -d --wait api
   ```

3. Jalankan pemeriksaan. Gunakan `python3` jika itu nama interpreter di sistem Anda. Pemeriksaan mengharapkan kedua sampel dalam kondisi awal pada database uji B1. Ia membuat dan menghapus satu kasus fiktif baru, lalu membandingkan ID dari HTTP dan klien MySQL.

   ```sh
   python track_b/verify_b1.py
   ```

   Hasil lulus menampilkan dua ID yang cocok dan `OK`. API tersedia di `http://127.0.0.1:8011/incidents`. MySQL hanya tersedia di jaringan internal Compose.

4. Hentikan container sesudah demo. Perintah ini menyimpan volume data.

   ```sh
   docker compose -f track_b/compose.yaml down
   ```

## Track B2 di AWS Academy

Pada 4 Desember 2026, container FastAPI yang dibangun di EC2 mengembalikan HTTP `200` untuk `GET /incidents`. Kedua ID sama dengan hasil SQL dari RDS MySQL 8.4.9 privat. Klien MySQL memverifikasi sertifikat dan nama host RDS serta melaporkan cipher `TLS_AES_256_GCM_SHA384`. Security group RDS mengizinkan TCP 3306 hanya dari security group EC2. [Log pengujian AWS](B2-aws.log)

Registry ECR privat di `us-east-1` berisi nol repositori. Identitas lab `voclabs` bisa meminta token ECR. Saat mencoba membuat `ossa-track-b-incident-api`, AWS mengembalikan `AccessDeniedException` karena tidak ada kebijakan IAM berbasis identitas yang mengizinkan `ecr:CreateRepository`. Uji push dan pull berdasarkan digest masih memerlukan repositori privat dengan izin push untuk pembuat rilis dan pull untuk role EC2. [Keluaran AWS yang disanitasi](B2-aws.log) · [Panduan deployment Track B2](../../track-b-deployment.md)

Pada 5 Desember 2026, EC2 mengunduh arsip rilis `9b6e554` dari bucket S3 privat dengan `LabRole`. SHA-256 arsip dan ID image Docker cocok setelah `docker load`. S3 mengaktifkan keempat pengaturan Public Access Block dan menyimpan objek dengan SSE-S3. API dan query SQL lewat TLS mengembalikan kedua UUID yang sama dari RDS terenkripsi pada dua subnet privat. Registry ECR masih berisi nol repositori privat dan `ecr:CreateRepository` kembali ditolak. [Log distribusi S3 dan verifikasi RDS](B2-s3-distribution.log)

## Track B3 · Triage Reporting lokal

Triage Reporting berjalan sebagai service kedua di Docker Compose. Endpoint `GET /reports/triage` membaca `GET /incidents` melalui jaringan Docker dan menghitung ulang kasus `new` serta `investigating` setiap kali diminta. Respons memuat `totalOpen` dan `bySeverity` dengan empat kategori termasuk `unassessed`. Service berjalan pada `127.0.0.1:8012` dan Incident API pada `127.0.0.1:8011`. [Log pengujian kedua container](B3-contract.log)

| Tahap kasus Finance | `unassessed` | `low` | `medium` | `high` | `totalOpen` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dua sampel berstatus `new` | 2 | 0 | 0 | 0 | 2 |
| Finance menjadi `investigating/high` | 1 | 0 | 0 | 1 | 2 |
| Finance menjadi `resolved/high` | 1 | 0 | 0 | 0 | 1 |

### Mengulang B3

Setel `OSSA_B1_DB_PASSWORD` seperti pada B1. Gunakan nama proyek Compose baru dan pastikan port lokal 8011 dan 8012 tersedia. Jalankan dari root checkout.

```sh
docker compose -p ossa-b3-demo -f track_b/compose.yaml build api reporting
docker compose -p ossa-b3-demo -f track_b/compose.yaml up -d --wait db
docker compose -p ossa-b3-demo -f track_b/compose.yaml run --rm api python -m track_b.seed
docker compose -p ossa-b3-demo -f track_b/compose.yaml up -d --wait api reporting
python -m track_b.verify_b3
```

Pemeriksa mengubah status sampel Finance menjadi `resolved`. Untuk mengulang dari data awal, hentikan proyek Compose yang dipakai lalu gunakan nama proyek baru agar MySQL mendapat volume baru.

```sh
docker compose -p ossa-b3-demo -f track_b/compose.yaml down
```

## Track B4 · Persistensi dan pemulihan

Jalankan pemeriksa dari root checkout setelah proyek demo B3 berjalan. Pemeriksa membuat satu insiden fiktif, mengubah statusnya menjadi `investigating/high`, lalu menghentikan dan membuat ulang container Incident API. Ia membandingkan seluruh data insiden dan hitungan triase sebelum dan sesudah pembuatan ulang, memeriksa ID container dan image, serta menghapus insiden uji. [Log pemulihan Docker Compose](B4-recovery.log)

```sh
python -m track_b.verify_b4 --project ossa-b3-demo
```

Pemeriksaan lokal lulus ketika Reporting memberi HTTP `503` selama API berhenti, kembali ke HTTP `200` setelah API pulih, dan mengembalikan hitungan yang sama dengan tahap sebelum gangguan. Compose menjalankan API dari image yang sudah tersedia. Untuk memakai image dari ECR di Compose, tarik image berdasarkan digest, setel `OSSA_INCIDENT_IMAGE` ke referensi `repository@sha256:…`, lalu jalankan service API dengan `--no-build` dan gunakan nilai yang sama pada saat pengujian.

Pada 4 Desember 2026, skenario yang sama lulus di EC2 dengan RDS MySQL privat. ID container API berubah dan ID image tetap sama. Reporting memberi `503` selama API berhenti, lalu kembali ke `200` dengan hitungan yang sama. Query SQL lewat TLS mengembalikan ID sampel yang sama sebelum dan sesudah pengujian. Image Incident API pada pengujian ini dibangun di EC2 karena sesi lab berisi nol repository ECR privat. Verifikasi asal image berdasarkan digest ECR masih terbuka. [Log pemulihan EC2](B4-ec2-recovery.log) · [Panduan deployment](../../track-b-deployment.md#uji-pemulihan-b4-di-ec2)

Pada 5 Desember 2026, uji B4 diulang dengan image yang dimuat dari S3. Container API dibuat ulang dengan ID container baru dan ID image yang sama. Reporting merespons `200 → 503 → 200`. Ketiga insiden dan hitungan triase sama sebelum dan sesudah pemulihan. Setelah probe fiktif dihapus, API dan SQL via TLS kembali menampilkan kedua UUID sampel. [Log pemulihan dari image S3](B4-s3-ec2-recovery.log)

Uji ulang EC2 pada 5 Desember 2026 pukul 10.08 WIB memverifikasi bahwa bootstrap ulang menjaga berkas CA RDS dan nama jaringan yang salah ditolak sebelum container API dihentikan. Dengan jaringan yang benar, B4 kembali lulus dari image S3 yang sama. Seluruh 36 tes lokal lulus dengan fixture MySQL TLS, termasuk dua tes regresi pemulihan.
