"""Lambda Jaay — classification photo Rekognition (palier 5, D-09).

Traite les photos deposees sous entrees/<depot_id>/ apres notification S3,
classe l'image dans les cinq rayons Jaay et cree ou met a jour un brouillon
DynamoDB (produit_id = depot_id). Aucune publication automatique, aucune
ecriture S3, aucun produit deja publie n'est jamais modifie.
"""

import logging
import os
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import unquote_plus

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.config import Config

logger = logging.getLogger(__name__)

RAYON_IDS = (
    "fruits-legumes",
    "epices",
    "tissus",
    "artisanat",
    "cosmetiques",
)

_LABELS_BY_RAYON = {
    "fruits-legumes": frozenset(
        {
            "fruit",
            "vegetable",
            "mango",
            "banana",
            "pineapple",
            "papaya",
            "orange",
            "lemon",
            "lime",
            "apple",
            "tomato",
            "onion",
            "potato",
            "carrot",
            "avocado",
            "guava",
        }
    ),
    "epices": frozenset(
        {
            "spice",
            "herb",
            "chili",
            "chilli",
            "pepper",
            "hibiscus",
            "bissap",
            "tea",
            "seasoning",
            "cinnamon",
            "cumin",
            "turmeric",
            "ginger",
        }
    ),
    "tissus": frozenset(
        {
            "fabric",
            "textile",
            "cloth",
            "clothing",
            "apparel",
            "garment",
            "pattern",
            "printed fabric",
            "wax fabric",
        }
    ),
    "artisanat": frozenset(
        {
            "basket",
            "basketry",
            "pottery",
            "ceramic",
            "craft",
            "handmade",
            "wicker",
            "carving",
            "sculpture",
            "vase",
            "rattan",
            "woven basket",
        }
    ),
    "cosmetiques": frozenset(
        {
            "cosmetic",
            "lotion",
            "cream",
            "oil",
            "butter",
            "shea",
            "shea butter",
            "soap",
            "perfume",
            "fragrance",
            "balm",
        }
    ),
}

LABEL_TO_RAYON = {
    label: rayon for rayon, labels in _LABELS_BY_RAYON.items() for label in labels
}

_DEFAULT_TABLE_NAME = "jaay-produits"
_DEFAULT_BUCKET_NAME = (
    "jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"
)
_DEFAULT_REGION = "eu-west-2"

_MIN_CONFIDENCE = 50.0
_CLASSE_MIN_CONFIDENCE = 70.0
_CLASSE_MIN_MARGIN = 10.0
_MAX_PHOTO_BYTES = 15_000_000
_MAX_LABELS = 20

_EXTENSION_CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
}

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

_S3_CLIENT = None
_REKOGNITION_CLIENT = None
_TABLE = None


def _get_region():
    return os.environ.get("AWS_REGION") or _DEFAULT_REGION


def _get_s3_client():
    global _S3_CLIENT
    if _S3_CLIENT is None:
        region = _get_region()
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


def _get_rekognition_client():
    global _REKOGNITION_CLIENT
    if _REKOGNITION_CLIENT is None:
        _REKOGNITION_CLIENT = boto3.client("rekognition", region_name=_get_region())
    return _REKOGNITION_CLIENT


def _get_table():
    global _TABLE
    if _TABLE is None:
        table_name = os.environ.get("TABLE_NAME", _DEFAULT_TABLE_NAME)
        _TABLE = boto3.resource("dynamodb", region_name=_get_region()).Table(
            table_name
        )
    return _TABLE


def _bucket_name():
    return os.environ.get("BUCKET_NAME", _DEFAULT_BUCKET_NAME)


def _normalize_label(value):
    if not isinstance(value, str):
        return ""
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    last = words[-1]
    if last.endswith("ies") and len(last) > 3:
        last = last[:-3] + "y"
    elif last.endswith("s") and not last.endswith("ss") and len(last) > 1:
        last = last[:-1]
    words[-1] = last
    return " ".join(words)


def _confidence(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    return float(value)


def _mapped_labels(raw_labels):
    mapped = []
    if not isinstance(raw_labels, list):
        return mapped
    for entry in raw_labels:
        if not isinstance(entry, dict):
            continue
        name = _normalize_label(entry.get("Name"))
        rayon = LABEL_TO_RAYON.get(name)
        confidence = _confidence(entry.get("Confidence"))
        if not name or rayon is None or confidence is None:
            continue
        mapped.append({"nom": name, "confiance": confidence, "rayon": rayon})
    return mapped


def _decide_classification(raw_labels):
    mapped = [
        label for label in _mapped_labels(raw_labels) if label["confiance"] >= 50.0
    ]
    mapped.sort(key=lambda label: (-label["confiance"], label["nom"], label["rayon"]))

    best_by_rayon = {}
    for label in mapped:
        rayon = label["rayon"]
        if label["confiance"] > best_by_rayon.get(rayon, -1.0):
            best_by_rayon[rayon] = label["confiance"]

    etiquettes = [
        {
            "nom": label["nom"],
            "confiance": int(round(label["confiance"])),
            "rayon": label["rayon"],
        }
        for label in mapped
    ]

    if not best_by_rayon:
        return {
            "classification_statut": "sans_produit_reconnaissable",
            "rayon_propose": None,
            "confiance_rayon": None,
            "etiquettes": [],
        }

    ranked = sorted(
        best_by_rayon.items(),
        key=lambda item: (-item[1], RAYON_IDS.index(item[0])),
    )
    top_rayon, top_confidence = ranked[0]
    second_confidence = ranked[1][1] if len(ranked) > 1 else 0.0

    if (
        top_confidence >= _CLASSE_MIN_CONFIDENCE
        and top_confidence - second_confidence >= _CLASSE_MIN_MARGIN
    ):
        statut = "classe"
    else:
        statut = "incertain"

    return {
        "classification_statut": statut,
        "rayon_propose": top_rayon,
        "confiance_rayon": int(round(top_confidence)),
        "etiquettes": etiquettes,
    }


def _moderation_result(raw_labels):
    retained = []
    if isinstance(raw_labels, list):
        for entry in raw_labels:
            if not isinstance(entry, dict):
                continue
            name = entry.get("Name")
            confidence = _confidence(entry.get("Confidence"))
            if not isinstance(name, str) or not name.strip() or confidence is None:
                continue
            if confidence < 50.0:
                continue
            retained.append(
                {"nom": name.strip(), "confiance": int(round(confidence))}
            )
    return {"signalee": bool(retained), "etiquettes": retained}


def _normalize_uuid(value):
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not _UUID_RE.fullmatch(cleaned):
        return None
    try:
        parsed = uuid.UUID(cleaned)
    except (TypeError, ValueError, AttributeError):
        return None
    if parsed.version != 4:
        return None
    return str(parsed)


def _parse_photo_key(raw_key):
    if not isinstance(raw_key, str):
        return None
    decoded = unquote_plus(raw_key)
    parts = decoded.split("/")
    if len(parts) != 3 or parts[0] != "entrees":
        return None
    depot_id = _normalize_uuid(parts[1])
    if depot_id is None:
        return None
    filename = parts[2]
    if filename == "photo.jpg":
        extension = "jpg"
    elif filename == "photo.png":
        extension = "png"
    else:
        return None
    return depot_id, extension, decoded


def _normalize_etag(value):
    if not isinstance(value, str):
        return ""
    return value.strip().strip('"').lower()


def _format_datetime(value, milliseconds=False):
    if isinstance(value, str):
        value = _parse_datetime(value)
        if value is None:
            return ""
    if not isinstance(value, datetime):
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    if milliseconds:
        millis = value.microsecond // 1000
        return value.strftime("%Y-%m-%dT%H:%M:%S") + f".{millis:03d}Z"
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_datetime(value):
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError:
        return None


def _normalize_event_time(value):
    parsed = _parse_datetime(value)
    if parsed is None:
        return ""
    return _format_datetime(parsed, milliseconds=True)


def _error_code(exc):
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error") or {}
        if isinstance(error, dict):
            code = error.get("Code")
            if isinstance(code, str) and code:
                return code
    return ""


def _is_no_such_key(exc):
    return _error_code(exc) in {"NoSuchKey", "404", "ObjectNotFound"}


def _is_conditional_failed(exc):
    return _error_code(exc) == "ConditionalCheckFailedException"


def _candidate_from_record(record):
    if not isinstance(record, dict):
        return None
    s3 = record.get("s3")
    if not isinstance(s3, dict):
        return None
    bucket = s3.get("bucket")
    bucket_name = bucket.get("name") if isinstance(bucket, dict) else None
    if bucket_name != _bucket_name():
        return None
    obj = s3.get("object")
    if not isinstance(obj, dict):
        return None
    parsed = _parse_photo_key(obj.get("key"))
    if parsed is None:
        return None
    depot_id, extension, key = parsed
    return {
        "bucket": bucket_name,
        "depot_id": depot_id,
        "extension": extension,
        "key": key,
        "event_etag": _normalize_etag(obj.get("eTag") or obj.get("etag")),
        "event_time": _normalize_event_time(record.get("eventTime")),
    }


def _close_body(body):
    close = getattr(body, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            logger.debug("Fermeture du corps S3 ignoree", exc_info=True)


def _read_object(candidate):
    try:
        response = _get_s3_client().get_object(
            Bucket=candidate["bucket"], Key=candidate["key"]
        )
    except Exception as exc:
        if _is_no_such_key(exc):
            logger.info("Objet photo absent, evenement ignore: %s", candidate["key"])
            return None
        raise

    if not isinstance(response, dict):
        raise RuntimeError("Reponse S3 inattendue")

    try:
        metadata = response.get("Metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        lowered = {
            str(name).lower(): value for name, value in metadata.items()
        }

        metadata_depot = _normalize_uuid(lowered.get("depot-id"))
        if metadata_depot is None or metadata_depot != candidate["depot_id"]:
            logger.info("Metadonnee depot incoherente, evenement ignore")
            return None

        content_type = response.get("ContentType")
        content_type = (
            content_type.split(";", 1)[0].strip().lower()
            if isinstance(content_type, str)
            else ""
        )
        if content_type != _EXTENSION_CONTENT_TYPES[candidate["extension"]]:
            logger.info("Type de contenu photo incoherent, evenement ignore")
            return None

        size = response.get("ContentLength")
        if isinstance(size, bool) or not isinstance(size, int):
            logger.info("Taille de photo invalide, evenement ignore")
            return None
        if size < 1 or size > _MAX_PHOTO_BYTES:
            logger.info("Taille de photo hors limites, evenement ignore")
            return None

        etag = _normalize_etag(response.get("ETag"))
        if not etag:
            logger.info("ETag de photo absent, evenement ignore")
            return None
        if candidate["event_etag"] and etag != candidate["event_etag"]:
            logger.info("Evenement deja depasse pour cette cle, ignore")
            return None

        vendeuse_raw = lowered.get("vendeuse")
        vendeuse = vendeuse_raw.strip() if isinstance(vendeuse_raw, str) else ""

        return {
            "etag": etag,
            "modifie_le": _format_datetime(response.get("LastModified")),
            "vendeuse": vendeuse,
        }
    finally:
        _close_body(response.get("Body"))


def _candidate_tuple(candidate, object_info):
    return (
        candidate["event_time"],
        object_info["modifie_le"],
        candidate["key"],
        object_info["etag"],
    )


def _stored_tuple(item):
    def text(field):
        value = item.get(field) if isinstance(item, dict) else None
        return value if isinstance(value, str) else ""

    return (
        text("photo_event_time"),
        text("photo_modifie_le"),
        text("photo_entree"),
        text("photo_etag"),
    )


def _get_item(depot_id):
    response = _get_table().get_item(
        Key={"produit_id": depot_id}, ConsistentRead=True
    )
    if not isinstance(response, dict):
        raise RuntimeError("Reponse DynamoDB inattendue")
    item = response.get("Item")
    return item if isinstance(item, dict) else {}


def _lexicographic_newer(pairs):
    expression = Attr(pairs[-1][0]).lt(pairs[-1][1])
    for index in range(len(pairs) - 2, -1, -1):
        field, value = pairs[index]
        expression = Attr(field).lt(value) | (Attr(field).eq(value) & expression)
    return expression


def _lexicographic_equal(pairs):
    expression = Attr(pairs[-1][0]).eq(pairs[-1][1])
    for index in range(len(pairs) - 2, -1, -1):
        field, value = pairs[index]
        expression = Attr(field).eq(value) & expression
    return expression


def _order_condition(candidate_tuple):
    pairs = list(
        zip(
            ("photo_event_time", "photo_modifie_le", "photo_entree", "photo_etag"),
            candidate_tuple,
        )
    )
    newer = _lexicographic_newer(pairs)
    equal_unclassified = _lexicographic_equal(pairs) & Attr(
        "classification_statut"
    ).not_exists()
    branches = [Attr("photo_modifie_le").not_exists(), newer, equal_unclassified]

    if candidate_tuple[0]:
        branches.append(Attr("photo_event_time").not_exists())
    else:
        rest = pairs[1:]
        rest_newer = _lexicographic_newer(rest)
        rest_equal_unclassified = _lexicographic_equal(rest) & Attr(
            "classification_statut"
        ).not_exists()
        branches.append(
            Attr("photo_event_time").not_exists()
            & (rest_newer | rest_equal_unclassified)
        )

    allow = branches[0]
    for branch in branches[1:]:
        allow = allow | branch

    statut_ok = Attr("statut").not_exists() | Attr("statut").eq("brouillon")
    return Attr("produit_id").not_exists() | (statut_ok & allow)


def _detect_labels(candidate):
    response = _get_rekognition_client().detect_labels(
        Image={
            "S3Object": {
                "Bucket": candidate["bucket"],
                "Name": candidate["key"],
            }
        },
        MinConfidence=_MIN_CONFIDENCE,
        MaxLabels=_MAX_LABELS,
    )
    if not isinstance(response, dict):
        raise RuntimeError("Reponse Rekognition inattendue")
    return response.get("Labels") or []


def _detect_moderation(candidate):
    response = _get_rekognition_client().detect_moderation_labels(
        Image={
            "S3Object": {
                "Bucket": candidate["bucket"],
                "Name": candidate["key"],
            }
        },
        MinConfidence=_MIN_CONFIDENCE,
    )
    if not isinstance(response, dict):
        raise RuntimeError("Reponse Rekognition inattendue")
    return response.get("Labels") or []


def _write_draft(candidate, object_info, decision, moderation):
    tuple_values = _candidate_tuple(candidate, object_info)
    now = _format_datetime(datetime.now(timezone.utc))

    set_values = {
        "depot_id": candidate["depot_id"],
        "statut": "brouillon",
        "modifie_le": now,
        "photo_entree": candidate["key"],
        "photo_etag": object_info["etag"],
        "photo_modifie_le": object_info["modifie_le"],
        "classification_statut": decision["classification_statut"],
        "etiquettes": decision["etiquettes"],
        "moderation_signalee": moderation["signalee"],
        "moderation_etiquettes": moderation["etiquettes"],
    }
    if_not_exists_values = {"cree_le": now}
    if object_info["vendeuse"]:
        if_not_exists_values["vendeuse"] = object_info["vendeuse"]

    remove_fields = []
    if candidate["event_time"]:
        set_values["photo_event_time"] = candidate["event_time"]
    else:
        remove_fields.append("photo_event_time")

    if decision["rayon_propose"] is not None:
        set_values["rayon_propose"] = decision["rayon_propose"]
        set_values["confiance_rayon"] = decision["confiance_rayon"]
    else:
        remove_fields.extend(["rayon_propose", "confiance_rayon"])

    attribute_names = {}
    attribute_values = {}
    assignments = []

    for field, value in if_not_exists_values.items():
        attribute_names[f"#{field}"] = field
        attribute_values[f":{field}"] = value
        assignments.append(f"#{field} = if_not_exists(#{field}, :{field})")
    for field, value in set_values.items():
        attribute_names[f"#{field}"] = field
        attribute_values[f":{field}"] = value
        assignments.append(f"#{field} = :{field}")

    update_expression = "SET " + ", ".join(assignments)
    if remove_fields:
        for field in remove_fields:
            attribute_names[f"#{field}"] = field
        update_expression += " REMOVE " + ", ".join(
            f"#{field}" for field in remove_fields
        )

    try:
        _get_table().update_item(
            Key={"produit_id": candidate["depot_id"]},
            UpdateExpression=update_expression,
            ConditionExpression=_order_condition(tuple_values),
            ExpressionAttributeNames=attribute_names,
            ExpressionAttributeValues=attribute_values,
            ReturnValues="NONE",
        )
    except Exception as exc:
        if _is_conditional_failed(exc):
            logger.info("Ecriture perdue face a une version plus recente ou protege")
            return False
        raise
    return True


def _process_record(record):
    candidate = _candidate_from_record(record)
    if candidate is None:
        return "ignore"

    object_info = _read_object(candidate)
    if object_info is None:
        return "ignore"

    item = _get_item(candidate["depot_id"])
    existing_statut = item.get("statut") if item else None
    if existing_statut is not None and existing_statut != "brouillon":
        logger.info("Produit non brouillon protege, evenement ignore")
        return "protege"

    candidate_tuple = _candidate_tuple(candidate, object_info)
    classification_present = isinstance(
        item.get("classification_statut"), str
    ) and bool(item.get("classification_statut").strip())
    if item and classification_present and _stored_tuple(item) >= candidate_tuple:
        logger.info("Doublon ou evenement ancien, ignore sans classification")
        return "ignore"

    decision = _decide_classification(_detect_labels(candidate))
    moderation = _moderation_result(_detect_moderation(candidate))

    if _write_draft(candidate, object_info, decision, moderation):
        return "ecrit"
    return "course_perdue"


def handler(event, context):
    records = event.get("Records") if isinstance(event, dict) else None
    if not isinstance(records, list):
        logger.warning("Evenement sans Records, ignore")
        return {"records": 0, "outcomes": []}

    outcomes = [_process_record(record) for record in records]
    return {"records": len(outcomes), "outcomes": outcomes}
