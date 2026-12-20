"""Lambda Jaay — depot presigne photo et vocal (palier 4).

Genere des formulaires S3 POST presignes dont la politique signee impose
la cle exacte, le type de contenu, les metadonnees vendeuse/depot et une
plage de taille. Aucune ecriture DynamoDB, aucune publication automatique.
"""

import base64
import json
import logging
import os
import re
import unicodedata
import uuid

import boto3
from botocore.config import Config

logger = logging.getLogger(__name__)

_DEFAULT_BUCKET_NAME = (
    "jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"
)
_DEFAULT_EXPIRES_SECONDS = 900
_MAX_BODY_BYTES = 16384
_MAX_PHOTO_BYTES = 15_000_000
_MAX_AUDIO_BYTES = 10_485_760

_PHOTO_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
}
_AUDIO_TYPES = {
    "audio/webm": "webm",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg",
}

_S3_CLIENT = None


class ValidationError(Exception):
    pass


class GenerationError(Exception):
    pass


def _get_s3_client():
    global _S3_CLIENT
    if _S3_CLIENT is None:
        region = os.environ.get("AWS_REGION") or "eu-west-2"
        _S3_CLIENT = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=f"https://s3.{region}.amazonaws.com",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "virtual"},
            ),
        )
    return _S3_CLIENT


def _expires_seconds():
    try:
        return int(os.environ.get("PRESIGN_EXPIRES_SECONDS", _DEFAULT_EXPIRES_SECONDS))
    except (TypeError, ValueError):
        return _DEFAULT_EXPIRES_SECONDS


def _slugify(value):
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return re.sub(r"-{2,}", "-", slug)


def _validate_vendeuse(value):
    if not isinstance(value, str):
        raise ValidationError("Vendeuse invalide")
    cleaned = " ".join(value.strip().split())
    if not (1 <= len(cleaned) <= 40):
        raise ValidationError("Vendeuse invalide")
    if not re.fullmatch(r"[^\W\d_]+(?:[ '\-][^\W\d_]+)*", cleaned, flags=re.UNICODE):
        raise ValidationError("Vendeuse invalide")
    slug = _slugify(cleaned)
    if not slug:
        raise ValidationError("Vendeuse invalide")
    return cleaned, slug


def _validate_resume_depot_id(value):
    if not isinstance(value, str):
        raise ValidationError("Identifiant de dépôt invalide")
    if not re.fullmatch(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        value,
    ):
        raise ValidationError("Identifiant de dépôt invalide")
    parsed = uuid.UUID(value)
    if parsed.version != 4:
        raise ValidationError("Identifiant de dépôt invalide")
    return str(parsed)


def _validate_media(spec, kind):
    if not isinstance(spec, dict):
        raise ValidationError(f"{kind} invalide")
    if set(spec.keys()) - {"type", "taille"}:
        raise ValidationError(f"{kind} invalide")

    mime = spec.get("type")
    size = spec.get("taille")
    if not isinstance(mime, str) or not mime.strip():
        raise ValidationError(f"{kind} invalide")
    mime = mime.split(";", 1)[0].strip().lower()

    if kind == "Photo":
        mapping = _PHOTO_TYPES
        max_bytes = _MAX_PHOTO_BYTES
        type_message = "Type de photo non pris en charge"
        size_message = "Taille de photo invalide"
    else:
        mapping = _AUDIO_TYPES
        max_bytes = _MAX_AUDIO_BYTES
        type_message = "Type de vocal non pris en charge"
        size_message = "Taille de vocal invalide"

    if mime not in mapping:
        raise ValidationError(type_message)
    if isinstance(size, bool) or not isinstance(size, int):
        raise ValidationError(size_message)
    if size < 1 or size > max_bytes:
        raise ValidationError(size_message)

    return mime, mapping[mime], size


def _parse_body(event):
    body = event.get("body")
    if body is None:
        raise ValidationError("Demande invalide")
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body, validate=True).decode("utf-8")
        except Exception:
            raise ValidationError("Demande invalide")
    if not isinstance(body, str):
        raise ValidationError("Demande invalide")
    if len(body.encode("utf-8")) > _MAX_BODY_BYTES:
        raise ValidationError("Demande invalide")
    try:
        payload = json.loads(body)
    except (TypeError, ValueError):
        raise ValidationError("Demande invalide")
    if not isinstance(payload, dict):
        raise ValidationError("Demande invalide")
    if set(payload.keys()) - {"vendeuse", "photo", "vocal", "depot_id"}:
        raise ValidationError("Demande invalide")
    return payload


def _presigned_post(key, mime, slug, depot_id, max_bytes):
    bucket = os.environ.get("BUCKET_NAME", _DEFAULT_BUCKET_NAME)
    fields = {
        "Content-Type": mime,
        "x-amz-meta-vendeuse": slug,
        "x-amz-meta-depot-id": depot_id,
        "success_action_status": "201",
    }
    conditions = [
        {"Content-Type": mime},
        {"x-amz-meta-vendeuse": slug},
        {"x-amz-meta-depot-id": depot_id},
        {"success_action_status": "201"},
        ["content-length-range", 1, max_bytes],
    ]
    try:
        result = _get_s3_client().generate_presigned_post(
            Bucket=bucket,
            Key=key,
            Fields=fields,
            Conditions=conditions,
            ExpiresIn=_expires_seconds(),
        )
        url = result["url"]
        response_fields = result["fields"]
        if not isinstance(url, str) or not isinstance(response_fields, dict):
            raise GenerationError("Generation des URL de depot impossible")
    except GenerationError:
        raise
    except Exception as exc:
        raise GenerationError("Generation des URL de depot impossible") from exc
    return {
        "cle": key,
        "methode": "POST",
        "url": url,
        "champs": response_fields,
    }


def _response(status_code, payload, extra_headers=None):
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
    }
    if extra_headers:
        headers.update(extra_headers)
    body = "" if payload is None else json.dumps(payload, ensure_ascii=False)
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": body,
        "isBase64Encoded": False,
    }


def _error(status_code, message, extra_headers=None):
    return _response(status_code, {"erreur": message}, extra_headers=extra_headers)


def _method_and_path(event):
    if not isinstance(event, dict):
        return "", ""
    request_context = event.get("requestContext") or {}
    http = request_context.get("http") or {}
    method = http.get("method") or event.get("httpMethod") or ""
    path = event.get("rawPath") or event.get("path") or "/"
    return str(method).upper(), str(path)


def handler(event, context):
    method, path = _method_and_path(event)

    if path == "/sante":
        if method == "OPTIONS":
            return _response(204, None)
        if method != "GET":
            return _error(405, "Méthode non autorisée", {"Allow": "GET, OPTIONS"})
        return _response(200, {"statut": "ok"})

    if path not in ("", "/"):
        return _error(404, "Introuvable")

    if method == "OPTIONS":
        return _response(204, None)
    if method != "POST":
        return _error(405, "Méthode non autorisée", {"Allow": "POST, OPTIONS"})

    try:
        payload = _parse_body(event)
        _, vendeuse_slug = _validate_vendeuse(payload.get("vendeuse"))

        photo = payload.get("photo")
        vocal = payload.get("vocal")
        if photo is None and vocal is None:
            raise ValidationError("Demande invalide")

        photo_params = None
        if photo is not None:
            photo_params = _validate_media(photo, "Photo")
        vocal_params = None
        if vocal is not None:
            vocal_params = _validate_media(vocal, "Vocal")

        supplied_depot_id = payload.get("depot_id")
        if supplied_depot_id is not None:
            depot_id = _validate_resume_depot_id(supplied_depot_id)
        else:
            depot_id = str(uuid.uuid4())
    except ValidationError as exc:
        return _error(400, str(exc))
    response_payload = {
        "depot_id": depot_id,
        "expire_dans_secondes": _expires_seconds(),
    }

    try:
        if photo_params is not None:
            mime, extension, _size = photo_params
            key = f"entrees/{depot_id}/photo.{extension}"
            response_payload["photo"] = _presigned_post(
                key, mime, vendeuse_slug, depot_id, _MAX_PHOTO_BYTES
            )
        if vocal_params is not None:
            mime, extension, _size = vocal_params
            key = f"entrees/{depot_id}/vocal.{extension}"
            response_payload["vocal"] = _presigned_post(
                key, mime, vendeuse_slug, depot_id, _MAX_AUDIO_BYTES
            )
    except GenerationError:
        logger.exception("Echec de generation des URL de depot")
        return _error(502, "Génération des URL de dépôt impossible")

    return _response(200, response_payload)
