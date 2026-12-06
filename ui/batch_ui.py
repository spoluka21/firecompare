"""
UI модуль для Mode 5: ТО — база об'єктів (пакетний розрахунок)

Розрахунок кожного об'єкта — через engine.maintenance_calculator.calculate_maintenance
(та сама модель, що й Mode 4).
"""
import streamlit as st

import hashlib

from engine.maintenance_batch import (
    RESULT_COLUMNS,
    memo_docx_bytes,
    memo_filename,
    memos_zip_bytes,
    build_template_xlsx,
    read_objects_file,
    results_table,
    results_to_xlsx,
    run_batch,
    totals,
)
from ui.i18n import get_lang, t


def _fmt_uah(v: float) -> str:
    return f"{v:,.0f} ₴".replace(",", " ")


def render_mode5_tab():
    lang = get_lang()
    idx = 1 if lang == "ua" else 2

    st.markdown(f"### {t('batch_header')}")
    st.caption(t("batch_caption"))

    # ── Крок 1: шаблон ──
    st.markdown(f"**{t('batch_step1')}**")
    st.download_button(
        t("batch_template_btn"),
        data=build_template_xlsx(lang=lang),
        file_name="FireCompare_TO_baza_shablon.xlsx" if lang == "ua" else "FireCompare_maintenance_template.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="batch_template_dl",
    )

    # ── Крок 2: завантаження ──
    st.markdown(f"**{t('batch_step2')}**")
    up = st.file_uploader(
        t("batch_upload_label"), type=["xlsx", "xls", "csv"], key="batch_upload",
    )
    if up is None:
        st.info(t("batch_wait_file"))
        return

    try:
        df_in = read_objects_file(up.getvalue(), up.name)
    except ValueError as e:
        st.error(str(e))
        return
    except Exception as e:
        st.error(f"{t('batch_read_error')}: {e}")
        return

    if df_in.empty:
        st.warning(t("batch_empty"))
        return

    # ── Крок 3: розрахунок (той самий, що Mode 4) ──
    rows = run_batch(df_in)
    df = results_table(rows, lang=lang)
    tot = totals(df)

    st.markdown(f"**{t('batch_step3')}**")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t("batch_m_objects"), f"{tot['n_ok']}" + (f" / {tot['n_ok'] + tot['n_err']}" if tot["n_err"] else ""))
    c2.metric(t("batch_m_hours"), f"{tot['t_total']:,.1f}".replace(",", " "))
    c3.metric(t("batch_m_month"), _fmt_uah(tot["price_month"]))
    c4.metric(t("batch_m_year"), _fmt_uah(tot["price_year"]))

    if tot["n_err"]:
        st.warning(t("batch_has_errors").format(n=tot["n_err"]))

    show = df.rename(columns={c[0]: c[idx] for c in RESULT_COLUMNS})
    num_fmt = {}
    for key, ua, en, kind in RESULT_COLUMNS:
        label = ua if idx == 1 else en
        if kind in ("h", "k"):
            num_fmt[label] = st.column_config.NumberColumn(label, format="%.2f")
        elif kind == "uah":
            num_fmt[label] = st.column_config.NumberColumn(label, format="%.0f")
        elif kind == "int":
            num_fmt[label] = st.column_config.NumberColumn(label, format="%d")
    st.dataframe(show, hide_index=True, use_container_width=True, column_config=num_fmt)

    st.download_button(
        t("batch_result_btn"),
        data=results_to_xlsx(df, lang=lang),
        file_name="FireCompare_TO_rozrakhunok.xlsx" if lang == "ua" else "FireCompare_maintenance_results.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="batch_result_dl",
    )
    st.caption(t("batch_model_note"))

    # ── Крок 4: меморандуми по об'єктах ──
    ok_rows = [r for r in rows if r.result is not None]
    if not ok_rows:
        return
    st.markdown("---")
    st.markdown(f"**{t('batch_step4')}**")
    st.caption(t("batch_memo_caption"))

    col_sel, col_btn = st.columns([3, 1])
    with col_sel:
        choice = st.selectbox(
            t("batch_memo_select"),
            options=list(range(len(ok_rows))),
            format_func=lambda i: (
                f"{ok_rows[i].row_no}. {ok_rows[i].name} — "
                f"{_fmt_uah(ok_rows[i].result.breakdown.price_final_month)}/"
                f"{'міс' if lang == 'ua' else 'mo'}"
            ),
            key="batch_memo_choice",
        )
    sel = ok_rows[choice]
    with col_btn:
        st.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
        try:
            st.download_button(
                t("batch_memo_btn"),
                data=memo_docx_bytes(sel, lang=lang),
                file_name=memo_filename(sel, lang),
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key=f"batch_memo_dl_{sel.row_no}",
                use_container_width=True,
            )
        except Exception as e:
            st.error(f"Error: {e}")

    # Усі меморандуми одним архівом — генеруються за кнопкою (для великих баз)
    file_hash = hashlib.md5(up.getvalue()).hexdigest() + lang
    zip_key = f"batch_zip_{file_hash}"
    if zip_key not in st.session_state:
        if st.button(t("batch_zip_prepare").format(n=len(ok_rows)), key="batch_zip_prepare"):
            with st.spinner(t("batch_zip_spinner")):
                st.session_state[zip_key] = memos_zip_bytes(rows, lang=lang)
            st.rerun()
    else:
        st.download_button(
            t("batch_zip_btn").format(n=len(ok_rows)),
            data=st.session_state[zip_key],
            file_name="FireCompare_TO_memo.zip" if lang == "ua" else "FireCompare_maintenance_memos.zip",
            mime="application/zip",
            key="batch_zip_dl",
        )
