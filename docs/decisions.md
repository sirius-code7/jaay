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

## D-04 · Format du catalogue public

- **Date :** 14 décembre 2026
- **Statut :** validée
- **Contexte :** la vitrine lit d'abord un fichier statique (paliers 2 et 3), puis une fonction Lambda (palier 4). Rekognition range les produits dans les cinq rayons imposés par le cahier des charges (palier 5), Transcribe en extrait le prix et l'unité (palier 6), et l'assistant ne répond qu'à partir des produits publiés (palier 7).
- **Décision :** le catalogue public est un document JSON unique. Le fichier `web/catalogue.json` et la réponse de la Lambda du palier 4 ont exactement la même structure : changer de source ne modifie que l'adresse lue par la vitrine, jamais l'interface.
- **Structure :**
  - `demonstration` : `true` tant que le catalogue contient des données fictives ; la vitrine l'indique alors clairement.
  - `rayons` : les cinq rayons imposés, chacun avec un `id` et un `nom`.
  - `produits` : les produits publiés, chacun avec :
    - `id` : identifiant unique ;
    - `nom` ;
    - `rayon` : `id` d'un rayon de la liste ;
    - `prix` : nombre entier en francs CFA ;
    - `unite` : libellé court (« kilo », « pot de 250 g ») ;
    - `vendeuse` : prénom ;
    - `description` : une ou deux phrases, sans promesse de disponibilité, de livraison ni de remise ;
    - `photo` : `null`, ou chemin relatif vers la photo à partir du palier 3.
- **Catalogue public et données internes :** le catalogue public ne contient que les produits publiés et n'expose pas leur statut. La table DynamoDB `jaay-produits` (palier 4) conserve aussi les brouillons, avec leur statut (brouillon ou publié) ; la Lambda n'en renvoie que les produits publiés.
- **Conséquences :**
  - Les cinq produits de `web/catalogue.json` sont des données de démonstration : produits, prix et prénoms des vendeuses sont fictifs.
  - Les filtres de la vitrine sont construits à partir de `rayons`, sans liste codée en dur.
  - Le bissap est rangé dans « Épices », le plus proche des cinq rayons imposés. C'est une limite de classification à mesurer avec Rekognition au palier 5.

## Décisions en attente

- Identité visuelle, à valider sur une planche de style.
- Ce que fait le client pour acheter : se rendre à l'étal ou contacter la vendeuse.
- Outil de déploiement à partir du palier 3 (CloudFormation proposé).
- Politiques IAM préparées palier par palier.
- Modèle Bedrock et garde-fou (palier 7).
- Budget : exclusion des crédits et alertes supplémentaires.
