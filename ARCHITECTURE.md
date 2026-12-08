# Architecture

## Overview

A single FastAPI service with a SQLite database and one static HTML page.

```
Browser (static/index.html)
        |
        | JSON over HTTP
        v
FastAPI (app.py) ---------------------> Google Places API (New)
   |    |                                 searchText: name, phone, website, address
   |    +----------------------------> Business websites
   |                                      HTML scanned for contact emails
   |
   +---------------------------------> SMTP server (Gmail / SendGrid / Brevo)
   |                                      templated emails
   v
SQLite (leads.db)
   contacts table
```

## Components

| Component | File | Role |
|-----------|------|------|
| Web UI | `static/index.html` | Forms for search, CSV import, email finder, compose and send. Polls `/status` every 3 seconds. |
| API | `app.py` | HTTP endpoints, background jobs, database access. |
| Database | `leads.db` | One `contacts` table. Created on first use. |

## Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/` | Serves the UI. |
| POST | `/search` | Starts a background Places search: `{query, locations[], limit}`. |
| POST | `/import` | Imports CSV text: `{csv, category}`. |
| POST | `/enrich` | Starts a background email finder over contacts that have a website but no email. |
| GET | `/contacts` | Lists contacts, optional `?category=`. |
| DELETE | `/contacts` | Deletes all contacts. |
| GET | `/status` | Job states and contact counts by status. |
| POST | `/send` | Starts a background send: `{subject, body, limit, delay, category}`. |
| GET | `/unsubscribe` | Marks a contact unsubscribed, verified by HMAC token. |

## Data model

`contacts`

| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER | Primary key. |
| name, phone, website, address | TEXT | From Places or CSV. |
| email | TEXT | From CSV or the email finder. |
| category | TEXT | Search query or CSV value. |
| status | TEXT | `new`, `sent`, `failed`. |
| unsubscribed | INTEGER | 1 when the contact clicked unsubscribe. |

`UNIQUE(name, address)` prevents duplicates across repeated searches.

## Background jobs

Search, email finder and send each run in one background thread. A shared `jobs` dict holds their state, and a second start of the same job returns 409 while one is running.

- **Search**: loops over locations, pages through Places results (20 per page, up to 60 per query), stops at `limit`.
- **Email finder**: 10 parallel workers, 10 second timeout, reads the first 500 KB of each homepage, prefers emails on the site's own domain.
- **Send**: one SMTP connection, one email per contact, status saved after each email, configurable delay between emails.

## Configuration

All settings come from environment variables (see `.env.example`). No secrets are stored in code or the database.

## Limits and scaling

- Places returns at most 60 results per query. Larger lists need more locations or areas.
- Job state lives in memory, so a restart shows jobs as idle. Saved contacts and statuses survive.
- One process only. Moving to multiple workers needs a job queue (for example RQ or Celery) and Postgres.
- Gmail allows about 500 emails per day. For more volume use SendGrid, Brevo or Amazon SES over SMTP.
