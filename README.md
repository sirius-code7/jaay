# Jaay

*Jaay* veut dire « vendre » en wolof. C'est la vitrine en ligne des vendeuses du marché Tilène, à Dakar.

Une vendeuse photographie un produit et annonce son prix à voix haute. Jaay propose le rayon, le prix et une description ; la vendeuse vérifie, corrige, puis publie. Rien n'est publié sans son accord. Les clients parcourent le catalogue sur leur téléphone et posent leurs questions à un assistant qui ne répond qu'à partir des produits publiés.

Projet réalisé par une équipe de trois personnes dans le cadre de l'activité pratique Cloud & IA (programme Data & IA, Orange Digital Center). Toutes les données sont fictives.

## État d'avancement

| Palier | Services | État |
|---|---|---|
| 1 · Les clés de la maison | IAM, AWS Budgets | En cours : comptes et budget en place, preuves à finaliser |
| 2 · Une première vitrine | EC2 | En cours : relance à Londres avec données utilisateur |
| 3 · Sans serveur allumé | S3, CloudFront | À faire |
| 4 · Catalogue vivant | Lambda, DynamoDB | À faire |
| 5 · Jaay voit | Rekognition | À faire |
| 6 · Jaay écoute | Transcribe | À faire |
| 7 · Jaay parle | Bedrock | À faire |

## Choix structurants

- Une seule région pour tout le projet : `eu-west-2` (Londres).
- Vitrine en HTML, CSS et JavaScript natifs, sans framework ni étape de construction.

Les raisons de ces choix sont consignées dans [docs/decisions.md](docs/decisions.md).

## Règles du dépôt

- Aucune clé d'accès, aucun mot de passe, aucun secret dans le dépôt.
- Données fictives uniquement : photos prises par l'équipe ou libres de droits, messages vocaux enregistrés par des volontaires consentants.
- Les scripts exécutés sous Linux (`*.sh`) gardent des fins de ligne LF (voir `.gitattributes`).

## Refaire le projet

Les instructions de déploiement, de vérification et de nettoyage seront ajoutées palier par palier.
