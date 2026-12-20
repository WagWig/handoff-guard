import unittest

from guard.verification import check, handoff


class VerificationTests(unittest.TestCase):
    def test_same_delivery_history_can_have_different_contact_outcomes(self):
        case = handoff()
        self.assertEqual(case["marketing_version"], 5)
        self.assertEqual(case["events"][-1]["version"], 4)
        self.assertEqual(check("HubSpot", "lead")["result"], "mismatch")
        self.assertEqual(check("HubSpot", "customer")["result"], "match")
        self.assertEqual(handoff(), case)

    def test_scopes_are_distinct_and_a_match_never_authorizes_replay(self):
        self.assertEqual(check("Tryton", "converted")["result"], "mismatch")
        self.assertEqual(check("Tryton", "won")["result"], "match")
        for source, state in [("Tryton", "won"), ("HubSpot", "customer")]:
            self.assertEqual(check(source, state)["queue_decision"], "review")
        for source, state in [("Other", "lead"), ("Tryton", "customer"),
                              ("HubSpot", "won"), ("HubSpot", None)]:
            with self.assertRaises(ValueError):
                check(source, state)
