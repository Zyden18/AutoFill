import json
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (compatible; FormSchemaViewer/1.0)"
ALLOWED_HOSTS = {"docs.google.com", "forms.gle"}
FIELD_TYPES = {
    0: "short_answer", 1: "paragraph", 2: "multiple_choice",
    3: "dropdown", 4: "checkboxes", 5: "linear_scale",
}


class FormError(ValueError):
    pass


def validate_google_url(url):
    if not isinstance(url, str) or len(url) > 2000:
        raise FormError("Enter a valid public Google Forms URL.")
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS or parsed.username or parsed.password:
        raise FormError("Use an https://docs.google.com/forms/... or https://forms.gle/... URL.")
    if parsed.hostname == "docs.google.com" and "/forms/" not in parsed.path:
        raise FormError("That Google Docs URL does not look like a Google Form.")
    return url.strip()


def fetch_form(url):
    current = validate_google_url(url)
    response = None
    try:
        for _ in range(6):
            response = requests.get(current, headers={"User-Agent": USER_AGENT}, timeout=(5, 20), allow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            location = response.headers.get("Location")
            if not location:
                raise FormError("Google Forms returned an incomplete redirect.")
            current = validate_google_url(urljoin(current, location))
        else:
            raise FormError("The form link redirected too many times.")
    except requests.RequestException as exc:
        raise FormError("Could not reach that form. Check the URL and try again.") from exc
    final = urlparse(current)
    if final.scheme != "https" or final.hostname != "docs.google.com" or "/forms/" not in final.path:
        raise FormError("The link did not resolve to a Google Form.")
    if response.status_code >= 400:
        raise FormError("Google Forms could not open that link (HTTP %s)." % response.status_code)
    html = response.text
    lowered = html.lower()
    if any(term in lowered for term in ("you need permission", "sign in to continue", "sign in with a google account")):
        raise FormError("This form requires Google sign-in and cannot be read publicly.")
    if any(term in lowered for term in ("form is no longer accepting responses", "this form is closed", "not accepting responses")):
        raise FormError("This form is closed and is no longer accepting responses.")
    return current, html


def _extract_js_value(html):
    match = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*", html)
    if not match:
        raise FormError("Could not find the form's public question data. It may require sign-in or use an unsupported form layout.")
    start = match.end()
    while start < len(html) and html[start].isspace():
        start += 1
    if start >= len(html) or html[start] != "[":
        raise FormError("Google Forms returned question data in an unsupported format.")
    depth, in_string, escaped = 0, False, False
    for pos in range(start, len(html)):
        char = html[pos]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start:pos + 1])
                except json.JSONDecodeError as exc:
                    raise FormError("Could not decode the form's public question data.") from exc
    raise FormError("The form's public question data was incomplete.")


def _metadata(data):
    # Google currently places title and description in data[1][0], with a
    # document-title fallback for payload variants.
    try:
        meta = data[1][0]
        title = meta[0] if isinstance(meta[0], str) else "Google Form"
        description = meta[1] if len(meta) > 1 and isinstance(meta[1], str) else ""
        return title, description
    except (IndexError, TypeError):
        return "Google Form", ""


def _is_question(value):
    return (isinstance(value, list) and len(value) >= 4 and isinstance(value[0], str)
            and isinstance(value[2], (int, float)) and isinstance(value[3], (int, float))
            and int(value[3]) in FIELD_TYPES)


def _options(question):
    raw = question[4] if len(question) > 4 else []
    found = []
    if isinstance(raw, list):
        for option in raw:
            if isinstance(option, list) and option and isinstance(option[0], str) and option[0].strip():
                found.append(option[0].strip())
            elif isinstance(option, str) and option.strip():
                found.append(option.strip())
    return found


def _required(question):
    # On current public payloads this is commonly slot 6. Accept boolean
    # values there too, while avoiding guessing from the option list.
    for index in (6, 5, 7):
        if len(question) > index and isinstance(question[index], (bool, int)):
            return bool(question[index])
    return False


def parse_form(url):
    final_url, html = fetch_form(url)
    data = _extract_js_value(html)
    title, description = _metadata(data)
    soup = BeautifulSoup(html, "html.parser")
    if title == "Google Form":
        page_title = soup.title.string.strip() if soup.title and soup.title.string else "Google Form"
        title = page_title.replace(" - Google Forms", "").strip()
    questions, seen = [], set()

    def visit(node):
        if not isinstance(node, list):
            return
        if _is_question(node):
            entry_id = str(int(node[2]))
            if entry_id not in seen:
                seen.add(entry_id)
                field_type = FIELD_TYPES[int(node[3])]
                questions.append({
                    "id": entry_id,
                    "entry": "entry." + entry_id,
                    "title": node[0].strip() or "Untitled question",
                    "type": field_type,
                    "required": _required(node),
                    "options": _options(node),
                })
            return
        for child in node:
            visit(child)

    visit(data)
    if not questions:
        raise FormError("No supported questions were found in this form.")
    return {"title": title, "description": description, "questions": questions, "url": final_url}
