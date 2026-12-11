"""Resolve chronology date markers without inventing temporal precision."""
import calendar
import re

_FULL = r"(\d{1,2})月(\d{1,2})日"
_PERIOD = r"(上中旬|中下旬|上半月|下半月|上旬|中旬|下旬|初|底)"
_SEASON = r"(春夏间|夏秋间|春夏|夏秋|夏初|春|夏|秋|冬)"
_FUZZY = r"(前后|左右|以前|以后|前|后)"
_YEAR_MARKERS = {"本年", "本学期末", "上半年", "下半年", "学期末", "暑假", "开学后"}


def _valid(year, month, day=None):
    return (1 <= year <= 9999 and 1 <= month <= 12 and
            (day is None or 1 <= day <= calendar.monthrange(year, month)[1]))


def _result(year, raw, kind="year_only", **values):
    result = dict(year=year, month=None, day=None, season=None,
                  ten_day_period=None, date_type=kind, date_display=f"{year}年{raw}",
                  is_same_day=False, is_approximate=False, date_end=None,
                  date_list=None, fuzzy_modifier=None)
    result.update(values)
    return result


def _unknown(year, raw):
    return _result(year, raw, is_approximate=True)


def _relative(raw, year, prev):
    marker = "同月" if raw == "本月" else raw
    if not prev or prev.get("year") != year:
        return _result(year, raw, "relative", is_same_day=marker == "同日",
                       is_approximate=True)
    if marker == "同日":
        # A range/list/month does not identify a unique day.
        if prev.get("day") is None or prev.get("date_end") or prev.get("date_list"):
            return _result(year, raw, "relative", month=prev.get("month"),
                           season=prev.get("season"),
                           ten_day_period=prev.get("ten_day_period"),
                           is_same_day=True, is_approximate=True)
        return _result(year, raw, "relative", month=prev.get("month"),
                       day=prev.get("day"), date_display=prev["date_display"],
                       is_same_day=True, is_approximate=prev.get("is_approximate", False),
                       fuzzy_modifier=prev.get("fuzzy_modifier"))
    if marker == "同月":
        month = prev.get("month")
        if month and not prev.get("date_end") and not prev.get("date_list"):
            return _result(year, raw, "relative", month=month,
                           date_display=f"{year}年{month}月",
                           is_approximate=prev.get("is_approximate", False))
    if marker == "同旬":
        month, period = prev.get("month"), prev.get("ten_day_period")
        if month and period:
            return _result(year, raw, "relative", month=month, ten_day_period=period,
                           date_display=f"{year}年{month}月{period}",
                           is_approximate=prev.get("is_approximate", False))
    if marker == "同季" and prev.get("season"):
        season = prev["season"]
        return _result(year, raw, "relative", season=season,
                       date_display=f"{year}年{season}",
                       is_approximate=prev.get("is_approximate", False))
    return _result(year, raw, "relative", is_approximate=True)


def resolve_date(date_raw, file_year, prev_resolved=None):
    """Return normalized fields; unknown or ambiguous dates retain their raw display."""
    raw = date_raw.strip()
    year = file_year
    if raw in {"同日", "同月", "同旬", "同季", "本月"}:
        return _relative(raw, year, prev_resolved)
    m = re.fullmatch(r"(\d{4})年[—一–-](\d{4})年", raw)
    if m:
        start, end = map(int, m.groups())
        if 1 <= start <= end <= 9999:
            return _result(start, "", "range", date_display=raw,
                           date_end=dict(year=end, month=None, day=None))
        return _unknown(year, raw)
    m = re.fullmatch(r"(\d{4})年(.*)", raw)
    if m:
        year, raw = int(m[1]), m[2]
    if not 1 <= year <= 9999:
        return _unknown(file_year, date_raw)
    if not raw or raw in _YEAR_MARKERS:
        return _result(year, "", is_approximate=bool(raw))
    m = re.fullmatch(r"(?:本年)?" + _SEASON, raw)
    if m:
        return _result(year, m[1], "season", season=m[1])
    m = re.fullmatch(r"(\d{1,2})月底[（(]或(\d{1,2})月初[）)]", raw)
    if m:
        first, last = map(int, m.groups())
        end_year = year + int(last < first)
        if _valid(year, first) and _valid(end_year, last):
            return _result(year, raw, "fuzzy", month=first, ten_day_period="底",
                           is_approximate=True, fuzzy_modifier="或",
                           date_end=dict(year=end_year, month=last, day=None))
        return _unknown(year, raw)
    m = re.fullmatch(_FULL + r"[—一–-](?:(\d{4})年)?(?:(\d{1,2})月)?(\d{1,2})日", raw)
    if m:
        start_month, start_day = int(m[1]), int(m[2])
        end_month, end_day = int(m[4] or start_month), int(m[5])
        end_year = int(m[3]) if m[3] else year + int(end_month < start_month)
        if (_valid(year, start_month, start_day) and _valid(end_year, end_month, end_day)
                and (end_year, end_month, end_day) >= (year, start_month, start_day)):
            return _result(year, raw, "range", month=start_month, day=start_day,
                           date_end=dict(year=end_year, month=end_month, day=end_day))
        return _unknown(year, raw)
    m = re.fullmatch(r"(\d{1,2})月[—一–-](\d{1,2})月", raw)
    if m:
        first, last = map(int, m.groups())
        end_year = year + int(last < first)
        if _valid(year, first) and _valid(end_year, last):
            return _result(year, raw, "range", month=first,
                           date_end=dict(year=end_year, month=last, day=None))
        return _unknown(year, raw)
    if re.search(r"[、，]", raw):
        parts = re.split(r"[、，]", raw)
        dates = []
        month = None
        for part in parts:
            m = re.fullmatch(r"(?:(\d{1,2})月)?(\d{1,2})日", part)
            if not m:
                break
            month = int(m[1]) if m[1] else month
            day = int(m[2])
            if month is None or not _valid(year, month, day):
                break
            dates.append(f"{year:04d}-{month:02d}-{day:02d}")
        if len(dates) == len(parts):
            return _result(year, raw, "list", month=int(dates[0][5:7]),
                           day=int(dates[0][8:]), date_list=dates)
        months = [re.fullmatch(r"(\d{1,2})月", part) for part in parts]
        if all(months) and all(_valid(year, int(m[1])) for m in months):
            return _result(year, raw, "list", month=int(months[0][1]),
                           date_list=[f"{year:04d}-{int(m[1]):02d}" for m in months])
        return _unknown(year, raw)
    m = re.fullmatch(_FULL + _FUZZY + "?", raw)
    if m:
        month, day, fuzzy = int(m[1]), int(m[2]), m[3]
        if _valid(year, month, day):
            return _result(year, raw, "full", month=month, day=day,
                           is_approximate=bool(fuzzy), fuzzy_modifier=fuzzy)
        return _unknown(year, raw)
    m = re.fullmatch(r"(\d{1,2})月" + _PERIOD + _FUZZY + "?", raw)
    if m:
        month, period, fuzzy = int(m[1]), m[2], m[3]
        if _valid(year, month):
            return _result(year, raw, "period", month=month, ten_day_period=period,
                           is_approximate=bool(fuzzy), fuzzy_modifier=fuzzy)
        return _unknown(year, raw)
    m = re.fullmatch(r"(\d{1,2})月" + _FUZZY + "?", raw)
    if m:
        month, fuzzy = int(m[1]), m[2]
        if _valid(year, month):
            return _result(year, raw, "fuzzy" if fuzzy else "month", month=month,
                           is_approximate=bool(fuzzy), fuzzy_modifier=fuzzy)
        return _unknown(year, raw)
    return _unknown(year, raw)
