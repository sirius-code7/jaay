#!/usr/bin/env bash
# Jaay P6 (ML-8) — nettoyage standard des ressources de transcription.
#
# Securite par construction :
# - sans CONFIRME_NETTOYAGE_P6=oui, ce script affiche le plan et ne fait
#   aucun appel AWS ;
# - il ne supprime JAMAIS les jobs Transcribe ni les objets du prefixe
#   transcriptions/ : ce sont des donnees et des preuves potentielles.
#   Leur suppression exigerait une operation separee, explicitement
#   autorisee, qui n'est volontairement pas contenue dans ce script ;
# - il ne touche ni au bucket, ni a la table, ni aux produits, ni aux
#   fonctions P4/P5, et il preserve les autres entrees de notification S3.
set -euo pipefail

REGION="eu-west-2"
ACCOUNT_ID="535961305607"
BUCKET_NAME="jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an"
VOCABULARY_NAME="jaay-vocabulaire-fr"
STARTER_FUNCTION="jaay-transcription-demarrage"
COMPLETION_FUNCTION="jaay-transcription-terminee"
STARTER_ROLE="jaay-lambda-transcription-demarrage-role"
COMPLETION_ROLE="jaay-lambda-transcription-terminee-role"
EVENT_RULE="jaay-transcription-terminee"
CLASSIFICATION_ARN="arn:aws:lambda:eu-west-2:535961305607:function:jaay-classification-photo"
STARTER_ARN_EXPECTED="arn:aws:lambda:eu-west-2:535961305607:function:jaay-transcription-demarrage"
BUILD_DIR="build/p6-ml8"

if [[ "${CONFIRME_NETTOYAGE_P6:-}" != "oui" ]]; then
  echo "NETTOYAGE ML-8 EN MODE AFFICHAGE (aucun appel AWS effectue)."
  echo "Avec CONFIRME_NETTOYAGE_P6=oui, ce script supprimerait uniquement :"
  echo "  - la regle EventBridge $EVENT_RULE et ses cibles ;"
  echo "  - les quatre entrees de notification S3 de demarrage"
  echo "    jaay-transcription-demarrage-* (apres verification stricte des"
  echo "    six entrees P5/P6, l'entree P5 d'origine est restauree et toutes"
  echo "    les autres configurations sont preservees) ;"
  echo "  - les fonctions $STARTER_FUNCTION et $COMPLETION_FUNCTION ;"
  echo "  - les roles $STARTER_ROLE et $COMPLETION_ROLE"
  echo "    (politiques inline puis managée des journaux retirees) ;"
  echo "  - le vocabulaire personnalise $VOCABULARY_NAME."
  echo "Seront expressement preserves : tous les jobs Transcribe,"
  echo "tous les objets du prefixe transcriptions/, les brouillons"
  echo "DynamoDB, le bucket, la table et les fonctions P4/P5."
  echo "Pour executer : CONFIRME_NETTOYAGE_P6=oui bash scripts/nettoyer-transcription-p6.sh"
  exit 0
fi

fail() {
  echo "BLOQUE: $*" >&2
  exit 3
}

mkdir -p "$BUILD_DIR"

echo "== Controle compte et region =="
ACTUAL_ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
[[ "$ACTUAL_ACCOUNT" == "$ACCOUNT_ID" ]] || fail "Compte inattendu: $ACTUAL_ACCOUNT"
echo "Compte $ACTUAL_ACCOUNT, region $REGION."

echo "== Notification S3 : verification stricte des six entrees puis restauration P5 =="
aws s3api get-bucket-notification-configuration \
  --bucket "$BUCKET_NAME" --region "$REGION" --output json \
  > "$BUILD_DIR/notification-avant-nettoyage.json"
# ML8_NOTIFICATION_RESTORE_BEGIN
EXPECTED_CLASSIFICATION_ARN="$CLASSIFICATION_ARN" \
EXPECTED_STARTER_ARN="$STARTER_ARN_EXPECTED" \
python3 - "$BUILD_DIR/notification-avant-nettoyage.json" "$BUILD_DIR/notification-apres-nettoyage.json" "$BUILD_DIR/notification-mode.txt" <<'PY'
import json
import os
import sys

before_path, after_path, mode_path = sys.argv[1], sys.argv[2], sys.argv[3]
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

def matches(entry, entry_id, arn, rules):
    return (
        entry.get("Id") == entry_id
        and entry.get("LambdaFunctionArn") == arn
        and entry.get("Events") == ["s3:ObjectCreated:Post"]
        and filter_rules(entry) == rules
    )

classification_arn = os.environ["EXPECTED_CLASSIFICATION_ARN"]
starter_arn = os.environ["EXPECTED_STARTER_ARN"]
prefix_only = {("Prefix", "entrees/")}

def with_suffix(suffix):
    return prefix_only | {("Suffix", suffix)}

orig_id = "JaayClassificationPhotoPost"
png_id = "JaayClassificationPhotoPostPng"
p6_ids = {ext: f"jaay-transcription-demarrage-{ext}" for ext in ("webm", "m4a", "mp3", "ogg")}

orig_candidates = [e for e in entries if e.get("Id") == orig_id]
orig_exact = [e for e in orig_candidates if matches(e, orig_id, classification_arn, prefix_only)]
jpg_exact = [e for e in orig_candidates if matches(e, orig_id, classification_arn, with_suffix(".jpg"))]
png_exact = [
    e for e in entries
    if matches(e, png_id, classification_arn, with_suffix(".png"))
]
p6_exact = {}
for ext, entry_id in p6_ids.items():
    p6_exact[ext] = [
        e for e in entries
        if matches(e, entry_id, starter_arn, with_suffix(f".{ext}"))
    ]
starter_entries = [e for e in entries if e.get("LambdaFunctionArn") == starter_arn]
reserved_ids = {png_id, *p6_ids.values()}
reserved_present = [e for e in entries if e.get("Id") in reserved_ids]

if (
    len(orig_candidates) == 1
    and len(orig_exact) == 1
    and not png_exact
    and all(len(v) == 0 for v in p6_exact.values())
    and not starter_entries
    and not reserved_present
):
    mode = "none"
    restored = entries
elif (
    len(orig_candidates) == 1
    and len(jpg_exact) == 1
    and len(png_exact) == 1
    and all(len(v) == 1 for v in p6_exact.values())
    and len(starter_entries) == 4
    and len(reserved_present) == 5
):
    mode = "restore"
    jpg_entry = jpg_exact[0]
    png_entry = png_exact[0]
    p6_entries = {id(e) for values in p6_exact.values() for e in values}
    restored = []
    for entry in entries:
        if entry is jpg_entry:
            restored.append(
                {
                    "Id": orig_id,
                    "LambdaFunctionArn": classification_arn,
                    "Events": ["s3:ObjectCreated:Post"],
                    "Filter": {
                        "Key": {
                            "FilterRules": [
                                {"Name": "Prefix", "Value": "entrees/"}
                            ]
                        }
                    },
                }
            )
        elif entry is png_entry or id(entry) in p6_entries:
            continue
        else:
            restored.append(entry)
else:
    fail(
        "configuration de notification differente des etats attendus "
        f"(P5 origine={len(orig_exact)}, P5 jpg={len(jpg_exact)}, "
        f"P5 png={len(png_exact)}, entrees starter par ARN={len(starter_entries)}, "
        f"entrees a identifiant reserve={len(reserved_present)}); "
        "arret avant toute ecriture S3 et avant toute suppression"
    )

config["LambdaFunctionConfigurations"] = restored
with open(after_path, "w", encoding="utf-8") as fh:
    json.dump(config, fh, indent=2)
    fh.write("\n")
with open(mode_path, "w", encoding="utf-8") as fh:
    fh.write(mode + "\n")
print(f"Notification verifiee (mode={mode}): {len(restored)} entree(s) apres restauration")
PY
# ML8_NOTIFICATION_RESTORE_END
NOTIFICATION_MODE="$(cat "$BUILD_DIR/notification-mode.txt")"
if [[ "$NOTIFICATION_MODE" == "restore" ]]; then
  aws s3api put-bucket-notification-configuration \
    --bucket "$BUCKET_NAME" --region "$REGION" \
    --notification-configuration "file://$BUILD_DIR/notification-apres-nettoyage.json"
  echo "Notification restauree: P5 d'origine retablie, entrees P6 retirees, autres configurations preservees."
else
  echo "Notification deja a l'etat P5 d'origine: aucune pose effectuee."
fi

echo "== Regle EventBridge =="
if aws events describe-rule --name "$EVENT_RULE" --region "$REGION" >/dev/null 2>&1; then
  TARGET_IDS="$(aws events list-targets-by-rule --rule "$EVENT_RULE" --region "$REGION" --query 'Targets[].Id' --output text)"
  if [[ -n "$TARGET_IDS" ]]; then
    # shellcheck disable=SC2086
    aws events remove-targets --rule "$EVENT_RULE" --region "$REGION" --ids $TARGET_IDS >/dev/null
  fi
  aws events delete-rule --name "$EVENT_RULE" --region "$REGION" >/dev/null
  echo "Regle $EVENT_RULE supprimee."
else
  echo "Regle $EVENT_RULE absente, ignoree."
fi

echo "== Fonctions Lambda =="
for FN in "$STARTER_FUNCTION" "$COMPLETION_FUNCTION"; do
  if aws lambda get-function --function-name "$FN" --region "$REGION" >/dev/null 2>&1; then
    aws lambda delete-function --function-name "$FN" --region "$REGION" >/dev/null
    echo "Fonction supprimee: $FN"
  else
    echo "Fonction absente, ignoree: $FN"
  fi
done

echo "== Roles IAM =="
delete_role_if_present() {
  local role="$1"
  if ! aws iam get-role --role-name "$role" >/dev/null 2>&1; then
    echo "Role absent, ignore: $role"
    return 0
  fi
  local inline_names
  inline_names="$(aws iam list-role-policies --role-name "$role" --query 'PolicyNames[]' --output text)"
  for policy_name in $inline_names; do
    aws iam delete-role-policy --role-name "$role" --policy-name "$policy_name" >/dev/null
    echo "Politique inline supprimee: $role/$policy_name"
  done
  if aws iam list-attached-role-policies --role-name "$role" \
      --query 'AttachedPolicies[].PolicyArn' --output text \
      | grep -q 'AWSLambdaBasicExecutionRole'; then
    aws iam detach-role-policy \
      --role-name "$role" \
      --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole >/dev/null
    echo "Politique de journaux detachee: $role"
  fi
  aws iam delete-role --role-name "$role" >/dev/null
  echo "Role supprime: $role"
}
delete_role_if_present "$STARTER_ROLE"
delete_role_if_present "$COMPLETION_ROLE"

echo "== Vocabulaire personnalise =="
VOCABULAIRE_NON_SUPPRIME=0
VOCAB_OUTPUT="$(aws transcribe get-vocabulary --vocabulary-name "$VOCABULARY_NAME" --region "$REGION" --output json 2>&1)"
VOCAB_RC=$?
if [[ $VOCAB_RC -eq 0 ]]; then
  aws transcribe delete-vocabulary \
    --vocabulary-name "$VOCABULARY_NAME" --region "$REGION" >/dev/null
  echo "Vocabulaire supprime: $VOCABULARY_NAME"
elif echo "$VOCAB_OUTPUT" | grep -Eq 'SubscriptionRequiredException|AccessDenied'; then
  echo "Vocabulaire non supprime: service Transcribe inaccessible dans cette session." >&2
  echo "$VOCAB_OUTPUT" >&2
  VOCABULAIRE_NON_SUPPRIME=1
elif echo "$VOCAB_OUTPUT" | grep -Eq 'NotFoundException|BadRequestException|does not exist|not found'; then
  echo "Vocabulaire absent, ignore."
else
  echo "$VOCAB_OUTPUT" >&2
  VOCABULAIRE_NON_SUPPRIME=1
fi

echo "Nettoyage standard termine."
echo "Preserves volontairement : jobs Transcribe, objets transcriptions/, brouillons DynamoDB, bucket, table, P4/P5."
if [[ "$VOCABULAIRE_NON_SUPPRIME" -ne 0 ]]; then
  echo "Nettoyage partiel : le vocabulaire reste a supprimer lorsque Transcribe sera accessible." >&2
  exit 3
fi
