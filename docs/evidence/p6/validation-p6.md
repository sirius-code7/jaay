# P6 · Transcription des vocaux — preuves de validation

- **Date de consignation :** 20 décembre 2026
- **Périmètre :** chaîne automatique complète du palier 6 — dépôt vocal dans `entrees/<depot_id>/`, Lambda de démarrage `jaay-transcription-demarrage`, Amazon Transcribe `fr-FR` avec vocabulaire `jaay-vocabulaire-fr`, événement de fin EventBridge, Lambda de complétion `jaay-transcription-terminee`, brouillon DynamoDB dans `jaay-produits`. Région unique `eu-west-2`, bucket `jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an`.
- **Critère du cahier des charges (PDF p. 5) :** transcription automatique de chaque vocal déposé, rattachée au brouillon correspondant ; vocabulaire personnalisé avec les produits du marché (bissap, ditakh, madd, bouye, thiouraye, thiakry…) et les quartiers de Dakar ; extraction du nom, du prix et de l'unité. Preuve attendue : sur dix messages vocaux, prix et unité corrects dans au moins huit cas ; tableau avec/sans vocabulaire ; un message mêlant français et wolof commenté honnêtement.

## Protocole exécuté

Dix annonces françaises de prix/unité ont été générées par synthèse vocale française (voix claire, sans bruit de marché) et déposées une à une par le flux présigné existant (vocal uniquement, aucun déclenchement manuel) : batch A avec le vocabulaire personnalisé (environnement du starter par défaut), batch B avec `VOCABULARY_NAME=""` temporaire puis restauré et revérifié. Un onzième vocal franco-wolof complète le batch A. Aucun brouillon n'a été modifié manuellement ; aucun job n'a été démarré hors du circuit automatique. Chaque dépôt, job, transcript et brouillon a été relu en lecture seule.

## Résultats — batch A (avec vocabulaire)

| # | Dépôt | Job Transcribe | Nom extrait | Prix | Unité | Prix+unité |
|---|---|---|---|---|---|---|
| 01 | `d5784e09-cd63-431f-be8c-190de1f6bb33` | `COMPLETED` | Manque de Casamance | 1000 | kilo | oui |
| 02 | `e999f92a-f517-4fec-8b9d-00c966658440` | `COMPLETED` | Bisssappe rouge | 1500 | sachet | oui |
| 03 | `325955b5-2692-46d5-9f03-e97882bb1681` | `COMPLETED` | Burre de karité | 2000 | pot | oui |
| 04 | `8da18652-4c26-43c3-8c0a-45992af961d9` | `COMPLETED` | Pannw | 9000 | pièce | oui |
| 05 | `7542e18e-ac15-451d-90bc-266ce18bc5cd` | `COMPLETED` | Panier tressé | 3500 | pièce | oui |
| 06 | `b9170aa1-eaac-4f3a-a8eb-fc3964c62714` | `COMPLETED` | Tiacri | 1000 | paquet | oui |
| 07 | `10a1636b-2379-405a-bd47-feca4dd0bac8` | `COMPLETED` | 10 tac | 2500 | kilo | oui |
| 08 | `d18f0f7b-351f-4f5d-8db9-3303dc6ddc2b` | `COMPLETED` | Bouille | 3000 | sac | oui |
| 09 | `e875ae84-7b7c-4a88-ad02-28994f7c7338` | `COMPLETED` | madd | 2000 | kilo | oui |
| 10 | `05b0972f-e450-43ce-ae34-1427ed99916d` | `COMPLETED` | Jus de bissap | 1500 | bouteille | oui |

Cas franco-wolof (`08af68e6-fff3-4691-aa93-dacaaa9103e5`, « Madd, junni bene franc, kilo bi ») : job `COMPLETED`, nom `madd` extrait, prix et unité `None` — le nombre wolof n'est pas converti et rien n'est inventé.

## Résultats — batch B (sans vocabulaire)

| # | Dépôt | Job Transcribe | Nom extrait | Prix | Unité | Prix+unité |
|---|---|---|---|---|---|---|
| 01 | `098460cb-3c8a-4afe-98a7-d13c0410bea0` | `COMPLETED` | Manque de Casamance | 1000 | kilo | oui |
| 02 | `28c02519-967b-4397-a8a5-48f265be028e` | `COMPLETED` | Bissape rouge | 1500 | sachet | oui |
| 03 | `cb2b17af-280e-4b20-bda8-cce3d0bc9782` | `COMPLETED` | Beurre de karité | 2000 | pot | oui |
| 04 | `876543d7-ca5e-413a-9ec7-a88f99d02bd7` | `COMPLETED` | Pennyw | 9000 | pièce | oui |
| 05 | `a3113137-e408-4856-8e5d-804577180cd6` | `COMPLETED` | Panier tressé | 3500 | pièce | oui |
| 06 | `1fc43a60-55b8-47d9-89d0-9f853e26c099` | `COMPLETED` | Tri | 1000 | paquet | oui |
| 07 | `e4a99c55-691f-42dc-9ce7-e59450223244` | `COMPLETED` | 10 tac | 2500 | kilo | oui |
| 08 | `7a6927c6-6e8c-4607-abd0-ea7f7e82fc77` | `COMPLETED` | Bouille | 3000 | sac | oui |
| 09 | `02215632-08f1-44ba-9997-0706eb537c12` | `COMPLETED` | Mad | 2000 | kilo | oui |
| 10 | `1bc12bde-135e-41ac-87f2-9d64c44f312e` | `COMPLETED` | Jus de bissap | 1500 | bouteille | oui |

## Comparaison avec / sans vocabulaire et lecture honnête

- **Prix + unité : 10/10 dans les deux batches.** Le critère du palier (au moins huit cas) est atteint dans les deux conditions sur ces voix de synthèse.
- **Nom exact (normalisé) : 3/10 dans les deux batches** (avec vocabulaire : cas 05, 09, 10 ; sans : cas 03, 05, 10). Le vocabulaire corrige la forme du mot local `madd` (exact avec, `Mad` sans) mais dégrade ou ne change rien ailleurs sur synthèse vocale ; aucun gain net mesurable sur le nom dans cette campagne. Les erreurs de nom restantes tiennent à la prononciation de la voix de synthèse et à l'ambiguïté acoustique, pas au pipeline.
- **Franco-wolof** : le nom est extrait, le prix wolof n'est pas converti (aucun prix inventé) — limite assumée de l'extraction française actuelle, à traiter au palier 7 si le produit doit être complété par la vendeuse à la validation.

## Preuves du circuit automatique

- Déclenchement : les journaux du starter montrent les invocations automatiques sur `ObjectCreated:Post` suffixés (partition `.webm/.m4a/.mp3/.ogg` coexistant avec P5 `.jpg/.png`, notification relue identique avant/après campagne).
- Transcription : 21 jobs `COMPLETED` (11 batch A + 10 batch B), aucun `FAILED`, sorties écrites dans le bucket Jaay sous `transcriptions/<depot_id>/<job>.json` avec fichiers de contrôle `.write_access_check_file.temp`.
- Fin de chaîne : la Lambda de complétion a lu chaque transcript (formes S3 préfixée et HTTPS du bucket Jaay couvertes par les tests) et écrit chaque brouillon en `statut=brouillon`, `transcription_statut=terminee`, produit jamais publié : le catalogue public est resté à 5 produits identiques pendant toute la campagne.
- P5 intact : `CodeSha256` de `jaay-classification-photo` inchangé avant/après (`hywbCOAkGvl1So1D4Ef9w301s8mWL/33J7EBXDVmM1E=`), notification inchangée, aucun fichier `lambda/classification/` modifié.

## Tests logiciels

- Suite complète locale : **76 tests réussis** (catalogue 7, dépôt 13, classification 21, transcription 35), clients AWS simulés.
- Harnais de reprise du déploiement (faux `aws`, 13 contrôles) et vérificateur de rôles du nettoyage extrait du script (3 contrôles) : verts.
- `bash -n` des deux scripts P6 et `git diff --check` : exit 0.

## Ressources AWS concernées

Fonctions `jaay-transcription-demarrage` et `jaay-transcription-terminee` (même `CodeSha256` `Tsggup1OuUwSjg/lB4XUz+nqjB1t+EMgGVWUdJvkk7M=`, déjà déployé avant la campagne — aucun redéploiement de code pendant la validation), rôles `jaay-lambda-transcription-demarrage-role` (politique effective : lecture vocaux, démarrage de jobs, `PutObject` sur `transcriptions/*/.write_access_check_file.temp` et `transcriptions/*/jaay-*.json`, `GetBucketLocation`, `ListBucket` ajouté à l'étape C) et `jaay-lambda-transcription-terminee-role` (lecture vocaux et transcripts, `GetTranscriptionJob`, lecture/écriture du seul brouillon par clé), vocabulaire `jaay-vocabulaire-fr` (`READY`, `fr-FR`), règle EventBridge `jaay-transcription-terminee`, objets `entrees/<depot_id>/vocal.m4a`, `transcriptions/<depot_id>/*.json` et champs de transcription des brouillons. Aucune suppression n'a été effectuée ; l'environnement du starter a été restauré à `VOCABULARY_NAME=jaay-vocabulaire-fr` et revérifié après le batch B.

## Coût estimé

21 jobs d'environ 4 à 6 secondes d'audio (≈ 2 minutes au total), 42 invocations Lambda de 256 Mo, quelques requêtes S3 et journaux CloudWatch : ordre de grandeur de quelques centimes USD au maximum, très inférieur à l'alerte budgétaire de 10 $. Aucun relevé Cost Explorer n'a été lu pour cette campagne ; il s'agit d'une estimation d'ordre de grandeur, pas d'une facture.

## Commits correspondants

- `f547325f0fda88a30e64491b07511a5e6319a79e` — resynchronisation du démarrage Transcribe (commit A).
- `4d5fb9c10daddda792d5c347aea853ebcc9c60da` — permissions d'écriture/lecture des transcripts (commit B).
- Commit du code de finalisation (sortie préfixée `OutputKey`, HTTPS Jaay, limite de lecture, tests associés) et commit de synchronisation des scripts sur les politiques effectives : voir `git log` de la branche au moment de la lecture (`fix: traiter les sorties Transcribe S3 et HTTPS gerees`, `fix: synchroniser les scripts sur les permissions P6 deployees`).
- Présent document : commit de clôture P6 (`docs: consigner la validation P6 et ses preuves`).

## Limites restantes

- Vocaux de campagne générés par synthèse vocale française claire : aucune voix de vendeuse réelle, aucun bruit de marché. La mesure devra être rejouée sur des voix réelles en démo si l'intervenant l'exige.
- Noms transcrits imparfaits sur les mots locaux malgré le vocabulaire (cf. tableaux) ; la validation humaine P7 est précisément prévue pour corriger ces champs avant publication.
- Prix franco-wolof non converti (voir ci-dessus) ; formats `mp3`/`ogg` du dépôt non exercés par cette campagne (seul le `m4a` a été déposé).
- Les brouillons de campagne subsistent dans la table (volontairement conservés comme preuves) ; ils sont invisibles du catalogue public.
