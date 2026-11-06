"""Synthetic cached-cell books only; no proprietary workbook or operating DB."""
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import io
import json
from types import SimpleNamespace

import pytest

from collectors import aaii_xls as native
from collectors.aaii import AAIIError

RAW = native.OLE_MAGIC + b"\0" * (512 - len(native.OLE_MAGIC))
STAMP = "2026-11-06T04:00:00+00:00"


def serial(day):
    return float((datetime.fromisoformat(day) - datetime(1899, 12, 30)).days)


def number(value):
    return SimpleNamespace(ctype=2, value=value)


def missing():
    return SimpleNamespace(ctype=0, value="")


def date_cell(day):
    return SimpleNamespace(ctype=3, value=serial(day))


def row(day, bull=.3, neutral=.2, bear=.5, cached=None):
    return [date_cell(day), number(bull), number(neutral), number(bear), missing(), missing(),
            number(bull-bear if cached is None else cached)]


class Sheet:
    def __init__(self, rows):
        self.rows = [[missing() for _ in range(7)] for _ in range(5)] + rows
        for (r, c), text in native._HEADERS.items():
            self.rows[r][c] = SimpleNamespace(ctype=1, value=text)
        self.nrows, self.ncols = len(self.rows), 7

    def cell(self, row, column):
        return self.rows[row][column]

    def row_len(self, row):
        return len(self.rows[row])


class Book:
    def __init__(self, sheet):
        self.sheet, self.biff_version, self.datemode, self.released = sheet, 80, 0, False
        self.names = ["SENTIMENT", "CHART"]

    def sheet_names(self):
        return self.names

    def sheet_by_name(self, name):
        assert name == "SENTIMENT"
        return self.sheet

    def release_resources(self):
        self.released = True


class Reader:
    __version__ = "2.0.2"
    error_text_from_code = {42: "#N/A"}

    def __init__(self, book):
        self.book, self.open_arguments = book, []

    def open_workbook(self, **kwargs):
        self.open_arguments.append(kwargs)
        return self.book

    def xldate_as_datetime(self, value, mode):
        return datetime(1899, 12, 30) + timedelta(days=value) + (timedelta(days=1462) if mode else timedelta())


def prepare(monkeypatch, rows=None):
    rows = rows or [row("2026-10-29"), row("2026-11-05", .341014, .175115, .483871, -.142857)]
    sheet = Sheet(rows)
    book = Book(sheet)
    reader = Reader(book)
    monkeypatch.setattr(native, "_load_reader", lambda: reader)
    return sheet, book, reader


def parse():
    return native.parse_native_candidate(RAW, retrieved_at=STAMP)


def test_exact_underlying_precision_dates_and_raw_source_binding(monkeypatch):
    sheet, book, reader = prepare(monkeypatch)
    result = parse()
    selected = result["selected"]
    assert result["raw_sha256"] == hashlib.sha256(RAW).hexdigest()
    assert result["schema"] == "NATIVE_XLS_REPORTED_V1" and result["scale"] == "fraction"
    assert selected["reported_date"] == "2026-11-05" and selected["source_row"] == 7
    assert selected["bullish"] == 34.1014 and selected["bearish"] == 48.3871 and selected["value"] == -14.2857
    assert selected["observation_date"] is None and selected["publication_at"] is None
    assert selected["native_row"]["cells"]["B"]["decimal"] == "0.341014"
    assert selected["native_row"]["cells"]["B"]["binary64_hex"] == float(.341014).hex()
    assert result["authority"] == "CANDIDATE_ONLY" and not result["canonical_write"] and not result["origin_authenticated"]
    assert result["native_quality"]["diagnostic_assumptions_not_approved_policy"]
    assert not result["native_quality"]["automatic_transition_allowed"] and not result["native_quality"]["manual_form_removal_allowed"]
    assert [r["reported_date"] for r in result["observations"]] == ["2026-11-05", "2026-10-29"]
    assert reader.open_arguments[0]["file_contents"] is RAW
    assert reader.open_arguments[0]["ragged_rows"] is True and reader.open_arguments[0]["on_demand"] is True
    assert isinstance(reader.open_arguments[0]["logfile"], io.StringIO) and book.released
    assert parse() == result  # artifact verification can deterministically reparse.


@pytest.mark.parametrize("raw", [b"", b"PK\x03\x04" + b"0" * 508, b"not xls", RAW[:-1], RAW * 4097],
                         ids=["empty", "xlsx", "text", "partial_sector", "over_size"])
def test_wrong_container_and_size_fail_before_reader(monkeypatch, raw):
    monkeypatch.setattr(native, "_load_reader", lambda: (_ for _ in ()).throw(AssertionError("must not load")))
    with pytest.raises(AAIIError):
        native.parse_native_candidate(raw, retrieved_at=STAMP)


@pytest.mark.parametrize("mutation,code", [
    (lambda s,b: setattr(b, "biff_version", 70), "BIFF8"),
    (lambda s,b: setattr(b, "names", ["Sheet1"]), "SHEET_OR_DATE_MODE"),
    (lambda s,b: setattr(b, "names", ["SENTIMENT", "SENTIMENT"]), "SHEET_OR_DATE_MODE"),
    (lambda s,b: setattr(b, "datemode", 2), "SHEET_OR_DATE_MODE"),
    (lambda s,b: setattr(b, "datemode", True), "SHEET_OR_DATE_MODE"),
    (lambda s,b: setattr(s, "nrows", 5001), "SHEET_SIZE_LIMIT"),
    (lambda s,b: setattr(s, "ncols", 65), "SHEET_SIZE_LIMIT"),
    (lambda s,b: setattr(s.rows[3][1], "value", "Bulls"), "HEADERS_CHANGED"),
    (lambda s,b: setattr(s.rows[6][0], "value", serial("2026-10-29")), "DUPLICATE_OR_UNORDERED"),
    (lambda s,b: setattr(s.rows[6][0], "value", serial("2026-10-28")), "DUPLICATE_OR_UNORDERED"),
    (lambda s,b: setattr(s.rows[6][0], "value", serial("2026-11-07")), "FUTURE_REPORTED"),
    (lambda s,b: setattr(s.rows[6][0], "value", float("nan")), "NATIVE_DATE_INVALID"),
    (lambda s,b: setattr(s.rows[6][0], "value", serial("2026-11-05")+.5), "NATIVE_DATE_INVALID"),
    (lambda s,b: setattr(s.rows[5][0], "ctype", 2), "NATIVE_DATE_CELL_REQUIRED"),
])
def test_structure_dates_and_bounds_fail_closed_and_close_book(monkeypatch, mutation, code):
    sheet, book, reader = prepare(monkeypatch)
    mutation(sheet, book)
    with pytest.raises(AAIIError, match=code):
        parse()
    assert book.released


@pytest.mark.parametrize("replacement,code", [
    (missing(), "NATIVE_MISSING_COMPONENT"),
    (SimpleNamespace(ctype=5,value=42), "NATIVE_COMPONENT_ERROR"),
    (SimpleNamespace(ctype=1,value="not a value"), "NATIVE_COMPONENT_NOT_NUMERIC"),
    (SimpleNamespace(ctype=4,value=1), "NATIVE_COMPONENT_NOT_NUMERIC"),
    (number(float("nan")), "NATIVE_COMPONENT_NOT_FINITE"),
    (number(float("inf")), "NATIVE_COMPONENT_NOT_FINITE"),
    (number(-.1), "NATIVE_COMPONENT_OUT_OF_RANGE"),
    (number(1.1), "NATIVE_COMPONENT_OUT_OF_RANGE"),
])
def test_older_bad_row_is_preserved_and_latest_bad_never_falls_back(monkeypatch, replacement, code):
    sheet, book, reader = prepare(monkeypatch)
    sheet.rows[5][1] = deepcopy(replacement)
    result = parse()
    old = result["observations"][1]
    assert not old["valid_candidate"] and old["value"] is None and old["bullish"] is None
    assert code in old["native_row"]["quality_codes"]
    assert result["native_quality"]["flagged_rows"] == 1
    assert not result["native_quality"]["history_complete_without_flags"]
    assert len(result["observations"]) == 2
    json.dumps(result,allow_nan=False)  # preserve non-finite raw representations safely.
    sheet.rows[5][1] = number(.3)
    sheet.rows[6][1] = deepcopy(replacement)
    with pytest.raises(AAIIError, match="NATIVE_LATEST_ROW_INVALID"):
        parse()


def test_older_sum_and_cached_spread_conflicts_are_preserved_not_normalized(monkeypatch):
    rows = [row("2026-10-08", .402524, .207627, .389831),
            row("2026-10-15", .3, .2, .5, .1),
            row("2026-11-05", .341014, .175115, .483871, -.142857)]
    prepare(monkeypatch, rows)
    result = parse()
    quality = result["native_quality"]
    assert quality["component_rows"] == 3 and quality["candidate_valid_rows"] == 1 and quality["flagged_rows"] == 2
    assert quality["sum_diagnostic_conflict_rows"] == 1 and quality["cached_spread_conflict_rows"] == 1
    oldest = result["observations"][-1]
    assert oldest["native_row"]["sum_error_fraction"] == "-0.000018"
    assert oldest["source_values"] == ["0.402524", "0.207627", "0.389831"]
    assert oldest["value"] is None and "NATIVE_SUM_DIAGNOSTIC_CONFLICT" in oldest["native_row"]["quality_codes"]


def test_missing_cached_spread_rejects_latest(monkeypatch):
    sheet, _, _ = prepare(monkeypatch)
    sheet.rows[6][6] = missing()
    with pytest.raises(AAIIError, match="NATIVE_LATEST_ROW_INVALID"):
        parse()


@pytest.mark.parametrize("column,value", [(2,.1),(6,.1)],ids=["latest_sum","latest_cached_spread"])
def test_latest_diagnostic_conflict_does_not_choose_older_valid_row(monkeypatch,column,value):
    sheet, _, _ = prepare(monkeypatch)
    sheet.rows[6][column] = number(value)
    with pytest.raises(AAIIError,match="NATIVE_LATEST_ROW_INVALID"):
        parse()


@pytest.mark.parametrize("kind,value",[(2,46332.),(0,"")],ids=["date_format_drift","date_missing"])
def test_new_trailing_row_with_ambiguous_date_cannot_hide_behind_previous_date(monkeypatch,kind,value):
    sheet, _, _ = prepare(monkeypatch)
    values=row("2026-11-06")
    values[0]=SimpleNamespace(ctype=kind,value=value)
    sheet.rows.append(values)
    sheet.nrows+=1
    with pytest.raises(AAIIError,match="NATIVE_DATE_CELL_REQUIRED"):
        parse()


@pytest.mark.parametrize("text",["Nov 6, 2026","11/06/2026","2026.11.06","not a known footer"])
@pytest.mark.parametrize("blank",[False,True],ids=["adjacent","after_blank"])
def test_unknown_text_dated_trailing_observation_never_chooses_older_date(monkeypatch,text,blank):
    sheet, _, _ = prepare(monkeypatch)
    if blank:
        sheet.rows.append([missing() for _ in range(7)])
    values=row("2026-11-06")
    values[0]=SimpleNamespace(ctype=1,value=text)
    sheet.rows.append(values)
    sheet.nrows=len(sheet.rows)
    with pytest.raises(AAIIError,match="NATIVE_DATE_CELL_REQUIRED"):
        parse()


def test_only_declared_footer_after_its_boundary_is_allowed(monkeypatch):
    sheet, _, _ = prepare(monkeypatch)
    sheet.rows.append([missing() for _ in range(7)])
    marker=[missing() for _ in range(7)]
    marker[0]=SimpleNamespace(ctype=1,value="Observations over life of survey")
    sheet.rows.append(marker)
    for label in ("Avg","STD","Avg + Std","Avg - Std","Count","Max","Min",
                  "Max '25","Min '87","Avg. '89","Avg '25","Std Dev '24","Count '25"):
        values=row("2026-11-06")
        values[0]=SimpleNamespace(ctype=1,value=label)
        sheet.rows.append(values)
    sheet.nrows=len(sheet.rows)
    assert parse()["selected"]["reported_date"]=="2026-11-05"
    assert len(parse()["observations"])==2
    # A date-looking label remains invalid inside the legitimate footer too.
    sheet.rows[-1][0].value="11/06/2026"
    with pytest.raises(AAIIError,match="NATIVE_DATE_CELL_REQUIRED"):
        parse()


def test_footer_label_before_marker_or_inside_dated_table_is_invalid(monkeypatch):
    sheet, _, _ = prepare(monkeypatch)
    extra=row("2026-11-06")
    extra[0]=SimpleNamespace(ctype=1,value="Avg")
    sheet.rows.append(extra);sheet.nrows=len(sheet.rows)
    with pytest.raises(AAIIError,match="NATIVE_DATE_CELL_REQUIRED"):
        parse()
    sheet.rows.pop();sheet.nrows=len(sheet.rows)
    sheet.rows[5][0]=SimpleNamespace(ctype=1,value="Nov 1, 2026")
    with pytest.raises(AAIIError,match="NATIVE_DATE_CELL_REQUIRED"):
        parse()


def test_caller_year_and_invalid_retrieval_cannot_override_source_date(monkeypatch):
    _, _, reader = prepare(monkeypatch)
    with pytest.raises(AAIIError, match="NATIVE_REPORTED_YEAR_NOT_APPLICABLE"):
        native.parse_native_candidate(RAW,retrieved_at=STAMP,reported_year=2026)
    with pytest.raises(AAIIError, match="INVALID_RETRIEVED_AT"):
        native.parse_native_candidate(RAW,retrieved_at="2026-11-06")
    assert not reader.open_arguments


def test_no_dates_and_dated_row_limit_are_not_empty_success(monkeypatch):
    sheet, _, _ = prepare(monkeypatch)
    for values in sheet.rows[5:]:
        values[0] = missing()
    with pytest.raises(AAIIError, match="NATIVE_DATED_ROW_LIMIT"):
        parse()
    prepare(monkeypatch)
    monkeypatch.setattr(native,"MAX_ROWS",1)
    with pytest.raises(AAIIError, match="NATIVE_DATED_ROW_LIMIT"):
        parse()


def test_engine_errors_and_diagnostics_never_echo_untrusted_strings(monkeypatch):
    _, book, reader = prepare(monkeypatch)
    def fail(**kwargs):
        raise ValueError("PRIVATE_SENTINEL_IN_LIBRARY_ERROR")
    reader.open_workbook = fail
    with pytest.raises(AAIIError, match="^NATIVE_WORKBOOK_INVALID$") as error:
        parse()
    assert "PRIVATE" not in str(error.value)
    def warn(**kwargs):
        kwargs["logfile"].write("PRIVATE_SENTINEL")
        return book
    reader.open_workbook = warn
    with pytest.raises(AAIIError, match="^NATIVE_WORKBOOK_DIAGNOSTIC$") as error:
        parse()
    assert "PRIVATE" not in str(error.value)


def test_module_import_does_not_require_native_engine(monkeypatch):
    import importlib
    import sys
    monkeypatch.setitem(sys.modules,"xlrd",None)
    assert importlib.reload(native).SCHEMA == "NATIVE_XLS_REPORTED_V1"
    with pytest.raises(AAIIError,match="NATIVE_XLS_READER_UNAVAILABLE"):
        parse()


def test_reader_version_is_pinned_before_workbook_parse(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules,"xlrd",SimpleNamespace(__version__="2.0.1"))
    with pytest.raises(AAIIError,match="NATIVE_XLS_READER_VERSION"):
        native._load_reader()


def test_malformed_real_ole_reader_is_safe_and_no_formula_engine():
    pytest.importorskip("xlrd")
    with pytest.raises(AAIIError,match="^NATIVE_WORKBOOK_INVALID$"):
        native.parse_native_candidate(RAW,retrieved_at=STAMP)
