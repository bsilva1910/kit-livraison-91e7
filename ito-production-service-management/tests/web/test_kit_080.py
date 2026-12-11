"""ITO Production Service Management on the kit UI (as GovCo since 0.8.0): the grids, the windows, the file button and
the bar of filters are the kit's, with the same screens."""

from __future__ import annotations

from pathlib import Path

import pytest

STATIC = (
    Path(__file__).resolve().parents[2]
    / "apps"
    / "ito_production_service_management"
    / "ito_production_service_management"
    / "ui_web"
    / "static"
)
GRIDS = (("/admin/people", "people-list"),)


def test_every_list_is_a_data_grid_of_the_kit_with_all_its_lines(bpe_client):
    for address, table in GRIDS:
        page = bpe_client.get(address).text
        assert '<table class="table datagrid' in page and 'id="%s" data-datagrid' % table in page, address
        assert 'class="datagrid-bar"' in page and 'class="datagrid-col"' in page, address
        assert 'data-datagrid-clear="%s" disabled>Clear filters</button>' % table in page, address
        assert page.count("<tr data-datagrid-row") >= 1 and "data-grid" not in page and "col-head" not in page, address


def test_people_sends_every_person_as_a_line(bpe_client):
    page = bpe_client.get("/admin/people").text
    lines = page.count("<tr data-datagrid-row")
    assert (
        lines == page.count('name="uid" value="') - page.count('<input type="hidden" name="uid"', page.index('id="people-give"'))
        and lines == 4  # the four fictive people who hold a role; never the technical administrator (TECH_ADMINS)
    )


def test_the_audit_filters_like_the_grids(bpe_client):
    page = bpe_client.get("/admin/audit").text
    bar = page.split('<form method="get" class="filters" data-autosubmit>')[1].split("</form>")[0]
    for column in ("Topic", "Who"):
        assert '<option value="">%s</option>' % column in bar
    assert "Everything" not in bar and "Anybody" not in bar and ">Filter</button>" not in bar
    assert '<button type="button" class="btn btn-secondary" disabled>Clear filters</button>' in bar
    assert "Who changed what" not in page
    filtered = bpe_client.get("/admin/audit?topic=people").text
    assert '<a class="btn btn-secondary" href="/admin/audit">Clear filters</a>' in filtered


def test_the_file_button_of_data_copy_is_the_kits(tech_client):
    page = tech_client.get("/admin/loading/copy").text
    assert '<label class="btn file-pick">Try a copy<input type="file" name="file"' in page
    assert 'class="input" type="file"' not in page


def test_what_the_kit_carries_is_no_longer_written_by_ito_production_service_management():
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    style = (STATIC / "app.css").read_text(encoding="utf-8")
    for gone in ("window.confirm", "data-open-dialog", "data-grid", "data-viewer", "showModal(); });"):
        assert gone not in script, gone
    for gone in (
        ".col-head",
        ".grid-filters",
        ".grid-group-row",
        ".page dialog.modal",
        ".file-pick",
        ".stack-form {",
        ".cell-line",
        ".rag {",
        ".data-scroll",
        ".lead {",
        ".sticky-actions {",
        ".form-actions .form-delete",
    ):
        assert "\n" + gone not in style, gone


@pytest.mark.exigence("EX-014")
def test_every_grid_counts_its_lines_in_a_badge_of_its_bar(bpe_client):
    """The counter of GovCo ("en mode filtre 12/34 items"): put next to Clear filters of each grid, counted again when
    the kit draws the grid again."""
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "badge badge-neutral grid-count" in script
    assert 'shown + "/" + total + unit' in script and 'attributeFilter: ["hidden"]' in script
    for address, table in GRIDS:
        assert 'data-datagrid-clear="%s"' % table in bpe_client.get(address).text, address
