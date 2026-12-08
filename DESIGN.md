# Design

## Goal

Build a contact list of businesses in any field and location, then send each of them a personalised email without writing them one by one. The number of contacts is adjustable.

## Why not LinkedIn scraping

LinkedIn's terms forbid scraping and automated messaging, accounts get restricted, and most profiles do not show phone numbers. Collecting personal phone numbers without consent also conflicts with privacy laws (India DPDP Act, GDPR). The tool uses public business listings instead.

## Data sources

1. **Google Places API (New)**: business name, phone, website and address for a category in a location. This is public business data.
2. **Business websites**: the publicly listed contact email on the homepage.
3. **CSV import**: any list the user already has, for example an export from Apollo or Sales Navigator.

## User flow

1. Enter a category, one or more locations and a count, then search.
2. Optionally import a CSV.
3. Run the email finder.
4. Write a subject and body with placeholders.
5. Choose how many to send and the delay, then confirm and send.
6. Watch progress in the status bar and the contacts table.

## Templating

Python `string.Template` with `$name`, `$company`, `$website`, `$phone`, `$address`, `$email`, `$category`. Unknown placeholders stay as they are, so a typo never crashes a send.

## Deliverability and compliance

- Emails go out one by one with a delay, never all at once, so the sender is not flagged as spam.
- Each email has an unsubscribe link and a `List-Unsubscribe` header.
- Unsubscribe links are signed with HMAC, so contact IDs cannot be guessed.
- Unsubscribed contacts and contacts already sent to are skipped.
- A confirm dialog appears before every send.

## Decisions

| Decision | Reason |
|----------|--------|
| FastAPI + SQLite | One process, no external database to set up. |
| Standard library HTTP and SMTP | Fewer dependencies. |
| Plain HTML and JS | No build step. |
| Threads for jobs | Enough for one user and a few thousand contacts. |
| SMTP instead of a provider SDK | Works with Gmail, SendGrid, Brevo and SES by changing the env vars only. |

## Future work

- AI-written personalised email per contact.
- Follow-up sequences.
- Bounce and open tracking through a provider webhook.
- Apollo or Hunter API as an extra data source.
- Login for multiple users.
