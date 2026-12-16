# P4 · Catalogue dynamique DynamoDB et Lambda — preuves

- **Date de consignation :** 16 décembre 2026
- **Périmètre :** table DynamoDB du catalogue, fonction Lambda `jaay-catalogue` déployée, Function URL publique de lecture et raccordement de la vitrine. La fonction de dépôt vendeur n'est pas encore créée et aucun dépôt sous `entrees/` n'a été testé à ce stade.

## 1. DynamoDB

- **Région :** `eu-west-2`
- **Table :** `jaay-produits`
- **Facturation :** `PAY_PER_REQUEST`
- **Clé primaire :** `produit_id` (String)
- **Index secondaire global :** `statut-cree_le-index`
  - clé de partition : `statut` (String)
  - clé de tri : `cree_le` (String)
  - projection : `ALL`
- **État lors des vérifications :** table et index `ACTIVE`
- **Données de démonstration :** cinq produits fictifs importés et vérifiés dans DynamoDB, tous avec `statut=publie`

## 2. Lambda `jaay-catalogue`

- **Runtime :** Python 3.12
- **Handler :** `catalogue.handler`
- **Rôle d'exécution :** `jaay-lambda-catalogue-role`
- **Mémoire :** 128 Mo
- **Timeout :** 10 secondes
- **Code déployé :** 2185 octets
- **SHA-256 du ZIP de déploiement :** `29ADBE7F0F30BF28FB976CB36005B89F5EC3F59E75DF3D5195147812048C8901`
- **Function URL :** `https://og6rcpdgjg3oebynxxvwjxbpdu0dmncd.lambda-url.eu-west-2.on.aws/`
- **Accès :** Function URL publique en lecture seule, `AuthType NONE`. Cette URL n'est pas un mécanisme d'authentification.
- **CORS de la Function URL :** origine `https://d126fphxnsq0s8.cloudfront.net`, méthode `GET`, en-tête `content-type`
- **Contenu servi :** les cinq rayons et les produits publiés uniquement, au format D-04. La fonction n'a aucun droit d'écriture DynamoDB.

## 3. Frontend et tests

- `web/app.js` est relié à la Function URL de la Lambda catalogue et conserve un délai maximal de 10 secondes avec `AbortController`.
- La CSP de `web/index.html` a été adaptée à l'origine exacte de cette Function URL.
- **Tests locaux :** 7 tests réussis.
- **Validation publique :** HTTP 200, CORS exact avec une seule occurrence de `Access-Control-Allow-Origin`, cinq rayons et cinq produits retournés.
- **Affichage réel :** confirmé dans un navigateur.
L'invalidation CloudFront enregistrée est `I37W10CG6TK79YBT01C2D1NI9X`, avec l'état `Completed`, pour les chemins `/index.html` et `/app.js`.

## 4. Empreintes du code

- **ZIP déployé de la Lambda :** SHA-256 `29ADBE7F0F30BF28FB976CB36005B89F5EC3F59E75DF3D5195147812048C8901`.
- **Code local actuel `lambda/catalogue/catalogue.py` :** SHA-256 `AC7A96EC83419C7754454AFA351677FBD108E17CA326B02D6FE0B2D21914958A`.

Ces deux empreintes ne sont pas interchangeables : seule l'empreinte du ZIP déployé est établie pour le code exécuté par AWS. La présente preuve n'affirme pas que l'empreinte du code local est celle du code déployé.

## 5. Limites restantes

- La fonction `jaay-depot-presigne` n'est pas encore créée.
- Aucun dépôt vendeur n'est encore opérationnel et aucun dépôt sous `entrees/` n'a été testé.
- Aucune publication automatique n'est mise en place : la Lambda catalogue est en lecture seule et ne retourne que les produits déjà publiés.
- Le dernier contrôle IAM local de `lambda:GetFunctionConfiguration` a échoué par `AccessDenied` pour `jaay-papa` : le détail de configuration AWS de la fonction n'a donc pas pu être relu avec ce profil lors de ce contrôle.
