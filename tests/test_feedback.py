"""Tests for the Feedback page (/feedback), validation, SQLite persistence, and frontend script."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from ridecompare import create_app
from ridecompare.config import TestingConfig


def _build_temp_config(db_path: str):
    class TempFeedbackConfig(TestingConfig):
        DATABASE_PATH = db_path

    return TempFeedbackConfig


class FeedbackPersistenceAndApiTestCase(unittest.TestCase):
    """Verify Feedback UI rendering, validation, sanitization, and SQLite persistence."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "feedback_test.db")
        self.app = create_app(_build_temp_config(self.db_path))
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_feedback_page_and_all_routes_return_200(self) -> None:
        for path in ("/", "/analytics", "/history", "/research", "/about", "/terms", "/feedback"):
            with self.subTest(path=path):
                resp = self.client.get(path)
                self.assertEqual(resp.status_code, 200)
                html = resp.get_data(as_text=True)
                self.assertIn("/feedback", html)
                self.assertIn("/terms", html)
                self.assertIn("2026 RideCompare. All rights reserved.", html)

        fb_html = self.client.get("/feedback").get_data(as_text=True)
        self.assertIn(">Feedback</h1>", fb_html)
        self.assertIn("Tell us how we can make RideCompare faster, smarter, and more helpful.", fb_html)
        for opt in ("General", "Suggestion", "Bug", "Praise"):
            self.assertIn(opt, fb_html)
        self.assertIn("Submit Feedback", fb_html)

    def test_submit_feedback_persists_sanitized_records_across_categories(self) -> None:
        cases = [
            ("  Ananya   Sharma ", "Ananya@Example.COM ", "General", "Very clean route overview."),
            ("Rohan Verma", "rohan@example.in", "suggestion", "Add saved corridor comparison shortcuts.\x00"),
            ("Meera Nair", "meera.nair@domain.org", "BUG", "Map pin label clipped on mobile."),
            ("Kabir Rao", "kabir@domain.co.in", "Praise", "Offline demo mode worked smoothly at the science fair."),
        ]
        for idx, (name, email, cat, msg) in enumerate(cases, start=1):
            resp = self.client.post(
                "/api/feedback",
                json={"name": name, "email": email, "category": cat, "message": msg},
            )
            self.assertEqual(resp.status_code, 201)
            payload = resp.get_json()
            self.assertEqual(payload["status"], "success")
            self.assertEqual(payload["feedback_id"], idx)
            self.assertEqual(payload["feedback"]["category"], cat.lower())

        # Verify persisted rows survive app restart
        restarted_app = create_app(_build_temp_config(self.db_path))
        rows = restarted_app.extensions["feedback_service"].list_recent_feedback()
        self.assertEqual(len(rows), 4)
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id[1]["name"], "Ananya Sharma")
        self.assertEqual(by_id[1]["email"], "ananya@example.com")
        self.assertEqual(by_id[2]["message"], "Add saved corridor comparison shortcuts.")

    def test_invalid_feedback_submissions_rejected_without_saving(self) -> None:
        bad_payloads = [
            {},
            {"name": "A", "email": "user@example.com", "category": "general", "message": "Valid length message"},
            {"name": "Valid User", "email": "not-an-email", "category": "general", "message": "Valid length message"},
            {"name": "Valid User", "email": "bad\n@example.com", "category": "general", "message": "Valid message"},
            {"name": "Valid User", "email": "user@example.com", "category": "complaint", "message": "Valid message"},
            {"name": "Valid User", "email": "user@example.com", "category": "bug", "message": "Hi"},
            {"name": "Valid User", "email": "user@example.com", "category": "praise", "message": "x" * 2001},
        ]
        for bad in bad_payloads:
            resp = self.client.post("/api/feedback", json=bad)
            self.assertEqual(resp.status_code, 400, msg=f"Should reject {bad}")
            self.assertEqual(resp.get_json()["status"], "error")

        non_json = self.client.post("/api/feedback", data="not json", content_type="text/plain")
        self.assertEqual(non_json.status_code, 400)

        rows = self.app.extensions["feedback_service"].list_recent_feedback()
        self.assertEqual(len(rows), 0)

    def test_frontend_app_js_feedback_form_validation_and_submit(self) -> None:
        js_path = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"
        node_script = f"""
const vm = require('vm');
const fs = require('fs');
const code = fs.readFileSync({str(js_path)!r}, 'utf8');

function makeEl(id, extra = {{}}) {{
  const listeners = {{}};
  return Object.assign({{
    id, value: '', textContent: '', hidden: false, disabled: false, className: '',
    addEventListener(evt, fn) {{ (listeners[evt] ||= []).push(fn); }},
    dispatchEvent(evt) {{
      (listeners[evt.type] || []).forEach(fn => fn(evt));
    }},
    focus() {{}},
  }}, extra);
}}

const elements = {{
  'feedback-form': Object.assign(makeEl('feedback-form'), {{
    reset() {{
      elements['feedback-name'].value = '';
      elements['feedback-email'].value = '';
      elements['feedback-category'].value = 'general';
      elements['feedback-message'].value = '';
    }},
  }}),
  'feedback-name': makeEl('feedback-name'),
  'feedback-email': makeEl('feedback-email'),
  'feedback-category': makeEl('feedback-category', {{ value: 'general' }}),
  'feedback-message': makeEl('feedback-message'),
  'feedback-char-count': makeEl('feedback-char-count'),
  'feedback-form-status': makeEl('feedback-form-status', {{ hidden: true }}),
  'feedback-submit-btn': makeEl('feedback-submit-btn'),
  'feedback-submit-label': makeEl('feedback-submit-label', {{ textContent: 'Submit Feedback' }}),
}};

const posted = [];
const sandbox = {{
  console, setTimeout, clearTimeout, URLSearchParams,
  window: {{ RIDECOMPARE_MAP_CONFIG: {{}}, addEventListener() {{}} }},
  document: {{
    readyState: 'complete',
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
  fetch: async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 10 }}) }};
    if (url === '/api/feedback' && opts && opts.method === 'POST') {{
      posted.push(JSON.parse(opts.body));
      return {{
        ok: true,
        status: 201,
        json: async () => ({{ status: 'success', message: 'Thank you for your feedback! Your submission has been saved.' }}),
      }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};

vm.runInNewContext(code, sandbox);

(async () => {{
  // 1. Invalid email stops before fetch
  elements['feedback-name'].value = 'Aarav';
  elements['feedback-email'].value = 'invalid-email';
  elements['feedback-message'].value = 'Great tool';
  elements['feedback-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 20));
  if (posted.length !== 0) throw new Error('Should not POST invalid email');
  if (!elements['feedback-form-status'].className.includes('alert-error')) throw new Error('Expected alert-error');

  // 2. Valid submission sends POST /api/feedback and resets form
  elements['feedback-email'].value = 'aarav@example.com';
  elements['feedback-category'].value = 'suggestion';
  elements['feedback-message'].value = 'Would love more corridor examples.';
  elements['feedback-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 30));
  if (posted.length !== 1) throw new Error('Expected 1 POST /api/feedback');
  if (posted[0].category !== 'suggestion') throw new Error('Category mismatch');
  if (!elements['feedback-form-status'].className.includes('alert-success')) throw new Error('Expected alert-success');
  if (elements['feedback-message'].value !== '') throw new Error('Form should reset on success');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)


if __name__ == "__main__":
    unittest.main()
