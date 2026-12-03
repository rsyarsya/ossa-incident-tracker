# Bukti rilis final Track C

Diuji di AWS Academy Cloud Foundations, region `us-east-1`, pada 3 Desember 2026. Endpoint sesi uji adalah `https://d1db9oqthn4s94.cloudfront.net`. Scope rilis mengikuti izin Learner Lab.

## Empat syarat Week 14

| Syarat | Bukti |
| --- | --- |
| Working application | Login Finance, HR, dan IT mengembalikan `200`. CRUD lewat CloudFront, upload PNG langsung ke S3, dan preview browser IT berhasil. |
| Cloud implementation | CloudFront, Lambda gateway, Lambda API, bucket laporan, bucket lampiran privat, CloudWatch, CloudTrail data events, dan SNS diuji dalam sesi aktif. |
| Security & observability | Sesi anonim `401`, pelapor lintas akun `404`, dan preview dari akun pelapor `403`. S3 Block Public Access aktif. CloudTrail mengirim data events `PutObject`, `GetObject`, `HeadObject`, dan `DeleteObject` khusus bucket lampiran. CloudWatch mencatat event aplikasi dan publikasi SNS. Topik SNS memiliki nol subscription yang terkonfirmasi. |
| Verification | 15 tes lokal lulus. Upload file palsu ditolak `422`. Finalisasi sebelum upload ditolak `409` dan percobaan ulang berhasil tanpa membuat laporan baru. Transisi CRUD yang tidak valid ditolak `409`, lalu koreksi berhasil `200`. Preview lama berhenti bekerja setelah penghapusan laporan uji. |

## Persistensi dan browser

Finance mengunggah screenshot fiktif ke laporan `851f9d1c-7d73-46e2-a5b1-2b3f46919c37`. Akun IT membuka preview dari portal. Invokasi Lambda gateway versi `1` mengembalikan preview `200` setelah cold start `146.683 ms`. SHA-256 objek sebelum dan sesudah invokasi sama, yaitu `d46bf59468cb04e9972f7276969c35b93783b0966ab9557fe01ad00956bb2526`. Setelah pemeriksaan ini, laporan browser dihapus. Paket berikutnya menambahkan penanganan konflik antara finalisasi dan penghapusan, beserta dua tes regresi.

- [Form lampiran di portal pelapor](08-final-reporter-screenshot.png)
- [Screenshot fiktif dibuka dari portal IT](09-final-it-preview.png)
- [Diagram as-built](../diagrams/track-c-final.png)

## Batasan izin Learner Lab

Simulasi kebijakan dengan role deployment menolak pembuatan role IAM, KMS key, GuardDuty Malware Protection, Cognito User Pool, DynamoDB table, API Gateway REST API, SQS queue, Step Functions state machine, WAF ACL, dan push image ECR. Rekognition DetectText disimulasikan tersedia untuk identitas operator, sementara execution role Lambda `LabRole` mendapat `implicitDeny`. Konfigurasi rilis memakai validasi dan encoding ulang gambar di Lambda dan event `ready/` langsung dari S3 ke topik SNS. Uji rilis memakai sesi lab yang aktif. Reproduksi paket dari checkout terpisah dan langkah provisioning didokumentasikan untuk sesi berikutnya.
