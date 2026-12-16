"""Lambda Jaay — catalogue public (palier 4).

Lit uniquement les produits publies via l'index DynamoDB
``statut-cree_le-index`` et retourne le document JSON defini par D-04.
Aucune ecriture, aucun acces S3, aucun secret.
"""

import json
import logging
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger(__name__)

RAYONS = (
    {"id": "fruits-legumes", "nom": "Fruits et légumes"},
    {"id": "epices", "nom": "Épices"},
    {"id": "tissus", "nom": "Tissus"},
    {"id": "artisanat", "nom": "Artisanat"},
    {"id": "cosmetiques", "nom": "Cosmétiques"},
)
RAYON_IDS = {rayon["id"] for rayon in RAYONS}

_DEFAULT_TABLE_NAME = "jaay-produits"
_DEFAULT_INDEX_NAME = "statut-cree_le-index"
_DEFAULT_PUBLIC_BASE_URL = "https://d126fphxnsq0s8.cloudfront.net"

_TABLE = None


def _get_table():
    global _TABLE
    if _TABLE is None:
        table_name = os.environ.get("TABLE_NAME", _DEFAULT_TABLE_NAME)
        _TABLE = boto3.resource("dynamodb").Table(table_name)
    return _TABLE


def _is_nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def _to_price(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _photo_url(value):
    if value is None:
        return None
    key = None
    if isinstance(value, str):
        key = value.strip()
    elif isinstance(value, dict):
        candidate = value.get("cle") or value.get("key")
        if _is_nonempty_text(candidate):
            key = candidate.strip()
    if not key or not key.startswith("produits/"):
        return None
    base_url = os.environ.get("PUBLIC_BASE_URL", _DEFAULT_PUBLIC_BASE_URL).rstrip("/")
    return f"{base_url}/{key.lstrip('/')}"


def _map_product(item):
    if not isinstance(item, dict) or item.get("statut") != "publie":
        return None

    product_id = item.get("produit_id") or item.get("id")
    nom = item.get("nom")
    rayon = item.get("rayon")
    prix = _to_price(item.get("prix"))
    unite = item.get("unite")
    vendeuse = item.get("vendeuse")
    description = item.get("description")

    if not _is_nonempty_text(product_id):
        return None
    if not _is_nonempty_text(nom):
        return None
    if rayon not in RAYON_IDS:
        return None
    if prix is None or prix <= 0:
        return None
    if not _is_nonempty_text(unite):
        return None
    if not _is_nonempty_text(vendeuse):
        return None
    if not _is_nonempty_text(description):
        return None

    return {
        "id": product_id,
        "nom": nom,
        "rayon": rayon,
        "prix": prix,
        "unite": unite,
        "vendeuse": vendeuse,
        "description": description,
        "photo": _photo_url(item.get("photo")),
    }


def _is_demonstration():
    value = os.environ.get("DEMONSTRATION", "true").strip().lower()
    return value in {"1", "true", "yes", "oui"}


def _fetch_published_products():
    table = _get_table()
    index_name = os.environ.get("INDEX_NAME", _DEFAULT_INDEX_NAME)
    products = []
    start_key = None

    while True:
        kwargs = {
            "IndexName": index_name,
            "KeyConditionExpression": Key("statut").eq("publie"),
        }
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        response = table.query(**kwargs)
        for item in response.get("Items", []):
            mapped = _map_product(item)
            if mapped is not None:
                products.append(mapped)
        start_key = response.get("LastEvaluatedKey")
        if not start_key:
            break

    return products


def _response(status_code, payload, cache_control, extra_headers=None):
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": cache_control,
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
    return _response(
        status_code,
        {"erreur": message},
        "no-store",
        extra_headers=extra_headers,
    )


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
            return _response(204, None, "no-store")
        if method != "GET":
            return _error(405, "Méthode non autorisée", {"Allow": "GET, OPTIONS"})
        return _response(200, {"statut": "ok"}, "no-store")

    if path not in ("", "/"):
        return _error(404, "Introuvable")

    if method == "OPTIONS":
        return _response(204, None, "no-store")
    if method != "GET":
        return _error(405, "Méthode non autorisée", {"Allow": "GET, OPTIONS"})

    try:
        products = _fetch_published_products()
    except Exception:
        logger.exception("Echec de lecture du catalogue DynamoDB")
        return _error(502, "Catalogue indisponible")

    payload = {
        "demonstration": _is_demonstration(),
        "rayons": [dict(rayon) for rayon in RAYONS],
        "produits": products,
    }
    return _response(200, payload, "public, max-age=60")
