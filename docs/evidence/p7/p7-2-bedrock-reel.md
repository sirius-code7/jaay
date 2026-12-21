# P7.2 · Premier test réel Bedrock — résultats et déblocage

- **Date :** 21 décembre 2026
- **Compte :** `535961305607` · **Modèle visé :** `amazon.nova-lite-v1:0` · **API :** Bedrock Runtime Converse
- **Objet :** expliquer proprement le `ThrottlingException: Too many tokens per day, please wait before trying again` de Nova Lite et définir le chemin fonctionnel pour terminer P7, sans campagne massive ni ressource créée.

## Faits établis par appels réels bornés (maxTokens 30 à 180)

| Route testée | Résultat |
|---|---|
| `eu-west-2` / `amazon.nova-lite-v1:0` | `ThrottlingException` (tokens/jour) — quotas compte à 0 |
| `eu-west-2` / `eu.amazon.nova-lite-v1:0` | `ValidationException` — profil européen non proposé depuis Londres |
| `eu-west-2` / `global.amazon.nova-2-lite-v1:0` | `ThrottlingException` (tokens/jour) |
| `eu-west-1` / `eu.amazon.nova-lite-v1:0` | d'abord `AccessDeniedException: Your account is currently being verified`, puis `ThrottlingException` (tokens/jour) — vérification en progression pendant la session |
| `eu-central-1` / `eu.amazon.nova-lite-v1:0` | `AccessDeniedException` (vérification de compte) |
| `us-east-1` / `amazon.nova-lite-v1:0` | **succès unique** : réponse réelle en 2,82 s, 16 tokens d'entrée + 15 de sortie = 31 tokens, texte « Bonjour, comment puis-je vous aider aujourd'hui ? » |
| `us-east-1` / réplique exacte de l'appel réussi, prompt complet du handler, `amazon.nova-micro-v1:0` | `ThrottlingException` (tokens/jour) — compteur journalier effectif du compte épuisé après le premier appel |

## Quotas lus (Service Quotas, lecture seule)

- `eu-west-2`, Nova Lite : tokens/minute `0` (`L-70423BF8`), tokens/jour `0` (`L-45E0AD92`), requêtes/minute `0` (`L-E386A278`), tous `Adjustable: false`. La documentation AWS donne pourtant un défaut de 4 000 000 tokens/minute en `eu-west-2` et 5 760 000 000 tokens/jour : les quotas londoniens du compte ne sont pas provisionnés.
- `eu-west-1` et `eu-central-1`, profil cross-region Nova Lite : 400 requêtes/minute, 400 000 tokens/minute, 5 760 000 000 tokens/jour provisionnés.
- `us-east-1`, Nova Lite local : 4 000 000 tokens/minute et 5 760 000 000 tokens/jour affichés, mais le compteur journalier effectif a refusé dès le deuxième appel — cohérent avec une vérification de compte en cours limitant l'usage réel.
- Demande d'augmentation API sur `L-45E0AD92` (20 décembre 2026) : refusée, quota non ajustable. Formulaire hérité `put-use-case-for-model-access` : rejeté (`Invalid form data`), sans rapport avec Nova. Aucune demande pour Nova Pro, Micro ou 2 Lite au-delà d'un appel de test refusé.

## Coût du seul appel réussi

- Consommation réelle : 16 tokens d'entrée, 15 tokens de sortie.
- Prix public Nova Lite on-demand retenu pour l'estimation : 0,00006 $ / 1 000 tokens d'entrée et 0,00024 $ / 1 000 tokens de sortie, soit **0,0000046 $** environ (0,00046 centime USD).
- En francs CFA, à un taux **indicatif** de 600 FCFA pour 1 $ : environ **0,0027 FCFA**. Aucun relevé Cost Explorer n'a été lu ; ces montants sont des estimations d'ordre de grandeur, pas des factures.
- Tous les autres appels de cette campagne ont été rejetés avant génération : aucun token consommé, aucun coût.

## Solution propre retenue (décision D-11)

1. **Région d'inférence séparable** : le code Bedrock lit `BEDROCK_REGION` (défaut `AWS_REGION`) ; les ressources Jaay restent en `eu-west-2`. Le basculement ne demande aucun changement de code.
2. **Ordre d'inférence** : profil européen `eu.amazon.nova-lite-v1:0` depuis `eu-west-1` dès que le compteur journalier le permet (résidence européenne, quotas provisionnés) ; sinon modèle local en `us-east-1` (seule route déjà prouvée) ; retour à `eu-west-2` quand la console y aura provisionné les quotas.
3. **Après réinitialisation journalière (00:00 UTC)** : rejouer un seul appel minimal, vérifier réponse + tokens + coût, puis l'appel de génération du handler (mêmes prompts que le code, `maxTokens` 180). Si le throttling persiste, écrire à `aws-verification@amazon.com` (adresse indiquée par le service) avec l'identifiant du compte, sans multiplier les tentatives ni changer de fournisseur.
4. **Activation Londres** : visiter la page d'accès aux modèles Bedrock en `eu-west-2` dans la console AWS et activer Nova Lite, puis relire les trois quotas avant tout appel présenté comme fonctionnel.

## Ce qui n'a pas été fait

Aucune Lambda, API Gateway, endpoint public, guardrail ou autre ressource n'a été créé pour ce diagnostic. Les handlers P7.1 restent testés en simulation (91 tests, puis 92 avec la région d'inférence configurable) ; l'intégration réelle du handler de description reprendra sur la première route d'inférence qui répondra au prompt complet, avec vérification qu'elle n'écrit que `description_proposee` et ne publie jamais.

## Suite du 21 décembre 2026 — demande ciblée eu-west-1 et préparation de validation

- **Relecture autoritative des quotas `eu-west-1`** (`get-service-quota` unitaire) : cross-region tokens/minute `0` (`L-7C42E72A`, ajustable), requêtes/minute `0` (`L-89F8391A`), tokens/jour `0` (`L-45E0AD92`). Ces valeurs **remplacent** les chiffres cross-region provisionnés indiqués plus haut (lecture antérieure de la même journée : 400 000 TPM / 400 RPM), qui ne doivent plus être utilisés.
- **Appel unique sans retry** sur le profil européen (21 décembre 2026, 02:05:21 GMT, `eu-west-1` / `eu.amazon.nova-lite-v1:0`, client `max_attempts=1`) : `ThrottlingException` HTTP 429, RequestId `210686db-a70b-4017-89e3-e5fefabcb72d`, rejet en 1,85 s, **0 token consommé**. Le profil existe et est `ACTIVE` (`SYSTEM_DEFINED`, route `eu-west-3`/`eu-west-1`/`eu-central-1`/`eu-north-1`) ; le blocage est le plafond à 0, pas l'identifiant ni la vérification (l'erreur de vérification `AccessDenied` n'apparaît plus sur cette route).
- **Demande d'augmentation soumise** (autorisation du responsable, 21 décembre 2026) : quota `L-7C42E72A`, région `eu-west-1`, valeur souhaitée **400 001**. Valeur modeste initialement visée : 5 000 TPM — refusée par le service (« greater than the default quota value of 400000.0 ») : l'API n'accepte que des valeurs supérieures au défaut ; 400 001 est le minimum imposé, pas un volume d'usage. La consommation réelle reste bornée par les `maxTokens` du code (180 description / 300 assistant), l'absence d'endpoint public et l'alerte budgétaire de 10 $.
  - **Numéro de demande : `cbf4a67db74f414397ad60f899c3e9b0F8f3k7Ep`**, créée le 2026-12-21T02:08:21Z, statut relu **`PENDING`** (historique Service Quotas). Les quotas journalier et RPM, non ajustables par API, sont associés à cette demande selon la procédure AWS documentée pour Bedrock (l'équipe support propose l'ensemble) ; aucun appel d'inférence n'a été multiplié pendant l'attente.
- **Activation console `eu-west-1`** : `get-use-case-for-model-access` répond toujours « You have not filled out the request form » ; le formulaire hérité soumis par API (`put-use-case-for-model-access`, envois CLI et boto3) est rejeté (`Invalid form data`) et les programmes Trusted Access listés ne concernent que des modèles tiers (Anthropic/OpenAI). L'activation Nova Lite en `eu-west-1` passe donc par la console AWS Bedrock (région Irlande, accès aux modèles / formulaire de cas d'usage), action du titulaire du compte racine — texte de cas d'usage prêt à coller : « Jaay est une vitrine de marketplace pour vendeuses de marche a Dakar (Senegal). J utilise Amazon Bedrock, modele Amazon Nova Lite via le profil europeen eu.amazon.nova-lite-v1:0, pour generer des descriptions commerciales de produits a partir des donnees saisies par les vendeuses (etiquettes photo et transcription vocale), sans publication automatique, et pour repondre aux questions des clients uniquement a partir des produits publies du catalogue. Aucune donnee sensible, volumes faibles de demonstration. »
- **Préparation de validation immédiate** : harnais hors dépôt `%TEMP%\jaay-p7-validation-eu.py` (syntaxe Python 3.12 vérifiée). Mode contrôle seul exécuté le 21 décembre 2026 : quotas relus à 0, sortie `BLOCKED_QUOTAS` avant toute inférence (exit 3, **aucun appel effectué**). Dès que les trois quotas seront > 0, la séquence prête est : (1) contrôle quotas, (2) **un** appel Converse minimal sans retry sur `eu.amazon.nova-lite-v1:0` depuis `eu-west-1` (tokens/latence mesurés), (3) si succès, **un** appel réel de `_generer_description` sur une donnée de test synthétique — aucune écriture DynamoDB, catalogue publié intact — avec validation 2-3 phrases, tokens journalisés et coût estimé USD/FCFA indicatif calculés par le harnais.

Le critère de clôture P7 reste inchangé : une génération Bedrock **réelle**, **testée** (description sans publication ni modification de prix, assistant limité au publié, injection sans effet) et **documentée** — la présente preuve sera complétée par les mesures de l'appel réussi dès provisionnement des quotas.
