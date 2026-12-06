# FireCompare — порівняльна аналітика систем пожежної сигналізації

MVP для презентації керівництву Cofem Ukraine (травень 2026).

## Архітектура

```
firecompare/
├── schemas/                    # Pydantic-моделі
│   ├── catalog.py             # Manufacturer, Panel, Detector, IOModule, ...
│   └── object_state.py        # ObjectState + NPAArchitecture + ObjectData
├── catalog/                    # Реальні дані виробників
│   ├── cofem.py               # 12 панелей, 6 детекторів, 8 I/O модулів
│   ├── tiras.py               # 5 панелей, 5 детекторів, 5 I/O модулів
│   ├── omega.py               # 6 панелей, 3 детектори, 4 I/O модулі
│   └── varta.py               # 7 панелей, 4 детектори, 2 I/O модулі
├── engine/                     # Логіка движка
│   ├── step1_bom_requirements.py
│   ├── step1_5_npa_allocation.py
│   ├── step2_allocation.py
│   ├── step2_npa_allocation.py    # Multi-panel allocation для NPA
│   ├── step3_compliance.py
│   ├── step4_scoring.py            # 5 шарів + overall + адаптивні ваги
│   ├── pipeline.py                 # Orchestrator run_calculation()
│   ├── mode2_scenarios.py          # Reverse Priority (16 сценаріїв)
│   ├── mode3_memo.py               # Меморандум
│   └── mode3_docx_exporter.py     # DOCX через docx-js
├── ui/
│   └── app.py                      # Streamlit UI з 3 вкладками
└── tests/fixtures/
    └── zamkova_phase_2.py          # Референсний об'єкт
```

## Залежності

```bash
pip install pydantic streamlit pandas
npm install -g docx     # для генерації DOCX меморандумів
```

## Запуск

### Streamlit UI (для демо)

```bash
streamlit run ui/app.py
```

Відкриється у браузері на `http://localhost:8501`.

### Тестовий прогон pipeline (CLI)

```bash
python3 -m engine.pipeline   # або власний скрипт через run_calculation()
```

## Структура UI (3 вкладки)

**Mode 1 — Порівняння:**
- Зведена таблиця 4 виробників × 5 шарів + overall
- Барплоти: overall, CAPEX
- Адаптовані ваги шарів (видно як алгоритм перекалібрував себе під об'єкт)
- Деталі обраного виробника по кожному з 5 шарів

**Mode 2 — Зворотній аналіз:**
- 16 сценаріїв (2⁴ за 4 осями pre_object)
- Розподіл перемог + аналітичні спостереження
- Чесна сторона: «коли Cofem НЕ переміг»

**Mode 3 — Меморандум:**
- Вибір виробника
- Превʼю 7 розділів на сторінці
- Експорт у DOCX

## Демо-сценарії

| Сценарій | Опис | Очікуваний результат |
|---|---|---|
| Замкова II черга (NPA) | 3 ППКП, 4 виробники | Cofem на 1 місці (overall ~86.4) |
| Замкова Преміум (UA+UK) | NPA + дуальна юрисдикція | Тільки Cofem — UA-бренди виключено |
| Замкова Простий (1 ППКП) | Без NPA-архітектури | Демонстрація обмежень спрощеної моделі |

## Стратегічні наративи для презентації Cofem

1. **Об'єктивний архітектурний показник** — Cofem використовує на 23% менше адрес (433 vs 562 у Омеги)
2. **Дуальна юрисдикція** — UA+UK сценарій автоматично виключає UA-бренди
3. **Чесний інструмент** — Mode 2 показує сценарії, де Cofem не виграє (2/16)
4. **Реалістичний TCO** — алгоритмічна детекція + лабіринтні корпуси = економія 1+ млн ₴ за 15 років

## Версіонування

- **v0.1** — каталог + Pydantic-схеми
- **v0.2** — повний 5-шаровий scoring + NPA архітектура + всі 3 режими + UI (поточна)
- **v0.3** — AI-агент (Claude API), 5+ виробників, валідація з робочих проектів
