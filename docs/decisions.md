# Journal des décisions

Chaque décision est datée et justifiée. Une décision n'est jamais réécrite : on la remplace par une nouvelle entrée qui la cite.

## D-01 · Une seule région : eu-west-2 (Londres)

- **Date :** 14 décembre 2026
- **Statut :** validée
- **Contexte :** le cahier des charges impose une seule région pour tout le projet. Rekognition doit lire les photos rangées dans S3, ce qui exige que le compartiment soit dans la même région que Rekognition. Le projet avait démarré à Stockholm (`eu-north-1`), où Rekognition n'est pas disponible (documentation AWS consultée le 13 décembre 2026).
- **Décision d'architecture :** Londres (`eu-west-2`) est la région cible du projet. Toute nouvelle ressource régionale y est créée.
- **État de la migration au 14 décembre 2026 :** en cours. Les ressources de Stockholm (instance EC2 et groupe de sécurité `jaay-web-http`) restent en place jusqu'à ce que l'instance de remplacement à Londres soit opérationnelle et que les preuves du palier 2 soient validées. Le projet ne tient dans une seule région qu'une fois cette migration terminée.
- **Vérifié pour Londres** (documentation AWS, 14 décembre 2026) :
  - Rekognition : DetectLabels et DetectModerationLabels, lecture directe depuis S3, images JPEG et PNG jusqu'à 15 Mo.
  - Transcribe : transcription par lots en `fr-FR`, vocabulaire personnalisé créé dans la même région, formats WebM, MP4 et M4A, événement EventBridge « Transcribe Job State Change ».
  - Bedrock : Nova Lite disponible dans la région, API Converse ; Guardrails disponible, français pris en charge.
- **Conséquences :**
  - Bedrock sans profil d'inférence interrégional ; Guardrails au niveau Classique, car le niveau Standard utilise l'inférence interrégionale.
  - Les éléments globaux déjà configurés sont conservés : compte, budget, utilisateurs et groupe IAM, rôle de l'instance.

## D-02 · Palier 2 : nouvelle instance lancée par script, avec données utilisateur

- **Date :** 14 décembre 2026
- **Statut :** validée
- **Contexte :** le palier 2 exige une instance « dont les données utilisateur installent un serveur web et publient une première page de cinq produits ». La première instance, à Stockholm, a été configurée à la main par Session Manager. Les données utilisateur ne s'exécutent qu'au premier démarrage.
- **Décision :** une nouvelle instance t3.micro sous Amazon Linux 2023 est lancée à Londres par un script AWS CLI versionné, avec des données utilisateur versionnées. Pas de CloudFormation pour cette instance temporaire : elle disparaît au palier 3, et un lancement direct réutilise les permissions existantes.
- **Conséquences :**
  - Le script de lancement et les données utilisateur sont dans le dépôt.
  - La politique `Jaay-EC2-Developer` est inspectée avant toute adaptation à Londres ; seules les modifications strictement nécessaires sont proposées.
  - Les ressources IAM existantes ne sont pas recréées.

## D-03 · Vitrine en HTML, CSS et JavaScript natifs

- **Date :** 14 décembre 2026
- **Statut :** validée
- **Contexte :** téléphones d'entrée de gamme, données mobiles coûteuses, délai court, budget limité.
- **Décision :** ni framework, ni étape de construction, ni dépendance chargée à l'exécution.
- **Conséquences :** la même vitrine, avec cinq produits de démonstration, sert au palier 2 (EC2) puis au palier 3 (S3 et CloudFront).

## Décisions en attente

- Identité visuelle, à valider sur une planche de style.
- Ce que fait le client pour acheter : se rendre à l'étal ou contacter la vendeuse.
- Outil de déploiement à partir du palier 3 (CloudFormation proposé).
- Politiques IAM préparées palier par palier.
- Modèle Bedrock et garde-fou (palier 7).
- Budget : exclusion des crédits et alertes supplémentaires.
