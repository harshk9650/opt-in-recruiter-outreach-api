# Opt-in Recruiter Outreach API

A Flask + SQLite REST API to manage consented contacts and email templates, and send
emails only to opted-in, non-unsubscribed contacts. Every email includes an unsubscribe link.

## Features
- Contacts CRUD with consent tracking (`opted_in`, `source`)
- Email templates with `{{name}}` and `{{company}}` placeholders
- Sends only to opted-in contacts; unsubscribed contacts are skipped
- One-click unsubscribe link in every email
- Send history logs
- DRY_RUN mode (default): prints emails instead of sending

## Run
    pip3 install -r requirements.txt
    python3 app.py

Real sending: `DRY_RUN=0 SMTP_USER=you@gmail.com SMTP_PASS=<app password> python3 app.py`

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| POST | /contacts | add contact |
| GET | /contacts | list contacts |
| PATCH | /contacts/<id> | update contact / consent |
| DELETE | /contacts/<id> | delete contact |
| POST | /templates | add template |
| GET | /templates | list templates |
| POST | /send | send to opted-in contacts |
| GET | /unsubscribe/<token> | unsubscribe |
| GET | /logs | send history |

## Demo
    curl -X POST localhost:5000/contacts -H "Content-Type: application/json" \
      -d '{"name":"Asha","email":"asha@example.com","company":"Acme","source":"career fair","opted_in":true}'
    curl -X POST localhost:5000/templates -H "Content-Type: application/json" \
      -d '{"name":"intro","subject":"Hello {{name}}","body":"Hi {{name}}, I am a Java developer interested in roles at {{company}}."}'
    curl -X POST localhost:5000/send -H "Content-Type: application/json" -d '{"template_id":1}'
