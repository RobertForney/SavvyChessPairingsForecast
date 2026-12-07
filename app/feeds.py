"""Reviewable standings refreshes independent of a tournament or publisher layout.

Published row numbers resolve that snapshot's opponent references only. They
never replace the application's stable identities or the director's seeds.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import csv
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

from .importers import ImportError, normalize_tournament, parse_bytes
from .pairing import POINTS, PLAYED_RESULTS
from .sources import MAX_BYTES, fetch_source
from .validation import validate_tournament


def snapshot_hash(tournament):
    """An optimistic-concurrency fingerprint of the current reviewed workspace."""
    return hashlib.sha256(json.dumps(tournament, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def _name(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())


def _header(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.title = ""
        self.heading = ""
        self._title = False
        self._heading = None
        self._table = None
        self._row = None
        self._cell = None
        self._depth = 0
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if self._skip:
            if tag not in {"br", "img", "hr", "input", "meta", "link", "wbr"}:
                self._skip += 1
            return
        hidden = tag in {"script", "style", "noscript"} or "hidden" in values or values.get("aria-hidden") == "true"
        hidden |= bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", values.get("style", ""), re.I))
        if hidden:
            self._skip = 1
            return
        if tag == "title": self._title = True
        if tag in {"h1", "h2", "h3", "caption"}: self._heading = []
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self._table = {"label": self.heading, "rows": []}
        if self._depth != 1:
            return
        if tag == "tr": self._row = []
        if tag in {"td", "th"}: self._cell = {"parts": [], "links": []}
        if tag == "a" and self._cell is not None and values.get("href"):
            self._cell["links"].append(values["href"])

    def handle_endtag(self, tag):
        if self._skip:
            self._skip -= 1
            return
        if tag == "title": self._title = False
        if tag in {"h1", "h2", "h3", "caption"} and self._heading is not None:
            self.heading = " ".join(self._heading).strip()
            self._heading = None
            if tag == "caption" and self._table is not None:
                self._table["label"] = self.heading
        if self._depth == 1:
            if tag in {"td", "th"} and self._cell is not None:
                self._cell["text"] = " ".join(self._cell.pop("parts")).strip()
                if self._row is not None: self._row.append(self._cell)
                self._cell = None
            if tag == "tr" and self._row is not None:
                self._table["rows"].append(self._row)
                self._row = None
        if tag == "table":
            if self._depth == 1 and self._table is not None:
                self.tables.append(self._table)
                self._table = None
            self._depth = max(0, self._depth - 1)

    def handle_data(self, data):
        if self._skip: return
        if self._title: self.title += data
        if self._heading is not None and data.strip(): self._heading.append(data.strip())
        if self._cell is not None and data.strip(): self._cell["parts"].append(data.strip())


_ALIASES = {
    "name": {"name", "player", "playername", "participant"},
    "id": {"id", "no", "nr", "number", "rank", "pair", "pairno", "pairingno", "startno"},
    "rating": {"rating", "elo", "rtg", "rtng", "r", "prerating", "preeventrating"},
    "score": {"score", "pts", "points", "total"},
    "usChessId": {"uschessid", "uscfid", "uscf", "memberid"},
    "fideId": {"fideid", "fide"},
    "pairingNumber": {"pairingnumber", "initialpairingnumber", "startingnumber", "tpn", "seed"},
    "section": {"section", "group", "category", "eventsection"},
    "schedule": {"schedule", "playschedule", "tournamentschedule"},
    "scheduledByes": {"requestedbyes", "scheduledbyes", "byerounds", "requestedbyerounds", "byes"},
}


def _columns(row, provider=None):
    headers = [_header(cell["text"]) for cell in row]
    fields = {field: next((i for i, value in enumerate(headers) if value in aliases), None)
              for field, aliases in _ALIASES.items()}
    # An empty "#" header is common, but an unnamed column is not assumed a rank.
    for i, cell in enumerate(row):
        if cell["text"].strip() == "#": fields["id"] = i
        # ChessRoster explicitly labels federation membership as ID#. In an
        # unrelated table the same label remains only a snapshot identifier.
        if provider == "chessroster" and re.sub(r"\s", "", cell["text"]).casefold() == "id#":
            fields["usChessId"] = i
            if fields["id"] == i: fields["id"] = None
    rounds = [(int(match.group(1)), i) for i, value in enumerate(headers)
              if (match := re.fullmatch(r"(?:r|rd|round)(\d+)", value))]
    return fields, rounds


def _requested_byes(text, provider=None):
    """Parse requested rounds, with optional explicit point-value groups."""
    text = str(text).strip()
    if not text or text.casefold() in {"-", "none", "no"}: return []
    labels = list(re.finditer(r"(0(?:\.5)?|\.5|1(?:\.0)?|½)\s*(?:pts?|points?)\s*:", text, re.I))
    groups, start, points = [], 0, .5
    for label in labels:
        groups.append((text[start:label.start()], points))
        points = .5 if label.group(1) == "½" else float(label.group(1))
        start = label.end()
    groups.append((text[start:], points))
    byes = {}
    for group_index, (rounds, points) in enumerate(groups):
        rounds = rounds.strip().strip(",;").strip()
        if not rounds:
            if labels and group_index:
                raise ImportError("A requested-bye points label needs at least one round.")
            continue
        round_pattern = r"\d+[zZ]?" if provider == "chessroster" else r"\d+"
        if not re.fullmatch(round_pattern + r"(?:\s*[,;]\s*" + round_pattern + r")*", rounds):
            raise ImportError(f"Unrecognized requested-bye notation {text!r}; provide round numbers and optional 0pt:, 0.5pt: or 1pt: groups.")
        for value in re.split(r"\s*[,;]\s*", rounds):
            zero_suffix = value[-1:].casefold() == "z"
            rnd = int(value[:-1] if zero_suffix else value)
            if not 1 <= rnd <= 99 or rnd in byes:
                raise ImportError("Requested byes need unique rounds between 1 and 99.")
            byes[rnd] = 0 if zero_suffix else points
    return [{"round": rnd, "points": value} for rnd, value in sorted(byes.items())]


def _schedule_family(values):
    """Recognize schedule variants of one section, never unrelated sections."""
    families = []
    for value in values:
        match = re.fullmatch(r"(.+?)\s+(\d+)\s*[-–]?\s*day(?:\s+schedule)?", value, re.I)
        if not match or int(match.group(2)) < 1: return None
        families.append(match.group(1).strip())
    return families[0] if families and len({_name(value) for value in families}) == 1 else None


def _round(text, rnd):
    token = " ".join(str(text).strip().split())
    if not token or token in {"-", "--", "—"}: return None
    upper = token.upper()
    special = {"B": "BYE", "BYE": "BYE", "H": "HBYE", "HBYE": "HBYE",
               "U": "ZERO", "ZERO": "ZERO", "UNPLAYED": "UNPLAYED"}
    if upper in special:
        result = special[upper]
        return {"round": rnd, "opponentId": None, "result": result, "played": False,
                "color": None, "sourceCode": token, **({"availabilityUnknown": True} if upper == "U" else {})}
    if "⚪" in token and "⚫" in token:
        raise ImportError(f"Conflicting colors in round {rnd} token {token!r}.")
    color = "W" if "⚪" in token else "B" if "⚫" in token else None
    cleaned = token.replace("⚪", "").replace("⚫", "").replace("\ufe0f", "").strip()
    match = re.fullmatch(r"([WDLXF])\s*(\d+)(?:\s*\(?([wb])\)?)?", cleaned, re.I)
    if match:
        code, opponent, suffix = match.groups()
        result = {"X": "FORFEIT_WIN", "F": "FORFEIT_LOSS"}.get(code.upper(), code.upper())
        if suffix:
            if color and color != suffix.upper(): raise ImportError(f"Conflicting colors in round {rnd} token {token!r}.")
            color = suffix.upper()
    else:
        match = re.fullmatch(r"(\d+)\s*([wb])\s*(1(?:\.0)?|0(?:\.0)?|(?:0?\.5)|½|=|\+|-)", cleaned, re.I)
        if match:
            opponent, suffix, code = match.groups()
            color = suffix.upper()
            result = {"1": "W", "1.0": "W", "0": "L", "0.0": "L", ".5": "D", "0.5": "D", "½": "D", "=": "D", "+": "FORFEIT_WIN", "-": "FORFEIT_LOSS"}[code]
        elif cleaned in {"1", "1.0", "0", "0.0", "0.5", ".5", "½", "="}:
            opponent = None
            result = "W" if cleaned in {"1", "1.0"} else "L" if cleaned in {"0", "0.0"} else "D"
        else:
            raise ImportError(f"Unrecognized round {rnd} token {token!r}. Supply a CSV/TRF export with opponent and color history.")
    played = result in PLAYED_RESULTS
    return {"round": rnd, "opponentId": opponent, "result": result, "played": played,
            "color": color if played else None, "sourceCode": token}


def _tabular(rows, filename, title="", section=None, source_url=None, *, registration=False, provider=None):
    header_index = None
    for i, row in enumerate(rows[:15]):
        fields, rounds = _columns(row, provider)
        if fields["name"] is not None:
            header_index = i
            break
    if header_index is None:
        raise ImportError("No recognizable player/name header was found in this standings table.")
    section_values = {}
    schedule_family = None
    if fields["section"] is not None:
        for row in rows[header_index + 1:]:
            if fields["name"] >= len(row) or not row[fields["name"]]["text"].strip(): continue
            if _header(row[fields["name"]]["text"]) in _ALIASES["name"]: continue
            value = row[fields["section"]]["text"].strip() if fields["section"] < len(row) else ""
            if not value:
                raise ImportError("A named player has no section in the published section column. Review the section before import.")
            section_values[_name(value)] = value
        schedule_family = _schedule_family(list(section_values.values())) if registration else None
        keep_schedule_variants = schedule_family and (not section or _name(section) == _name(schedule_family))
        if section and _name(section) not in section_values and not keep_schedule_variants:
            raise ImportError("The selected section was not found. Available sections: " + "; ".join(section_values.values()))
        if not section and len(section_values) > 1 and not keep_schedule_variants:
            raise ImportError("Choose one section before importing. Available sections: " + "; ".join(section_values.values()))
        if not section and section_values:
            section = schedule_family if keep_schedule_variants else next(iter(section_values.values()))
    else:
        keep_schedule_variants = False
    players = []
    for index, row in enumerate(rows[header_index + 1:], 1):
        def get(field):
            column = fields[field]
            return row[column]["text"].strip() if column is not None and column < len(row) else ""
        name = get("name")
        if not name or _header(name) in _ALIASES["name"]: continue
        if len(row) <= fields["name"]: continue
        if fields["section"] is not None and section and not keep_schedule_variants and _name(get("section")) != _name(section): continue
        identifier = get("id") or str(index)
        if not re.fullmatch(r"\S+", identifier):
            # State/flag decorations after a table row number are not identities.
            first = identifier.split()[0]
            if first.isdecimal(): identifier = first
            else: raise ImportError("A standings row number has an ambiguous layout.")
        player = {"id": identifier, "name": name, "rating": 0, "results": [], "sourceId": identifier}
        if get("schedule"):
            player["schedule"] = get("schedule")
        elif registration and get("section") and schedule_family:
            player["schedule"] = get("section")
        bye_column = fields["scheduledByes"]
        ambiguous_byes = bye_column is not None and _header(rows[header_index][bye_column]["text"]) == "byes"
        if bye_column is not None and (registration or not ambiguous_byes):
            player["scheduledByes"] = _requested_byes(get("scheduledByes"), provider)
        starting_number = get("pairingNumber")
        if starting_number:
            if not starting_number.isdecimal() or int(starting_number) < 1:
                raise ImportError("An explicit initial pairing-number column must contain positive whole numbers.")
            player["pairingNumber"] = int(starting_number)
        for field in ("usChessId", "fideId"):
            value = get(field)
            if value:
                if not value.isdecimal(): raise ImportError(f"The {field} column must contain a numeric membership ID.")
                player[field] = value
        name_cell = row[fields["name"]]
        for link in name_cell.get("links", []):
            host = urlsplit(link).hostname or urlsplit(source_url or "").hostname
            if host == "ratings.uschess.org" and (member := re.search(r"/player/(\d{8})(?:[/?#]|$)", link)):
                player["usChessId"] = member.group(1)
                if member.group(1) in name:
                    player["name"] = name.split(member.group(1), 1)[0].strip()
                    if value := re.search(r"/\s*R\s+(\d+|----)", name):
                        player["rating"] = 0 if value.group(1) == "----" else int(value.group(1))
        rating = get("rating")
        if rating:
            if rating.casefold() not in {"-", "----", "ur", "unrated"}:
                if not rating.isdecimal(): raise ImportError(f"Unrecognized rating {rating!r}; map a numeric pre-event rating column.")
                player["rating"] = int(rating)
        score = "" if registration else get("score").replace("½", ".5")
        if score:
            try: player["reportedScore"] = float(score)
            except ValueError as exc: raise ImportError("The points column contains an unrecognized value.") from exc
        for rnd, column in ([] if registration else rounds):
            if column < len(row) and (record := _round(row[column]["text"], rnd)):
                player["results"].append(record)
        players.append(player)
    if not players:
        raise ImportError("No player rows were found beneath the standings headers.")
    warnings = ["Published row numbers identify this snapshot only; they are not original pairing numbers."]
    if registration and (rounds or fields["score"] is not None):
        warnings.append("Registration-only import discarded published score/round-history columns; no existing game result was used to reconstruct pairings.")
    if not rounds or registration:
        warnings.append("This standings source supplies no round history. Totals do not establish opponents, results or played colors.")
    if fields["rating"] is None:
        warnings.append("No recognizable rating column was published; player ratings remain unknown rather than assigned ratings.")
    unknown_ratings = sum(not player["rating"] for player in players)
    if unknown_ratings and fields["rating"] is not None:
        warnings.append(f"{unknown_ratings} player rating(s) are unknown/unrated and retained as zero; confirm assigned pairing ratings before forecasting.")
    if fields["scheduledByes"] is not None and ambiguous_byes and not registration:
        warnings.append("The ambiguous Byes column was not treated as future requests outside a registration report; review its meaning before forecasting.")
    if keep_schedule_variants:
        warnings.append("Registration schedule variants were retained as separate player schedules; confirm their pairing/merge policy from announced event details.")
    return normalize_tournament({"name": title or Path(filename).stem, "section": section or "Open", "rounds": max(50, max((bye["round"] for player in players for bye in player.get("scheduledByes", [])), default=0)),
                                 "players": players, "warnings": warnings,
                                 "feed": {"identityScope": "snapshot-rows", "roundsKnown": False,
                                          "historyColumns": [] if registration else [rnd for rnd, _ in rounds],
                                          "excludedHistoryColumns": [rnd for rnd, _ in rounds] if registration else [],
                                          "excludedScoreColumn": bool(registration and fields["score"] is not None),
                                          "registration": bool(registration),
                                          **({"provider": provider} if provider else {}),
                                          "unknownRatingCount": unknown_ratings,
                                          "scheduleVariants": list(section_values.values()) if keep_schedule_variants else []}}, filename, "Registration table" if registration else "Standings table")


def parse_feed_rows(rows, filename="standings", section=None, *, registration=False, provider=None):
    """Map a worksheet or delimited table through the same explicit headers."""
    if not isinstance(rows, list) or any(not isinstance(row, list) for row in rows):
        raise ImportError("Standings rows must be a list of cell lists.")
    cells = [[{"text": str(value) if value is not None else "", "links": []} for value in row] for row in rows]
    return _tabular(cells, filename, section=section, registration=registration, provider=provider)


def parse_feed_bytes(data, filename="standings.html", section=None, source_url=None, *, registration=False, provider=None):
    """Parse supported exports or one explicitly recognizable static table."""
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ImportError("Provide a standings file of at most 8 MB.")
    text = data.decode("utf-8-sig", errors="replace")
    html = Path(filename).suffix.lower() in {".html", ".htm"} or bool(re.search(r"<(?:html|table|!doctype)\b", text[:1000], re.I))
    if html:
        parser = _Tables()
        parser.feed(text)
        candidates = []
        for i, table in enumerate(parser.tables, 1):
            if any(_columns(row, provider)[0]["name"] is not None for row in table["rows"][:15]):
                candidates.append((str(i), table))
        if section:
            matching = [(i, table) for i, table in candidates if section == i or _name(section) == _name(table["label"])]
            if matching: candidates = matching
            elif len(candidates) > 1:
                raise ImportError("The selected section was not found. Available tables: " + "; ".join(i + ": " + (t["label"] or "unnamed") for i, t in candidates))
        if len(candidates) == 1:
            _, table = candidates[0]
            # A heading may be an event title rather than a section name. An
            # explicit Section column remains authoritative when supplied.
            has_section_column = any(_columns(row)[0]["section"] is not None for row in table["rows"][:15])
            selected_section = section if has_section_column else table["label"] or section
            result = _tabular(table["rows"], filename, parser.title.strip(), selected_section, source_url, registration=registration, provider=provider)
            result.setdefault("feed", {})["sourceTableLabel"] = table["label"] or None
            result["feed"]["requestedSection"] = section
            if section and table["label"] and _name(section) != _name(table["label"]):
                result["warnings"].append(f"The source table is labelled {table['label']!r}; you requested section {section!r}. Confirm its section in the preview before applying.")
            return result
        if len(candidates) > 1:
            raise ImportError("Choose one section before importing. Available tables: " + "; ".join(i + ": " + (t["label"] or "unnamed") for i, t in candidates))
        try:
            return parse_bytes(data, filename)
        except ValueError as exc:
            raise ImportError("This page does not expose a supported standings table. JavaScript-only ratings pages need a publisher CSV/TRF/JSON export or a saved rendered table; no game history was inferred.") from exc
    if Path(filename).suffix.lower() in {".csv", ".tsv"}:
        try: dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
        except csv.Error: dialect = csv.excel_tab if Path(filename).suffix.lower() == ".tsv" else csv.excel
        rows = [[{"text": value, "links": []} for value in row] for row in csv.reader(io.StringIO(text), dialect)]
        return _tabular(rows, filename, section=section, source_url=source_url, registration=registration, provider=provider)
    return parse_bytes(data, filename)


def fetch_feed(url, section=None, *, report_type=None, round_filter=None):
    """User-initiated fetch; TLS, address pinning and redirect limits stay shared."""
    if not isinstance(url, str) or len(url) > 3000:
        raise ImportError("Provide a valid public tournament URL.")
    if not (report_type is None or isinstance(report_type, str)) or report_type not in {None, "auto", "registration", "pairings", "standings"}:
        raise ImportError("Choose registration, pairings/results, standings, or the report selected by the URL.")
    if section is not None and not isinstance(section, (str, int)):
        raise ImportError("Choose a source section by its name or index.")
    if round_filter is not None and round_filter != "":
        if isinstance(round_filter, bool) or not str(round_filter).isdecimal() or not 1 <= int(round_filter) <= 99:
            raise ImportError("Choose a source round from 1 through 99.")
        round_filter = int(round_filter)
    from .kingregistration import is_kingregistration_url, fetch_kingregistration
    if is_kingregistration_url(url):
        return fetch_kingregistration(url, section=section, report_type=report_type)
    data, resolved, content_type, cached = fetch_source(url, allow_public=True, max_age=30)
    from .chessroster import is_chessroster_url, parse_chessroster
    if is_chessroster_url(resolved):
        tournament = parse_chessroster(data, section=section, source_url=resolved,
                                      report_type=report_type, round_filter=round_filter)
        return {"tournament": tournament, "sourceUrl": resolved, "contentType": content_type, "cached": cached}
    suffix = Path(urlsplit(resolved).path).suffix.lower()
    filename = "standings" + (suffix if suffix in {".xlsx", ".json", ".csv", ".tsv", ".trf", ".txt", ".html", ".htm"} else ".html" if "html" in content_type else ".json" if "json" in content_type else ".txt")
    if round_filter:
        raise ImportError("Round selection is currently available for supported ChessRoster reports. Use a round-specific export for other publishers.")
    tournament = parse_feed_bytes(data, filename, section=section, source_url=resolved,
                                  registration=report_type == "registration")
    return {"tournament": tournament, "sourceUrl": resolved, "contentType": content_type, "cached": cached}


def _learn_announced_setup(merged, source, summary):
    """Learn provider facts and scoped hypotheses without replacing choices."""
    feed = source.get("feed", {})
    if feed.get("provider") not in {"kingregistration", "chessroster"}:
        return
    announced, assumed = feed.get("announcedSetup", {}), feed.get("assumedSetup", {})
    if not isinstance(announced, dict) or not isinstance(assumed, dict):
        raise ValueError("Source setup facts and hypotheses must be objects.")
    from .follow import update_follow
    tracking = merged.get("tracking", {})
    proposed, certainty = {}, {}
    if not merged.get("players"):
        if not str(merged.get("name", "")).strip() or merged.get("name") == "Your tournament":
            if source.get("name"): proposed["name"] = source["name"]
        if not str(merged.get("section", "")).strip() and source.get("section"):
            proposed["section"] = source["section"]
        certainty.update({key: "announced" for key in proposed})
    for field in ("rounds", "profile", "schedulePolicy", "mergeRound"):
        if field not in announced: continue
        published = announced[field]
        if field == "rounds":
            reviewed = merged.get("rounds") if tracking.get("roundsKnown") else None
        elif field == "profile":
            reviewed = tracking.get("profile", "unknown")
            if reviewed == "unknown":
                reviewed = None
                if tracking.get("assumedProfile") not in {None, published}:
                    summary["setupDifferences"].append({"field": "assumedProfile", "reviewed": tracking["assumedProfile"], "published": published, "scope": "event", "certainty": "announced"})
        else:
            settings = merged.get("sourceSettings", {})
            reviewed = settings.get(field, tracking.get(field))
            if reviewed == "unknown" or settings.get("schedulePolicyUntilRound") is not None:
                reviewed = None
        if reviewed is None:
            proposed[field], certainty[field] = published, "announced"
        elif reviewed != published:
            summary["setupDifferences"].append({"field": field, "reviewed": reviewed, "published": published, "scope": "event", "source": feed["provider"]})
    for field in ("profile", "schedulePolicy"):
        if field not in assumed or field in announced: continue
        value = assumed[field]
        if field == "profile":
            if value not in {"us-chess", "fide-dutch"}:
                raise ValueError("A procedure hypothesis must be US Chess or FIDE Dutch.")
            reviewed = tracking.get("profile", "unknown")
            if reviewed == "unknown": reviewed = tracking.get("assumedProfile")
            if reviewed is None:
                merged.setdefault("tracking", {})["assumedProfile"] = value
                summary["learnedSetup"].append({"field": field, "value": value, "source": feed["provider"], "certainty": "assumed"})
                summary["warnings"].append("The pairing procedure is a source-adapter hypothesis, not a confirmed publisher announcement.")
        else:
            if value not in {"single", "separate", "merge"}:
                raise ValueError("A schedule hypothesis must be single, separate or merge.")
            reviewed = merged.get("sourceSettings", {}).get(field, tracking.get(field))
            if reviewed in {None, "unknown"}:
                proposed[field], certainty[field] = value, "assumed"
                summary["warnings"].append("Registration schedules supplied a scoped pairing-pool hypothesis; confirm the director's actual policy.")
        if reviewed not in {None, "unknown", value}:
            summary["setupDifferences"].append({"field": field, "reviewed": reviewed, "published": value, "scope": "event", "certainty": "assumed", "source": feed["provider"]})
    policy = proposed.get("schedulePolicy", merged.get("sourceSettings", {}).get("schedulePolicy"))
    if "mergeRound" in proposed and policy != "merge":
        summary["setupDifferences"].append({"field": "mergeRound", "reviewed": None, "published": proposed.pop("mergeRound"), "scope": "event"})
        certainty.pop("mergeRound", None)
    if proposed:
        updated = update_follow(merged, proposed)
        merged.clear()
        merged.update(updated)
        if "schedulePolicy" in proposed:
            if certainty["schedulePolicy"] == "announced":
                merged.setdefault("sourceSettings", {}).pop("schedulePolicyUntilRound", None)
            else:
                until = source.get("sourceSettings", {}).get("schedulePolicyUntilRound")
                if until is not None:
                    if isinstance(until, bool) or not isinstance(until, int) or not 1 <= until <= merged["rounds"]:
                        raise ValueError("A source schedule hypothesis needs a valid final applicable round.")
                    merged.setdefault("sourceSettings", {})["schedulePolicyUntilRound"] = until
        summary["learnedSetup"].extend({"field": field, "value": value, "source": feed["provider"], "certainty": certainty[field]} for field, value in proposed.items())


def preview_feed(current, incoming, source_url=None):
    """Merge a publisher snapshot for explicit review without writing any state."""
    if not isinstance(current, dict) or not isinstance(incoming, dict):
        raise ValueError("Current workspace and incoming standings must be tournament objects.")
    source = validate_tournament(incoming)
    merged = deepcopy(current)
    players = deepcopy(current.get("players", []))
    by_id = {str(p["id"]): p for p in players}
    members = {field: defaultdict(list) for field in ("usChessId", "fideId")}
    names = defaultdict(list)
    for player in players:
        names[_name(player["name"])].append(player)
        for field, entries in members.items():
            if player.get(field): entries[str(player[field])].append(player)
    summary = {"addedPlayers": 0, "updatedPlayers": 0, "addedResults": 0, "updatedResults": 0,
               "unchangedResults": 0, "preservedRecords": 0, "identityMatches": [], "corrections": [], "conflicts": [],
               "missingColors": [], "missingHistory": [], "setupDifferences": [], "learnedSetup": [],
               "requestedByes": {"added": 0, "conflicts": 0},
               "sourceDetails": {key: deepcopy(source.get("feed", {})[key]) for key in
                                 ("provider", "registration", "reportKind", "reportType", "sourceUrls", "dataQuality", "snapshotAt", "poolPolicyScope", "eventUrl", "entryListUrl", "announcedSetup", "assumedSetup")
                                 if key in source.get("feed", {})},
               "warnings": list(source.get("warnings", [])), "previousCompletedRounds": int(current.get("completedRounds", 0))}
    _learn_announced_setup(merged, source, summary)
    mapping, claimed, seen_members = {}, set(), set()
    for original in source["players"]:
        matches = []
        for field, entries in members.items():
            if not original.get(field): continue
            value = str(original[field])
            if (field, value) in seen_members: raise ValueError("Incoming standings contain a duplicate membership ID. Review the source identities.")
            seen_members.add((field, value))
            matches += [(p, field) for p in entries.get(value, [])]
        unique = {p["id"] for p, method in matches}
        if len(unique) > 1 or len(matches) > 1 and len({method for p, method in matches}) == 1:
            raise ValueError(f"Conflicting membership identities for {original['name']}. Resolve the mapping before refresh.")
        if matches:
            player, method = matches[0]
            if any(player.get(field) and original.get(field) and str(player[field]) != str(original[field]) for field in members):
                raise ValueError(f"Conflicting membership identities for {original['name']}; review the mapping before applying standings.")
        else:
            same_name = names.get(_name(original["name"]), [])
            if len(same_name) > 1:
                raise ValueError(f"Ambiguous name {original['name']!r}; a stable membership ID or reviewed identity mapping is required.")
            if same_name:
                player, method = same_name[0], "unique-name"
                if any(player.get(field) and original.get(field) and str(player[field]) != str(original[field]) for field in members):
                    raise ValueError(f"The membership ID changed for {original['name']}; review identity before applying standings.")
            else:
                # Federation identities keep a fresh roster independent of its
                # displayed row order. Existing reviewed internal IDs never move.
                candidates = []
                if original.get("usChessId"):
                    member_id = str(original["usChessId"])
                    candidates = [member_id, "uscf:" + member_id]
                elif original.get("fideId"):
                    candidates = ["fide:" + str(original["fideId"])]
                identifier = next((candidate for candidate in candidates if candidate not in by_id), None)
                if identifier is None:
                    number = 1
                    stem = candidates[-1] + ":" if candidates else "p"
                    while stem + str(number) in by_id: number += 1
                    identifier = stem + str(number)
                player = {"id": identifier, "name": original["name"], "rating": original.get("rating", 0),
                          "ratingKnown": bool(original.get("rating", 0)), "active": True, "results": []}
                for field in members:
                    if original.get(field): player[field] = original[field]
                players.append(player)
                by_id[identifier] = player
                names[_name(player["name"])].append(player)
                for field, entries in members.items():
                    if player.get(field): entries[str(player[field])].append(player)
                summary["addedPlayers"] += 1
                method = "new-player"
        if player["id"] in claimed:
            raise ValueError(f"Multiple incoming rows match {player['name']}; review identities before applying standings.")
        claimed.add(player["id"])
        mapping[original["id"]] = player["id"]
        for field in members:
            if original.get(field) and not player.get(field): player[field] = original[field]
        summary["identityMatches"].append({"incomingId": original["id"], "playerId": player["id"], "name": player["name"], "method": method})
    for original in source["players"]:
        player = by_id[mapping[original["id"]]]
        for field in ("pairingNumber", "seed", "pairingRating", "schedule", "team", "entryRound", "withdrawnAfterRound"):
            if original.get(field) is None: continue
            if player.get(field) is None or player.get(field) == "":
                player[field] = deepcopy(original[field])
            elif player[field] != original[field]:
                summary["setupDifferences"].append({"playerId": player["id"], "name": player["name"], "field": field,
                                                    "reviewed": player[field], "published": original[field]})
        # Future requests are setup, not played-round outcomes. A partial
        # registration refresh can add evidence, but cannot revoke a reviewed
        # request or silently change its awarded points.
        reviewed_byes = {bye["round"]: deepcopy(bye) for bye in player.get("scheduledByes", [])}
        for bye in original.get("scheduledByes", []):
            previous = reviewed_byes.get(bye["round"])
            if previous is None:
                reviewed_byes[bye["round"]] = deepcopy(bye)
                summary["requestedByes"]["added"] += 1
            elif previous["points"] != bye["points"]:
                summary["requestedByes"]["conflicts"] += 1
                summary["setupDifferences"].append({"playerId": player["id"], "name": player["name"],
                    "field": "scheduledByes", "round": bye["round"], "reviewed": previous, "published": bye})
        if reviewed_byes:
            player["scheduledByes"] = [reviewed_byes[rnd] for rnd in sorted(reviewed_byes)]
        round_numbers = [r["round"] for r in original.get("results", [])]
        if len(round_numbers) != len(set(round_numbers)):
            raise ValueError(f"The source supplies duplicate records for {original['name']} in one round. Resolve that conflict before refreshing.")
        if not player.get("rating") and player.get("ratingKnown") is not True and original.get("rating", 0):
            player["rating"], player["ratingKnown"] = original["rating"], True
        elif original.get("rating", 0) and player.get("rating") != original["rating"]:
            summary["setupDifferences"].append({"playerId": player["id"], "name": player["name"], "field": "rating",
                                                "reviewed": player.get("rating"), "published": original["rating"]})
        history = defaultdict(list)
        for record in player.get("results", []): history[record["round"]].append(record)
        changed = False
        for raw in original.get("results", []):
            record = deepcopy(raw)
            if record.get("opponentId"):
                record["opponentId"] = mapping.get(str(record["opponentId"]), "unresolved-feed:" + str(record["opponentId"]))
            previous = history.get(record["round"], [])
            if len(previous) == 1:
                prior = previous[0]
                same_opponent = prior.get("opponentId") == record.get("opponentId")
                if record["result"] == "UNPLAYED" and prior["result"] != "UNPLAYED" and (not record.get("opponentId") or same_opponent):
                    summary["preservedRecords"] += 1
                    summary["warnings"].append(f"{player['name']}, round {record['round']}: the publisher's pending row did not erase a reviewed final result.")
                    continue
                if same_opponent and prior.get("played", prior["result"] in PLAYED_RESULTS) == record.get("played", record["result"] in PLAYED_RESULTS) and not record.get("color") and prior.get("color"):
                    record["color"] = prior["color"]
                compared = lambda r: {key: r.get(key, r.get("result") in PLAYED_RESULTS if key == "played" else POINTS[r["result"]] if key == "points" else None) for key in ("round", "result", "opponentId", "color", "played", "points")}
                if compared(prior) == compared(record):
                    summary["unchangedResults"] += 1
                    continue
            if previous:
                correction = {"playerId": player["id"], "name": player["name"], "round": record["round"], "previous": deepcopy(previous), "incoming": deepcopy(record)}
                summary["corrections"].append(correction)
                summary["updatedResults"] += 1
                if len(previous) > 1 or record["result"] == "UNPLAYED" or str(record.get("opponentId") or "").startswith("unresolved-feed:"):
                    summary["conflicts"].append({**correction, "message": "A published correction conflicts with reviewed history; resolve it before relying on a forecast."})
            else:
                summary["addedResults"] += 1
            history[record["round"]] = [record]
            changed = True
        player["results"] = sorted((record for records in history.values() for record in records), key=lambda r: r["round"])
        if original.get("reportedScore") is not None:
            player["sourceReportedScore"] = original["reportedScore"]
            player["sourceReportedRound"] = source.get("latestRound", 0)
        if changed: summary["updatedPlayers"] += 1
    merged["players"] = players
    if not merged.get("rounds"):
        merged["rounds"] = 50
    observed = max((r["round"] for p in players for r in p.get("results", [])), default=0)
    if observed > merged["rounds"]:
        raise ValueError("Published rounds exceed the configured event length. Review tournament setup before applying this source.")
    probe = deepcopy(merged)
    probe.pop("completedRounds", None)
    probe["latestRound"] = observed
    normalized = normalize_tournament(probe, "reviewed-standings.json", "Merged standings preview")
    inferred = normalized["completedRounds"]
    committed = summary["previousCompletedRounds"]
    merged["completedRounds"] = max(committed, inferred)
    merged["latestRound"] = observed
    if inferred < committed:
        summary["conflicts"].append({"message": "Published corrections leave a previously reviewed round incomplete. The committed cutoff is retained and forecasting must wait for reconciliation.", "previousCompletedRounds": committed, "completeHistoryRounds": inferred})
    for player in players:
        computed = sum(float(r.get("points", POINTS[r["result"]])) for r in player.get("results", []) if r["round"] <= merged["completedRounds"]) + float(player.get("initialScore", 0))
        if player.get("reportedScore") is not None:
            # Published totals become scoped evidence. They must not silently
            # substitute for newly received game history or create stale gates.
            player.setdefault("sourceReportedScore", player["reportedScore"])
            player.pop("reportedScore", None)
        for rnd in range(1, observed + 1):
            if rnd < player.get("entryRound", 1) or rnd > player.get("withdrawnAfterRound", merged["rounds"]): continue
            records = [r for r in player.get("results", []) if r["round"] == rnd]
            if not records:
                summary["missingHistory"].append({"playerId": player["id"], "name": player["name"], "round": rnd})
            for record in records:
                if record["result"] in PLAYED_RESULTS and record.get("played", True) and not record.get("color"):
                    summary["missingColors"].append({"playerId": player["id"], "name": player["name"], "round": rnd})
        if player.get("sourceReportedScore") is not None and player["sourceReportedScore"] != computed:
            summary["warnings"].append(f"{player['name']}: source total {player['sourceReportedScore']:g} is retained as published evidence; reviewed-history score is {computed:g}.")
    omitted = [p["name"] for p in players if p["id"] not in claimed]
    if omitted: summary["warnings"].append(f"{len(omitted)} existing players are absent from this snapshot and remain in the event; absence does not establish withdrawal.")
    if summary["setupDifferences"]: summary["warnings"].append("Some published setup fields differ from reviewed setup. Existing ratings, starting order and participation declarations were retained for review.")
    if summary["missingColors"]: summary["warnings"].append("Published history omits played colors. Those colors remain unknown; a color-sensitive forecast needs additional evidence.")
    if not any(p.get("results") for p in source["players"]): summary["warnings"].append("Only a roster/standings total was published. No opponents or game results were inferred from points.")
    summary["proposedCompletedRounds"] = merged["completedRounds"]
    summary["observedRound"] = observed
    summary["rosterOnly"] = not any(p.get("results") for p in source["players"])
    summary["preservedPlayers"] = len(omitted)
    previous_refresh = current.get("provenance", {}).get("lastStandingsRefresh", {})
    prior_feed_warnings = set(previous_refresh.get("warningMessages", []))
    if "warningMessages" not in previous_refresh:
        # Early development snapshots lacked warning attribution. Migrate only
        # exact messages this module emitted, and only after their cause clears.
        if any(p.get("results") for p in source["players"]):
            prior_feed_warnings.update({
                "Only a roster/standings total was published. No opponents or game results were inferred from points.",
                "This standings source supplies no round history. Totals do not establish opponents, results or played colors.",
            })
        if not summary["missingColors"]:
            prior_feed_warnings.add("Published history omits played colors. Those colors remain unknown; a color-sensitive forecast needs additional evidence.")
        for player in players:
            computed = sum(float(r.get("points", POINTS[r["result"]])) for r in player.get("results", [])
                           if r["round"] <= merged["completedRounds"]) + float(player.get("initialScore", 0))
            if player.get("sourceReportedScore") != computed:
                continue
            pattern = re.escape(player["name"]) + r": source total \d+(?:\.\d+)? is retained as published evidence; reviewed-history score is \d+(?:\.\d+)?\."
            prior_feed_warnings.update(warning for warning in current.get("warnings", []) if re.fullmatch(pattern, warning))
    retained_warnings = [warning for warning in current.get("warnings", []) if warning not in prior_feed_warnings]
    current_feed_warnings = list(dict.fromkeys(summary["warnings"]))
    merged["warnings"] = list(dict.fromkeys([*retained_warnings, *current_feed_warnings]))[:500]
    merged.setdefault("provenance", {})["lastStandingsRefresh"] = {"source": source_url or source.get("provenance", {}).get("source", "Reviewed standings"),
                "checkedAt": datetime.now(timezone.utc).isoformat(), "incomingHash": snapshot_hash(source), "reviewRequired": True,
                "warningMessages": current_feed_warnings}
    preview = {"tournament": validate_tournament(merged), "summary": summary, "baseHash": snapshot_hash(current), "requiresReview": True}
    from .projection import round_summary
    summary["previousRoundSummary"] = round_summary(current)
    summary["roundSummary"] = round_summary(preview["tournament"])
    preview["autoApplyReasons"] = automatic_update_reasons(current, preview)
    preview["autoApplySafe"] = not preview["autoApplyReasons"]
    return preview


def automatic_update_reasons(current, preview):
    """Allow complete new rounds and finalizations on unchanged published boards."""
    proposed, summary = preview["tournament"], preview["summary"]
    reasons = []
    if preview.get("baseHash") != snapshot_hash(current):
        reasons.append("The preview belongs to an older workspace.")
    if any(summary.get(key) for key in ("conflicts", "setupDifferences", "learnedSetup", "missingColors", "missingHistory")):
        reasons.append("Published history or setup needs review.")
    for field in ("name", "section", "rounds", "sourceSettings", "acceleration", "scoring", "forcedPairs", "prohibitedPairs", "forecastSettings"):
        if current.get(field) != proposed.get(field):
            reasons.append("Tournament setup changed.")
    for field in ("profile", "assumedProfile", "roundsKnown", "firstRoundColor", "startingOrderKnown", "acceleration", "schedulePolicy", "mergeRound"):
        if current.get("tracking", {}).get(field) != proposed.get("tracking", {}).get(field):
            reasons.append("Announced or assumed pairing setup changed.")
    if summary.get("requestedByes", {}).get("conflicts") or summary.get("preservedPlayers"):
        reasons.append("The source has bye conflicts or incomplete roster coverage.")
    old = {str(p["id"]): p for p in current.get("players", [])}
    new = {str(p["id"]): p for p in proposed.get("players", [])}
    if not old or set(old) != set(new):
        reasons.append("Review changes to the published roster before following it automatically.")
    records = {identifier: {} for identifier in new}
    for identifier, player in new.items():
        for row in player.get("results", []):
            records[identifier].setdefault(row["round"], []).append(row)
    meaning = lambda row: tuple(row.get(key, row.get("result") in PLAYED_RESULTS if key == "played" else POINTS.get(row.get("result"), 0) if key == "points" else None)
                                for key in ("opponentId", "color", "assignedColor", "played", "result", "points"))
    for identifier, previous in old.items():
        following = new.get(identifier)
        if following is None:
            continue
        ignored = {"results", "sourceReportedScore", "sourceReportedRound"}
        if {k:v for k,v in previous.items() if k not in ignored} != {k:v for k,v in following.items() if k not in ignored}:
            reasons.append("Player identity, rating, availability or bye requests changed.")
        for row in previous.get("results", []):
            matches = records[identifier].get(row["round"], [])
            if len(matches) != 1:
                reasons.append("An existing round record is missing or ambiguous.")
                continue
            update = matches[0]
            if meaning(row) == meaning(update):
                continue
            if row["result"] != "UNPLAYED":
                reasons.append("A previously recorded outcome changed.")
            elif (not row.get("opponentId") or row.get("opponentId") != update.get("opponentId")
                  or row.get("color") not in {"W", "B"} or row.get("color") != update.get("color")):
                reasons.append("A published opponent or color changed or is unknown.")
    complements = {"W":"L", "L":"W", "D":"D", "ADJOURNED":"ADJOURNED", "UNPLAYED":"UNPLAYED",
                   "FORFEIT_WIN":"FORFEIT_LOSS", "FORFEIT_LOSS":"FORFEIT_WIN"}
    rounds = {rnd for history in records.values() for rnd in history}
    for identifier, player in new.items():
        for rnd in rounds:
            if not player.get("active", True) or not player.get("entryRound", 1) <= rnd <= player.get("withdrawnAfterRound", proposed["rounds"]):
                continue
            rows = records[identifier].get(rnd, [])
            if len(rows) != 1:
                reasons.append("Published round coverage is incomplete or ambiguous.")
                continue
            row = rows[0]
            opponent = str(row.get("opponentId") or "")
            if not opponent:
                if row["result"] == "UNPLAYED":
                    reasons.append("A published assignment is missing.")
                continue
            reverse = records.get(opponent, {}).get(rnd, [])
            if (len(reverse) != 1 or str(reverse[0].get("opponentId")) != identifier
                or not (complements.get(row["result"]) == reverse[0]["result"]
                        or row["result"] == reverse[0]["result"] == "FORFEIT_LOSS")):
                reasons.append("Published game records are not reciprocal.")
            elif row["result"] in PLAYED_RESULTS or row["result"] == "UNPLAYED":
                if row.get("color") not in {"W", "B"} or reverse[0].get("color") != {"W":"B", "B":"W"}.get(row.get("color")):
                    reasons.append("Published game colors need review.")
    return list(dict.fromkeys(reasons))
