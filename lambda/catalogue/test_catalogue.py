"""Tests locaux de la Lambda jaay-catalogue, DynamoDB simule, sans AWS."""

import hashlib
import importlib.util
import json
import os
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path


class FakeKey:
    def __init__(self, column):
        self.column = column

    def eq(self, value):
        return ("EQ", self.column, value)


class FakeTable:
    def __init__(self):
        self.items = []
        self.error = None
        self.page_size = None
        self.query_calls = []

    def query(self, **kwargs):
        self.query_calls.append(kwargs)
        if self.error is not None:
            raise self.error

        key_condition = kwargs["KeyConditionExpression"]
        statut = key_condition[2]
        filtered = [item for item in self.items if item.get("statut") == statut]
        filtered.sort(key=lambda item: item.get("cree_le", ""))

        start = 0
        exclusive = kwargs.get("ExclusiveStartKey")
        if exclusive:
            for index, item in enumerate(filtered):
                if item.get("produit_id") == exclusive.get("produit_id"):
                    start = index + 1
                    break

        if self.page_size:
            page = filtered[start : start + self.page_size]
            result = {"Items": page}
            if start + len(page) < len(filtered):
                result["LastEvaluatedKey"] = {"produit_id": page[-1].get("produit_id")}
            return result

        return {"Items": filtered[start:]}


FAKE_TABLE = FakeTable()


class FakeResource:
    def Table(self, name):
        assert name == "jaay-produits"
        return FAKE_TABLE


fake_boto3 = types.ModuleType("boto3")
fake_boto3.resource = lambda service: FakeResource()
fake_dynamodb = types.ModuleType("boto3.dynamodb")
fake_conditions = types.ModuleType("boto3.dynamodb.conditions")
fake_conditions.Key = FakeKey
fake_dynamodb.conditions = fake_conditions
fake_boto3.dynamodb = fake_dynamodb
sys.modules["boto3"] = fake_boto3
sys.modules["boto3.dynamodb"] = fake_dynamodb
sys.modules["boto3.dynamodb.conditions"] = fake_conditions

CATALOGUE_PATH = Path(__file__).with_name("catalogue.py")
REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_ORIGIN = "https://d126fphxnsq0s8.cloudfront.net"


def load_catalogue():
    spec = importlib.util.spec_from_file_location("catalogue_under_test", CATALOGUE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_event(method, path="/"):
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method, "path": path}},
    }


def make_item(produit_id, nom, statut, cree_le, **overrides):
    item = {
        "produit_id": produit_id,
        "statut": statut,
        "cree_le": cree_le,
        "nom": nom,
        "rayon": "fruits-legumes",
        "prix": Decimal("1000"),
        "unite": "kilo",
        "vendeuse": "Awa",
        "description": "Produit de démonstration.",
        "photo": None,
    }
    item.update(overrides)
    return item


class CatalogueLambdaTests(unittest.TestCase):
    def setUp(self):
        FAKE_TABLE.items = []
        FAKE_TABLE.error = None
        FAKE_TABLE.page_size = None
        FAKE_TABLE.query_calls = []
        os.environ["TABLE_NAME"] = "jaay-produits"
        os.environ["INDEX_NAME"] = "statut-cree_le-index"
        os.environ["DEMONSTRATION"] = "true"
        os.environ["PUBLIC_BASE_URL"] = EXPECTED_ORIGIN
        self.module = load_catalogue()

    def body_json(self, response):
        return json.loads(response["body"])

    def test_published_products_format_and_no_drafts(self):
        FAKE_TABLE.items = [
            make_item("brouillon-1", "Brouillon", "brouillon", "2026-12-15T08:00:00Z"),
            make_item(
                "publie-2",
                "Beurre de karité",
                "publie",
                "2026-12-15T10:00:00Z",
                rayon="cosmetiques",
                prix=Decimal("2000"),
                unite="pot de 250 g",
                vendeuse="Coumba",
                photo="produits/beurre.jpg",
            ),
            make_item(
                "publie-1",
                "Mangues de Casamance",
                "publie",
                "2026-12-15T09:00:00Z",
                photo="entrees/secret/photo.jpg",
            ),
        ]

        response = self.module.handler(make_event("GET", "/"), None)

        self.assertEqual(response["statusCode"], 200)
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        self.assertEqual(response["headers"]["Cache-Control"], "public, max-age=60")
        payload = self.body_json(response)
        self.assertEqual(list(payload.keys()), ["demonstration", "rayons", "produits"])
        self.assertIs(payload["demonstration"], True)

        expected_rayons = json.loads(
            (REPO_ROOT / "web" / "catalogue.json").read_text(encoding="utf-8")
        )["rayons"]
        self.assertEqual(payload["rayons"], expected_rayons)
        self.assertEqual(
            [p["id"] for p in payload["produits"]], ["publie-1", "publie-2"]
        )
        self.assertEqual(
            list(payload["produits"][0].keys()),
            ["id", "nom", "rayon", "prix", "unite", "vendeuse", "description", "photo"],
        )
        self.assertIsInstance(payload["produits"][0]["prix"], int)
        self.assertIsNone(payload["produits"][0]["photo"])
        self.assertEqual(
            payload["produits"][1]["photo"],
            f"{EXPECTED_ORIGIN}/produits/beurre.jpg",
        )
        self.assertEqual(FAKE_TABLE.query_calls[0]["IndexName"], "statut-cree_le-index")

    def test_empty_catalogue(self):
        response = self.module.handler(make_event("GET", "/"), None)
        payload = self.body_json(response)
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(payload["produits"], [])
        self.assertEqual(len(payload["rayons"]), 5)

    def test_health_without_dynamodb(self):
        FAKE_TABLE.error = RuntimeError("DynamoDB ne doit pas etre appele")
        response = self.module.handler(make_event("GET", "/sante"), None)
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.body_json(response), {"statut": "ok"})
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        self.assertEqual(FAKE_TABLE.query_calls, [])

    def test_dynamodb_error_is_generic(self):
        FAKE_TABLE.error = RuntimeError("secret-interne-ne-pas-exposer")
        response = self.module.handler(make_event("GET", "/"), None)
        self.assertEqual(response["statusCode"], 502)
        self.assertEqual(self.body_json(response), {"erreur": "Catalogue indisponible"})
        self.assertNotIn("secret-interne-ne-pas-exposer", response["body"])
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        self.assertEqual(response["headers"]["Cache-Control"], "no-store")

    def test_pagination(self):
        FAKE_TABLE.page_size = 1
        FAKE_TABLE.items = [
            make_item("p3", "Produit 3", "publie", "2026-12-15T12:00:00Z"),
            make_item("p1", "Produit 1", "publie", "2026-12-15T10:00:00Z"),
            make_item("p2", "Produit 2", "publie", "2026-12-15T11:00:00Z"),
        ]
        response = self.module.handler(make_event("GET", "/"), None)
        payload = self.body_json(response)
        self.assertEqual([p["id"] for p in payload["produits"]], ["p1", "p2", "p3"])
        self.assertEqual(len(FAKE_TABLE.query_calls), 3)

    def test_invalid_published_item_is_skipped(self):
        FAKE_TABLE.items = [
            make_item("invalide", "Sans description", "publie", "2026-12-15T09:00:00Z", description=""),
            make_item("valide", "Valide", "publie", "2026-12-15T10:00:00Z"),
        ]
        response = self.module.handler(make_event("GET", "/"), None)
        payload = self.body_json(response)
        self.assertEqual([p["id"] for p in payload["produits"]], ["valide"])

    def test_options_without_dynamodb_and_without_cors_headers(self):
        FAKE_TABLE.error = RuntimeError("DynamoDB ne doit pas etre appele")
        response = self.module.handler(make_event("OPTIONS", "/"), None)
        self.assertEqual(response["statusCode"], 204)
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        self.assertNotIn("Access-Control-Allow-Methods", response["headers"])
        self.assertNotIn("Access-Control-Allow-Headers", response["headers"])
        self.assertNotIn("Vary", response["headers"])
        self.assertEqual(FAKE_TABLE.query_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
