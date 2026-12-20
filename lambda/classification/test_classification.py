"""Tests locaux de la Lambda jaay-classification-photo, AWS simule, sans AWS."""

import copy
import importlib.util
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
MODIF_Z = "2026-12-20T10:00:00Z"
EVENT_TIME = "2026-12-20T10:00:00.100Z"
JPG_KEY = f"entrees/{DEPOT_ID}/photo.jpg"
PNG_KEY = f"entrees/{DEPOT_ID}/photo.png"


class FakeClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeBody:
    def __init__(self, data=b"image"):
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
            "Body": FakeBody(),
            "Metadata": dict(spec["metadata"]),
            "ContentType": spec["content_type"],
            "ContentLength": spec["size"],
            "ETag": f'"{spec["etag"]}"',
            "LastModified": spec["last_modified"],
        }


class FakeRekognitionClient:
    def __init__(self):
        self.labels_by_key = {}
        self.moderation_by_key = {}
        self.calls = []
        self.labels_error = None
        self.moderation_error = None

    def detect_labels(self, Image, MinConfidence=None, MaxLabels=None):
        self.calls.append(
            {
                "api": "detect_labels",
                "Image": copy.deepcopy(Image),
                "MinConfidence": MinConfidence,
                "MaxLabels": MaxLabels,
            }
        )
        if self.labels_error is not None:
            raise self.labels_error
        return {"Labels": copy.deepcopy(self.labels_by_key.get(Image["S3Object"]["Name"], []))}

    def detect_moderation_labels(self, Image, MinConfidence=None):
        self.calls.append(
            {
                "api": "detect_moderation_labels",
                "Image": copy.deepcopy(Image),
                "MinConfidence": MinConfidence,
                "MaxLabels": None,
            }
        )
        if self.moderation_error is not None:
            raise self.moderation_error
        return {
            "Labels": copy.deepcopy(
                self.moderation_by_key.get(Image["S3Object"]["Name"], [])
            )
        }


class FakeConfig:
    def __init__(self, signature_version=None, s3=None):
        self.signature_version = signature_version
        self.s3 = s3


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
FAKE_REKOGNITION_CLIENT = FakeRekognitionClient()
FAKE_TABLE = FakeTable()
FAKE_CLIENT_CALLS = []
FAKE_RESOURCE_CALLS = []


def fake_boto3_client(service, **kwargs):
    FAKE_CLIENT_CALLS.append({"service": service, **kwargs})
    if service == "s3":
        return FAKE_S3_CLIENT
    if service == "rekognition":
        return FAKE_REKOGNITION_CLIENT
    raise AssertionError(f"Service simulé inconnu: {service}")


def fake_boto3_resource(service, **kwargs):
    FAKE_RESOURCE_CALLS.append({"service": service, **kwargs})
    assert service == "dynamodb"
    return FakeResource()


fake_boto3 = types.ModuleType("boto3")
fake_boto3.client = fake_boto3_client
fake_boto3.resource = fake_boto3_resource
fake_dynamodb = types.ModuleType("boto3.dynamodb")
fake_conditions = types.ModuleType("boto3.dynamodb.conditions")
fake_conditions.Attr = FakeAttr
fake_dynamodb.conditions = fake_conditions
fake_boto3.dynamodb = fake_dynamodb
sys.modules["boto3"] = fake_boto3
sys.modules["boto3.dynamodb"] = fake_dynamodb
sys.modules["boto3.dynamodb.conditions"] = fake_conditions

fake_botocore = types.ModuleType("botocore")
fake_botocore_config = types.ModuleType("botocore.config")
fake_botocore_config.Config = FakeConfig
fake_botocore.config = fake_botocore_config
sys.modules["botocore"] = fake_botocore
sys.modules["botocore.config"] = fake_botocore_config

CLASSIFICATION_PATH = Path(__file__).with_name("classification.py")


def load_classification():
    spec = importlib.util.spec_from_file_location(
        "classification_under_test", CLASSIFICATION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def raw_labels(pairs):
    return [{"Name": name, "Confidence": confidence} for name, confidence in pairs]


class ClassificationLambdaTests(unittest.TestCase):
    def setUp(self):
        FAKE_S3_CLIENT.objects = {}
        FAKE_S3_CLIENT.calls = []
        FAKE_S3_CLIENT.error = None
        FAKE_REKOGNITION_CLIENT.labels_by_key = {}
        FAKE_REKOGNITION_CLIENT.moderation_by_key = {}
        FAKE_REKOGNITION_CLIENT.calls = []
        FAKE_REKOGNITION_CLIENT.labels_error = None
        FAKE_REKOGNITION_CLIENT.moderation_error = None
        FAKE_TABLE.items = {}
        FAKE_TABLE.get_calls = []
        FAKE_TABLE.update_calls = []
        FAKE_TABLE.get_error = None
        FAKE_TABLE.update_error = None
        FAKE_CLIENT_CALLS.clear()
        FAKE_RESOURCE_CALLS.clear()
        os.environ["AWS_REGION"] = "eu-west-2"
        os.environ["BUCKET_NAME"] = BUCKET
        os.environ["TABLE_NAME"] = "jaay-produits"
        self.module = load_classification()
        self.add_photo()

    def add_photo(
        self,
        key=JPG_KEY,
        etag="etag-jpg",
        content_type="image/jpeg",
        size=4321,
        last_modified=MODIF,
        metadata_depot=DEPOT_ID,
        vendeuse="awa",
    ):
        FAKE_S3_CLIENT.objects[key] = {
            "etag": etag,
            "content_type": content_type,
            "size": size,
            "last_modified": last_modified,
            "metadata": {"depot-id": metadata_depot, "vendeuse": vendeuse},
        }

    def make_event(
        self, key=JPG_KEY, etag="etag-jpg", event_time=EVENT_TIME, bucket=BUCKET
    ):
        record = {
            "eventName": "ObjectCreated:Post",
            "s3": {
                "bucket": {"name": bucket},
                "object": {"key": key, "eTag": etag, "size": 4321},
            },
        }
        if event_time is not None:
            record["eventTime"] = event_time
        return {"Records": [record]}

    def set_labels(self, key, pairs, moderation=()):
        FAKE_REKOGNITION_CLIENT.labels_by_key[key] = raw_labels(pairs)
        FAKE_REKOGNITION_CLIENT.moderation_by_key[key] = raw_labels(moderation)

    def stored_draft(self, **overrides):
        item = {
            "produit_id": DEPOT_ID,
            "depot_id": DEPOT_ID,
            "statut": "brouillon",
            "cree_le": "2026-12-20T09:00:00Z",
            "vendeuse": "awa",
            "photo_entree": JPG_KEY,
            "photo_etag": "etag-jpg",
            "photo_modifie_le": MODIF_Z,
            "photo_event_time": EVENT_TIME,
            "classification_statut": "classe",
        }
        item.update(overrides)
        FAKE_TABLE.items[DEPOT_ID] = item
        return item

    # --- Décision pure ---

    def test_decide_classe_uses_best_label_per_rayon_and_ignores_generic(self):
        decision = self.module._decide_classification(
            raw_labels(
                [
                    ("Plant", 99),
                    ("Food", 98),
                    ("Mango", 98),
                    ("Fruit", 90),
                    ("Basket", 70),
                    ("Wicker", 60),
                ]
            )
        )
        self.assertEqual(decision["classification_statut"], "classe")
        self.assertEqual(decision["rayon_propose"], "fruits-legumes")
        self.assertEqual(decision["confiance_rayon"], 98)
        self.assertEqual(decision["etiquettes"][0]["nom"], "mango")
        self.assertNotIn("plant", [e["nom"] for e in decision["etiquettes"]])

    def test_decide_thresholds_and_margins(self):
        cases = [
            ([("Mango", 70), ("Basket", 60)], "classe"),
            ([("Mango", 70), ("Basket", 61)], "incertain"),
            ([("Mango", 69), ("Basket", 40)], "incertain"),
            ([("Mango", 50)], "incertain"),
        ]
        for pairs, expected in cases:
            with self.subTest(pairs=pairs):
                decision = self.module._decide_classification(raw_labels(pairs))
                self.assertEqual(decision["classification_statut"], expected)

    def test_decide_sans_produit_when_only_generic_or_below_threshold(self):
        decision = self.module._decide_classification(
            raw_labels([("Plant", 99), ("Food", 97), ("Mango", 49)])
        )
        self.assertEqual(
            decision["classification_statut"], "sans_produit_reconnaissable"
        )
        self.assertIsNone(decision["rayon_propose"])
        self.assertEqual(decision["etiquettes"], [])

    def test_bissap_hibiscus_maps_epices_but_uncertain(self):
        decision = self.module._decide_classification(
            raw_labels([("Flower", 92), ("Hibiscus", 56), ("Tea", 52)])
        )
        self.assertEqual(decision["classification_statut"], "incertain")
        self.assertEqual(decision["rayon_propose"], "epices")

    def test_normalize_plural_and_accents(self):
        self.assertEqual(self.module._normalize_label("Vegetables"), "vegetable")
        self.assertEqual(self.module._normalize_label("Cosmetics"), "cosmetic")
        self.assertEqual(self.module._normalize_label("Shea Butter"), "shea butter")
        decision = self.module._decide_classification(raw_labels([("Vegetables", 95)]))
        self.assertEqual(decision["rayon_propose"], "fruits-legumes")

    # --- Handler complet simulé ---

    def test_creates_draft_classe_with_s3object_reference(self):
        self.set_labels(JPG_KEY, [("Mango", 98), ("Fruit", 95), ("Plant", 99)])

        result = self.module.handler(self.make_event(), None)

        self.assertEqual(result["outcomes"], ["ecrit"])
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["produit_id"], DEPOT_ID)
        self.assertEqual(item["depot_id"], DEPOT_ID)
        self.assertEqual(item["statut"], "brouillon")
        self.assertEqual(item["classification_statut"], "classe")
        self.assertEqual(item["rayon_propose"], "fruits-legumes")
        self.assertEqual(item["confiance_rayon"], 98)
        self.assertEqual(item["photo_entree"], JPG_KEY)
        self.assertEqual(item["photo_etag"], "etag-jpg")
        self.assertEqual(item["photo_modifie_le"], MODIF_Z)
        self.assertEqual(item["photo_event_time"], EVENT_TIME)
        self.assertEqual(item["vendeuse"], "awa")
        self.assertTrue(item["cree_le"].endswith("Z"))
        self.assertFalse(item["moderation_signalee"])
        self.assertNotIn("photo", item)
        self.assertNotIn("rayon", item)
        self.assertNotIn("nom", item)
        self.assertNotIn("prix", item)

        apis = [call["api"] for call in FAKE_REKOGNITION_CLIENT.calls]
        self.assertEqual(apis, ["detect_labels", "detect_moderation_labels"])
        for call in FAKE_REKOGNITION_CLIENT.calls:
            self.assertEqual(
                call["Image"], {"S3Object": {"Bucket": BUCKET, "Name": JPG_KEY}}
            )
            self.assertEqual(call["MinConfidence"], 50.0)

        s3_call = FAKE_CLIENT_CALLS[0]
        self.assertEqual(s3_call["service"], "s3")
        self.assertEqual(s3_call["region_name"], "eu-west-2")
        self.assertEqual(s3_call["endpoint_url"], "https://s3.eu-west-2.amazonaws.com")
        self.assertEqual(s3_call["config"].signature_version, "s3v4")
        self.assertEqual(s3_call["config"].s3, {"addressing_style": "virtual"})
        self.assertEqual(FAKE_CLIENT_CALLS[1]["service"], "rekognition")
        self.assertEqual(FAKE_CLIENT_CALLS[1]["region_name"], "eu-west-2")
        self.assertTrue(FAKE_TABLE.get_calls[0]["ConsistentRead"])

    def test_vocal_event_is_ignored_without_any_call(self):
        key = f"entrees/{DEPOT_ID}/vocal.webm"
        result = self.module.handler(self.make_event(key=key, etag="etag-vocal"), None)
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_S3_CLIENT.calls, [])
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.items, {})

    def test_invalid_keys_are_ignored_without_s3_call(self):
        invalid_keys = [
            f"entrees/{DEPOT_ID}/photo.jpeg",
            f"entrees/{DEPOT_ID}/photo.gif",
            "entrees/pas-un-uuid/photo.jpg",
            f"entrees/{DEPOT_ID}/extra/photo.jpg",
            f"autre/{DEPOT_ID}/photo.jpg",
        ]
        for key in invalid_keys:
            with self.subTest(key=key):
                result = self.module.handler(self.make_event(key=key), None)
                self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_S3_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.items, {})

    def test_metadata_depot_mismatch_is_ignored(self):
        self.add_photo(metadata_depot=OTHER_ID)
        result = self.module.handler(self.make_event(), None)
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.items, {})

    def test_missing_object_is_ignored(self):
        FAKE_S3_CLIENT.objects = {}
        result = self.module.handler(self.make_event(), None)
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.get_calls, [])

    def test_published_product_is_never_classified_or_modified(self):
        original = self.stored_draft(statut="publie")
        before = copy.deepcopy(original)
        self.set_labels(JPG_KEY, [("Mango", 98)])

        result = self.module.handler(self.make_event(), None)

        self.assertEqual(result["outcomes"], ["protege"])
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.update_calls, [])
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID], before)

    def test_duplicate_same_tuple_skips_rekognition(self):
        self.stored_draft()
        self.set_labels(JPG_KEY, [("Mango", 98)])

        result = self.module.handler(self.make_event(), None)

        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.update_calls, [])

    def test_same_second_event_time_decides_and_late_old_event_is_ignored(self):
        self.add_photo(
            key=PNG_KEY, etag="zzz-png", content_type="image/png", vendeuse="awa"
        )
        self.set_labels(PNG_KEY, [("Basket", 98)])
        self.set_labels(JPG_KEY, [("Mango", 98)])

        newer = self.module.handler(
            self.make_event(
                key=PNG_KEY,
                etag="zzz-png",
                event_time="2026-12-20T10:00:00.900Z",
            ),
            None,
        )
        self.assertEqual(newer["outcomes"], ["ecrit"])
        item_after_newer = copy.deepcopy(FAKE_TABLE.items[DEPOT_ID])
        self.assertEqual(item_after_newer["photo_entree"], PNG_KEY)
        self.assertEqual(item_after_newer["rayon_propose"], "artisanat")

        older = self.module.handler(
            self.make_event(key=JPG_KEY, event_time="2026-12-20T10:00:00.100Z"), None
        )
        self.assertEqual(older["outcomes"], ["ignore"])
        detect_calls = [
            c for c in FAKE_REKOGNITION_CLIENT.calls if c["api"] == "detect_labels"
        ]
        self.assertEqual(len(detect_calls), 1)
        self.assertEqual(FAKE_TABLE.items[DEPOT_ID], item_after_newer)

    def test_newer_replacement_preserves_existing_fields(self):
        self.stored_draft(
            cree_le="2026-01-01T00:00:00Z",
            vendeuse="Awa Diop",
            nom="Panier tressé",
            prix=1500,
            unite="pièce",
            description="Panier artisanal.",
            photo_event_time="2026-12-20T09:00:00.000Z",
            photo_modifie_le="2026-12-20T09:00:00Z",
            photo_etag="ancien-etag",
            classification_statut="incertain",
        )
        self.set_labels(JPG_KEY, [("Basket", 97), ("Wicker", 90)])

        result = self.module.handler(self.make_event(), None)

        self.assertEqual(result["outcomes"], ["ecrit"])
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["cree_le"], "2026-01-01T00:00:00Z")
        self.assertEqual(item["vendeuse"], "Awa Diop")
        self.assertEqual(item["nom"], "Panier tressé")
        self.assertEqual(item["prix"], 1500)
        self.assertEqual(item["unite"], "pièce")
        self.assertEqual(item["description"], "Panier artisanal.")
        self.assertEqual(item["photo_etag"], "etag-jpg")
        self.assertEqual(item["rayon_propose"], "artisanat")

    def test_same_key_event_etag_mismatch_is_ignored(self):
        result = self.module.handler(self.make_event(etag="ancien-etag"), None)
        self.assertEqual(result["outcomes"], ["ignore"])
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])
        self.assertEqual(FAKE_TABLE.items, {})

    def test_no_event_time_fallback_creates_without_event_time(self):
        self.set_labels(JPG_KEY, [("Mango", 95)])
        result = self.module.handler(self.make_event(event_time=None), None)
        self.assertEqual(result["outcomes"], ["ecrit"])
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertNotIn("photo_event_time", item)
        self.assertEqual(item["photo_modifie_le"], MODIF_Z)

    def test_moderation_is_a_human_signal_on_a_draft(self):
        self.set_labels(
            JPG_KEY, [("Mango", 95)], moderation=[("Suggestive", 88)]
        )
        result = self.module.handler(self.make_event(), None)
        self.assertEqual(result["outcomes"], ["ecrit"])
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["statut"], "brouillon")
        self.assertTrue(item["moderation_signalee"])
        self.assertEqual(
            item["moderation_etiquettes"], [{"nom": "Suggestive", "confiance": 88}]
        )

    def test_sans_produit_creates_draft_without_rayon_fields(self):
        self.set_labels(JPG_KEY, [("Plant", 99), ("Food", 97)])
        result = self.module.handler(self.make_event(), None)
        self.assertEqual(result["outcomes"], ["ecrit"])
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["classification_statut"], "sans_produit_reconnaissable")
        self.assertNotIn("rayon_propose", item)
        self.assertNotIn("confiance_rayon", item)

    def test_replacement_to_sans_produit_removes_stale_rayon(self):
        self.stored_draft(
            photo_event_time="2026-12-20T09:00:00.000Z",
            photo_modifie_le="2026-12-20T09:00:00Z",
            photo_etag="ancien-etag",
            rayon_propose="artisanat",
            confiance_rayon=91,
        )
        self.set_labels(JPG_KEY, [("Plant", 99)])

        result = self.module.handler(self.make_event(), None)

        self.assertEqual(result["outcomes"], ["ecrit"])
        item = FAKE_TABLE.items[DEPOT_ID]
        self.assertEqual(item["classification_statut"], "sans_produit_reconnaissable")
        self.assertNotIn("rayon_propose", item)
        self.assertNotIn("confiance_rayon", item)

    def test_transient_dynamodb_error_propagates(self):
        FAKE_TABLE.get_error = RuntimeError("transitoire")
        with self.assertRaises(RuntimeError):
            self.module.handler(self.make_event(), None)
        self.assertEqual(FAKE_REKOGNITION_CLIENT.calls, [])

    def test_conditional_race_is_a_success_without_retry(self):
        self.set_labels(JPG_KEY, [("Mango", 98)])
        FAKE_TABLE.update_error = FakeClientError("ConditionalCheckFailedException")

        result = self.module.handler(self.make_event(), None)

        self.assertEqual(result["outcomes"], ["course_perdue"])
        self.assertEqual(len(FAKE_TABLE.update_calls), 1)
        self.assertNotIn(DEPOT_ID, FAKE_TABLE.items)


if __name__ == "__main__":
    unittest.main(verbosity=2)
