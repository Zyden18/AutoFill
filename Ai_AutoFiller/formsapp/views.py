import json
import random
import re
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import FormTemplate, SubmissionLog
from .parser import FormError, fetch_form, parse_form, validate_google_url


@require_GET
@ensure_csrf_cookie
def index(request):
    return render(request, "index.html")


def _json_body(request):
    try:
        return json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise FormError("Request body must be valid JSON.")


def _answers(data):
    answers = data.get("answers", {})
    if not isinstance(answers, dict):
        raise FormError("Answers must be an object keyed by entry ID.")
    clean = {}
    for key, value in answers.items():
        entry_id = str(key).removeprefix("entry.")
        if not re.fullmatch(r"\d+", entry_id):
            continue
        values = value if isinstance(value, list) else [value]
        clean["entry." + entry_id] = [str(item)[:2000] for item in values if item is not None and str(item) != ""]
    return clean


def _build_prefill_url(url, answers):
    final_url, _ = fetch_form(url)
    parsed = urlparse(final_url)
    path = re.sub(r"/(viewform|formResponse)/?$", "/viewform", parsed.path)
    if not path.endswith("/viewform"):
        path = path.rstrip("/") + "/viewform"
    pairs = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if not key.startswith("entry.") and key != "usp"]
    pairs.append(("usp", "pp_url"))
    for key, values in answers.items():
        pairs.extend((key, value) for value in values)
    return urlunparse(("https", "docs.google.com", path, "", urlencode(pairs, doseq=True), ""))


@require_POST
def parse_form(request):
    try:
        data = _json_body(request)
        schema = parse_form(data.get("url", ""))
        FormTemplate.objects.update_or_create(
            source_url=schema["url"], defaults={"title": schema["title"], "description": schema["description"], "schema": schema["questions"]}
        )
        return JsonResponse(schema)
    except FormError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@require_POST
def prefill(request):
    try:
        data = _json_body(request)
        url = validate_google_url(data.get("url", ""))
        link = _build_prefill_url(url, _answers(data))
        return JsonResponse({"url": link})
    except FormError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


def _submission_payload(answers, page_history):
    pairs = [(key, value) for key, values in answers.items() for value in values]
    pairs.append(("pageHistory", page_history))
    return pairs


@require_POST
def submit_form(request):
    try:
        data = _json_body(request)
        url = validate_google_url(data.get("url", ""))
        answers = _answers(data)
        count = int(data.get("count", 1))
        delay = float(data.get("delay", 1))
        page_history = str(data.get("pageHistory", "0"))[:100]
        if not 1 <= count <= 50:
            raise FormError("Submission count must be between 1 and 50.")
        if not 0 <= delay <= 10:
            raise FormError("Delay must be between 0 and 10 seconds.")
        final_url, _ = fetch_form(url)
        parsed = urlparse(final_url)
        response_path = re.sub(r"/viewform/?$", "/formResponse", parsed.path)
        if response_path == parsed.path:
            response_path = parsed.path.rstrip("/") + "/formResponse"
        target = urlunparse(("https", "docs.google.com", response_path, "", "", ""))
        form = FormTemplate.objects.filter(source_url=final_url).first()
    except (FormError, TypeError, ValueError) as exc:
        return JsonResponse({"error": str(exc) or "Invalid submission settings."}, status=400)

    def events():
        for index in range(count):
            if index and delay:
                time.sleep(delay)
            try:
                response = requests.post(
                    target,
                    data=_submission_payload(answers, page_history),
                    headers={"User-Agent": "Mozilla/5.0 (compatible; FormSchemaViewer/1.0)"},
                    timeout=(5, 20),
                    allow_redirects=False,
                )
                ok = response.status_code in (200, 302, 303)
                outcome = "accepted" if ok else "http_error"
                detail = "Google accepted the request." if ok else "Google returned HTTP %s." % response.status_code
                status = response.status_code
            except requests.RequestException as exc:
                ok, outcome, detail, status = False, "network_error", str(exc)[:450], None
            SubmissionLog.objects.create(form=form, form_url=final_url, status_code=status, outcome=outcome, detail=detail)
            yield json.dumps({"index": index + 1, "total": count, "ok": ok, "status": status, "detail": detail}) + "\n"

    response = StreamingHttpResponse(events(), content_type="application/x-ndjson")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response
