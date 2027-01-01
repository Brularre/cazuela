"""Natural-language time parser for Spanish WhatsApp messages.

Public API:
  parse_when(text, now=None) -> ParsedTime(when, ambiguous, problem)
    Parses a small, fixed set of Spanish date/time phrasings. when is a
    UTC-aware datetime, or None if the phrase is missing, unclear or in
    the past; problem then says why. ambiguous is True when a bare hour
    1–11 with no am/pm qualifier was parsed (12h-ambiguous).

  parse_time(text, now=None) -> datetime | None
    Just the when of parse_when.

  question_for(problem, example) -> str
    Spanish question to ask the user for a given problem.

  format_when(when) -> str
    "dd/mm HH:MM" in local time; adds the year when it isn't the current one.

  extract_fragment(text) -> str
    Strips the recognized time phrase from text, returning the
    task/event fragment. Used when parsing reminder commands.

  parse_iso(iso_str, now=None) -> datetime | None
    Validates an ISO 8601 datetime string (from the AI classifier).
    Ensures it is a future UTC-aware datetime. Returns None on failure.

  parse_recur(text) -> str | None
    Scans text for a "cada ..." phrase and returns the canonical recur
    value, or None if not found.

  extract_recur_fragment(text) -> str
    Like extract_fragment but also strips the "cada ..." phrase.

Supported dates, before or after the clock:
  - hoy, esta tarde/noche, mañana, pasado mañana
  - [el] [próximo] WEEKDAY       next occurrence of named weekday
  - 12 de enero [de 2028], 12/01[/2028], 2028-01-12
  - el 12, viernes 12            next day 12 of a month
  - en N días / en N semanas
  - none                         next occurrence of the clock

Supported clocks: a las HH[:MM], a las HH y media/cuarto/MM; HH:MM, HH am/pm
right next to a date; en N horas / en N minutos.

A date the parser notices but can't resolve (fin de mes, la próxima semana,
31 de febrero, a weekday that contradicts the date) is a problem, never a
guess. A date without year that already passed rolls to next year only if
that is within six months.

Meridiem (12h) handling:
  - explicit qualifiers win: "am"/"pm", then "de/en/por la tarde/noche" (PM)
    and "de/en/por la mañana/madrugada" (AM).
  - otherwise a bare hour 1–7 is assumed PM (3 → 15:00); 8–23 stay literal,
    and so does an hour written with a leading zero (06:45).

Supported recur phrasings:
  - cada día / cada dia          → "daily"
  - cada semana                  → "weekly"
  - cada lunes/martes/...        → "mondays"/"tuesdays"/etc.

All outputs normalised to America/Santiago and stored as UTC timestamptz.
Accent variants accepted: miercoles / miércoles, sabado / sábado, manana / mañana.
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

from app.config import TZ as _TZ

_WEEKDAY_MAP = {
    "lunes": 0,
    "martes": 1,
    "miércoles": 2,
    "miercoles": 2,
    "jueves": 3,
    "viernes": 4,
    "sábado": 5,
    "sabado": 5,
    "domingo": 6,
}

_RECUR_MAP = {
    "lunes": "mondays",
    "martes": "tuesdays",
    "miércoles": "wednesdays",
    "miercoles": "wednesdays",
    "jueves": "thursdays",
    "viernes": "fridays",
    "sábado": "saturdays",
    "sabado": "saturdays",
    "domingo": "sundays",
}

_RECUR_WEEKDAY_RE = re.compile(
    r"\bcada\s+(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)\b",
    re.IGNORECASE,
)
_RECUR_DAY_RE = re.compile(r"\bcada\s+d[ií]a\b", re.IGNORECASE)
_RECUR_WEEK_RE = re.compile(r"\bcada\s+semana\b", re.IGNORECASE)
_RECUR_ANY_RE = re.compile(
    r"\bcada\s+(?:d[ií]a|semana|lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)\b",
    re.IGNORECASE,
)

_WD = r"(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)"
_MONTH_MAP = {
    "enero": 1, "ene": 1,
    "febrero": 2, "feb": 2,
    "marzo": 3, "mar": 3,
    "abril": 4, "abr": 4,
    "mayo": 5, "may": 5,
    "junio": 6, "jun": 6,
    "julio": 7, "jul": 7,
    "agosto": 8, "ago": 8,
    "septiembre": 9, "setiembre": 9, "sept": 9, "sep": 9,
    "octubre": 10, "oct": 10,
    "noviembre": 11, "nov": 11,
    "diciembre": 12, "dic": 12,
}
_MONTH = "(?:" + "|".join(sorted(_MONTH_MAP, key=len, reverse=True)) + ")"
_FULL_MONTH = "(?:" + "|".join(m for m in _MONTH_MAP if len(m) > 4 or m == "mayo") + ")"

_DAYPART = r"(?:(?:de|en|por)\s+la|esta)\s+(?:tarde|noche|ma[nñ]ana|madrugada)"
_MERIDIEM = r"(?:\s*(?P<mer>[ap])\.?\s?m\b\.?)?(?:\s+" + _DAYPART + r"\b)?"
_MINUTES = r"(?:[:.h](?P<m>\d{2})(?!\d)|\s+y\s+(?P<frac>media|cuarto|\d{2}(?!\s+de\b))\b)?"
_HOUR = r"(?P<h>\d{1,2})(?!\d)"

_CLOCK_RE = re.compile(
    r"\ba\s+las?\s+" + _HOUR + _MINUTES + r"(?:\s*(?:hrs?|horas)\b)?" + _MERIDIEM,
    re.IGNORECASE,
)
_LOOSE_CLOCK_RE = re.compile(
    r"(?<![\d/.:-])" + _HOUR
    + r"(?=:\d{2}|\s*[ap]\.?\s?m\b|\s*hrs?\b)"
    + _MINUTES + r"(?:\s*hrs?\b)?" + _MERIDIEM,
    re.IGNORECASE,
)
_BARE_HOUR_RE = re.compile(
    r"(?:(?<=\bhoy )|(?<=\bma[nñ]ana ))" + _HOUR + _MERIDIEM,
    re.IGNORECASE,
)
_TIME_RANGE_RE = re.compile(
    r"\b(?:de|desde)\s+las?\s+\d{1,2}(?:[:.]\d{2})?\s*(?:hrs?|[ap]\.?m\.?)?\s+(?:a|hasta)\s+las?\s+\d",
    re.IGNORECASE,
)
_RELATIVE_RE = re.compile(
    r"\ben\s+(\d{1,5})\s+(horas?|minutos?|mins?)\b",
    re.IGNORECASE,
)

_PRE = r"(?:\bpara\s+)?(?:\b(?:el|este|del)\s+)?"
_DATE_RES = [
    ("iso", re.compile(
        _PRE + r"(?<!\d)(?P<y>\d{4})-(?P<mo>\d{2})-(?P<d>\d{2})(?!\d)",
        re.IGNORECASE,
    )),
    ("full", re.compile(
        _PRE + r"(?:\b(?P<wd>" + _WD + r"),?\s+)?(?:d[ií]a\s+)?"
        r"(?<![\d/.:-])(?P<d>\d{1,2}|primero)(?:\s*[°º]|ro)?\s+(?:de\s+)?(?P<mo>" + _MONTH + r")\b"
        r"(?:\s+(?:del?\s+)?(?P<y>\d{4})\b)?(?:,?\s+(?P<wd2>" + _WD + r")\b)?",
        re.IGNORECASE,
    )),
    ("numeric", re.compile(
        _PRE + r"(?:\b(?P<wd>" + _WD + r"),?\s+)?(?:d[ií]a\s+)?"
        r"(?<![\d/.:-])(?P<d>\d{1,2})(?P<sep>[/-])(?P<mo>\d{1,2})(?:(?P=sep)(?P<y>\d{4}|\d{2}))?(?![\d/-])",
        re.IGNORECASE,
    )),
    ("day", re.compile(
        r"(?:\bpara\s+)?(?:\b(?:el|este|del)\s+(?:(?P<wd>" + _WD + r"),?\s+)?|\b(?P<wd2>" + _WD + r"),?\s+)"
        r"(?:d[ií]a\s+)?(?P<d>\d{1,2})(?!\d|[:.]\d|\s*[ap]\.?\s?m\b|\s*hrs?\b|\s+de\s+la\b)",
        re.IGNORECASE,
    )),
    ("relative", re.compile(
        r"(?:\bpara\s+)?\b(?P<word>pasado\s+ma[nñ]ana|hoy|esta\s+(?:ma[nñ]ana|tarde|noche)|(?<!\bla )ma[nñ]ana)\b"
        r"(?:,?\s+(?P<wd>" + _WD + r")\b)?",
        re.IGNORECASE,
    )),
    ("offset", re.compile(
        r"\ben\s+(?P<n>\d{1,3})\s+(?P<unit>d[ií]as?|semanas?)\b",
        re.IGNORECASE,
    )),
    ("weekday", re.compile(
        _PRE + r"(?P<next>pr[oó]ximo\s+)?\b(?P<wd>" + _WD + r")\b"
        r"(?P<next2>\s+(?:que\s+viene|pr[oó]ximo|siguiente)\b)?",
        re.IGNORECASE,
    )),
]

_UNSUPPORTED_DATE_RE = re.compile(
    r"\b(?:"
    r"(?:pr[oó]xima|siguiente|otra)\s+semana"
    r"|semana\s+(?:que\s+viene|siguiente|pr[oó]xima)"
    r"|subsiguiente"
    r"|en\s+(?:[^\W\d]+\s+(?:d[ií]as?|semanas?|mes(?:es)?|a[nñ]os?)|\d+\s+(?:mes(?:es)?|a[nñ]os?))"
    r"|" + _WD + r"\s*(?:,|y|e|a|al|o)\s*(?:el\s+)?" + _WD +
    r"|\d{1,2}\s*(?:y|e|al?|-)\s*(?:el\s+)?\d{1,2}\s+de\s+" + _MONTH +
    r")\b",
    re.IGNORECASE,
)
_VAGUE_DATE_RE = re.compile(
    r"\b(?:"
    r"(?:pr[oó]ximo|siguiente|otro)\s+(?:mes|a[nñ]o|d[ií]a)"
    r"|(?:mes|a[nñ]o)\s+(?:que\s+viene|siguiente|pr[oó]ximo)"
    r"|fin\s+de\s+(?:semana|mes|a[nñ]o)"
    r"|" + _FULL_MONTH +
    r"|\d{1,2}\s+de\s+[^\W\d]+(?:\s+del?\s+\d{4})?(?=,?\s+a\s+las?\s+\d)"
    r")\b",
    re.IGNORECASE,
)
_GAP_RE = re.compile(r"[\s,]*(?:" + _DAYPART + r"\b[\s,]*)?", re.IGNORECASE)
_FRACTIONS = {"1/2", "1/3", "2/3", "1/4", "3/4"}
_MAX_ROLLOVER = timedelta(days=183)
_MAX_YEARS_AHEAD = 50

_PM_PHRASE_RE = re.compile(r"\b(?:(?:de|en|por)\s+la|esta)\s+(?:tarde|noche)\b", re.IGNORECASE)
_AM_PHRASE_RE = re.compile(
    r"\b(?:(?:de|en|por)\s+la|esta)\s+(?:ma[nñ]ana|madrugada)\b", re.IGNORECASE,
)
_NIGHT_RE = re.compile(r"\b(?:(?:de|en|por)\s+la|esta)\s+noche\b", re.IGNORECASE)

_QUESTIONS = {
    "no_time": "¿A qué hora es?",
    "invalid_time": "Esa hora no existe. ¿A qué hora es?",
    "time_range": "Solo manejo la hora de inicio. ¿A qué hora empieza?",
    "midnight": "¿De qué día son las 12 de la noche? Escríbelo como _a las 00:00_ del día que empieza.",
    "unclear_date": "No entendí la fecha. ¿Qué día es?",
    "invalid_date": "Esa fecha no existe. ¿Qué día es?",
    "weekday_mismatch": "El día de la semana no calza con la fecha. ¿Cuál de los dos es?",
    "past": "Esa fecha ya pasó. ¿Qué día es? Si es de otro año, agrégalo.",
}


class ParsedTime(NamedTuple):
    when: datetime | None
    ambiguous: bool = False
    problem: str | None = None


class _Scan(NamedTuple):
    clock: re.Match | None
    dates: list[tuple[str, re.Match]]
    problem: str | None


class _DateProblem(Exception):
    pass


def _now_local() -> datetime:
    return datetime.now(_TZ)


def _as_santiago(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=_TZ)
    return dt.astimezone(_TZ)


def _build_local(base_date, hour: int, minute: int) -> datetime:
    return datetime(base_date.year, base_date.month, base_date.day, hour, minute, tzinfo=_TZ)


def _parse_hhmm(mt: re.Match) -> tuple[int, int] | None:
    groups = mt.groupdict()
    raw_minute = groups.get("m") or groups.get("frac") or "0"
    minute = {"media": 30, "cuarto": 15}.get(raw_minute.lower()) or int(raw_minute)
    hour = int(groups["h"])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def _resolve_hour(hour: int, merid: str | None, text: str) -> tuple[int, bool]:
    """Apply am/pm and 'de la tarde/noche/mañana' qualifiers to a raw hour.

    Returns (resolved_hour, ambiguous). ambiguous is True when no qualifier
    was given and the raw hour (1–11) could plausibly be either am or pm.
    The daytime heuristic resolves 1–7 to PM and keeps 8–11 as AM, but in
    both cases the caller may want to offer a correction.
    """
    if merid is not None:
        is_pm = merid.lower() == "p"
        is_am = not is_pm
    else:
        is_pm = bool(_PM_PHRASE_RE.search(text))
        is_am = bool(_AM_PHRASE_RE.search(text))
    if is_pm:
        return (hour + 12 if 1 <= hour <= 11 else hour), False
    if is_am:
        return (0 if hour == 12 else hour), False
    ambiguous = 1 <= hour <= 11
    if 1 <= hour <= 7:
        hour += 12
    return hour, ambiguous


def _touches(text: str, a: re.Match, b: re.Match) -> bool:
    first, second = sorted((a, b), key=lambda m: m.start())
    return _GAP_RE.fullmatch(text, first.end(), second.start()) is not None


def _find_dates(text: str) -> tuple[list[tuple[str, re.Match]], str]:
    found = []
    masked = text
    for kind, pattern in _DATE_RES:
        for mt in pattern.finditer(masked):
            found.append((kind, mt))
        masked = pattern.sub(lambda m: "\0" * len(m.group()), masked)
    return found, masked


def _scan(text: str) -> _Scan:
    """Locate the clock and the date that belongs to it, without resolving them.

    When a message names several dates, the one next to the clock wins: the
    others are usually part of the title ("preparar reunión del lunes mañana
    a las 10"). If none is next to the clock and there is more than one, the
    date is unclear.
    """
    dates, rest = _find_dates(text)
    if _TIME_RANGE_RE.search(text):
        return _Scan(None, [], "time_range")

    clocks = list(_CLOCK_RE.finditer(text))
    if not clocks:
        loose = [*_LOOSE_CLOCK_RE.finditer(text), *_BARE_HOUR_RE.finditer(text)]
        clocks = [c for c in loose if any(_touches(text, c, d) for _, d in dates)]
    clock = next(
        (c for c in clocks if any(_touches(text, c, d) for _, d in dates)),
        clocks[0] if clocks else None,
    )
    if clock is None:
        return _Scan(None, dates, "no_time")

    chosen = [(kind, d) for kind, d in dates if _touches(text, clock, d)]
    problem = None
    if _UNSUPPORTED_DATE_RE.search(text):
        problem = "unclear_date"
    elif not chosen:
        chosen = [
            (kind, d) for kind, d in dates
            if not (kind == "numeric" and d.group() in _FRACTIONS)
        ]
        loose_number = any(
            kind == "day" or (kind == "numeric" and d.group("sep") == "-") for kind, d in chosen
        )
        if len(chosen) > 1 or loose_number or _VAGUE_DATE_RE.search(rest):
            problem = "unclear_date"

    return _Scan(clock, chosen, problem)


def _year_for(mt: re.Match) -> int | None:
    raw = mt.group("y")
    if raw is None:
        return None
    return int(raw) + 2000 if len(raw) == 2 else int(raw)


def _month_for(mt: re.Match) -> int:
    raw = mt.group("mo").lower()
    return int(raw) if raw.isdigit() else _MONTH_MAP[raw]


def _check_weekday(mt: re.Match, day: date) -> None:
    groups = mt.groupdict()
    for name in (groups.get("wd"), groups.get("wd2")):
        if name and _WEEKDAY_MAP[name.lower()] != day.weekday():
            raise _DateProblem("weekday_mismatch")


def _resolve_calendar_date(mt: re.Match, now: datetime, hour: int, minute: int) -> date:
    raw_day = mt.group("d").lower()
    day = 1 if raw_day == "primero" else int(raw_day)
    month, year = _month_for(mt), _year_for(mt)
    if year is not None and year > now.year + _MAX_YEARS_AHEAD:
        raise _DateProblem("invalid_date")
    try:
        if year is not None:
            return date(year, month, day)
        this_year = date(now.year, month, day)
        if _build_local(this_year, hour, minute) > now:
            return this_year
        next_year = date(now.year + 1, month, day)
    except ValueError:
        raise _DateProblem("invalid_date")
    if next_year - now.date() > _MAX_ROLLOVER:
        raise _DateProblem("past")
    return next_year


def _resolve_day_of_month(day: int, now: datetime, hour: int, minute: int) -> date:
    try:
        this_month = now.date().replace(day=day)
        if _build_local(this_month, hour, minute) > now:
            return this_month
        return (now.date().replace(day=1) + timedelta(days=32)).replace(day=day)
    except ValueError:
        raise _DateProblem("invalid_date")


def _resolve_date(kind: str, mt: re.Match, now: datetime, hour: int, minute: int) -> date:
    today = now.date()
    if kind in ("iso", "full", "numeric"):
        day = _resolve_calendar_date(mt, now, hour, minute)
    elif kind == "day":
        day = _resolve_day_of_month(int(mt.group("d")), now, hour, minute)
    elif kind == "offset":
        unit_days = 7 if mt.group("unit").lower().startswith("semana") else 1
        day = today + timedelta(days=int(mt.group("n")) * unit_days)
    elif kind == "relative":
        word = mt.group("word").lower()
        offset = 2 if word.startswith("pasado") else 1 if word in ("mañana", "manana") else 0
        day = today + timedelta(days=offset)
    else:
        days_ahead = (_WEEKDAY_MAP[mt.group("wd").lower()] - today.weekday()) % 7
        skip_today = mt.group("next") or mt.group("next2")
        if days_ahead == 0 and (skip_today or _build_local(today, hour, minute) <= now):
            days_ahead = 7
        day = today + timedelta(days=days_ahead)
    _check_weekday(mt, day)
    return day


def parse_when(text: str, now: datetime | None = None) -> ParsedTime:
    text = " ".join(text.split())
    now = _as_santiago(now) if now is not None else _now_local()

    mt = _RELATIVE_RE.search(text)
    if mt:
        n = int(mt.group(1))
        unit = mt.group(2).lower().rstrip("s")
        delta = timedelta(hours=n) if unit.startswith("hora") else timedelta(minutes=n)
        return ParsedTime((now + delta).astimezone(timezone.utc))

    scan = _scan(text)
    if scan.problem:
        return ParsedTime(None, problem=scan.problem)
    hm = _parse_hhmm(scan.clock)
    if hm is None:
        return ParsedTime(None, problem="invalid_time")
    hour, minute = hm
    merid = scan.clock.group("mer")
    if hour == 12 and merid is None and _NIGHT_RE.search(text):
        return ParsedTime(None, problem="midnight")
    if not scan.clock.group("h").startswith("0"):
        hour, ambiguous = _resolve_hour(hour, merid, text)
    else:
        ambiguous = False

    try:
        days = {_resolve_date(kind, d, now, hour, minute) for kind, d in scan.dates}
    except _DateProblem as exc:
        return ParsedTime(None, problem=str(exc))
    if len(days) > 1:
        return ParsedTime(None, problem="unclear_date")
    if days:
        local = _build_local(days.pop(), hour, minute)
        if local <= now:
            return ParsedTime(None, problem="past")
    else:
        local = _build_local(now.date(), hour, minute)
        if local <= now:
            local = _build_local(now.date() + timedelta(days=1), hour, minute)
    return ParsedTime(local.astimezone(timezone.utc), ambiguous)


def parse_time(text: str, now: datetime | None = None) -> datetime | None:
    return parse_when(text, now).when


def question_for(problem: str | None, example: str) -> str:
    question = _QUESTIONS.get(problem or "", _QUESTIONS["unclear_date"])
    return f"{question}\nEscríbelo completo, por ejemplo: _{example}_"


def format_when(when: datetime) -> str:
    local = when.astimezone(_TZ)
    pattern = "%d/%m %H:%M" if local.year == _now_local().year else "%d/%m/%Y %H:%M"
    return local.strftime(pattern)


def extract_fragment(text: str) -> str:
    """Strip the date and time phrases from text, returning the task fragment.

    Only the phrases parse_when would use are removed, so dates that belong
    to the title stay. Text without a recognizable clock is left untouched.
    """
    text = " ".join(text.split())
    mt = _RELATIVE_RE.search(text)
    if mt:
        spans = [mt.span()]
    else:
        scan = _scan(text)
        if scan.clock is None:
            return text
        spans = [scan.clock.span()]
        for _, d in scan.dates:
            if text[:d.start()].lower().endswith("cada "):
                continue
            if _touches(text, scan.clock, d):
                spans[0] = (min(spans[0][0], d.start()), max(spans[0][1], d.end()))
            else:
                spans.append(d.span())
    for start, end in sorted(spans, reverse=True):
        text = f"{text[:start]} {text[end:]}"
    return " ".join(text.split()).strip(" ,")


def parse_iso(iso_str: str, now: datetime | None = None) -> datetime | None:
    """Validate an ISO 8601 datetime from the AI classifier.

    Rejects strings that are malformed, naive without a recoverable
    offset, or resolve to a past moment.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_TZ).astimezone(timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        if dt <= now:
            return None
        return dt
    except (ValueError, TypeError):
        return None


def parse_recur(text: str) -> str | None:
    """Scan text for a 'cada ...' phrase and return the canonical recur value.

    Returns None if no supported recur phrase is found.
    """
    if _RECUR_DAY_RE.search(text):
        return "daily"
    if _RECUR_WEEK_RE.search(text):
        return "weekly"
    m = _RECUR_WEEKDAY_RE.search(text)
    if m:
        return _RECUR_MAP[m.group(1).lower()]
    return None


def extract_recur_fragment(text: str) -> str:
    """Strip both the 'cada ...' phrase and the time phrase from text.

    The recur phrase is removed first so that a weekday that serves as
    both the recurrence anchor and the time anchor (e.g. "cada lunes a las 10")
    does not leave a dangling 'cada' after time stripping.
    Returns the remaining task/event fragment.
    """
    without_recur = _RECUR_ANY_RE.sub("", text).strip().rstrip(",").strip()
    return extract_fragment(without_recur)
