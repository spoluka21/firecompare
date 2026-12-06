"""Тести пакетного розрахунку ТО (Mode 5)"""
import io

import pandas as pd

from engine.maintenance_batch import (
    build_template_xlsx,
    read_objects_file,
    results_table,
    results_to_xlsx,
    run_batch,
    totals,
)
from engine.maintenance_calculator import (
    MaintenanceParams,
    SystemComposition,
    calculate_maintenance,
)


def test_template_roundtrip_matches_mode4():
    """Кожен рядок шаблону рахується точно так само, як у Mode 4"""
    df = read_objects_file(build_template_xlsx("ua"), "t.xlsx")
    rows = run_batch(df)
    assert len(rows) == 3 and all(not r.errors for r in rows)

    # Рядок 1 шаблону: 200 м², 5 км, 0.5 хибних, 0.1 пошкоджень, пультове
    expected = calculate_maintenance(MaintenanceParams(
        object_area_m2=200,
        composition=SystemComposition(has_monitoring=True),
        distance_km=5,
        n_false_alarms_month=0.5,
        n_damages_month=0.1,
    ))
    assert rows[0].result.breakdown == expected.breakdown


def test_en_template_reads():
    df = read_objects_file(build_template_xlsx("en"), "t.xlsx")
    rows = run_batch(df)
    assert all(not r.errors for r in rows)
    assert rows[2].result.params.composition.has_extinguish is True


def test_min_two_hours_and_empty_defaults():
    df = pd.DataFrame([{"name": "Кіоск", "area": 50}])
    rows = run_batch(df)
    b = rows[0].result.breakdown
    assert b.t_base == 2.0 and b.t_total == 2.0 and b.n_panels == 1


def test_errors_reported_per_row():
    df = pd.DataFrame([
        {"name": "OK", "area": "1 500", "monitoring": "+"},
        {"name": "Без площі", "area": None},
        {"name": "Кривий прапорець", "area": 300, "extinguish": "можливо"},
    ])
    rows = run_batch(df)
    assert rows[0].result is not None and rows[0].result.breakdown.n_panels == 2
    assert rows[1].result is None and "площ" in rows[1].errors[0].lower()
    assert rows[2].result is None and "можливо" in rows[2].errors[0]
    tab = results_table(rows)
    tot = totals(tab)
    assert tot["n_ok"] == 1 and tot["n_err"] == 2


def test_csv_semicolon_and_decimal_comma():
    csv = "Назва об'єкта;Площа, м²;Хибних спрацювань/міс;Пожежогасіння (так/ні)\nСклад;2500;0,5;так\n"
    df = read_objects_file(csv.encode("utf-8"), "baza.csv")
    rows = run_batch(df)
    r = rows[0].result
    assert r.params.n_false_alarms_month == 0.5 and r.params.composition.has_extinguish


def test_results_xlsx_has_totals():
    df = read_objects_file(build_template_xlsx("ua"), "t.xlsx")
    tab = results_table(run_batch(df))
    data = results_to_xlsx(tab)
    out = pd.read_excel(io.BytesIO(data), sheet_name=0)
    assert len(out) == 4  # 3 об'єкти + РАЗОМ
    assert abs(out.iloc[-1]["Ціна, ₴/міс"] - tab["price_month"].sum()) < 0.05


def test_per_object_memo_has_own_figures():
    import zipfile
    from docx import Document
    from engine.maintenance_batch import memo_docx_bytes, memos_zip_bytes, memo_filename

    rows = run_batch(read_objects_file(build_template_xlsx("ua"), "t.xlsx"))
    for r in rows:
        doc = Document(io.BytesIO(memo_docx_bytes(r)))
        text = "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
        assert r.name in text
        assert f"{r.result.breakdown.t_total:.2f}" in text
    z = zipfile.ZipFile(io.BytesIO(memos_zip_bytes(rows)))
    assert sorted(z.namelist()) == sorted(memo_filename(r) for r in rows)
    assert memo_filename(rows[0]) == "Memo_TO_002_Магазин Приклад.docx"
