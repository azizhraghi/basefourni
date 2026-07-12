# 🏢 Agent IA — Audit & Corroboration Entreprises

Un agent automatisé permettant de croiser des données d'entreprises (fichier Excel fournisseur) avec 6 sources officielles et légales pour garantir la fiabilité des informations.

## 🚀 Démarrage Rapide

Le programme installe automatiquement toutes ses dépendances au premier lancement.
1. Double-cliquez sur `launch.bat` (Windows)
2. Une fenêtre noire (console) va s'ouvrir pour installer Python (si besoin) et les bibliothèques.
3. Le navigateur va s'ouvrir automatiquement sur **http://localhost:8501**.

---

## 🔑 Configuration des APIs (Une seule fois)

L'agent utilise `config.py` pour stocker vos clés. Les identifiants INPI et LLM sont **déjà configurés**. 
Il reste la clé **INSEE Sirene** (API officielle très fiable, recommandée).

### Obtenir la clé INSEE (Gratuit - 3 min)
1. Allez sur le [Portail API INSEE](https://portail.api.insee.fr).
2. Connectez-vous avec votre compte.
3. Allez dans **Mes applications** (en haut à droite) et cliquez sur **Nouvelle application**.
4. Donnez-lui un nom (ex: "Agent Audit").
5. Sur la page de l'application, descendez et cliquez sur **Souscrire à une API**.
6. Choisissez **Sirene V3.11**.
7. Copiez la **Consumer Key** (Clé API).
8. Ouvrez `config.py` (clic droit > Modifier ou Ouvrir avec Bloc-notes) et collez la clé ici :
   `INSEE_API_KEY = "votre_cle_ici"`

*(Si vous ne le faites pas, l'agent utilisera une API de secours publique pour l'INSEE, un peu moins détaillée mais fonctionnelle).*

---

## 📋 Comment utiliser l'Agent ?

### Onglet 1 : Recherche Unitaire (Cas par cas)
- Entrez un SIREN ou une Raison Sociale.
- **Ou** copiez-collez tout un pavé de texte (Kbis, fiche de renseignement). L'IA va extraire les données pour vous.
- Cliquez sur "Lancer la vérification".
- Le tableau comparatif s'affiche.
- Vous pouvez télécharger un mini-rapport Excel de cette recherche.

### Onglet 2 : Traitement en Lot (Fichier complet)
- Uploadez votre fichier Excel fournisseur (`base FRS 6 agences...xlsx`).
- Cliquez sur "Lancer le lot".
- L'agent va vérifier chaque entreprise une par une. 
- **Important :** L'agent fait une petite pause entre chaque recherche pour éviter d'être bloqué par Pappers et Infogreffe.
- À la fin, téléchargez le fichier complet avec toutes les couleurs et colonnes ajoutées.

---

## 🛡️ Règles strictes & Anti-Hallucination

Ce programme a été conçu selon vos directives strictes pour l'audit :
- **L'IA ne prend JAMAIS la décision.** Le calcul "CONFORME / À CORRIGER" est fait mathématiquement (similarité de 85%).
- **L'IA n'invente JAMAIS de données.** Si une info n'est pas sur le site, la case sera marquée "—".
- L'URL de la preuve est toujours fournie dans l'export Excel.
- Le LLM (Mistral/Groq) ne sert qu'à *lire* le texte que vous collez, et *résumer* le tableau final.

## 📁 Architecture du Code
- `app.py` : Interface utilisateur (Streamlit)
- `launch.bat` : Lanceur automatique Windows
- `config.py` : Stockage de vos clés API
- `connectors/` : Les robots qui vont lire les sites (Infogreffe, Pappers, INSEE, etc.)
- `core/` : Le cerveau mathématique (normalisation et comparaison)
- `export/` : Création du fichier Excel final
