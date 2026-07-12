# Spécification — Agent IA de corroboration de données d'entreprise (audit)

## 1. Objectif du projet

Application web multi-utilisateurs permettant à une équipe d'audit de :
1. Soumettre une entreprise à vérifier (raison sociale, SIREN/SIRET, ou upload d'une liste en lot).
2. Interroger automatiquement 6 sources : INSEE Sirene, INPI/RNE, data.gouv.fr, entreprises.gouv.fr, Pappers, Infogreffe.
3. Produire un **tableau comparatif** normalisé, champ par champ, avec la source et l'URL d'origine, en signalant les concordances/écarts.
4. Lister tous les établissements d'une entreprise avec code couleur (vert = ouvert, rouge = fermé).
5. Exporter le résultat en Excel.
6. Traiter des lots de centaines de recherches par jour (traitement asynchrone en file d'attente).

---

## 2. Architecture technique recommandée

```
┌─────────────────────────────────────────────────────────┐
│                    Frontend (web, partagé équipe)         │
│         React ou Streamlit (multi-utilisateurs)            │
└───────────────────────┬───────────────────────────────────┘
                         │ API REST
┌───────────────────────▼───────────────────────────────────┐
│                  Backend API (FastAPI)                     │
│  - Auth simple (utilisateurs équipe)                        │
│  - Endpoint recherche unitaire                               │
│  - Endpoint upload lot (CSV/Excel)                           │
│  - Endpoint statut job / résultats                           │
└───────────────────────┬───────────────────────────────────┘
                         │
┌───────────────────────▼───────────────────────────────────┐
│         File de tâches asynchrone (Celery + Redis)          │
│   Nécessaire pour : centaines de recherches/jour,           │
│   scraping avec délais anti-blocage, retries                │
└───────────────────────┬───────────────────────────────────┘
                         │
        ┌────────────────┼─────────────────┬──────────────┐
        ▼                ▼                 ▼              ▼
  ┌───────────┐   ┌─────────────┐   ┌─────────────┐  ┌───────────┐
  │ Connecteur │   │ Connecteur  │   │ Connecteur  │  │Connecteur │
  │ INSEE API  │   │ INPI API    │   │data.gouv.fr │  │  scraping │
  │ (officiel) │   │ (officiel)  │   │  (API/CSV)  │  │Pappers/   │
  │            │   │             │   │             │  │Infogreffe│
  └───────────┘   └─────────────┘   └─────────────┘  └───────────┘
        │                │                 │              │
        └────────────────┴─────────────────┴──────────────┘
                         │
                ┌────────▼─────────┐
                │  Normalisation    │
                │  + Comparaison    │
                └────────┬─────────┘
                         │
                ┌────────▼─────────┐
                │ Base de données   │
                │ PostgreSQL        │
                │ (résultats, cache,│
                │ historique, jobs) │
                └────────┬─────────┘
                         │
                ┌────────▼─────────┐
                │ Export Excel      │
                │ (openpyxl)        │
                └───────────────────┘
```

**Pourquoi cette architecture au vu de vos contraintes (batch de centaines/jour, usage équipe simultané) :**
- **FastAPI** : léger, async natif, adapté à une API interrogée par plusieurs collaborateurs en parallèle.
- **Celery + Redis** : indispensable dès qu'on scrape (il faut espacer les requêtes, gérer les échecs/retry, éviter de bloquer l'interface pendant qu'une recherche tourne).
- **PostgreSQL** : permet le multi-utilisateur simultané (contrairement à un simple fichier Excel/SQLite partagé) + sert de cache pour ne pas re-scraper une entreprise déjà vérifiée récemment.
- **Frontend** : Streamlit est plus rapide à développer mais gère moins bien le vrai multi-utilisateur concurrent ; si le "travailler en même temps" est important, privilégier **React + FastAPI** dès le départ plutôt que migrer plus tard.

---

## 3. Modèle de données — schéma commun de normalisation

Chaque connecteur doit "traduire" les champs de sa source vers ce schéma pivot :

| Champ pivot | Type | Exemple |
|---|---|---|
| `raison_sociale` | string | "SOCIETE EXEMPLE SAS" |
| `siren` | string (9 chiffres) | "123456789" |
| `siret_siege` | string (14 chiffres) | "12345678900012" |
| `forme_juridique` | string | "SAS" |
| `adresse_siege` | string normalisée | "12 RUE DE LA PAIX, 75002 PARIS" |
| `date_creation` | date | "2015-03-01" |
| `statut_entreprise` | enum | "actif" / "cessé" |
| `nombre_etablissements` | int | 5 |
| `etablissements[]` | liste d'objets | voir ci-dessous |
| `code_ape` | string | "6202A" |
| `capital_social` | number | 10000 |
| `source` | enum | "INSEE" / "INPI" / "Pappers" / "Infogreffe" / "data.gouv.fr" / "entreprises.gouv.fr" |
| `url_source` | string | URL exacte interrogée |
| `date_extraction` | datetime | horodatage de la requête |

**Objet établissement :**
```json
{
  "siret": "12345678900012",
  "adresse": "...",
  "est_siege": true,
  "statut": "ouvert",  // ou "fermé"
  "date_fermeture": null,
  "enseigne": "..."
}
```

---

## 4. Logique du tableau comparatif

Le tableau final doit croiser **champ pivot × source**, par exemple :

| Champ | INSEE (url) | INPI (url) | Pappers (url) | Infogreffe (url) | data.gouv.fr (url) | Concordance |
|---|---|---|---|---|---|---|
| Raison sociale | SOCIETE EXEMPLE SAS | SOCIETE EXEMPLE SAS | SOCIETE EXEMPLE | SOCIETE EXEMPLE SAS | SOCIETE EXEMPLE SAS | ⚠️ Écart (Pappers) |
| SIREN | 123456789 | 123456789 | 123456789 | 123456789 | 123456789 | ✅ OK |
| Nb établissements | 5 | 5 | 4 | 5 | 5 | ⚠️ Écart (Pappers) |

**Règle de détection d'écart :** comparaison texte normalisée (majuscules, accents supprimés, espaces multiples réduits) pour éviter les faux positifs de forme, avec seuil de similarité configurable (ex. distance de Levenshtein) pour la raison sociale.

**Tableau des établissements** (vue dédiée, par entreprise) :
- Une ligne par établissement, une colonne par source.
- Cellule colorée : **vert** si statut = ouvert, **rouge** si fermé, selon chaque source.
- Colonne "concordance statut" si une source dit fermé et une autre dit ouvert pour le même SIRET → alerte visuelle forte (à investiguer, souvent signal de données non à jour).

---

## 5. Connecteurs — détail par source

| Source | Type d'accès | Points d'attention |
|---|---|---|
| INSEE Sirene | API officielle (clé gratuite) | Rate limit à respecter, pagination |
| INPI/RNE | API officielle (authentification) | Nécessite un compte data.inpi.fr |
| data.gouv.fr | API ou jeux de données CSV | Utile en fallback / recoupement supplémentaire |
| entreprises.gouv.fr | Scraping léger ou redirection | Portail peu structuré, contenu limité — à évaluer, potentiellement à exclure du MVP |
| Pappers | Scraping (avec column source+URL) | User-agent réaliste, délais aléatoires 3-8s entre requêtes, gestion des CAPTCHA (échec → statut "à vérifier manuellement"), respect strict du robots.txt en documentant les limites |
| Infogreffe | Scraping (idem) | Anti-bot plus agressif que Pappers en général ; prévoir un taux d'échec plus élevé et un mécanisme de repli |

**Recommandation de conception :** chaque connecteur implémente une interface commune `fetch_company(siren) -> dict_normalisé`, ce qui permet de **basculer un connecteur de scraping vers une API officielle plus tard sans toucher au reste du système**.

---

## 6. Gestion du volume (centaines/jour) et robustesse

- **Cache** : ne jamais re-scraper la même entreprise deux fois dans un intervalle configurable (ex. 7 jours), sauf demande explicite de rafraîchissement.
- **File d'attente Celery** : chaque recherche = une tâche ; les tâches de scraping sont limitées en concurrence (ex. max 2 requêtes simultanées vers Pappers, 1 vers Infogreffe) pour limiter le risque de blocage.
- **Statut de tâche** visible dans l'UI : "en cours", "terminé", "échec partiel (source X indisponible)".
- **Traitement en lot** : upload Excel/CSV avec une colonne SIREN ou raison sociale → génère N tâches → export global à la fin.
- **Journalisation** : conserver l'historique des extractions pour traçabilité (utile en audit : preuve de ce qui a été vérifié et quand).

---

## 7. Interface utilisateur (partagée équipe)

- **Recherche unitaire** : champ de saisie SIREN/SIRET/raison sociale + zone "coller les informations à analyser" (texte libre, ex. copier un extrait Kbis ou une fiche) que l'IA (LLM) interprète pour en extraire les champs pivot à comparer aux sources officielles.
- **Recherche en lot** : upload Excel/CSV.
- **Vue résultat** : tableau comparatif (section 4) + vue établissements colorée + boutons "Exporter Excel", "Relancer une source", "Marquer comme vérifié".
- **Multi-utilisateur** : chaque collaborateur voit ses recherches + une vue "équipe" des recherches en cours/terminées (base partagée PostgreSQL).

---

## 8. Rôle du LLM (strictement interprétatif — cohérent avec vos principes déjà établis)

Le LLM (Mistral API ou autre) intervient uniquement pour :
- Interpréter du texte libre collé par l'utilisateur (ex. extrait Kbis en texte brut) et en extraire les champs structurés → **jamais de calcul, jamais de décision de concordance** (cette logique reste en code déterministe, section 4).
- Générer un résumé en langage naturel des écarts détectés, à partir des résultats déjà calculés par le code.
- Le calcul de similarité/écart entre sources doit être fait en Python pur (ex. `difflib`, `rapidfuzz`), pas par le LLM, pour garantir reproductibilité et auditabilité — un contrôle d'audit ne doit pas dépendre d'une réponse non déterministe.

---

## 9. Export Excel

- Feuille 1 : tableau comparatif par champ (section 4), avec mise en forme conditionnelle (rouge/vert/orange) via `openpyxl`.
- Feuille 2 : détail des établissements avec code couleur.
- Feuille 3 : métadonnées (date d'extraction, URLs sources, utilisateur ayant lancé la recherche).
- Format prêt à intégrer dans un dossier de travail d'audit (traçabilité = URL + horodatage par donnée).

---

## 10. Phasage recommandé (MVP progressif)

1. **Phase 0 — Socle sans scraping** : connecteurs INSEE + INPI + data.gouv.fr uniquement (100% API officielle, zéro risque juridique), normalisation, tableau comparatif, export Excel. Valide toute la chaîne de traitement.
2. **Phase 1** : ajout du module de comparaison avancée (similarité texte, seuils configurables) + vue établissements colorée.
3. **Phase 2** : ajout des connecteurs scraping Pappers/Infogreffe, avec cache agressif et gestion d'échec gracieuse.
4. **Phase 3** : interface multi-utilisateur complète (auth, vue équipe, historique partagé) + traitement en lot à volume.
5. **Phase 4** : module de collage de texte libre + interprétation LLM (Mistral).

---

## 11. Stack technique récapitulative

| Composant | Techno |
|---|---|
| Backend API | Python, FastAPI |
| Traitement asynchrone | Celery + Redis |
| Base de données | PostgreSQL |
| Frontend | React (ou Streamlit pour prototype rapide) |
| Scraping | `httpx` / `playwright` (si JS nécessaire) + `beautifulsoup4` |
| Comparaison texte | `rapidfuzz` |
| Export Excel | `openpyxl` |
| LLM | Mistral API |

---

## 12. Prompt à remettre à l'agent de coding (résumé)

> Créer une application Python (FastAPI + Celery + PostgreSQL + React) qui, à partir d'un SIREN/SIRET ou d'une raison sociale (unitaire ou en lot via upload Excel/CSV), interroge : l'API officielle INSEE Sirene, l'API officielle INPI/RNE, data.gouv.fr, et deux connecteurs de scraping (Pappers, Infogreffe) respectant un schéma de connecteur commun `fetch_company(identifiant) -> dict_normalisé`. Normaliser les résultats selon le schéma pivot (section 3), calculer les concordances/écarts par comparaison de texte déterministe (rapidfuzz), afficher un tableau comparatif par champ et par source avec URL et code couleur pour les établissements (vert=ouvert/rouge=fermé), permettre l'export Excel multi-feuilles avec mise en forme conditionnelle, et supporter plusieurs utilisateurs simultanés avec une file d'attente pour un volume de plusieurs centaines de recherches/jour. Implémenter en 5 phases selon la section 10 de ce document, en commençant par un MVP 100% API officielle sans scraping.
