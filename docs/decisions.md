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

## D-09 · Palier 5 : classification Rekognition des photos déposées

- **Date :** 20 décembre 2026
- **Statut :** validée pour l'architecture ; seuils de classification expérimentaux, à mesurer avant de les présenter comme des performances
- **Contexte :** le palier 4 dépose les médias sous `entrees/<depot_id>/` sans écrire en DynamoDB (D-08). Rekognition est disponible en `eu-west-2` pour `DetectLabels` et `DetectModerationLabels` avec lecture directe depuis S3 (D-01), et doit ranger les produits dans les cinq rayons du catalogue (D-04). La classification proposée doit créer un brouillon sans jamais publier automatiquement : la validation humaine reste obligatoire (D-08).
- **Décision :**
  - **Nouvelle fonction de classification.** Une Lambda dédiée, proposée sous le nom `jaay-classification-photo`, traite les photos déposées et écrit uniquement des brouillons dans `jaay-produits`. Elle reçoit un rôle d'exécution propre et séparé (proposé sous le nom `jaay-lambda-classification-role`), limité à la lecture des photos sous `entrees/`, aux appels `rekognition:DetectLabels` et `rekognition:DetectModerationLabels`, et à `dynamodb:GetItem` / `dynamodb:UpdateItem` sur la seule table `jaay-produits`. Aucun droit `PutItem`, `DeleteItem`, `Query` ou `Scan`, et aucune écriture S3 — la fonction ne peut donc pas générer sa propre notification et relancer une boucle.
  - **Déclenchement.** La notification du bucket est bornée à `s3:ObjectCreated:Post` sur le préfixe `entrees/`, le parcours vendeuse téléversant par formulaires POST présignés. Un téléversement par copie ou mise directe ne déclenche pas la classification. La configuration existante du bucket doit être relue avant toute pose, car une pose de notification remplace la configuration complète du bucket.
  - **Filtrage strict dans le handler.** La notification ne suffit pas : le handler n'accepte que le bucket attendu, une clé décodée de la forme exacte `entrees/<uuid v4>/photo.jpg` ou `photo.png` (les deux seules extensions générées par la Lambda de dépôt), et un objet dont le type réel et la taille restent dans les limites du dépôt. Tout `vocal.*` et tout autre objet sont ignorés avec succès, sans classification ni écriture. La métadonnée `x-amz-meta-depot-id` de l'objet doit concorder avec le segment UUID de la clé ; absence ou discordance = événement ignoré avec succès.
  - **Association dépôt et brouillon.** Pour les brouillons créés à partir du palier 5, `produit_id = depot_id` (UUID en chaîne) et l'attribut `depot_id` porte la même valeur. Le brouillon se relit et se met à jour par la clé primaire, sans nouvel index et sans balayage. Les cinq produits existants conservent leurs identifiants en slug et ne sont pas migrés. Ce choix fait de l'UUID de dépôt l'identifiant du produit : si un produit ainsi créé est publié un jour tel quel, son `id` public sera cet UUID.
  - **Séparation des statuts.** `statut` reste le statut de publication (`brouillon` ou `publie`) et ne reçoit jamais de valeur de classification. L'état de reconnaissance est porté par un attribut distinct, `classification_statut`, avec les valeurs `classe`, `incertain` et `sans_produit_reconnaissable`. La modération est un signalement séparé (`moderation_signalee`), indépendant de `classification_statut`.
  - **Champs écrits par la classification.** À la création comme à la mise à jour d'un brouillon : `produit_id`, `depot_id`, `statut = brouillon`, `cree_le` et `vendeuse` seulement s'ils sont absents (`if_not_exists` ; la vendeuse vient alors du slug de métadonnée du dépôt), `modifie_le`, `photo_entree` (clé S3 sous `entrees/`), `photo_etag`, `photo_modifie_le`, `photo_event_time` quand l'événement le fournit, `classification_statut`, `rayon_propose` et `confiance_rayon` quand une proposition existe, `etiquettes` (les étiquettes mappées retenues avec leur rayon et leur confiance), `moderation_signalee` et `moderation_etiquettes`. Le champ `photo` existant n'est pas écrit par la classification : il reste réservé au chemin publié `produits/` qu'un futur parcours de publication pourra poser ; en attendant, le catalogue renvoie `null` pour ces brouillons. La classification ne touche jamais `nom`, `prix`, `unite`, `description`, `rayon` ni les futurs champs du vocal.
  - **Ordre des photos d'un même dépôt et cas limite de la même seconde.** Le dépôt peut contenir deux photos d'extensions différentes sous le même `depot_id` (reprise après échec partiel), et S3 n'expose `LastModified` qu'à la seconde : deux téléversements dans la même seconde portent donc le même `photo_modifie_le`. L'ETag est un condensat de contenu, sans rapport avec l'ordre chronologique ; il ne doit **jamais** servir à départager le temps réel, et le `sequencer` d'un événement n'est comparable qu'à l'intérieur d'une même clé, pas entre `photo.jpg` et `photo.png`. Stratégie retenue, à implémenter et tester en MT-3 : chaque version classée est associée à l'événement S3 qui l'a créée, et l'ordre comparé est le tuple `(photo_event_time, photo_modifie_le, photo_entree, photo_etag)`, où `photo_event_time` est l'horodatage de l'événement du record déclencheur (précision annoncée à la milliseconde, présence et précision à confirmer sur un événement réel en MT-7). Le handler ne classe que si l'ETag de l'objet relu correspond à l'ETag du record pour la même clé ; sinon l'événement est déjà dépassé pour cette clé et il est ignoré, l'événement de la version courante devant traiter l'objet actuel. Un événement plus ancien arrivé en retard (même à `photo_modifie_le` égal, dès que les `photo_event_time` diffèrent) ne remplace donc jamais une classification plus récente. Seuls les deux premiers éléments du tuple sont chronologiques ; les deux derniers ne servent qu'à un départage déterministe et stable en cas d'égalité parfaite, sans valeur chronologique. Si l'événement ne fournit pas d'horodatage exploitable, repli sur `photo_modifie_le` seul, avec ce même départage déterministe. Le résidu accepté est explicite : à horodatages exactement égaux sur deux extensions différentes, l'ordre réel des téléversements est indiscernable côté S3, et le gagnant du départage ne doit pas être présenté comme le dépôt le plus récent — la validation humaine tranche.
  - **Seuils initiaux expérimentaux.** Le score d'un rayon est la meilleure confiance parmi ses étiquettes mappées (les étiquettes génériques non mappées ne créent pas de rayon à elles seules). Avec un seuil d'appel initial de 50 % : meilleur score d'au moins 70 % et avance d'au moins 10 points sur le second rayon → `classification_statut = classe` ; meilleur score d'au moins 50 % sans remplir les deux conditions ci-dessus → `incertain`, proposition conservée mais signalée comme ambiguë ; aucun label mappé à 50 % ou plus → `sans_produit_reconnaissable`, aucune proposition. Ces valeurs de 70 %, 10 points et 50 % sont des hypothèses de départ à mesurer sur les photos réelles de l'équipe (MT-8), pas des performances garanties ; la confiance Rekognition n'est pas une probabilité calibrée.
  - **Modération.** `DetectModerationLabels` est appelé avec le même seuil initial de 50 %. Toute étiquette retenue positionne `moderation_signalee = true` et alimente `moderation_etiquettes`. La modération est un signalement pour un humain : elle ne publie jamais, ne supprime jamais l'objet et ne rejette jamais le dépôt.
  - **Protection absolue des produits publiés.** Un produit déjà `publie` n'est jamais classé ni modifié : le contrôle préalable le laisse de côté, et l'écriture reste conditionnelle — `UpdateItem` seulement si l'item est absent, ou si son `statut` est absent ou `brouillon` **et** le tuple de la photo candidate est strictement plus récent que celui stocké. Il n'y a pas de `PutItem` écrasant. Un doublon exact, un événement ancien ou une course perdue (`ConditionalCheckFailedException`) se terminent en succès sans nouvelle écriture ; les erreurs transitoires seules sont propagées pour réessai.
- **Conséquences :**
  - Les Lambdas catalogue et dépôt ne sont pas modifiées par les micro-tâches de code local ; le catalogue ignore les nouveaux attributs et continue de ne servir que les `publie`.
  - Le brouillon créé par la classification est volontairement incomplet pour la vente (ni nom, ni prix) : seul un parcours de validation ultérieur pourra le compléter puis décider de sa publication et de sa photo publique sous `produits/`.
  - Tout ajustement ultérieur du mapping ou des seuils après mesure se fera par une nouvelle décision citant D-09, conformément au journal des décisions.
  - Le risque résiduel de la même seconde entre deux extensions reste documenté ci-dessus et couvert uniquement par le départage déterministe et la validation humaine.

## D-10 · Palier 6 : transcription des vocaux déposés

- **Date :** 20 décembre 2026
- **Statut :** validée pour la conception locale (ML-7) ; vocabulaire réel, fonctions et mesures relèvent de ML-8, sous autorisation distincte
- **Contexte :** le palier 4 dépose les vocaux sous `entrees/<depot_id>/vocal.*` avec les métadonnées du dépôt (D-08). Transcribe est documenté en `eu-west-2` pour la transcription par lots en `fr-FR`, un vocabulaire personnalisé dans la même région et l'événement EventBridge « Transcribe Job State Change » (D-01). Le cahier des charges (p. 5) exige la transcription de chaque vocal rattachée au brouillon correspondant, un vocabulaire personnalisé des produits du marché et des quartiers de Dakar, puis l'extraction du nom, du prix et de l'unité.
- **Décision :**
  - **Deux points d'entrée, un module.** Le code local `lambda/transcription/transcription.py` expose `handler_demarrer` (déclenché par les vocaux) et `handler_termine` (déclenché par EventBridge). Au déploiement (ML-8), deux fonctions Lambda distinctes partageront ce module avec des rôles séparés et minimaux ; aucun déploiement n'est effectué par ML-7.
  - **Démarrage.** Le déclencheur visé est `s3:ObjectCreated:Post` borné au préfixe `entrees/`, avec filtrage strict dans le handler : bucket attendu, clé décodée `entrees/<uuid v4>/vocal.webm|m4a|mp3|ogg`, métadonnée `x-amz-meta-depot-id` concordante, type et taille relus sur l'objet, ETag de l'objet cohérent avec l'événement. Les photos et tout autre objet sont ignorés. Le nom du job est déterministe — `jaay-<depot_id>-<16 premiers hex du SHA-256 de l'ETag vocal>` — pour rendre un rejeu d'événement idempotent (job existant détecté, aucun second démarrage). Le job est lancé en `fr-FR` avec le format média déduit de l'extension (`m4a`→`mp4`), `VocabularyName` issu de l'environnement (défaut `jaay-vocabulaire-fr`, à créer en ML-8), sortie dans le même bucket sous `transcriptions/<depot_id>/`.
  - **Vocabulaire personnalisé.** Les termes du cahier des charges — bissap, ditakh, madd, bouye, thiouraye, thiakry — et des quartiers de Dakar (dont Tilène, Médina, Plateau, Almadies, Mermoz, Sacré-Cœur, Yoff, Grand Yoff, Pikine, Guédiawaye, Parcelles Assainies) sont préparés localement par `vocabulaire_csv()`. La création du vocabulaire réel dans AWS, son fichier texte et son coût relèvent de ML-8 ; ML-7 ne crée rien.
  - **Complétion et rattachement.** Seuls les statuts terminaux (`COMPLETED`/`FAILED`) sont traités. Le job relu par `GetTranscriptionJob` fait foi pour le dépôt : le segment UUID de `MediaFileUri` doit concorder avec celui du nom du job. Le transcript JSON est relu depuis S3 ; absent, vide ou illisible, le brouillon est marqué `transcription_statut = illisible` sans extraction. Un échec de job marque `echec` avec la raison éventuelle. Le rattachement se fait par `produit_id = depot_id` (D-09).
  - **Champs écrits.** Sur le brouillon concerné : `transcription_statut` (`terminee`/`echec`/`illisible`), `transcription_job_name`, `transcription_modifie_le`, `audio_entree`, `audio_etag`, `audio_modifie_le`, et, seulement si la transcription est exploitable, `transcription_texte`, `nom_propose`, `prix_propose`, `unite_propose`. `cree_le` et `vendeuse` ne sont posés que s'ils sont absents. Aucun champ de classification, de photo ou métier (`nom`, `prix`, `unite`, `description`, `rayon`, `photo`) n'est touché.
  - **Extraction conservative.** Le prix n'est retenu que s'il est adjacent à une devise (F, FCFA, francs) sous forme numérique groupée ou en mots français (parser local, ex. « mille cinq cents ») ; l'unité n'est retenue que si elle suit le prix et appartient au lexique connu (kilo, sachet de …, pièce, pot…) ; le nom proposé est un segment nettoyé du texte, rejeté s'il s'agit d'une demande plutôt que d'une annonce. Toute information absente reste absente : le champ correspondant est retiré, jamais inventé. Un énoncé mêlant wolof peut donc donner un nom ou une unité sans prix — limite à mesurer en ML-8.
  - **Vocal sans photo et idempotence.** Si aucun brouillon n'existe encore (vocal seul, ou complétion plus rapide que la classification), la complétion crée un brouillon minimal sans champs photo ni classification ; la classification ultérieure le complétera sans effacer la transcription. Un doublon de complétion (même job) est ignoré ; une complétion plus ancienne que le tuple audio stocké est ignorée ; l'écriture reste conditionnelle à `statut` absent ou `brouillon`, donc un produit publié n'est jamais modifié.
  - **Erreurs.** Objet ou métadonnée incohérents et événements non terminaux : ignorés avec succès. Erreurs transitoires AWS : propagées pour réessai. Aucune transcription réelle n'a été effectuée en ML-7 : tous les tests simulent Transcribe, S3 et DynamoDB.
- **Conséquences :**
  - ML-8 devra vérifier l'éligibilité et le coût de Transcribe et du vocabulaire sur le forfait actuel avant toute création, puis mesurer dix vocaux avec et sans vocabulaire et un énoncé franco-wolof, comme l'exige la preuve du palier 6.
  - Les formats `mp3`/`ogg` acceptés par le dépôt au palier 4 devront être confirmés côté Transcribe en ML-8 ; D-01 n'a vérifié que WebM, MP4 et M4A.
  - La description Bedrock (palier 7) lira `nom_propose`, `prix_propose`, `unite_propose`, `transcription_texte` et les étiquettes du palier 5, sans jamais publier avant validation humaine.

## D-11 · Palier 7 : région d'inférence Bedrock séparable, quotas eu-west-2 non provisionnés

- **Date :** 21 décembre 2026
- **Statut :** validée pour l'architecture d'invocation ; quotas à re-vérifier après réinitialisation journalière et activation console en eu-west-2
- **Contexte :** D-01 place toutes les ressources en `eu-west-2` et documentait Nova Lite disponible à Londres. Or, sur le compte `535961305607`, les trois quotas on-demand Nova Lite en `eu-west-2` (codes `L-70423BF8`, `L-45E0AD92`, `L-E386A278`) valent 0 et sont non ajustables (`Adjustable: false`, demande API refusée le 20 décembre 2026), alors que la documentation AWS indique un défaut de 4 000 000 tokens/minute en `eu-west-2` et 5 760 000 000 tokens/jour. Le profil européen `eu.amazon.nova-lite-v1:0` n'est pas proposé depuis Londres. Les appels réels du 21 décembre 2026 ont établi : `eu-west-2` local en throttling « Too many tokens per day » ; profils européens en `eu-west-1`/`eu-central-1` d'abord refusés pour « account currently being verified », puis en throttling tokens/jour après progression de la vérification ; un appel local Nova Lite en `us-east-1` réussi (16 tokens d'entrée, 15 de sortie, 31 au total, 2,82 s) avant épuisement du compteur journalier effectif du compte. Le formulaire hérité `put-use-case-for-model-access` ne concerne pas Nova et a été rejeté (`Invalid form data`).
- **Décision :**
  - La région d'inférence Bedrock est séparée de la région des ressources Jaay : le code lit `BEDROCK_REGION` (défaut : `AWS_REGION`, donc `eu-west-2`), sans changement de code pour basculer. Toutes les données Jaay (S3, DynamoDB, Lambda, Transcribe, Rekognition) restent en `eu-west-2` (D-01 inchangée pour les ressources).
  - Ordre d'inférence retenu : d'abord le profil européen `eu.amazon.nova-lite-v1:0` appelé depuis `eu-west-1` (résidence d'inférence dans l'Union européenne, quotas cross-region provisionnés : 400 000 tokens/minute) dès que le compteur journalier le permet ; à défaut, le modèle local `amazon.nova-lite-v1:0` en `us-east-1` (seul appel réel réussi à ce jour) ; retour à `eu-west-2` dès que ses quotas y sont provisionnés.
  - Les plafonds de tokens du code restent stricts (`maxTokens` 180 en description, 300 en assistant) et la consommation réelle est journalisée (`bedrock_usage`) pour le suivi de coût, l'alerte budgétaire de 10 $ restant la protection principale.
- **Conséquences :**
  - Le déploiement P7 devra créer le guardrail dans la région d'inférence effectivement retenue au moment du premier appel réel réussi, et documenter tout écart de résidence restant.
  - La provision des quotas `eu-west-2` reste à obtenir par l'activation du modèle dans la console AWS Bedrock (région Londres) par le responsable du compte ; tant qu'elle n'est pas relue (> 0 via Service Quotas), aucun appel `eu-west-2` ne doit être présenté comme fonctionnel.
  - Si le throttling persiste après réinitialisation journalière (00:00 UTC), l'escalade propre est l'adresse `aws-verification@amazon.com` indiquée par le service, avec l'identifiant du compte — pas de contournement par un autre service d'IA.

## D-12 · Chantier produit UX/UI : l'auvent et l'étiquette productisés, contrats préservés

- **Date :** 21 décembre 2026
- **Statut :** validée pour l'exécution locale et la prévisualisation ; déploiement en production soumis à autorisation distincte
- **Contexte :** la vitrine issue de D-03/D-04/D-05 ne montrait que le catalogue (recherche, rayons, fiches sommaires sans photo ni détail), sans espace vendeuse ni assistant, alors que les contrats existent déjà côté backend : catalogue publié (P4), dépôt photo/vocal présigné (P4), classification (P5), transcription (P6). Le palier 7 reste bloqué sur le provisionnement des quotas Bedrock européens (D-11) ; le chantier UX/UI ne doit ni appeler Bedrock, ni modifier les ressources AWS, ni prétendre qu'un backend absent fonctionne.
- **Décision :**
  - **Identité :** prolonger D-05 (« l'auvent et l'étiquette ») sans la remplacer — mêmes couleurs validées, même typographie système condensée pour la marque et les prix, étiquette carton inclinée comme signature. L'audit collectif de D-05 reste ouvert ; D-12 ne fige pas la direction, il la produitise.
  - **Structure produit mono-page :** barre d'application fixe (marque, navigation Catalogue / Espace vendeuses / Assistant, mention de démonstration conservée), accueil avec proposition de valeur et parcours en trois temps, catalogue, espace vendeuses, assistant, pied de page. Les identifiants et le format consommés par le code existant (D-04, recherche, rayons, états) sont préservés.
  - **Catalogue :** recherche et filtres par rayon inchangés dans leur logique ; fiches devenues des boutons ouvrant un dialogue de détail natif (`<dialog>`) avec prix en étiquette, unité, description et vendeuse ; la photo ne s'affiche que pour un chemin relatif `produits/` du même origine (repli sur l'initiale sinon) — l'affichage des photos CloudFront absolues attendra une CSP décidée au déploiement.
  - **Espace vendeuses :** pipeline honnête en quatre étapes (dépôt et lecture automatique actifs côté backend ; relecture et publication en préparation, rien n'est publié sans accord). Le formulaire de dépôt valide localement les contrats P4 réels (JPEG/PNG ≤ 15 Mo, vocal WebM/M4A/MP3/OGG ≤ 10 Mo, prénom requis) mais **n'envoie aucun fichier dans l'aperçu** : l'URL du dépôt présigné n'existe pas dans le frontend versionné et la CSP actuelle l'exclut ; le branchement est un micro-task de déploiement distinct.
  - **Assistant d'aperçu :** recherche déterministe dans les seuls produits publiés déjà chargés, étiquetée comme aperçu local dans l'interface ; budget (« moins de X F ») respecté, injection refusée sans effet sur les prix, aucune promesse de livraison ou de remise, aucun produit/prix inventé. L'assistant rédactionnel Bedrock prendra sa place au déploiement P7, sans changer le contrat d'interface.
  - **Prévisualisation :** serveur statique local sur la machine du responsable ; repli vers `catalogue.json` limité aux hôtes d'aperçu (`localhost`, `127.0.0.1`, fichier) parce que l'URL Lambda du catalogue n'autorise que l'origine de production — en production, aucun repli. Aucun déploiement CloudFront dans ce chantier.
- **Conséquences :**
  - Le déploiement production de cette version exigera une autorisation distincte, le renouvellement de la session AWS CLI et la relecture de la CSP (photos CloudFront, dépôt) au moment du branchement.
  - La page de relecture/publication (critère 2 de clôture P7) reste à construire ; son identité vendeuse reste la décision ouverte consignée en clôture P7.

## D-13 · Refonte produit : rupture avec la vitrine, marketplace photo-first sombre

- **Date :** 22 décembre 2026
- **Statut :** validée par le responsable (retour du 21 décembre 2026 sur la passe D-12, jugée trop proche de l'ancienne vitrine et sans photos) ; déploiement production soumis à autorisation distincte
- **Contexte :** la passe D-12 avait conservé le langage de l'ancienne vitrine (liste claire, initiale en guise de visuel, étiquette carton) en y ajoutant des sections. Le responsable a exigé un vrai produit inspiré des marketplaces actuelles (ses références : marketplace photo-first type Ovemnic, hero sombre typographique type Beam, dashboards vendeurs type Tanium/Shoplytic) et des photos réelles.
- **Décision :**
  - **Nouveau langage :** nuit verte profonde (`#0d2b23`), doré signature (`#e9a13b`), crème chaud, accent hibiscus ; typographie système extra-grasse à chasse resserrée pour les titres ; fini l'auvent et la liste claire de l'ancienne vitrine (D-05/D-12 remplacées sur le design, leurs contrats fonctionnels — catalogue D-04, recherche, états — sont préservés).
  - **Photo d'abord :** hero sombre avec collage (grande photo de marché + cartes produit flottantes prix), grille de cartes photo 4:3 avec badge rayon et pastille prix, dialogue produit en pleine photo, vignettes photo dans les réponses de l'assistant. Les photos de démonstration sont des images libres locales (`web/photos/`, crédits et licences dans `web/photos/CREDITS.txt`) ; la génération d'images via le modèle par défaut étant impossible sans solde, aucune dépense n'a été engagée.
  - **Dashboard vendeuse :** panneau d'étapes sombre en colonne, formulaire clair avec zones de dépôt visuelles, aperçu en temps réel de la future fiche (photo choisie affichée localement, prénom reporté) façon « create product » des références ; l'honnêteté D-12 est inchangée (aucun envoi dans l'aperçu, relecture/publication en préparation).
  - **Contrats inchangés :** mêmes identifiants DOM pour le catalogue, même CSP, même repli d'aperçu local limité ; seules les classes et la composition changent.
- **Conséquences :** la validation collective de D-05 devient sans objet sur le design (l'identité est désormais celle de D-13) ; le déploiement production suivra la même procédure différée qu'en D-12 (autorisation, session AWS renouvelée, CSP photos/dépôt relue).

## Décisions en attente

- Validation collective et culturelle de l'identité visuelle (voir D-05).
- Ce que fait le client pour acheter : se rendre à l'étal ou contacter la vendeuse.
- Outil de déploiement à partir du palier 3 (CloudFormation proposé).
- Politiques IAM préparées palier par palier.
- Modèle Bedrock et garde-fou (palier 7).
- Budget : exclusion des crédits et alertes supplémentaires.
