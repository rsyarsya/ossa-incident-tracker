import logging
import time
from io import BytesIO
from secrets import token_hex


MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000
FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG"}
MISSING = {"NoSuchKey", "NotFound", "404"}
CONFLICT = {"PreconditionFailed", "ConditionalRequestConflict", "412", "409"}


class AttachmentError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def error_code(error):
    return getattr(error, "response", {}).get("Error", {}).get("Code")


def normalize_image(raw, media_type):
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(BytesIO(raw), formats=[FORMATS[media_type]]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
                raise AttachmentError(422, "Ukuran atau jumlah frame gambar tidak didukung.")
            image.load()
            mode = "RGBA" if image.format == "PNG" and image.has_transparency_data else "RGB"
            normalized = ImageOps.exif_transpose(image).convert(mode)
            normalized.info.clear()
            output = BytesIO()
            normalized.save(output, format=image.format)
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as error:
        raise AttachmentError(422, "File tidak dapat dibaca sebagai gambar PNG atau JPEG.") from error


class AttachmentStorage:
    def __init__(self, s3, bucket, sign):
        self.s3 = s3
        self.bucket = bucket
        self.sign = sign

    def ready(self, incident):
        try:
            return self.s3.head_object(Bucket=self.bucket, Key=f"ready/{incident}")
        except Exception as error:
            if error_code(error) not in MISSING:
                raise
            return None

    def issue(self, incident, owner, fields):
        media_type, size = fields.get("type"), fields.get("size")
        if not isinstance(media_type, str) or media_type not in FORMATS:
            raise AttachmentError(400, "Pilih gambar PNG atau JPEG.")
        if type(size) is not int or not 1 <= size <= MAX_BYTES:
            raise AttachmentError(400, "Ukuran gambar maksimal 5 MB.")
        if self.ready(incident) is not None:
            raise AttachmentError(409, "Laporan sudah memiliki screenshot.")
        nonce = token_hex(16)
        expires = int(time.time()) + 300
        payload = f"{nonce}.{expires}.{size}.{FORMATS[media_type]}"
        token = f"{payload}.{self.sign(f'upload.{incident}.{owner}.{payload}')}"
        upload = self.s3.generate_presigned_post(
            Bucket=self.bucket, Key=f"incoming/{incident}/{nonce}",
            Fields={"Content-Type": media_type},
            Conditions=[{"Content-Type": media_type}, ["content-length-range", size, size]],
            ExpiresIn=180,
        )
        return {"ticket": token, **upload}

    def complete(self, incident, owner, ticket):
        from hmac import compare_digest

        if not isinstance(ticket, str) or len(ticket) > 160 or not ticket.isascii():
            raise AttachmentError(400, "Izin upload tidak valid.")
        payload, _, signature = ticket.rpartition(".")
        if not compare_digest(signature, self.sign(f"upload.{incident}.{owner}.{payload}")):
            raise AttachmentError(403, "Izin upload tidak cocok dengan laporan.")
        nonce, expires, size, image_format = payload.split(".")
        if int(expires) < int(time.time()):
            raise AttachmentError(410, "Izin upload kedaluwarsa. Coba unggah lagi.")
        if self.ready(incident) is not None:
            return
        media_type = f"image/{image_format.lower()}"
        incoming = f"incoming/{incident}/{nonce}"
        try:
            source = self.s3.get_object(Bucket=self.bucket, Key=incoming)
        except Exception as error:
            if error_code(error) not in MISSING:
                raise
            raise AttachmentError(409, "Screenshot belum selesai diunggah.") from error
        with source["Body"] as stream:
            raw = stream.read(MAX_BYTES + 1)
        if source["ContentType"] != media_type or len(raw) != int(size):
            raise AttachmentError(422, "Jenis atau ukuran screenshot berubah saat upload.")
        normalized = normalize_image(raw, media_type)
        try:
            self.s3.put_object(
                Bucket=self.bucket, Key=f"ready/{incident}", Body=normalized,
                ContentType=media_type, CacheControl="no-store", IfNoneMatch="*",
            )
        except Exception as error:
            if error_code(error) not in CONFLICT or self.ready(incident) is None:
                raise
        try:
            self.s3.delete_object(Bucket=self.bucket, Key=incoming)
        except Exception:
            logging.warning("OSSAAttachment incoming_cleanup_failed incident_id=%s", incident, exc_info=True)

    def preview(self, incident):
        if self.ready(incident) is None:
            raise AttachmentError(404, "Laporan belum memiliki screenshot.")
        url = self.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": f"ready/{incident}"},
            ExpiresIn=120,
        )
        return {"url": url}

    def delete(self, incident):
        self.s3.delete_object(Bucket=self.bucket, Key=f"ready/{incident}")
