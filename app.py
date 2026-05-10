"""
모두의 창업 — 위판 데이터 대시보드 (Streamlit)

실행: streamlit run app.py
"""

from __future__ import annotations

import streamlit as st
import pandas as pd

from fair_price import (
    DEFAULT_CSV,
    appropriate_purchase_price,
    build_live_species_price_per_kg,
)

ENCODING = 'cp949'
ANALYSIS_COLS = ('수산물표준코드명', '어종상태명', '물량(킬로그램)', '평균가')


@st.cache_data(show_spinner=False)
def load_dashboard_data():
    """원본(일자 포함) + 분석용 core + 어종별 kg당 물량가중 평균가."""
    df_raw = pd.read_csv(DEFAULT_CSV, encoding=ENCODING)
    need = ['위판일자', *ANALYSIS_COLS]
    missing = [c for c in need if c not in df_raw.columns]
    if missing:
        raise ValueError(f'CSV에 필요한 컬럼이 없습니다: {missing}')

    df_raw = df_raw[need].copy()
    for col in ('물량(킬로그램)', '평균가'):
        df_raw[col] = pd.to_numeric(df_raw[col], errors='coerce')
    df_raw['위판일자'] = pd.to_datetime(df_raw['위판일자'], errors='coerce')

    core = df_raw[['수산물표준코드명', '어종상태명', '물량(킬로그램)', '평균가']].copy()
    price_per_kg = build_live_species_price_per_kg(core)
    return df_raw, core, price_per_kg


def daily_weighted_price_per_kg(df_raw: pd.DataFrame, species: str) -> pd.DataFrame:
    """선택 어종·활어에 대해 일자별 물량 가중 평균가(원/kg)."""
    sub = df_raw[
        (df_raw['어종상태명'] == '활어')
        & (df_raw['수산물표준코드명'] == species)
        & (df_raw['물량(킬로그램)'] > 0)
        & (df_raw['평균가'].notna())
        & (df_raw['위판일자'].notna())
    ].copy()
    if sub.empty:
        return pd.DataFrame(columns=['위판일자', '물량가중평균가'])

    sub['_v'] = sub['평균가'] * sub['물량(킬로그램)']
    g = sub.groupby('위판일자', as_index=False)
    out = g.agg(물량합=('물량(킬로그램)', 'sum'), 금액합=('_v', 'sum'))
    out['물량가중평균가'] = out['금액합'] / out['물량합']
    out = out[['위판일자', '물량가중평균가']].sort_values('위판일자')
    return out


st.set_page_config(page_title='모두의 창업 | 위판 가격 대시보드', layout='wide')

st.title('모두의 창업 · 위판 가격 인사이트')
st.caption('해양수산부 위판장별 위탁판매 집계(활어 기준)를 활용한 MVP 대시보드입니다.')

df_raw, core, price_per_kg = load_dashboard_data()
live_vol = core[(core['어종상태명'] == '활어') & (core['물량(킬로그램)'] > 0)].groupby(
    '수산물표준코드명', observed=True
)['물량(킬로그램)'].sum()
candidates = [s for s in price_per_kg.dropna().index if s in live_vol.index]
species_options = sorted(candidates, key=lambda s: float(live_vol.loc[s]), reverse=True)

with st.sidebar:
    st.header('어종 선택')
    selected = st.selectbox(
        '수산물표준코드명',
        options=species_options,
        index=0 if species_options else None,
        label_visibility='collapsed',
    )
    st.caption('목록은 활어 거래가 있는 어종만 표시됩니다.')

if not species_options or selected is None:
    st.error('표시할 어종이 없습니다. CSV 경로와 인코딩(cp949)을 확인하세요.')
    st.stop()

p_kg = float(price_per_kg.loc[selected])
trend = daily_weighted_price_per_kg(df_raw, selected)
latest_wavg = float(trend['물량가중평균가'].iloc[-1]) if len(trend) else None

st.subheader(f'선택 어종: **{selected}**')

m1, m2, m3 = st.columns(3)
m1.metric(
    '기준 평균가 (물량 가중, 원/kg)',
    f'{p_kg:,.0f}',
    help='전체 기간·활어 거래 기준 어종별 대표 단가입니다.',
)
if latest_wavg is not None:
    last_day = trend['위판일자'].iloc[-1].strftime('%Y-%m-%d')
    m2.metric(
        '최근 거래일 가중평균 (원/kg)',
        f'{latest_wavg:,.0f}',
        help=f'데이터상 가장 최근 위판일({last_day})의 일별 물량 가중 평균가입니다.',
    )
else:
    m2.metric('최근 거래일 가중평균 (원/kg)', '—', help='일별 추세를 계산할 데이터가 없습니다.')

m3.metric(
    '추세 구간 일수',
    f"{len(trend):,}일",
    help='선택 어종(활어)에 대해 일별 평균가를 계산한 날짜 수입니다.',
)

st.markdown('### 최근 가격 추이 (일별 · 물량 가중 평균가)')
if len(trend) > 0:
    chart_df = trend.set_index('위판일자')
    st.line_chart(chart_df, height=320)
else:
    st.info('이 어종에 대해 일별 추세를 그릴 활어 거래가 없습니다.')

st.divider()
st.markdown('### 무게별 예상 가격 (실시간)')

w = st.slider(
    '무게 (kg)',
    min_value=0.1,
    max_value=50.0,
    value=1.0,
    step=0.1,
    help='슬라이더를 움직이면 아래 금액이 자동으로 갱신됩니다.',
)

est = appropriate_purchase_price(
    selected,
    w,
    core=core,
    price_per_kg_by_species=price_per_kg,
)

if est.성공:
    e1, e2, e3 = st.columns(3)
    e1.metric('시장 추정 총액 (원)', f'{est.시장추정_총액_원:,.0f}')
    e2.metric('적정 구매가 제안 (원)', f'{est.적정_구매가_원:,.0f}')
    e3.metric('시장 대비 목표 할인', f"{est.시장대비_할인율_퍼센트:.0f}%")
    st.success(est.안내_메시지)
else:
    st.warning(est.안내_메시지)
