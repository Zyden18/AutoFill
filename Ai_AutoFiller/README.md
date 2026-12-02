# FormPilot

A Django app for reading publicly accessible Google Forms, mapping question fields, generating answers, creating prefilled links, and optionally sending responses.

## Setup (Windows PowerShell)

Create the project skeleton and install dependencies:

```powershell
mkdir Ai_AutoFiller
cd Ai_AutoFiller
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install "Django>=5.0,<6.0" requests beautifulsoup4
django-admin startproject config .
python manage.py startapp formsapp
```

Then place the supplied project files in that folder and run the database migrations:

```powershell
cd C:\path\to\Ai_AutoFiller
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py makemigrations formsapp
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000. The project uses SQLite by default. Django creates the initial app migration from `formsapp/models.py` with `makemigrations`.

## Features

- Accepts public `docs.google.com/forms` URLs and resolves `forms.gle` redirects.
- Parses `FB_PUBLIC_LOAD_DATA_` for titles, question IDs, field types, options, and best-effort required flags.
- Supports manual answers and per-question or global sample generation.
- Generates Google prefilled links with repeated keys for checkbox values.
- Streams progress for up to 50 direct POST attempts, with a configurable delay and `pageHistory` value.
- Saves parsed form schemas and request outcomes to SQLite.

Direct submission is best-effort: Google may reject server-side posts, and an HTTP success status does not prove that a response was recorded. Multi-section forms may require a page history different from the default `0`.

## Production notes

Before deployment, set a private `SECRET_KEY`, set `DEBUG=False`, configure `ALLOWED_HOSTS`, and serve the application over HTTPS. Tailwind is loaded from its CDN. The fetch layer only accepts HTTPS Google Forms hosts, follows redirects only to `docs.google.com/forms/...`, and uses request timeouts.
