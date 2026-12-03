# Deployment Track C

API insiden sudah diuji lewat Function URL di sandbox AWS Academy. Gunakan langkah berikut untuk mengulang deployment pada sesi lab aktif. Periksa sisa kredit dan ketentuan terminasi di Canvas sebelum memulai sesi. [Bukti pengujian](evidence/README.md)

1. Mulai lab melalui Canvas dan buka console dari tombol AWS pada lab aktif. Pilih us-east-1. Periksa identitas di terminal lab dengan `aws sts get-caller-identity` dan cocokkan dengan sesi course. Jika akun berbeda, kembali ke launcher.
2. Gunakan bucket privat khusus demo yang diizinkan lab. Pertahankan Block Public Access. Unggah kedua file di samples/ dengan nama asli di bawah prefix incidents/. Periksa dua key beserta ID di dalam JSON.
3. Pilih execution role bawaan `LabRole` yang dipercaya oleh `lambda.amazonaws.com`. API memakai `s3:ListBucket` pada bucket dan `s3:GetObject`, `s3:PutObject`, serta `s3:DeleteObject` pada objek di `incidents/`. Identitas deployment perlu izin membuat fungsi dan meneruskan role tersebut (`iam:PassRole`).
4. Buat fungsi `ossa-list-incidents` dengan Python 3.12, arsitektur `x86_64`, memori 128 MB, timeout 15 detik, dan execution role `LabRole`. Simpan `handler.py` di root paket, atur handler ke `handler.lambda_handler`, lalu isi environment variable `INCIDENT_BUCKET` dengan nama bucket. Deploy kode. Handler memakai boto3 dari runtime.
5. Buat Function URL dengan autentikasi AWS_IAM. Pastikan identitas pemanggil mendapat lambda:InvokeFunctionUrl dan lambda:InvokeFunction untuk fungsi ini. Pertahankan autentikasi IAM apabila muncul AccessDenied dan catat aksi yang terhalang.
6. Jalankan skrip Python di bawah dari CloudShell. Skrip memakai kredensial SDK dari sesi lab dan mengambil Function URL dari konfigurasi Lambda. Pastikan `boto3`, `botocore`, dan `requests` tersedia.

~~~python
from uuid import UUID

import boto3
import requests
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

region = "us-east-1"
session = boto3.Session(region_name=region)
lambda_client = session.client("lambda")
config = lambda_client.get_function_url_config(FunctionName="ossa-list-incidents")
assert config["AuthType"] == "AWS_IAM"
url = config["FunctionUrl"].rstrip("/") + "/incidents"
credentials = session.get_credentials().get_frozen_credentials()

def call(method, expected, path="", payload=None):
    request = requests.Request(method, url + path, json=payload).prepare()
    aws_request = AWSRequest(
        method=method, url=request.url, data=request.body, headers=request.headers,
    )
    SigV4Auth(credentials, "lambda", region).add_auth(aws_request)
    result = requests.request(
        method, request.url, data=request.body, headers=dict(aws_request.headers),
        timeout=25, allow_redirects=False,
    )
    print(f"{method} {result.status_code}", flush=True)
    assert result.status_code == expected, result.text
    return result

def list_incidents():
    return {item["id"]: item for item in call("GET", 200).json()["items"]}

before = list_incidents()
sample_ids = {"00000000-0000-4000-8000-000000000001",
              "00000000-0000-4000-8000-000000000002"}
assert sample_ids <= before.keys()

report = {
    "title": "OSSA CRUD checkpoint",
    "description": "Insiden fiktif untuk uji deployment.",
    "department": "finance",
    "category": "phishing",
}
incident = call("POST", 201, payload=report).json()
incident_id = str(UUID(incident["id"]))
assert incident_id not in before
path = "/" + incident_id
try:
    assert incident["status"] == "new"
    updated = call("PATCH", 200, path, {"status": "investigating"}).json()
    assert updated["id"] == incident_id and updated["status"] == "investigating"
    assert list_incidents()[incident_id]["status"] == "investigating"
finally:
    call("DELETE", 204, path)

assert list_incidents() == before
anonymous = requests.get(url, timeout=25, allow_redirects=False)
print(f"GET anonim {anonymous.status_code}")
assert anonymous.status_code == 403
print("Uji CRUD lulus.")
~~~

7. Periksa urutan `GET 200`, `POST 201`, `PATCH 200`, `GET 200`, `DELETE 204`, `GET 200`, dan `GET anonim 403`. Pesan `Uji CRUD lulus.` juga mengonfirmasi kedua ID contoh tersedia sebelum pengujian, status insiden uji terbaca sebagai `investigating`, dan daftar kembali ke isi awal setelah penghapusan.
8. Simpan bukti di luar sesi lab sebelum terminasi. Dalam sesi proyek ini, bucket dan fungsi harus dibuat ulang setelah lab sebelumnya diterminasi. Ikuti instruksi cleanup course untuk resource demo yang dibuat sendiri.

## Demo browser

Gateway demo memakai Lambda Python 3.12 bernama `ossa-track-c-web-demo` di `us-east-1`, dengan `LabRole`, memori 384 MB, timeout 25 detik, dan handler `gateway.handler`. Gunakan paket ZIP yang dibentuk melalui bagian lampiran di bawah. Atur environment variable berikut.

- `OSSA_API_URL` berisi Function URL Track C dengan `AWS_IAM`.
- `OSSA_ACCOUNTS` berisi JSON dengan nama pengguna sebagai key. Setiap entri memuat `role` (`reporter` atau `it`), `department`, dan `password_hash` berupa SHA-256 hex dari kata sandi acak yang berbeda untuk setiap akun demo.
- `OSSA_SESSION_KEY` berisi nilai acak terpisah untuk menandatangani cookie sesi.

Simpan kata sandi di luar repo. Buat Function URL pada gateway agar halaman login dapat dibuka di browser. Gateway yang dideploy memakai autentikasi pada aplikasi. Izin publik AWS diberikan pada Function URL gateway dan dibatasi ke pemanggilan lewat URL tersebut. Uji pengiriman laporan dari `/lapor` dan triase dengan akun tim IT dari `/tim-it`. [Hasil uji browser](evidence/README.md#uji-browser-dengan-login)

## CloudFront

Distribusi CloudFront memakai Function URL gateway web sebagai origin dengan koneksi HTTPS. Setel viewer protocol policy ke **Redirect HTTP to HTTPS**, izinkan metode HTTP yang dibutuhkan oleh login dan CRUD, lalu pilih **CachingDisabled** dan **AllViewerExceptHostHeader** supaya cookie sesi diteruskan ke gateway. Setel `OSSA_WEB_ORIGIN` pada Lambda gateway ke origin HTTPS CloudFront yang tepat, tanpa slash di akhir. Gateway memeriksa origin ini untuk permintaan login dan mutasi.

## Sebelum mengakhiri sesi dan cleanup

1. Jalankan uji HTTPS, login masing-masing peran, dan CRUD dengan laporan fiktif. Catat status respons, uji SigV4, CloudWatch, dan hasil verifikasi persistensi. Simpan bukti dan video di luar CloudShell.
2. Untuk demo live pada sesi berikutnya, siapkan ulang resource sesuai panduan dan perbarui alamat CloudFront pada `OSSA_WEB_ORIGIN` setelah distribusi baru dibuat. Tunggu status `Deployed`, lalu uji dari browser.
3. Jika course meminta cleanup manual setelah demo, nonaktifkan distribusi CloudFront milik OSSA, tunggu status perubahan `Deployed`, lalu hapus distribusi. Hapus gateway dan Lambda API OSSA, serta log group khusus OSSA jika bukti sudah disimpan. Kosongkan hanya bucket yang dipakai proyek OSSA setelah data yang dibutuhkan tersimpan, lalu hapus bucket itu. `LabRole` dikelola lab.
4. Sandbox mata kuliah ini membersihkan resource saat sesi berakhir. URL live berlaku untuk lab yang aktif. Gunakan video dan bukti lokal untuk mendemonstrasikan hasil setelah sesi berakhir.

## Lampiran screenshot pada rilis Track C

1. Buat bucket lampiran terpisah di `us-east-1`. Aktifkan keempat pengaturan **Block Public Access**, gunakan **Bucket owner enforced**, dan tetapkan CORS `POST` untuk origin HTTPS CloudFront OSSA yang aktif. Simpan objek unggahan di `incoming/` dan hasil validasi di `ready/`. Atur lifecycle satu hari untuk `incoming/` agar upload yang terhenti dibersihkan.
2. Dari root repo, unduh wheel runtime dan buat ZIP dengan Python. Konfigurasi ini sesuai dengan Lambda Python 3.12 x86_64.

   ```bash
   python3 -m pip download --only-binary=:all: --platform manylinux2014_x86_64 --python-version 3.12 --implementation cp --abi cp312 --dest /tmp/ossa-wheels Pillow==12.2.0
   python3 scripts/package_web.py /tmp/ossa-wheels/pillow-12.2.0-cp312-cp312-manylinux*x86_64.whl /tmp/ossa-web.zip
   ```

3. Deploy ZIP pada `ossa-track-c-web-demo`. Atur memori 384 MB, log JSON dengan level aplikasi INFO, dan tambahkan `OSSA_ATTACHMENT_BUCKET` tanpa menimpa environment variable sesi, akun, API, atau origin yang sudah disetel. Pertahankan role `LabRole` serta handler `gateway.handler`.
4. Buat topik SNS **ossa-attachments-ready** di region yang sama. Izinkan `sns:Publish` dari principal `s3.amazonaws.com` dengan kondisi `aws:SourceAccount` akun lab serta `aws:SourceArn` bucket lampiran. Tambahkan S3 Event Notification untuk Object Created pada prefix `ready/`. Topik bisa diverifikasi dari metrik publikasi CloudWatch.
5. Buat trail **ossa-track-c-attachment-audit** dengan bucket log privat terpisah. Izinkan layanan CloudTrail menulis hanya dari ARN trail ini. Aktifkan data events untuk tipe `AWS::S3::Object` dan batasi selector ARN ke bucket lampiran OSSA. Simpan bukti audit sebelum menghentikan trail atau mengakhiri lab.
6. Uji akun pelapor pertama dan kedua serta akun IT di URL CloudFront. Gunakan PNG fiktif, uji kegagalan upload, lalu coba ulang menggunakan nomor laporan yang sama. Uji preview dan penghapusan melalui portal IT. Untuk cleanup manual, hentikan trail, hapus notifikasi bucket sebelum menghapus topik SNS, dan ikuti panduan course untuk bucket dan trail milik OSSA.
