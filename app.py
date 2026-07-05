# -*- coding: utf-8 -*-
"""綠脈 GreenPulse — 智慧班距調整與低碳運能最佳化系統（MVP 儀表板）

執行：streamlit run app.py
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.carbon import EF_KGCO2E_PER_KWH, gco2e_per_pkm, kwh_to_co2e_kg
from src.fetch_data import CORRIDOR_STATIONS
from src.optimize import LAMBDA_KWH_PER_PAX_MIN, optimize_day, summarize

ROOT = Path(__file__).resolve().parent
PROC = ROOT / "data" / "processed"

st.set_page_config(page_title="綠脈 GreenPulse", page_icon="🚆", layout="wide")


@st.cache_data
def load_data():
    fc = pd.read_csv(PROC / "forecast.csv", parse_dates=["date"])
    cd = pd.read_csv(PROC / "corridor_daily.csv", parse_dates=["date"])
    fc["demand"] = fc["boardings"].fillna(fc["pred"])
    return fc, cd


fc, cd = load_data()

# ── 側欄 ─────────────────────────────────────────
st.sidebar.title("🚆 綠脈 GreenPulse")
st.sidebar.caption("智慧班距調整與低碳運能最佳化系統｜HackRail 2026 MVP")

dates = fc["date"]
default_date = fc.loc[fc["boardings"].isna(), "date"].min()  # 預設看未來第一天
sel_date = st.sidebar.date_input(
    "分析日期", value=default_date,
    min_value=dates.min(), max_value=dates.max(),
)
sel_date = pd.Timestamp(sel_date)

quality = st.sidebar.select_slider(
    "服務品質權重 λ（等候成本）", options=["節能優先", "平衡", "服務優先"], value="平衡",
)
LAMBDA = {"節能優先": 0.002, "平衡": LAMBDA_KWH_PER_PAX_MIN, "服務優先": 0.02}[quality]

with st.sidebar.expander("📋 資料證據分級"):
    st.markdown(
        "- **[已驗證]** 臺鐵每日進出站人數（data.gov.tw/8792）、"
        "辦公日曆表（/14718）、電力排碳係數 0.474 kgCO₂e/度（113年度，能源署）\n"
        "- **[模擬·標註]** 分時需求分布：開放資料僅日粒度，"
        "以典型通勤曲線拆分，決賽以競賽釋出分時資料替換\n"
        "- **[假設·待校正]** 列車能耗 2.5 kWh/車公里、車廂容量、"
        "斷面流量比、現行班表（以 TDX 時刻表替換）"
    )

row = fc[fc["date"] == sel_date]
if row.empty:
    st.error("該日期無資料"); st.stop()
demand = float(row["demand"].iloc[0])
is_holiday = bool(row["is_holiday"].iloc[0])
is_forecast = bool(row["boardings"].isna().iloc[0])

st.title("綠脈 GreenPulse｜基隆—新竹走廊")
st.caption(
    f"{sel_date:%Y-%m-%d}（{'假日' if is_holiday else '平日'}）｜"
    f"走廊日搭乘量：{demand:,.0f} 人"
    f"（{'需求預測值' if is_forecast else '實際值'}｜模型測試 MAPE 5.59%）"
)

tab1, tab2, tab3, tab4 = st.tabs(["📊 需求熱圖", "🚉 班距建議", "🌱 碳帳本", "🧪 What-if 模擬"])

# ── Tab1 需求熱圖 ────────────────────────────────
with tab1:
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("各站日運量熱圖（近 8 週）")
        recent = cd[cd["date"] > cd["date"].max() - pd.Timedelta(weeks=8)]
        pivot = recent.pivot_table(index="staName", columns="date", values="total", aggfunc="sum")
        pivot = pivot.reindex([s for s in CORRIDOR_STATIONS if s in pivot.index])
        fig = px.imshow(pivot, aspect="auto", color_continuous_scale="Greens",
                        labels=dict(color="進出站人數"))
        fig.update_layout(height=480, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
    with c2:
        st.subheader("走廊需求：實際 vs 預測")
        recent_fc = fc[fc["date"] > fc["date"].max() - pd.Timedelta(days=120)]
        fig2 = go.Figure()
        fig2.add_scatter(x=recent_fc["date"], y=recent_fc["boardings"],
                         name="實際", mode="lines", line=dict(color="#2e7d32"))
        fig2.add_scatter(x=recent_fc["date"], y=recent_fc["pred_test"],
                         name="測試期預測", mode="lines", line=dict(color="#ef6c00", dash="dot"))
        future = recent_fc[recent_fc["boardings"].isna()]
        fig2.add_scatter(x=future["date"], y=future["pred"],
                         name="未來7日預測", mode="lines+markers",
                         line=dict(color="#1565c0", dash="dash"))
        fig2.update_layout(height=480, margin=dict(l=0, r=0, t=10, b=0),
                           legend=dict(orientation="h"))
        st.plotly_chart(fig2, width="stretch")

# ── 共用：跑當日最佳化 ───────────────────────────
def plan_table(plans):
    return pd.DataFrame([{
        "時段": p.band,
        "現行班距": f"{p.cur_headway} 分",
        "建議班距": f"{p.headway} 分" + ("（加開）" if p.extra_service else ""),
        "建議編組": p.consist,
        "斷面載客率": f"{p.load_factor:.0%}",
        "平均候車": f"{p.wait_min:.0f} 分",
        "時段省電 (kWh)": round(p.saving_kwh),
        "時段減碳 (kg)": round(p.saving_co2_kg),
    } for p in plans])


plans = optimize_day(demand, is_holiday, lambda_wait=LAMBDA)
s = summarize(plans)

# ── Tab2 班距建議 ────────────────────────────────
with tab2:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("現行班表能耗", f"{s['energy_cur_kwh']:,.0f} kWh")
    m2.metric("建議班表能耗", f"{s['energy_new_kwh']:,.0f} kWh",
              f"{-s['saving_pct']:.1f}%", delta_color="inverse")
    m3.metric("當日節電", f"{s['saving_kwh']:,.0f} kWh")
    m4.metric("當日減碳", f"{s['saving_co2_kg']/1000:.2f} tCO₂e")
    st.dataframe(plan_table(plans), width="stretch", hide_index=True)
    if any(p.extra_service for p in plans):
        st.warning("⚠️ 部分時段需求超出現行運能，建議加開班次（能耗增加已如實計入）。")
    st.caption("策略：尖峰班距固定不降級服務，離峰/夜間在載客率 ≤85% 前提下 right-sizing。")

# ── Tab3 碳帳本 ──────────────────────────────────
with tab3:
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("時段能耗：現行 vs 建議")
        bars = pd.DataFrame({
            "時段": [p.band for p in plans],
            "現行班表": [p.cur_energy_kwh for p in plans],
            "建議班表": [p.energy_kwh for p in plans],
        }).melt(id_vars="時段", var_name="方案", value_name="能耗 (kWh)")
        fig3 = px.bar(bars, x="時段", y="能耗 (kWh)", color="方案", barmode="group",
                      color_discrete_map={"現行班表": "#9e9e9e", "建議班表": "#2e7d32"})
        fig3.update_layout(height=420, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig3, width="stretch")
    with c2:
        st.subheader("班次級碳帳本")
        pax = demand
        cur_i = gco2e_per_pkm(s["energy_cur_kwh"], pax)
        new_i = gco2e_per_pkm(s["energy_new_kwh"], pax)
        st.metric("每延人公里碳排（現行）", f"{cur_i:.1f} gCO₂e/pkm")
        st.metric("每延人公里碳排（建議）", f"{new_i:.1f} gCO₂e/pkm",
                  f"{(new_i-cur_i)/cur_i*100:.1f}%", delta_color="inverse")
        yr = s["saving_co2_kg"] * 365 / 1000
        st.metric("年化減碳（以當日推估）", f"{yr:,.0f} tCO₂e/年")
        st.caption(
            f"換算：電力排碳係數 {EF_KGCO2E_PER_KWH} kgCO₂e/度［已驗證·113年度能源署公告］；"
            "平均旅次長 35 km［假設］。指標對齊 GRI 305 / ISO 14064-1。"
        )

# ── Tab4 What-if 模擬 ────────────────────────────
with tab4:
    st.subheader("情境模擬沙盒")
    c1, c2, c3 = st.columns(3)
    mult = c1.slider("人流變化", -50, 100, 0, 5, format="%+d%%") / 100 + 1
    scen_holiday = c2.toggle("假日需求型態", value=is_holiday)
    c3.markdown(f"**情境需求：{demand*mult:,.0f} 人/日**")
    st.caption("情境範例：跨年疏運＋40%、演唱會散場＋35%、颱風前返鄉＋25%")

    wplans = optimize_day(demand, scen_holiday, lambda_wait=LAMBDA, demand_multiplier=mult)
    ws = summarize(wplans)
    m1, m2, m3 = st.columns(3)
    m1.metric("情境節電", f"{ws['saving_kwh']:,.0f} kWh",
              f"{ws['saving_kwh']-s['saving_kwh']:+,.0f} vs 基準")
    m2.metric("情境減碳", f"{ws['saving_co2_kg']/1000:.2f} tCO₂e")
    m3.metric("節能率", f"{ws['saving_pct']:.1f}%")
    st.dataframe(plan_table(wplans), width="stretch", hide_index=True)
    if any(p.extra_service for p in wplans):
        st.warning("⚠️ 此情境需加開班次——系統如實顯示能耗代價，供調度權衡。")

st.divider()
st.caption(
    "資料來源：臺鐵每日各站點進出站人數・臺鐵車站基本資料（data.gov.tw）｜"
    "政府行政機關辦公日曆表（人事行政總處）｜113年度電力排碳係數（經濟部能源署）｜"
    "綠脈 GreenPulse MVP・概念驗證用，營運參數以[假設]標註者須經臺鐵實測校正"
)
