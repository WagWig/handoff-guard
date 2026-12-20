from io import BytesIO
import json
import unittest
from unittest.mock import patch

from guard.local_model import LocalModel, ModelError


class LocalModelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        http = patch("guard.local_model.HTTPConnection")
        self.factory = http.start()
        self.addCleanup(http.stop)
        self.connection = self.factory.return_value
        self.model = LocalModel()
        self.choices = ["read_crm_evidence", "inspect_delivery:HubSpot"]

    def respond(self, message, finish="stop", status=200):
        doc = {"choices": [{"finish_reason": finish, "message": {"content": message}}]}
        response = BytesIO(json.dumps(doc).encode())
        response.status = status
        self.connection.getresponse.return_value = response

    async def test_only_loopback_and_enum_choices(self):
        self.respond('{"choice":"read_crm_evidence"}')
        selection = await self.model.choose("Inspect the opportunity.", self.choices)
        self.assertEqual(selection, self.choices[0])
        self.factory.assert_called_once_with("127.0.0.1", 8941, timeout=35)
        call = self.connection.request.call_args
        self.assertEqual(call.args, ("POST", "/v1/chat/completions"))
        doc = json.loads(call.kwargs["body"])
        schema = doc["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["choice"]["enum"], self.choices)
        self.assertFalse(schema["additionalProperties"])
        self.connection.close.assert_called_once()

    async def test_redirect_timeout_truncation_and_invented_tool_are_errors(self):
        for text, stop, status in [
            ('{"choice":"approve"}', "stop", 200),
            ('{"choice":"read_crm_evidence","other":"text"}', "stop", 200),
            ('{"choice":"read_crm_evidence"}', "length", 200),
            ('{"choice":"read_crm_evidence"}', "stop", 302),
            ("invalid", "stop", 200), ("x" * 66000, "stop", 200),
        ]:
            self.respond(text, stop, status)
            with self.assertRaises(ModelError):
                await self.model.choose("Inspect.", self.choices)
        self.connection.request.side_effect = TimeoutError("server details")
        with self.assertRaisesRegex(ModelError, "unavailable"):
            await self.model.choose("Inspect.", self.choices)
