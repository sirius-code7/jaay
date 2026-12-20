"""Tests locaux de la Lambda jaay-depot-presigne, S3 simule, sans AWS."""

import base64
import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path


class FakeS3Client:
    def __init__(self):
        self.calls = []
        self.error = None
        self.result_override = None

    def generate_presigned_post(self, Bucket, Key, Fields, Conditions, ExpiresIn):
        self.calls.append(
            {
                "Bucket": Bucket,
                "Key": Key,
                "Fields": dict(Fields),
                "Conditions": list(Conditions),
                "ExpiresIn": ExpiresIn,
            }
        )
        if self.error is not None:
            raise self.error
        if self.result_override is not None:
            return self.result_override
        return {
            "url": "https://example.invalid/upload",
            "fields": {
                "key": Key,
                "policy": "fake-policy",
                "x-amz-signature": "fake-signature",
            },
        }


FAKE_S3_CLIENT = FakeS3Client()
FAKE_CLIENT_CALLS = []


class FakeConfig:
    def __init__(self, signature_version=None, s3=None):
        self.signature_version = signature_version
        self.s3 = s3


def fake_boto3_client(service, **kwargs):
    FAKE_CLIENT_CALLS.append({"service": service, **kwargs})
    return FAKE_S3_CLIENT


fake_boto3 = types.ModuleType("boto3")
fake_boto3.client = fake_boto3_client
sys.modules["boto3"] = fake_boto3

fake_botocore = types.ModuleType("botocore")
fake_botocore_config = types.ModuleType("botocore.config")
fake_botocore_config.Config = FakeConfig
fake_botocore.config = fake_botocore_config
sys.modules["botocore"] = fake_botocore
sys.modules["botocore.config"] = fake_botocore_config

DEPOT_PATH = Path(__file__).with_name("depot.py")
BUCKET = "jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"


def load_depot():
    spec = importlib.util.spec_from_file_location("depot_under_test", DEPOT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_event(payload=None, method="POST", path="/", raw_body=None):
    body = raw_body if raw_body is not None else json.dumps(payload)
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method, "path": path}},
        "body": body,
        "isBase64Encoded": False,
    }


class DepotLambdaTests(unittest.TestCase):
    def setUp(self):
        FAKE_S3_CLIENT.calls = []
        FAKE_S3_CLIENT.error = None
        FAKE_S3_CLIENT.result_override = None
        FAKE_CLIENT_CALLS.clear()
        os.environ["BUCKET_NAME"] = BUCKET
        os.environ["PRESIGN_EXPIRES_SECONDS"] = "900"
        self.module = load_depot()

    def body_json(self, response):
        return json.loads(response["body"])

    def test_success_photo_and_vocal_post_conditions(self):
        response = self.module.handler(
            make_event(
                {
                    "vendeuse": "Ndèye Diop",
                    "photo": {"type": "image/jpeg", "taille": 12345},
                    "vocal": {"type": "audio/webm;codecs=opus", "taille": 6789},
                }
            ),
            None,
        )

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(response["headers"]["Cache-Control"], "no-store")
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        payload = self.body_json(response)
        depot_id = payload["depot_id"]
        self.assertEqual(payload["expire_dans_secondes"], 900)
        self.assertEqual(payload["photo"]["cle"], f"entrees/{depot_id}/photo.jpg")
        self.assertEqual(payload["vocal"]["cle"], f"entrees/{depot_id}/vocal.webm")
        self.assertEqual(payload["photo"]["methode"], "POST")
        self.assertEqual(payload["photo"]["url"], "https://example.invalid/upload")
        self.assertEqual(len(FAKE_S3_CLIENT.calls), 2)

        photo_call = FAKE_S3_CLIENT.calls[0]
        self.assertEqual(photo_call["Bucket"], BUCKET)
        self.assertTrue(photo_call["Key"].startswith(f"entrees/{depot_id}/"))
        self.assertEqual(photo_call["ExpiresIn"], 900)
        self.assertEqual(photo_call["Fields"]["Content-Type"], "image/jpeg")
        self.assertEqual(photo_call["Fields"]["x-amz-meta-vendeuse"], "ndeye-diop")
        self.assertEqual(photo_call["Fields"]["x-amz-meta-depot-id"], depot_id)
        self.assertIn(["content-length-range", 1, 15_000_000], photo_call["Conditions"])
        self.assertIn({"Content-Type": "image/jpeg"}, photo_call["Conditions"])

        vocal_call = FAKE_S3_CLIENT.calls[1]
        self.assertIn(["content-length-range", 1, 10_485_760], vocal_call["Conditions"])
        self.assertEqual(vocal_call["Fields"]["Content-Type"], "audio/webm")

    def test_s3_client_uses_regional_virtual_endpoint(self):
        os.environ["AWS_REGION"] = "eu-west-2"
        response = self.module.handler(
            make_event(
                {
                    "vendeuse": "Awa",
                    "photo": {"type": "image/jpeg", "taille": 10},
                }
            ),
            None,
        )

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(len(FAKE_CLIENT_CALLS), 1)
        call = FAKE_CLIENT_CALLS[0]
        self.assertEqual(call["service"], "s3")
        self.assertEqual(call["region_name"], "eu-west-2")
        self.assertEqual(call["endpoint_url"], "https://s3.eu-west-2.amazonaws.com")
        self.assertEqual(call["config"].signature_version, "s3v4")
        self.assertEqual(call["config"].s3, {"addressing_style": "virtual"})

    def test_vocal_only_mp4_becomes_m4a(self):
        response = self.module.handler(
            make_event(
                {
                    "vendeuse": "Awa",
                    "vocal": {"type": "audio/mp4", "taille": 2048},
                }
            ),
            None,
        )
        payload = self.body_json(response)
        self.assertEqual(response["statusCode"], 200)
        self.assertNotIn("photo", payload)
        self.assertTrue(payload["vocal"]["cle"].endswith("/vocal.m4a"))

    def test_resume_with_existing_depot_id(self):
        existing_id = "11111111-2222-4333-8444-555555555555"

        vocal_response = self.module.handler(
            make_event(
                {
                    "depot_id": existing_id,
                    "vendeuse": "Awa",
                    "vocal": {"type": "audio/webm", "taille": 2048},
                }
            ),
            None,
        )
        vocal_payload = self.body_json(vocal_response)
        self.assertEqual(vocal_response["statusCode"], 200)
        self.assertEqual(vocal_payload["depot_id"], existing_id)
        self.assertNotIn("photo", vocal_payload)
        self.assertEqual(vocal_payload["vocal"]["cle"], f"entrees/{existing_id}/vocal.webm")
        self.assertEqual(len(FAKE_S3_CLIENT.calls), 1)
        self.assertEqual(
            FAKE_S3_CLIENT.calls[0]["Fields"]["x-amz-meta-depot-id"], existing_id
        )

        FAKE_S3_CLIENT.calls = []
        photo_response = self.module.handler(
            make_event(
                {
                    "depot_id": existing_id,
                    "vendeuse": "Awa",
                    "photo": {"type": "image/png", "taille": 4096},
                }
            ),
            None,
        )
        photo_payload = self.body_json(photo_response)
        self.assertEqual(photo_response["statusCode"], 200)
        self.assertEqual(photo_payload["depot_id"], existing_id)
        self.assertNotIn("vocal", photo_payload)
        self.assertEqual(photo_payload["photo"]["cle"], f"entrees/{existing_id}/photo.png")
        self.assertEqual(len(FAKE_S3_CLIENT.calls), 1)

    def test_resume_rejects_invalid_depot_id(self):
        invalid_ids = [
            "pas-un-uuid",
            "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
            "11111111-2222-4333-8444-55555555555",
            123,
            True,
        ]
        for invalid_id in invalid_ids:
            with self.subTest(invalid_id=repr(invalid_id)):
                FAKE_S3_CLIENT.calls = []
                response = self.module.handler(
                    make_event(
                        {
                            "depot_id": invalid_id,
                            "vendeuse": "Awa",
                            "photo": {"type": "image/jpeg", "taille": 10},
                        }
                    ),
                    None,
                )
                self.assertEqual(response["statusCode"], 400)
                self.assertEqual(FAKE_S3_CLIENT.calls, [])

    def test_malformed_s3_result_is_generic_502(self):
        FAKE_S3_CLIENT.result_override = {"url": "https://example.invalid/upload"}
        response = self.module.handler(
            make_event(
                {
                    "vendeuse": "Awa",
                    "photo": {"type": "image/jpeg", "taille": 10},
                }
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 502)
        self.assertEqual(
            self.body_json(response),
            {"erreur": "Génération des URL de dépôt impossible"},
        )
        self.assertEqual(len(FAKE_S3_CLIENT.calls), 1)

    def test_base64_body_is_accepted(self):
        payload = {
            "vendeuse": "Awa",
            "photo": {"type": "image/jpeg", "taille": 10},
        }
        event = {
            "rawPath": "/",
            "requestContext": {"http": {"method": "POST", "path": "/"}},
            "body": base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii"),
            "isBase64Encoded": True,
        }
        response = self.module.handler(event, None)
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(len(FAKE_S3_CLIENT.calls), 1)

    def test_oversized_body_and_non_object_json_are_rejected(self):
        cases = [
            ("corps trop volumineux", " " + ("x" * 17000)),
            ("json non objet", '["pas", "un", "objet"]'),
        ]
        for label, raw_body in cases:
            with self.subTest(label=label):
                FAKE_S3_CLIENT.calls = []
                response = self.module.handler(
                    make_event(None, raw_body=raw_body), None
                )
                self.assertEqual(response["statusCode"], 400)
                self.assertEqual(FAKE_S3_CLIENT.calls, [])

    def test_mime_is_normalized_with_parameters_and_case(self):
        response = self.module.handler(
            make_event(
                {
                    "vendeuse": "Awa",
                    "photo": {"type": "IMAGE/JPEG; charset=binary", "taille": 10},
                }
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        payload = self.body_json(response)
        self.assertTrue(payload["photo"]["cle"].endswith("/photo.jpg"))
        self.assertEqual(
            FAKE_S3_CLIENT.calls[0]["Fields"]["Content-Type"], "image/jpeg"
        )
        self.assertIn(
            {"Content-Type": "image/jpeg"}, FAKE_S3_CLIENT.calls[0]["Conditions"]
        )

    def test_validation_errors_without_s3_calls(self):
        cases = [
            ("json invalide", None, "{"),
            ("aucun media", {"vendeuse": "Awa"}, None),
            ("vendeuse invalide", {"vendeuse": "Awa123", "photo": {"type": "image/jpeg", "taille": 10}}, None),
            ("photo webp refusee", {"vendeuse": "Awa", "photo": {"type": "image/webp", "taille": 10}}, None),
            ("photo trop grande", {"vendeuse": "Awa", "photo": {"type": "image/png", "taille": 15_000_001}}, None),
            ("vocal vide", {"vendeuse": "Awa", "vocal": {"type": "audio/webm", "taille": 0}}, None),
            ("vocal trop grand", {"vendeuse": "Awa", "vocal": {"type": "audio/ogg", "taille": 10_485_761}}, None),
            ("champ inconnu", {"vendeuse": "Awa", "photo": {"type": "image/jpeg", "taille": 10}, "extra": 1}, None),
        ]
        for label, payload, raw_body in cases:
            with self.subTest(label=label):
                FAKE_S3_CLIENT.calls = []
                response = self.module.handler(make_event(payload, raw_body=raw_body), None)
                self.assertEqual(response["statusCode"], 400)
                self.assertIn("erreur", self.body_json(response))
                self.assertEqual(FAKE_S3_CLIENT.calls, [])

    def test_s3_generation_error_is_generic(self):
        FAKE_S3_CLIENT.error = RuntimeError("secret-interne-ne-pas-exposer")
        response = self.module.handler(
            make_event(
                {
                    "vendeuse": "Awa",
                    "photo": {"type": "image/jpeg", "taille": 10},
                }
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 502)
        self.assertEqual(
            self.body_json(response),
            {"erreur": "Génération des URL de dépôt impossible"},
        )
        self.assertNotIn("secret-interne-ne-pas-exposer", response["body"])
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])

    def test_health_and_options_without_s3(self):
        FAKE_S3_CLIENT.error = RuntimeError("S3 ne doit pas etre appele")
        health = self.module.handler(make_event(None, method="GET", path="/sante", raw_body=""), None)
        options = self.module.handler(make_event(None, method="OPTIONS", path="/", raw_body=""), None)
        self.assertEqual(health["statusCode"], 200)
        self.assertEqual(self.body_json(health), {"statut": "ok"})
        self.assertEqual(options["statusCode"], 204)
        self.assertEqual(FAKE_S3_CLIENT.calls, [])

    def test_wrong_method_without_s3(self):
        response = self.module.handler(make_event(None, method="GET", path="/", raw_body=""), None)
        self.assertEqual(response["statusCode"], 405)
        self.assertEqual(response["headers"]["Allow"], "POST, OPTIONS")
        self.assertEqual(FAKE_S3_CLIENT.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
