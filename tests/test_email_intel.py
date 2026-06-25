import unittest

from outreach_finder.email_intel import generate_candidates, score_candidate
from outreach_finder.email_intel import DomainSignals
from outreach_finder.parsing import ParsedLead


class EmailIntelTests(unittest.TestCase):
    def test_generate_common_patterns(self):
        lead = ParsedLead(first_name="Jane", last_name="Doe", domain="example.com")
        candidates = generate_candidates(lead, "example.com")
        emails = [email for email, _pattern, _score in candidates]
        self.assertIn("jane.doe@example.com", emails)
        self.assertIn("jdoe@example.com", emails)
        self.assertIn("jane@example.com", emails)

    def test_score_candidate_with_mx(self):
        domain = DomainSignals(
            domain="example.com",
            has_mx=True,
            mx_hosts=["mail.example.com"],
            has_a_record=True,
            dns_status="mx_found",
        )
        result = score_candidate(("jane.doe@example.com", "first.last", 82), domain, "not_checked", {}, False)
        self.assertEqual(result.status, "likely")
        self.assertGreaterEqual(result.score, 90)

    def test_null_mx_scores_invalid(self):
        domain = DomainSignals(
            domain="example.com",
            has_mx=False,
            mx_hosts=[],
            has_a_record=True,
            dns_status="null_mx",
        )
        result = score_candidate(("jane.doe@example.com", "first.last", 82), domain, "not_checked", {}, False)
        self.assertEqual(result.status, "invalid")
        self.assertLess(result.score, 20)


if __name__ == "__main__":
    unittest.main()
