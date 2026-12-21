"""Tests locaux de la Lambda jaay-transcription, AWS simule, sans AWS.

Aucune transcription reelle n'est effectuee dans ces tests.
"""

import copy
import importlib.util
import json
import os
import re
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path


BUCKET = "jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"
DEPOT_ID = "11111111-2222-4333-8444-555555555555"
OTHER_ID = "22222222-3333-4444-8444-555555555555"
MODIF = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
VOCAL_KEY = f"entrees/{DEPOT_ID}/vocal.webm"


class FakeClientError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.response = {"Error": {"Code": code, "Message": message or code}}


class FakeBody:
    def __init__(self, data=b"audio"):
        self._data = data
        self.closed = False

    def read(self, *args, **kwargs):
        return self._data

    def close(self):
        self.closed = True


class FakeS3Client:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.error = None

    def get_object(self, Bucket, Key):
        self.calls.append({"Bucket": Bucket, "Key": Key})
        if self.error is not None:
            raise self.error
        spec = self.objects.get(Key)
        if spec is None:
            raise FakeClientError("NoSuchKey")
        return {
            "Body": FakeBody(spec["body"]),
            "Metadata": dict(spec["metadata"]),
            "ContentType": spec["content_type"],
            "ContentLength": spec["size"],
            "ETag": f'"{spec["etag"]}"',
            "LastModified": spec["last_modified"],
        }


class FakeTranscribeClient:
    def __init__(self):
        self.jobs = {}
        self.calls = []
        self.vocabulary_calls = []

    def get_transcription_job(self, TranscriptionJobName):
        self.calls.append({"api": "get_transcription_job", "name": TranscriptionJobName})
        job = self.jobs.get(TranscriptionJobName)
        if job is None:
            raise FakeClientError("NotFoundException", "job does not exist")
        return {"TranscriptionJob": copy.deepcopy(job)}

    def start_transcription_job(self, **kwargs):
        self.calls.append({"api": "start_transcription_job", "params": copy.deepcopy(kwargs)})
        name = kwargs["TranscriptionJobName"]
        if name in self.jobs:
            raise FakeClientError("ConflictException", "job already exists")
        self.jobs[name] = {
            "TranscriptionJobName": name,
            "TranscriptionJobStatus": "IN_PROGRESS",
            "LanguageCode": kwargs["LanguageCode"],
            "Media": copy.deepcopy(kwargs["Media"]),
            "VocabularyName": (kwargs.get("Settings") or {}).get("VocabularyName"),
            "_output_bucket": kwargs["OutputBucketName"],
            "_output_prefix": kwargs.get("OutputKeyPrefix"),
        }
        return {"TranscriptionJob": copy.deepcopy(self.jobs[name])}

    def create_vocabulary(self, **kwargs):
        self.vocabulary_calls.append(copy.deepcopy(kwargs))
        return {
            "VocabularyName": kwargs["VocabularyName"],
            "VocabularyState": "READY",
        }

    def start_calls(self):
        return [c["params"] for c in self.calls if c["api"] == "start_transcription_job"]


class FakeAttr:
    def __init__(self, path=None, op=None, value=None, left=None, right=None):
        self.path = path
        self.op = op
        self.value = value
        self.left = left
        self.right = right

    def eq(self, value):
        return FakeAttr(path=self.path, op="eq", value=value)

    def lt(self, value):
        return FakeAttr(path=self.path, op="lt", value=value)

    def not_exists(self):
        return FakeAttr(path=self.path, op="not_exists")

    def exists(self):
        return FakeAttr(path=self.path, op="exists")

    def __and__(self, other):
        return FakeAttr(op="AND", left=self, right=other)

    def __or__(self, other):
        return FakeAttr(op="OR", left=self, right=other)


def _eval_condition(condition, item):
    if condition.op == "AND":
        return _eval_condition(condition.left, item) and _eval_condition(
            condition.right, item
        )
    if condition.op == "OR":
        return _eval_condition(condition.left, item) or _eval_condition(
            condition.right, item
        )
    if condition.op == "not_exists":
        return condition.path not in item
    if condition.op == "exists":
        return condition.path in item
    if condition.op == "eq":
        return condition.path in item and item[condition.path] == condition.value
    if condition.op == "lt":
        return condition.path in item and item[condition.path] < condition.value
    raise AssertionError(f"Condition simulée inconnue: {condition.op}")


def _split_top_level(text):
    parts = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


class FakeTable:
    def __init__(self):
        self.items = {}
        self.get_calls = []
        self.update_calls = []
        self.get_error = None
        self.update_error = None

    def get_item(self, Key=None, ConsistentRead=None):
        self.get_calls.append({"Key": dict(Key or {}), "ConsistentRead": ConsistentRead})
        if self.get_error is not None:
            raise self.get_error
        item = self.items.get(Key["produit_id"])
        return {"Item": copy.deepcopy(item)} if item is not None else {}

    def update_item(self, **kwargs):
        self.update_calls.append(copy.deepcopy(kwargs))
        if self.update_error is not None:
            raise self.update_error
        produit_id = kwargs["Key"]["produit_id"]
        current = copy.deepcopy(self.items.get(produit_id, {}))
        if not _eval_condition(kwargs["ConditionExpression"], current):
            raise FakeClientError("ConditionalCheckFailedException")
        self._apply_update(current, kwargs)
        self.items[produit_id] = current
        return {}

    @staticmethod
    def _apply_update(item, kwargs):
        for field, value in kwargs["Key"].items():
            item.setdefault(field, value)
        expression = kwargs["UpdateExpression"]
        names = kwargs["ExpressionAttributeNames"]
        values = kwargs["ExpressionAttributeValues"]
        body = expression[4:] if expression.startswith("SET ") else expression
        remove_text = ""
        remove_index = body.find(" REMOVE ")
        if remove_index >= 0:
            remove_text = body[remove_index + len(" REMOVE ") :]
            body = body[:remove_index]

        for assignment in _split_top_level(body):
            match = re.fullmatch(
                r"#([A-Za-z0-9_]+) = if_not_exists\(#([A-Za-z0-9_]+), :([A-Za-z0-9_]+)\)",
                assignment,
            )
            if match:
                field = names[f"#{match.group(1)}"]
                if field not in item:
                    item[field] = copy.deepcopy(values[f":{match.group(3)}"])
                continue
            match = re.fullmatch(r"#([A-Za-z0-9_]+) = :([A-Za-z0-9_]+)", assignment)
            if not match:
                raise AssertionError(f"Assignment simulée inconnue: {assignment}")
            field = names[f"#{match.group(1)}"]
            item[field] = copy.deepcopy(values[f":{match.group(2)}"])

        for placeholder in _split_top_level(remove_text):
            item.pop(names[placeholder.strip()], None)


class FakeResource:
    def Table(self, name):
        assert name == "jaay-produits"
        return FAKE_TABLE


FAKE_S3_CLIENT = FakeS3Client()
FAKE_TRANSCRIBE_CLIENT = FakeTranscribeClient()
FAKE_TABLE = FakeTable()
FAKE_CLIENT_CALLS = []


def fake_boto3_client(service, **kwargs):
    FAKE_CLIENT_CALLS.append({"service": service, **kwargs})
    if service == "s3":
        return FAKE_S3_CLIENT
    if service == "transcribe":
        return FAKE_TRANSCRIBE_CLIENT
    raise AssertionError(f"Service simulé inconnu: {service}")


def fake_boto3_resource(service, **kwargs):
    assert service == "dynamodb"
    return FakeResource()


fake_boto3 = types.ModuleType("boto3")
fake_boto3.client = fake_boto3_client
fake_boto3.resource = fake_boto3_resource
sys.modules["boto3"] = fake_boto3

fake_dynamodb = types.ModuleType("boto3.dynamodb")
fake_conditions = types.ModuleType("boto3.dynamodb.conditions")
fake_conditions.Attr = FakeAttr
fake_dynamodb.conditions = fake_conditions
fake_boto3.dynamodb = fake_dynamodb
sys.modules["boto3.dynamodb"] = fake_dynamodb
sys.modules["boto3.dynamodb.conditions"] = fake_conditions

TRANSCRIPTION_PATH = Path(__file__).with_name("transcription.py")


def load_transcription():
    spec = importlib.util.spec_from_file_location(
        "transcription_under_test", TRANSCRIPTION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TranscriptionLambdaTests(unittest.TestCase):
    def setUp(self):
        FAKE_S3_CLIENT.objects = {}
        FAKE_S3_CLIENT.calls = []
        FAKE_S3_CLIENT.error = None
        FAKE_TRANSCRIBE_CLIENT.jobs = {}
        FAKE_TRANSCRIBE_CLIENT.calls = []
        FAKE_TRANSCRIBE_CLIENT.vocabulary_calls = []
        FAKE_TABLE.items = {}
        FAKE_TABLE.get_calls = []
        FAKE_TABLE.update_calls = []
        FAKE_TABLE.get_error = None
        FAKE_TABLE.update_error = None
        FAKE_CLIENT_CALLS.clear()
        os.environ["AWS_REGION"] = "eu-west-2"
        os.environ["BUCKET_NAME"] = BUCKET
        os.environ["TABLE_NAME"] = "jaay-produits"
        os.environ.pop("VOCABULARY_NAME", None)
        self.module = load_transcription()
        self.add_vocal()

    def add_vocal(
        self,
        key=VOCAL_KEY,
        etag="etag-webm",
        content_type="audio/webm",
        size=6543,
        last_modified=MODIF,
        metadata_depot=DEPOT_ID,
        vendeuse="awa",
    ):
        FAKE_S3_CLIENT.objects[key] = {
            "etag": etag,
            "content_type": content_type,
            "size": size,
            "body": b"audio",
            "last_modified": last_modified,
            "metadata": {"depot-id": metadata_depot, "vendeuse": vendeuse},
        }

    def make_s3_event(self, key=VOCAL_KEY, etag="etag-webm", bucket=BUCKET):
        return {
            "Records": [
                {
                    "eventName": "ObjectCreated:Post",
                    "eventTime": "2026-12-20T10:00:00.100Z",
                    "s3": {
                        "bucket": {"name": bucket},
                        "object": {"key": key, "eTag": etag, "size": 6543},
                    },
                }
            ]
        }

    def make_completion_event(self, job_name):
        return {
            "detail-type": "Transcribe Job State Change",
            "detail": {
                "TranscriptionJobName": job_name,
                "JobStatus": "COMPLETED",
            },
        }

    def stored_draft(self, **overrides):
        item = {
            "produit_id": DEPOT_ID,
            "depot_id": DEPOT_ID,
            "statut": "brouillon",
            "cree_le": "2026-12-20T09:00:00Z",
            "vendeuse": "awa",
            "photo_entree": f"entrees/{DEPOT_ID}/photo.jpg",
            "classification_statut": "classe",
            "rayon_propose": "fruits-legumes",
            "nom": "Mangues de Casamance",
            "prix": 1000,
        }
        item.update(overrides)
        FAKE_TABLE.items[DEPOT_ID] = item
        return item

    def start_job(self, key=VOCAL_KEY, etag="etag-webm"):
        result = self.module.handler_demarrer(
            self.make_s3_event(key=key, etag=etag), None
        )
        self.assertEqual(result["outcomes"], ["demarre"])
        return FAKE_TRANSCRIBE_CLIENT.start_calls()[-1]["TranscriptionJobName"]

    def finish_job(self, job_name, text=None, status="COMPLETED", failure=None, raw=None, transcript_uri=None, write_object=True):
        job = FAKE_TRANSCRIBE_CLIENT.jobs[job_name]
        job["TranscriptionJobStatus"] = status
        if failure:
            job["FailureReason"] = failure
        if status == "COMPLETED":
            key = f"transcriptions/{DEPOT_ID}/{job_name}.json"
            if raw is not None:
                body = raw
            else:
                body = json.dumps(
                    {"results": {"transcripts": [{"transcript": text or ""}]}}
                ).encode("utf-8")
            if write_object:
                FAKE_S3_CLIENT.objects[key] = {
                    "etag": "etag-transcript",
                    "content_type": "application/json",
                    "size": len(body),
                    "body": body,
                    "last_modified": MODIF,
                    "metadata": {},
                }
            job["Transcript"] = {"TranscriptFileUri": transcript_uri or f"s3://{BUCKET}/{key}"}
        return self.module.handler_termine(self.make_completion_event(job_name), None)

    # --- Extraction pure ---

    def test_extract_mangues_mille_francs_kilo(self):
        champs = self.module._extraire_champs(
            "Mangues de Casamance, mille francs le kilo"
        )
        self.assertEqual(champs["nom_propose"], "Mangues de Casamance")
        self.assertEqual(champs["prix_propose"], 1000)
        self.assertEqual(champs["unite_propose"], "kilo")

    def test_extract_numeric_grouped_price_and_container_unit(self):
        champs = self.module._extraire_champs(
            "Bissap rouge, 1 500 F le sachet de 250 g"
        )
        self.assertEqual(champs["nom_propose"], "Bissap rouge")
        self.assertEqual(champs["prix_propose"], 1500)
        self.assertEqual(champs["unite_propose"], "sachet de 250 g")

    def test_extract_word_numbers_piece_and_thousands(self):
        champs = self.module._extraire_champs(
            "Pagne wax, neuf mille francs la pièce"
        )
        self.assertEqual(champs["prix_propose"], 9000)
        self.assertEqual(champs["unite_propose"], "pièce")

        champs2 = self.module._extraire_champs(
            "Bissap, mille cinq cents francs le paquet"
        )
        self.assertEqual(champs2["prix_propose"], 1500)
        self.assertEqual(champs2["unite_propose"], "paquet")

    def test_no_price_is_never_invented(self):
        champs = self.module._extraire_champs("Mangues de Casamance, très fraîches")
        self.assertEqual(champs["nom_propose"], "Mangues de Casamance")
        self.assertIsNone(champs["prix_propose"])
        self.assertIsNone(champs["unite_propose"])

    def test_request_sentence_does_not_invent_product(self):
        champs = self.module._extraire_champs("Bonjour, je voudrais des mangues")
        self.assertIsNone(champs["nom_propose"])
        self.assertIsNone(champs["prix_propose"])

    def test_vocabulary_contains_required_terms(self):
        termes = [line.strip() for line in self.module.vocabulaire_csv().splitlines()]
        folded = {t.lower() for t in termes}
        for required in [
            "bissap",
            "ditakh",
            "madd",
            "bouye",
            "thiouraye",
            "thiakry",
            "dakar",
            "tilène",
            "médina",
        ]:
            self.assertIn(required, folded)
        self.assertEqual(len(termes), len(set(termes)))

    # --- Demarrage ---

    def test_start_job_fr_fr_with_vocabulary_and_s3_output(self):
        result = self.module.handler_demarrer(self.make_s3_event(), None)
        self.assertEqual(result["outcomes"], ["demarre"])
        params = FAKE_TRANSCRIBE_CLIENT.start_calls()[0]
        self.assertEqual(params["LanguageCode"], "fr-FR")
        self.assertEqual(params["MediaFormat"], "webm")
        self.assertNotIn("VocabularyName", params)
        self.assertEqual(params["Settings"], {"VocabularyName": "jaay-vocabulaire-fr"})
        self.assertEqual(
            params["Media"]["MediaFileUri"], f"s3://{BUCKET}/{VOCAL_KEY}"
        )
        self.assertEqual(params["OutputBucketName"], BUCKET)
        self.assertNotIn("OutputKeyPrefix", params)
        self.assertEqual(
            params["OutputKey"],
            f"transcriptions/{DEPOT_ID}/{params['TranscriptionJobName']}.json",
        )
        self.assertTrue(params["TranscriptionJobName"].startswith(f"jaay-{DEPOT_ID}-"))
        self.assertEqual(FAKE_CLIENT_CALLS[0]["region_name"], "eu-west-2")

    def test_start_transcription_job_exact_arguments(self):
        job_name = self.start_job()
        params = FAKE_TRANSCRIBE_CLIENT.start_calls()[-1]
        self.assertEqual(
            params,
            {
                "TranscriptionJobName": job_name,
                "LanguageCode": "fr-FR",
                "MediaFormat": "webm",
                "Media": {"MediaFileUri": f"s3://{BUCKET}/{VOCAL_KEY}"},
                "OutputBucketName": BUCKET,
                "OutputKey": f"transcriptions/{DEPOT_ID}/{job_name}.json",
                "Settings": {"VocabularyName": "jaay-vocabulaire-fr"},
            },
        )

    def test_duplicate_start_returns_existant_without_second_start(self):
        first = self.module.handler_demarrer(self.make_s3_event(), None)
        second = self.module.handler_demarrer(self.make_s3_event(), None)
        self.assertEqual(first["outcomes"], ["demarre"])
        self.assertEqual(second["outcomes"], ["existant"])
        self.assertEqual(len(FAKE_TRANSCRIBE_CLIENT.start_calls()), 1)

    def test_start_proceeds_when_job_check_says_couldnt_be_found(self):
        original_get = FAKE_TRANSCRIBE_CLIENT.get_transcription_job

        def raising_get(TranscriptionJobName=None):
            raise FakeClientError(
                "BadRequestException", "The requested job couldn't be found."
            )

        FAKE_TRANSCRIBE_CLIENT.get_transcription_job = raising_get
        try:
            result = self.module.handler_demarrer(self.make_s3_event(), None)
        finally:
            FAKE_TRANSCRIBE_CLIENT.get_transcription_job = original_get
        self.assertEqual(result["outcomes"], ["demarre"])
        self.assertEqual(len(FAKE_TRANSCRIBE_CLIENT.start_calls()), 1)

    def test_photo_event_is_ignored(self):
        key = f"entrees/{DEPOT_ID}/photo.jpg"
        result = self.module.handler_demarrer(self.make_s3_event(key=key), None)
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_S3_CLIENT.calls, [])
        self.assertEqual(FAKE_TRANSCRIBE_CLIENT.calls, [])

    def test_metadata_mismatch_is_ignored(self):
        self.add_vocal(metadata_depot=OTHER_ID)
        result = self.module.handler_demarrer(self.make_s3_event(), None)
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_TRANSCRIBE_CLIENT.start_calls(), [])

    def test_event_etag_mismatch_is_ignored(self):
        result = self.module.handler_demarrer(
            self.make_s3_event(etag="ancien-etag"), None
        )
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_TRANSCRIBE_CLIENT.start_calls(), [])

    def test_media_format_mapping_from_extensions(self):
        cases = [
            ("m4a", "audio/x-m4a", "mp4"),
            ("mp3", "audio/mpeg", "mp3"),
            ("ogg", "audio/ogg", "ogg"),
        ]
        for ext, content_type, expected_format in cases:
            with self.subTest(ext=ext):
                key = f"entrees/{DEPOT_ID}/vocal.{ext}"
                etag = f"etag-{ext}"
                self.add_vocal(key=key, etag=etag, content_type=content_type)
                result = self.module.handler_demarrer(
                    self.make_s3_event(key=key, etag=etag), None
                )
                self.assertEqual(result["outcomes"], ["demarre"])
                self.assertEqual(
                    FAKE_TRANSCRIBE_CLIENT.start_calls()[-1]["MediaFormat"],
                    expected_format,
                )

    # --- Completion ---

    def test_completed_updates_existing_draft_and_preserves_fields(self):
        self.stored_draft()
        job_name = self.start_job()
        result = self.finish_job(
            job_name, text="Mangues de Casamance, mille francs le kilo"
        )
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["statut"], "brouillon")
        self.assertEqual(item["transcription_statut"], "terminee")
        self.assertEqual(item["nom_propose"], "Mangues de Casamance")
        self.assertEqual(item["prix_propose"], 1000)
        self.assertEqual(item["unite_propose"], "kilo")
        self.assertEqual(item["audio_entree"], VOCAL_KEY)
        self.assertEqual(item["audio_etag"], "etag-webm")
        self.assertEqual(item["transcription_job_name"], job_name)
        # Champs P5 / metier preserves
        self.assertEqual(item["classification_statut"], "classe")
        self.assertEqual(item["photo_entree"], f"entrees/{DEPOT_ID}/photo.jpg")
        self.assertEqual(item["nom"], "Mangues de Casamance")
        self.assertEqual(item["prix"], 1000)
        self.assertEqual(item["cree_le"], "2026-12-20T09:00:00Z")

    def test_vocal_without_photo_creates_minimal_draft(self):
        job_name = self.start_job()
        result = self.finish_job(
            job_name, text="Beurre de karité, deux mille francs le pot"
        )
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["statut"], "brouillon")
        self.assertEqual(item["transcription_statut"], "terminee")
        self.assertEqual(item["nom_propose"], "Beurre de karité")
        self.assertEqual(item["prix_propose"], 2000)
        self.assertEqual(item["unite_propose"], "pot")
        self.assertNotIn("classification_statut", item)
        self.assertNotIn("photo_entree", item)
        self.assertEqual(item["vendeuse"], "awa")

    def test_published_draft_is_protected(self):
        original = self.stored_draft(statut="publie")
        before = copy.deepcopy(original)
        job_name = self.start_job()
        result = self.finish_job(job_name, text="Mangues, mille francs le kilo")
        self.assertEqual(result["outcome"], "protege")
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID], before)
        transcript_calls = [
            c for c in FAKE_S3_CLIENT.calls if c["Key"].startswith("transcriptions/")
        ]
        self.assertEqual(transcript_calls, [])

    def test_failed_job_marks_echec_and_removes_stale_extraction(self):
        self.stored_draft(
            transcription_statut="terminee",
            transcription_texte="ancien texte",
            nom_propose="Ancien",
            prix_propose=500,
            unite_propose="kilo",
        )
        job_name = self.start_job()
        result = self.finish_job(job_name, status="FAILED", failure="audio illisible")
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["transcription_statut"], "echec")
        self.assertEqual(item["transcription_erreur"], "audio illisible")
        self.assertNotIn("transcription_texte", item)
        self.assertNotIn("nom_propose", item)
        self.assertNotIn("prix_propose", item)

    def test_illisible_transcript_json(self):
        job_name = self.start_job()
        result = self.finish_job(job_name, raw=b"pas du json")
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["transcription_statut"], "illisible")
        self.assertNotIn("transcription_texte", item)
        self.assertNotIn("prix_propose", item)

    def test_https_managed_transcript_is_accepted(self):
        job_name = self.start_job()

        class FakeHttpResponse:
            def read(self, size=-1):
                return json.dumps(
                    {"results": {"transcripts": [{"transcript": "Mangues, mille francs le kilo"}]}}
                ).encode("utf-8")

            def close(self):
                pass

        class FakeOpener:
            def open(self, url, timeout=None):
                return FakeHttpResponse()

        original_build_opener = self.module.urllib.request.build_opener
        self.module.urllib.request.build_opener = lambda handler: FakeOpener()
        try:
            uri = (
                "https://s3.eu-west-2.amazonaws.com/aws-transcribe-eu-west-2-prod"
                f"/535961305607/{job_name}/abc123XYZ_9/asrOutput.json"
            )
            result = self.finish_job(job_name, transcript_uri=uri, write_object=False)
        finally:
            self.module.urllib.request.build_opener = original_build_opener
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["transcription_statut"], "terminee")
        self.assertEqual(item["prix_propose"], 1000)
        self.assertEqual(item["unite_propose"], "kilo")

    def test_transcript_location_strict_patterns(self):
        job = "jaay-test-job"
        valid = (
            "https://s3.eu-west-2.amazonaws.com/aws-transcribe-eu-west-2-prod"
            f"/535961305607/{job}/abc123XYZ_9/asrOutput.json"
        )
        self.assertIsNotNone(self.module._transcript_location(valid, DEPOT_ID, job))
        rejected = [
            valid.replace("535961305607", "999999999999"),
            valid.replace("s3.eu-west-2.amazonaws.com", "s3.us-east-1.amazonaws.com"),
            valid.replace("aws-transcribe-eu-west-2-prod", "autre-bucket"),
            valid.replace(job, "jaay-autre-job"),
            valid.replace("/asrOutput.json", "/extra/asrOutput.json"),
            valid.replace(f"/{job}/abc123XYZ_9/", f"/{job}/"),
            valid.replace("asrOutput.json", "transcript.json"),
            valid.replace("https://s3.eu-west-2.amazonaws.com", "https://s3.eu-west-2.amazonaws.com:8443"),
            valid.replace("https://", "http://"),
            valid.replace("https://s3.eu-west-2.amazonaws.com", "https://user@s3.eu-west-2.amazonaws.com"),
            valid + "#fragment",
        ]
        for uri in rejected:
            with self.subTest(uri=uri):
                self.assertIsNone(self.module._transcript_location(uri, DEPOT_ID, job))

    def test_https_redirect_to_foreign_host_is_rejected(self):
        job = "jaay-test-job"
        handler = self.module._TranscriptRedirectHandler(DEPOT_ID, job)
        request = self.module.urllib.request.Request(
            "https://s3.eu-west-2.amazonaws.com/aws-transcribe-eu-west-2-prod"
            f"/535961305607/{job}/abc123/asrOutput.json"
        )
        with self.assertRaises(self.module._IllisibleTranscript):
            handler.redirect_request(
                request, None, 302, "Found", {}, f"https://evil.example.com/{job}.json"
            )

    def test_s3_transcript_over_limit_is_illisible(self):
        job_name = self.start_job()
        result = self.finish_job(job_name, raw=b"x" * (10_485_760 + 1))
        self.assertEqual(result["outcome"], "ecrit")
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["transcription_statut"], "illisible")

    def test_https_foreign_host_is_rejected_without_fetch(self):
        job_name = self.start_job()
        calls = []

        def recording_build_opener(handler):
            calls.append(handler)
            raise AssertionError("build_opener ne doit pas etre appele pour un hote etranger")

        original_build_opener = self.module.urllib.request.build_opener
        self.module.urllib.request.build_opener = recording_build_opener
        try:
            uri = f"https://evil.example.com/{job_name}.json"
            result = self.finish_job(job_name, transcript_uri=uri, write_object=False)
        finally:
            self.module.urllib.request.build_opener = original_build_opener
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["transcription_statut"], "illisible")
        self.assertEqual(calls, [])

    def test_s3_foreign_bucket_transcript_is_rejected(self):
        job_name = self.start_job()
        uri = f"s3://autre-bucket/transcriptions/{DEPOT_ID}/{job_name}.json"
        self.finish_job(job_name, transcript_uri=uri, write_object=False)
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["transcription_statut"], "illisible")

    def test_s3_forbidden_prefix_transcript_is_rejected(self):
        job_name = self.start_job()
        uri = f"s3://{BUCKET}/autre/{job_name}.json"
        self.finish_job(job_name, transcript_uri=uri, write_object=False)
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["transcription_statut"], "illisible")

    def test_s3_root_transcript_is_rejected(self):
        job_name = self.start_job()
        uri = f"s3://{BUCKET}/{job_name}.json"
        self.finish_job(job_name, transcript_uri=uri, write_object=False)
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["transcription_statut"], "illisible")

    def test_missing_transcript_object_is_illisible(self):
        job_name = self.start_job()
        uri = f"s3://{BUCKET}/transcriptions/{DEPOT_ID}/{job_name}.json"
        self.finish_job(job_name, transcript_uri=uri, write_object=False)
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["transcription_statut"], "illisible")

    def test_transcript_location_jaay_https_forms(self):
        job = "jaay-test-job"
        expected_key = f"transcriptions/{DEPOT_ID}/{job}.json"
        expected = ("s3", BUCKET, expected_key)
        forms = [
            f"s3://{BUCKET}/{expected_key}",
            f"https://s3.eu-west-2.amazonaws.com/{BUCKET}/{expected_key}",
            f"https://{BUCKET}.s3.eu-west-2.amazonaws.com/{expected_key}",
        ]
        for uri in forms:
            with self.subTest(uri=uri):
                self.assertEqual(
                    self.module._transcript_location(uri, DEPOT_ID, job), expected
                )
        rejected = [
            f"https://s3.eu-west-2.amazonaws.com/autre-bucket/{expected_key}",
            f"https://autre-bucket.s3.eu-west-2.amazonaws.com/{expected_key}",
            f"https://{BUCKET}.s3.us-east-1.amazonaws.com/{expected_key}",
            f"https://{BUCKET}.s3.eu-west-2.amazonaws.com/autre/{job}.json",
            f"https://{BUCKET}.s3.eu-west-2.amazonaws.com:8443/{expected_key}",
            f"https://s3.eu-west-2.amazonaws.com/{BUCKET}/{expected_key}#fragment",
        ]
        for uri in rejected:
            with self.subTest(uri=uri):
                self.assertIsNone(self.module._transcript_location(uri, DEPOT_ID, job))

    def test_jaay_https_path_style_transcript_is_accepted(self):
        job_name = self.start_job()
        uri = (
            f"https://s3.eu-west-2.amazonaws.com/{BUCKET}"
            f"/transcriptions/{DEPOT_ID}/{job_name}.json"
        )
        result = self.finish_job(
            job_name,
            text="Mangues, mille francs le kilo",
            transcript_uri=uri,
        )
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["transcription_statut"], "terminee")
        self.assertEqual(item["prix_propose"], 1000)

    def test_jaay_https_virtual_hosted_transcript_is_accepted(self):
        job_name = self.start_job()
        uri = (
            f"https://{BUCKET}.s3.eu-west-2.amazonaws.com"
            f"/transcriptions/{DEPOT_ID}/{job_name}.json"
        )
        result = self.finish_job(
            job_name,
            text="Mangues, mille francs le kilo",
            transcript_uri=uri,
        )
        self.assertEqual(result["outcome"], "ecrit")
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["transcription_statut"], "terminee")
        self.assertEqual(item["prix_propose"], 1000)

    def test_older_completion_is_ignored(self):
        self.stored_draft(
            audio_modifie_le="2026-12-20T11:00:00Z",
            audio_entree=VOCAL_KEY,
            audio_etag="etag-recent",
            transcription_job_name=f"jaay-{DEPOT_ID}-0000000000000000",
            transcription_statut="terminee",
        )
        job_name = self.start_job()
        result = self.finish_job(job_name, text="Mangues, mille francs le kilo")
        self.assertEqual(result["outcome"], "ignore")
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID]["audio_etag"], "etag-recent")
        transcript_calls = [
            c for c in FAKE_S3_CLIENT.calls if c["Key"].startswith("transcriptions/")
        ]
        self.assertEqual(transcript_calls, [])

    def test_duplicate_completion_is_ignored(self):
        job_name = self.start_job()
        first = self.finish_job(job_name, text="Mangues, mille francs le kilo")
        updates_after_first = len(FAKE_TABLE.update_calls)
        second = self.module.handler_termine(
            self.make_completion_event(job_name), None
        )
        self.assertEqual(first["outcome"], "ecrit")
        self.assertEqual(second["outcome"], "ignore")
        self.assertEqual(len(FAKE_TABLE.update_calls), updates_after_first)

    def test_in_progress_completion_is_ignored(self):
        job_name = self.start_job()
        result = self.module.handler_termine(
            self.make_completion_event(job_name), None
        )
        self.assertEqual(result["outcome"], "ignore")
        self.assertEqual(FAKE_TABLE.items, {})

    def test_prepare_vocabulary_calls_create_vocabulary(self):
        result = self.module.preparer_vocabulaire(
            BUCKET, f"transcriptions/{DEPOT_ID}/vocabulaire.txt"
        )
        self.assertEqual(result["VocabularyState"], "READY")
        call = FAKE_TRANSCRIBE_CLIENT.vocabulary_calls[0]
        self.assertEqual(call["VocabularyName"], "jaay-vocabulaire-fr")
        self.assertEqual(call["LanguageCode"], "fr-FR")
        self.assertEqual(call["MediaFormat"], "txt")
        self.assertEqual(
            call["VocabularyFileUri"],
            f"s3://{BUCKET}/transcriptions/{DEPOT_ID}/vocabulaire.txt",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
