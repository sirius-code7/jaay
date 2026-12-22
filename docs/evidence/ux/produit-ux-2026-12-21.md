# UX/UI · Jaay produit — audit, transformation et preuve de prévisualisation (21 décembre 2026)

## Audit de départ (fichiers réels)

- `web/index.html` : page unique — en-tête avec auvent CSS (D-05), recherche, rayons radio, état, liste de fiches sommaires ; aucun détail produit, aucun espace vendeuse, aucun assistant.
- `web/app.js` : lit uniquement la Lambda catalogue (format D-04 validé strictement), recherche sans accents, rayons construits depuis les données ; le champ `photo` du catalogue n'était jamais rendu ; CSP stricte (`connect-src` limité à la Lambda catalogue, `form-action 'none'`, `img-src 'self'`).
- `web/style.css` : direction D-05 aboutie (palette carton/tuile, étiquette inclinée, contraste soigné, `prefers-reduced-motion`, contrastes forcés) mais limitée à la liste catalogue.
- Backends existants non câblés côté vitrine : dépôt présigné photo/vocal (P4, limites réelles : JPEG/PNG ≤ 15 Mo, WebM/M4A/MP3/OGG ≤ 10 Mo), brouillons P5/P6 invisibles du public, Bedrock P7 en attente de quotas.
- Défauts relevés : fiches non cliquables et sans détail ; photo absente même quand le contrat la prévoit ; aucun parcours vendeuse ni client au-delà de la liste ; navigation absente ; publication/validation non représentées.

## Direction retenue (D-12)

Prolonger D-05 plutôt que la remplacer : même palette validée et typographie système, auvent et étiquette comme signatures, hiérarchie produit complète (barre fixe, accueil avec proposition de valeur et parcours en 3 temps, catalogue, espace vendeuses, assistant, pied). Mobile d'abord, états explicites partout, aucun bouton décoratif, aucune simulation présentée comme connectée.

## Réalisé dans `web/` (aucun backend, aucune ressource AWS touchée)

- **Catalogue** : recherche et rayons préservés ; fiches cliquables ouvrant un `<dialog>` natif (photo relative `produits/` ou initiale, prix en étiquette, unité, description, vendeuse, focus et Échap gérés) ; compte de résultats en `role=status`, lien d'évitement, navigation au clavier conservée.
- **Espace vendeuses** : pipeline honnête (dépôt et lecture automatique actifs ; relecture/publication « En préparation »), formulaire de dépôt validant les contrats P4 réels sans envoyer de fichier dans l'aperçu (message explicite), encadré « Relire avant de publier ».
- **Assistant d'aperçu** : conversation locale sur les seuls produits publiés chargés — budget respecté, injection refusée sans effet, aucune promesse de livraison/remise, aucun inventaire inventé ; étiqueté « Aperçu » dans l'interface, prêt à être remplacé par Bedrock au déploiement P7.
- **Accessibilité/états** : landmarks et libellés, `aria-live` sur la conversation, états chargement/erreur/vide/confirmations de formulaire, focus visibles, animations réduites respectées, contrastes D-05 inchangés.

## Vérifications réellement exécutées

- Serveur statique local (`web/` sur `127.0.0.1:8765`) : `index.html`, `style.css`, `app.js`, `catalogue.json` tous en HTTP 200.
- Navigateur intégré, parcours joués : catalogue chargé (recherche + 5 rayons + 5 fiches) ; recherche « bissap » → 1 produit puis retour à 5 ; clic fiche Bissap → dialogue (1 250 FCFA, sachet de 250 g, vendeuse Fatou), Échap → fermeture avec retour du focus ; puce budget assistant → réponse avec le prix catalogue exact ; puce injection → refus sans baisse de prix ni produit inventé ; dépôt sans fichier → erreur de validation explicite. Un bug réel a été trouvé et corrigé par ce passage (variable `paragraph`/`paragraphe` dans l'assistant).
- `node --check web/app.js` : exit 0. Le catalogue Lambda de production répond HTTP 200 avec les 5 produits de démonstration (lecture seule) ; depuis l'origine locale, son CORS de production refuse l'aperçu — d'où le repli limité aux hôtes d'aperçu vers `catalogue.json` (mention de démonstration conservée, aucun repli en production).
- Suites Python inchangées (aucun backend modifié) : relancées avant les commits.

## Prévisualisation

Lien vérifié le 21 décembre 2026 sur cette machine : `http://127.0.0.1:8765/index.html` (serveur statique du dossier `web/`, session locale ouverte sur la page). La session CLI AWS étant expirée et aucun déploiement de production n'étant autorisé dans ce chantier, la version CloudFront publiée reste l'ancienne vitrine ; le déploiement de cette version suivra une autorisation distincte (renouvellement `aws login`, relecture CSP photos/dépôt, téléversement des seuls fichiers `web/`).

## Limites restantes

- Dépôt vendeuse non branché (validation locale seule, envoi désactivé et dit).
- Assistant = recherche locale dans le catalogue publié, pas Bedrock (bloqué quotas, dossier `CASE_OPENED`).
- Photos produit : seules les URLs relatives `produits/` du même origine s'affichent ; les photos CloudFront absolues attendent la CSP de déploiement.
- Page de relecture/publication non construite (décision identité vendeuse ouverte, cf. clôture P7).
- Validation collective et culturelle de l'identité (D-05) toujours en attente auprès des vendeuses.

## Refonte du 22 décembre 2026 (D-13) — rupture avec la vitrine

À la demande expresse du responsable (passe précédente jugée sans créativité, sans photos, trop proche de l'ancienne vitrine), le design a été entièrement repris à partir de ses références : marketplace photo-first (grille de cartes photographiques, prix en pastille), hero sombre à typographie géante avec collage photo (type Beam), dashboard vendeuse à panneau sombre et aperçu en direct (type Tanium/Shoplytic).

- **Photos réelles locales** : six images libres téléchargées dans `web/photos/` (Wikimedia Commons et Openverse ; crédits, auteurs et licences dans `web/photos/CREDITS.txt` — attention : la photo panier doit son crédit de métadonnées à compléter avant tout usage commercial, la photo mangues est CC BY-ND, la photo héros CC BY-NC-SA). La génération d'images par le modèle par défaut a échoué faute de solde (deux modèles testés, aucun débit) : aucune dépense engagée.
- **Vérifié au navigateur le 22 décembre 2026** : hero sombre avec vraie photo de marché et cartes prix flottantes ; grille catalogue photo-first (badges rayons, 5 produits) ; dialogue Bissap avec photo chargée ; assistant avec vignette photo et prix catalogue exact ; aperçu vendeuse temps réel (photo choisie affichée en vignette et dans la carte d'aperçu, prénom reporté, aucun envoi).
- **Commits de la refonte** : `5817437` (design + photos), `e193905` (interactions photos/aperçu) ; le présent addendum et D-13 suivent dans le commit docs.
- Le lien de prévisualisation reste `http://127.0.0.1:8765/index.html` sur cette machine (serveur statique relancé, inchangé) ; la production CloudFront n'a toujours pas été déployée.

## Déploiement production du 22 décembre 2026

- **Autorisation :** le responsable a demandé le remplacement de la version CloudFront par la nouvelle version (session AWS CLI renouvelée par `aws login` le 22 décembre 2026).
- **Distribution :** `E2ZBTNJLT11OCE` — `https://d126fphxnsq0s8.cloudfront.net/index.html` (origine S3 `jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an`, inchangée).
- **Téléversement :** `aws s3 sync web/` sans suppression — 11 objets déposés (`index.html`, `style.css`, `app.js`, `catalogue.json`, 6 photos, `photos/CREDITS.txt`) ; aucune autre ressource modifiée.
- **Invalidation :** `I6TMLDJRQPJB7IP0KVMXM2D1QB` créée sur `/*`, statut `Completed` relu par API.
- **Vérification publique :** page, styles, script et photos en HTTP 200 ; marqueurs du nouveau design présents dans les fichiers servis ; navigateur sur l'origine CloudFront : titre « Jaay — Le marché Tilène en images », catalogue réel chargé (« 5 produits »), hero photographié chargé. L'ancien serveur local de prévisualisation avait été arrêté à la demande du responsable avant ce déploiement.
- **Palier bloqué P7 (inchangé par ce déploiement)** : dossier quotas `CASE_OPENED` (CaseId `179781908300954`) et quotas Nova Lite toujours à 0 relus le 22 décembre 2026 à 10:51 UTC en `eu-west-1` comme `eu-west-2` ; aucun appel Bedrock effectué.

## Commits du chantier

- `fb4db4b` — structure produit et design system (`web/index.html`, `web/style.css`).
- `51ae9f6` — interactions : fiche dialogue, dépôt vendeuse, assistant catalogue local (`web/app.js`).
- Présent document et décision D-12 : commit docs associé.
