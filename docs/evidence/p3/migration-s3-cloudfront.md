# P3 · Migration S3 et CloudFront — preuves

- **Date de consignation :** 16 décembre 2026
- **Périmètre :** transfert des quatre fichiers du site statique vers le bucket S3 privé du palier 3, diffusion par CloudFront via Origin Access Control et tests d'accès réalisés. Les résultats ci-dessous reprennent les éléments constatés et transmis pour cette preuve.

## 1. Stockage S3

- **Région :** `eu-west-2` (Londres)
- **Bucket :** `jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an`
- **Accès public :** bloqué
- **ACL :** désactivées, propriété du bucket imposée au propriétaire du bucket (« Bucket owner enforced »)
- **Chiffrement :** SSE-S3
- **Hébergement de site statique S3 :** non activé
- **Objets transférés :** `index.html`, `style.css`, `app.js`, `catalogue.json`
- **Taille totale transférée :** 19 952 octets

## 2. Distribution CloudFront

- **ID de distribution :** `E2ZBTNJLT11OCE`
- **ARN :** `arn:aws:cloudfront::535961305607:distribution/E2ZBTNJLT11OCE`
- **Domaine :** `d126fphxnsq0s8.cloudfront.net`
- **Vitrine Jaay :** [https://d126fphxnsq0s8.cloudfront.net/](https://d126fphxnsq0s8.cloudfront.net/) — URL publique officielle de consultation du catalogue.
- **Origin Access Control (OAC) :** `E2ZEQ4260W8XC6`
- **Origine :** bucket S3 privé, accessible uniquement par la politique limitée à cette distribution
- **Objet racine par défaut :** `index.html`
- **Protocole spectateur :** redirection HTTP vers HTTPS

## 3. Tests réellement effectués

- **État de la distribution :** `Deployed`, activée.
- **Accès HTTPS via CloudFront :** HTTP 200.
- **Accès HTTP via CloudFront :** HTTP 301 Moved Permanently, avec redirection vers HTTPS.
- **Accès direct à un objet S3 :** HTTP 403 Forbidden.
- **Accès au catalogue depuis un téléphone Android en données mobiles :** confirmé par le responsable du projet.

Aucune capture d'écran n'est jointe à la présente preuve.

## 4. Sécurité

Le bucket S3 reste privé : l'accès public y est bloqué, ses ACL sont désactivées et aucun hébergement de site statique S3 n'y est activé. Le point d'accès public du site est CloudFront, qui interroge l'origine S3 avec des requêtes signées via l'OAC. La politique du bucket limite `s3:GetObject` au service CloudFront et à l'ARN exact de la distribution `E2ZBTNJLT11OCE` : un accès direct aux objets S3 reste donc refusé, comme le confirme le test en 403 ci-dessus, tandis que les visiteurs n'accèdent au contenu qu'à travers la distribution.

## 5. État de clôture

La migration du site vers S3 et CloudFront ainsi que les tests d'accès sont validés. L'instance EC2 du palier 2 `i-09760a9d8f8ea322a` a depuis été terminée avec succès le 16 décembre 2026. L'instance de Stockholm `i-02ef29f4ecd933855` n'a pas été supprimée : elle reste arrêtée et non touchée. Aucune comparaison chiffrée des coûts mensuels entre l'architecture EC2 du palier 2 et l'architecture S3 et CloudFront du palier 3 n'est consignée ici ; elle reste à documenter si les chiffres deviennent disponibles.
