"""Lambda Jaay — transcription des vocaux (palier 6, D-10).

Deux points d'entree dans un meme module, destines a deux fonctions Lambda
distinctes au deploiement (ML-8) :
- handler_demarrer : evenements S3 sur entrees/<depot_id>/vocal.*,
  demarre un job Transcribe fr-FR determine par (depot_id, ETag vocal) ;
- handler_termine : evenements EventBridge Transcribe Job State Change,
  lit le transcript et met a jour le seul brouillon associe (produit_id =
  depot_id) avec le nom, le prix et l'unite extraits sans les inventer.

Aucune transcription reelle n'est effectuee par les tests : les clients AWS
y sont simules. Aucun produit publie n'est jamais modifie.
"""

import hashlib
import json
import logging
import os
import re
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import unquote, unquote_plus, urlparse

import boto3
from boto3.dynamodb.conditions import Attr

logger = logging.getLogger(__name__)

VOCABULAIRE_TERMES = (
    "bissap",
    "ditakh",
    "madd",
    "bouye",
    "thiouraye",
    "thiakry",
    "Casamance",
    "Dakar",
    "Tilène",
    "Médina",
    "Plateau",
    "Almadies",
    "Mermoz",
    "Sacré-Cœur",
    "Yoff",
    "Grand Yoff",
    "Pikine",
    "Guédiawaye",
    "Parcelles Assainies",
)

_DEFAULT_TABLE_NAME = "jaay-produits"
_DEFAULT_BUCKET_NAME = (
    "jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"
)
_DEFAULT_REGION = "eu-west-2"
_DEFAULT_VOCABULARY_NAME = "jaay-vocabulaire-fr"
_LANGUAGE_CODE = "fr-FR"
_MAX_AUDIO_BYTES = 10_485_760
_MAX_TRANSCRIPT_BYTES = 10_485_760

_EXTENSION_FORMATS = {
    "webm": "webm",
    "m4a": "mp4",
    "mp3": "mp3",
    "ogg": "ogg",
}
_EXTENSION_CONTENT_TYPES = {
    "webm": {"audio/webm"},
    "m4a": {"audio/mp4", "audio/x-m4a"},
    "mp3": {"audio/mpeg", "audio/mp3"},
    "ogg": {"audio/ogg", "audio/vorbis"},
}

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_JOB_NAME_RE = re.compile(
    r"jaay-([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})-[0-9a-f]{16}"
)

_S3_CLIENT = None
_TRANSCRIBE_CLIENT = None
_TABLE = None


class _PermanentIgnore(Exception):
    pass


class _IllisibleTranscript(Exception):
    pass


def _get_region():
    return os.environ.get("AWS_REGION") or _DEFAULT_REGION


def _get_s3_client():
    global _S3_CLIENT
    if _S3_CLIENT is None:
        _S3_CLIENT = boto3.client("s3", region_name=_get_region())
    return _S3_CLIENT


def _get_transcribe_client():
    global _TRANSCRIBE_CLIENT
    if _TRANSCRIBE_CLIENT is None:
        _TRANSCRIBE_CLIENT = boto3.client("transcribe", region_name=_get_region())
    return _TRANSCRIBE_CLIENT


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


def _vocabulary_name():
    value = os.environ.get("VOCABULARY_NAME", _DEFAULT_VOCABULARY_NAME)
    return value.strip() if isinstance(value, str) else _DEFAULT_VOCABULARY_NAME


def vocabulaire_csv():
    termes = list(dict.fromkeys(VOCABULAIRE_TERMES))
    return "\n".join(termes) + "\n"


def preparer_vocabulaire(bucket, key):
    """Prepare (ML-8) le vocabulaire personnalise depuis le fichier texte S3.

    N'est jamais appele par les handlers ni par les tests contre AWS reel.
    """
    response = _get_transcribe_client().create_vocabulary(
        VocabularyName=_vocabulary_name(),
        LanguageCode=_LANGUAGE_CODE,
        MediaFormat="txt",
        VocabularyFileUri=f"s3://{bucket}/{key}",
    )
    if not isinstance(response, dict):
        raise RuntimeError("Reponse Transcribe inattendue")
    return response


def _ascii_fold(value):
    normalized = unicodedata.normalize("NFKD", value)
    return normalized.encode("ascii", "ignore").decode("ascii")


def _error_code(exc):
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error") or {}
        if isinstance(error, dict):
            code = error.get("Code")
            if isinstance(code, str) and code:
                return code
    return ""


def _error_text(exc):
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error") or {}
        if isinstance(error, dict):
            message = error.get("Message")
            if isinstance(message, str) and message:
                return message
    return str(exc)


def _is_no_such_key(exc):
    return _error_code(exc) in {"NoSuchKey", "404", "ObjectNotFound"}


def _is_not_found_job(exc):
    if _error_code(exc) == "NotFoundException":
        return True
    text = _error_text(exc).lower()
    return _error_code(exc) == "BadRequestException" and (
        "does not exist" in text
        or "not found" in text
        or "couldn't be found" in text
        or "could not be found" in text
    )


def _is_conflict(exc):
    return _error_code(exc) == "ConflictException"


def _is_conditional_failed(exc):
    return _error_code(exc) == "ConditionalCheckFailedException"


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


def _normalize_etag(value):
    if not isinstance(value, str):
        return ""
    return value.strip().strip('"').lower()


def _format_datetime(value):
    if isinstance(value, str):
        parsed = _parse_datetime(value)
        if parsed is None:
            return ""
        value = parsed
    if not isinstance(value, datetime):
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def _parse_vocal_key(raw_key):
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
    extension = None
    for ext in _EXTENSION_FORMATS:
        if filename == f"vocal.{ext}":
            extension = ext
            break
    if extension is None:
        return None
    return depot_id, extension, decoded


def _parse_s3_uri(uri):
    if not isinstance(uri, str) or not uri.startswith("s3://"):
        return None
    rest = uri[5:]
    if "/" not in rest:
        return None
    bucket, key = rest.split("/", 1)
    if bucket != _bucket_name() or not key:
        return None
    return bucket, unquote(key)


def _transcript_location(uri, depot_id, job_name):
    """Accepte uniquement les sorties attendues liees a ce job.

    - s3://<bucket Jaay>/transcriptions/<depot_id>/<job_name>.json
    - HTTPS S3 du bucket Jaay (path-style ou virtual-hosted, region
      eu-west-2) vers la meme cle exacte, convertie en localisation S3
    - https://s3.eu-west-2.amazonaws.com/aws-transcribe-eu-west-2-prod/
      <compte>/<job_name>/<identifiant>/asrOutput.json (bucket gere,
      jobs demarres sans OutputBucketName)
    Toute autre forme (bucket etranger, autre prefixe, autre fichier,
    http, identifiants dans l'URL, fragment) est refusee.
    """
    if not isinstance(uri, str) or not uri:
        return None
    expected_key = f"transcriptions/{depot_id}/{job_name}.json"
    if uri.startswith("s3://"):
        parsed = _parse_s3_uri(uri)
        if parsed is None:
            return None
        bucket, key = parsed
        if bucket != _bucket_name() or key != expected_key:
            return None
        return ("s3", bucket, key)
    if uri.startswith("https://"):
        jaay_location = _jaay_https_s3_location(uri, expected_key)
        if jaay_location is not None:
            return jaay_location
        if _is_allowed_transcript_url(uri, job_name):
            return ("https", uri)
        return None
    return None


def _jaay_https_s3_location(uri, expected_key):
    """Convertit une URL HTTPS S3 du bucket Jaay en localisation controlee.

    Formes acceptees, uniquement avec la cle exacte attendue :
    - https://s3.eu-west-2.amazonaws.com/<bucket Jaay>/<cle>
    - https://<bucket Jaay>.s3.eu-west-2.amazonaws.com/<cle>
    La localisation retournee est lue via GetObject, jamais en HTTP.
    """
    try:
        parsed = urlparse(uri)
        port = parsed.port
    except ValueError:
        return None
    if parsed.username or parsed.password or parsed.fragment:
        return None
    if port is not None and port != 443:
        return None
    bucket = _bucket_name()
    host = (parsed.hostname or "").lower()
    path = unquote(parsed.path or "")
    if host == "s3.eu-west-2.amazonaws.com":
        parts = path.lstrip("/").split("/", 1)
        if len(parts) == 2 and parts[0] == bucket and parts[1] == expected_key:
            return ("s3", bucket, expected_key)
        return None
    if host == f"{bucket}.s3.eu-west-2.amazonaws.com" and path == f"/{expected_key}":
        return ("s3", bucket, expected_key)
    return None


def _is_allowed_transcript_url(uri, job_name):
    """Forme exacte des sorties gerees observees pour un job sans bucket.

    https://s3.eu-west-2.amazonaws.com/aws-transcribe-eu-west-2-prod/
        <compte>/&lt;job&gt;/&lt;identifiant&gt;/asrOutput.json
    (parametres de requete d'une URI temporaire toleres).
    """
    if not isinstance(uri, str) or not uri.startswith("https://"):
        return False
    try:
        parsed = urlparse(uri)
        port = parsed.port
    except ValueError:
        return False
    if parsed.username or parsed.password or parsed.fragment:
        return False
    if port is not None and port != 443:
        return False
    if (parsed.hostname or "").lower() != "s3.eu-west-2.amazonaws.com":
        return False
    parts = unquote(parsed.path or "").lstrip("/").split("/")
    return (
        len(parts) == 5
        and parts[0] == "aws-transcribe-eu-west-2-prod"
        and parts[1] == "535961305607"
        and parts[2] == job_name
        and re.fullmatch(r"[A-Za-z0-9_-]+", parts[3] or "") is not None
        and parts[4] == "asrOutput.json"
    )


class _TranscriptRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse toute redirection hors des URLs de transcript autorisees."""

    def __init__(self, depot_id, job_name):
        super().__init__()
        self._depot_id = depot_id
        self._job_name = job_name

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_allowed_transcript_url(newurl, self._job_name):
            raise _IllisibleTranscript("Redirection transcript refusee")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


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
    parsed = _parse_vocal_key(obj.get("key"))
    if parsed is None:
        return None
    depot_id, extension, key = parsed
    return {
        "bucket": bucket_name,
        "depot_id": depot_id,
        "extension": extension,
        "key": key,
        "event_etag": _normalize_etag(obj.get("eTag") or obj.get("etag")),
    }


def _candidate_from_media_uri(uri):
    parsed_uri = _parse_s3_uri(uri)
    if parsed_uri is None:
        return None
    bucket, key = parsed_uri
    parsed = _parse_vocal_key(key)
    if parsed is None:
        return None
    depot_id, extension, decoded_key = parsed
    return {
        "bucket": bucket,
        "depot_id": depot_id,
        "extension": extension,
        "key": decoded_key,
        "event_etag": "",
    }


def _close_body(body):
    close = getattr(body, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            logger.debug("Fermeture du corps S3 ignoree", exc_info=True)


def _read_vocal_object(candidate):
    try:
        response = _get_s3_client().get_object(
            Bucket=candidate["bucket"], Key=candidate["key"]
        )
    except Exception as exc:
        if _is_no_such_key(exc):
            return None
        raise

    if not isinstance(response, dict):
        raise RuntimeError("Reponse S3 inattendue")

    try:
        metadata = response.get("Metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        lowered = {str(name).lower(): value for name, value in metadata.items()}

        metadata_depot = _normalize_uuid(lowered.get("depot-id"))
        if metadata_depot is None or metadata_depot != candidate["depot_id"]:
            raise _PermanentIgnore("Metadonnee depot incoherente")

        content_type = response.get("ContentType")
        content_type = (
            content_type.split(";", 1)[0].strip().lower()
            if isinstance(content_type, str)
            else ""
        )
        if content_type not in _EXTENSION_CONTENT_TYPES[candidate["extension"]]:
            raise _PermanentIgnore("Type de contenu vocal incoherent")

        size = response.get("ContentLength")
        if isinstance(size, bool) or not isinstance(size, int):
            raise _PermanentIgnore("Taille de vocal invalide")
        if size < 1 or size > _MAX_AUDIO_BYTES:
            raise _PermanentIgnore("Taille de vocal hors limites")

        etag = _normalize_etag(response.get("ETag"))
        if not etag:
            raise _PermanentIgnore("ETag de vocal absent")
        if candidate["event_etag"] and etag != candidate["event_etag"]:
            raise _PermanentIgnore("Evenement vocal deja depasse pour cette cle")

        vendeuse_raw = lowered.get("vendeuse")
        vendeuse = vendeuse_raw.strip() if isinstance(vendeuse_raw, str) else ""

        return {
            "etag": etag,
            "modifie_le": _format_datetime(response.get("LastModified")),
            "vendeuse": vendeuse,
        }
    finally:
        _close_body(response.get("Body"))


def _nom_tache(candidate):
    digest = hashlib.sha256(candidate["etag"].encode("utf-8")).hexdigest()[:16]
    return f"jaay-{candidate['depot_id']}-{digest}"


def _depot_depuis_nom_tache(job_name):
    if not isinstance(job_name, str):
        return None
    match = _JOB_NAME_RE.fullmatch(job_name)
    if not match:
        return None
    return _normalize_uuid(match.group(1))


def _demarrer_pour_record(record):
    candidate = _candidate_from_record(record)
    if candidate is None:
        return "ignore"

    try:
        object_info = _read_vocal_object(candidate)
    except _PermanentIgnore:
        return "ignore"
    if object_info is None:
        return "ignore"

    candidate = dict(candidate, etag=object_info["etag"])
    job_name = _nom_tache(candidate)
    client = _get_transcribe_client()

    try:
        client.get_transcription_job(TranscriptionJobName=job_name)
        return "existant"
    except Exception as exc:
        if not _is_not_found_job(exc):
            raise

    params = {
        "TranscriptionJobName": job_name,
        "LanguageCode": _LANGUAGE_CODE,
        "MediaFormat": _EXTENSION_FORMATS[candidate["extension"]],
        "Media": {
            "MediaFileUri": f"s3://{candidate['bucket']}/{candidate['key']}"
        },
        "OutputBucketName": candidate["bucket"],
        "OutputKey": f"transcriptions/{candidate['depot_id']}/{job_name}.json",
    }
    vocabulary = _vocabulary_name()
    if vocabulary:
        params["Settings"] = {"VocabularyName": vocabulary}

    try:
        client.start_transcription_job(**params)
    except Exception as exc:
        if _is_conflict(exc):
            return "existant"
        raise
    return "demarre"


def handler_demarrer(event, context):
    records = event.get("Records") if isinstance(event, dict) else None
    if not isinstance(records, list):
        logger.warning("Evenement vocal sans Records, ignore")
        return {"records": 0, "outcomes": []}
    outcomes = [_demarrer_pour_record(record) for record in records]
    return {"records": len(outcomes), "outcomes": outcomes}


# --- Extraction structuree (aucune information inventee) ---

_NUMBER_WORDS = {
    "zero": 0,
    "un": 1,
    "une": 1,
    "deux": 2,
    "trois": 3,
    "quatre": 4,
    "cinq": 5,
    "six": 6,
    "sept": 7,
    "huit": 8,
    "neuf": 9,
    "dix": 10,
    "onze": 11,
    "douze": 12,
    "treize": 13,
    "quatorze": 14,
    "quinze": 15,
    "seize": 16,
    "vingt": 20,
    "vingts": 20,
    "trente": 30,
    "quarante": 40,
    "cinquante": 50,
    "soixante": 60,
    "__quatrevingt": 80,
}

_CURRENCY = r"(?:fcfa|francs?|€|f)"
_NUMBER_TOKEN = (
    r"(?:un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|"
    r"treize|quatorze|quinze|seize|vingt|vingts|trente|quarante|cinquante|"
    r"soixante|cent|cents|mille|million|millions|et)"
)

_UNIT_DISPLAY = {
    "kilo": "kilo",
    "kilogramme": "kilo",
    "gramme": "gramme",
    "litre": "litre",
    "sachet": "sachet",
    "pot": "pot",
    "paquet": "paquet",
    "sac": "sac",
    "boite": "boîte",
    "bouteille": "bouteille",
    "piece": "pièce",
    "douzaine": "douzaine",
    "unite": "unité",
    "botte": "botte",
}


def _parse_french_number_words(phrase):
    tokens = re.findall(r"[a-z]+", _ascii_fold(phrase).lower())
    if not tokens:
        return None
    processed = []
    index = 0
    while index < len(tokens):
        if (
            tokens[index] == "quatre"
            and index + 1 < len(tokens)
            and tokens[index + 1] in {"vingt", "vingts"}
        ):
            processed.append("__quatrevingt")
            index += 2
            continue
        processed.append(tokens[index])
        index += 1

    total = 0
    current = 0
    for token in processed:
        if token == "et":
            continue
        if token in _NUMBER_WORDS:
            current += _NUMBER_WORDS[token]
        elif token in {"cent", "cents"}:
            current = (current or 1) * 100
        elif token == "mille":
            current = (current or 1) * 1000
            total += current
            current = 0
        elif token in {"million", "millions"}:
            current = (current or 1) * 1_000_000
            total += current
            current = 0
        else:
            return None
    value = total + current
    return value if value > 0 else None


def _trouver_prix(texte):
    lower = texte.lower()
    candidates = []

    numeric_re = re.compile(
        r"(?<!\d)(\d{1,3}(?:[\s\u202f]\d{3})+|\d{1,3}(?:\.\d{3})+|\d+)"
        rf"\s*({_CURRENCY})\b",
        re.IGNORECASE,
    )
    for match in numeric_re.finditer(lower):
        digits = re.sub(r"[\s\u202f.]", "", match.group(1))
        try:
            candidates.append((match.start(), match.end(), int(digits)))
        except ValueError:
            continue

    word_re = re.compile(
        rf"\b({_NUMBER_TOKEN}(?:[- ]+{_NUMBER_TOKEN})*)\s*({_CURRENCY})\b",
        re.IGNORECASE,
    )
    for match in word_re.finditer(lower):
        value = _parse_french_number_words(match.group(1))
        if value is not None:
            candidates.append((match.start(), match.end(), value))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[2]))
    start, end, value = candidates[0]
    return value, start, end


def _trouver_unite(reste_normalise):
    matches = []
    container_re = re.compile(
        r"\b(sachet|pot|paquet|sac|boite|bouteille)"
        r"(?:\s+de\s+(\d+(?:[.,]\d+)?\s*(?:g|grammes?|kg|mg|ml|cl|l)))?\b"
    )
    for match in container_re.finditer(reste_normalise):
        display = _UNIT_DISPLAY[match.group(1)]
        if match.group(2):
            quantity = re.sub(r"\s+", " ", match.group(2).strip())
            display = f"{display} de {quantity}"
        matches.append((match.start(), display))

    simple_re = re.compile(
        r"\b(kilogrammes?|kilos?|grammes?|g|litres?|pieces?|douzaine|unites?|bottes?)\b"
    )
    for match in simple_re.finditer(reste_normalise):
        word = match.group(1)
        key = {
            "kilogramme": "kilogramme",
            "kilogrammes": "kilogramme",
            "kilo": "kilo",
            "kilos": "kilo",
            "gramme": "gramme",
            "grammes": "gramme",
            "g": "gramme",
            "litre": "litre",
            "litres": "litre",
            "piece": "piece",
            "pieces": "piece",
            "douzaine": "douzaine",
            "unite": "unite",
            "unites": "unite",
            "botte": "botte",
            "bottes": "botte",
        }[word]
        matches.append((match.start(), _UNIT_DISPLAY[key]))

    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    return matches[0][1]


def _normalized_words(texte):
    return [
        re.sub(r"[^a-z]", "", _ascii_fold(word).lower())
        for word in texte.split()
    ]


def _clean_product_name(segment):
    words = segment.strip().split()
    if not words:
        return None
    normalized = _normalized_words(segment)

    prefixes = [
        ["c", "est", "du"],
        ["c", "est", "de", "la"],
        ["c", "est"],
        ["ce", "est"],
        ["je", "vends"],
        ["on", "vend"],
        ["bonjour"],
        ["allo"],
        ["bonsoir"],
        ["voici"],
        ["du"],
        ["des"],
        ["de", "la"],
        ["le"],
        ["la"],
        ["les"],
    ]
    changed = True
    while changed and words:
        changed = False
        normalized = _normalized_words(" ".join(words))
        for prefix in prefixes:
            if normalized[: len(prefix)] == prefix:
                words = words[len(prefix) :]
                changed = True
                break

    if not words:
        return None
    normalized = _normalized_words(" ".join(words))
    rejected = {
        "voudrais",
        "voulais",
        "veux",
        "ceux",
        "cherche",
        "cherchez",
        "acheter",
        "commander",
    }
    if rejected.intersection(normalized):
        return None
    joined = " ".join(words).strip(" -–—:;,.!?\"'")
    if len(joined) < 2 or not any(char.isalpha() for char in joined):
        return None
    if re.search(r"\d", joined) and _trouver_prix(joined) is not None:
        return None
    return joined


def _extraire_nom(texte):
    segments = [part.strip() for part in re.split(r"[,.;:!?]", texte)]
    for segment in segments:
        if not segment:
            continue
        price = _trouver_prix(segment)
        candidate = segment[: price[1]].strip(" -–—:") if price else segment
        cleaned = _clean_product_name(candidate)
        if cleaned:
            return cleaned
    return None


def _extraire_champs(texte):
    result = {"nom_propose": None, "prix_propose": None, "unite_propose": None}
    if not isinstance(texte, str) or not texte.strip():
        return result

    price = _trouver_prix(texte)
    result["nom_propose"] = _extraire_nom(texte)
    if price is not None:
        value, _start, end = price
        result["prix_propose"] = value
        reste = _ascii_fold(texte[end:]).lower()
        result["unite_propose"] = _trouver_unite(reste)
    return result


def _transcript_text(document):
    if not isinstance(document, dict):
        return ""
    results = document.get("results")
    if not isinstance(results, dict):
        return ""

    transcripts = results.get("transcripts")
    if isinstance(transcripts, list):
        parts = []
        for entry in transcripts:
            if isinstance(entry, dict) and isinstance(entry.get("transcript"), str):
                if entry["transcript"].strip():
                    parts.append(entry["transcript"].strip())
        if parts:
            return " ".join(parts)

    items = results.get("items")
    if isinstance(items, list):
        parts = []
        for entry in items:
            if isinstance(entry, dict):
                for alternative in entry.get("alternatives") or []:
                    if isinstance(alternative, dict):
                        content = alternative.get("content")
                        if isinstance(content, str) and content.strip():
                            parts.append(content.strip())
                        break
        return " ".join(parts)
    return ""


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


def _audio_condition(candidate_tuple, job_name):
    pairs = list(
        zip(("audio_modifie_le", "audio_entree", "audio_etag"), candidate_tuple)
    )
    branches = [
        Attr("audio_modifie_le").not_exists(),
        _lexicographic_newer(pairs),
        _lexicographic_equal(pairs) & Attr("transcription_job_name").eq(job_name),
    ]
    allow = branches[0]
    for branch in branches[1:]:
        allow = allow | branch
    statut_ok = (
        Attr("statut").not_exists() | Attr("statut").eq("brouillon")
    )
    return statut_ok & allow


def _audio_tuple(item_or_candidate, is_item):
    if is_item:
        def text(field):
            value = item_or_candidate.get(field) if isinstance(item_or_candidate, dict) else None
            return value if isinstance(value, str) else ""

        return (text("audio_modifie_le"), text("audio_entree"), text("audio_etag"))
    return item_or_candidate


def _write_transcription(candidate, object_info, job_name, decision):
    if object_info is not None:
        candidate_tuple = (
            object_info["modifie_le"],
            candidate["key"],
            object_info["etag"],
        )
    else:
        candidate_tuple = ("", candidate["key"], "")

    now = _format_datetime(datetime.now(timezone.utc))
    set_values = {
        "depot_id": candidate["depot_id"],
        "statut": "brouillon",
        "modifie_le": now,
        "transcription_statut": decision["transcription_statut"],
        "transcription_job_name": job_name,
        "transcription_modifie_le": now,
        "audio_entree": candidate["key"],
    }
    if_not_exists_values = {"cree_le": now}
    if object_info is not None and object_info["vendeuse"]:
        if_not_exists_values["vendeuse"] = object_info["vendeuse"]

    remove_fields = []
    if object_info is not None:
        set_values["audio_etag"] = object_info["etag"]
        set_values["audio_modifie_le"] = object_info["modifie_le"]
    else:
        remove_fields.extend(["audio_etag", "audio_modifie_le"])

    if decision["transcription_statut"] == "terminee":
        set_values["transcription_texte"] = decision["transcription_texte"]
    else:
        remove_fields.append("transcription_texte")

    extracted = decision.get("champs") or {}
    for field in ("nom_propose", "prix_propose", "unite_propose"):
        if extracted.get(field) is not None:
            set_values[field] = extracted[field]
        else:
            remove_fields.append(field)

    if decision.get("transcription_erreur"):
        set_values["transcription_erreur"] = decision["transcription_erreur"][:500]
    else:
        remove_fields.append("transcription_erreur")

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
            ConditionExpression=_audio_condition(candidate_tuple, job_name),
            ExpressionAttributeNames=attribute_names,
            ExpressionAttributeValues=attribute_values,
            ReturnValues="NONE",
        )
    except Exception as exc:
        if _is_conditional_failed(exc):
            logger.info("Ecriture transcription perdue face a une version protegee")
            return False
        raise
    return True


def _read_transcript_bytes(location, depot_id, job_name):
    if location[0] == "s3":
        _, bucket, key = location
        try:
            response = _get_s3_client().get_object(Bucket=bucket, Key=key)
        except Exception as exc:
            if _is_no_such_key(exc):
                raise _IllisibleTranscript("Transcript absent") from exc
            raise
        if not isinstance(response, dict):
            raise _IllisibleTranscript("Reponse S3 transcript inattendue")
        body = response.get("Body")
        try:
            raw = body.read(_MAX_TRANSCRIPT_BYTES + 1) if body is not None else b""
        finally:
            _close_body(body)
    else:
        handler = _TranscriptRedirectHandler(depot_id, job_name)
        try:
            response = urllib.request.build_opener(handler).open(location[1], timeout=30)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise _IllisibleTranscript("Transcript HTTPS absent") from exc
            raise
        try:
            raw = response.read(_MAX_TRANSCRIPT_BYTES + 1)
        finally:
            _close_body(response)
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if not isinstance(raw, (bytes, bytearray)):
        raise _IllisibleTranscript("Corps de transcript inexploitable")
    if len(raw) > _MAX_TRANSCRIPT_BYTES:
        raise _IllisibleTranscript("Transcript trop volumineux")
    return bytes(raw)


def _read_transcript_text(location, depot_id, job_name):
    raw = _read_transcript_bytes(location, depot_id, job_name)
    try:
        document = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise _IllisibleTranscript("Transcript JSON illisible") from exc

    text = _transcript_text(document).strip()
    if not text:
        raise _IllisibleTranscript("Transcript vide")
    return text


def _traiter_completion(job_name):
    client = _get_transcribe_client()
    try:
        job_response = client.get_transcription_job(TranscriptionJobName=job_name)
    except Exception as exc:
        if _is_not_found_job(exc):
            logger.info("Job Transcribe introuvable, evenement ignore")
            return "ignore"
        raise

    if not isinstance(job_response, dict):
        raise RuntimeError("Reponse Transcribe inattendue")
    job = job_response.get("TranscriptionJob")
    if not isinstance(job, dict):
        raise RuntimeError("Reponse Transcribe inattendue")

    status = str(job.get("TranscriptionJobStatus") or "").upper()
    if status not in {"COMPLETED", "FAILED"}:
        return "ignore"

    media = job.get("Media") if isinstance(job.get("Media"), dict) else {}
    candidate = _candidate_from_media_uri(media.get("MediaFileUri"))
    if candidate is None:
        return "ignore"

    job_depot = _depot_depuis_nom_tache(job_name)
    if job_depot is not None and job_depot != candidate["depot_id"]:
        return "ignore"

    try:
        object_info = _read_vocal_object(candidate)
    except _PermanentIgnore:
        return "ignore"

    item = _get_item(candidate["depot_id"])
    existing_statut = item.get("statut") if item else None
    if existing_statut is not None and existing_statut != "brouillon":
        return "protege"

    if object_info is not None:
        candidate_tuple = (
            object_info["modifie_le"],
            candidate["key"],
            object_info["etag"],
        )
        if item and item.get("transcription_job_name") == job_name:
            return "ignore"
        if item and _audio_tuple(item, True) > candidate_tuple:
            return "ignore"
    elif item and item.get("transcription_job_name") == job_name:
        return "ignore"

    if status == "FAILED":
        reason = job.get("FailureReason")
        decision = {
            "transcription_statut": "echec",
            "transcription_texte": None,
            "champs": {},
            "transcription_erreur": reason if isinstance(reason, str) and reason else None,
        }
    else:
        transcript = job.get("Transcript") if isinstance(job.get("Transcript"), dict) else {}
        location = _transcript_location(
            transcript.get("TranscriptFileUri"), candidate["depot_id"], job_name
        )
        if location is None:
            decision = {
                "transcription_statut": "illisible",
                "transcription_texte": None,
                "champs": {},
                "transcription_erreur": None,
            }
        else:
            try:
                text = _read_transcript_text(location, candidate["depot_id"], job_name)
            except _IllisibleTranscript:
                decision = {
                    "transcription_statut": "illisible",
                    "transcription_texte": None,
                    "champs": {},
                    "transcription_erreur": None,
                }
            else:
                decision = {
                    "transcription_statut": "terminee",
                    "transcription_texte": text,
                    "champs": _extraire_champs(text),
                    "transcription_erreur": None,
                }

    if _write_transcription(candidate, object_info, job_name, decision):
        return "ecrit"
    return "course_perdue"


def handler_termine(event, context):
    detail = event.get("detail") if isinstance(event, dict) else None
    if not isinstance(detail, dict):
        logger.warning("Evenement Transcribe sans detail, ignore")
        return {"outcome": "ignore"}
    job_name = detail.get("TranscriptionJobName") or detail.get("transcriptionJobName")
    if not isinstance(job_name, str) or not job_name.strip():
        return {"outcome": "ignore"}
    return {"outcome": _traiter_completion(job_name)}
