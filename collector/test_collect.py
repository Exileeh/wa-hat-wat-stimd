"""Unit tests for the pure helpers of collect.py (no network).

    python -m unittest discover -s collector
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect  # noqa: E402


class Classify(unittest.TestCase):
    def test_frjemd_wins_over_voting_type(self):
        self.assertEqual(collect.notubiz_classify("Moasje frjemd PVV oer 'Friese vuist'", "motion"), "frjemd")
        self.assertEqual(collect.notubiz_classify("Moasje frjemd FNP oer Stop sintralisaasje", "council_proposal"), "frjemd")
        self.assertEqual(collect.notubiz_classify("10 Moasje Fremd - Underhâld rykswegen", None), "frjemd")

    def test_plain_types(self):
        self.assertEqual(collect.notubiz_classify("Moasje 9 (CDA): Each foar predatoaren", "motion"), "motie")
        self.assertEqual(collect.notubiz_classify("Amendemint 2: Geen spaarpot", "amendment"), "amendement")
        self.assertEqual(collect.notubiz_classify("Untwerp Fryske Oanpak - Finale beslút", "council_proposal"), "besluit")
        self.assertEqual(collect.notubiz_classify("Moasje 3: Moasje frjemd is een woord in de titel", "motion"), "motie")


class Parties(unittest.TestCase):
    def test_van_dijk_and_fvd_merge(self):
        self.assertEqual(collect.party_slug("FVD"), "van-dijk-fvd")
        self.assertEqual(collect.party_slug("Steatelid Van Dijk"), "van-dijk-fvd")
        self.assertEqual(collect.NOTUBIZ_ALIASES["FVD"], "Van Dijk (FvD)")

    def test_kosse_is_pvdd(self):
        self.assertEqual(collect.party_slug("Steatelid Kosse"), "pvdd")

    def test_pdf_mostly_rejected(self):
        self.assertTrue(collect.pdf_mostly_rejected(87, 0))
        self.assertFalse(collect.pdf_mostly_rejected(2, 36))
        self.assertFalse(collect.pdf_mostly_rejected(0, 0))

    def test_other_parties_untouched(self):
        self.assertEqual(collect.party_slug("Steatelid Jonker"), "steatelid-jonker")
        self.assertEqual(collect.party_slug("Partij voor de Dieren"), "pvdd")
        self.assertIsNone(collect.party_slug("Geen partij"))


class ModuleMatching(unittest.TestCase):
    def test_type_matches(self):
        self.assertTrue(collect.module_type_matches("moasje frjemd", "frjemd"))
        self.assertTrue(collect.module_type_matches("moasje", "frjemd"))       # module is inconsistent
        self.assertTrue(collect.module_type_matches("moasje frjemd", "motie"))
        self.assertFalse(collect.module_type_matches("amendemint", "frjemd"))
        self.assertTrue(collect.module_type_matches("amendemint", "amendement"))

    def test_frjemd_prefers_frjemd_records(self):
        plain = {"title": "Moasje 4 (PVV): Friese vuist voor koopkrachtherstel", "type": "moasje", "number": "4"}
        frjemd = {"title": "Moasje frjemd PVV oer 'Friese vuist voor koopkrachtherstel'", "type": "moasje frjemd", "number": ""}
        rec = collect.match_module_item("Moasje frjemd PVV oer 'Friese vuist voor koopkrachtherstel'", "frjemd", [plain, frjemd])
        self.assertIs(rec, frjemd)


class MeetingDetail(unittest.TestCase):
    FIXTURE = {"meeting": {"agenda_items": [
        {"id": 1, "type_data": {"title_prefix": "1", "attributes": [{"id": 1, "value": "Iepening"}]},
         "documents": [], "agenda_items": []},
        {"id": 2, "type_data": {"title_prefix": "2a", "attributes": [{"id": 1, "value": "Frageoerke"}]},
         "documents": [], "agenda_items": []},
        {"id": 3, "type_data": {"title_prefix": None, "attributes": []}, "documents": [], "agenda_items": [
            {"id": 30, "type_data": {"title_prefix": "3", "attributes": [{"id": 1, "value": "Untwerp  Fryske Oanpak"}]},
             "documents": [], "agenda_items": [
                 {"id": 300, "type_data": {}, "documents": [], "agenda_items": []}]},
        ]},
        {"id": 4, "type_data": {"title_prefix": "4", "attributes": [{"id": 1, "value": "Stimming"}]},
         "documents": [{"id": 99, "title": "Útslach stimming 17 juny 2026"}], "agenda_items": []},
    ]}}

    def test_walk(self):
        orig = collect.try_json
        collect.try_json = lambda url: self.FIXTURE
        try:
            doc, titles, by_id = collect.notubiz_meeting_detail(123)
        finally:
            collect.try_json = orig
        self.assertEqual(doc, {"id": 99, "title": "Útslach stimming 17 juny 2026"})
        self.assertEqual(titles, {1: "Iepening", 3: "Untwerp Fryske Oanpak", 4: "Stimming"})
        self.assertEqual(by_id[2], {"nr": "2a", "title": "Frageoerke"})
        self.assertEqual(by_id[30], {"nr": "3", "title": "Untwerp Fryske Oanpak"})
        self.assertNotIn(300, by_id)   # a voting node, not an agenda point
        self.assertNotIn(3, by_id)     # section header without number or title

    def test_agenda_for_number(self):
        by_id = {30: {"nr": "3", "title": "Untwerp"}, 41: {"nr": "10", "title": "Moasje frjemd"}}
        self.assertEqual(collect.agenda_for_number(3, by_id), {"id": 30, "nr": "3", "title": "Untwerp"})
        self.assertEqual(collect.agenda_for_number(10, by_id)["id"], 41)
        self.assertIsNone(collect.agenda_for_number(7, by_id))
        self.assertIsNone(collect.agenda_for_number(None, by_id))


class Relay(unittest.TestCase):
    """The optional NOTUBIZ_RELAY hop must be invisible to the rest of the collector."""

    URL = "https://api.notubiz.nl/events?organisation_id=822&format=json&version=1.21"

    class FakeResponse:
        def __init__(self, body, status=200, content_range=None):
            self.body, self.status = body, status
            self.headers = {"Content-Range": content_range} if content_range else {}

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def capture(self, responses):
        """Swap urlopen for a canned list of responses; collect the Requests it was given."""
        seen = []

        def fake_urlopen(req, timeout=None):
            seen.append(req)
            return responses[len(seen) - 1]

        orig = collect.urllib.request.urlopen
        collect.urllib.request.urlopen = fake_urlopen
        self.addCleanup(lambda: setattr(collect.urllib.request, "urlopen", orig))
        return seen

    def use_relay(self, relay="https://example.vercel.app/api/notubiz", key="s3cret"):
        for name, value in (("RELAY", relay), ("RELAY_KEY", key)):
            orig = getattr(collect, name)
            setattr(collect, name, value)
            self.addCleanup(lambda n=name, v=orig: setattr(collect, n, v))

    def test_without_relay_the_request_is_untouched(self):
        self.use_relay(relay="", key="")
        seen = self.capture([self.FakeResponse(b"{}")])
        self.assertEqual(collect.http(self.URL), "{}")
        self.assertEqual(seen[0].full_url, self.URL)
        self.assertIsNone(seen[0].get_header("X-relay-key"))

    def test_with_relay_the_url_is_wrapped_and_keyed(self):
        self.use_relay()
        seen = self.capture([self.FakeResponse(b"{}")])
        collect.http(self.URL)
        self.assertTrue(seen[0].full_url.startswith("https://example.vercel.app/api/notubiz?u="))
        self.assertIn("%3A%2F%2Fapi.notubiz.nl", seen[0].full_url)   # target is encoded, not merged
        self.assertEqual(seen[0].get_header("X-relay-key"), "s3cret")

    def test_a_chunked_body_is_reassembled(self):
        self.use_relay()
        seen = self.capture([
            self.FakeResponse(b"aaaa", 206, "bytes 0-3/10"),
            self.FakeResponse(b"bbbb", 206, "bytes 4-7/10"),
            self.FakeResponse(b"cc", 206, "bytes 8-9/10"),
        ])
        self.assertEqual(collect.http(self.URL, binary=True), b"aaaabbbbcc")
        self.assertEqual([r.get_header("Range") for r in seen],
                         [None, "bytes=4-", "bytes=8-"])

    def test_an_empty_chunk_raises_instead_of_looping(self):
        self.use_relay()
        self.capture([self.FakeResponse(b"aaaa", 206, "bytes 0-3/10"),
                      self.FakeResponse(b"", 206, "bytes 4-3/10")])
        with self.assertRaises(collect.urllib.error.URLError):
            collect.http(self.URL)


# Markup as the portal serves it since 2026-11-23 (trimmed, whitespace as on the page).
NEW_PORTAL = """
\t\t<ul class="speakers_indexations">
\t\t\t\t<li>
\t\t\t<section id="voting_414070" class="voting" aria-labelledby="voting_title_414070">
\t\t\t\t<p class="voting_title" id="voting_title_414070"><span class="icon-edit">Stemming</span> Untwerp</p>
\t\t\t\t\t\t\t\t\t\t\t\t\t<div class="votes_chart">
\t\t\t\t\t\t<p class="votes_chart_title">Resultaat: aangenomen</p>
\t\t\t\t\t</div>
\t\t\t\t\t\t\t\t<div class="votes_parties">
\t\t\t\t\t\t\t\t\t\t\t\t<div class="votes_list in_favor">
\t\t\t\t\t\t\t\t<p class="votes_list_title">voor</p>
\t\t\t\t\t\t\t<ul>
\t\t\t\t<li>BBB\t\t\t\t\t\t\t\t\t\t\t<ul>
\t\t\t\t\t\t\t\t\t\t\t\t<li><p class="votes_members_title">Leden:</p></li>
\t\t\t\t<li class="in_favor">A. Een</li>
\t\t\t\t<li class="in_favor">B. Twee</li>
\t\t\t\t\t\t\t\t</ul>
\t\t\t\t\t\t\t\t\t\t</li>
\t\t\t\t<li>CDA\t\t\t\t\t\t\t\t\t\t\t<ul>
\t\t\t\t\t\t\t\t\t\t\t\t<li><p class="votes_members_title">Leden:</p></li>
\t\t\t\t<li class="against">C. Drie</li>
\t\t\t\t\t\t\t\t</ul>
\t\t\t\t\t\t\t\t\t\t</li>
\t\t\t\t</ul></div></div></section>
\t\t\t<section id="voting_414071" class="voting">
\t\t\t\t<p class="voting_title">Ynlutsen</p></section>
"""


class PortalLayout(unittest.TestCase):
    def test_current_layout_is_keyed_by_voting_id(self):
        out = collect.notubiz_parse_meeting(NEW_PORTAL)
        self.assertEqual(set(out), {"v414070"})
        self.assertEqual(out["v414070"]["BBB"]["agree"], 2)
        self.assertEqual(out["v414070"]["CDA"]["disagree"], 1)
        self.assertEqual(out["v414070"]["CDA"]["members"], {"C. Drie": "against"})

    def test_old_layout_still_parses(self):
        html = ('<div id="chart_10358705" class="x"></div><ul><li>BBB<ul>'
                '<li class="in_favor">A. Een</li></ul></li></ul>')
        self.assertEqual(collect.notubiz_parse_meeting(html)[10358705]["BBB"]["agree"], 1)

    def test_portal_key_tries_voting_id_first(self):
        v = {"id": 10358705, "type_data": {"voting_id": 414036}}
        self.assertEqual(collect.portal_key(v), ["v414036", 10358705])
        self.assertEqual(collect.portal_key({"id": 7}), [7])


class RolesFallback(unittest.TestCase):
    def test_votes_via_roles(self):
        api_votes = [{"role_id": 1, "vote": "in_favor"}, {"role_id": 2, "vote": "against"},
                     {"role_id": 3, "vote": "in_favor"}, {"role_id": 1, "vote": "absent"}]
        out, unknown = collect.votes_via_roles(api_votes, {"1": "bbb", "2": "cda"}, {"bbb": "BBB"})
        self.assertEqual(out["BBB"]["agree"], 1)
        self.assertEqual(out["cda"]["disagree"], 1)   # no known name: the slug stands in
        self.assertEqual(unknown, 1)

    def test_merge_roles_keeps_earlier_mapping(self):
        learned = {"roles": {"2": "cda"}, "unmapped": [{"role_id": 1}, {"role_id": 9}], "seats": {}}
        merged = collect.merge_roles(learned, {"1": "bbb", "2": "pvda"})
        self.assertEqual(merged["roles"], {"1": "bbb", "2": "cda"})
        self.assertEqual([u["role_id"] for u in merged["unmapped"]], [9])
        self.assertEqual(merged["seats"], {"bbb": 1, "cda": 1})


class Guard(unittest.TestCase):
    def test_big_drop(self):
        self.assertTrue(collect.big_drop(1048, 145))
        self.assertFalse(collect.big_drop(1048, 1040))
        self.assertFalse(collect.big_drop(1048, 0))   # unreachable source: the known issue


class AgendaNumber(unittest.TestCase):
    def test_prefix_with_or_without_dot(self):
        self.assertEqual([collect.agenda_nr(x) for x in ("6", "06", "6.", " 10. ", "6a", "", None)],
                         [6, 6, 6, 10, None, None, None])

    def test_agenda_for_number_with_dot(self):   # numbering of 25 Nov 2026
        by_id = {10587990: {"nr": "6.", "title": "Grûn foar werkenber Fryslân"},
                 10683012: {"nr": "11.", "title": "Stimming"}}
        self.assertEqual(collect.agenda_for_number(6, by_id)["id"], 10587990)
        self.assertIsNone(collect.agenda_for_number(1, by_id))


if __name__ == "__main__":
    unittest.main()
