#!/usr/bin/env bash
# Jaay P6 (ML-8) — deploiement CloudShell prepare, bloque par defaut.
#
# Aucune creation n'est effectuee tant que :
#   1. la sonde Transcribe en lecture seule ne reussit pas (sinon le service
#      est inaccessible sur le forfait actuel : arret immediat) ;
#   2. CONFIRME_COUT_P6=oui n'est pas pose par l'operateur apres lecture
#      des prix et de l'eligibilite au forfait actuel (ce script ne chiffre
#      aucun cout et n'en invente aucun) ;
#   3. CONFIRME_DEPLOIEMENT_P6=oui n'est pas pose explicitement.
# Aucun passage au forfait Paid n'est effectue ni demande par ce script.
set -euo pipefail

REGION="eu-west-2"
ACCOUNT_ID="535961305607"
BUCKET_NAME="jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"
TABLE_NAME="jaay-produits"
TABLE_ARN="arn:aws:dynamodb:eu-west-2:535961305607:table/jaay-produits"
CLASSIFICATION_FUNCTION="jaay-classification-photo"
CLASSIFICATION_ARN="arn:aws:lambda:eu-west-2:535961305607:function:jaay-classification-photo"
VOCABULARY_NAME="jaay-vocabulaire-fr"
STARTER_FUNCTION="jaay-transcription-demarrage"
COMPLETION_FUNCTION="jaay-transcription-terminee"
STARTER_ROLE="jaay-lambda-transcription-demarrage-role"
COMPLETION_ROLE="jaay-lambda-transcription-terminee-role"
EVENT_RULE="jaay-transcription-terminee"
BUILD_DIR="build/p6-ml8"
ZIP_PATH="build/jaay-transcription-p6.zip"
VOCAB_TXT="build/jaay-vocabulaire-fr.txt"

fail() {
  echo "BLOQUE: $*" >&2
  exit 3
}

if [[ ! -f "lambda/transcription/transcription.py" ]]; then
  fail "Executer ce script depuis la racine du depot Jaay."
fi

echo "== Controle compte et region =="
ACTUAL_ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
[[ "$ACTUAL_ACCOUNT" == "$ACCOUNT_ID" ]] || fail "Compte inattendu: $ACTUAL_ACCOUNT"
echo "Compte $ACTUAL_ACCOUNT, region $REGION."

echo "== Sonde d'acces Transcribe (lecture seule) =="
PROBE_OUTPUT="$(aws transcribe list-transcription-jobs --region "$REGION" --max-results 1 --output json 2>&1)" || {
  echo "$PROBE_OUTPUT" >&2
  fail "Transcribe inaccessible sur le forfait actuel (voir erreur ci-dessus). Aucun deploiement."
}
echo "Acces Transcribe confirme par la sonde."

[[ "${CONFIRME_COUT_P6:-}" == "oui" ]] || fail "Cout non documente/accepte: poser CONFIRME_COUT_P6=oui apres verification des prix et de l'eligibilite au forfait actuel."
[[ "${CONFIRME_DEPLOIEMENT_P6:-}" == "oui" ]] || fail "Confirmation de deploiement absente: poser CONFIRME_DEPLOIEMENT_P6=oui."

mkdir -p "$BUILD_DIR"

echo "== Politiques IAM temporaires (build/) =="
cat > "$BUILD_DIR/trust.json" <<'JSON'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {"Service": "lambda.amazonaws.com"},
      "Action": "sts:AssumeRole"
    }
  ]
}
JSON
cat > "$BUILD_DIR/policy-demarrage.json" <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadDepositedVocalsOnly",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": [
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.webm",
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.m4a",
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.mp3",
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.ogg"
      ]
    },
    {
      "Sid": "StartTranscriptionJobs",
      "Effect": "Allow",
      "Action": [
        "transcribe:StartTranscriptionJob",
        "transcribe:GetTranscriptionJob"
      ],
      "Resource": ["*"]
    },
    {
      "Sid": "WriteTranscribeOutputOnly",
      "Effect": "Allow",
      "Action": ["s3:PutObject"],
      "Resource": [
        "arn:aws:s3:::${BUCKET_NAME}/transcriptions/*/.write_access_check_file.temp",
        "arn:aws:s3:::${BUCKET_NAME}/transcriptions/*/jaay-*.json"
      ]
    },
    {
      "Sid": "GetTranscribeOutputBucketLocation",
      "Effect": "Allow",
      "Action": "s3:GetBucketLocation",
      "Resource": "arn:aws:s3:::${BUCKET_NAME}"
    },
    {
      "Sid": "ListTranscriptionOutputPrefix",
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": ["arn:aws:s3:::${BUCKET_NAME}"]
    }
  ]
}
JSON
cat > "$BUILD_DIR/policy-terminee.json" <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadVocalsAndTranscriptsOnly",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": [
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.webm",
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.m4a",
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.mp3",
        "arn:aws:s3:::${BUCKET_NAME}/entrees/*/vocal.ogg",
        "arn:aws:s3:::${BUCKET_NAME}/transcriptions/*/*.json"
      ]
    },
    {
      "Sid": "ReadTranscriptionJobs",
      "Effect": "Allow",
      "Action": ["transcribe:GetTranscriptionJob"],
      "Resource": ["*"]
    },
    {
      "Sid": "DraftsReadWriteByPk",
      "Effect": "Allow",
      "Action": ["dynamodb:GetItem", "dynamodb:UpdateItem"],
      "Resource": ["${TABLE_ARN}"]
    },
    {
      "Sid": "ReadTranscribeOutputOnly",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": "arn:aws:s3:::${BUCKET_NAME}/jaay-*.json"
    }
  ]
}
JSON
cat > "$BUILD_DIR/event-pattern.json" <<'JSON'
{
  "source": ["aws.transcribe"],
  "detail-type": ["Transcribe Job State Change"],
  "detail": {"JobStatus": ["COMPLETED", "FAILED"]}
}
JSON

echo "== Ressources existantes Jaay (lecture seule) =="
aws dynamodb describe-table \
  --table-name "$TABLE_NAME" --region "$REGION" \
  --query "Table.{TableArn:TableArn,TableStatus:TableStatus}" --output json
TABLE_ARN_REEL="$(aws dynamodb describe-table \
  --table-name "$TABLE_NAME" --region "$REGION" \
  --query Table.TableArn --output text)"
TABLE_STATUS_REEL="$(aws dynamodb describe-table \
  --table-name "$TABLE_NAME" --region "$REGION" \
  --query Table.TableStatus --output text)"
[[ "$TABLE_ARN_REEL" == "$TABLE_ARN" ]] || fail "TableArn inattendu: $TABLE_ARN_REEL (attendu: $TABLE_ARN)"
[[ "$TABLE_STATUS_REEL" == "ACTIVE" ]] || fail "TableStatus inattendu: $TABLE_STATUS_REEL (attendu: ACTIVE)"
echo "Table DynamoDB verifiee: ARN exact et statut ACTIVE."
BUCKET_LOCATION="$(aws s3api get-bucket-location --bucket "$BUCKET_NAME" --region "$REGION" --query LocationConstraint --output text)"
[[ "$BUCKET_LOCATION" == "$REGION" ]] || fail "Localisation du bucket inattendue: $BUCKET_LOCATION"
echo "Bucket localise en $BUCKET_LOCATION."

verifier_notification_p5() {
  echo "== Notification P5 : lecture et verification (lecture seule) =="
  aws s3api get-bucket-notification-configuration \
    --bucket "$BUCKET_NAME" --region "$REGION" --output json \
    > "$BUILD_DIR/notification-preflight.json"
  EXPECTED_CLASSIFICATION_ARN="$CLASSIFICATION_ARN" \
  python3 - "$BUILD_DIR/notification-preflight.json" <<'PY'
import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as fh:
    config = json.load(fh)
entries = config.get("LambdaFunctionConfigurations") or []
reserved_ids = {
    "JaayClassificationPhotoPostPng",
    *(f"jaay-transcription-demarrage-{ext}" for ext in ("webm", "m4a", "mp3", "ogg")),
}
reserved_present = [e.get("Id") for e in entries if e.get("Id") in reserved_ids]
if reserved_present:
    print(f"BLOQUE: identifiants reserves deja presents, quel que soit leur ARN: {sorted(reserved_present)}", file=sys.stderr)
    sys.exit(3)
matches = [e for e in entries if e.get("Id") == "JaayClassificationPhotoPost"]
if len(matches) != 1:
    print(f"BLOQUE: entree P5 JaayClassificationPhotoPost trouvee {len(matches)} fois (1 attendue)", file=sys.stderr)
    sys.exit(3)
entry = matches[0]
rules = {
    (r.get("Name"), r.get("Value"))
    for r in (((entry.get("Filter") or {}).get("Key") or {}).get("FilterRules") or [])
}
expected_arn = os.environ["EXPECTED_CLASSIFICATION_ARN"]
if (
    entry.get("LambdaFunctionArn") != expected_arn
    or entry.get("Events") != ["s3:ObjectCreated:Post"]
    or rules != {("Prefix", "entrees/")}
):
    print("BLOQUE: entree P5 differente de l'etat attendu (ARN/evenement/prefixe sans suffixe)", file=sys.stderr)
    sys.exit(3)
print("Entree P5 verifiee: Id, ARN classification, ObjectCreated:Post, prefixe entrees/ sans suffixe")
PY
}
verifier_notification_p5

assert_lambda_absent() {
  if aws lambda get-function --function-name "$1" --region "$REGION" >/dev/null 2>&1; then
    fail "Fonction deja existante, arret sans modification: $1"
  fi
}
STARTER_ROLE_EXISTANT=0
COMPLETION_ROLE_EXISTANT=0
verifier_role_absent_ou_conforme() {
  local role="$1" inline_name="$2" expected_role_arn="$3" expected_description="$4" policy_file="$5"
  local role_file="$BUILD_DIR/verify-role-$role.json"
  local attached_file="$BUILD_DIR/verify-attached-$role.json"
  local names_file="$BUILD_DIR/verify-inline-names-$role.json"
  local inline_file="$BUILD_DIR/verify-inline-$role.json"
  local err_file="$BUILD_DIR/verify-role-$role.err"
  if ! aws iam get-role --role-name "$role" --query Role --output json > "$role_file" 2>"$err_file"; then
    if grep -q 'NoSuchEntity' "$err_file"; then
      echo "Role absent, creation normale prevue: $role"
      return 0
    fi
    echo "BLOQUE: etat du role $role non verifiable:" >&2
    cat "$err_file" >&2
    exit 3
  fi
  aws iam list-attached-role-policies --role-name "$role" --output json > "$attached_file"
  aws iam list-role-policies --role-name "$role" --output json > "$names_file"
  if ! aws iam get-role-policy --role-name "$role" --policy-name "$inline_name" --query PolicyDocument --output json > "$inline_file" 2>"$err_file"; then
    echo "BLOQUE: politique inline attendue $inline_name introuvable ou illisible sur $role:" >&2
    cat "$err_file" >&2
    exit 3
  fi
  EXPECTED_ROLE_NAME="$role" EXPECTED_ROLE_ARN="$expected_role_arn" \
  EXPECTED_DESCRIPTION="$expected_description" EXPECTED_INLINE_NAME="$inline_name" \
  POLICY_FILE="$policy_file" \
  python3 - "$role_file" "$attached_file" "$names_file" "$inline_file" <<'PY'
import json
import os
import sys
from urllib.parse import unquote

def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)

role = load(sys.argv[1])
attached = load(sys.argv[2])
names = load(sys.argv[3])
inline = load(sys.argv[4])
expected_policy = load(os.environ["POLICY_FILE"])
raw_trust = role.get("AssumeRolePolicyDocument")
if isinstance(raw_trust, dict):
    trust = raw_trust
elif isinstance(raw_trust, str):
    try:
        trust = json.loads(unquote(raw_trust))
    except Exception:
        trust = None
else:
    trust = None
expected_trust = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"},
            "Action": "sts:AssumeRole",
        }
    ],
}
attached_arns = {p.get("PolicyArn") for p in (attached.get("AttachedPolicies") or [])}
checks = [
    ("RoleName", role.get("RoleName"), os.environ["EXPECTED_ROLE_NAME"]),
    ("Arn", role.get("Arn"), os.environ["EXPECTED_ROLE_ARN"]),
    ("Description", role.get("Description"), os.environ["EXPECTED_DESCRIPTION"]),
    ("AssumeRolePolicyDocument", trust, expected_trust),
    ("AttachedPolicies", attached_arns, {"arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"}),
    ("PolicyNames", names.get("PolicyNames") or [], [os.environ["EXPECTED_INLINE_NAME"]]),
    ("PolicyDocument", inline, expected_policy),
]
errors = [f"{name}: {actual!r} != {expected!r}" for name, actual, expected in checks if actual != expected]
if errors:
    print(f"BLOQUE: role existant {os.environ['EXPECTED_ROLE_NAME']} different de la configuration Jaay attendue: " + "; ".join(errors), file=sys.stderr)
    sys.exit(3)
PY
  if [[ "$role" == "$STARTER_ROLE" ]]; then
    STARTER_ROLE_EXISTANT=1
  else
    COMPLETION_ROLE_EXISTANT=1
  fi
  echo "Role existant conforme, reutilise sans modification: $role"
}

VOCAB_OBJECT_EXISTANT=non
verifier_objet_vocabulaire() {
  local err_file="$BUILD_DIR/vocabulaire-get.err"
  local existing_file="$BUILD_DIR/vocabulaire-existant.txt"
  if aws s3api get-object \
      --bucket "$BUCKET_NAME" --region "$REGION" \
      --key "transcriptions/vocabulaire/${VOCABULARY_NAME}.txt" \
      "$existing_file" --output json >/dev/null 2>"$err_file"; then
    local sha_existant sha_genere
    sha_existant="$(sha256sum "$existing_file" | awk '{print $1}')"
    sha_genere="$(sha256sum "$VOCAB_TXT" | awk '{print $1}')"
    [[ "$sha_existant" == "$sha_genere" ]] || fail "SHA-256 de l'objet vocabulaire S3 existant divergent (existant: $sha_existant, genere: $sha_genere); aucune reecriture"
    VOCAB_OBJECT_EXISTANT=oui
    echo "Objet vocabulaire S3 existant conforme (SHA-256 identique), reutilise sans reecriture."
  else
    if grep -Eq 'NoSuchKey|404' "$err_file"; then
      VOCAB_OBJECT_EXISTANT=non
      echo "Objet vocabulaire S3 absent, televersement prevu par le script."
    else
      echo "BLOQUE: objet vocabulaire S3 existant non verifiable:" >&2
      cat "$err_file" >&2
      exit 3
    fi
  fi
}
assert_lambda_absent "$STARTER_FUNCTION"
assert_lambda_absent "$COMPLETION_FUNCTION"
verifier_role_absent_ou_conforme "$STARTER_ROLE" "Jaay-Transcription-Demarrage-P6" \
  "arn:aws:iam::${ACCOUNT_ID}:role/${STARTER_ROLE}" \
  "Jaay P6 demarrage transcription - vocaux uniquement" "$BUILD_DIR/policy-demarrage.json"
verifier_role_absent_ou_conforme "$COMPLETION_ROLE" "Jaay-Transcription-Terminee-P6" \
  "arn:aws:iam::${ACCOUNT_ID}:role/${COMPLETION_ROLE}" \
  "Jaay P6 completion transcription - brouillons uniquement" "$BUILD_DIR/policy-terminee.json"
if aws events describe-rule --name "$EVENT_RULE" --region "$REGION" >/dev/null 2>&1; then
  fail "Regle EventBridge deja existante, arret sans modification: $EVENT_RULE"
fi
if aws transcribe get-vocabulary --vocabulary-name "$VOCABULARY_NAME" --region "$REGION" >/dev/null 2>&1; then
  fail "Vocabulaire deja existant, arret sans modification: $VOCABULARY_NAME"
fi
echo "Aucune collision detectee sur les noms ML-8."

echo "== ZIP deterministe et fichier de vocabulaire =="
python3 - "$ZIP_PATH" "$VOCAB_TXT" <<'PY'
import ast
import hashlib
import io
import sys
import zipfile

zip_path, vocab_path = sys.argv[1], sys.argv[2]
source = open("lambda/transcription/transcription.py", "rb").read()

buffer = io.BytesIO()
info = zipfile.ZipInfo("transcription.py", date_time=(1980, 1, 1, 0, 0, 0))
info.compress_type = zipfile.ZIP_DEFLATED
info.create_system = 3
info.external_attr = 0o100644 << 16
with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    zf.writestr(info, source)
zip_bytes = buffer.getvalue()
open(zip_path, "wb").write(zip_bytes)
print(f"ZIP {zip_path} {len(zip_bytes)} octets SHA256={hashlib.sha256(zip_bytes).hexdigest().upper()}")

tree = ast.parse(source.decode("utf-8"))
terms = None
for node in tree.body:
    if isinstance(node, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == "VOCABULAIRE_TERMES" for t in node.targets
    ):
        terms = list(ast.literal_eval(node.value))
        break
if not terms:
    raise SystemExit("VOCABULAIRE_TERMES introuvable dans transcription.py")
open(vocab_path, "w", encoding="utf-8", newline="\n").write("\n".join(dict.fromkeys(terms)) + "\n")
print(f"Vocabulaire {vocab_path}: {len(terms)} termes")
PY

# Politiques IAM temporaires: generees avant les controles (voir debut du script).

echo "== Controles finaux en lecture seule juste avant la premiere creation =="
verifier_objet_vocabulaire
verifier_notification_p5
assert_lambda_absent "$STARTER_FUNCTION"
assert_lambda_absent "$COMPLETION_FUNCTION"
verifier_role_absent_ou_conforme "$STARTER_ROLE" "Jaay-Transcription-Demarrage-P6" \
  "arn:aws:iam::${ACCOUNT_ID}:role/${STARTER_ROLE}" \
  "Jaay P6 demarrage transcription - vocaux uniquement" "$BUILD_DIR/policy-demarrage.json"
verifier_role_absent_ou_conforme "$COMPLETION_ROLE" "Jaay-Transcription-Terminee-P6" \
  "arn:aws:iam::${ACCOUNT_ID}:role/${COMPLETION_ROLE}" \
  "Jaay P6 completion transcription - brouillons uniquement" "$BUILD_DIR/policy-terminee.json"
if aws events describe-rule --name "$EVENT_RULE" --region "$REGION" >/dev/null 2>&1; then
  fail "Regle EventBridge deja existante, arret sans modification: $EVENT_RULE"
fi
if aws transcribe get-vocabulary --vocabulary-name "$VOCABULARY_NAME" --region "$REGION" >/dev/null 2>&1; then
  fail "Vocabulaire deja existant, arret sans modification: $VOCABULARY_NAME"
fi
echo "Controles finaux conformes: premiere creation autorisee par le script."

echo "== Roles IAM =="
if [[ "$STARTER_ROLE_EXISTANT" == "1" ]]; then
  echo "Reprise: role starter existant conforme, aucune creation ni modification IAM."
else
  aws iam create-role \
    --role-name "$STARTER_ROLE" \
    --assume-role-policy-document "file://$BUILD_DIR/trust.json" \
    --description "Jaay P6 demarrage transcription - vocaux uniquement" \
    --output json >/dev/null
  aws iam attach-role-policy \
    --role-name "$STARTER_ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  aws iam put-role-policy \
    --role-name "$STARTER_ROLE" \
    --policy-name Jaay-Transcription-Demarrage-P6 \
    --policy-document "file://$BUILD_DIR/policy-demarrage.json"
fi

if [[ "$COMPLETION_ROLE_EXISTANT" == "1" ]]; then
  echo "Reprise: role completion existant conforme, aucune creation ni modification IAM."
else
  aws iam create-role \
    --role-name "$COMPLETION_ROLE" \
    --assume-role-policy-document "file://$BUILD_DIR/trust.json" \
    --description "Jaay P6 completion transcription - brouillons uniquement" \
    --output json >/dev/null
  aws iam attach-role-policy \
    --role-name "$COMPLETION_ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  aws iam put-role-policy \
    --role-name "$COMPLETION_ROLE" \
    --policy-name Jaay-Transcription-Terminee-P6 \
    --policy-document "file://$BUILD_DIR/policy-terminee.json"
fi

echo "== Vocabulaire personnalise =="
verifier_objet_vocabulaire
if [[ "$VOCAB_OBJECT_EXISTANT" == "non" ]]; then
  aws s3api put-object \
    --bucket "$BUCKET_NAME" --region "$REGION" \
    --key "transcriptions/vocabulaire/${VOCABULARY_NAME}.txt" \
    --body "$VOCAB_TXT" --output json >/dev/null
fi
aws transcribe create-vocabulary \
  --vocabulary-name "$VOCABULARY_NAME" \
  --language-code fr-FR \
  --vocabulary-file-uri "s3://${BUCKET_NAME}/transcriptions/vocabulaire/${VOCABULARY_NAME}.txt" \
  --region "$REGION" --output json

echo "== Fonctions Lambda =="
STARTER_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${STARTER_ROLE}"
COMPLETION_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${COMPLETION_ROLE}"
STARTER_ARN="$(aws lambda create-function \
  --function-name "$STARTER_FUNCTION" \
  --runtime python3.12 \
  --role "$STARTER_ROLE_ARN" \
  --handler transcription.handler_demarrer \
  --zip-file "fileb://${ZIP_PATH}" \
  --memory-size 256 --timeout 30 \
  --environment "Variables={BUCKET_NAME=${BUCKET_NAME},VOCABULARY_NAME=${VOCABULARY_NAME}}" \
  --description "Jaay P6 demarrage transcription fr-FR (D-10)" \
  --region "$REGION" --query FunctionArn --output text)"
echo "Starter: $STARTER_ARN"

COMPLETION_ARN="$(aws lambda create-function \
  --function-name "$COMPLETION_FUNCTION" \
  --runtime python3.12 \
  --role "$COMPLETION_ROLE_ARN" \
  --handler transcription.handler_termine \
  --zip-file "fileb://${ZIP_PATH}" \
  --memory-size 256 --timeout 60 \
  --environment "Variables={BUCKET_NAME=${BUCKET_NAME},TABLE_NAME=${TABLE_NAME},VOCABULARY_NAME=${VOCABULARY_NAME}}" \
  --description "Jaay P6 completion transcription et brouillon (D-10)" \
  --region "$REGION" --query FunctionArn --output text)"
echo "Completion: $COMPLETION_ARN"

echo "== Regle EventBridge et permissions =="
RULE_ARN="$(aws events put-rule \
  --name "$EVENT_RULE" \
  --event-pattern "file://$BUILD_DIR/event-pattern.json" \
  --description "Jaay P6 fin de transcription Transcribe" \
  --state ENABLED --region "$REGION" --query RuleArn --output text)"
aws events put-targets \
  --rule "$EVENT_RULE" --region "$REGION" \
  --targets "{\"Id\":\"1\",\"Arn\":\"${COMPLETION_ARN}\"}"

aws lambda add-permission \
  --function-name "$STARTER_FUNCTION" \
  --statement-id jaay-transcription-demarrage-s3 \
  --action lambda:InvokeFunction \
  --principal s3.amazonaws.com \
  --source-arn "arn:aws:s3:::${BUCKET_NAME}" \
  --region "$REGION" >/dev/null
aws lambda add-permission \
  --function-name "$COMPLETION_FUNCTION" \
  --statement-id jaay-transcription-terminee-events \
  --action lambda:InvokeFunction \
  --principal events.amazonaws.com \
  --source-arn "$RULE_ARN" \
  --region "$REGION" >/dev/null

echo "== Notification S3 : lecture complete puis fusion (P5 preserve) =="
aws s3api get-bucket-notification-configuration \
  --bucket "$BUCKET_NAME" --region "$REGION" --output json \
  > "$BUILD_DIR/notification-avant.json"
# ML8_NOTIFICATION_TRANSFORM_BEGIN
STARTER_ARN="$STARTER_ARN" EXPECTED_CLASSIFICATION_ARN="$CLASSIFICATION_ARN" \
python3 - "$BUILD_DIR/notification-avant.json" "$BUILD_DIR/notification-apres.json" <<'PY'
import json
import os
import sys

before_path, after_path = sys.argv[1], sys.argv[2]
with open(before_path, encoding="utf-8") as fh:
    config = json.load(fh)
entries = config.get("LambdaFunctionConfigurations") or []

def fail(message):
    print(f"BLOQUE: {message}", file=sys.stderr)
    sys.exit(3)

def filter_rules(entry):
    return {
        (r.get("Name"), r.get("Value"))
        for r in (((entry.get("Filter") or {}).get("Key") or {}).get("FilterRules") or [])
    }

expected_arn = os.environ["EXPECTED_CLASSIFICATION_ARN"]
starter_arn = os.environ["STARTER_ARN"]
matches = [e for e in entries if e.get("Id") == "JaayClassificationPhotoPost"]
if len(matches) != 1:
    fail(f"entree P5 JaayClassificationPhotoPost trouvee {len(matches)} fois (1 attendue)")
p5 = matches[0]
if (
    p5.get("LambdaFunctionArn") != expected_arn
    or p5.get("Events") != ["s3:ObjectCreated:Post"]
    or filter_rules(p5) != {("Prefix", "entrees/")}
):
    fail("entree P5 differente de l'etat attendu (ARN/evenement/prefixe sans suffixe)")
if any(e.get("LambdaFunctionArn") == starter_arn for e in entries):
    fail("entree(s) pointant deja sur le starter P6: nettoyage prealable requis")
reserved_ids = {
    "JaayClassificationPhotoPostPng",
    *(f"jaay-transcription-demarrage-{ext}" for ext in ("webm", "m4a", "mp3", "ogg")),
}
reserved_present = [e.get("Id") for e in entries if e.get("Id") in reserved_ids]
if reserved_present:
    fail(f"identifiants reserves deja presents, quel que soit leur ARN: {sorted(reserved_present)}")

def make_entry(entry_id, arn, suffix):
    return {
        "Id": entry_id,
        "LambdaFunctionArn": arn,
        "Events": ["s3:ObjectCreated:Post"],
        "Filter": {
            "Key": {
                "FilterRules": [
                    {"Name": "Prefix", "Value": "entrees/"},
                    {"Name": "Suffix", "Value": suffix},
                ]
            }
        },
    }

index = entries.index(p5)
replacement = [
    make_entry("JaayClassificationPhotoPost", expected_arn, ".jpg"),
    make_entry("JaayClassificationPhotoPostPng", expected_arn, ".png"),
]
merged = entries[:index] + replacement + entries[index + 1 :]
for ext in ("webm", "m4a", "mp3", "ogg"):
    merged.append(
        make_entry(f"jaay-transcription-demarrage-{ext}", starter_arn, f".{ext}")
    )
config["LambdaFunctionConfigurations"] = merged
with open(after_path, "w", encoding="utf-8") as fh:
    json.dump(config, fh, indent=2)
    fh.write("\n")
print(
    f"Notification partitionnee par suffixes: {len(merged)} entree(s) Lambda, "
    "P5 conservee en .jpg/.png, configurations etrangeres preservees"
)
PY
# ML8_NOTIFICATION_TRANSFORM_END
aws s3api put-bucket-notification-configuration \
  --bucket "$BUCKET_NAME" --region "$REGION" \
  --notification-configuration "file://$BUILD_DIR/notification-apres.json"

echo "== Verifications finales en lecture seule =="
aws lambda get-function --function-name "$STARTER_FUNCTION" --region "$REGION" \
  --query "Configuration.{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,State:State,LastUpdateStatus:LastUpdateStatus}" --output json
aws lambda get-function --function-name "$COMPLETION_FUNCTION" --region "$REGION" \
  --query "Configuration.{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,State:State,LastUpdateStatus:LastUpdateStatus}" --output json
aws events describe-rule --name "$EVENT_RULE" --region "$REGION" --output json
aws s3api get-bucket-notification-configuration --bucket "$BUCKET_NAME" --region "$REGION" --output json

echo "Deploiement ML-8 termine par le script. Aucun test fonctionnel reel n'a ete execute par ce script."
