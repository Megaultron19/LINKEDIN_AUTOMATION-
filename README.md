# Lead Finder & Mailer

Find businesses by category and location (pharmacy, software company, startup, ...), collect phone, website and email, and send a templated email to all of them.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:

- `GOOGLE_PLACES_API_KEY`: Google Cloud key with **Places API (New)** enabled.
- `SMTP_*`: mail server login. For Gmail use an App Password (Google Account > Security > App passwords).
- `BASE_URL`: public URL of the app, used in unsubscribe links.
- `APP_SECRET`: any random string.

## Run

```bash
uvicorn app:app --env-file .env
```

Open http://localhost:8000

## Use

1. **Search**: category, comma separated locations, how many.
2. **Import CSV** (optional): columns `name, phone, website, address, email, category`.
3. **Find emails**: visits each website and picks the listed contact email.
4. **Send**: write subject and body with `$name`, `$company`, `$website`, `$phone`, `$address`, `$email`, `$category`. Choose how many and the delay between emails.

## Test

```bash
pytest -q
```

See [ARCHITECTURE.md](ARCHITECTURE.md) and [DESIGN.md](DESIGN.md).
