"""
ENGINE: Пакетний розрахунок ТО (Mode 5 — база об'єктів)

Кожен об'єкт бази рахується ТІЄЮ САМОЮ функцією calculate_maintenance(),
що й Mode 4. Будь-яка зміна базової моделі ТО автоматично змінює
результати по всій базі — окремої логіки розрахунку тут немає.

Функції:
- build_template_xlsx()   — Excel-шаблон для заповнення бази
- read_objects_file()     — читання заповненого шаблону (xlsx / csv)
- run_batch()             — розрахунок усіх об'єктів
- results_to_xlsx()       — вивантаження результатів в Excel
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from engine.maintenance_calculator import (
    MaintenanceParams,
    MaintenanceResult,
    SystemComposition,
    calculate_maintenance,
)


# ═══════════════════════════════════════════════════════════════════
# КОЛОНКИ ШАБЛОНУ
# ═══════════════════════════════════════════════════════════════════

# (ключ, заголовок UA, заголовок EN, тип, обов'язкова, значення за замовчуванням)
COLUMNS = [
    ("name", "Назва об'єкта", "Object name", "text", True, None),
    ("note", "Адреса / примітка", "Address / note", "text", False, ""),
    ("area", "Площа, м²", "Area, m²", "number", True, None),
    ("distance", "Відстань до сервісного центру, км", "Distance to service center, km", "number", False, 0.0),
    ("false_alarms", "Хибних спрацювань/міс", "False alarms/month", "number", False, 0.0),
    ("damages", "Пошкоджень/міс", "Damages/month", "number", False, 0.0),
    ("monitoring", "Пультове спостереження (так/ні)", "Monitoring (yes/no)", "bool", False, False),
    ("extinguish", "Пожежогасіння (так/ні)", "Fire extinguishing (yes/no)", "bool", False, False),
    ("smoke_vent", "Димовидалення (так/ні)", "Smoke ventilation (yes/no)", "bool", False, False),
    ("valves", "Керування клапанами (так/ні)", "Valves control (yes/no)", "bool", False, False),
    ("engineering", "Інженерні системи (так/ні)", "Engineering systems (yes/no)", "bool", False, False),
    ("discount", "Стратегічна знижка, %", "Strategic discount, %", "number", False, 0.0),
]

_TRUE = {"так", "т", "yes", "y", "1", "true", "+", "x", "х", "є", "да", "так.", "true."}
_FALSE = {"ні", "н", "no", "n", "0", "false", "-", "", "немає", "нет", "nan", "none"}

SAMPLE_ROWS = [
    ["Магазин «Приклад»", "м. Рівне", 200, 5, 0.5, 0.1, "так", "ні", "ні", "ні", "ні", 0],
    ["Офісна будівля", "м. Рівне", 2500, 10, 1, 0.3, "так", "ні", "так", "так", "ні", 0],
    ["Складський комплекс", "Рівненський р-н", 9000, 25, 2, 0.5, "так", "так", "так", "так", "так", 5],
]


def _norm_header(s) -> str:
    return " ".join(str(s).strip().lower().replace("\n", " ").split())


def _header_map() -> dict[str, str]:
    """Заголовок (UA/EN, без регістру) → ключ"""
    m = {}
    for key, ua, en, *_ in COLUMNS:
        m[_norm_header(ua)] = key
        m[_norm_header(en)] = key
        m[_norm_header(ua.split(" (")[0].split(",")[0])] = key  # скорочений заголовок
        m[key] = key
    return m


# ═══════════════════════════════════════════════════════════════════
# ШАБЛОН
# ═══════════════════════════════════════════════════════════════════


def build_template_xlsx(lang: str = "ua") -> bytes:
    """Excel-шаблон: аркуш «Об'єкти» з прикладами + аркуш «Інструкція»"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    hdr_idx = 1 if lang == "ua" else 2
    yes, no = ("так", "ні") if lang == "ua" else ("yes", "no")

    wb = Workbook()
    ws = wb.active
    ws.title = "Об'єкти" if lang == "ua" else "Objects"

    headers = [c[hdr_idx] for c in COLUMNS]
    ws.append(headers)
    for row in SAMPLE_ROWS:
        r = list(row)
        if lang != "ua":
            r = [{"так": yes, "ні": no}.get(v, v) if isinstance(v, str) else v for v in r]
        ws.append(r)

    head_fill = PatternFill("solid", fgColor="1F3864")
    for i, col in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[cell.column_letter].width = 30 if col[0] in ("name", "note") else 17
    ws.row_dimensions[1].height = 48
    ws.freeze_panes = "B2"

    # Випадаючий список так/ні для логічних колонок (до 2000 рядків)
    dv = DataValidation(type="list", formula1=f'"{yes},{no}"', allow_blank=True)
    ws.add_data_validation(dv)
    for i, col in enumerate(COLUMNS, start=1):
        if col[3] == "bool":
            letter = ws.cell(row=1, column=i).column_letter
            dv.add(f"{letter}2:{letter}2001")

    # Інструкція
    wi = wb.create_sheet("Інструкція" if lang == "ua" else "Instructions")
    if lang == "ua":
        lines = [
            "Як заповнити базу об'єктів",
            "",
            "1. Один рядок — один об'єкт. Приклади в рядках 2–4 можна видалити або замінити.",
            "2. Обов'язкові колонки: «Назва об'єкта» і «Площа, м²». Решта — за потреби (порожнє = 0 / ні).",
            "3. Склад СПЗ: «так» або «ні» (можна також 1/0, +/−). ПС + СОУЕ враховуються завжди.",
            "4. Хибних спрацювань і пошкоджень — середнє на місяць, можна дробове (0,5 = раз на 2 місяці).",
            "5. Не змінюйте назви колонок у першому рядку — за ними застосунок розпізнає дані.",
            "6. Збережіть файл і завантажте його в FireCompare → Mode 5.",
            "",
            "Розрахунок кожного об'єкта виконується за тією ж моделлю, що й Mode 4 (калькулятор ТО).",
        ]
    else:
        lines = [
            "How to fill in the object database",
            "",
            "1. One row = one object. Sample rows 2–4 may be deleted or replaced.",
            "2. Required: 'Object name' and 'Area, m²'. Others are optional (empty = 0 / no).",
            "3. System composition: 'yes' or 'no' (1/0, +/- also accepted). PS + SOUE always included.",
            "4. False alarms and damages — monthly average, fractions allowed.",
            "5. Do not rename the header row.",
            "6. Save and upload into FireCompare → Mode 5.",
            "",
            "Each object is calculated with the same model as Mode 4 (maintenance calculator).",
        ]
    for ln in lines:
        wi.append([ln])
    wi["A1"].font = Font(bold=True, size=13)
    wi.column_dimensions["A"].width = 110

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ═══════════════════════════════════════════════════════════════════
# ЧИТАННЯ ФАЙЛУ
# ═══════════════════════════════════════════════════════════════════


def read_objects_file(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Читає xlsx/xls/csv у DataFrame з ключами колонок замість заголовків.

    Викидає ValueError з поясненням, якщо немає обов'язкових колонок.
    """
    name = filename.lower()
    if name.endswith(".csv"):
        raw = None
        for enc in ("utf-8-sig", "cp1251"):
            for sep in (",", ";", "\t"):
                try:
                    df = pd.read_csv(io.BytesIO(file_bytes), sep=sep, encoding=enc, dtype=object)
                    if df.shape[1] > 2:
                        raw = df
                        break
                except Exception:
                    continue
            if raw is not None:
                break
        if raw is None:
            raise ValueError("Не вдалося прочитати CSV-файл")
    else:
        raw = pd.read_excel(io.BytesIO(file_bytes), sheet_name=0, dtype=object)

    hmap = _header_map()
    rename = {}
    for col in raw.columns:
        key = hmap.get(_norm_header(col))
        if key and key not in rename.values():
            rename[col] = key
    df = raw.rename(columns=rename)
    keep = [c for c in df.columns if c in {k for k, *_ in COLUMNS}]
    df = df[keep]

    missing = [ua for key, ua, _en, _t, req, _d in COLUMNS if req and key not in df.columns]
    if missing:
        raise ValueError("У файлі немає обов'язкових колонок: " + ", ".join(missing))

    # Прибираємо повністю порожні рядки
    df = df.dropna(how="all")
    df = df[~df.apply(lambda r: all(_is_blank(v) for v in r), axis=1)]
    return df.reset_index(drop=True)


def _is_blank(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and not v.strip()


def _to_number(v, default):
    if _is_blank(v):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    s = s.rstrip("%")
    return float(s)  # ValueError, якщо не число


def _to_bool(v, default=False) -> bool:
    if _is_blank(v):
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v) != 0
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    raise ValueError(f"незрозуміле значення «{v}» (очікується так/ні)")


# ═══════════════════════════════════════════════════════════════════
# РОЗРАХУНОК
# ═══════════════════════════════════════════════════════════════════


@dataclass
class BatchRow:
    row_no: int  # номер рядка в Excel (з урахуванням заголовка)
    name: str
    note: str = ""
    result: Optional[MaintenanceResult] = None
    errors: list[str] = field(default_factory=list)


def row_to_params(row: dict) -> MaintenanceParams:
    """Один рядок бази → MaintenanceParams (ті самі параметри, що в Mode 4).

    Фінансові параметри не передаються — беруться дефолти моделі (як у Mode 4).
    """
    errs = []

    def num(key, default):
        try:
            return _to_number(row.get(key), default)
        except (ValueError, TypeError):
            errs.append(f"{_label(key)}: «{row.get(key)}» — не число")
            return default

    def flag(key):
        try:
            return _to_bool(row.get(key))
        except ValueError as e:
            errs.append(f"{_label(key)}: {e}")
            return False

    area = num("area", None)
    if area is None:
        errs.append("Не вказано площу")
    elif area <= 0:
        errs.append("Площа має бути більшою за 0")

    distance = num("distance", 0.0)
    n_false = num("false_alarms", 0.0)
    n_dmg = num("damages", 0.0)
    discount = num("discount", 0.0)
    for key, val in (("distance", distance), ("false_alarms", n_false), ("damages", n_dmg)):
        if val is not None and val < 0:
            errs.append(f"{_label(key)}: від'ємне значення")
    if discount is not None and not (0 <= discount <= 50):
        errs.append(f"{_label('discount')}: допустимо 0–50 %")

    composition = SystemComposition(
        has_monitoring=flag("monitoring"),
        has_extinguish=flag("extinguish"),
        has_smoke_vent=flag("smoke_vent"),
        has_valves=flag("valves"),
        has_engineering_systems=flag("engineering"),
    )

    if errs:
        raise ValueError("; ".join(errs))

    return MaintenanceParams(
        object_area_m2=area,
        composition=composition,
        distance_km=distance,
        n_false_alarms_month=n_false,
        n_damages_month=n_dmg,
        strategic_discount_pct=discount,
    )


def _label(key: str) -> str:
    for k, ua, *_ in COLUMNS:
        if k == key:
            return ua
    return key


def run_batch(df: pd.DataFrame) -> list[BatchRow]:
    """Розраховує кожен рядок функцією calculate_maintenance() (модель Mode 4)"""
    rows: list[BatchRow] = []
    for i, rec in enumerate(df.to_dict(orient="records")):
        name = "" if _is_blank(rec.get("name")) else str(rec.get("name")).strip()
        note = "" if _is_blank(rec.get("note")) else str(rec.get("note")).strip()
        br = BatchRow(row_no=i + 2, name=name or f"Об'єкт у рядку {i + 2}", note=note)
        try:
            params = row_to_params(rec)
            br.result = calculate_maintenance(params)
        except ValueError as e:
            br.errors.append(str(e))
        except Exception as e:  # захист від несподіваних даних
            br.errors.append(f"Помилка розрахунку: {e}")
        rows.append(br)
    return rows


# Колонки таблиці результатів: (ключ, UA, EN, формат)
RESULT_COLUMNS = [
    ("row_no", "Рядок", "Row", "int"),
    ("name", "Об'єкт", "Object", "text"),
    ("note", "Примітка", "Note", "text"),
    ("area", "Площа, м²", "Area, m²", "int"),
    ("composition", "Склад СПЗ", "System composition", "text"),
    ("n_panels", "ППКП, шт", "Panels", "int"),
    ("t_base", "База ТО, год", "Base, h", "h"),
    ("k", "K складності", "Complexity K", "k"),
    ("t_planned", "Планове ТО, год", "Planned, h", "h"),
    ("t_travel", "Дорога, год", "Travel, h", "h"),
    ("t_false", "Хибні, год", "False alarms, h", "h"),
    ("t_damages", "Пошкодження, год", "Damages, h", "h"),
    ("t_total", "Разом, люд.-год/міс", "Total, man-h/month", "h"),
    ("cost_own", "Собівартість, ₴/міс", "Own cost, ₴/month", "uah"),
    ("discount", "Знижка, ₴", "Discount, ₴", "uah"),
    ("price_month", "Ціна, ₴/міс", "Price, ₴/month", "uah"),
    ("price_year", "Ціна, ₴/рік", "Price, ₴/year", "uah"),
    ("status", "Статус / помилка", "Status / error", "text"),
]

_SUM_KEYS = ("area", "n_panels", "t_base", "t_planned", "t_travel", "t_false",
             "t_damages", "t_total", "cost_own", "discount", "price_month", "price_year")


def results_table(rows: list[BatchRow], lang: str = "ua") -> pd.DataFrame:
    """Таблиця результатів (ключі колонок). Рядки з помилками — з порожніми числами."""
    data = []
    for r in rows:
        rec = {"row_no": r.row_no, "name": r.name, "note": r.note}
        if r.result is not None:
            b = r.result.breakdown
            p = r.result.params
            rec.update(
                area=p.object_area_m2,
                composition=p.composition.composition_label(lang=lang),
                n_panels=b.n_panels,
                t_base=b.t_base,
                k=b.complexity_k,
                t_planned=b.t_planned,
                t_travel=b.t_travel_planned,
                t_false=b.t_false_alarms,
                t_damages=b.t_damages,
                t_total=b.t_total,
                cost_own=b.cost_own_total,
                discount=b.discount_uah,
                price_month=b.price_final_month,
                price_year=b.price_final_year,
                status="OK",
            )
        else:
            rec["status"] = "; ".join(r.errors)
        data.append(rec)
    return pd.DataFrame(data, columns=[c[0] for c in RESULT_COLUMNS])


def totals(df: pd.DataFrame) -> dict:
    ok = df[df["status"] == "OK"]
    out = {k: float(pd.to_numeric(ok[k], errors="coerce").sum()) for k in _SUM_KEYS}
    out["n_ok"] = int(len(ok))
    out["n_err"] = int(len(df) - len(ok))
    return out


def results_to_xlsx(df: pd.DataFrame, lang: str = "ua") -> bytes:
    """Excel з результатами: аркуш «Результати» + підсумковий рядок + «Параметри моделі»"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from engine.maintenance_calculator import (
        DEFAULT_ADMIN_RATE, DEFAULT_FUEL_CONSUMPTION, DEFAULT_FUEL_PRICE,
        DEFAULT_MARKUP, DEFAULT_PLANNED_VISITS, DEFAULT_SALARY_UAH,
        DEFAULT_TAX_RATE, DEFAULT_WORK_HOURS, T_APS_BASE_H,
        T_APS_PER_EXTRA_UNIT_H, T_PER_PANEL_H,
    )

    idx = 1 if lang == "ua" else 2
    wb = Workbook()
    ws = wb.active
    ws.title = "Результати" if lang == "ua" else "Results"
    ws.append([c[idx] for c in RESULT_COLUMNS])

    for rec in df.to_dict(orient="records"):
        row = []
        for key, *_rest in RESULT_COLUMNS:
            v = rec.get(key)
            if isinstance(v, float) and math.isnan(v):
                v = None
            row.append(v)
        ws.append(row)

    tot = totals(df)
    total_row = []
    for key, *_rest in RESULT_COLUMNS:
        if key == "name":
            total_row.append(("РАЗОМ" if lang == "ua" else "TOTAL") + f" ({tot['n_ok']})")
        elif key in _SUM_KEYS:
            total_row.append(round(tot[key], 2))
        else:
            total_row.append(None)
    ws.append(total_row)

    fmt = {"int": "#,##0", "h": "0.00", "k": "0.00", "uah": "#,##0.00", "text": "@"}
    head_fill = PatternFill("solid", fgColor="1F3864")
    for i, (key, ua, en, kind) in enumerate(RESULT_COLUMNS, start=1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[c.column_letter].width = {
            "name": 30, "note": 22, "composition": 34, "status": 40}.get(key, 13)
        for r in range(2, ws.max_row + 1):
            ws.cell(row=r, column=i).number_format = fmt[kind]
    for i in range(1, len(RESULT_COLUMNS) + 1):
        ws.cell(row=ws.max_row, column=i).font = Font(bold=True)
        ws.cell(row=ws.max_row, column=i).fill = PatternFill("solid", fgColor="E7EEF8")
    ws.row_dimensions[1].height = 45
    ws.freeze_panes = "C2"

    wp = wb.create_sheet("Параметри моделі" if lang == "ua" else "Model parameters")
    rate = DEFAULT_SALARY_UAH * (1 + DEFAULT_TAX_RATE) / DEFAULT_WORK_HOURS
    params = [
        ("Модель розрахунку", "Mode 4 (калькулятор ТО FireCompare)"),
        ("ТО ППКП", f"{T_PER_PANEL_H} год × 1 умовний ППКП на кожні 1000 м²"),
        ("ТО АПС", f"{T_APS_BASE_H} год + {T_APS_PER_EXTRA_UNIT_H} год на кожні наступні 1000 м²"),
        ("Планових візитів", f"{DEFAULT_PLANNED_VISITS} на місяць"),
        ("Ставка години", f"{rate:.2f} ₴ ({DEFAULT_SALARY_UAH:,} ₴ × {1 + DEFAULT_TAX_RATE:.2f} / {DEFAULT_WORK_HOURS} год)"),
        ("Транспорт", f"{DEFAULT_FUEL_CONSUMPTION} л/100 км × {DEFAULT_FUEL_PRICE} ₴/л × 2 (з амортизацією)"),
        ("Адміністративні витрати", f"{DEFAULT_ADMIN_RATE * 100:.0f}% від оплати праці"),
        ("Націнка", f"{DEFAULT_MARKUP * 100:.0f}%"),
    ]
    wp.append(["Параметр", "Значення"])
    for p in params:
        wp.append(list(p))
    wp["A1"].font = wp["B1"].font = Font(bold=True)
    wp.column_dimensions["A"].width = 28
    wp.column_dimensions["B"].width = 80

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ═══════════════════════════════════════════════════════════════════
# МЕМОРАНДУМИ ПО ОБ'ЄКТАХ
# ═══════════════════════════════════════════════════════════════════


def safe_filename(name: str, max_len: int = 60) -> str:
    """Назва файлу лише з літер, цифр, пробілів і . _ -"""
    cleaned = "".join(ch if (ch.isalnum() or ch in " ._-") else " " for ch in name)
    cleaned = " ".join(cleaned.split())[:max_len].strip(" .")
    return cleaned or "object"


def memo_filename(row: BatchRow, lang: str = "ua") -> str:
    prefix = "Memo_TO" if lang == "ua" else "Memo_Maintenance"
    return f"{prefix}_{row.row_no:03d}_{safe_filename(row.name)}.docx"


def memo_docx_bytes(row: BatchRow, lang: str = "ua") -> bytes:
    """DOCX-меморандум по одному об'єкту — той самий експортер, що й у Mode 4"""
    import os
    import tempfile

    from engine.maintenance_docx_exporter import export_maintenance_memo_to_docx

    if row.result is None:
        raise ValueError("Об'єкт не розраховано — меморандум неможливий")
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    try:
        export_maintenance_memo_to_docx(
            row.result, path, language=lang,
            object_name=row.name, object_note=row.note or None,
        )
        with open(path, "rb") as f:
            return f.read()
    finally:
        os.unlink(path)


def memos_zip_bytes(rows: list[BatchRow], lang: str = "ua") -> bytes:
    """ZIP з меморандумами по всіх розрахованих об'єктах"""
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in rows:
            if r.result is not None:
                zf.writestr(memo_filename(r, lang), memo_docx_bytes(r, lang))
    return buf.getvalue()
