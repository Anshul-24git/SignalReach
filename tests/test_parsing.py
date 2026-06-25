import unittest

from outreach_finder.parsing import normalize_domain, parse_leads


class ParsingTests(unittest.TestCase):
    def test_parse_unstructured_line(self):
        leads = parse_leads("Jane Doe, Head of Talent at Acme AI, https://acme.ai/jobs")
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].person_name, "Jane Doe")
        self.assertEqual(leads[0].domain, "acme.ai")
        self.assertIn("Acme", leads[0].company_name)

    def test_parse_csv(self):
        leads = parse_leads("name,company,website\nJohn Smith,Example Co,example.com\n")
        self.assertEqual(leads[0].first_name, "John")
        self.assertEqual(leads[0].last_name, "Smith")
        self.assertEqual(leads[0].domain, "example.com")

    def test_normalize_email_domain(self):
        self.assertEqual(normalize_domain("person@sub.example.com"), "sub.example.com")


if __name__ == "__main__":
    unittest.main()

