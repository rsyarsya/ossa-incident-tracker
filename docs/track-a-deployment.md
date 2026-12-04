# Deployment OSSA Track A

## Checkpoint 1 — EC2 ke RDS privat

1. Verifikasi akun di Learner Lab dengan `aws sts get-caller-identity`. Gunakan region `us-east-1` dan beri tag `Project=ossa-track-a` pada resource demo.
2. Siapkan satu EC2 Amazon Linux 2023 `t3.micro` dengan `LabInstanceProfile` dan IMDSv2. Pakai Systems Manager untuk akses administratif. EC2 perlu jalur keluar untuk instalasi paket dan endpoint AWS. Port aplikasi dan SSH tidak memerlukan inbound publik.
3. Pada VPC yang sama, tempatkan DB subnet group di dua subnet privat pada AZ berbeda. Gunakan RDS MySQL 8.4 `db.t3.micro`, Single-AZ, 20 GiB General Purpose SSD, dan enkripsi storage. Setel `Publicly accessible` ke `No` dan Enhanced Monitoring ke nonaktif. Atur inbound TCP 3306 pada security group RDS dengan sumber security group EC2. Buat database `ossa_track_a` dan akun migrasi `ossamigrate`. Simpan kata sandi MySQL 8.4 dengan panjang maksimal 41 karakter di luar repo.
4. Kirim folder `track_a/` ke EC2 melalui jalur administratif. Dari direktori yang memuatnya, jalankan perintah berikut. Simpan kata sandi migrasi di file sementara berizin 0600, jauh dari bukti assessment.

   ```bash
   sudo bash track_a/deploy/install.sh "$RDS_ENDPOINT" < /path/to/db-admin-password
   ```

   Installer memakai akun migrasi untuk membuat tabel uji, menyediakan akun runtime dengan izin SELECT dan INSERT pada tabel tersebut, dan menulis konfigurasi service yang hanya bisa dibaca root. Hapus salinan sementara kata sandi migrasi dari host setelah bootstrap.

5. Jalankan verifikasi dari EC2. Skrip merekam ID uji, mengecek pergantian PID service, membandingkan hasil HTTP setelah restart dengan query SQL independen, dan mengecek cipher TLS.

   ```bash
   sudo bash -c 'cd /opt/ossa-track-a && set -a && . /etc/ossa-track-a/runtime.env && .venv/bin/python -m track_a.deploy.verify_probe' | tee A1-write-restart-read.txt
   ```

6. Simpan bukti konfigurasi RDS dan security group serta file output di luar sesi lab. Setelah checkpoint lulus, nonaktifkan probe dengan mengatur `OSSA_PROBE_ENABLED=0` di `/etc/ossa-track-a/runtime.env`, restart service, lalu verifikasi readiness `200` dan `POST /_probe` menghasilkan `404`.
## Checkpoint 2 — Skema tugas dan uji MySQL

1. Kirim folder `track_a/` dan `tests/test_track_a_tasks.py` ke direktori kerja terpisah di EC2. Muat parameter koneksi runtime dari `/etc/ossa-track-a/runtime.env` dan gunakan akun `ossamigrate` saat menjalankan migrasi. Berikan kata sandi migrasi melalui stdin SSH atau sesi administratif. Simpan hanya di memori selama perintah berjalan.
2. Jalankan `/opt/ossa-track-a/.venv/bin/python -m track_a.deploy.migrate_tasks` dari direktori kerja sebagai akun MySQL migrasi. Migrasi memberi akun runtime hak SELECT, INSERT, UPDATE pada tugas dan SELECT, INSERT pada riwayat.
3. Jalankan tes melalui akun MySQL runtime. Gunakan RDS demo dan set `OSSA_TEST_MYSQL=1`. Tes membuat data fiktif dengan UUID baru dan memeriksa transaksi MySQL. Variabel opsional `OSSA_TEST_EVIDENCE_DIR` menyimpan keluaran siklus tugas dan riwayat ke direktori tersebut.

   ```bash
   sudo bash -c 'set -a && . /etc/ossa-track-a/runtime.env && OSSA_TEST_MYSQL=1 /opt/ossa-track-a/.venv/bin/python -m unittest discover -s tests -p test_track_a_tasks.py -v'
   ```

4. Simpan hasil tes dan JSON yang disanitasi di luar lab. Rute tugas baru aktif saat integrasi menyediakan pemeriksa identitas gateway.

## Checkpoint 3 — Integrasi dengan portal Track C

1. Siapkan arsip EC2 dan paket Lambda dari root repo. `ossa-track-a-ec2.tar.gz` menyertakan kode serta tes checkpoint 2 dan 3. Pakai wheel CPython 3.12 Linux x86-64 sesuai [panduan Track C](deployment.md#lampiran-screenshot-pada-rilis-track-c).

   ```bash
   python3 scripts/package_track_a.py build/track-a
   python3 scripts/package_web.py "$PILLOW_WHEEL" build/track-a/ossa-track-c-web.zip
   ```

2. Tambahkan security group penghubung di VPC Track A. Izinkan inbound TCP 8000 ke security group EC2 hanya dari security group ini. Pertahankan aturan RDS yang menerima TCP 3306 hanya dari security group EC2. Catat IP privat EC2; layanan aplikasi akan diikat hanya ke alamat tersebut.
3. Jalankan migrasi seperti checkpoint 2. Deploy folder `track_a/` yang baru dan instal ulang dependensi dari `track_a/requirements.txt`. Buat dua kunci acak independen. Setel konfigurasi EC2 yang hanya bisa dibaca root dengan `OSSA_TRACK_A_INTEGRATED=1`, `OSSA_TRACK_A_GATEWAY_KEY`, `OSSA_TRACK_A_INCIDENT_KEY`, `OSSA_API_URL` ke Function URL Track C, `OSSA_PROBE_ENABLED=0`, dan `OSSA_BIND=<IP privat EC2>:8000`. Restart service. Gunakan akun migrasi untuk perubahan skema dan akun runtime untuk menjalankan service.
4. Deploy ZIP `ossa-track-a-bridge.zip` sebagai Lambda Python 3.12 dengan handler `track_a.bridge.handler`, role `LabRole`, dan timeout 15 detik. Pasang VPC, subnet privat, serta security group penghubung. Setel `OSSA_TRACK_A_ADDRESS` ke IP privat EC2. Biarkan Function URL penghubung kosong.

   ```bash
   python3 -m track_a.deploy.verify_bridge ossa-track-a-bridge | tee A3-bridge-readiness.txt
   ```

   Jalankan dari checkout dengan `boto3` dan kunci gateway yang dimuat melalui environment. Skrip memverifikasi bahwa permintaan tanpa tanda tangan ditolak dengan `403`, lalu meminta readiness bertanda tangan yang harus mengembalikan `200` dan `ready`. Jika deployment VPC gagal, simpan pesan izin atau konfigurasi yang ditolak.
5. Simpan paket dan konfigurasi sebelumnya. Pasang ZIP `ossa-track-c-incidents.zip` pada Lambda API Track C. Pertahankan handler `handler.lambda_handler` dan bucket insiden. Pastikan `aws lambda get-function-url-config --function-name "$TRACK_C_API_FUNCTION" --query AuthType --output text` mengembalikan `AWS_IAM`. Tambahkan `OSSA_TRACK_A_INCIDENT_KEY` serta `OSSA_TRACK_A_GUARD=1`. Pastikan `GET /incidents/{id}` berfungsi dan panggilan langsung untuk menutup atau menghapus insiden ditolak. [Autentikasi Lambda Function URL](https://docs.aws.amazon.com/lambda/latest/dg/urls-auth.html)
6. Pasang ZIP gateway, setel timeout gateway 30 detik, tambahkan `OSSA_TRACK_A_BRIDGE` dan `OSSA_TRACK_A_GATEWAY_KEY`. Pertahankan konfigurasi sesi, akun, lampiran, dan CloudFront. Siapkan dua akun IT dan satu pelapor fiktif. Nama tampilan opsional disetel melalui `display_name`; username menjadi cadangan jika kosong.
7. Masuk dari URL CloudFront. Buat insiden sebagai pelapor, triase sebagai IT, dan buat satu tugas. Coba tutup insiden dan simpan bukti penolakannya. Ubah status melalui dua akun, batalkan dengan alasan, arsipkan, muat ulang, lalu buka detail dari Arsip. Tutup insiden secara manual dan simpan hasilnya. Jika harus rollback setelah tugas dibuat, pertahankan guard di API Track C sampai koordinator pulih.

## Checkpoint 4 — Akses, persistensi, dan pemulihan

1. Uji rute tugas dengan pengguna anonim, pelapor, dan IT. Catat status `401`, `403`, dan `200`. Uji mutasi dari Origin asing, ID yang salah, dan identitas pelaku yang dikirim sebagai field. Uji akses jaringan dari sumber tanpa security group yang diizinkan.
2. Simpan daftar aktif serta detail Arsip dalam JSON. Reboot instance EC2 Track A. Tunggu Systems Manager dan readiness kembali tersedia, lalu baca ulang kedua hasil melalui portal. Bandingkan ID, status, penanggung jawab, dan urutan riwayat.
3. Jalankan `sudo systemctl stop ossa-track-a` pada instance demo. Pastikan akses tugas dan aksi penutupan mendapat `503`, sementara pelapor masih dapat membuat insiden. Jalankan `sudo systemctl start ossa-track-a`, cek readiness, dan coba lagi. Ulangi dengan melepas sementara aturan inbound TCP 3306 dari security group EC2 pada RDS demo. Simpan ID dan rincian aturan sebelum uji agar akses bisa segera dipulihkan. Verifikasi bahwa RDS yang sama mengembalikan data lama melalui koneksi baru.
4. Simpan status HTTP, log service, waktu pemulihan, JSON sebelum dan sesudah, serta video demo di luar lab. Gunakan [indeks bukti Track A](evidence/track-a/README.md).

Gunakan pemeriksa HTTP untuk mengambil bukti akses, data sebelum dan sesudah gangguan, serta hasil penutupan manual. Masukkan kata sandi akun demo melalui prompt. Skrip menyimpan status HTTP, ID dan riwayat fiktif, serta waktu UTC.

```bash
python3 -m track_a.deploy.verify_portal setup "$OSSA_WEB_ORIGIN" "$EVIDENCE_DIR" \
  --first-it rina --second-it budi --reporter pelapor
python3 -m track_a.deploy.verify_portal offline "$OSSA_WEB_ORIGIN" "$EVIDENCE_DIR" \
  --first-it rina --reporter pelapor
python3 -m track_a.deploy.verify_portal recovered "$OSSA_WEB_ORIGIN" "$EVIDENCE_DIR" \
  --first-it rina
```

Jalankan `setup` sebelum reboot atau gangguan, `offline` saat jalur aplikasi atau RDS terputus, dan `recovered` setelah tiap pemulihan. Tambahkan `--finish` pada pemeriksaan pemulihan terakhir untuk menyelesaikan tugas aktif, menutup insiden melalui API portal, dan menguji perlindungan penghapusan induk. Rekam video dan periksa tampilan Arsip melalui browser untuk bukti visual.
