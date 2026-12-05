# Deployment OSSA Track B2

B2 menjalankan Incident API FastAPI di EC2 dengan RDS MySQL privat. Image dapat ditarik dari Amazon ECR privat atau didistribusikan sebagai arsip Docker melalui S3 privat. [Bukti B1–B4](evidence/track-b/README.md)

## Siapkan AWS Academy

1. Gunakan `us-east-1`. Siapkan satu EC2 Amazon Linux 2023 x86_64 dengan `LabInstanceProfile`, IMDSv2, dan akses administratif melalui Systems Manager. Izinkan trafik keluar untuk AWS API, registri, dan paket. Security group EC2 bisa berjalan tanpa aturan inbound. API di EC2 akan memakai loopback pada port 8011.
2. Buat RDS MySQL 8.4 terenkripsi di VPC yang sama. Gunakan subnet group dengan dua subnet privat pada AZ berbeda, akses publik nonaktif, dan satu aturan inbound TCP 3306 dari security group EC2. Pilih `ossa_track_b` sebagai database awal dan `ossamigrate` sebagai pengguna migrasi. Gunakan database tersendiri untuk pengujian Track B.
3. Sambungkan ke EC2 melalui Systems Manager, siapkan checkout sesuai commit rilis, dan pasang Docker serta klien MySQL dari shell root.

   ```bash
   dnf install -y docker mariadb105
   systemctl enable --now docker
   ```

## Publikasikan image ke ECR

Pastikan repository ECR privat `ossa-track-b-incident-api` tersedia. Pembuat rilis membutuhkan izin push ke repository. Role EC2 membutuhkan `ecr:GetAuthorizationToken` dan izin pada repository untuk `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, serta `ecr:BatchCheckLayerAvailability`. [Izin push image](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html) · [Cara pull image ECR](https://docs.aws.amazon.com/AmazonECR/latest/userguide/docker-pull-ecr-image.html)

Dari root checkout di mesin build dengan AWS CLI dan Docker, gunakan tag unik untuk setiap build. Dalam contoh ini, repository berada di akun yang sama dengan pembuat rilis. Untuk menerbitkan ulang image yang sudah diuji lewat S3, setel `OSSA_RELEASE_ARCHIVE` ke path arsip, `OSSA_ARCHIVE_SHA256` dan `OSSA_RELEASE_IMAGE_ID` ke nilai yang dicatat saat verifikasi, serta `OSSA_LOCAL_IMAGE_TAG` ke tag di dalam arsip.

```bash
set -euo pipefail
region=us-east-1
repository=ossa-track-b-incident-api
uri=$(aws ecr describe-repositories --region "$region" --repository-names "$repository" \
  --query 'repositories[0].repositoryUri' --output text)
registry=${uri%%/*}
tag="b2-$(git rev-parse --short=12 HEAD)-$(date -u +%Y%m%d%H%M%S)"
if [[ -n "${OSSA_RELEASE_ARCHIVE:-}" ]]; then
  printf '%s  %s\n' "$OSSA_ARCHIVE_SHA256" "$OSSA_RELEASE_ARCHIVE" | sha256sum -c -
  docker load -i "$OSSA_RELEASE_ARCHIVE"
  loaded=$(docker image inspect "$OSSA_LOCAL_IMAGE_TAG" --format '{{.Id}} {{.Os}}/{{.Architecture}}')
  [[ "$loaded" == "$OSSA_RELEASE_IMAGE_ID linux/amd64" ]]
  docker tag "$OSSA_LOCAL_IMAGE_TAG" "$uri:$tag"
else
  docker build --platform linux/amd64 -f track_b/Dockerfile -t "$uri:$tag" .
fi
aws ecr get-login-password --region "$region" | docker login --username AWS --password-stdin "$registry"
docker push "$uri:$tag"
digest=$(aws ecr describe-images --region "$region" --repository-name "$repository" \
  --image-ids "imageTag=$tag" --query 'imageDetails[0].imageDigest' --output text)
printf '%s@%s\n' "$uri" "$digest"
```

## Tarik image ECR di EC2 berdasarkan digest

Setel `OSSA_B2_RELEASE` ke URI lengkap berbentuk `repository@sha256:…` dari langkah publikasi. Jalankan di EC2 sebagai root. AWS CLI menggunakan instance profile EC2.

```bash
set -euo pipefail
registry=${OSSA_B2_RELEASE%%/*}
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin "$registry"
docker pull "$OSSA_B2_RELEASE"
docker image inspect "$OSSA_B2_RELEASE" --format '{{range .RepoDigests}}{{println .}}{{end}}' \
  | grep -Fx "$OSSA_B2_RELEASE"
docker logout "$registry"
```

Lanjutkan ke [langkah menjalankan API](#jalankan-api-dengan-rds-privat).

## Distribusikan arsip image lewat S3 privat

Gunakan jalur ini ketika izin ECR di AWS Academy membatasi publikasi. Pada mesin build, pilih tag unik untuk image Linux x86_64 dari commit rilis. Catat hasil `docker image inspect "$image" --format '{{.Id}} {{.Os}}/{{.Architecture}}'`, simpan dengan `docker image save "$image" | gzip -n > "$archive"`, lalu catat SHA-256 arsip dengan `sha256sum "$archive"`. Image yang sudah diverifikasi dapat langsung diekspor.

1. Unggah arsip ke CloudShell dan cocokkan checksum dengan nilai dari mesin build. Siapkan bucket untuk artefak Track B dengan keempat pengaturan **S3 Public Access Block** aktif. Setel `OSSA_RELEASE_BUCKET` ke nama bucket, `OSSA_RELEASE_KEY` ke key unik yang memuat commit rilis, dan `archive` ke path arsip di CloudShell.

   ```bash
   aws s3api get-public-access-block --region us-east-1 --bucket "$OSSA_RELEASE_BUCKET"
   aws s3 cp "$archive" "s3://$OSSA_RELEASE_BUCKET/$OSSA_RELEASE_KEY" --region us-east-1 --sse AES256
   aws s3api head-object --region us-east-1 --bucket "$OSSA_RELEASE_BUCKET" --key "$OSSA_RELEASE_KEY" \
     --query '[ContentLength,ServerSideEncryption]'
   ```

2. Di EC2 melalui Systems Manager, setel nama bucket dan key yang sama. Setel `OSSA_ARCHIVE_SHA256` ke checksum yang dicatat pada mesin build, `OSSA_RELEASE_IMAGE_ID` ke ID image yang sama, dan `OSSA_B2_RELEASE` ke tag di dalam arsip. Jalankan dari direktori kerja privat pada host. AWS CLI menggunakan instance profile EC2.

   ```bash
   set -euo pipefail
   role=$(aws sts get-caller-identity --query Arn --output text)
   [[ "$role" == */LabRole/* ]]
   archive=$(basename "$OSSA_RELEASE_KEY")
   aws s3 cp "s3://$OSSA_RELEASE_BUCKET/$OSSA_RELEASE_KEY" "$archive" --region us-east-1
   printf '%s  %s\n' "$OSSA_ARCHIVE_SHA256" "$archive" | sha256sum -c -
   docker load -i "$archive"
   loaded=$(docker image inspect "$OSSA_B2_RELEASE" --format '{{.Id}} {{.Os}}/{{.Architecture}}')
   printf '%s\n' "$loaded"
   [[ "$loaded" == "$OSSA_RELEASE_IMAGE_ID linux/amd64" ]]
   ```

3. Ikuti [langkah menjalankan API](#jalankan-api-dengan-rds-privat), lalu [uji pemulihan B4](#uji-pemulihan-b4-di-ec2). Simpan checksum arsip, ID image, hasil pemeriksaan S3, dan log uji. Jika assessment meminta bukti push/pull ECR, gunakan repositori berizin atau konfirmasikan penerimaan jalur S3 dengan penilai. [Bukti distribusi S3](evidence/track-b/B2-s3-distribution.log)

## Jalankan API dengan RDS privat

Dari checkout yang sesuai dengan image rilis, jalankan sebagai root di EC2. Pada database demo baru, setel `RDS_ENDPOINT` ke nama DNS RDS. Setel `MIGRATION_PASSWORD_FILE` ke file berizin 0600 yang berisi kata sandi migrasi pada satu baris. `init_rds.sh` memverifikasi sertifikat dan nama host RDS, membuat tabel, mengisi sampel, serta membuat akun runtime khusus dengan akses CRUD dan persyaratan TLS.

```bash
bash track_b/deploy/init_rds.sh "$RDS_ENDPOINT" "$OSSA_B2_RELEASE" < "$MIGRATION_PASSWORD_FILE"
bash track_b/deploy/run_ec2.sh "$OSSA_B2_RELEASE"
bash track_b/deploy/verify_ec2.sh
```

Untuk rilis ulang dengan database yang sama, gunakan konfigurasi runtime yang ada dan jalankan dua perintah terakhir. Cocokkan ID image container dengan image yang sudah diverifikasi. Simpan hasil query API dan SQL independen, cipher TLS, `PubliclyAccessible=false`, enkripsi storage, dan sumber aturan port 3306. Untuk rilis ECR, sertakan digest dari `describe-images` serta hasil pull berdasarkan digest.

Jika kedua jalur distribusi terblokir, build di EC2 dari source yang diverifikasi dan catat sebagai uji koneksi RDS dan runtime. Jalankan `docker build -f track_b/Dockerfile -t ossa-incident-api:b2-lab .` lalu gunakan tag lokal tersebut saat menjalankan API.

## Uji pemulihan B4 di EC2

Dari checkout di EC2, gunakan tag image S3 atau referensi digest ECR yang sudah diverifikasi untuk B2. Konfigurasi RDS runtime dari B2 diperlukan. Contoh ini menyiapkan Reporting untuk pertama kali pada host demo.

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
