# P6 Transcribe — runbook CloudShell (préparation ML-8, rien n'est déployé)

- **Statut au 20 décembre 2026 :** accès Transcribe confirmé — compte `535961305607` en forfait `PAID`/`ACTIVE`, région `eu-west-2`, et `aws transcribe list-transcription-jobs --max-results 1` retourne une liste vide. Aucune ressource P6 n'a encore été créée par ML-8 ; le déploiement n'a pas été lancé.
- **Blocage levé :** l'ancien blocage `SubscriptionRequiredException` (forfait Free) ne s'applique plus. Le script conserve néanmoins sa sonde en lecture seule et ses confirmations explicites : si l'accès redevient refusé, il s'arrête avant toute création. Aucun coût Transcribe n'est affirmé ni chiffré ici : les prix applicables doivent être lus et acceptés explicitement par l'opérateur avant de poser `CONFIRME_COUT_P6=oui`.
- **Périmètre préservé :** le bucket, la table `jaay-produits`, les produits publiés et les fonctions P4/P5 ne sont jamais modifiés par ML-8. La notification S3 de P5 est lue intégralement puis fusionnée, jamais écrasée.
- **Preuves P5 :** l'état déployé et testé de P5 est consigné séparément ; ce document ne le réécrit pas.

## 1. Scripts préparés

| Script | Rôle |
|---|---|
| `scripts/deployer-transcription-p6.sh` | Déploiement CloudShell gardé : contrôles préalables bloquants, ZIP déterministe, rôles, vocabulaire, deux fonctions, règle EventBridge, fusion de notification, relectures finales. |
| `scripts/nettoyer-transcription-p6.sh` | Nettoyage standard : sec (affichage) sans `CONFIRME_NETTOYAGE_P6=oui` ; avec confirmation, supprime uniquement règle, entrée de notification de démarrage, fonctions, rôles et vocabulaire ML-8. **Ne supprime jamais les jobs Transcribe ni les objets de `transcriptions/`** : suppression séparée, explicitement autorisée, hors de ce script. |

## 2. Pré-contrôles en lecture seule (CloudShell, région `eu-west-2`)

```bash
aws sts get-caller-identity --query "{Account:Account,Arn:Arn}" --output json; echo "EXIT=$?"
aws dynamodb describe-table --table-name jaay-produits --region eu-west-2 --query "Table.{TableArn:TableArn,TableStatus:TableStatus,KeySchema:KeySchema}" --output json; echo "EXIT=$?"
aws s3api get-bucket-location --bucket jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an --region eu-west-2 --query LocationConstraint --output text; echo "EXIT=$?"
aws s3api get-bucket-notification-configuration --bucket jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an --region eu-west-2 --output json; echo "EXIT=$?"
aws lambda get-function --function-name jaay-transcription-demarrage --region eu-west-2 --query "Configuration.{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,State:State}" --output json; echo "EXIT=$?"
aws lambda get-function --function-name jaay-transcription-terminee --region eu-west-2 --query "Configuration.{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,State:State}" --output json; echo "EXIT=$?"
aws iam get-role --role-name jaay-lambda-transcription-demarrage-role --query "Role.{RoleName:RoleName,Arn:Arn,Path:Path}" --output json; echo "EXIT=$?"
aws iam get-role --role-name jaay-lambda-transcription-terminee-role --query "Role.{RoleName:RoleName,Arn:Arn,Path:Path}" --output json; echo "EXIT=$?"
aws transcribe get-vocabulary --vocabulary-name jaay-vocabulaire-fr --region eu-west-2 --output json; echo "EXIT=$?"
aws events describe-rule --name jaay-transcription-terminee --region eu-west-2 --query "Rule.{Name:Name,Arn:Arn,State:State}" --output json; echo "EXIT=$?"
```

Lecture attendue au premier déploiement : compte `535961305607`, table `ACTIVE`, bucket en `eu-west-2`, notification existante contenant exactement une entrée `JaayClassificationPhotoPost` (ARN de la classification attendu, `s3:ObjectCreated:Post`, préfixe `entrees/` sans suffixe), fonctions/rôles/règle/vocabulaire absents (`ResourceNotFoundException`/`NoSuchEntity`/`NotFoundException` selon le service). Un `AccessDenied` ou une session expirée rend l'état indéterminé : arrêter, ne pas improviser de création.

## 3. Politiques IAM intégrales prévues

Confiance commune aux deux rôles :

```json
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
```

Rôle de démarrage (`jaay-lambda-transcription-demarrage-role`, politique inline `Jaay-Transcription-Demarrage-P6`, plus `AWSLambdaBasicExecutionRole` managée) :

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadDepositedVocalsOnly",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": [
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.webm",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.m4a",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.mp3",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.ogg"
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
    }
  ]
}
```

Rôle de complétion (`jaay-lambda-transcription-terminee-role`, politique inline `Jaay-Transcription-Terminee-P6`, plus `AWSLambdaBasicExecutionRole` managée) :

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadVocalsAndTranscriptsOnly",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": [
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.webm",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.m4a",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.mp3",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/entrees/*/vocal.ogg",
        "arn:aws:s3:::jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an/transcriptions/*/*.json"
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
      "Resource": ["arn:aws:dynamodb:eu-west-2:535961305607:table/jaay-produits"]
    }
  ]
}
```

La ressource `"*"` des actions de jobs est celle des politiques préparées en ML-7/ML-8 pour la création et la relecture de jobs ; si le service expose une portée par job au moment de l'exécution, elle devra être resserrée par une correction séparée plutôt qu'improvisée dans la session.

## 4. Déploiement (uniquement lorsque Transcribe est accessible et le coût accepté)

Le script refuse de créer quoi que ce soit tant que la sonde `list-transcription-jobs` échoue ou que les deux confirmations explicites ne sont pas posées. Les coûts applicables ne sont ni estimés ni garantis par le script : l'opérateur doit les avoir lus et acceptés au préalable pour le forfait Paid/ACTIVE actuel (le script ne modifie pas le forfait).

```bash
CONFIRME_COUT_P6=oui CONFIRME_DEPLOIEMENT_P6=oui bash scripts/deployer-transcription-p6.sh
```

Le script exécute ensuite, dans l'ordre : contrôles compte/région et sonde Transcribe ; relectures table/bucket et refus de toute collision de nom ; construction du ZIP déterministe `build/jaay-transcription-p6.zip` (entrée unique `transcription.py`, horodatage figé) et du fichier de vocabulaire depuis `VOCABULAIRE_TERMES` ; création des deux rôles ; téléversement du fichier de vocabulaire sous `transcriptions/vocabulaire/jaay-vocabulaire-fr.txt` puis `create-vocabulary` en `fr-FR` ; création des deux fonctions (démarrage : `transcription.handler_demarrer`, 256 Mo/30 s ; complétion : `transcription.handler_termine`, 256 Mo/60 s ; Python 3.12) ; règle EventBridge `jaay-transcription-terminee` filtrée sur les statuts `COMPLETED`/`FAILED` et sa permission ; permissions Lambda pour S3 (démarrage) puis EventBridge (complétion) ; **enfin** relecture complète de la notification du bucket, vérification stricte de l'entrée P5 d'origine (identifiant unique, ARN de classification attendu, `s3:ObjectCreated:Post`, préfixe `entrees/` sans suffixe), puis **partition par suffixes** : l'entrée P5 est remplacée par deux entrées de même ARN en `.jpg` et `.png`, et quatre entrées de démarrage `jaay-transcription-demarrage-webm|m4a|mp3|ogg` sont ajoutées avec les mêmes préfixe et événement — aucune clé ne peut correspondre à deux entrées, et toutes les autres configurations du bucket sont préservées à l'identique. Toute divergence par rapport à cet état attendu arrête le script avant la pose. Si la pose de notification est refusée, le script s'arrête sans forcer : consigner l'erreur complète pour analyse avant tout nouvel essai.

## 5. Vérifications post-déploiement (lecture seule)

```bash
aws lambda get-function --function-name jaay-transcription-demarrage --region eu-west-2 --query "Configuration.{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,Role:Role,MemorySize:MemorySize,Timeout:Timeout,State:State,LastUpdateStatus:LastUpdateStatus}" --output json
aws lambda get-function --function-name jaay-transcription-terminee --region eu-west-2 --query "Configuration.{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,Role:Role,MemorySize:MemorySize,Timeout:Timeout,State:State,LastUpdateStatus:LastUpdateStatus}" --output json
aws iam list-attached-role-policies --role-name jaay-lambda-transcription-demarrage-role --output json
aws iam list-role-policies --role-name jaay-lambda-transcription-demarrage-role --output json
aws iam list-attached-role-policies --role-name jaay-lambda-transcription-terminee-role --output json
aws iam list-role-policies --role-name jaay-lambda-transcription-terminee-role --output json
aws transcribe get-vocabulary --vocabulary-name jaay-vocabulaire-fr --region eu-west-2 --output json
aws events describe-rule --name jaay-transcription-terminee --region eu-west-2 --output json
aws events list-targets-by-rule --rule jaay-transcription-terminee --region eu-west-2 --output json
aws s3api get-bucket-notification-configuration --bucket jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an --region eu-west-2 --output json
```

Le `CodeSha256` déployé doit correspondre au SHA-256 du ZIP construit par le script (conversion base64→hex). Relire aussi, dans la notification finale, les six entrées attendues — P5 en `.jpg` (identifiant d'origine) et `.png` vers l'ARN de classification, P6 en `.webm`/`.m4a`/`.mp3`/`.ogg` vers l'ARN de démarrage, toutes en `s3:ObjectCreated:Post` avec le préfixe `entrees/` — et vérifier que toute configuration étrangère présente avant déploiement est toujours là, inchangée.

## 6. Test fonctionnel contrôlé (autorisation séparée, non exécuté par ML-8)

1. Déposer **un** vocal de test par le parcours présigné existant, avec un `depot_id` connu ; ne rien publier.
2. Suivre le job en lecture seule : `aws transcribe list-transcription-jobs --region eu-west-2` puis `aws transcribe get-transcription-job --transcription-job-name <job>` jusqu'à un statut terminal, sans affirmer de délai.
3. Relire le brouillon : `aws dynamodb get-item --table-name jaay-produits --region eu-west-2 --key '{"produit_id":{"S":"<depot_id>"}}'` et vérifier `transcription_statut`, `nom_propose`/`prix_propose`/`unite_propose` contre l'audio réel, sans comparer à un résultat inventé.
4. Vérifier que le catalogue public n'a pas changé (aucun brouillon publié) et que les champs photo/classification du brouillon sont intacts.
5. Mesure de preuve (palier 6) seulement ensuite : dix vocaux, prix/unité corrects visés dans au moins huit cas, tableau avec/sans vocabulaire, un énoncé franco-wolof commenté honnêtement. Les formats `mp3`/`ogg` et le mapping `m4a`→`mp4` restent à confirmer par ces essais réels ; D-01 n'a vérifié que WebM, MP4 et M4A.

## 7. Nettoyage standard et destruction séparée

Aperçu sans aucun appel AWS :

```bash
bash scripts/nettoyer-transcription-p6.sh
```

Nettoyage confirmé (vérifie d'abord les six entrées P5/P6 par ARN, événement, préfixe et suffixe — tout écart arrête sans écrire dans S3 — puis restaure l'entrée P5 d'origine unique en retirant les quatre entrées P6, et supprime règle, fonctions, rôles et vocabulaire ML-8) :

```bash
CONFIRME_NETTOYAGE_P6=oui bash scripts/nettoyer-transcription-p6.sh
```

**Jamais dans ce nettoyage standard** : suppression des jobs Transcribe ou des objets de `transcriptions/` (transcripts et fichier de vocabulaire téléversé), qui sont des données et des preuves potentielles. Toute suppression de jobs ou d'objets `transcriptions/` exige une opération séparée, explicitement autorisée — elle n'existe pas dans les scripts ML-8. Les brouillons DynamoDB déjà enrichis subsistent après nettoyage, sans effet sur le catalogue publié.
