# Alerter le SMA des cas potentiels par Zoho Cliq (#94)

## Question

Le Lab ne remplit pas la base : il propose des cas potentiels, que Lison trie et saisit au SMA. Plutôt qu'un fichier à aller consulter, on veut la prévenir là où elle travaille déjà. Le SMA utilise Zoho Cliq comme messagerie interne. Première étape : vérifier qu'un script peut lui envoyer un message par un bot Cliq.

## Mise en place côté SMA

Faite une fois, par la personne qui reçoit les alertes, dans son compte Cliq (interface en français) :

1. Intégrations > Robots : créer un robot, accès "personnel" (elle seule le voit et reçoit ses messages).
2. Intégrations > Jetons webhook : générer un jeton (Cliq redemande la double authentification). Le jeton est lié à son compte, cinq au plus par personne.
3. Sur la fiche du robot, relever le "Point de terminaison d'API" : `https://cliq.zoho.eu/api/v2/bots/<nom unique>/message`. La fenêtre "Obtenir l'URL du Webhook" ne proposait aucun robot ; la fiche suffit.

Le jeton se transmet en message privé, jamais sur un canal ni dans le repo.

## Configuration

Dans `~/.config/d4g/zoho-cliq.env`, hors du dépôt :

```
CLIQ_DOMAIN=cliq.zoho.eu
CLIQ_BOT=<nom unique du bot>
CLIQ_ZAPIKEY=<jeton webhook>
```

Facultatif : `CLIQ_ENV` pour lire un autre fichier. Python 3 et curl suffisent.

## Lancer

```
python3 lab/94-alerte-zoho-cliq/src/send_alert.py "1, 2 test. Est-ce que tu me reçois?"
```

## Résultat

Le 23/12/2026, ce message test est parti par l'adresse `/message` du bot : HTTP 200, remis à un utilisateur. [à compléter : Lison confirme la réception]

## Limites

- Le jeton est celui de Lison : s'il fuit, il permet d'envoyer des messages par son compte. Elle peut le supprimer et en générer un autre à tout moment ; son expiration n'est pas documentée.
- Zoho limite l'envoi à 50 messages par minute et 5000 caractères par message.
- L'adresse `/incoming` du bot n'est pas utilisée : elle passe par un script Deluge à écrire dans Cliq.
- Pour l'instant, le script tourne sur le poste d'un bénévole. Les vraies alertes partiront du serveur du poller (#29), avec le jeton en variable d'environnement du serveur.
- Reste à valider avec Lison le format : fréquence, contenu par cas, lien vers la source (#94).
- Suite: (TBC) injecter les cas potentiels directement dans la base prod NocoDB ou successeur. Pas de POC alerte mail.

