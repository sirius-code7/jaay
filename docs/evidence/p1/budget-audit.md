# P1 · Audit du budget

- **Critère du brief :** « Une alerte AWS Budgets à 10 $ » (palier 1, point 4). Règle du jeu : « Un budget de 10 $ pour tout le projet, surveillé par une alerte AWS Budgets dès le palier 1 ».
- **Date de l'audit :** 15 décembre 2026, vers 10 h 50 UTC.
- **Méthode :** lecture seule par AWS CLI, avec le rôle d'audit temporaire `jaay-audit-p1` (permission `budgets:ViewBudget`, aucune écriture possible).
- **Compte :** …5607 (identifiant complet volontairement omis).

## Commandes

```bash
aws budgets describe-budgets --account-id <compte> --region us-east-1 --profile jaay-audit
aws budgets describe-notifications-for-budget --account-id <compte> --budget-name jaay-budget-projet --region us-east-1 --profile jaay-audit
aws budgets describe-subscribers-for-notification --account-id <compte> --budget-name jaay-budget-projet --notification <alerte> --region us-east-1 --profile jaay-audit
```

## Résultat constaté

| Élément | Valeur relevée |
|---|---|
| Nom | `jaay-budget-projet` |
| Type | `COST` (coûts) |
| Montant | `10.0 USD` |
| Période | du 13 décembre 2026 au 1er janvier 2027 (`CUSTOM`) |
| Mesure | `UnblendedCost` |
| État du budget | `HEALTHY` |
| Dépense réelle relevée | `0.0 USD` |
| Dernière modification | 15 décembre 2026, 08:55 UTC |

| Alerte | Type | Seuil | État | Destinataire |
|---|---|---|---|---|
| 1 | coût réel (`ACTUAL`) | plus de 50 % du budget, soit 5 $ | `OK`, jamais déclenchée | 1 adresse e-mail (masquée) |
| 2 | coût réel (`ACTUAL`) | plus de 80 % du budget, soit 8 $ | `OK`, jamais déclenchée | 1 adresse e-mail (masquée) |
| 3 | coût réel (`ACTUAL`) | plus de 100 % du budget, soit 10 $ | `OK`, jamais déclenchée | 1 adresse e-mail (masquée) |

L'API ne renvoie pas de type de seuil : c'est donc le type par défaut d'AWS Budgets, un pourcentage du montant budgété.

## Verdict

**VALIDÉ.** Un budget de 10 $ existe, couvre toute la durée du projet et prévient par e-mail à 50 %, 80 % et 100 % de la dépense réelle.

## Point d'attention, hors critère

La dépense relevée est de 0,0 $, alors qu'un volume EBS existe à Stockholm depuis le 13 décembre. Deux explications sont possibles, et aucune n'a pu être vérifiée avec les droits d'audit :

- un coût encore inférieur à un centime, ou pas encore remonté dans la facturation ;
- des crédits promotionnels qui compenseraient la dépense, dans le cas où le budget les inclurait.

La question des crédits est déjà inscrite dans les décisions en attente (`docs/decisions.md`). Elle sera tranchée avant que des coûts réels n'apparaissent.
