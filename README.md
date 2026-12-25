# Predylics — Test technique (assistant WhatsApp)

[![CI](https://github.com/simorx06/predylics-test/actions/workflows/ci.yml/badge.svg)](https://github.com/simorx06/predylics-test/actions/workflows/ci.yml)

Un seul service **FastAPI** reçoit les webhooks **WhatsApp Cloud API** et sert les deux exercices du test. Un numéro de test unique partage les deux flux : `config/channels.yaml` décide lequel s'exécute, sans changer le code. L'exercice 1 (PIOLET) comprend la langue par LLM puis calcule devis, quantités et stock en Python ; l'exercice 2 (relais d'ordonnances) n'utilise aucun LLM. Tout est déployé sur Cloud Run + Cloud SQL Postgres.

## Démo

Deux enregistrements d'écran (visibles par lien, sans connexion) :

- **Exercice 1 — PIOLET** : [à compléter : lien vidéo]
- **Exercice 2 — Médecin** : [à compléter : lien vidéo]

**Numéro de test : [+1 555 632 9659](https://wa.me/15556329659)** — numéro de test Meta, qui ne livre qu'aux téléphones pré-enregistrés. **Envoyez-moi votre numéro et je l'ajoute pour tester en direct.**

## Où trouver chaque livrable

| Élément du test | Où |
| --- | --- |
| Exercice 1 — assistant PIOLET | [`app/piolet/`](app/piolet/), [`config/piolet_catalog.yaml`](config/piolet_catalog.yaml), tests `tests/test_piolet_*` |
| Exercice 2 — relais d'ordonnances | [`app/doctor/`](app/doctor/), [`config/doctor.yaml`](config/doctor.yaml), [`data/doctor/`](data/doctor/), tests `tests/test_doctor_*` |
| Numéro configurable (par flux) | [`config/channels.yaml`](config/channels.yaml) |
| Config médecin (patients, ordonnances) | [`config/doctor.yaml`](config/doctor.yaml) ou secret `DOCTOR_CONFIG` |
| Terraform | [`infra/`](infra/) ([`main.tf`](infra/main.tf), [`variables.tf`](infra/variables.tf), [`outputs.tf`](infra/outputs.tf)) |
| CI/CD | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| Déploiement Cloud Run | [`deploy.sh`](deploy.sh), [`Dockerfile`](Dockerfile) |
| Schéma de base de données | [`migrations/versions/`](migrations/versions/) (Alembic) |

## Architecture

```mermaid
flowchart TD
  WA[WhatsApp Cloud API] --> WH["POST /webhook<br/>signature X-Hub-Signature-256"]
  WH --> DD["Dédoublonnage<br/>(message id)"]
  DD --> RT{"Routeur par numéro<br/>channels.yaml"}
  RT -->|flow: piolet| P[Flux PIOLET]
  RT -->|flow: doctor| D[Flux médecin]
  P --> AG[Agent LangGraph] --> SVC["Services<br/>catalogue, devis, stock, commandes"] --> PG[(Postgres)]
  D --> RL["Règles<br/>patients, dispatch unique"] --> PG
  SVC --> RP[Réponse WhatsApp]
  RL --> RP
  RP --> WA
```

Agent LangGraph (flux PIOLET) :

```mermaid
flowchart LR
  ingest --> understand
  understand --> resolve
  understand --> validate
  understand --> cancel
  understand --> answer
  resolve --> clarify
  resolve --> quote
  clarify --> respond
  quote --> respond
  validate --> respond
  cancel --> respond
  answer --> respond
```

**Choix de conception**

1. **Le LLM ne fait que comprendre.** Sortie structurée (intention, produits, quantités, unité) ; prix, quantités, stock, numéros de devis et envois sont du Python couvert par des tests. Le LLM n'écrit jamais un prix.
2. **Aucun LLM dans le flux médical.** C'est un flux à zéro erreur : des règles déterministes, faciles à tester et à auditer.
3. **Idempotence de bout en bout.** Clé unique sur l'id de message Meta, clé unique sur le dispatch (patient, empreinte de l'ordonnance) et réservation de stock atomique (`UPDATE ... WHERE stock >= :q`) : rien n'est envoyé deux fois ni réservé deux fois.
4. **Français et Darija.** Les notes vocales sont transcrites sans forcer de langue, avec un court vocabulaire d'amorçage ; la réponse reste en français et commence par ce qui a été compris.
5. **Secrets hors du dépôt.** Jetons WhatsApp, clé LLM et URL de base viennent de Secret Manager ; les numéros de patients vivent dans un secret (`DOCTOR_CONFIG`), pas dans le code.

## Statut des commandes

| Commande | Statut | Note |
| --- | --- | --- |
| `ruff check .` | Testé | Lint local et CI |
| `ruff format --check .` | Testé | Format local et CI |
| `pytest -q` | Testé | SQLite, LLM et WhatsApp simulés |
| `terraform fmt -check -recursive infra` | Testé | CI |
| `terraform -chdir=infra validate` | Testé | CI |
| `bash deploy.sh` | Testé | Déploiement Cloud Run réel |
| `curl $URL/health` | Testé | Sonde Cloud Run et smoke test CI |
| `curl -X POST $URL/admin/demo-reset` (bearer) | Testé | Remise à zéro de la démo |
| `python -m app.piolet.reset_stock` | Testé | Réinitialise le stock depuis le catalogue |
| `gcloud secrets ...` / `gcloud sql ...` | Testé | Création des secrets et de l'instance SQL |
| `uvicorn app.main:app` | Testé | Lancement local |
| `terraform apply` | Proposé | HCL représentatif, non appliqué |
| Job CI `build` (push image) | Proposé | Actif seulement si `DEPLOY_ENABLED=true` |
| Job CI `deploy` (Cloud Run) | Proposé | WIF non configuré ; gate `DEPLOY_ENABLED` |

## Lancer en local

Prérequis : Python 3.12.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # renseigner les valeurs locales
pytest -q                   # tests (SQLite, clients simulés)
uvicorn app.main:app --reload --port 8080
curl http://localhost:8080/health   # -> {"status":"ok"}
```

Pour recevoir de vrais webhooks en développement, exposer le port (par ex. ngrok) et
pointer l'URL du webhook Meta sur `.../webhook`, abonné à `messages`.

## Configurer

- **Changer le flux du numéro** : modifier `flow` dans [`config/channels.yaml`](config/channels.yaml)
  (`piolet` ou `doctor`). Rechargé toutes les 60 s, sans redémarrage.
- **Catalogue PIOLET** : éditer [`config/piolet_catalog.yaml`](config/piolet_catalog.yaml)
  (prix en centimes, surfaces, stock initial, synonymes).
- **Patients et ordonnances** : éditer [`config/doctor.yaml`](config/doctor.yaml) en local, ou le
  secret `DOCTOR_CONFIG` sur Cloud Run. Déposer les PDF dans `data/doctor/` (un bucket GCS en
  cloud). Un numéro dupliqué ou un PDF manquant empêche le démarrage.
- **Réinitialiser la démo** : `python -m app.piolet.reset_stock` ou
  `curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" $URL/admin/demo-reset`.

## Ce que j'ai rencontré

- **Mode Development vs Live** : une app Meta en mode *Development* ne reçoit que les webhooks
  de test du tableau de bord. Il a fallu passer l'app en *Live* et publier une page
  `/privacy` pour la politique de confidentialité.
- **Abonnement du compte WhatsApp** : le compte WhatsApp Business a dû être abonné à l'app
  via `POST /{waba_id}/subscribed_apps`, sinon aucun message n'arrivait.
- **Chemins réservés par Cloud Run** : les chemins finissant par « z » sont réservés, donc
  `/healthz` est devenu `/health`.
- **Transcription en Darija** : la transcription des notes vocales a demandé un court
  vocabulaire d'amorçage (produits, unités, actions) pour mieux reconnaître la Darija.

## Limites et suite

- **Un seul numéro de test** partagé par les deux flux : on bascule via `channels.yaml`.
- **Destinataires pré-enregistrés** : le numéro de test Meta ne livre qu'aux téléphones ajoutés.
- **Page d'administration médecin** : prévue (phase 7) mais non construite ; aujourd'hui le
  médecin édite la config ou le secret.
- **Dans un vrai cabinet**, le médecin relirait le résultat avant l'envoi de l'ordonnance.
- **Fichiers** : les PDF iraient dans un bucket GCS, et les migrations seraient gérées
  uniquement par Alembic (pas de `create_all`).
- **Suite possible** : porter l'agent LangGraph vers Google ADK, et ajouter un paiement.
