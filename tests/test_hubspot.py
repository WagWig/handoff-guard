"""Exercise the HubSpot boundary without a live credential or network access."""

from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPException
from io import BytesIO, StringIO
import json
import os
import unittest
from unittest.mock import call, patch

from guard.hubspot import HubSpotError, main, read_stage


ACCOUNT = {"accountType": "DEVELOPER_TEST", "portalId": 24680}
EMAIL = "hg-009@example.invalid"
TOKEN = "test-credential"


def response(data, status=200):
    body = BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    body.status = status
    return body


def contact(stage="customer", email=EMAIL):
    return {"archived": False, "properties": {"email": email, "lifecyclestage": stage}}


class HubSpotTests(unittest.TestCase):
    def setUp(self):
        https = patch("guard.hubspot.HTTPSConnection", autospec=True)
        self.connect = https.start()
        self.addCleanup(https.stop)
        self.conn = self.connect.return_value

    def test_only_the_fixed_contact_is_read_after_account_validation(self):
        headers = {"Authorization": f"Bearer {TOKEN}"}
        for stage in ("lead", "opportunity", "customer"):
            with self.subTest(stage=stage):
                self.connect.reset_mock()
                self.conn.getresponse.side_effect = [response(ACCOUNT), response(contact(stage))]
                self.assertEqual(read_stage(24680, TOKEN), stage)
                self.assertEqual(self.connect.call_args_list, [call("api.hubapi.com", timeout=8)] * 2)
                self.assertEqual(self.conn.request.call_args_list, [
                    call("GET", "/account-info/v3/details", headers=headers),
                    call("GET", "/crm/objects/2026-09/contacts/hg-009%40example.invalid"
                         "?idProperty=email&properties=email,lifecyclestage&archived=false",
                         headers=headers),
                ])
                self.assertEqual(self.conn.close.call_count, 2)

    def test_bad_local_inputs_never_connect(self):
        for portal_id in (True, "24680", 0, -1, 24680.0):
            with self.assertRaises(HubSpotError):
                read_stage(portal_id, TOKEN)
        for token in (None, "", " ", "line\r\nbreak", "é"):
            with self.assertRaises(HubSpotError):
                read_stage(24680, token)
        self.connect.assert_not_called()

    def test_wrong_account_never_reaches_contacts(self):
        for account in (
            {}, {**ACCOUNT, "portalId": "24680"}, {**ACCOUNT, "portalId": 24681},
            {**ACCOUNT, "accountType": "STANDARD"}, {**ACCOUNT, "accountType": "SANDBOX"},
            {**ACCOUNT, "accountType": "APP_DEVELOPER"}, {"portalId": 24680},
        ):
            with self.subTest(account=account):
                self.conn.reset_mock()
                self.conn.getresponse.side_effect = [response(account)]
                with self.assertRaises(HubSpotError):
                    read_stage(24680, TOKEN)
                self.assertEqual(self.conn.request.call_count, 1)

    def test_unknown_state_is_never_inferred(self):
        for record in (
            {}, {"properties": contact()["properties"]}, {**contact(), "archived": True},
            {**contact(), "archived": 0}, contact(email="wrong@example.invalid"),
            contact("prospect"), contact(None), contact([]), contact("Customer"),
            {"archived": False, "properties": {"email": EMAIL}},
        ):
            with self.subTest(record=record):
                self.conn.getresponse.side_effect = [response(ACCOUNT), response(record)]
                with self.assertRaises(HubSpotError):
                    read_stage(24680, TOKEN)

    def test_remote_failures_are_redacted_and_redirects_are_not_followed(self):
        for failure in (
            *(response(TOKEN, status) for status in (301, 401, 403, 404, 429, 503)),
            response(b"not JSON"), response(b"x" * 65537), response([]),
            TimeoutError(TOKEN), HTTPException(TOKEN),
        ):
            self.conn.reset_mock()
            self.conn.getresponse.side_effect = [response(ACCOUNT), failure]
            with self.assertRaises(HubSpotError) as caught:
                read_stage(24680, TOKEN)
            self.assertNotIn(TOKEN, str(caught.exception))
            self.assertEqual(self.conn.request.call_count, 2)
            self.assertEqual(self.conn.close.call_count, 2)

    @patch("sys.argv", ["guard.hubspot", "--portal-id", "24680"])
    @patch.dict(os.environ, {"HANDOFF_HUBSPOT_TOKEN": TOKEN})
    def test_cli_outputs_only_the_shared_verdict(self):
        from guard.verification import check

        self.conn.getresponse.side_effect = [response(ACCOUNT), response(contact("lead"))]
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(), 0)
        self.assertEqual(json.loads(out.getvalue()), check("HubSpot", "lead"))
        self.assertEqual(err.getvalue(), "")
        for value in (TOKEN, EMAIL, "24680"):
            self.assertNotIn(value, out.getvalue())

    @patch("sys.argv", ["guard.hubspot", "--portal-id", "24680"])
    @patch.dict(os.environ, {}, clear=True)
    def test_cli_prompts_and_exits_on_unauthorized_account(self):
        self.conn.getresponse.side_effect = [response(TOKEN, 403)]
        with (patch("guard.hubspot.getpass", return_value=TOKEN) as prompt,
              redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err):
            self.assertEqual(main(), 1)
        prompt.assert_called_once()
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Access denied", err.getvalue())
        self.assertNotIn(TOKEN, err.getvalue())
