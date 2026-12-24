"""Email layouts (DD4): designing them, and the mail a customer then gets.

Real Postgres, the real routes and, for what is sent, a real SMTP server on a
local socket: the thing under test is the message that reaches a mail server
(rule 17b). Only Gotenberg and S3 are stood in for.
"""

from __future__ import annotations

import io
import re
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from PIL import Image

from apps.api.billing.documents import mail as mail_engine
from apps.api.models.audit import AuditEvent
from apps.api.models.company import Company
from apps.api.models.document_design import DocumentLayoutAssignment
from apps.api.models.site_settings import SiteSettings
from apps.api.tasks import email_tasks

from .test_dunning import _late, _send as _remind
from .test_invoices_api import _pay
from .test_quote_email import (  # noqa: F401 — fixtures are used by name
    CUSTOMER_MAIL,
    TYPED_BODY,
    _address,
    _final,
    _send,
    mailserver,
    run_worker,
)
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401

BASE = "/documents/mail"
GERMAN = {"Accept-Language": "de"}


def _png(size=(900, 300), mode="RGB", fmt="PNG") -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, "#2563EB").save(out, format=fmt)
    return out.getvalue()


def _company_logo(world, s3, data: bytes, key="logos/acme.png"):
    s3.put_object(Bucket="filmbill-test", Key=key, Body=data)
    company = world["db"].get(Company, world["company"].id)
    company.logo_s3_key = key
    world["db"].commit()


def _blocks(*extra):
    return [{"id": b["id"], "type": b["type"], "settings": b["settings"]} for b in mail_engine.default_blocks()] + list(extra)


def _make(client, world, name="Our mail", expect=201, **body):
    response = client.post(f"{BASE}/layouts", headers=_h(world), json={"name": name, **body})
    assert response.status_code == expect, response.text
    return response.json()


def _use(client, world, layout_id, doc_type="quote", language=None, expect=200):
    response = client.post(
        f"{BASE}/layouts/{layout_id}/use", headers=_h(world), json={"doc_type": doc_type, "language": language}
    )
    assert response.status_code == expect, response.text
    return response.json()


def _parts(message):
    return [part.get_content_type() for part in message.walk()]


def _html(message) -> str:
    return message.get_body(preferencelist=("html",)).get_content()


def _text(message) -> str:
    return message.get_body(preferencelist=("plain",)).get_content()


def _sent(client, world, mailserver, **over):
    _address(world, world["orf"])
    quote = _final(client, world)
    _send(client, world, quote["id"], **over)
    assert len(mailserver.messages) == 1
    return quote, mailserver.parsed()


# ─── what the customer gets ─────────────────────────────────────────────────


def test_a_quote_is_sent_with_the_chosen_layout_its_logo_inside_the_message(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _company_logo(world, s3, _png())
    layout = _make(pg_client, world, blocks=_blocks(
        {"id": "b", "type": "button", "settings": {"label_de": "Unsere Arbeit", "url": "https://acme.example/reel"}},
        {"id": "t", "type": "text", "settings": {"text_de": "Ihre Nummer: {number}"}},
    ))
    _use(pg_client, world, layout["id"])
    quote, message = _sent(pg_client, world, mailserver)

    assert message.get_content_type() == "multipart/mixed"
    assert _parts(message) == [
        "multipart/mixed", "multipart/alternative", "text/plain",
        "multipart/related", "text/html", "image/png", "application/pdf",
    ]
    html = _html(message)
    image = next(p for p in message.walk() if p.get_content_type() == "image/png")
    assert f'src="cid:{image["Content-ID"].strip("<>")}"' in html
    # 900 px wide was shown at 180 and stored at twice that, for sharp screens.
    assert 'width="180" height="60"' in html
    assert Image.open(io.BytesIO(image.get_content())).size == (360, 120)

    assert quote["number"] in html
    gross = quote["totals"]["gross"]
    german = f"{float(gross):,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    assert f"€ {german}" in html and f"€ {german}" in _text(message)
    assert 'href="https://acme.example/reel"' in html
    assert f"Ihre Nummer: {quote['number']}" in html
    # The words typed in the send window, escaped, in both parts.
    assert "anbei unser Angebot" in html and "&lt;script&gt;" in html and "<script>" not in html
    assert TYPED_BODY in _text(message).replace("\r\n", "\n")
    assert "Unsere Arbeit: https://acme.example/reel" in _text(message)
    # Nothing is fetched from anywhere: the only address is the button's link.
    assert re.findall(r'src="(?!cid:)', html) == []

    event = world["db"].query(AuditEvent).filter(
        AuditEvent.entity_id == uuid.UUID(quote["id"]), AuditEvent.action == "quote.emailed"
    ).one()
    assert event.changes["email_layout"][1] == {"id": layout["id"], "name": "Our mail", "version": 1}


def test_without_a_chosen_layout_the_mail_is_as_it_was(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _make(pg_client, world)  # made, but not used for anything
    _, message = _sent(pg_client, world, mailserver)
    assert _parts(message) == ["multipart/mixed", "multipart/alternative", "text/plain", "text/html", "application/pdf"]
    assert "role=\"presentation\"" not in _html(message)


def test_a_layout_for_english_mails_leaves_a_german_quote_alone(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _use(pg_client, world, _make(pg_client, world)["id"], language="en")
    _, message = _sent(pg_client, world, mailserver)
    assert "role=\"presentation\"" not in _html(message)


def test_a_layout_that_fails_to_render_does_not_stop_the_mail(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _use(pg_client, world, _make(pg_client, world)["id"])
    with patch.object(mail_engine, "render_mail", side_effect=RuntimeError("boom")) as render:
        quote, message = _sent(pg_client, world, mailserver)
    assert render.called
    assert "anbei unser Angebot" in _html(message) and "role=\"presentation\"" not in _html(message)


# ─── designing ──────────────────────────────────────────────────────────────


def test_the_catalog_says_which_blocks_a_mail_cannot_do_without(pg_client, world):
    catalog = pg_client.get(f"{BASE}/catalog", headers=_h(world)).json()
    assert {b["type"] for b in catalog["blocks"] if b["required"]} == {"message", "footer"}
    assert [b["type"] for b in catalog["default_blocks"]] == ["logo", "message", "summary", "footer"]


def test_a_layout_that_would_lose_the_message_or_the_company_details_is_refused(pg_client, world):
    for drop, words in (("message", "no message block"), ("footer", "no company details")):
        response = pg_client.post(
            f"{BASE}/layouts", headers=_h(world),
            json={"name": drop, "blocks": [b for b in _blocks() if b["type"] != drop]},
        )
        assert response.status_code == 422 and words in response.json()["detail"], response.text


def test_a_button_needs_a_label_and_a_web_or_mail_address(pg_client, world):
    for url in ("javascript:alert(1)", "data:text/html,x", "ftp://acme.example", ""):
        button = {"id": "b", "type": "button", "settings": {"label_de": "Los", "url": url}}
        response = pg_client.post(f"{BASE}/layouts", headers=_h(world), json={"name": "x", "blocks": _blocks(button)})
        assert response.status_code == 422 and "no web address" in response.json()["detail"], url
    button = {"id": "b", "type": "button", "settings": {"label_de": "Los", "url": "mailto:office@acme.example"}}
    _make(pg_client, world, blocks=_blocks(button))


def test_a_used_layout_cannot_be_archived_and_says_why_in_german(pg_client, world):
    layout = _make(pg_client, world)
    _use(pg_client, world, layout["id"], doc_type="invoice")
    response = pg_client.post(f"{BASE}/layouts/{layout['id']}/archive", headers={**_h(world), **GERMAN})
    assert response.status_code == 422 and "Rechnungen" in response.json()["detail"], response.text
    plain = pg_client.post(
        f"{BASE}/assignments/standard", headers=_h(world), json={"doc_type": "invoice", "language": None}
    )
    assert plain.json()["assignments"] == []
    assert pg_client.post(f"{BASE}/layouts/{layout['id']}/archive", headers=_h(world)).status_code == 200


def test_email_and_page_choices_do_not_mix(pg_client, world):
    """Both live in one table; the page screen must not see the mail's rows."""
    _use(pg_client, world, _make(pg_client, world)["id"])
    letters = pg_client.get("/documents/letter/assignments", headers=_h(world))
    assert letters.status_code == 200 and letters.json()["assignments"] == []
    mails = pg_client.get(f"{BASE}/assignments", headers=_h(world)).json()["assignments"]
    assert [(a["doc_type"], a["language"]) for a in mails] == [("quote", None)]
    stored = world["db"].query(DocumentLayoutAssignment).one()
    assert stored.doc_type == "email_quote"


def test_the_preview_shows_the_companys_own_logo_text_and_details(pg_client, world, s3):
    # Small enough that it is not resized: only the rewrite turns it into PNG.
    _company_logo(world, s3, _png((300, 100), fmt="WEBP"), key="logos/acme.webp")
    response = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"doc_type": "invoice", "language": "en"})
    assert response.status_code == 200, response.text
    body = response.json()
    # WebP is rewritten as PNG: Outlook does not show it.
    assert "data:image/png;base64," in body["html"] and "cid:" not in body["html"]
    assert body["subject"].startswith("Invoice ")
    assert "Invoice amount" in body["html"] and world["company"].legal_name in body["html"]
    assert "IBAN" in body["html"]
    assert "{" not in body["text"]
    assert body["warnings"] == []


def test_the_preview_shows_an_unfinished_block_as_a_warning(pg_client, world):
    blocks = _blocks(
        {"id": "b", "type": "button", "settings": {"label_de": "Los"}},
        {"id": "t", "type": "text", "settings": {"text_de": "Nur deutsch"}},
    )
    response = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"language": "en", "blocks": blocks})
    assert response.status_code == 200, response.text
    warnings = " ".join(response.json()["warnings"])
    assert "no English label" in warnings and "no English text" in warnings
    german = pg_client.post(
        f"{BASE}/preview", headers={**_h(world), **GERMAN}, json={"language": "en", "blocks": blocks}
    ).json()["warnings"]
    assert any(w.startswith("Die Schaltfläche hat keine englische") for w in german), german
    assert "Nur deutsch" not in response.json()["html"]


def test_a_picture_a_mail_layout_uses_cannot_be_removed(pg_client, world, s3):
    upload = pg_client.post(
        "/documents/assets", headers=_h(world), files={"file": ("a.png", _png((200, 100)), "image/png")}
    )
    assert upload.status_code == 201, upload.text
    asset = upload.json()["id"]
    _make(pg_client, world, blocks=_blocks({"id": "i", "type": "image", "settings": {"asset_id": asset}}))
    response = pg_client.post(f"/documents/assets/{asset}/remove", headers=_h(world))
    assert response.status_code == 422 and "Our mail" in response.json()["detail"], response.text


def test_a_document_with_no_project_and_no_title_does_not_say_zum_projekt_nothing():
    from apps.api.services.quote_service import DEFAULT_TEXTS_BY_TYPE, fill_text

    for texts in DEFAULT_TEXTS_BY_TYPE.values():
        for template in texts.values():
            if "{project_name}" not in template:
                continue
            out = fill_text(template, {"project_name": "", "number": "AN-1"}, ("project_name", "number"))
            assert "{project_name}" not in out
            for dangling in ("Projekt .", "Projekt ,", "about .", "for .", "on we", "for  ", " – \n"):
                assert dangling not in out, (template, out)
            assert not out.rstrip().endswith("–"), out
    named = fill_text(" zum Projekt {project_name}.", {"project_name": "Werbespot"}, ("project_name",))
    assert named == " zum Projekt Werbespot."


# ─── payment reminders ──────────────────────────────────────────────────────


def _part_paid_late_invoice(client, world):
    _address(world, world["orf"])
    invoice = _late(client, world, 25)
    _pay(client, world, invoice["id"], "100.00")
    return invoice


def _german_money(value) -> str:
    return "€ " + f"{value:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def test_a_reminder_with_its_own_layout_shows_what_is_still_open(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    layout = _make(pg_client, world)
    _use(pg_client, world, layout["id"], doc_type="reminder")
    invoice = _part_paid_late_invoice(pg_client, world)
    _remind(pg_client, world, invoice["id"], 1, subject="Erinnerung", body="Bitte zahlen.")

    message = mailserver.parsed()
    html = _html(message)
    gross = Decimal(invoice["totals"]["gross"])
    assert "Offener Betrag" in html and _german_money(gross - 100) in html
    assert _german_money(gross) not in html
    assert "Bitte zahlen." in html and invoice["number"] in html
    assert "application/pdf" in _parts(message)
    event = world["db"].query(AuditEvent).filter(
        AuditEvent.entity_id == uuid.UUID(invoice["id"]), AuditEvent.action == "invoice.emailed"
    ).one()
    assert event.changes["email_layout"][1]["id"] == layout["id"]


def test_the_invoice_layout_does_not_dress_a_reminder(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _use(pg_client, world, _make(pg_client, world)["id"], doc_type="invoice")
    invoice = _part_paid_late_invoice(pg_client, world)
    _remind(pg_client, world, invoice["id"], 1)
    assert "role=\"presentation\"" not in _html(mailserver.parsed())


def test_the_reminder_preview_uses_the_reminders_words(pg_client, world):
    body = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"doc_type": "reminder"}).json()
    assert body["subject"].startswith("Zahlungserinnerung: Rechnung ")
    assert "keinen Zahlungseingang" in body["html"] and "Offener Betrag" in body["html"]
    assert "{" not in body["text"]


# ─── call sheet and crew mails (DD4c) ───────────────────────────────────────


@pytest.mark.parametrize("doc_type,subject,fact", [("crew", "Are you free? ", "Gaffer"), ("call_sheet", "Call sheet ", "Revision")])
def test_the_preview_of_a_call_sheet_and_a_crew_mail_uses_their_own_words(pg_client, world, doc_type, subject, fact):
    blocks = _blocks(
        {"id": "b", "type": "button", "settings": {"label_en": "Answer", "url": "{link}"}},
        {"id": "t", "type": "text", "settings": {"text_en": "Dear {customer_name}"}},
    )
    response = pg_client.post(
        f"{BASE}/preview", headers=_h(world), json={"doc_type": doc_type, "language": "en", "blocks": blocks}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["subject"].startswith(subject) and fact in body["html"]
    # A mail to the crew is not about money: the company's details, without the bank account.
    assert world["company"].legal_name in body["html"] and "IBAN" not in body["html"]
    assert re.search(r'href="[^"]*/c/example"', body["html"])
    # The world has no logo, which is also reported.
    assert [w for w in body["warnings"] if "logo" not in w] == ["A free text block uses {customer_name}, which this kind of email cannot fill in."]
    german = pg_client.post(
        f"{BASE}/preview", headers={**_h(world), **GERMAN}, json={"doc_type": doc_type, "language": "en", "blocks": blocks}
    ).json()["warnings"]
    assert "Ein Textblock verwendet {customer_name}. Diese Art von E-Mail kann das nicht ausfüllen." in german


def test_a_button_to_the_personal_link_is_left_out_of_a_quote_and_the_preview_says_so(pg_client, world):
    blocks = _blocks({"id": "b", "type": "button", "settings": {"label_de": "Antworten", "url": "{link}"}})
    body = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"language": "de", "blocks": blocks}).json()
    assert "Antworten" not in body["html"]
    assert "This kind of email has no personal link, so the button with {link} is left out." in body["warnings"]
    assert _make(pg_client, world, blocks=blocks)["blocks"][-1]["settings"]["url"] == "{link}"


def test_a_layout_used_for_crew_mails_is_stored_apart_and_cannot_be_archived(pg_client, world):
    layout = _make(pg_client, world)
    _use(pg_client, world, layout["id"], doc_type="crew")
    _use(pg_client, world, layout["id"], doc_type="call_sheet")
    rows = world["db"].query(DocumentLayoutAssignment).filter(DocumentLayoutAssignment.company_id == world["company"].id).all()
    assert sorted(r.doc_type for r in rows) == ["email_call_sheet", "email_crew"]
    response = pg_client.post(f"{BASE}/layouts/{layout['id']}/archive", headers=_h(world))
    assert response.status_code == 422, response.text
    assert "crew emails" in response.json()["detail"] and "call sheets" in response.json()["detail"]


# ─── login and account mails (DD4d) ─────────────────────────────────────────


def _code_mail_html() -> str:
    sent = {}
    with patch.object(email_tasks, "_send_email", side_effect=lambda to, subject, html, text=None: sent.update(html=html) or True):
        email_tasks.send_magic_code_email.run("u@example.com", "525169", 10, "login")
    return sent["html"]


@pytest.mark.parametrize("light,button,button_text,code", [
    (None, "#233e7e", "#f2ecda", "#233e7e"),
    ({"accent": "#AA3300"}, "#AA3300", "#ffffff", "#AA3300"),
    # Too pale to read as text on white: the code is dark, the button keeps the colour.
    ({"accent": "#ffee88"}, "#ffee88", "#000000", "#1a1a1a"),
    # Nothing but a colour reaches the style sheet.
    ({"accent": "red;} body{display:none"}, "#233e7e", "#f2ecda", "#233e7e"),
])
def test_the_login_mail_wears_the_brandings_accent_colour(pg_client, world, light, button, button_text, code):
    world["db"].query(SiteSettings).delete()
    world["db"].add(SiteSettings(theme_colors={"light": light} if light else None))
    world["db"].commit()
    html = _code_mail_html()

    def rule(name: str) -> str:
        return re.search(r"\%s \{(.*?)\}" % name, html, flags=re.S).group(1)

    assert f"background-color: {button};" in rule(".button") and f"color: {button_text} !important;" in rule(".button")
    assert f"color: {code};" in rule(".code")
    assert "#4F46E5" not in html and "display:none" not in html and "525169" in html
