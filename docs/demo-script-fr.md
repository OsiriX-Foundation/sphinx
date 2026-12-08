# SPHINX · Déroulé de la démonstration

Fondation OsiriX · Réunion technique du 9 décembre 2026

Durée cible de 7 à 9 minutes. Les mêmes étapes conviennent aux présentations
à 3R et à l'assemblée générale d'Agora Care. Pour une présentation courte,
ouvrir les résultats préparés de la reprise du catalogue.

Préparer quatre onglets dans Chrome sur [l'accueil SPHINX](http://127.0.0.1:3301/sphinx.html),
[Karnak](http://127.0.0.1:38080/), [Mailpit](http://127.0.0.1:38025/) et
[l'archive reconstruite](http://127.0.0.1:3302/). Garder le terminal
sur la racine du dépôt. Le [mode opératoire](demo-runbook.md) détaille les commandes
et le basculement local.

## 1. Présenter le démonstrateur · 45 secondes

**Dire.** « SPHINX est le démonstrateur de sauvegarde et de reprise DICOM de
la Fondation OsiriX. Nous allons recevoir une étude de test, vérifier sa
sauvegarde, puis la restaurer vers un autre système DICOM. »

**Ouvrir.** L'accueil SPHINX et le résultat de
`bash scripts/sphinx-demo.sh exoscale status`. Montrer le profil Exoscale SOS,
la requête d'archive et le C-ECHO de Karnak vers dcm4chee.

**Repli.** Afficher la capture de l'accueil. Si SOS est indisponible,
annoncer « Pour cette séance, nous utilisons le stockage local Silo » et
suivre le basculement décrit dans le mode opératoire.

## 2. Recevoir l'étude et montrer le routage · 1 minute

**Dire.** « J'envoie une IRM entièrement synthétique. Chaque instance reçoit
une réponse C-STORE. Karnak transmet une copie à l'archive et soumet les
données au validateur sur une seconde destination. »

**Exécuter.** `bash scripts/sphinx-demo.sh exoscale ingest mr`. Montrer les
quatre réponses `0x0000`, les quatre instances dans l'archive et le lien OHIF.
Dans Karnak, afficher `SPHINX_ARCHIVE` et `SPHINX_VALIDATION`.

**Repli.** Ouvrir l'IRM déjà préparée avec la commande
`bash scripts/sphinx-demo.sh exoscale links "$(cat data/demo-exoscale/seed-mr)"`.

## 3. Prouver l'archivage, puis afficher les images · 1 à 2 minutes

**Dire.** « dcm4chee a indexé les deux séries. Nous relisons les quatre objets
directement dans le stockage Exoscale et les comparons aux fichiers envoyés. »

**Exécuter.** `bash scripts/sphinx-demo.sh exoscale verify`. Montrer le nombre
d'objets, les syntaxes de transfert et la comparaison des pixels. Dans OHIF,
ouvrir **MR phantom series 2** et faire défiler ses deux coupes. Mentionner
que cette série utilise JPEG-LS sans perte.

**Repli.** Utiliser les captures des deux coupes et la trace de lecture SOS.
Si la séance se déroule sur Silo, préciser que les objets vérifiés sont locaux.

## 4. Lire le rapport natif de Karnak · 1 minute

**Dire.** « Le rapport porte sur la conformité DICOM. La sauvegarde se vérifie
séparément avec le catalogue, les objets stockés et la restauration. »

**Exécuter.** `bash scripts/sphinx-demo.sh exoscale validate`. Ouvrir le lien
Mailpit imprimé. Montrer l'identifiant complet de l'étude et les quatre
instances. Pendant l'attente, garder l'image ouverte dans OHIF.

**Repli.** Présenter les rapports de répétition. Le rapport de référence
affiche zéro erreur et zéro avertissement. L'autre signale l'absence de
l'attribut obligatoire Conversion Type sur trois instances qui ont toutes
été archivées et restaurées. Nommer explicitement la répétition si le
rapport de l'envoi en direct tarde.

## 5. Restaurer et vérifier l'intégrité · 1 minute

**Dire.** « Nous récupérons l'étude de l'archive et l'envoyons à un récepteur
DICOM indépendant. Nous comparons les identifiants, les attributs et les
pixels au jeu de départ. »

**Exécuter.** `bash scripts/sphinx-demo.sh exoscale restore`. Montrer le
résultat `PASS`, les quatre instances, le volume effectivement reçu et
la durée mesurée. Mentionner que l'en-tête de fichier Part 10 peut être
régénéré même si les données attendues sont préservées.

**Repli.** Afficher la capture du contrôle et son fichier de trace.

## 6. Illustrer la perte du catalogue · 1 à 2 minutes

**Dire.** « Lors du test de perte du catalogue, nous avons relu les objets
depuis le stockage puis reconstruit un catalogue dans une archive neuve.
Le test a aussi envoyé les objets à un récepteur indépendant. »

**Ouvrir.** L'archive reconstruite sur le port 3302 et la trace du rejeu.
Montrer une étude récupérée, le nombre d'objets vérifiés et les temps
mesurés, en précisant que le chronométrage du rejeu part d'objets déjà
téléchargés. Les images affichées proviennent du dcm4chee reconstruit.

**Repli.** Afficher la capture de l'étude restaurée et le résultat du rejeu.
La sauvegarde d'infrastructure complète est documentée séparément.

## 7. Conclure et ouvrir la discussion · 45 secondes

**Dire.** « La chaîne est vérifiée sur des données synthétiques, à petite
échelle. Il reste à convenir des formats de comptes rendus signés, de la
gestion des identités et des reprises d'envoi avec Global Access. Les
mesures de cette séance concernent uniquement ces essais. »

**Ouvrir.** Les [questions techniques](progress-2026-12-09.md#decisions-for-the-meeting).
Citer la limite du rendu du compte rendu structuré dans OHIF. HTJ2K est
reporté. Les captures et rapports de repli sont dans `data/demo-evidence/`.
