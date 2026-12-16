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

## D-05 · Identité visuelle : l'auvent et l'étiquette

- **Date :** 14 décembre 2026
- **Statut :** décision de conception validée pour le projet ; validation collective et culturelle en attente.
- **Contexte :** Jaay doit avoir une identité propre, chaleureuse et sans clichés, rester lisible sur des téléphones d'entrée de gamme, souvent en plein soleil, et donner un accès rapide au catalogue.
- **Décision de conception :** l'accueil de la vitrine est un mur clair coiffé d'un petit auvent. La référence est architecturale, l'auvent de façade, transposée sans reproduire de photographie. C'est un choix créatif pour Jaay, pas une représentation authentifiée du marché Tilène.
  - L'auvent : une toiture stylisée en tuiles creuses couleur carton, un bord avant plus sombre, une ombre en aplat sur le mur et deux supports latéraux discrets. Il coiffe l'accueil sans courir sur toute la largeur de l'écran.
  - L'étiquette : sur chaque fiche, le prix est écrit sur une étiquette en carton, inclinée et percée. Elle reste l'élément distinctif des fiches produits.
  - Couleurs : carton `#d8b98a` (toiture et étiquettes), creux des tuiles `#c6a473`, bord avant `#a5804c`, supports `#7d6340`, ombre `#e7e4dc` ; craie `#ffffff` (mur et fiches), chaux `#eef2f0` (fond), marqueur `#000000`, encre `#3d4441`, alerte `#a4161a` ; bleu `#1f4e8c`, réservé aux actions (rayon choisi, boutons, contour de focus). Les couleurs de l'auvent ne portent aucun texte ; seul le carton des étiquettes en porte. Chaque texte atteint au moins un contraste de 4,5:1 avec son fond.
  - Typographie : uniquement des polices déjà présentes sur le téléphone, rien n'est téléchargé. Une police condensée grasse pour les prix et le nom « jaay », la police du système pour le texte.
  - Mouvement : l'auvent est complet dès le chargement. Au défilement, il s'avance légèrement, au rythme du doigt, et s'arrête avec lui ; aucun mouvement permanent. Le mouvement disparaît si l'utilisateur a demandé la réduction des animations, et les navigateurs qui ne savent pas lier une animation au défilement affichent l'auvent immobile.
  - Sobriété : ni illustration, ni motif décoratif, ni dégradé de couleur, ni ombre floue.
- **Validation en attente :** l'équipe, puis si possible des vendeuses et des clientes, doivent confirmer que cette direction leur parle et ne caricature pas le marché. Cette validation n'a pas encore eu lieu. Un avis défavorable donnera lieu à une nouvelle décision qui remplacera celle-ci.
- **Conséquences :**
  - Couleurs, polices et tailles sont regroupées en variables au début de `web/style.css`. Changer de direction ne touche ni la structure de la page ni le code.
  - L'auvent est un seul élément décoratif, ignoré des lecteurs d'écran, dessiné en CSS sans image ni script.
  - La hauteur de l'accueil est réduite pour que le premier prix reste visible sans défiler sur un téléphone de 360 × 740 px.

## D-06 · Palier 2 : préparation du User Data par deux scripts versionnés

- **Date :** 15 décembre 2026
- **Statut :** préparation validée par audit ; palier 2 non validé et aucune instance lancée
- **Contexte :** D-02 exige une instance lancée par script AWS CLI versionné avec des données utilisateur versionnées. À l'audit, ni le modèle User Data ni le script de préparation n'étaient dans le dépôt, et les quatre fichiers de `web/` dépassent en clair la limite EC2 de 16384 octets pour les données utilisateur.
- **Précision d'exécution de D-02 :** la préparation repose sur deux scripts versionnés. `scripts/jaay-user-data.sh` est le modèle Amazon Linux 2023 d'installation et de vérification d'httpd, avec un placeholder unique pour la charge utile. `scripts/deployer-jaay.ps1`, compatible Windows PowerShell 5.1, vérifie les empreintes SHA-256 attendues des quatre fichiers de `web/`, génère une archive tar.gz contenant exclusivement ces fichiers, l'injecte dans le modèle, refuse tout User Data de plus de 16384 octets et écrit le résultat dans `build/jaay-user-data.sh`, ignoré par Git. Il ne lance aucune instance. Le script AWS CLI de lancement reste à créer et à autoriser séparément.
- **Vérifié :** exécution du générateur sous PowerShell 5.1 ; archive relue par extraction indépendante avec contenus identiques à `web/` ; syntaxe Bash du modèle et du généré acceptée par `bash -n` ; User Data généré de 10474 octets ; audit indépendant sans anomalie bloquante, avec deux durcissements mineurs non appliqués — déclaration explicite de `DirectoryIndex` et contrôle de la racine `/`, assertion ASCII du modèle dans le générateur. Le démarrage réel sur Amazon Linux 2023 reste non vérifié.
- **Conséquences :**
  - Le fichier de `build/` est un artefact régénérable et ne fait pas partie du commit ; seuls les deux scripts et cette entrée sont versionnés pour cette micro-tâche.
  - Toute modification des fichiers de `web/` ou du modèle impose de régénérer le User Data et de revalider ses empreintes et sa taille avant tout lancement.
  - La création des scripts ne valide ni le palier 2 ni le lancement EC2, qui restent subordonnés à des autorisations distinctes.

## D-07 · Palier 1 : MFA reportée avec réserve acceptée, progression vers P2 débloquée

- **Date :** 16 décembre 2026
- **Statut :** réserve explicitement acceptée par le responsable du projet ; palier 1 débloqué pour la progression, non entièrement conforme au PDF
- **Contexte :** le contrôle du 15 décembre 2026 a établi la MFA racine activée, la MFA de `jaay-papa` activée, l'absence de clé d'accès pour `jaay-papa`, `jaay-roon` et `jaay-fatou`, et la MFA non activée pour `jaay-roon` et `jaay-fatou`. Le responsable du projet a décidé le 16 décembre 2026 de reporter l'activation de ces deux MFA à une étape ultérieure, sans bloquer la progression vers P2.
- **Décision :** la MFA de `jaay-roon` et celle de `jaay-fatou` sont reportées et ne sont pas présentées comme activées ni comme accomplies. La MFA de `jaay-papa` est active. Le palier 1 est débloqué pour la progression vers P2 avec cette réserve explicitement acceptée ; sa conformité complète au PDF reste ouverte tant que les deux MFA reportées n'auront pas été activées.
- **Conséquences :**
  - Aucune modification IAM n'est effectuée par cette décision et l'activation des MFA reportées reste à réaliser ultérieurement.
  - La préparation du lancement P2 se poursuit sans attendre ce point, sous des autorisations distinctes pour tout lancement ou changement de ressource.

## D-08 · Palier 4 : catalogue DynamoDB et dépôts présignés S3

- **Date :** 16 décembre 2026
- **Statut :** validée
- **Contexte :** le palier 3 a migré la vitrine vers S3 privé et CloudFront. Le palier 4 doit rendre le catalogue dynamique et permettre à une vendeuse de déposer une photo et un message vocal depuis son téléphone, sans qu'aucun produit soit publié automatiquement. La région unique du projet est `eu-west-2` et le budget global reste de 10 $.
- **Décision :**
  - La table DynamoDB `jaay-produits`, en facturation `PAY_PER_REQUEST`, utilise `produit_id` (String) comme clé primaire et l'index secondaire global `statut-cree_le-index`, avec partition `statut` (String), tri `cree_le` (String) et projection `ALL`.
  - La table conserve les brouillons et les produits publiés. Le catalogue public ne renvoie que les produits dont le statut vaut `publie`.
  - La fonction Lambda `jaay-catalogue`, en lecture seule DynamoDB, sert le catalogue public au format D-04.
  - La fonction Lambda `jaay-depot-presigne` génère uniquement des URL S3 présignées permettant un dépôt sous le préfixe `entrees/`.
  - Deux rôles IAM distincts et minimaux portent ces droits : lecture du catalogue pour la première fonction et écriture S3 limitée à `entrees/` pour la seconde.
  - La validation humaine reste obligatoire avant toute publication. Les objets déposés sous `entrees/` ne sont jamais publics.
  - Le point d'accès public de dépôt n'authentifie pas l'identité de la vendeuse. Les protections contre l'abus sont la validation stricte des demandes, la durée limitée des URL présignées et la concurrence réservée des fonctions Lambda exposées.
  - L'architecture prépare les paliers suivants : Rekognition exploitera la photo déposée en palier 5, Transcribe le message vocal associé en palier 6, et Bedrock ne s'appuiera en palier 7 que sur les produits publiés, après validation humaine.
- **Conséquences :**
  - Aucun secret n'est nécessaire dans le dépôt ou dans les fonctions pour ce palier.
  - La publication d'un produit reste un acte explicite distinct de son dépôt et de son traitement automatique ultérieur.

## Décisions en attente

- Validation collective et culturelle de l'identité visuelle (voir D-05).
- Ce que fait le client pour acheter : se rendre à l'étal ou contacter la vendeuse.
- Outil de déploiement à partir du palier 3 (CloudFormation proposé).
- Politiques IAM préparées palier par palier.
- Modèle Bedrock et garde-fou (palier 7).
- Budget : exclusion des crédits et alertes supplémentaires.
