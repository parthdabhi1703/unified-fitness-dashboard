# components/kpi_cards.py
"""Helper utilities to render consistent Streamlit KPI metric rows."""

from __future__ import annotations

from typing import Sequence

import streamlit as st


def render_kpi_row(metrics: Sequence[tuple[str, str | int | float, str | None]]) -> None:
    """Render a row of Streamlit metric cards from ``(label, value, delta)`` tuples."""
    if not metrics:
        return
    cols = st.columns(len(metrics))
    for col, (label, value, delta) in zip(cols, metrics):
        if delta is not None:
            col.metric(label, value, delta=delta)
        else:
            col.metric(label, value)
