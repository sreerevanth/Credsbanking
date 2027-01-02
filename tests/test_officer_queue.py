"""The officer queue: search, sort and CSV export, checked against the seeded demo files."""

import csv
import io
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from credsbanking import demo_seed, i18n, store
from ui.officer import CSV_FIELDS, queue_csv, search_queue, sort_queue

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def apps(tmp_path_factory):
    path = tmp_path_factory.mktemp("queue") / "queue.db"
    demo_seed.seed(path)
    return store.list_all(path)


def _names(apps):
    return [a["business_name"] for a in apps]


def _read_csv(data: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def _export(apps, lang="en"):
    return queue_csv(apps, i18n.section(lang, "officer")["cols"], store.STATUS_LABELS[lang])


@pytest.mark.parametrize("query, expected", [
    ("patel", ["Patel Fabrication"]),          # business name, any case
    ("  VARANASI ", ["Gopal Salon"]),          # district, extra spaces
    ("no such file", []),
])
def test_search_by_name_and_district(apps, query, expected):
    assert _names(search_queue(apps, query)) == expected


def test_search_by_reference(apps):
    ref = apps[3]["ref"]
    assert [a["ref"] for a in search_queue(apps, ref.lower())] == [ref]


def test_empty_search_keeps_every_file(apps):
    assert search_queue(apps, "  ") == apps


@pytest.mark.parametrize("order, field, highest_first", [
    ("newest", "created_at", True), ("oldest", "created_at", False),
    ("score_high", "score", True), ("score_low", "score", False),
    ("amount_high", "amount", True), ("amount_low", "amount", False),
])
def test_sort_orders(apps, order, field, highest_first):
    values = [a[field] for a in sort_queue(apps, order)]
    assert len(values) == len(apps)
    assert values == sorted(values, reverse=highest_first)


@pytest.mark.parametrize("order", ["score_high", "score_low"])
def test_files_without_a_value_sort_last(apps, order):
    unscored = {**apps[0], "ref": "CB-0000-00000", "score": None}
    assert sort_queue([unscored, *apps], order)[-1] is unscored


def test_csv_has_the_queue_with_plain_numbers(apps):
    rows = _read_csv(_export(apps))
    assert [r["Reference"] for r in rows] == [a["ref"] for a in apps]
    patel = next(r for r in rows if r["Business"] == "Patel Fabrication")
    assert patel["Amount"] == "650000" and patel["Status"] == "Sanctioned"


def test_csv_leaves_out_gender_and_social_category(apps):
    marked = [{**a, "gender": "GENDER-MARK", "social_category": "CATEGORY-MARK"} for a in apps]
    text = _export(marked).decode("utf-8-sig")
    assert "GENDER-MARK" not in text and "CATEGORY-MARK" not in text
    assert not {"gender", "social_category"} & set(CSV_FIELDS)


@pytest.mark.parametrize("name", ["=1+1", "+1", "-1", "@SUM(A1)", "  =1+1", "\t=1+1"])
def test_csv_does_not_export_formulas(apps, name):
    row = _read_csv(_export([{**apps[0], "business_name": name}]))[0]
    assert row["Business"] == "'" + name


def test_csv_opens_in_hindi(apps):
    data = _export(apps, "hi")
    assert data.startswith(b"\xef\xbb\xbf")
    assert "कारोबार" in _read_csv(data)[0]


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "ui.db"))
    monkeypatch.chdir(ROOT)

    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        st.session_state.setdefault("lang", "en")
        from ui import officer
        officer.render()

    return AppTest.from_function(script, default_timeout=60).run()


def test_page_searches_and_sorts_the_table(page):
    page.selectbox[0].select("amount_low").run()
    assert list(page.dataframe[0].value["Business"])[0] == "Gopal Salon"
    page.text_input(key="queue_search").input("rajkot").run()
    assert list(page.dataframe[0].value["Business"]) == ["Patel Fabrication"]
    page.text_input(key="queue_search").input("no such file").run()
    assert not page.exception and not page.dataframe
    assert page.info[0].value == "No files match."


def test_sorting_keeps_the_open_file_and_clears_the_old_row_selection(page):
    """Streamlit keeps a selection by row number, so the table must be a new widget once its rows move."""
    page.session_state["officer_sel"] = next(a["ref"] for a in store.list_all() if a["business_name"] == "Lakshmi Dairy")
    page.run()
    table = page.dataframe[0].proto.id
    page.run()
    assert page.dataframe[0].proto.id == table, "same rows, same table: the selection must survive a rerun"
    page.selectbox[0].select("amount_high").run()
    assert not page.exception
    assert page.dataframe[0].proto.id != table
    assert any("Lakshmi Dairy" in m.value and "cs-band" in m.value for m in page.markdown)


def test_sort_menu_follows_a_language_switch(page):
    """A menu that outlives the switch sends its old English label back, which is not a Hindi option."""
    page.selectbox[0].select("score_high").run()
    english = page.selectbox[0].proto.id
    page.session_state["lang"] = "hi"
    page.run()
    assert not page.exception
    assert page.selectbox[0].options[0] == i18n.section("hi", "officer")["sorts"]["newest"]
    assert page.selectbox[0].proto.id != english
