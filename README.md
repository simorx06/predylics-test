# Predylics — Test technique (WhatsApp assistant)

Service FastAPI unique qui reçoit les webhooks WhatsApp Cloud API pour les deux
exercices (PIOLET et relais d'ordonnances du médecin).

> Phase 1 (Foundation) : squelette du dépôt, chargement de configuration,
> webhook WhatsApp (vérification + réception + envoi de texte), déduplication des
> messages, et déploiement Cloud Run. Le README complet est livré en phase 6.

## Lancer en local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # renseigner les valeurs
uvicorn app.main:app --reload --port 8080
curl http://localhost:8080/healthz   # -> {"status":"ok"}
```

## Configuration

- `config/channels.yaml` : associe un `phone_number_id` à un flux (`piolet` ou
  `doctor`), sans changement de code.
- Variables d'environnement : voir `.env.example`. Les secrets ne sont jamais
  commités.

## Tests

```bash
ruff check . && ruff format --check . && pytest -q