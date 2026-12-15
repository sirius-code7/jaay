# P2 · Préparation du User Data — preuves locales

- **Date de vérification :** 15 décembre 2026
- **Périmètre :** création des scripts de préparation du palier 2, génération locale du User Data et audit en lecture seule. Aucune commande AWS n'a été exécutée et aucune instance EC2 n'a été lancée dans cette micro-tâche.
- **Artefact généré :** `build/jaay-user-data.sh`, ignoré par Git et exclu du commit. Il se régénère avec `scripts/deployer-jaay.ps1`.

## Environnement des tests

| Outil | Version constatée | Usage |
|---|---|---|
| Windows PowerShell | 5.1.26100.9818 | Exécution complète de `scripts/deployer-jaay.ps1` |
| GNU bash | 5.2.21(1)-release, x86_64-pc-msys | Validation syntaxique `bash -n` du modèle et du fichier généré |
| Python (`tarfile`, `gzip`) | bibliothèque standard | Extraction et relecture indépendantes de l'archive |
| `tar.exe` système (libarchive) | outil système Windows | Lecture croisée de l'archive tar |

Le déployeur a été relancé le 15 décembre 2026 à 20:14:14 UTC. Sa sortie a été intégralement réussie.

## Scripts versionnés

| Fichier | Octets | SHA-256 |
|---|---:|---|
| `scripts/jaay-user-data.sh` | 972 | `9a5aac62576856d36e1eddcffc6a5a2f72e309da276cc83fa0c4f36a0fc6a49b` |
| `scripts/deployer-jaay.ps1` | 7116 | `cca7d2843bd706c8fe3b5aed9f8d9be8cae5656c84431d74ae2174dbacda420f` |

## Fichiers sources vérifiés

Le déployeur refuse de continuer si l'un des quatre fichiers de `web/` est absent ou si son empreinte diffère de celle attendue. Résultats constatés :

| Fichier | Octets | SHA-256 |
|---|---:|---|
| `web/index.html` | 2348 | `d27ac82f1b1849b8688e2c00e7e10a22ba8ac6bc0007ef23d454978111e47e14` |
| `web/style.css` | 9101 | `18362af519e1e81ecece955fe24de59820a0c0d759f8571eb76e389a73b5a099` |
| `web/app.js` | 6717 | `269fd10602a15b3c038c8e1212c9d80abce41f129786c25c09bd620cb5ec0c29` |
| `web/catalogue.json` | 1786 | `35613d8c77a18065ded3850a8ac20b98d0a60e0d14d530f44ab9796bdb3aad83` |

## Génération de l'archive

Sortie constatée du déployeur :

```text
ARCHIVE files=4 tarBytes=24064 gzipBytes=7145 base64Bytes=9528
```

Vérification indépendante du contenu, par extraction en mémoire :

- membres, dans l'ordre : `index.html`, `style.css`, `app.js`, `catalogue.json` ;
- noms relatifs sûrs, sans composant `..` ;
- mode `0644`, uid/gid `0`, uname/gname `root`, mtime `0` pour chaque membre ;
- contenu de chaque membre strictement identique au fichier correspondant de `web/`, empreintes comprises ;
- en-tête gzip `1f8b0800000000000400`, champ MTIME à 0 ;
- lecture réussie par `tar.exe` (libarchive) avec le même contenu.

## User Data généré

| Élément | Valeur constatée |
|---|---|
| Chemin | `build/jaay-user-data.sh` |
| Taille | 10474 octets |
| SHA-256 | `dd9a06916edf97be9087ce738e26d53c19a0cfd8bf5607704429f8fe4201f0ae` |
| Limite EC2 | 16384 octets |
| Marge restante | 5910 octets |
| Première ligne | `#!/bin/bash` |
| Placeholder du modèle | absent du fichier généré |
| Fins de ligne | LF uniquement, aucun CR |
| Encodage | ASCII uniquement, aucun octet supérieur à 127 |

Le fichier généré, hors sa charge utile, est strictement identique au modèle `scripts/jaay-user-data.sh` : comparaison des lignes effectuée pendant l'audit, résultat vrai.

## Validation syntaxique

- `bash -n scripts/jaay-user-data.sh` : code retour 0.
- `bash -n build/jaay-user-data.sh` : code retour 0.
- Analyse syntaxique de `scripts/deployer-jaay.ps1` par l'hôte PowerShell 5.1 : 0 erreur d'analyse.
- Le script User Data applique `set -euo pipefail`, journalise dans `/var/log/jaay-userdata.log`, teste chaque fichier déployé, exécute `httpd -t` avant l'activation du service, puis contrôle le service actif et le catalogue servi en local. Un échec avant la fin interrompt le script au lieu de présenter le déploiement comme réussi.

## Résultats de l'audit indépendant

Audit réalisé en lecture seule sur les deux scripts et le fichier généré :

1. **PowerShell 5.1 : conforme.** Aucune syntaxe réservée à PowerShell 7 ; exécution complète réussie sous 5.1.26100.9818.
2. **Archive : conforme sur le format et le contenu.** Extraction relue par deux lecteurs indépendants ; extraction réelle sur Amazon Linux 2023 non vérifiée.
3. **Gestion d'erreurs Bash : conforme.** Échecs d'installation, d'extraction, de test de configuration ou de contrôle final non présentés comme des succès.
4. **Apache : non vérifié sur Amazon Linux réel.** Configuration ajoutée simple et testée par `httpd -t` dans le script ; démarrage réel non observé.
5. **Site, chemins relatifs et CSP : conforme statiquement.** Références locales uniquement, catalogue JSON parsé et conforme au schéma attendu ; aucun affichage navigateur réel n'a été exécuté.
6. **Secrets et commandes de lancement : conformes.** Aucun motif de secret, de clé ou de commande AWS de lancement détecté dans les deux scripts ni dans le fichier généré, charge utile comprise.
7. **Provenance du fichier généré : conforme.** Identique au modèle hors charge utile, contenus identiques à `web/`, taille et empreinte inchangées entre la génération, l'audit et la vérification du 15 décembre 2026.
8. **Permissions et chemins : conformes en conception.** Répertoire `0755`, fichiers `0644`, DocumentRoot par défaut `/var/www/html` d'Amazon Linux 2023 ; démarrage réel non vérifié.

Réserves mineures relevées par l'audit, non appliquées dans cette micro-tâche : déclaration explicite de `DirectoryIndex index.html` et contrôle de la racine `/` dans le User Data ; assertion d'ASCII du modèle dans le générateur, sans effet sur les fichiers actuels, tous confirmés ASCII. Les horodatages à l'époque 0 des fichiers déployés sont une conséquence du mtime fixe de l'archive, sans effet fonctionnel démontré ici.

## Limites restantes

- Le démarrage réel sur Amazon Linux 2023, l'installation réelle d'httpd, l'extraction par GNU tar sur la cible et l'affichage dans un navigateur n'ont pas été vérifiés : aucun lancement EC2 n'a été autorisé ni effectué.
- La présence de la commande `curl` dans l'image Amazon Linux 2023 retenue pour le lancement n'a pas été vérifiée pendant cette préparation.
- Le script AWS CLI de lancement EC2 n'existe pas encore dans le dépôt ; il fera l'objet d'une micro-tâche distincte.
- L'application de la politique IAM v4.1 avait été refusée par un `AccessDenied` sur `iam:PutGroupPolicy` pour l'utilisateur `jaay-papa` lors d'une micro-tâche antérieure. Le lancement à Londres reste subordonné à son application par un principal disposant de ce droit.
- Le contenu du rôle `JaayEC2SSMRole` — trust policy EC2 et attachement de `AmazonSSMManagedInstanceCore` — reste à confirmer par un administrateur disposant des droits de lecture IAM des rôles.
