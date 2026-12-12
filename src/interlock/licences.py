"""Attribution each source asks for. Exports include the statements for the sources used.

None of these licences covers personal data: the Open Parliament Licence v3.0 and the
Open Government Licence v3.0 both exclude it. Processing names of real people relies on a
UK GDPR lawful basis (legitimate interests, or the journalism and research exemptions),
recorded in a DPIA before any hosted or shared use.
"""

from __future__ import annotations

# source name -> (attribution statement, licence link, checked)
ATTRIBUTION: dict[str, tuple[str, str, str]] = {
    "wikidata": (
        "Includes data from Wikidata, available under CC0 1.0 (no attribution required).",
        "https://creativecommons.org/publicdomain/zero/1.0/",
        "Wikidata:Licensing, checked 11 December 2026",
    ),
    "companies-house": (
        "Contains Companies House data, © Crown copyright. Reuse licence to be confirmed.",
        "https://developer.company-information.service.gov.uk/",
        "licence not named on the pages read, 11 December 2026",
    ),
    "charity-commission": (
        "Contains public sector information licensed under the Open Government Licence v3.0. "
        "Source: Charity Commission for England and Wales.",
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
        "Developer Hub terms v1.0, checked 11 December 2026",
    ),
    "electoral-commission": (
        "Contains data from the Electoral Commission's register of donations, from an export "
        "made by the user. Reuse licence to be confirmed.",
        "https://search.electoralcommission.org.uk/",
        "no licence statement found on the search site by the user, 11 December 2026",
    ),
    "parliament": (
        "Contains Parliamentary information licensed under the Open Parliament Licence v3.0.",
        "https://www.parliament.uk/site-information/copyright-parliament/open-parliament-licence/",
        "licence text read by the user, 11 December 2026",
    ),
    "wikipedia": (
        "Includes text from English Wikipedia, available under CC BY-SA 4.0. "
        "Each summary links to its article; share-alike applies to anything built from the text.",
        "https://creativecommons.org/licenses/by-sa/4.0/",
        "Wikipedia's API rightsinfo, checked 12 December 2026",
    ),
}

PERSONAL_DATA_NOTE = (
    "These licences do not cover personal data. Names and roles of living people are "
    "processed under UK GDPR (legitimate interests, or the journalism and research "
    "exemptions), not under these licences. Check before sharing this export."
)


def attribution_text(sources: set[str]) -> str:
    lines = ["Attribution", "===========", ""]
    for name in sorted(sources):
        statement, link, checked = ATTRIBUTION.get(
            name, (f"Data from {name}: licence not recorded.", "", "not checked"))
        lines += [f"{name}: {statement}"]
        if link:
            lines += [f"  Licence: {link}"]
        lines += [f"  ({checked})", ""]
    lines += [PERSONAL_DATA_NOTE, ""]
    return "\n".join(lines)
