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
