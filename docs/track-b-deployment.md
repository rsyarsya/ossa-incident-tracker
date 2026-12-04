# Deployment OSSA Track B2

B2 menjalankan Incident API FastAPI dari image di Amazon ECR privat. Amazon EC2 menarik image menggunakan instance profile dan menjalankan container dengan konfigurasi RDS MySQL privat. [Bukti B1](evidence/track-b/README.md)

## Siapkan AWS Academy

1. Gunakan `us-east-1`. Siapkan satu EC2 Amazon Linux 2023 x86_64 dengan `LabInstanceProfile`, IMDSv2, dan akses administratif melalui Systems Manager. Izinkan trafik keluar untuk AWS API, registri, dan paket. Security group EC2 bisa berjalan tanpa aturan inbound. API di EC2 akan memakai loopback pada port 8011.
2. Buat RDS MySQL 8.4 terenkripsi di VPC yang sama. Gunakan subnet group dengan dua subnet privat pada AZ berbeda, akses publik nonaktif, dan satu aturan inbound TCP 3306 dari security group EC2. Pilih `ossa_track_b` sebagai database awal dan `ossamigrate` sebagai pengguna migrasi. Gunakan database tersendiri untuk pengujian Track B.
3. Pastikan repository ECR privat `ossa-track-b-incident-api` tersedia. Pembuat rilis membutuhkan izin push ke repository. Role EC2 membutuhkan `ecr:GetAuthorizationToken` dan izin pada repository untuk `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, serta `ecr:BatchCheckLayerAvailability`. [Izin push image](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html) · [Cara pull image ECR](https://docs.aws.amazon.com/AmazonECR/latest/userguide/docker-pull-ecr-image.html)

## Publikasikan image ke ECR

Dari root checkout di mesin build dengan AWS CLI dan Docker, gunakan tag unik untuk setiap build. Dalam contoh ini, repository berada di akun yang sama dengan pembuat rilis.

```bash
set -euo pipefail
region=us-east-1
repository=ossa-track-b-incident-api
uri=$(aws ecr describe-repositories --region "$region" --repository-names "$repository" \
  --query 'repositories[0].repositoryUri' --output text)
registry=${uri%%/*}
tag="b2-$(git rev-parse --short=12 HEAD)-$(date -u +%Y%m%d%H%M%S)"
docker build --platform linux/amd64 -f track_b/Dockerfile -t "$uri:$tag" .
aws ecr get-login-password --region "$region" | docker login --username AWS --password-stdin "$registry"
docker push "$uri:$tag"
digest=$(aws ecr describe-images --region "$region" --repository-name "$repository" \
  --image-ids "imageTag=$tag" --query 'imageDetails[0].imageDigest' --output text)
printf '%s@%s\n' "$uri" "$digest"
```

## Jalankan di EC2 dengan image digest

1. Sambungkan ke EC2 melalui Systems Manager. Siapkan salinan checkout rilis yang sama, lalu jalankan langkah berikut di shell root.

   ```bash
   dnf install -y docker mariadb105
   systemctl enable --now docker
   ```

2. Setel `OSSA_B2_RELEASE` ke URI lengkap berbentuk `repository@sha256:…` dari langkah publikasi. AWS CLI pada host menggunakan instance profile EC2.

   ```bash
   set -euo pipefail
   registry=${OSSA_B2_RELEASE%%/*}
   aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin "$registry"
   docker pull "$OSSA_B2_RELEASE"
   docker image inspect "$OSSA_B2_RELEASE" --format '{{range .RepoDigests}}{{println .}}{{end}}' \
     | grep -Fx "$OSSA_B2_RELEASE"
   docker logout "$registry"
   ```

3. Pada database demo baru, setel `RDS_ENDPOINT` ke nama DNS RDS. Setel `MIGRATION_PASSWORD_FILE` ke file sementara berizin 0600 yang berisi kata sandi migrasi pada satu baris. `init_rds.sh` memakai bundle CA AWS untuk memverifikasi sertifikat dan nama host, membuat tabel, mengisi sampel, serta membuat akun runtime khusus dengan akses CRUD pada tabel `incidents` dan persyaratan TLS. Simpan kata sandi di luar checkout dan bukti assessment.

   ```bash
   bash track_b/deploy/init_rds.sh "$RDS_ENDPOINT" "$OSSA_B2_RELEASE" < "$MIGRATION_PASSWORD_FILE"
   bash track_b/deploy/run_ec2.sh "$OSSA_B2_RELEASE"
   bash track_b/deploy/verify_ec2.sh
   ```

   Untuk rilis ulang dengan database yang sama, gunakan konfigurasi runtime yang ada dan jalankan dua perintah terakhir.

4. Simpan digest hasil `describe-images`, keluaran verifikasi digest pada EC2, dan hasil `verify_ec2.sh`. Catat juga `PubliclyAccessible=false`, enkripsi storage, dan sumber aturan port 3306. B2 lulus saat digest ECR cocok dengan referensi container dan dua ID sampel dari localhost cocok dengan hasil SQL independen.

Jika izin ECR memblokir publikasi, siapkan build di EC2 dari source yang diverifikasi. Gunakan `docker build -f track_b/Dockerfile -t ossa-incident-api:b2-lab .` dan berikan tag lokal itu ke skrip di langkah 3. Catat hasil koneksi RDS dan kegagalan izin ECR pada bukti assessment.

## Uji pemulihan B4 di EC2

Dari checkout di EC2, gunakan image API yang telah ditarik dan diverifikasi pada bagian deployment ECR. Konfigurasi RDS runtime dari B2 diperlukan. Contoh ini menyiapkan Reporting untuk pertama kali pada host demo.

```bash
network=ossa-track-b-reporting
docker network inspect "$network" >/dev/null 2>&1 || docker network create "$network"
docker build -f track_b/Dockerfile --target reporting -t ossa-triage-reporting:b4 .
bash track_b/deploy/run_ec2.sh "$OSSA_B2_RELEASE" "$network"
docker run -d --name ossa-track-b-reporting --restart unless-stopped \
  --network "$network" --publish 127.0.0.1:8012:8000 \
  -e OSSA_INCIDENT_API_URL=http://api:8000/incidents ossa-triage-reporting:b4
curl --fail --retry 12 --retry-all-errors --retry-delay 1 http://127.0.0.1:8012/reports/triage
```

Dari shell root di EC2, jalankan pemeriksaan berikut. Pemeriksa membuat ulang container API dari referensi image yang dipakai container awal. Untuk rilis ECR, simpan keluaran `docker pull` berdasarkan digest bersama log HTTP sebelum, selama, dan sesudah gangguan.

```bash
set -o pipefail
{
  bash track_b/deploy/verify_ec2.sh &&
  python3 -m track_b.verify_b4 --ec2 "$network" &&
  bash track_b/deploy/verify_ec2.sh
} | tee B4-ec2-recovery.log
```

Dua pemeriksaan SQL menggunakan koneksi TLS ke RDS privat. Pemeriksa pemulihan menguji insiden fiktif yang dibuat khusus untuk B4, lalu membersihkannya. Gunakan hanya proyek dan database demo.
