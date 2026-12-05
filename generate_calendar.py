
import re
import requests
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TEAM_URL = "https://fulltime.thefa.com/displayTeam.html?id=241163241"

RESULTS_URL = (
    "https://fulltime.thefa.com/index.html"
    "?league=4051434"
    "&selectedCompetition=0"
    "&selectedDivision=113697267"
    "&selectedFixtureGroupKey=1_431850056"
    "&selectedSeason=158072627"
)

ALL_FIXTURES_URL = (
    "https://fulltime.thefa.com/fixtures.html"
    "?selectedSeason=158072627"
    "&selectedFixtureGroupAgeGroup=0"
    "&selectedFixtureGroupKey="
    "&selectedDateCode=all"
    "&selectedClub="
    "&selectedTeam=241163241"
    "&selectedRelatedFixtureOption=3"
    "&selectedFixtureDateStatus="
    "&selectedFixtureStatus="
    "&previousSelectedFixtureGroupAgeGroup="
    "&previousSelectedFixtureGroupKey="
    "&previousSelectedClub="
    "&itemsPerPage=25"
)

OUTPUT = Path("docs/knaresborough-town-u18-women.ics")

TEAM_NAMES = [
    "Knaresborough Town U18 Women",
    "Knaresborough Town U18 Girls",
]

TEAM_PAGE_URL = "https://r.jina.ai/" + TEAM_URL
RESULTS_PAGE_URL = "https://r.jina.ai/" + RESULTS_URL
ALL_FIXTURES_PAGE_URL = "https://r.jina.ai/" + ALL_FIXTURES_URL

LONDON_TZ = ZoneInfo("Europe/London")

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0"
}


# Manually confirmed County Cup result.
# This is included first so it takes priority over any
# incomplete or inconsistent result from the source pages.
MANUAL_CUP_RESULTS = [
    {
        "date": "05/12/26",
        "time": "10:00",
        "home": "Knaresborough Town U18 Women",
        "away": "Pontefract Wildcats U17 Whites",
        "home_score": 2,
        "away_score": 0,
        "url": "",
        "location": "Celtic Park",
        "competition": "County FA U18 GIRLS Minor Cup",
    }
]


# Manually confirmed next County Cup fixture.
# Pontefract Collieries are the home side.
# Kick-off time is assumed to be 10:00.
# Venue has not yet been confirmed.
MANUAL_CUP_FIXTURES = [
    {
        "date": "02/01/27",
        "time": "10:00",
        "home": "Pontefract Collieries",
        "away": "Knaresborough Town U18 Women",
        "home_score": None,
        "away_score": None,
        "url": "",
        "location": "",
        "competition": "County FA U18 GIRLS Minor Cup",
    }
]


def clean_name(value):
    value = re.sub(
        r'!\[Image\s*\d*\s*:\s*([^\]]+)\]\([^)]*\)',
        r'\1',
        value,
        flags=re.IGNORECASE
    )
    value = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', value)
    value = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', value)
    value = re.sub(r'https?://\S+', '', value)
    value = re.sub(
        r'\bImage\s*\d*\s*:\s*',
        '',
        value,
        flags=re.IGNORECASE
    )
    value = re.sub(r'\s+', ' ', value)
    return value.strip(" |:-")


def normalise_team_name(name):
    name = clean_name(name)

    if re.search(
        r'Knaresborough Town U18 (Women|Girls)',
        name,
        re.IGNORECASE
    ):
        return "Knaresborough Town U18 Women"

    return name


def result_identity_name(name):
    """
    Identity used for deduplication.
    Original display names are retained in the calendar.

    Fulford appears under two names in the source pages:
      Fulford U18 Girls
      Fulford Football Club U18 Ladies

    Pontefract Wildcats also appears with different age-group
    labels for the same County Cup fixture:
      Pontefract Wildcats U17 Whites
      Pontefract Wildcats U18 Whites

    These are treated as the same opponent for deduplication.
    """
    name = normalise_team_name(name).upper()

    if (
        "FULFORD" in name
        and re.search(r'\bU18\b', name)
    ):
        return "FULFORD U18"

    if (
        "PONTEFRACT WILDCATS" in name
        and "WHITES" in name
    ):
        return "PONTEFRACT WILDCATS WHITES"

    for word in (
        r'\bFC\b',
        r'\bJUNIORS?\b',
        r'\bGIRLS\b',
        r'\bWOMEN\b',
        r'\bLADIES\b',
    ):
        name = re.sub(word, '', name)

    name = re.sub(r'[^A-Z0-9]+', ' ', name)
    name = re.sub(r'\s+', ' ', name)

    return name.strip()


def same_team(home, away):
    """
    Returns True if the home and away names resolve to the same team.
    Uses the same identity normalisation as result deduplication.
    """
    home_identity = result_identity_name(home)
    away_identity = result_identity_name(away)

    return (
        bool(home_identity)
        and bool(away_identity)
        and home_identity == away_identity
    )


def parse_date_time(line):
    match = re.search(
        r'(\d{2}/\d{2}/\d{2,4})\s+(\d{1,2}:\d{2})',
        line
    )

    if not match:
        return None, None

    return match.group(1), match.group(2)


def parse_date_only(line):
    match = re.search(r'(\d{2}/\d{2}/\d{2,4})', line)
    return match.group(1) if match else None


def find_fixture_url(line):
    match = re.search(
        r'https://fulltime\.thefa\.com/'
        r'(?:displayFixture|displayCountyFixture)\.html'
        r'\?id=\d+[^)\s]*',
        line
    )

    return match.group(0) if match else ""


def is_our_team(name):
    return any(
        team.lower() in name.lower()
        for team in TEAM_NAMES
    )


def extract_teams(line):
    image_names = re.findall(
        r'!\[Image\s*\d*\s*:\s*([^\]]+)\]',
        line,
        flags=re.IGNORECASE
    )

    image_names = [
        normalise_team_name(x)
        for x in image_names
    ]

    image_names = [
        x for x in image_names
        if x and x.lower() != "image"
    ]

    if len(image_names) >= 2:
        return image_names[0], image_names[1]

    match = re.search(r'\s+VS\s+', line, flags=re.IGNORECASE)

    if not match:
        match = re.search(r'\s+v\s+', line)

    if match:
        left = line[:match.start()]
        right = line[match.end():]

        date_text, time_text = parse_date_time(line)

        if date_text and time_text:
            date_time = f"{date_text} {time_text}"

            if date_time in left:
                left = left.split(date_time, 1)[1]

        return (
            normalise_team_name(left),
            normalise_team_name(right)
        )

    return "", ""


def parse_results(text):
    results = []

    for line in text.splitlines():
        date_text = parse_date_only(line)

        if not date_text:
            continue

        score_match = re.search(r'(\d+)\s*[-–]\s*(\d+)', line)

        if not score_match:
            continue

        home = ""
        away = ""

        # Do not treat Markdown image links as ordinary links.
        links = re.findall(
            r'(?<!!)\[([^\]]+)\]\(([^)]+)\)',
            line
        )

        score_link_index = None

        for i, (link_text, link_url) in enumerate(links):
            if re.fullmatch(
                r'\d+\s*[-–]\s*\d+'
                r'(?:\s*\(HT\s*\d+[-–]\d+\))?',
                link_text.strip()
            ):
                if (
                    "displayFixture" in link_url
                    or "displayCountyFixture" in link_url
                ):
                    score_link_index = i
                    break

        if score_link_index is not None:
            if score_link_index > 0:
                home = normalise_team_name(
                    links[score_link_index - 1][0]
                )

            if score_link_index + 1 < len(links):
                away = normalise_team_name(
                    links[score_link_index + 1][0]
                )

        # Fallback to image alt text.
        if not home or not away:
            image_names = re.findall(
                r'!\[Image\s*\d*\s*:\s*([^\]]+)\]',
                line,
                flags=re.IGNORECASE
            )

            image_names = [
                normalise_team_name(x)
                for x in image_names
            ]

            image_names = [x for x in image_names if x]

            if len(image_names) >= 2:
                home, away = image_names[:2]

        # Final fallback to table cells.
        if not home or not away:
            cells = [
                clean_name(x)
                for x in line.split("|")
            ]

            cells = [x for x in cells if x]
            score_index = None

            for i, cell in enumerate(cells):
                if re.fullmatch(
                    r'\d+\s*[-–]\s*\d+'
                    r'(?:\s*\(HT\s*\d+[-–]\d+\))?',
                    cell
                ):
                    score_index = i
                    break

            if score_index is not None:
                if score_index > 0:
                    home = normalise_team_name(
                        cells[score_index - 1]
                    )

                if score_index + 1 < len(cells):
                    away = normalise_team_name(
                        cells[score_index + 1]
                    )

        if not home or not away:
            continue

        if not is_our_team(home) and not is_our_team(away):
            continue

        # Reject incorrectly parsed self-versus-self results.
        if same_team(home, away):
            print(
                "Ignoring invalid self-versus-self result:",
                date_text,
                home,
                "v",
                away
            )
            continue

        results.append({
            "date": date_text,
            "time": "10:30",
            "home": normalise_team_name(home),
            "away": normalise_team_name(away),
            "home_score": int(score_match.group(1)),
            "away_score": int(score_match.group(2)),
            "url": find_fixture_url(line),
            "location": "",
            "competition": "",
        })

    return results


def parse_future_fixtures(text):
    """
    Parse future fixtures from the Full-Time all-fixtures table.

    The normal league rows contain team badge image alt text.
    County Cup rows can have an empty away-team badge, so the
    team names must be read from the actual table columns.

    Expected table columns:
      1 Type
      2 Date / Time
      3 Home Team
      4 Home badge
      5 VS
      6 Away badge
      7 Away Team
      8 Venue
      9 Competition
      10 Status / Notes
    """
    fixtures = []

    for line in text.splitlines():
        if "|" not in line:
            continue

        cells = [
            clean_name(cell)
            for cell in line.split("|")
        ]

        # The leading and trailing pipe characters create empty
        # cells at the start and end of the split.
        if len(cells) < 10:
            continue

        date_text, time_text = parse_date_time(line)

        if not date_text or not time_text:
            continue

        if not re.search(r'\bVS\b', line, flags=re.IGNORECASE):
            continue

        # Read the home and away teams from their actual columns.
        # This works even when one of the badge images is missing.
        home = normalise_team_name(cells[3])
        away = normalise_team_name(cells[7])

        if not home or not away:
            continue

        if not is_our_team(home) and not is_our_team(away):
            continue

        # Reject incorrectly parsed self-versus-self fixtures.
        if same_team(home, away):
            print(
                "Ignoring invalid self-versus-self fixture:",
                date_text,
                time_text,
                home,
                "v",
                away
            )
            continue

        fixture_url = find_fixture_url(line)

        row_type = cells[1].upper()
        venue = cells[8]
        competition_cell = cells[9]

        # The County Cup row has a different fixture URL and
        # a CC type marker. Do not mistake a team name repeated
        # in the venue column for an actual venue.
        is_county_cup = (
            row_type.startswith("CC")
            or "displayCountyFixture" in fixture_url
            or "COUNTY" in competition_cell.upper()
        )

        location = ""

        if venue and not is_our_team(venue):
            location = venue

        competition = ""

        if is_county_cup:
            competition = (
                competition_cell
                if competition_cell
                else "County Cup"
            )

        fixtures.append({
            "date": date_text,
            "time": time_text,
            "home": home,
            "away": away,
            "home_score": None,
            "away_score": None,
            "url": fixture_url,
            "location": location,
            "competition": competition,
        })

    return fixtures


def unescape_ics(value):
    value = value.replace(r"\n", "\n").replace(r"\N", "\n")
    value = value.replace(r"\,", ",").replace(r"\;", ";")
    value = value.replace(r"\\", "\\")
    return value


def parse_existing_events():
    """
    Read existing calendar events so that results can be retained
    if they disappear from the source pages.

    Existing fixtures are also read here, but are subsequently
    checked for validity, expiry and whether they have become results.
    """
    if not OUTPUT.exists():
        return []

    text = OUTPUT.read_text(encoding="utf-8")
    events = re.findall(
        r'BEGIN:VEVENT(.*?)END:VEVENT',
        text,
        flags=re.DOTALL
    )

    preserved = []

    for event in events:
        summary_match = re.search(
            r'^SUMMARY:(.*)$',
            event,
            flags=re.MULTILINE
        )

        start_match = re.search(
            r'^DTSTART[^:]*:(\d{8})T(\d{6})',
            event,
            flags=re.MULTILINE
        )

        location_match = re.search(
            r'^LOCATION:(.*)$',
            event,
            flags=re.MULTILINE
        )

        description_match = re.search(
            r'^DESCRIPTION:(.*)$',
            event,
            flags=re.MULTILINE
        )

        if not summary_match or not start_match:
            continue

        summary = unescape_ics(summary_match.group(1).strip())

        try:
            dt = datetime.strptime(
                start_match.group(1) + start_match.group(2),
                "%Y%m%d%H%M%S"
            )
        except ValueError:
            continue

        score_match = re.match(
            r'^(.+?)\s+(\d+)\s*[-–]\s*(\d+)\s+(.+)$',
            summary
        )

        if score_match:
            home = score_match.group(1)
            away = score_match.group(4)
            home_score = int(score_match.group(2))
            away_score = int(score_match.group(3))
        else:
            fixture_match = re.match(
                r'^(.+?)\s+(?:v|VS)\s+(.+)$',
                summary,
                flags=re.IGNORECASE
            )

            if not fixture_match:
                continue

            home = fixture_match.group(1)
            away = fixture_match.group(2)
            home_score = None
            away_score = None

        home = normalise_team_name(home)
        away = normalise_team_name(away)

        if not is_our_team(home) and not is_our_team(away):
            continue

        # Reject any invalid self-versus-self event already in the ICS.
        if same_team(home, away):
            print(
                "Ignoring invalid existing self-versus-self event:",
                dt.strftime("%d/%m/%y %H:%M"),
                home,
                "v",
                away
            )
            continue

        description = (
            unescape_ics(description_match.group(1).strip())
            if description_match else ""
        )

        preserved.append({
            "date": dt.strftime("%d/%m/%y"),
            "time": dt.strftime("%H:%M"),
            "home": home,
            "away": away,
            "home_score": home_score,
            "away_score": away_score,
            "url": "",
            "location": (
                unescape_ics(location_match.group(1).strip())
                if location_match else ""
            ),
            "competition": (
                "County Cup"
                if "County Cup" in description
                else ""
            ),
        })

    return preserved


def validate_source_page(text, label):
    """
    Jina can return a short CAPTCHA/block page with HTTP 200.
    Do not mistake that for a valid page containing no fixtures.

    The all-fixtures page is allowed to be shorter than the other
    pages, provided it contains the expected team and fixture data.
    """
    lowered = text.lower()

    if len(text.strip()) < 500:
        raise RuntimeError(
            f"{label} is only {len(text)} characters; "
            "likely a block/challenge page."
        )

    if "knaresborough" not in lowered:
        raise RuntimeError(
            f"{label} does not contain the expected team name."
        )

    blocked_phrases = (
        "captcha",
        "cloudflare",
        "access denied",
        "just a moment",
        "verify you are human",
        "temporarily blocked",
    )

    found = [
        phrase for phrase in blocked_phrases
        if phrase in lowered
    ]

    if found:
        raise RuntimeError(
            f"{label} appears to be blocked: {', '.join(found)}."
        )

    # A short page may still be a valid, compact fixture table.
    # Require an actual date and a team-versus-team row.
    if len(text.strip()) < 5000:
        has_date = bool(
            re.search(r'\d{2}/\d{2}/\d{2,4}', text)
        )
        has_teams = bool(
            re.search(r'\b(?:VS|v)\b', text, flags=re.IGNORECASE)
        )

        if not (has_date and has_teams):
            raise RuntimeError(
                f"{label} is only {len(text)} characters and "
                "does not contain recognisable fixture rows."
            )


def parse_datetime(date_text, time_text):
    for fmt in ("%d/%m/%y %H:%M", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(
                f"{date_text} {time_text}",
                fmt
            )
        except ValueError:
            pass

    return None


def make_uid(fixture):
    return (
        fixture["date"]
        + "_"
        + fixture["time"]
        + "_"
        + fixture["home"]
        + "_"
        + fixture["away"]
    ).replace(" ", "").replace("/", "").replace(":", "")


def escape_ics(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def fixture_result_key(event):
    """
    Identity for matching a fixture to a result.
    The time is intentionally excluded because result records
    and fixture records can use different default times.
    """
    return (
        event["date"],
        result_identity_name(event["home"]),
        result_identity_name(event["away"])
    )


def deduplicate_results(all_results):
    """
    Deduplicate results by date and team identity.
    If two source pages use slightly different names for the
    same teams, only one result is retained.
    """
    unique_results = {}

    for result in all_results:
        if same_team(result["home"], result["away"]):
            print(
                "Ignoring self-versus-self result:",
                result["date"],
                result["home"],
                "v",
                result["away"]
            )
            continue

        key = fixture_result_key(result)

        # Keep the first version encountered. Manual results are
        # placed first in the combined list and therefore take priority.
        if key not in unique_results:
            unique_results[key] = result

    return list(unique_results.values())


def deduplicate_fixtures(all_fixtures):
    """
    Deduplicate fixtures by date and team identity.

    Kick-off time is excluded from the identity because source
    pages can show different times for the same fixture.

    When a later source record has a Full-Time URL, it is treated
    as the current source record and its kick-off time and team
    display names take precedence over an older saved event.

    Existing manual venue information is retained if the source
    record does not supply a valid venue.
    """
    unique_fixtures = {}

    for fixture in all_fixtures:
        if same_team(fixture["home"], fixture["away"]):
            print(
                "Ignoring invalid self-versus-self fixture:",
                fixture["date"],
                fixture["time"],
                fixture["home"],
                "v",
                fixture["away"]
            )
            continue

        key = fixture_result_key(fixture)

        if key not in unique_fixtures:
            unique_fixtures[key] = fixture

        else:
            existing = unique_fixtures[key]

            # A record with a source URL is more authoritative
            # than an old event read from the existing calendar.
            if fixture.get("url"):
                existing["time"] = fixture["time"]
                existing["home"] = fixture["home"]
                existing["away"] = fixture["away"]
                existing["url"] = fixture["url"]

            if not existing.get("location") and fixture.get("location"):
                existing["location"] = fixture["location"]

            if fixture.get("competition"):
                existing["competition"] = fixture["competition"]

            if not existing.get("url") and fixture.get("url"):
                existing["url"] = fixture["url"]

    return list(unique_fixtures.values())


def is_future_fixture(fixture, now):
    """
    Only retain fixtures whose kick-off is still in the future.
    Uses UK local time rather than the GitHub runner's timezone.
    """
    dt = parse_datetime(
        fixture["date"],
        fixture["time"]
    )

    if not dt:
        return False

    dt = dt.replace(tzinfo=LONDON_TZ)

    return dt >= now


def download_required_page(url, label):
    """
    Download and validate a required source page.
    Failure here stops the run before the existing calendar is overwritten.
    """
    response = requests.get(
        url,
        timeout=60,
        headers=REQUEST_HEADERS
    )

    response.raise_for_status()
    page_text = response.text

    print(f"{label} characters downloaded:", len(page_text))

    validate_source_page(page_text, label)

    return page_text


def download_optional_page(url, label):
    """
    Download an additional source page.

    If it is blocked or unavailable, the other sources can still
    be used. Existing calendar events are retained where appropriate.
    """
    try:
        response = requests.get(
            url,
            timeout=60,
            headers=REQUEST_HEADERS
        )

        response.raise_for_status()
        page_text = response.text

        print(f"{label} characters downloaded:", len(page_text))

        validate_source_page(page_text, label)

        return page_text

    except Exception as error:
        print()
        print(f"WARNING: Could not use {label}.")
        print("Reason:", error)
        print("Continuing with the other validated sources.")

        return None


def diagnose_all_fixtures_page(text):
    """
    Print the raw all-fixtures page content around every occurrence
    of Knaresborough, so we can see how the missing cup fixture
    is represented.
    """
    print()
    print("=" * 70)
    print("ALL-FIXTURES PAGE DIAGNOSTICS")
    print("=" * 70)

    lines = text.splitlines()

    matching_indexes = [
        i for i, line in enumerate(lines)
        if "knaresborough" in line.lower()
    ]

    print("Total lines in page:", len(lines))
    print("Lines containing Knaresborough:", len(matching_indexes))

    if not matching_indexes:
        print("No occurrences of Knaresborough found.")
        return

    printed_indexes = set()

    for match_number, index in enumerate(matching_indexes, start=1):
        print()
        print(f"--- MATCH {match_number} (line {index + 1}) ---")

        start = max(0, index - 2)
        end = min(len(lines), index + 3)

        for line_index in range(start, end):
            if line_index in printed_indexes:
                continue

            print(f"{line_index + 1}: {lines[line_index]}")
            printed_indexes.add(line_index)

    print()
    print("=" * 70)
    print("END ALL-FIXTURES PAGE DIAGNOSTICS")
    print("=" * 70)


# ------------------------------------------------------------
# MAIN PROCESS
# ------------------------------------------------------------

print("Reading existing calendar...")

existing_events = parse_existing_events()

existing_results = [
    event for event in existing_events
    if event["home_score"] is not None
]

existing_fixtures = [
    event for event in existing_events
    if event["home_score"] is None
]

print("Existing results retained:", len(existing_results))
print("Existing future fixtures read:", len(existing_fixtures))


print()
print("Downloading Full-Time team page...")

# The team page is optional.
# Jina can return 401 or another error. If that happens, continue
# with the existing calendar and the other available sources.
text = download_optional_page(
    TEAM_PAGE_URL,
    "Full-Time team page"
)

if text is None:
    print(
        "Team page unavailable; using existing calendar "
        "and any other available sources."
    )
    text = ""


print()
print("Downloading Full-Time results page...")

results_text = download_optional_page(
    RESULTS_PAGE_URL,
    "Full-Time results page"
)


print()
print("Downloading Full-Time all-fixtures page...")

all_fixtures_text = download_optional_page(
    ALL_FIXTURES_PAGE_URL,
    "Full-Time all-fixtures page"
)

if all_fixtures_text:
    diagnose_all_fixtures_page(all_fixtures_text)


print()
print("PARSING RESULTS FROM TEAM PAGE...")

team_page_results = parse_results(text)

print("Team page results found:", len(team_page_results))


results_page_results = []

if results_text:
    print()
    print("PARSING RESULTS FROM RESULTS PAGE...")

    results_page_results = parse_results(results_text)

    print("Results page results found:", len(results_page_results))
else:
    print("Results page unavailable; retaining existing results.")


all_fixtures_page_results = []

if all_fixtures_text:
    print()
    print("PARSING RESULTS FROM ALL-FIXTURES PAGE...")

    all_fixtures_page_results = parse_results(all_fixtures_text)

    print(
        "All-fixtures page results found:",
        len(all_fixtures_page_results)
    )


# Combine results.
# Manual results are deliberately first so that the confirmed
# 2-0 cup result takes priority over any conflicting source record.
all_results = (
    MANUAL_CUP_RESULTS
    + existing_results
    + team_page_results
    + results_page_results
    + all_fixtures_page_results
)

results = deduplicate_results(all_results)


# Parse newly discovered fixtures from the team page.
team_page_fixtures = parse_future_fixtures(text)

print()
print("New future fixtures found on team page:", len(team_page_fixtures))


# Parse additional fixtures from the all-fixtures page.
all_fixtures_page_fixtures = []

if all_fixtures_text:
    all_fixtures_page_fixtures = parse_future_fixtures(
        all_fixtures_text
    )

print(
    "New future fixtures found on all-fixtures page:",
    len(all_fixtures_page_fixtures)
)


# Preserve existing fixtures and combine them with both new sources.
# The manually confirmed January cup fixture is included as a fallback.
all_fixtures = (
    existing_fixtures
    + team_page_fixtures
    + all_fixtures_page_fixtures
    + MANUAL_CUP_FIXTURES
)

fixtures = deduplicate_fixtures(all_fixtures)


# Remove fixtures which have now become results.
result_keys = {
    fixture_result_key(result)
    for result in results
}

fixtures_before_result_filter = len(fixtures)

fixtures = [
    fixture for fixture in fixtures
    if fixture_result_key(fixture) not in result_keys
]

removed_as_results = fixtures_before_result_filter - len(fixtures)

if removed_as_results:
    print(
        "Fixtures removed because results are now available:",
        removed_as_results
    )


# Remove fixtures which have already taken place.
now = datetime.now(LONDON_TZ)

fixtures_before_date_filter = len(fixtures)

fixtures = [
    fixture for fixture in fixtures
    if is_future_fixture(fixture, now)
]

removed_as_expired = fixtures_before_date_filter - len(fixtures)

if removed_as_expired:
    print(
        "Expired fixtures removed:",
        removed_as_expired
    )


# Final safety check: reject any self-versus-self events.
fixtures = [
    fixture for fixture in fixtures
    if not same_team(fixture["home"], fixture["away"])
]

results = [
    result for result in results
    if not same_team(result["home"], result["away"])
]


print()
print("RESULTS FOUND:", len(results))

for result in results:
    print(
        f'{result["date"]} {result["time"]} - '
        f'{result["home"]} '
        f'{result["home_score"]} - {result["away_score"]} '
        f'{result["away"]}'
    )


print()
print("FUTURE FIXTURES FOUND:", len(fixtures))

for fixture in fixtures:
    print(
        f'{fixture["date"]} {fixture["time"]} - '
        f'{fixture["home"]} v {fixture["away"]}'
        + (
            f' | Venue: {fixture["location"]}'
            if fixture.get("location") else ""
        )
        + (
            f' | {fixture["competition"]}'
            if fixture.get("competition") else ""
        )
    )


events = results + fixtures

events.sort(
    key=lambda x: parse_datetime(
        x["date"],
        x["time"]
    ) or datetime.max
)


print()
print("TOTAL CALENDAR EVENTS:", len(events))


# ------------------------------------------------------------
# BUILD ICS
# ------------------------------------------------------------

lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Knaresborough Town U18 Women//Football Calendar//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    "X-WR-CALNAME:Knaresborough Town U18 Women",
    "X-WR-CALDESC:Knaresborough Town U18 Women football fixtures",
    "X-WR-TIMEZONE:Europe/London",
]


for event in events:
    dt = parse_datetime(
        event["date"],
        event["time"]
    )

    if not dt:
        continue

    start = dt.strftime("%Y%m%dT%H%M%S")
    end_text = (
        dt + timedelta(hours=2)
    ).strftime("%Y%m%dT%H%M%S")

    uid = make_uid(event)

    if event["home_score"] is not None:
        summary = (
            f'{event["home"]} '
            f'{event["home_score"]} - {event["away_score"]} '
            f'{event["away"]}'
        )
        description = "Result"
    else:
        summary = f'{event["home"]} v {event["away"]}'

        if event.get("competition"):
            description = f'{event["competition"]} fixture'
        else:
            description = "Upcoming fixture"

    lines.extend([
        "BEGIN:VEVENT",
        f"UID:{escape_ics(uid)}@knaresborough-town-u18-calendar",
        f"DTSTART;TZID=Europe/London:{start}",
        f"DTEND;TZID=Europe/London:{end_text}",
        f"SUMMARY:{escape_ics(summary)}",
        f"DESCRIPTION:{escape_ics(description)}",
    ])

    if event.get("location"):
        lines.append(
            f'LOCATION:{escape_ics(event["location"])}'
        )

    if event.get("url"):
        lines.append(f'URL:{event["url"]}')

    lines.append("END:VEVENT")


lines.append("END:VCALENDAR")


OUTPUT.parent.mkdir(
    parents=True,
    exist_ok=True
)

OUTPUT.write_text(
    "\r\n".join(lines) + "\r\n",
    encoding="utf-8"
)

print()
print("Calendar written to:", OUTPUT)
