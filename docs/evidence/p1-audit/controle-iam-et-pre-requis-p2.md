# P1-audit · Contrôle IAM et prérequis P2

- **Date du contrôle :** 15 décembre 2026
- **Méthode :** commandes AWS de lecture seule réellement exécutées en CloudShell
- **Périmètre :** identité du compte, groupe `jaay-dev` et politique inline `Jaay-EC2-Developer`, utilisateurs de développement, rôle et profil d'instance SSM, prérequis réseau de Londres et budget du projet. Aucune ressource n'a été créée, modifiée ou lancée dans le cadre de ce contrôle.

## Résultats constatés

1. **Identité du compte.** L'identité AWS constatée est `arn:aws:iam::535961305607:root`, sur le compte `535961305607`. La MFA de l'utilisateur racine est activée.

2. **Groupe `jaay-dev`.** Les membres du groupe sont `jaay-papa`, `jaay-roon` et `jaay-fatou`.

3. **Attachements du groupe.** Aucune politique managée n'est attachée au groupe `jaay-dev`. La politique inline `Jaay-EC2-Developer` est présente sur le groupe.

4. **Politique inline `Jaay-EC2-Developer`.** Le document relu contient 14 instructions. Les marqueurs déterminants observés sont les suivants : l'instruction `UseJaayLondonSecurityGroup` ; le sous-réseau exact `subnet-0d34c2ea288411a45` ; l'instruction `OpenOwnLondonSessionDataChannel` ; et des restrictions de région pour les ressources de Londres en `eu-west-2`, notamment l'instance, le volume, l'image et l'interface réseau, ainsi que les sessions SSM de Londres prévues par la v4.1. Les instructions d'inspection des instance profiles retirées en v4.1 sont absentes du document appliqué.

5. **MFA et clés d'accès des utilisateurs de développement.** La MFA est activée pour `jaay-papa`. Elle n'est pas activée pour `jaay-roon` ni pour `jaay-fatou`. Aucune clé d'accès n'existe pour ces trois utilisateurs. Le compte `stagiaire`, bien qu'inclus dans la boucle de vérification, n'est pas documenté dans la présente preuve : aucun résultat le concernant ne figure dans les éléments transmis pour cet audit, et aucun état de MFA ni de clé d'accès n'est donc consigné ici pour ce compte.

6. **Rôle `JaayEC2SSMRole`.** La relation de confiance du rôle autorise EC2. La politique managée `AmazonSSMManagedInstanceCore` est attachée au rôle.

7. **Profil d'instance.** Le profil d'instance associé au rôle `JaayEC2SSMRole` est présent et associé au rôle attendu.

8. **Sous-réseau de Londres.** Le sous-réseau exact `subnet-0d34c2ea288411a45`, en `eu-west-2`, est disponible et l'attribution automatique d'adresse IP publique au lancement y est activée.

9. **Groupe de sécurité `jaay-web-http`.** La règle entrante identifiée dans les résultats transmis est TCP sur le port 80 depuis `0.0.0.0/0`. Aucune règle entrante SSH ne figure dans ces résultats.

10. **Instances EC2 à Londres.** Aucune instance portant le tag `Projet=jaay` n'a été trouvée dans `eu-west-2`.

11. **Budget.** Le budget `jaay-budget-projet` a une limite de 10 USD. La dépense réelle relevée au moment du contrôle est de 0 USD. La prévision de coût est indisponible.

## Interprétation

- La politique v4.1 est bien appliquée : la contradiction avec la tentative antérieure, refusée pour `jaay-papa` faute de `iam:PutGroupPolicy` alors que la politique relue était restée inchangée, est résolue par l'état désormais constaté en lecture seule.
- Le rôle `JaayEC2SSMRole` et son profil d'instance associé sont vérifiés.
- Le palier 1 n'est pas entièrement conforme au PDF de l'activité pratique : la MFA reste manquante pour `jaay-roon` et `jaay-fatou`.
- Les prérequis réseau de Londres sont présents : sous-réseau exact disponible avec attribution d'IP publique, et groupe `jaay-web-http` pour lequel l'entrée TCP 80 est la règle entrante identifiée dans les résultats transmis, sans règle entrante SSH y figurant.
- Aucune instance EC2 du palier 2 n'est encore lancée : aucun élément tagué `Projet=jaay` n'existe dans `eu-west-2` au moment du contrôle.
- Le budget relevé à 0 USD décrit la dépense réelle au moment du contrôle uniquement. Il ne constitue pas une garantie sur les coûts futurs, d'autant que la prévision est indisponible.
