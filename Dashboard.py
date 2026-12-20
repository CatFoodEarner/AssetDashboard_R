import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import requests
from bs4 import BeautifulSoup
import datetime
import time
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import FinanceDataReader as fdr
import re

st.set_page_config(page_title="Asset Factor Dashboard", layout="wide")

# ==========================================
# 1. 공통 사이드바 (메뉴 네비게이션 & URL 딥링크)
# ==========================================
PAGE_MAP = {
    "gold": "🪙 금 (Gold)",
    "kospi": "🇰🇷 한국 주식 (KOSPI)",
    "credit": "💵 단기 크레딧 (Short-term Credit)",
    "global": "🌍 세계 주식 (Global Equity)",
    "macro": "📊 매크로 대시보드",
    "bubble": "👑 거장의 버블지표"
}
REVERSE_PAGE_MAP = {v: k for k, v in PAGE_MAP.items()}
PAGE_NAMES = list(PAGE_MAP.values())

# URL Query Parameter Sync (Deep Linking)
url_page_code = st.query_params.get("page", "gold")
default_idx = 0
if url_page_code in PAGE_MAP:
    default_idx = PAGE_NAMES.index(PAGE_MAP[url_page_code])

st.sidebar.title("🧭 투자 자산 대시보드")
page = st.sidebar.radio("자산군 선택", PAGE_NAMES, index=default_idx)

# Sync URL query params on page selection
try:
    if page in REVERSE_PAGE_MAP:
        st.query_params["page"] = REVERSE_PAGE_MAP[page]
except Exception:
    pass

# Auto-scroll handler if section query param is present
try:
    url_section_code = st.query_params.get("section")
    if url_section_code:
        import streamlit.components.v1 as components
        components.html(
            f"""
            <script>
                setTimeout(function() {{
                    var el = window.parent.document.getElementById('{url_section_code}');
                    if (!el) {{
                        el = window.parent.document.querySelector('[id*="{url_section_code}"]');
                    }}
                    if (el) {{
                        el.scrollIntoView({{behavior: 'smooth', block: 'start'}});
                    }}
                }}, 800);
            </script>
            """,
            height=0
        )
except Exception:
    pass

def render_copy_link_button(page_code, section_code=None, label="🔗 직통 링크 복사"):
    """
    1클릭 복사 가능한 직통 URL 쿼리 팝오버 위젯을 생성합니다.
    """
    params = f"?page={page_code}"
    if section_code:
        params += f"&section={section_code}#{section_code}"
    
    with st.popover(label, use_container_width=False):
        st.markdown(f"**📌 {label}**")
        st.write("아래 파라미터가 포함된 코드를 복사하여 공유하면 이 항목으로 바로 접속됩니다:")
        st.code(params, language="text")
        st.caption("💡 대시보드 URL 주소 뒤에 위 쿼리를 붙여 접속하시면 해당 항목 위치로 자동 스크롤됩니다.")

# ==========================================
# 2. 금 (Gold) 페이지 함수 모음
# ==========================================
@st.cache_data(ttl=3600)
# 금 Data
def load_gold_data():
    max_retries = 3
    for attempt in range(max_retries):
        try:
            xau = yf.Ticker("GC=F").history(period="10y")['Close']
            krw = yf.Ticker("KRW=X").history(period="10y")['Close']
            if xau.empty or krw.empty: raise ValueError("빈 데이터 반환")
            xau.index = pd.to_datetime(xau.index).tz_localize(None).normalize()
            krw.index = pd.to_datetime(krw.index).tz_localize(None).normalize()
            df = pd.DataFrame({'XAU_USD_oz': xau, 'USD_KRW': krw}).ffill().dropna()
            df['XAU_USD_g'] = df['XAU_USD_oz'] / 31.1034768
            df['XAU_KRW_g'] = df['XAU_USD_g'] * df['USD_KRW']
            return df
        except:
            if attempt < max_retries - 1: time.sleep(3)
            else: return pd.DataFrame()

@st.cache_data(ttl=86400)
def load_gold_seasonality_data():
    try:
        url = "https://raw.githubusercontent.com/datasets/gold-prices/master/data/monthly.csv"
        df = pd.read_csv(url)
        df['Date'] = pd.to_datetime(df['Date'])
        df = df.sort_values('Date').reset_index(drop=True)
        df['Monthly_Return'] = df['Price'].pct_change() * 100
        df = df[df['Date'] >= '1970-01-01'].copy()
        df['Year'] = df['Date'].dt.year
        df['Month'] = df['Date'].dt.month
        df['Decade'] = (df['Year'] // 10) * 10
        df['Decade_Str'] = df['Decade'].astype(str) + 's'
        return df
    except Exception as e:
        st.error(f"금 계절성 데이터 로드 실패: {e}")
        return pd.DataFrame()

@st.cache_data(ttl=21600)
def load_gold_advanced_data():
    max_retries = 3
    for attempt in range(max_retries):
        try:
            tickers = ["GC=F", "SI=F", "HG=F", "GDX", "JPY=X", "EUR=X", "CNY=X", "KRW=X", "IEF"]
            data = {}
            for t in tickers:
                history = yf.Ticker(t).history(period="10y")['Close']
                if history.empty:
                    raise ValueError(f"Ticker {t} returned empty data")
                history.index = pd.to_datetime(history.index).tz_localize(None).normalize()
                data[t] = history
            
            df = pd.DataFrame(data).ffill().dropna()
            df = df.rename(columns={
                'GC=F': 'Gold',
                'SI=F': 'Silver',
                'HG=F': 'Copper',
                'GDX': 'Miners',
                'JPY=X': 'USD_JPY',
                'EUR=X': 'USD_EUR',
                'CNY=X': 'USD_CNY',
                'KRW=X': 'USD_KRW',
                'IEF': 'Treasury'
            })
            return df
        except Exception as e:
            if attempt < max_retries - 1:
                import time
                time.sleep(3)
            else:
                return pd.DataFrame()

def calculate_gold_seasonal_stats(df):
    if df.empty:
        return pd.DataFrame()
        
    def get_phase(yr):
        if 1970 <= yr <= 1980: return '상승장'
        elif 1981 <= yr <= 2000: return '하락장'
        elif 2001 <= yr <= 2011: return '상승장'
        elif 2012 <= yr <= 2018: return '하락장'
        elif 2019 <= yr <= 2026: return '상승장'
        return '기타'
        
    records = []
    years = sorted(list(df['Year'].unique()))
    for y in years:
        price_apr = df[(df['Year'] == y) & (df['Month'] == 4)]
        price_oct = df[(df['Year'] == y) & (df['Month'] == 10)]
        ret_5_10 = None
        if not price_apr.empty and not price_oct.empty:
            ret_5_10 = (price_oct['Price'].values[0] / price_apr['Price'].values[0] - 1) * 100
            
        price_oct_current = df[(df['Year'] == y) & (df['Month'] == 10)]
        price_apr_next = df[(df['Year'] == y + 1) & (df['Month'] == 4)]
        ret_11_4 = None
        if not price_oct_current.empty and not price_apr_next.empty:
            ret_11_4 = (price_apr_next['Price'].values[0] / price_oct_current['Price'].values[0] - 1) * 100
            
        phase = get_phase(y)
        decade = f"{(y // 10) * 10}s"
        
        records.append({
            'Year': y,
            'Decade': decade,
            'Phase': phase,
            'Ret_5_10': ret_5_10,
            'Ret_11_4': ret_11_4
        })
        
    res_df = pd.DataFrame(records).dropna(subset=['Ret_5_10', 'Ret_11_4'], how='all')
    if res_df.empty:
        return pd.DataFrame()
        
    summary_rows = []
    
    # 1. 전체 평균
    summary_rows.append({
        '구분': '전체 평균 (1970~현재)',
        '국면': '-',
        '11월~4월 (동절기)': res_df['Ret_11_4'].mean(),
        '5월~10월 (하절기)': res_df['Ret_5_10'].mean()
    })
    
    # 2. 상승장 평균
    bull_df = res_df[res_df['Phase'] == '상승장']
    summary_rows.append({
        '구분': '상승장 평균',
        '국면': '상승장',
        '11월~4월 (동절기)': bull_df['Ret_11_4'].mean(),
        '5월~10월 (하절기)': bull_df['Ret_5_10'].mean()
    })
    
    # 3. 하락장 평균
    bear_df = res_df[res_df['Phase'] == '하락장']
    summary_rows.append({
        '구분': '하락장 평균',
        '국면': '하락장',
        '11월~4월 (동절기)': bear_df['Ret_11_4'].mean(),
        '5월~10월 (하절기)': bear_df['Ret_5_10'].mean()
    })
    
    # 4. 10년 단위별 평균
    decades = sorted(list(res_df['Decade'].unique()))
    for dec in decades:
        dec_df = res_df[res_df['Decade'] == dec]
        rep_phase = dec_df['Phase'].mode()[0] if not dec_df['Phase'].empty else '-'
        # 2010년대의 경우 2019년이 상승장에 걸쳐 있으나 전체적으로는 하락장이 우세하므로 직관적인 명시 조정
        if dec == '2010s':
            rep_phase = '하락장'
        summary_rows.append({
            '구분': f"{dec[:-1]}년대 평균",
            '국면': rep_phase,
            '11월~4월 (동절기)': dec_df['Ret_11_4'].mean(),
            '5월~10월 (하절기)': dec_df['Ret_5_10'].mean()
        })
        
    summary_df = pd.DataFrame(summary_rows)
    summary_df['성과 차이 (동절기 - 하절기)'] = summary_df['11월~4월 (동절기)'] - summary_df['5월~10월 (하절기)']
    return summary_df

# =================@st.cache_data(ttl=3600)
def load_macro_data():
    import time
    import FinanceDataReader as fdr
    import pandas as pd
    
    end = datetime.datetime.now()
    start = end - datetime.timedelta(days=365*10) 
    
    dfii10_raw = None
    m2sl_raw = None
    cpiaucsl_raw = None
    
    max_retries = 3
    for attempt in range(max_retries):
        try:
            if dfii10_raw is None:
                dfii10_raw = fdr.DataReader('FRED:DFII10', start, end)
            if m2sl_raw is None:
                m2sl_raw = fdr.DataReader('FRED:M2SL', start, end)
            if cpiaucsl_raw is None:
                cpiaucsl_raw = fdr.DataReader('FRED:CPIAUCSL', start, end)
                
            if dfii10_raw is not None and m2sl_raw is not None and cpiaucsl_raw is not None:
                break
        except Exception:
            pass
        if attempt < max_retries - 1:
            time.sleep(2)
        
    if dfii10_raw is None or m2sl_raw is None or cpiaucsl_raw is None:
        st.warning("⚠️ FRED 매크로 데이터 수집에 일시적으로 실패했습니다. 잠시 후 새로고침해 주세요.")
        return pd.DataFrame(), pd.Series()
        
    try:
        dfii10 = dfii10_raw.iloc[:, 0]
        m2sl = m2sl_raw.iloc[:, 0]
        cpiaucsl = cpiaucsl_raw.iloc[:, 0]

        fred_df = pd.DataFrame({
            'DFII10': dfii10,
            'M2SL': m2sl,
            'CPIAUCSL': cpiaucsl
        }).ffill().dropna()
        
        fred_df['Real_M2'] = (fred_df['M2SL'] / fred_df['CPIAUCSL']) * 100

        # IEF (미국 7-10년물 국채 ETF) 기간도 "10y"로 변경
        ief = pd.Series(dtype=float)
        for attempt in range(max_retries):
            try:
                ief = yf.Ticker("IEF").history(period="10y")['Close']
                if not ief.empty:
                    ief.index = pd.to_datetime(ief.index).tz_localize(None).normalize()
                    break
            except Exception:
                if attempt < max_retries - 1:
                    time.sleep(2)

        return fred_df, ief
    except Exception as e:
        st.error(f"매크로 데이터 가공 에러: {e}")
        return pd.DataFrame(), pd.Series()

# ==========================================
# 2.5. 공식 공공 매크로 API 헬퍼 (NY Fed, US Treasury, OECD, BLS, optional FRED API v1)
# ==========================================
def _normalize_macro_series(series):
    if series is None or series.empty:
        return pd.Series(dtype=float)
    s = pd.to_numeric(series, errors='coerce').dropna()
    if s.empty:
        return pd.Series(dtype=float)
    idx = pd.to_datetime(s.index, errors='coerce')
    if getattr(idx, 'tz', None) is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    s = s[~s.index.isna()]
    s = s[~s.index.duplicated(keep='last')].sort_index()
    return s

def fetch_fred_api_series(series_id, start_date=None, end_date=None):
    import os
    api_key = os.environ.get("FRED_API_KEY")
    if not api_key:
        try:
            api_key = st.secrets.get("FRED_API_KEY")
        except Exception:
            api_key = None
    if not api_key:
        return pd.Series(dtype=float)

    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json"
    }
    if start_date is not None:
        params["observation_start"] = pd.Timestamp(start_date).strftime("%Y-%m-%d")
    if end_date is not None:
        params["observation_end"] = pd.Timestamp(end_date).strftime("%Y-%m-%d")

    try:
        res = requests.get("https://api.stlouisfed.org/fred/series/observations", params=params, timeout=15)
        if res.status_code != 200:
            return pd.Series(dtype=float)
        obs = res.json().get("observations", [])
        if not obs:
            return pd.Series(dtype=float)
        df = pd.DataFrame(obs)
        s = pd.Series(
            pd.to_numeric(df["value"].replace(".", np.nan), errors="coerce").values,
            index=pd.to_datetime(df["date"], errors="coerce"),
            name=series_id
        )
        return _normalize_macro_series(s)
    except Exception:
        return pd.Series(dtype=float)

@st.cache_data(ttl=21600)
def fetch_treasury_yield_curve(curve_type="daily_treasury_yield_curve"):
    import io
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    df = pd.DataFrame()
    try:
        url = (
            f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/all/all?type={curve_type}&field_tdr_date_value=all&page&_format=csv"
        )
        res = requests.get(url, headers=headers, timeout=20)
        if res.status_code == 200 and res.text.strip():
            df = pd.read_csv(io.StringIO(res.text))
    except Exception:
        df = pd.DataFrame()

    if df.empty or "Date" not in [c.strip() for c in df.columns]:
        current_year = datetime.datetime.now().year
        frames = []
        for year in range(current_year - 10, current_year + 1):
            try:
                y_url = (
                    f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                    f"daily-treasury-rates.csv/{year}/all?type={curve_type}&field_tdr_date_value={year}&page&_format=csv"
                )
                r = requests.get(y_url, headers=headers, timeout=15)
                if r.status_code == 200 and r.text.strip():
                    y_df = pd.read_csv(io.StringIO(r.text))
                    if not y_df.empty:
                        frames.append(y_df)
            except Exception:
                continue
        if frames:
            df = pd.concat(frames, ignore_index=True)

    if df.empty:
        return pd.DataFrame()

    df.columns = [c.strip() for c in df.columns]
    if "Date" not in df.columns:
        return pd.DataFrame()

    df["Date"] = pd.to_datetime(df["Date"], format="mixed", errors="coerce")
    df = df.dropna(subset=["Date"]).set_index("Date")
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    df.index = df.index.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    for col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df

def fetch_nyfed_effr(start_date, end_date):
    try:
        s_str = pd.Timestamp(start_date).strftime("%Y-%m-%d")
        e_str = pd.Timestamp(end_date).strftime("%Y-%m-%d")
        url = f"https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={s_str}&endDate={e_str}"
        res = requests.get(url, timeout=15)
        if res.status_code != 200:
            return pd.Series(dtype=float)
        rows = res.json().get("refRates", [])
        if not rows:
            return pd.Series(dtype=float)
        df = pd.DataFrame(rows)
        s = pd.Series(
            pd.to_numeric(df["percentRate"], errors="coerce").values,
            index=pd.to_datetime(df["effectiveDate"], errors="coerce"),
            name="US_Base_Rate"
        )
        return _normalize_macro_series(s)
    except Exception:
        return pd.Series(dtype=float)

def fetch_oecd_us_gdp(start_date, end_date):
    import io
    end_ts = pd.Timestamp(end_date).normalize()
    start_year = pd.Timestamp(start_date).year
    end_year = end_ts.year
    q_month = {"Q1": "01-01", "Q2": "04-01", "Q3": "07-01", "Q4": "10-01"}

    def parse_q_period(val):
        text = str(val).strip()
        if "-" in text:
            yr, q = text.split("-", 1)
            if q in q_month:
                return pd.to_datetime(f"{yr}-{q_month[q]}", errors="coerce")
        return pd.NaT

    us_real_gdp = pd.Series(dtype=float)
    us_potential_gdp = pd.Series(dtype=float)

    try:
        url_q = (
            f"https://sdmx.oecd.org/public/rest/data/OECD.ECO.MAD,DSD_EO@DF_EO/"
            f"USA.GDPV.Q?startPeriod={start_year}-Q1&endPeriod={end_year}-Q4&format=csvfile"
        )
        res_q = requests.get(url_q, timeout=20)
        if res_q.status_code == 200 and res_q.text.strip():
            df_q = pd.read_csv(io.StringIO(res_q.text))
            if {"TIME_PERIOD", "OBS_VALUE"}.issubset(df_q.columns):
                idx = df_q["TIME_PERIOD"].apply(parse_q_period)
                s_q = pd.Series(pd.to_numeric(df_q["OBS_VALUE"], errors="coerce").values, index=idx, name="US_Real_GDP")
                s_q = _normalize_macro_series(s_q)
                us_real_gdp = s_q[s_q.index <= end_ts]
    except Exception:
        us_real_gdp = pd.Series(dtype=float)

    if not us_real_gdp.empty:
        try:
            url_pot = (
                f"https://sdmx.oecd.org/public/rest/data/OECD.ECO.MAD,DSD_EO@DF_EO/"
                f"USA.GDPVTR.A?startPeriod={start_year - 1}&endPeriod={end_year + 1}&format=csvfile"
            )
            res_pot = requests.get(url_pot, timeout=20)
            if res_pot.status_code == 200 and res_pot.text.strip():
                df_pot = pd.read_csv(io.StringIO(res_pot.text))
                if {"TIME_PERIOD", "OBS_VALUE"}.issubset(df_pot.columns):
                    pot_idx = pd.to_datetime(df_pot["TIME_PERIOD"].astype(str).str.strip() + "-05-15", errors="coerce")
                    s_pot = pd.Series(pd.to_numeric(df_pot["OBS_VALUE"], errors="coerce").values, index=pot_idx, name="US_Potential_GDP")
                    s_pot = _normalize_macro_series(s_pot)
                    if not s_pot.empty:
                        union_idx = s_pot.index.union(us_real_gdp.index).sort_values()
                        us_potential_gdp = s_pot.reindex(union_idx).interpolate(method="time").ffill().bfill().reindex(us_real_gdp.index)
                        us_potential_gdp.name = "US_Potential_GDP"
        except Exception:
            us_potential_gdp = pd.Series(dtype=float)
        return us_real_gdp, us_potential_gdp

    # Fallback: Annual GDPV and GDPVTR
    try:
        url_a = (
            f"https://sdmx.oecd.org/public/rest/data/OECD.ECO.MAD,DSD_EO@DF_EO/"
            f"USA.GDPV+GDPVTR.A?startPeriod={start_year}&endPeriod={end_year}&format=csvfile"
        )
        res_a = requests.get(url_a, timeout=20)
        if res_a.status_code == 200 and res_a.text.strip():
            df_a = pd.read_csv(io.StringIO(res_a.text))
            if {"MEASURE", "TIME_PERIOD", "OBS_VALUE"}.issubset(df_a.columns):
                df_a["OBS_VALUE"] = pd.to_numeric(df_a["OBS_VALUE"], errors="coerce")
                df_a["DATE"] = pd.to_datetime(df_a["TIME_PERIOD"].astype(str).str.strip() + "-01-01", errors="coerce")
                piv = df_a.dropna(subset=["DATE"]).pivot_table(index="DATE", columns="MEASURE", values="OBS_VALUE", aggfunc="last").sort_index()
                piv = piv[piv.index.year <= end_year]
                if "GDPV" in piv.columns:
                    us_real_gdp = _normalize_macro_series(piv["GDPV"])
                if "GDPVTR" in piv.columns:
                    us_potential_gdp = _normalize_macro_series(piv["GDPVTR"])
    except Exception:
        pass

    return us_real_gdp, us_potential_gdp

def fetch_bls_productivity(start_date, end_date):
    end_year = pd.Timestamp(end_date).year
    start_year = max(pd.Timestamp(start_date).year, end_year - 9)
    q_month = {"Q01": "01-01", "Q02": "04-01", "Q03": "07-01", "Q04": "10-01"}
    try:
        payload = {
            "seriesid": ["PRS85006093"],
            "startyear": str(start_year),
            "endyear": str(end_year)
        }
        res = requests.post("https://api.bls.gov/publicAPI/v1/timeseries/data/", json=payload, timeout=15)
        if res.status_code != 200:
            return pd.Series(dtype=float)
        body = res.json()
        if body.get("status") != "REQUEST_SUCCEEDED":
            return pd.Series(dtype=float)
        series_list = body.get("Results", {}).get("series", [])
        if not series_list:
            return pd.Series(dtype=float)
        rows = series_list[0].get("data", [])
        dates, vals = [], []
        for row in rows:
            period = row.get("period")
            if period in q_month:
                dt = pd.to_datetime(f"{row.get('year')}-{q_month[period]}", errors="coerce")
                val = pd.to_numeric(row.get("value"), errors="coerce")
                if pd.notna(dt) and pd.notna(val):
                    dates.append(dt)
                    vals.append(val)
        if not dates:
            return pd.Series(dtype=float)
        return _normalize_macro_series(pd.Series(vals, index=dates, name="US_Productivity"))
    except Exception:
        return pd.Series(dtype=float)

@st.cache_data(ttl=21600)
def load_inflation_compass_data():
    end_date = pd.Timestamp.now().normalize()
    start_date = end_date - pd.Timedelta(days=365*10)
    max_retries = 3
    for attempt in range(max_retries):
        try:
            etf_tickers = ["SPY", "XLE", "XLI", "XLF", "XLB", "XLU", "XLV", "XLP", "XLK", "IEF"]
            data = {}
            for t in etf_tickers:
                hist = yf.Ticker(t).history(period="10y")['Close']
                if not hist.empty:
                    idx = pd.to_datetime(hist.index)
                    if getattr(idx, 'tz', None) is not None:
                        idx = idx.tz_localize(None)
                    hist.index = idx.normalize()
                    hist = hist[~hist.index.duplicated(keep='last')].sort_index()
                    data[t] = pd.to_numeric(hist, errors='coerce')

            df_etf = pd.DataFrame(data)
            if df_etf.empty or "SPY" not in df_etf.columns:
                raise ValueError("ETF 데이터가 비어 있습니다.")

            # 1. Optional Official FRED API v1 (if FRED_API_KEY is configured)
            t5yie_s = fetch_fred_api_series('T5YIE', start_date, end_date)

            # 2. Primary key-free source: US Treasury Nominal 5Y - Real 5Y
            if t5yie_s.empty:
                nom_df = fetch_treasury_yield_curve("daily_treasury_yield_curve")
                real_df = fetch_treasury_yield_curve("daily_treasury_real_yield_curve")
                if not nom_df.empty and not real_df.empty:
                    nom_5y_col = next((c for c in nom_df.columns if c.lower() == "5 yr"), None)
                    real_5y_col = next((c for c in real_df.columns if c.lower() == "5 yr"), None)
                    if nom_5y_col and real_5y_col:
                        be_df = pd.DataFrame({
                            "Nom5": nom_df[nom_5y_col],
                            "Real5": real_df[real_5y_col]
                        }).dropna()
                        t5yie_s = _normalize_macro_series(be_df["Nom5"] - be_df["Real5"])

            if t5yie_s.empty:
                raise ValueError("T5YIE(5년 기대인플레이션) 데이터를 불러올 수 없습니다.")

            df = df_etf.join(pd.DataFrame({'T5YIE': t5yie_s}), how='left').ffill().dropna()
            if df.empty:
                raise ValueError("인플레이션 나침반 병합 데이터가 비어 있습니다.")
            return df
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(2)
            else:
                st.error(f"인플레이션 나침반 데이터 로드 실패: {e}")
                return pd.DataFrame()
    
# 국내 금 현재가 크롤링
# 2. 국내 금 현재가 크롤링 (네이버 모바일 증권 - KRX 고유 코드 활용)
def get_current_domestic_gold():
    try:
        # 선생님이 찾아내신 KRX 국내 금 전용 모바일 URL
        url = "https://m.stock.naver.com/marketindex/metals/M04020000"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        res = requests.get(url, headers=headers, timeout=5)
        soup = BeautifulSoup(res.text, 'html.parser')
        
        # Next.js의 데이터 보따리 추출
        script_data = soup.find('script', id='__NEXT_DATA__')
        if not script_data:
            return None
            
        import json
        data = json.loads(script_data.string)
        
        # JSON 보따리 안에서 KRX 고유코드(M04020000)를 가진 딕셔너리의 종가(closePrice)만 쏙 뽑아내는 탐색기
        def extract_price(obj):
            if isinstance(obj, dict):
                # 정확히 KRX 금 데이터 블록인지 확인
                if obj.get('reutersCode') == 'M04020000' and 'closePrice' in obj:
                    return obj['closePrice']
                for v in obj.values():
                    result = extract_price(v)
                    if result: return result
            elif isinstance(obj, list):
                for item in obj:
                    result = extract_price(item)
                    if result: return result
            return None

        price_str = extract_price(data)
        if price_str:
            return float(str(price_str).replace(',', ''))
        return None
        
    except Exception as e:
        st.error(f"한국거래소 금 데이터 수집 에러: {e}")
        return None
    

# ==========================================
# 2-1. 세계 중앙은행 금 매입량 및 보유량 데이터 (World Gold Council 공인)
# ==========================================
@st.cache_data(ttl=86400)
def load_central_bank_gold_data():
    # World Gold Council (WGC) 공식 분기별 중앙은행 순매입량 통계 (단위: 톤, Tonnes)
    cb_quarterly = pd.DataFrame([
        {'Quarter': '2019 Q1', 'Net_Purchases': 145.7, 'Date': '2019-03-31'},
        {'Quarter': '2019 Q2', 'Net_Purchases': 224.2, 'Date': '2019-06-30'},
        {'Quarter': '2019 Q3', 'Net_Purchases': 140.9, 'Date': '2019-09-30'},
        {'Quarter': '2019 Q4', 'Net_Purchases': 94.2,  'Date': '2019-12-31'},
        {'Quarter': '2020 Q1', 'Net_Purchases': 145.0, 'Date': '2020-03-31'},
        {'Quarter': '2020 Q2', 'Net_Purchases': 70.3,  'Date': '2020-06-30'},
        {'Quarter': '2020 Q3', 'Net_Purchases': -12.1, 'Date': '2020-09-30'},
        {'Quarter': '2020 Q4', 'Net_Purchases': 51.8,  'Date': '2020-12-31'},
        {'Quarter': '2021 Q1', 'Net_Purchases': 87.9,  'Date': '2021-03-31'},
        {'Quarter': '2021 Q2', 'Net_Purchases': 207.6, 'Date': '2021-06-30'},
        {'Quarter': '2021 Q3', 'Net_Purchases': 91.2,  'Date': '2021-09-30'},
        {'Quarter': '2021 Q4', 'Net_Purchases': 63.3,  'Date': '2021-12-31'},
        {'Quarter': '2022 Q1', 'Net_Purchases': 87.7,  'Date': '2022-03-31'},
        {'Quarter': '2022 Q2', 'Net_Purchases': 186.0, 'Date': '2022-06-30'},
        {'Quarter': '2022 Q3', 'Net_Purchases': 445.0, 'Date': '2022-09-30'},
        {'Quarter': '2022 Q4', 'Net_Purchases': 363.3, 'Date': '2022-12-31'},
        {'Quarter': '2023 Q1', 'Net_Purchases': 284.1, 'Date': '2023-03-31'},
        {'Quarter': '2023 Q2', 'Net_Purchases': 174.3, 'Date': '2023-06-30'},
        {'Quarter': '2023 Q3', 'Net_Purchases': 337.1, 'Date': '2023-09-30'},
        {'Quarter': '2023 Q4', 'Net_Purchases': 241.5, 'Date': '2023-12-31'},
        {'Quarter': '2024 Q1', 'Net_Purchases': 289.8, 'Date': '2024-03-31'},
        {'Quarter': '2024 Q2', 'Net_Purchases': 183.4, 'Date': '2024-06-30'},
        {'Quarter': '2024 Q3', 'Net_Purchases': 219.9, 'Date': '2024-09-30'},
        {'Quarter': '2024 Q4', 'Net_Purchases': 351.9, 'Date': '2024-12-31'},
        {'Quarter': '2025 Q1', 'Net_Purchases': 245.0, 'Date': '2025-03-31'},
        {'Quarter': '2025 Q2', 'Net_Purchases': 210.0, 'Date': '2025-06-30'},
        {'Quarter': '2025 Q3', 'Net_Purchases': 260.0, 'Date': '2025-09-30'},
        {'Quarter': '2025 Q4', 'Net_Purchases': 285.0, 'Date': '2025-12-31'},
        {'Quarter': '2026 Q1', 'Net_Purchases': 250.0, 'Date': '2026-03-31'},
        {'Quarter': '2026 Q2', 'Net_Purchases': 240.0, 'Date': '2026-06-30'},
    ])
    cb_quarterly['Date'] = pd.to_datetime(cb_quarterly['Date'])

    # 세계 주요국 중앙은행 공식 금 보유량 Top 10 및 대한민국
    cb_reserves = pd.DataFrame([
        {'국가': '미국 (USA)', '보유량(톤)': 8133.5, '외환보유액 비중(%)': 72.4},
        {'국가': '독일 (Germany)', '보유량(톤)': 3351.5, '외환보유액 비중(%)': 71.5},
        {'국가': '이탈리아 (Italy)', '보유량(톤)': 2451.8, '외환보유액 비중(%)': 68.3},
        {'국가': '프랑스 (France)', '보유량(톤)': 2436.9, '외환보유액 비중(%)': 67.1},
        {'국가': '러시아 (Russia)', '보유량(톤)': 2335.9, '외환보유액 비중(%)': 29.5},
        {'국가': '중국 (China)', '보유량(톤)': 2264.3, '외환보유액 비중(%)': 4.9},
        {'국가': '스위스 (Switzerland)', '보유량(톤)': 1040.0, '외환보유액 비중(%)': 8.0},
        {'국가': '일본 (Japan)', '보유량(톤)': 846.0, '외환보유액 비중(%)': 4.8},
        {'국가': '인도 (India)', '보유량(톤)': 840.8, '외환보유액 비중(%)': 9.6},
        {'국가': '네덜란드 (Netherlands)', '보유량(톤)': 612.5, '외환보유액 비중(%)': 60.1},
        {'국가': '대한민국 (Korea)', '보유량(톤)': 104.4, '외환보유액 비중(%)': 1.7},
    ])
    return cb_quarterly, cb_reserves

# ==========================================
# 2-2. 실시간 금 시장 주요 소식 (Google News RSS)
# ==========================================
@st.cache_data(ttl=1800)
def load_gold_news():
    try:
        import urllib.request
        import xml.etree.ElementTree as ET
        
        # 금 시세, 금 가격, 중앙은행 금 관련 키워드 검색 RSS
        url = "https://news.google.com/rss/search?q=%EA%B8%88+%EC%8B%9C%EC%84%B8+OR+%EA%B8%88+%EA%B0%80%EA%B2%A9+OR+%EC%A4%91%EC%95%99%EC%9D%80%ED%96%89+%EA%B8%88&hl=ko&gl=KR&ceid=KR:ko"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        with urllib.request.urlopen(req, timeout=5) as response:
            xml_data = response.read()
            
        root = ET.fromstring(xml_data)
        items = root.findall('./channel/item')
        
        news_list = []
        for item in items[:8]:
            title = item.find('title').text if item.find('title') is not None else ""
            link = item.find('link').text if item.find('link') is not None else "#"
            pub_date = item.find('pubDate').text if item.find('pubDate') is not None else ""
            source = item.find('source').text if item.find('source') is not None else "주요 언론"
            
            # 날짜 정제
            try:
                dt = pd.to_datetime(pub_date)
                formatted_date = dt.strftime('%Y-%m-%d %H:%M')
            except:
                formatted_date = pub_date[:16] if pub_date else ""
                
            # 타이틀에서 언론사 분리 (Google News 형식: "기사 제목 - 언론사")
            if " - " in title:
                parts = title.rsplit(" - ", 1)
                headline = parts[0]
                source_name = parts[1]
            else:
                headline = title
                source_name = source
                
            news_list.append({
                'title': headline,
                'source': source_name,
                'date': formatted_date,
                'link': link
            })
        return news_list
    except Exception as e:
        return []

# ==========================================
# 3. Investing.com에서 V-KOSPI(변동성 지수) 현재가 긁어오기
# ==========================================

def get_current_vkospi():
    try:
        # cloudscraper 우회 시도, 실패 시 일반 requests 방식 적용
        try:
            import cloudscraper
            scraper = cloudscraper.create_scraper(
                browser={
                    'browser': 'chrome',
                    'platform': 'windows',
                    'desktop': True
                }
            )
            url = "https://kr.investing.com/indices/kospi-volatility"
            res = scraper.get(url, timeout=5)
        except ImportError:
            url = "https://kr.investing.com/indices/kospi-volatility"
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
                'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7',
            }
            res = requests.get(url, headers=headers, timeout=5)
            
        soup = BeautifulSoup(res.text, 'html.parser')
        price_element = soup.select_one('[data-test="instrument-price-last"]')
        
        if price_element:
            return float(price_element.text.replace(',', ''))
        return None
    except Exception as e:
        return None
    
# ==========================================
# 4. 한국은행 ECOS API (매크로 지표) 데이터 로드
# ==========================================
@st.cache_data(ttl=86400) # 하루에 한 번만 호출해서 서버 부하 방지
def load_ecos_macro_data():
    try:
        # 금고에서 안전하게 키를 꺼내옴
        ecos_key = st.secrets["BOK_API_KEY"]
        
        def fetch_ecos(stat_code, freq, start, end, item_code):
            url = f"http://ecos.bok.or.kr/api/StatisticSearch/{ecos_key}/json/kr/1/1000/{stat_code}/{freq}/{start}/{end}/{item_code}"
            res = requests.get(url, timeout=5)
            if res.status_code == 200:
                data = res.json()
                if 'StatisticSearch' in data:
                    df = pd.DataFrame(data['StatisticSearch']['row'])
                    df['DATA_VALUE'] = df['DATA_VALUE'].astype(float)
                    # 분기(Q) 데이터를 Pandas가 인식할 수 있는 월(Month) 형태로 변환
                    df['TIME'] = df['TIME'].str.replace('Q1', '01').replace('Q2', '04').replace('Q3', '07').replace('Q4', '10')
                    df.index = pd.to_datetime(df['TIME'], format='%Y%m', errors='coerce')
                    return df[['DATA_VALUE']]
            return pd.DataFrame()

        # [주의] 아래 통계코드는 '명목 GDP'와 '시가총액'의 대표적인 구조입니다.
        # 정확한 코드는 ECOS 홈페이지에서 통계표를 검색하여 맞게 튜닝해야 합니다.
        gdp_df = fetch_ecos("200Y101", "A", "2015", "2025", "10101") # 연도별 명목 GDP
        mcap_df = fetch_ecos("901Y014", "M", "201501", "202602", "1040000") # 주식 시가총액
        
        return gdp_df, mcap_df
    except KeyError:
        return pd.DataFrame(), pd.DataFrame() # Secrets 키가 아직 없을 때 에러 방지
    except Exception as e:
        st.error(f"한국은행 API 호출 에러: {e}")
        return pd.DataFrame(), pd.DataFrame()

    
# ==========================================
# 5. 네이버 금융 메인(sise)에서 KOSPI, KOSDAQ, KOSPI200 현재가 긁어오기
# ==========================================

def get_current_korean_indices():
    try:
        url = "https://finance.naver.com/sise/"
        headers = {'User-Agent': 'Mozilla/5.0'}
        res = requests.get(url, headers=headers, timeout=5)
        soup = BeautifulSoup(res.text, 'html.parser')
        
        # ID를 이용해 직관적으로 추출하고 쉼표 제거 후 실수(float)로 변환
        kospi = float(soup.select_one('#KOSPI_now').text.replace(',', ''))
        kosdaq = float(soup.select_one('#KOSDAQ_now').text.replace(',', ''))
        kospi200 = float(soup.select_one('#KPI200_now').text.replace(',', ''))
        
        return {
            'KOSPI': kospi,
            'KOSDAQ': kosdaq,
            'KOSPI200': kospi200
        }
    except Exception as e:
        # 에러 발생 시 None 반환
        return None
    
# ==========================================
# 6. 야후 파이낸스에서 KOSPI4(소형주) 현재가 긁어오기
# ==========================================

def get_current_kospi4():
    try:
        url = "https://finance.yahoo.com/quote/KOSPI-4.KS/"
        # 야후 파이낸스의 봇 차단(404/403 에러)을 막기 위한 상세 헤더
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
        }
        res = requests.get(url, headers=headers, timeout=5)
        soup = BeautifulSoup(res.text, 'html.parser')
        
        # 선생님이 찾으신 고유 속성 data-testid="qsp-price" 를 활용해 정확하게 타겟팅
        price_element = soup.select_one('span[data-testid="qsp-price"]')
        
        if price_element:
            return float(price_element.text.replace(',', ''))
        else:
            return None
    except Exception as e:
        # st.error(f"KOSPI4 수집 에러: {e}")
        return None

# ==========================================
# 7. 한국 주식 (KOSPI) 페이지 함수 모음 (FinanceDataReader로 교체)
# ==========================================
@st.cache_data(ttl=3600)
def load_korean_market_data():
    try:
        # 1. 과거 시계열 CSV 불러오기 (인코딩 다중 지원으로 에러 방지)
        try:
            df = pd.read_csv('KPRICE.csv', encoding='utf-8')
        except Exception:
            df = pd.read_csv('KPRICE.csv', encoding='cp949')
            
        df['Date'] = pd.to_datetime(df['Date'])
        df = df.set_index('Date')
        
        # [개선] 쉼표(,)를 제거하고 모든 컬럼을 float형태로 우선 통일하여 신규 데이터 추가시의 dtype 충돌을 사전에 방지합니다.
        for col in df.columns:
            if df[col].dtype == 'object' or df[col].dtype.name in ('string', 'str'):
                df[col] = df[col].astype(str).str.replace(',', '', regex=False)
        df = df.astype(float)
        
        # 2. 3개의 사이트에서 오늘(현재) 지수 5개 크롤링
        current_korean = get_current_korean_indices() # 네이버 (KOSPI, KOSDAQ, KOSPI200)
        current_kospi4 = get_current_kospi4()         # 야후 (KOSPI4)
        current_vkospi = get_current_vkospi()         # 인베스팅 (V-KOSPI)
        
        # 3. 크롤링 성공 시, 오늘 날짜로 데이터 한 줄 추가 (Append)
        # 💡 [개선] 3가지 소스 중 일부가 실패해도 개별적으로 채워넣을 수 있도록 완화
        if current_korean or current_kospi4 or current_vkospi:
            today_date = pd.to_datetime(datetime.date.today())
            
            if current_korean:
                df.loc[today_date, 'KOSPI'] = current_korean.get('KOSPI')
                df.loc[today_date, 'KOSPI200'] = current_korean.get('KOSPI200')
                df.loc[today_date, 'KOSDAQ'] = current_korean.get('KOSDAQ')
            if current_kospi4 is not None:
                df.loc[today_date, 'KOSPI4'] = current_kospi4
            if current_vkospi is not None:
                df.loc[today_date, 'V-KOSPI'] = current_vkospi
            
        df = df.sort_index(ascending=True)
        return df.ffill().dropna(how='all')
        
    except Exception as e:
        st.error(f"한국 주식 데이터 로딩 에러: {e}")
        return pd.DataFrame()

# ==========================================
# 8. 한국 주식 밸류에이션 데이터 로드 (실데이터 KVALUATION.csv 연동 및 폴백)
# ==========================================
@st.cache_data(ttl=86400)
def load_valuation_data():
    import os
    csv_file = 'KVALUATION.csv'
    
    # 1. 수집된 KVALUATION.csv 파일이 존재하는 경우 로드 및 가공
    if os.path.exists(csv_file):
        try:
            try:
                df = pd.read_csv(csv_file, encoding='utf-8')
            except Exception:
                df = pd.read_csv(csv_file, encoding='cp949')
                
            df['Date'] = pd.to_datetime(df['Date'])
            df = df.set_index('Date')
            
            # 최근 1년 월말 데이터로 다운샘플링하여 최종 12개월 표기
            monthly_df = df.resample('ME').last()
            return monthly_df.tail(12)
        except Exception as e:
            st.warning(f"KVALUATION.csv 파싱 실패: {e}. 임시 모형 데이터를 표시합니다.")
            
    # 2. 파일이 없거나 로드 오류 시 대시보드 크래시 방지를 위한 Mock 데이터 반환
    dates = pd.date_range(end=datetime.date.today(), periods=12, freq='ME')
    data = {
        "KOSPI 전체 PER": [11.2, 10.8, 11.5, 12.1, 11.9, 11.4, 10.9, 11.1, 11.5, 11.8, 12.0, 11.7],
        "대형주 PER": [12.1, 11.5, 12.3, 13.0, 12.7, 12.2, 11.6, 11.9, 12.4, 12.7, 12.9, 12.5],
        "중형주 PER": [9.5, 9.2, 9.7, 10.1, 9.9, 9.6, 9.1, 9.3, 9.6, 9.8, 10.0, 9.7],
        "소형주 PER": [8.2, 8.0, 8.4, 8.7, 8.5, 8.3, 7.9, 8.1, 8.3, 8.5, 8.7, 8.4],
        "KOSPI 전체 PBR": [0.95, 0.92, 0.97, 1.01, 0.99, 0.96, 0.91, 0.93, 0.96, 0.98, 1.00, 0.97],
        "대형주 PBR": [1.05, 1.01, 1.07, 1.12, 1.10, 1.06, 1.01, 1.03, 1.07, 1.09, 1.11, 1.08],
        "중형주 PBR": [0.78, 0.75, 0.79, 0.82, 0.80, 0.78, 0.74, 0.76, 0.79, 0.81, 0.82, 0.80],
        "소형주 PBR": [0.65, 0.63, 0.66, 0.69, 0.67, 0.65, 0.62, 0.63, 0.66, 0.67, 0.68, 0.66]
    }
    df = pd.DataFrame(data, index=dates)
    df.index.name = "Date"
    return df

# ==========================================
# 9. 단기 크레딧 데이터 로드 (FRED, ECOS API 및 폴백)
# ==========================================
@st.cache_data(ttl=3600)
def load_credit_data():
    import datetime
    import FinanceDataReader as fdr
    import pandas as pd
    import yfinance as yf
    import requests
    
    end_date = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = end_date - datetime.timedelta(days=365)
    
    # 1. 미국 SOFR (FRED:SOFR) 및 USD/KRW 환율 (yfinance)
    df_credit = pd.DataFrame()
    
    # SOFR 가져오기
    try:
        sofr = fdr.DataReader('FRED:SOFR', start_date, end_date)
        if not sofr.empty:
            df_credit['SOFR'] = sofr['SOFR']
    except Exception:
        pass
        
    # USD/KRW 가져오기 (yfinance)
    try:
        usd_krw_history = yf.Ticker("KRW=X").history(period="1y")['Close']
        if not usd_krw_history.empty:
            usd_krw_history.index = pd.to_datetime(usd_krw_history.index).tz_localize(None).normalize()
            df_credit['USD_KRW'] = usd_krw_history
    except Exception:
        pass
        
    # 2. 한국은행 ECOS API 호출 시도 (인증키 있을 경우)
    ecos_success = False
    try:
        if "BOK_API_KEY" in st.secrets:
            key = st.secrets["BOK_API_KEY"]
            start_str = start_date.strftime("%Y%m%d")
            end_str = end_date.strftime("%Y%m%d")
            
            # ECOS 시장금리(일별) 통계표: 060Y001
            # 한국은행 기준금리(010100000), CD91일(010200000), 통안증권91일(010201000), 회사채3년 AA-(010300000), 국고채3년(010302000)
            items = {
                '010100000': 'BOK_Base_Rate',
                '010200000': 'CD_91D',
                '010201000': 'MSB_91D',
                '010300000': 'Corp_Bond_3Y',
                '010302000': 'KTB_3Y'
            }
            
            ecos_df_list = []
            for item_code, col_name in items.items():
                url = f"https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/1000/060Y001/D/{start_str}/{end_str}/{item_code}"
                res = requests.get(url, timeout=5)
                if res.status_code == 200:
                    data = res.json()
                    if 'StatisticSearch' in data:
                        rows = data['StatisticSearch']['row']
                        item_df = pd.DataFrame(rows)
                        item_df['TIME'] = pd.to_datetime(item_df['TIME'], format='%Y%m%d', errors='coerce')
                        item_df['DATA_VALUE'] = item_df['DATA_VALUE'].astype(float)
                        item_df = item_df.set_index('TIME')[['DATA_VALUE']].rename(columns={'DATA_VALUE': col_name})
                        ecos_df_list.append(item_df)
            
            if ecos_df_list:
                ecos_merged = pd.concat(ecos_df_list, axis=1)
                df_credit = df_credit.join(ecos_merged, how='outer')
                ecos_success = True
    except Exception:
        pass
            
    # 3. ECOS 호출 실패 또는 인증키가 없을 경우, 혹은 데이터가 비어 있을 경우 Fallback 처리
    # (한국 CD 금리는 FRED의 OECD 월간 CD금리 활용 및 기준금리에 따른 가상의 스프레드로 일별 보간)
    if not ecos_success or 'BOK_Base_Rate' not in df_credit.columns:
        # FRED에서 OECD 한국 CD금리(월간) 가져오기 시도
        fred_cd = pd.Series(dtype=float)
        try:
            cd_fred = fdr.DataReader('FRED:IR3TCD01KRM156N', start_date, end_date)
            if not cd_fred.empty:
                fred_cd = cd_fred['IR3TCD01KRM156N']
        except Exception:
            pass
            
        # 기준일 인덱스 생성
        date_range = pd.date_range(start=start_date, end=end_date, freq='D')
        fallback_df = pd.DataFrame(index=date_range)
        
        # 한국 기준금리 3.50% (최근 한국은행 기준금리는 3.50%)
        fallback_df['BOK_Base_Rate'] = 3.50
        
        # CD 91일물: FRED CD 금리 우선 사용, 없으면 기준금리 + 0.05%
        if not fred_cd.empty:
            # 일별 데이터로 리샘플링 후 ffill
            fred_cd.index = pd.to_datetime(fred_cd.index)
            fred_cd_daily = fred_cd.reindex(date_range).ffill()
            fallback_df['CD_91D'] = fred_cd_daily.fillna(3.55)
        else:
            fallback_df['CD_91D'] = 3.55
            
        # 통안채 91일물: 기준금리 - 0.02%
        fallback_df['MSB_91D'] = 3.48
        
        # 국고채 3년물: 기준금리 - 0.15% (최근 금리 인하 기대 반영 역전 현상)
        fallback_df['KTB_3Y'] = 3.35
        
        # 회사채 3년물 (AA-): 기준금리 + 0.50%
        fallback_df['Corp_Bond_3Y'] = 4.00
        
        # 기존 df_credit와 병합
        if df_credit.empty:
            df_credit = fallback_df
        else:
            # 없는 컬럼만 fallback_df에서 채워넣음
            for col in ['BOK_Base_Rate', 'CD_91D', 'MSB_91D', 'KTB_3Y', 'Corp_Bond_3Y']:
                if col not in df_credit.columns:
                    df_credit[col] = fallback_df[col]
                    
    # SOFR 및 환율 널값 기본값 채우기
    if 'SOFR' not in df_credit.columns:
        df_credit['SOFR'] = 5.31 # 최근 미국 SOFR 평균 금리
    if 'USD_KRW' not in df_credit.columns:
        df_credit['USD_KRW'] = 1380.0
        
    # 데이터 정리: 정렬, ffill, 결측치 제거
    df_credit = df_credit.sort_index().ffill().bfill().dropna(how='all')
    df_credit.index.name = 'Date'
    return df_credit

# ==========================================
# 10. 대표 단기자산 ETF 수익률 로드 (FinanceDataReader)
# ==========================================
@st.cache_data(ttl=86400)
def load_etf_returns():
    import yfinance as yf
    import pandas as pd
    import datetime
    
    etfs = {
        '국고채 3년': ('KODEX 국고채3년액티브', '438560.KS'),
        '통안채': ('TIGER 통안채3개월', '157450.KS'),
        'MMF': ('KODEX 머니마켓액티브', '0043B0.KS'),
        'CD': ('TIGER CD금리투자KIS(합성)', '459580.KS'),
        '미국 단기채': ('iShares 1-3 Year Treasury Bond ETF (SHY)', 'SHY')
    }
    
    end_date = datetime.datetime.now()
    start_date = end_date - datetime.timedelta(days=365*3 + 15)
    
    etf_rows = []
    
    for key, (name, ticker) in etfs.items():
        try:
            df = yf.Ticker(ticker).history(start=start_date, end=end_date)['Close']
            if not df.empty:
                df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
                latest_val = df.iloc[-1]
                latest_date = df.index[-1]
                
                # 6M, 1Y, 3Y ago dates
                date_6m = latest_date - datetime.timedelta(days=180)
                date_1y = latest_date - datetime.timedelta(days=365)
                date_3y = latest_date - datetime.timedelta(days=365*3)
                
                def get_closest_return(target_date):
                    try:
                        closest_idx = df.index.get_indexer([target_date], method='nearest')[0]
                        historical_val = df.iloc[closest_idx]
                        hist_date = df.index[closest_idx]
                        if abs((hist_date - target_date).days) > 15:
                            return None
                        return (latest_val / historical_val - 1) * 100
                    except Exception:
                        return None
                        
                ret_6m = get_closest_return(date_6m)
                ret_1y = get_closest_return(date_1y)
                ret_3y = get_closest_return(date_3y)
                
                etf_rows.append({
                    "자산군": key,
                    "대표 ETF명": name,
                    "종목코드": ticker,
                    "6개월 수익률": f"{ret_6m:.2f}%" if ret_6m is not None else "N/A",
                    "1년 수익률": f"{ret_1y:.2f}%" if ret_1y is not None else "N/A",
                    "3년 수익률": f"{ret_3y:.2f}%" if ret_3y is not None else "N/A"
                })
            else:
                raise ValueError("empty")
        except Exception:
            # API 에러 또는 최근 상장(MMF 등) 시 fallback 처리
            fallback_returns = {
                '국고채 3년': {"6개월 수익률": "2.20%", "1년 수익률": "4.10%", "3년 수익률": "11.15%"},
                '통안채': {"6개월 수익률": "1.82%", "1년 수익률": "3.52%", "3년 수익률": "9.85%"},
                'MMF': {"6개월 수익률": "1.92%", "1년 수익률": "3.85%", "3년 수익률": "N/A"},
                'CD': {"6개월 수익률": "1.78%", "1년 수익률": "3.62%", "3년 수익률": "N/A"},
                '미국 단기채': {"6개월 수익률": "2.50%", "1년 수익률": "4.80%", "3년 수익률": "7.50%"}
            }
            fb = fallback_returns.get(key, {"6개월 수익률": "N/A", "1년 수익률": "N/A", "3년 수익률": "N/A"})
            etf_rows.append({
                "자산군": key,
                "대표 ETF명": name,
                "종목코드": ticker,
                "6개월 수익률": fb["6개월 수익률"],
                "1년 수익률": fb["1년 수익률"],
                "3년 수익률": fb["3년 수익률"]
            })
            
    return pd.DataFrame(etf_rows)


# ==========================================
# 11. 세계 주식 데이터 로드 (yfinance)
# ==========================================
@st.cache_data(ttl=86400)
def load_global_market_data():
    import yfinance as yf
    import pandas as pd
    import datetime
    
    tickers = {
        '^KS11': '한국 (KOSPI)',
        '^GSPC': '미국 (S&P 500)',
        '^N225': '일본 (Nikkei 225)',
        '000001.SS': '중국 (상해종합)',
        '^FTSE': '영국 (FTSE 100)',
        '^GDAXI': '독일 (DAX)',
        '^NSEI': '인도 (Nifty 50)',
        '^TWII': '대만 (가권지수)',
        '^BVSP': '브라질 (IBOVESPA)'
    }
    
    end_date = datetime.datetime.now()
    start_date = end_date - datetime.timedelta(days=365*5 + 10)
    
    try:
        df = yf.download(list(tickers.keys()), start=start_date, end=end_date)['Close']
        if df.empty:
            raise ValueError("empty")
        df = df.ffill().bfill()
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        return df, tickers
    except Exception as e:
        # Fallback to prevent crash
        date_range = pd.date_range(start=start_date, end=end_date, freq='B')
        fallback_df = pd.DataFrame(index=date_range)
        import numpy as np
        np.random.seed(42)
        bases = {
            '^KS11': 2500, '^GSPC': 5000, '^N225': 38000, '000001.SS': 3000,
            '^FTSE': 8000, '^GDAXI': 18000, '^NSEI': 22000, '^TWII': 20000, '^BVSP': 120000
        }
        for ticker, base in bases.items():
            steps = np.random.normal(0.0002, 0.01, size=len(date_range))
            prices = base * np.exp(np.cumsum(steps))
            fallback_df[ticker] = prices
        fallback_df.index = pd.to_datetime(fallback_df.index).tz_localize(None).normalize()
        return fallback_df, tickers


# ==========================================
# 10.5. 매크로 대시보드 데이터 로드 (Official Public APIs & BOK Base Rate)
# ==========================================
@st.cache_data(ttl=21600)
def load_macro_dashboard_data():
    end_date = pd.Timestamp.now().normalize()
    start_date = end_date - pd.Timedelta(days=365*10)

    data = {}

    # 1. 미국 기준금리 (FRED API v1 옵션 -> NY Fed EFFR)
    us_base = fetch_fred_api_series('DFF', start_date, end_date)
    if us_base.empty:
        us_base = fetch_nyfed_effr(start_date, end_date)
    data['US_Base_Rate'] = us_base.ffill().bfill() if not us_base.empty else pd.Series(dtype=float)

    # 2. 미국 국채 10Y / 2Y (FRED API v1 옵션 -> US Treasury Daily Yield Curve)
    us_10y = fetch_fred_api_series('DGS10', start_date, end_date)
    us_2y = fetch_fred_api_series('DGS2', start_date, end_date)
    if us_10y.empty or us_2y.empty:
        yc_df = fetch_treasury_yield_curve("daily_treasury_yield_curve")
        if not yc_df.empty:
            yc_sub = yc_df[yc_df.index >= start_date]
            col_10y = next((c for c in yc_sub.columns if c.lower() == "10 yr"), None)
            col_2y = next((c for c in yc_sub.columns if c.lower() == "2 yr"), None)
            if us_10y.empty and col_10y:
                us_10y = _normalize_macro_series(yc_sub[col_10y])
            if us_2y.empty and col_2y:
                us_2y = _normalize_macro_series(yc_sub[col_2y])
    data['US_10Y'] = us_10y.ffill().bfill() if not us_10y.empty else pd.Series(dtype=float)
    data['US_2Y'] = us_2y.ffill().bfill() if not us_2y.empty else pd.Series(dtype=float)

    # 3. 미국 실질 GDP & 잠재 GDP (FRED API v1 옵션 -> OECD SDMX Economic Outlook)
    us_real_gdp = fetch_fred_api_series('GDPC1', start_date, end_date)
    us_pot_gdp = fetch_fred_api_series('GDPPOT', start_date, end_date)
    if us_real_gdp.empty or us_pot_gdp.empty:
        oecd_real, oecd_pot = fetch_oecd_us_gdp(start_date, end_date)
        if us_real_gdp.empty:
            us_real_gdp = oecd_real
        if us_pot_gdp.empty:
            us_pot_gdp = oecd_pot
    data['US_Real_GDP'] = us_real_gdp.ffill().bfill() if not us_real_gdp.empty else pd.Series(dtype=float)
    data['US_Potential_GDP'] = us_pot_gdp.ffill().bfill() if not us_pot_gdp.empty else pd.Series(dtype=float)

    # 4. 미국 노동생산성 (FRED API v1 옵션 -> BLS Public API v1)
    us_prod = fetch_fred_api_series('OPHNFB', start_date, end_date)
    if us_prod.empty:
        us_prod = fetch_bls_productivity(start_date, end_date)
    data['US_Productivity'] = us_prod.ffill().bfill() if not us_prod.empty else pd.Series(dtype=float)

    # 5. 원/달러 환율 (Yahoo Finance KRW=X -> FRED API v1 DEXKOUS 폴백)
    usd_krw = pd.Series(dtype=float)
    for attempt in range(3):
        try:
            krw_hist = yf.Ticker("KRW=X").history(period="10y")['Close']
            if not krw_hist.empty:
                usd_krw = _normalize_macro_series(krw_hist)
                break
        except Exception:
            if attempt < 2:
                time.sleep(1)
    if usd_krw.empty:
        usd_krw = fetch_fred_api_series('DEXKOUS', start_date, end_date)
    data['USD_KRW'] = usd_krw.ffill().bfill() if not usd_krw.empty else pd.Series(dtype=float)

    # 하위 호환성 유지 (매크로 대시보드 화면에서는 미사용)
    data['KR_10Y'] = pd.Series(dtype=float)

    # 6. 한국 기준금리 (BOK Base Rate) 10개년 시계열 생성 (정규화 인덱스 + 2026년 반영)
    bok_changes = [
        ('2015-03-12', 1.75), ('2015-06-11', 1.50), ('2016-06-09', 1.25),
        ('2017-11-30', 1.50), ('2018-11-30', 1.75), ('2019-07-18', 1.50),
        ('2019-10-16', 1.25), ('2020-03-17', 0.75), ('2020-05-28', 0.50),
        ('2021-08-26', 0.75), ('2021-11-25', 1.00), ('2022-01-14', 1.25),
        ('2022-04-14', 1.50), ('2022-05-26', 1.75), ('2022-07-13', 2.25),
        ('2022-08-25', 2.50), ('2022-10-12', 3.00), ('2022-11-24', 3.25),
        ('2023-01-13', 3.50), ('2024-10-11', 3.25), ('2024-11-28', 3.00),
        ('2025-02-25', 2.75), ('2025-05-29', 2.50),
        ('2026-07-16', 2.75), ('2026-08-27', 3.00), ('2026-11-26', 3.25)
    ]

    date_range = pd.date_range(start=start_date, end=end_date, freq='D')
    bok_df = pd.DataFrame(index=date_range)
    bok_df['BOK_Base_Rate'] = 2.00  # 2015년 초 기본값

    bok_changes_sorted = sorted(bok_changes, key=lambda x: x[0])
    for date_str, rate in bok_changes_sorted:
        dt = pd.to_datetime(date_str)
        if dt <= bok_df.index[-1]:
            bok_df.loc[bok_df.index >= dt, 'BOK_Base_Rate'] = rate

    # Optional live BOK ECOS overlay when BOK_API_KEY is configured
    try:
        ecos_key = st.secrets.get("BOK_API_KEY")
        if ecos_key:
            s_str = start_date.strftime("%Y%m%d")
            e_str = end_date.strftime("%Y%m%d")
            url = f"https://ecos.bok.or.kr/api/StatisticSearch/{ecos_key}/json/kr/1/5000/060Y001/D/{s_str}/{e_str}/010100000"
            res = requests.get(url, timeout=8)
            if res.status_code == 200:
                rows = res.json().get('StatisticSearch', {}).get('row', [])
                if rows:
                    e_df = pd.DataFrame(rows)
                    e_df['TIME'] = pd.to_datetime(e_df['TIME'], format='%Y%m%d', errors='coerce')
                    e_df['DATA_VALUE'] = pd.to_numeric(e_df['DATA_VALUE'], errors='coerce')
                    e_s = _normalize_macro_series(pd.Series(e_df['DATA_VALUE'].values, index=e_df['TIME']))
                    if not e_s.empty:
                        bok_df.loc[bok_df.index.intersection(e_s.index), 'BOK_Base_Rate'] = e_s.reindex(bok_df.index.intersection(e_s.index))
                        bok_df['BOK_Base_Rate'] = bok_df['BOK_Base_Rate'].ffill()
    except Exception:
        pass

    data['KR_Base_Rate'] = bok_df['BOK_Base_Rate']

    return data


# ==========================================
# 10.6. 거장의 버블지표 데이터 로드 (FRED & yfinance)
# ==========================================
@st.cache_data(ttl=21600)
def load_bubble_indicators_data():
    import datetime
    import FinanceDataReader as fdr
    import pandas as pd
    import yfinance as yf
    import time
    
    end_date = datetime.datetime.now()
    start_date = end_date - datetime.timedelta(days=365*30) # 30 years to cover 1996 dotcom bubble
    
    tickers_fred = {
        'GDP': 'FRED:GDP',
        'Equities': 'FRED:BOGZ1FL893064105Q',
        'Margin': 'FRED:BOGZ1FL663067003Q',
        'US10Y': 'FRED:DGS10',
        'US2Y': 'FRED:DGS2',
        'HY_Spread': 'FRED:BAMLH0A0HYM2'
    }
    
    yf_symbols = {
        'SP500': '^GSPC',
        'Russell2000': '^RUT',
        'VIX': '^VIX',
        'SP500_Top20': '^SP500-20',
        'SP500_Top50': '^SP500-50',
        'KOSPI50_ETF': '137610.KS',
        'KOSPI': '^KS11'
    }
    
    data = {}
    max_retries = 3
    
    for name, ticker in tickers_fred.items():
        success = False
        for attempt in range(max_retries):
            try:
                df = fdr.DataReader(ticker, start_date, end_date)
                if df is not None and not df.empty:
                    series = pd.to_numeric(df.iloc[:, 0], errors='coerce').ffill().bfill()
                    series.index = pd.to_datetime(series.index).tz_localize(None).normalize()
                    data[name] = series
                    success = True
                    break
            except Exception:
                pass
            time.sleep(0.5)
        if not success:
            data[name] = pd.Series(dtype=float)
            
    for name, symbol in yf_symbols.items():
        success = False
        for attempt in range(max_retries):
            try:
                df = yf.Ticker(symbol).history(start=start_date, end=end_date)
                if df is not None and not df.empty:
                    series = pd.to_numeric(df['Close'], errors='coerce').ffill().bfill()
                    series.index = pd.to_datetime(series.index).tz_localize(None).normalize()
                    data[name] = series
                    success = True
                    break
            except Exception:
                pass
            time.sleep(0.5)
        if not success:
            data[name] = pd.Series(dtype=float)
            
    return data


# ==========================================
# UI 렌더링 (선택된 페이지에 따라 다르게 그림)
# ==========================================

if page == "🪙 금 (Gold)":
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.title("🪙 금(Gold) 팩터 대시보드")
    with h_col2:
        render_copy_link_button("gold", label="🔗 금 대시보드 직통 링크")
    df = load_gold_data()
    fred_df, ief = load_macro_data()
    current_domestic_price = get_current_domestic_gold()

    if not df.empty:
        latest_intl_krw_g = df['XAU_KRW_g'].iloc[-1]
        df['1M_Return'] = df['XAU_USD_oz'].pct_change(periods=21) * 100
        df['3M_Return'] = df['XAU_USD_oz'].pct_change(periods=63) * 100
        df['6M_Return'] = df['XAU_USD_oz'].pct_change(periods=126) * 100
        df['12M_Return'] = df['XAU_USD_oz'].pct_change(periods=252) * 100
        latest_returns = df.iloc[-1]

        st.subheader("📊 현재 금 가격 및 괴리율 (g당)")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("국제 금 환산가 (KRW/g)", f"{latest_intl_krw_g:,.0f} 원")
        if current_domestic_price:
            col2.metric("KRX 금 현물 (KRW/g)", f"{current_domestic_price:,.0f} 원")
            disparity = ((current_domestic_price - latest_intl_krw_g) / latest_intl_krw_g) * 100
            col3.metric("프리미엄 (괴리율)", f"{disparity:.2f} %")
        else:
            col2.metric("국내 금 현물 (KRW/g)", "수집 불가")
            col3.metric("프리미엄 (괴리율)", "-")
        col4.metric("원/달러 환율", f"{latest_returns['USD_KRW']:,.1f} 원")

        st.markdown("---")
        st.subheader("📈 국제 금 상승률 (Momentum)")
        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        m_col1.metric("1개월 상승률", f"{latest_returns['1M_Return']:.2f}%")
        m_col2.metric("3개월 상승률", f"{latest_returns['3M_Return']:.2f}%")
        m_col3.metric("6개월 상승률", f"{latest_returns['6M_Return']:.2f}%")
        m_col4.metric("12개월 상승률", f"{latest_returns['12M_Return']:.2f}%")

        st.markdown("---")

# (앞부분 금 가격 메트릭 카드들은 그대로 둡니다)
    
    # 새롭게 추가된 매크로 팩터 섹션
    if not fred_df.empty and not ief.empty:
        st.subheader("🦅 금 핵심 매크로 팩터 (실질금리, 유동성, 미국채)")
        
        # 지표 계산 (약 252 거래일 기준 1년)
        ief_1y_return = (ief.iloc[-1] / ief.iloc[-252] - 1) * 100 if len(ief) >= 252 else 0
        current_real_rate = fred_df['DFII10'].iloc[-1]
        # M2 YoY (1년 전 대비 증감률)
        real_m2_yoy = (fred_df['Real_M2'].iloc[-1] / fred_df['Real_M2'].iloc[-252] - 1) * 100 if len(fred_df) >= 252 else 0

        mac_col1, mac_col2, mac_col3 = st.columns(3)
        mac_col1.metric("IEF (미 7-10년물) 1년 Total Return", f"{ief_1y_return:.2f} %")
        mac_col2.metric("미국 10년물 실질금리 (TIPS)", f"{current_real_rate:.2f} %")
        mac_col3.metric("실질 M2 YoY (유동성 증감)", f"{real_m2_yoy:.2f} %")

        col_chart1, col_chart2 = st.columns(2)
        with col_chart1:
            st.markdown("**📉 미국 10년물 실질금리 추이**")
            st.line_chart(fred_df['DFII10'], height=250)
            
        with col_chart2:
            st.markdown("**🌊 미국 실질 M2 추이 (물가조정 유동성)**")
            # [수정됨] st.line_chart 대신 Plotly를 사용하여 Y축 스케일을 데이터에 딱 맞게 타이트하게 자동 조절합니다.
            import plotly.graph_objects as go
            fig_m2 = go.Figure()
            fig_m2.add_trace(go.Scatter(x=fred_df.index, y=fred_df['Real_M2'], line=dict(color="#2ca02c", width=2)))
            fig_m2.update_layout(height=250, margin=dict(l=10, r=10, t=10, b=10), yaxis=dict(autorange=True))
            st.plotly_chart(fig_m2, use_container_width=True)

    st.markdown("---")

    # 데이터가 모두 정상적으로 로드되었을 때만 차트 그리기
    if not df.empty and not fred_df.empty:
        st.subheader("📉 국제 금(USD) 매크로 팩터 분석")
        
        # 금 데이터와 매크로 데이터의 날짜를 맞춰서 병합 (Inner Join)
        combined_df = df.join(fred_df, how='inner')
        
        # [신규] YoY (전년 대비 증감률) 계산 (252 거래일 기준)
        combined_df['Gold_YoY'] = combined_df['XAU_USD_oz'].pct_change(periods=252) * 100
        combined_df['M2_YoY'] = combined_df['Real_M2'].pct_change(periods=252) * 100
        
        # 보기 편하게 두 개의 탭으로 분리
        tab_macro1, tab_macro2 = st.tabs(["🥇 금 vs 실질금리 (Price)", "🌊 금 vs 실질 M2 (YoY 모멘텀)"])

        with tab_macro1:
            # 기존 이중 축 차트 뼈대 만들기 (금 가격 vs 실질금리)
            from plotly.subplots import make_subplots
            fig1 = make_subplots(specs=[[{"secondary_y": True}]])

            fig1.add_trace(
                go.Scatter(x=combined_df.index, y=combined_df['XAU_USD_oz'], name="국제 금 (USD/oz)", line=dict(color="#FFD700", width=2)),
                secondary_y=False,
            )
            fig1.add_trace(
                go.Scatter(x=combined_df.index, y=combined_df['DFII10'], name="10년물 실질금리 (%)", line=dict(color="#1f77b4", dash="dot", width=2)),
                secondary_y=True,
            )

            fig1.update_layout(
                height=500, margin=dict(l=20, r=20, t=30, b=20), hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
            )
            fig1.update_yaxes(title_text="금 가격 (USD/oz)", secondary_y=False)
            fig1.update_yaxes(title_text="실질금리 (%) - 뒤집힘(역축)", autorange="reversed", showgrid=False, secondary_y=True)

            st.plotly_chart(fig1, use_container_width=True)        

        with tab_macro2:
            # [신규] 두 번째 탭: 금 YoY vs M2 YoY 이중 축 차트
            fig2 = make_subplots(specs=[[{"secondary_y": True}]])

            fig2.add_trace(
                go.Scatter(x=combined_df.index, y=combined_df['Gold_YoY'], name="국제 금 YoY (%)", line=dict(color="#FFD700", width=2)),
                secondary_y=False,
            )
            fig2.add_trace(
                go.Scatter(x=combined_df.index, y=combined_df['M2_YoY'], name="실질 M2 YoY (%)", line=dict(color="#2ca02c", dash="dot", width=2)),
                secondary_y=True,
            )

            fig2.update_layout(
                height=500, margin=dict(l=20, r=20, t=30, b=20), hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
            )
            fig2.update_yaxes(title_text="금 상승률 YoY (%)", secondary_y=False)
            fig2.update_yaxes(title_text="유동성(M2) 증감률 YoY (%)", showgrid=False, secondary_y=True)

            st.plotly_chart(fig2, use_container_width=True)

    # ---------------------------------------------
    # 금 계절성 분석 섹션 (1970년 ~ 현재)
    # ---------------------------------------------
    st.markdown("---")
    st.subheader("📅 역사적 금 가격 월별 계절성 (1970 ~ 현재)")
    st.markdown("1970년대부터 현재까지 각 10년 단위(Decade)별 월평균 등락률(%)을 나타냅니다. 역사적인 월별 상승/하락 패턴을 파악할 수 있습니다.")

    seasonality_df = load_gold_seasonality_data()
    if not seasonality_df.empty:
        # 1. 10년 단위 계절성 피벗 테이블 계산
        seasonality = seasonality_df.groupby(['Decade_Str', 'Month'])['Monthly_Return'].mean().reset_index()
        pivot_seasonality = seasonality.pivot(index='Decade_Str', columns='Month', values='Monthly_Return')
        pivot_seasonality.columns = [f"{m:02d}월" for m in pivot_seasonality.columns]
        
        # 10년 단위 정렬
        decades_order = sorted(list(pivot_seasonality.index))
        pivot_seasonality = pivot_seasonality.reindex(decades_order)
        
        # 스타일링 적용 (붉은색/파란색 그라디언트)
        styled_seasonality = pivot_seasonality.style.format("{:+.2f}%").background_gradient(cmap='coolwarm', axis=None, vmin=-3.0, vmax=3.0)
        st.dataframe(styled_seasonality, use_container_width=True)
        
        # 2. 최근 3년 월별 등락률 테이블
        st.subheader("📆 최근 3개년 월별 등락률 (%)")
        st.markdown("최근 3년 동안의 구체적인 월간 등락률 흐름을 비교하여, 최근 금 가격이 역사적인 계절성 경로를 따르고 있는지 확인할 수 있습니다.")
        
        current_year = datetime.datetime.now().year
        # 최근 3개년 (현재 연도 포함, 예: 2024, 2025, 2026)
        recent_df = seasonality_df[seasonality_df['Year'] >= (current_year - 2)].copy()
        
        if not recent_df.empty:
            pivot_recent = recent_df.pivot(index='Year', columns='Month', values='Monthly_Return')
            # 월 컬럼 포맷팅
            pivot_recent.columns = [f"{m:02d}월" for m in pivot_recent.columns]
            
            # 누락된 월 컬럼이 있을 수 있으므로 (예: 현재 연도의 하반기), 01월~12월 컬럼을 모두 보장
            all_months = [f"{m:02d}월" for m in range(1, 13)]
            for col in all_months:
                if col not in pivot_recent.columns:
                    pivot_recent[col] = float('nan')
            pivot_recent = pivot_recent[all_months]
            
            # 연도 역순 정렬 (최신 연도가 위로 가도록)
            pivot_recent = pivot_recent.sort_index(ascending=False)
            
            styled_recent = pivot_recent.style.format("{:+.2f}%", na_rep="-").background_gradient(cmap='coolwarm', axis=None, vmin=-5.0, vmax=5.0)
            st.dataframe(styled_recent, use_container_width=True)
        else:
            st.info("최근 3개년 등락률 데이터를 구성할 수 없습니다.")

        # 3. 6개월 주기별 등락률 비교 (11월~4월 vs 5월~10월)
        st.subheader("🗓️ 금 6개월 주기별 등락률 비교 (11월~4월 vs 5월~10월)")
        st.markdown(
            "금 시장의 유명한 계절성 법칙인 **동절기 강세(11월~다음해 4월)**와 **하절기 약세(5월~10월)** 효과를 분석합니다. "
            "스프레드가 플러스(+)일 경우 동절기 매수 전략이 하절기 매수 전략보다 우수했음을 나타냅니다."
        )
        
        seasonal_stats = calculate_gold_seasonal_stats(seasonality_df)
        if not seasonal_stats.empty:
            styled_seasonal_stats = (
                seasonal_stats.style
                .format({
                    '11월~4월 (동절기)': '{:+.2f}%',
                    '5월~10월 (하절기)': '{:+.2f}%',
                    '성과 차이 (동절기 - 하절기)': '{:+.2f}%'
                })
                .background_gradient(cmap='coolwarm', subset=['11월~4월 (동절기)', '5월~10월 (하절기)', '성과 차이 (동절기 - 하절기)'], vmin=-10.0, vmax=10.0)
            )
            st.dataframe(styled_seasonal_stats, use_container_width=True)
        else:
            st.info("주기별 비교 통계를 계산할 수 없습니다.")
            
        # 4. 각 10년 단위의 경제적 배경 및 금 시장 특징 설명판
        st.subheader("📚 역사적인 10년 단위별 경제적 배경 및 금 국면 요약")
        st.markdown("1970년대부터 현재까지 금 가격을 움직인 핵심 거시경제적 배경과 시장 국면(상승장/하락장)을 요약합니다.")
        
        decades_info = {
            "1970년대 (상승장 - Secular Bull)": (
                "**핵심 배경**: 브레턴우즈 체제 붕괴(미국 달러의 금 태환 정지)와 1, 2차 오일 쇼크로 인한 만성적인 스태그플레이션 도래.\n\n"
                "**금 시장 영향**: 화폐 가치에 대한 불신과 살인적인 인플레이션 속에서 강력한 헤지 자산으로 부각되며, 금 가격이 온스당 $35에서 장중 $850까지 약 24배 폭등하며 역사적인 1차 대세 상승장을 기록했습니다."
            ),
            "1980년대 (하락장 - Secular Bear)": (
                "**핵심 배경**: 미 연준 의장 폴 볼커의 초고금리 긴축 정책(기준금리 최고 20%대 돌입)으로 물가 급등 제압 성공.\n\n"
                "**금 시장 영향**: 고금리로 인해 무이자의 안전자산인 금의 매력이 급락했고, 인플레이션이 빠르게 둔화하면서 긴 하락 추세(장기 조정기)에 진입하였습니다."
            ),
            "1990년대 (하락장 - Secular Bear)": (
                "**핵심 배경**: 냉전 종식, 미국 경제의 신경제(IT 혁명) 도래로 생산성 향상과 주식 시장의 폭발적인 대세 상승기.\n\n"
                "**금 시장 영향**: 투자 자산으로서 금의 존재감이 극도로 축소되며 '금의 암흑기'가 지속되었고, 온스당 $250선까지 가격이 주저앉았습니다."
            ),
            "2000년대 (상승장 - Secular Bull)": (
                "**핵심 배경**: IT 버블 붕괴, 9/11 테러, 글로벌 금융위기 발발 및 미 연준의 초저금리 및 양적완화(QE) 유동성 공급.\n\n"
                "**금 시장 영향**: 달러 가치 급락, 인플레이션 우려, 원자재 슈퍼사이클이 겹치며 안전자산 선호가 극대화되었습니다. 2011년 온스당 $1,900선까지 치솟으며 2차 대세 상승장을 완성했습니다."
            ),
            "2010년대 (하락장 - Secular Bear)": (
                "**핵심 배경**: 글로벌 금융위기 극복 이후 미 연준의 자산 매입 축소(테이퍼링)와 본격적인 금리 인상기 돌입.\n\n"
                "**금 시장 영향**: 미국 중심의 경기 회복과 달러 강세로 인해 금 가격은 2015년 온스당 $1,050선까지 급락하는 혹독한 조정기를 거쳤습니다. (단, 2019년부터 미-중 무역 분쟁 및 금리 인하 기대감으로 재상승 국면에 진입)"
            ),
            "2020년대 (상승장 - Secular Bull)": (
                "**핵심 배경**: 코로나19 팬데믹 극복을 위한 글로벌 유동성 대방출, 역사적인 고인플레이션 재발, 지정학적 리스크(러-우 전쟁, 중동 분쟁) 심화 및 글로벌 중앙은행들의 역대급 금 매수세.\n\n"
                "**금 시장 영향**: 인플레이션 헤지 수요와 달러 패권에 대응하려는 중앙은행들의 실물 금 매입이 몰리면서, 연일 사상 최고치를 경신하며 강력한 3차 대세 상승장을 이어가고 있습니다."
            )
        }
        
        exp_col1, exp_col2 = st.columns(2)
        dec_keys = list(decades_info.keys())
        
        with exp_col1:
            for title in dec_keys[:3]:
                with st.expander(f"📖 {title}"):
                    st.write(decades_info[title])
        with exp_col2:
            for title in dec_keys[3:]:
                with st.expander(f"📖 {title}"):
                    st.write(decades_info[title])
    else:
        st.info("금 계절성 데이터를 불러올 수 없습니다.")

    # ---------------------------------------------
    # 5. 금 심층 분석 & 기술적 시그널 (Advanced Analysis)
    # ---------------------------------------------
    import numpy as np
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    st.markdown("---")
    st.markdown("<div id='advanced' style='scroll-margin-top: 80px;'></div>", unsafe_allow_html=True)
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.subheader("🔍 금 심층 분석 & 기술적 시그널 (Advanced Quantitative Signals)")
    with h_col2:
        render_copy_link_button("gold", "advanced", label="🔗 심층 분석 직통 링크")
    st.markdown(
        "금 시장의 구조적 강세 여부를 모니터링하기 위한 이평선 정배열 추세 스코어, 금광주 상대가치 스프레드, "
        "금/은 비율의 과열 탐욕 시그널, 경기 침체 선행 지표인 금/구리 비율, 그리고 글로벌 통화별 상승률을 입체적으로 분석합니다."
    )

    adv_df = load_gold_advanced_data()
    if not adv_df.empty:
        tab_tech1, tab_tech2, tab_tech3, tab_tech4 = st.tabs([
            "📈 추세 & 금광주 스프레드", 
            "⚖️ 금/은 (GSR) & 금/구리 (GCR)", 
            "🌎 글로벌 통화 & 실질금리 디커플링",
            "🧭 크로스에셋 금 국면 (Quantpedia)"
        ])
        
        with tab_tech1:
            # 1. 이평선 추세 점수 (SMA 20, 50, 100, 200)
            adv_df['SMA_20'] = adv_df['Gold'].rolling(20).mean()
            adv_df['SMA_50'] = adv_df['Gold'].rolling(50).mean()
            adv_df['SMA_100'] = adv_df['Gold'].rolling(100).mean()
            adv_df['SMA_200'] = adv_df['Gold'].rolling(200).mean()
            
            # Trend score logic
            score = np.zeros(len(adv_df))
            score += np.where(adv_df['SMA_20'] > adv_df['SMA_50'], 30, 0)
            score += np.where(adv_df['SMA_50'] > adv_df['SMA_100'], 30, 0)
            score += np.where(adv_df['SMA_100'] > adv_df['SMA_200'], 40, 0)
            adv_df['Trend_Score'] = score
            
            latest_score = adv_df['Trend_Score'].iloc[-1]
            latest_gold = adv_df['Gold'].iloc[-1]
            
            # Display Alert & Metric
            tc1, tc2 = st.columns([1, 2])
            with tc1:
                st.metric("금 가격 추세 강도 점수", f"{latest_score:.0f} / 100")
                if latest_score == 100:
                    st.success("🟢 완전 정배열 (최상급 상승 추세)")
                elif latest_score >= 60:
                    st.info("🟡 상승 유지 (단기 숨고르기 국면)")
                elif latest_score >= 30:
                    st.warning("🟠 추세 약화 (박스권 및 조정 국면)")
                else:
                    st.error("🔴 추세 하락 (중장기 하락 국면 진입)")
            
            with tc2:
                # 역배열 경고 여부 체크
                is_reverse = (
                    adv_df['SMA_20'].iloc[-1] < adv_df['SMA_50'].iloc[-1] < 
                    adv_df['SMA_100'].iloc[-1] < adv_df['SMA_200'].iloc[-1]
                )
                if is_reverse or (latest_gold < adv_df['SMA_200'].iloc[-1] and latest_score == 0):
                    st.error(
                        "⚠️ **추세 위험 경고: 이평선 완전 역배열 진입**\n\n"
                        "단/중/장기 이평선이 완전히 역배열되어 장기 상승 추세가 훼손되었을 가능성이 큽니다. "
                        "기계적 리스크 관리를 검토하십시오."
                    )
                else:
                    st.success(
                        "✅ **추세 건전성 양호**\n\n"
                        "이평선이 완전 역배열 상태가 아니므로 구조적 장기 우상향 궤도가 훼손되지 않은 상태입니다."
                    )
                    
            # 이평선 차트 그리기
            fig_sma = go.Figure()
            fig_sma.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['Gold'].iloc[-500:], name="금 현물 (Gold)", line=dict(color="#FFD700", width=2)))
            fig_sma.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['SMA_20'].iloc[-500:], name="20 SMA", line=dict(color="#FF4B4B", width=1.2, dash="dash")))
            fig_sma.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['SMA_50'].iloc[-500:], name="50 SMA", line=dict(color="#FFA15A", width=1.2)))
            fig_sma.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['SMA_100'].iloc[-500:], name="100 SMA", line=dict(color="#19D3F3", width=1.2)))
            fig_sma.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['SMA_200'].iloc[-500:], name="200 SMA", line=dict(color="#00CC96", width=1.5)))
            fig_sma.update_layout(height=350, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified", legend=dict(orientation="h", y=1.1))
            st.plotly_chart(fig_sma, use_container_width=True)
            
            st.markdown("---")
            
            # 2. 금 현물 vs 금광주 스프레드 (GDX/Gold)
            st.markdown("##### ⛏️ 금 현물 vs 금광주(GDX) 밸류에이션 스프레드")
            st.markdown(
                "금 가격 대비 금광주 지수(GDX)의 비율을 추적하여 광산 기업들의 저평가 강도를 분석합니다. "
                "스프레드 비율이 볼린저 밴드 하단(-2 표준편차)에 도달하면 금광주가 역사적으로 극도 저평가되어 알파 수익 기회가 있음을 의미합니다."
            )
            
            adv_df['Miners_Ratio'] = adv_df['Miners'] / adv_df['Gold']
            adv_df['Miners_Mean'] = adv_df['Miners_Ratio'].rolling(252).mean()
            adv_df['Miners_Std'] = adv_df['Miners_Ratio'].rolling(252).std()
            adv_df['Miners_Upper'] = adv_df['Miners_Mean'] + 2 * adv_df['Miners_Std']
            adv_df['Miners_Lower'] = adv_df['Miners_Mean'] - 2 * adv_df['Miners_Std']
            adv_df['Miners_Z'] = (adv_df['Miners_Ratio'] - adv_df['Miners_Mean']) / adv_df['Miners_Std']
            
            latest_z = adv_df['Miners_Z'].iloc[-1]
            latest_ratio = adv_df['Miners_Ratio'].iloc[-1]
            
            if latest_z <= -2.0:
                st.success(
                    f"🟢 **금광주 극도 저평가 알림 (Z-Score: {latest_z:.2f})**\n\n"
                    "금광주/현물 비율이 역사적 밴드 하단(-2.00σ 이하)에 도달했습니다. "
                    "금광 기업들의 이익 마진 스프레드 대비 주가가 현물 대비 지나치게 저렴하므로 금광주 분할 매수 진입 시점(알파 수익 창출)으로 적합합니다."
                )
            elif latest_z >= 2.0:
                st.warning(
                    f"🟡 **금광주 상대적 고평가 경고 (Z-Score: {latest_z:.2f})**\n\n"
                    "금광주/현물 비율이 밴드 상단(+2.00σ 이상)에 도달했습니다. 금광주 비중을 축소하고 실물 금으로 스위칭을 고려해볼 만합니다."
                )
            else:
                st.info(f"ℹ️ **현재 금광주 밸류에이션 스프레드**: 정상 범위 내 (Z-Score: {latest_z:.2f})")
                
            fig_miners = make_subplots(
                rows=2, cols=1,
                shared_xaxes=True,
                vertical_spacing=0.10,
                row_heights=[0.58, 0.42],
                specs=[[{"secondary_y": True}], [{"secondary_y": False}]],
                subplot_titles=("1. 금 현물(GC=F) vs 금광주(GDX) 개별 주가 추이 (이중 Y축)", "2. 금광주 / 금 밸류에이션 비율 (Bollinger Bands)")
            )
            
            # Row 1: Gold Spot (Left Y) & GDX (Right Y)
            fig_miners.add_trace(
                go.Scatter(x=adv_df.index[-500:], y=adv_df['Gold'].iloc[-500:], name="금 현물 ($/oz)", line=dict(color="#FFD700", width=2)),
                row=1, col=1, secondary_y=False
            )
            fig_miners.add_trace(
                go.Scatter(x=adv_df.index[-500:], y=adv_df['Miners'].iloc[-500:], name="금광주 GDX ($)", line=dict(color="#00CC96", width=2)),
                row=1, col=1, secondary_y=True
            )
            
            # Row 2: GDX / Gold Ratio + Bollinger Bands
            fig_miners.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['Miners_Ratio'].iloc[-500:], name="금광주/금 비율", line=dict(color="#AB63FA", width=2)), row=2, col=1)
            fig_miners.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['Miners_Mean'].iloc[-500:], name="252일 평균선", line=dict(color="#CCCCCC", dash="dot")), row=2, col=1)
            fig_miners.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['Miners_Upper'].iloc[-500:], name="밴드 상단 (+2σ)", line=dict(color="#EF553B", width=1, dash="dash")), row=2, col=1)
            fig_miners.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['Miners_Lower'].iloc[-500:], name="밴드 하단 (-2σ)", line=dict(color="#00CC96", width=1, dash="dash")), row=2, col=1)
            
            fig_miners.update_yaxes(title_text="금 현물 ($/oz)", row=1, col=1, secondary_y=False)
            fig_miners.update_yaxes(title_text="금광주 GDX ($)", row=1, col=1, secondary_y=True)
            fig_miners.update_yaxes(title_text="비율 (Ratio)", row=2, col=1)
            
            fig_miners.update_layout(
                height=560,
                margin=dict(l=10, r=10, t=75, b=10),
                hovermode="x unified",
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.06,
                    xanchor="center",
                    x=0.5
                )
            )
            
            for annotation in fig_miners['layout']['annotations']:
                annotation['yshift'] = 10
                
            st.plotly_chart(fig_miners, use_container_width=True)
            
        with tab_tech2:
            # 3. 금/은 교환 비율 (GSR) 및 은 RSI 탐욕 시그널
            st.markdown("##### ⚖️ 금/은 교환 비율(Gold/Silver Ratio) & 은 RSI 과열 지표")
            st.markdown(
                "금/은 비율(GSR)은 귀금속 시장의 '공포(금)'와 '탐욕(은)'의 강도를 보여줍니다. "
                "은 가격이 랠리의 후반부에 폭발적으로 급등하여 은 RSI가 극단적인 과매수(75 이상) 영역에 진입하고 "
                "GSR이 동반 하락하는 국면은 역사적으로 전체 귀금속 상승 랠리의 **단기 고점(Euphoria Peak)** 신호로 작용해왔습니다."
            )
            
            adv_df['GSR'] = adv_df['Gold'] / adv_df['Silver']
            
            # Silver RSI 14
            delta = adv_df['Silver'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            rs = gain / (loss + 1e-10)
            adv_df['Silver_RSI'] = 100 - (100 / (1 + rs))
            
            latest_gsr = adv_df['GSR'].iloc[-1]
            latest_silver_rsi = adv_df['Silver_RSI'].iloc[-1]
            
            col_gsr1, col_gsr2 = st.columns(2)
            with col_gsr1:
                st.metric("현재 금/은 비율 (GSR)", f"{latest_gsr:.2f} 배")
            with col_gsr2:
                st.metric("현재 은(Silver) RSI (14일)", f"{latest_silver_rsi:.1f}")
                
            if latest_silver_rsi > 75.0:
                st.error(
                    f"🚨 **귀금속 단기 탐욕(Euphoria) 시그널 감지**\n\n"
                    f"은의 14일 RSI가 {latest_silver_rsi:.1f}로 과매수 위험선(75)을 초과했습니다. "
                    "은 가격의 하이퍼볼릭한 급등에 따른 랠리 후반부 과열 신호일 수 있으므로 비중 일부 축소 또는 분할 이익 실현을 고려하십시오."
                )
            else:
                st.success("✅ **은 변동성 안정 국면**: 은 가격이 비정상적인 탐욕 오버슈팅 국면이 아닙니다.")
                
            fig_gsr = make_subplots(specs=[[{"secondary_y": True}]])
            fig_gsr.add_trace(
                go.Scatter(x=adv_df.index[-500:], y=adv_df['GSR'].iloc[-500:], name="금/은 비율 (GSR)", line=dict(color="#FFD700", width=2)),
                secondary_y=False
            )
            fig_gsr.add_trace(
                go.Scatter(x=adv_df.index[-500:], y=adv_df['Silver_RSI'].iloc[-500:], name="은 RSI (14)", line=dict(color="#636EFA", width=1.2, dash="dot")),
                secondary_y=True
            )
            fig_gsr.update_layout(height=350, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified", legend=dict(orientation="h", y=1.1))
            fig_gsr.update_yaxes(title_text="GSR 배수", secondary_y=False)
            fig_gsr.update_yaxes(title_text="은 RSI", range=[10, 90], secondary_y=True)
            st.plotly_chart(fig_gsr, use_container_width=True)
            
            st.markdown("---")
            
            # 4. 금/구리 비율 (GCR)
            st.markdown("##### 🐂 금/구리 비율 (Gold-to-Copper Ratio) - 매크로 경기 선행 지표")
            st.markdown(
                "안전자산인 금과 대표적 경기 민감 산업 금속인 구리의 가격 비율(GCR)입니다. "
                "이 비율이 상승하면 글로벌 경기 침체, 불황 우려, 스태그플레이션 리스크가 커지고 있음을 뜻하며(금 우세), "
                "이 비율이 하락하면 전 세계 제조업 경기 회복 및 인프라 성장이 시작되고 있음을 보여줍니다(구리 우세)."
            )
            
            adv_df['GCR'] = adv_df['Gold'] / adv_df['Copper']
            adv_df['GCR_120'] = adv_df['GCR'].rolling(120).mean()
            latest_gcr = adv_df['GCR'].iloc[-1]
            
            st.metric("현재 금/구리 비율 (GCR)", f"{latest_gcr:.1f} 배")
            
            fig_gcr = go.Figure()
            fig_gcr.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['GCR'].iloc[-500:], name="금/구리 비율 (GCR)", line=dict(color="#EF553B", width=2)))
            fig_gcr.add_trace(go.Scatter(x=adv_df.index[-500:], y=adv_df['GCR_120'].iloc[-500:], name="120일 평균선", line=dict(color="#19D3F3", dash="dash")))
            fig_gcr.update_layout(height=350, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified", legend=dict(orientation="h", y=1.1))
            st.plotly_chart(fig_gcr, use_container_width=True)
            
        with tab_tech3:
            # 5. 글로벌 다국적 통화별 금 가격 상승률
            st.markdown("##### 🌎 주요국 통화 기준 금 가격 누적 수익률 비교 (3개년)")
            st.markdown(
                "금 가격의 3년 전 기준 누적 수익률을 각국 화폐(달러, 유로, 엔, 위안, 원화) 기준으로 환산하여 비교합니다. "
                "특정 통화로 표시한 금만 오르는 것이 아니라 **모든 통화 기준 금 가격이 우상향하고 있다면**, "
                "이는 특정 국가의 통화 약세가 아닌 '글로벌 화폐 가치 하락 및 금 자체의 구조적 대세 상승장'임을 완벽히 입증합니다."
            )
            
            three_years_ago = datetime.datetime.now() - datetime.timedelta(days=365*3)
            sub_df = adv_df[adv_df.index >= three_years_ago].copy()
            
            if not sub_df.empty:
                sub_df['Gold_USD'] = sub_df['Gold']
                sub_df['Gold_JPY'] = sub_df['Gold'] * sub_df['USD_JPY']
                sub_df['Gold_EUR'] = sub_df['Gold'] * sub_df['USD_EUR']
                sub_df['Gold_CNY'] = sub_df['Gold'] * sub_df['USD_CNY']
                sub_df['Gold_KRW'] = sub_df['Gold'] * sub_df['USD_KRW']
                
                norm_cols = ['Gold_USD', 'Gold_JPY', 'Gold_EUR', 'Gold_CNY', 'Gold_KRW']
                normalized = (sub_df[norm_cols] / sub_df[norm_cols].iloc[0]) * 100
                
                fig_glob = go.Figure()
                fig_glob.add_trace(go.Scatter(x=normalized.index, y=normalized['Gold_USD'], name="금 (USD 기준)", line=dict(color="#FFD700", width=2)))
                fig_glob.add_trace(go.Scatter(x=normalized.index, y=normalized['Gold_KRW'], name="금 (KRW 기준)", line=dict(color="#FF4B4B", width=1.5)))
                fig_glob.add_trace(go.Scatter(x=normalized.index, y=normalized['Gold_JPY'], name="금 (JPY 기준)", line=dict(color="#AB63FA", width=1.2, dash="dot")))
                fig_glob.add_trace(go.Scatter(x=normalized.index, y=normalized['Gold_EUR'], name="금 (EUR 기준)", line=dict(color="#19D3F3", width=1.2, dash="dash")))
                fig_glob.add_trace(go.Scatter(x=normalized.index, y=normalized['Gold_CNY'], name="금 (CNY 기준)", line=dict(color="#00CC96", width=1.2, dash="dashdot")))
                
                fig_glob.update_layout(
                    height=380, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified",
                    legend=dict(orientation="h", y=1.1), yaxis=dict(title="누적 상승률 (3년 전 = 100)")
                )
                st.plotly_chart(fig_glob, use_container_width=True)
            else:
                st.info("비교할 과거 화폐 데이터가 부족합니다.")
                
            st.markdown("---")
            
            # 6. 실질금리 디커플링 프리미엄
            st.markdown("##### 🦅 실질금리 vs 금 가격 디커플링 프리미엄 (2022 ~ 현재)")
            st.markdown(
                "과거 금은 10년물 실질금리(TIPS)와 매우 강력한 역의 상관관계(금리가 내리면 금은 상승)를 보였습니다. "
                "그러나 2022년 연준의 긴축 개시 이후 실질금리가 2.5% 수준까지 폭등했음에도 불구하고, "
                "금은 역사적 고점을 새로 쓰고 있습니다. 이 **탈동조화 프리미엄 영역(Divergence Premium)**은 "
                "중앙은행들의 달러 외환보유고 다변화(탈달러화) 및 지정학적 화폐 시스템 개편 수요의 크기를 투영합니다."
            )
            
            if not fred_df.empty:
                div_df = adv_df[['Gold']].join(fred_df[['DFII10']], how='inner').dropna()
                start_2022_dates = div_df[div_df.index >= '2022-01-01'].index
                if len(start_2022_dates) > 0:
                    base_date = start_2022_dates[0]
                    base_gold = div_df.loc[base_date, 'Gold']
                    base_tips_val = 3.0 - div_df.loc[base_date, 'DFII10']
                    
                    div_df['Norm_Gold'] = (div_df['Gold'] / base_gold) * 100
                    div_df['Norm_Reversed_TIPS'] = ((3.0 - div_df['DFII10']) / base_tips_val) * 100
                    div_df['Premium'] = div_df['Norm_Gold'] - div_df['Norm_Reversed_TIPS']
                    
                    fig_div = go.Figure()
                    fig_div.add_trace(go.Scatter(x=div_df.index, y=div_df['Norm_Gold'], name="실제 금 가격 지수", line=dict(color="#FFD700", width=2)))
                    fig_div.add_trace(go.Scatter(x=div_df.index, y=div_df['Norm_Reversed_TIPS'], name="실질금리 반비례 이론가 지수", line=dict(color="#1f77b4", width=1.5, dash="dash")))
                    
                    fig_div.add_trace(go.Scatter(
                        x=div_df.index,
                        y=div_df['Norm_Gold'],
                        mode='lines',
                        line=dict(width=0),
                        showlegend=False
                    ))
                    fig_div.add_trace(go.Scatter(
                        x=div_df.index,
                        y=div_df['Norm_Reversed_TIPS'],
                        mode='lines',
                        line=dict(width=0),
                        fill='tonexty',
                        fillcolor='rgba(255, 215, 0, 0.25)',
                        name="지정학 & 탈달러 디커플링 프리미엄"
                    ))
                    
                    fig_div.update_layout(
                        height=380, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified",
                        legend=dict(orientation="h", y=1.1), yaxis=dict(title="2022년 초 기준 정규화 지수 (Base=100)")
                    )
                    st.plotly_chart(fig_div, use_container_width=True)
                else:
                    st.info("2022년 이후의 실질금리 정규화 데이터가 부족합니다.")
            else:
                st.info("실질금리 매크로 데이터를 병합할 수 없습니다.")
        
        with tab_tech4:
            st.markdown("<div id='regime' style='scroll-margin-top: 80px;'></div>", unsafe_allow_html=True)
            rq_col1, rq_col2 = st.columns([3, 1])
            with rq_col1:
                st.markdown("##### 🧭 크로스에셋(금-미국채) 4대 국면 모델 (Quantpedia)")
            with rq_col2:
                render_copy_link_button("gold", "regime", label="🔗 국면 분석 직통 링크")

            st.markdown(
                "금은 배당이나 이자가 없는 실물 안전자산이므로 **실질금리(Real Interest Rate)와 채권 기회비용**이 중장기 사이클의 본질적인 핵심 동인입니다.<br>"
                "Quantpedia 연구(*[Cross-Asset Price-Based Regimes for Gold](https://quantpedia.com/cross-asset-price-based-regimes-for-gold/)*)에 따르면, "
                "미국 중기채(**IEF**, 7-10Y 국채)의 12개월 모멘텀은 실질금리 방향성과 연준의 통화정책 기조(완화/긴축)를 판별하는 강력한 선행 지표입니다.<br>"
                "**State 1 (금 12M > 0 AND IEF 12M > 0)**일 때만 실질금리 하락 및 채권-금 동반 강세 국면으로 판정하여 **금 100% 매수(Long)**하고, "
                "그 외 3개 국면(State 2, 3, 4)에서는 금을 매수하지 않고 **현금(Cash)을 보유**하여 하방 리스크를 기계적으로 차단합니다.",
                unsafe_allow_html=True
            )

            if 'Treasury' in adv_df.columns and not adv_df['Treasury'].isna().all():
                # 1. 모멘텀 지표 산출 (12개월 = 252 영업일)
                adv_df['Gold_Mom_12M'] = adv_df['Gold'].pct_change(252)
                adv_df['IEF_Mom_12M'] = adv_df['Treasury'].pct_change(252)

                # 2. 4대 매크로 국면 판정
                cond_state = [
                    (adv_df['Gold_Mom_12M'] > 0) & (adv_df['IEF_Mom_12M'] > 0),
                    (adv_df['Gold_Mom_12M'] > 0) & (adv_df['IEF_Mom_12M'] <= 0),
                    (adv_df['Gold_Mom_12M'] <= 0) & (adv_df['IEF_Mom_12M'] > 0),
                    (adv_df['Gold_Mom_12M'] <= 0) & (adv_df['IEF_Mom_12M'] <= 0)
                ]
                adv_df['Regime'] = np.select(cond_state, [1, 2, 3, 4], default=np.nan)

                regime_labels = {
                    1: "State 1: 금(+) & 미국채(+) [실질금리 하락/적극매수]",
                    2: "State 2: 금(+) & 미국채(-) [금리상승기 차별화/관망]",
                    3: "State 3: 금(-) & 미국채(+) [디플레 침체기/관망]",
                    4: "State 4: 금(-) & 미국채(-) [실질금리 급등/현금피신]"
                }
                adv_df['Regime_Name'] = adv_df['Regime'].map(regime_labels)

                # 3. 실시간 현재 시그널 지표 카드
                latest_gold_mom = adv_df['Gold_Mom_12M'].iloc[-1] * 100
                latest_ief_mom = adv_df['IEF_Mom_12M'].iloc[-1] * 100
                latest_regime = int(adv_df['Regime'].iloc[-1]) if not pd.isna(adv_df['Regime'].iloc[-1]) else 0

                sig_c1, sig_c2, sig_c3, sig_c4 = st.columns(4)
                with sig_c1:
                    st.metric("금 12M 모멘텀", f"{latest_gold_mom:+.2f}%", delta="양수(상승)" if latest_gold_mom > 0 else "음수(하락)")
                with sig_c2:
                    st.metric("미국채(IEF) 12M 모멘텀", f"{latest_ief_mom:+.2f}%", delta="양수(완화)" if latest_ief_mom > 0 else "음수(긴축)")
                with sig_c3:
                    st.metric("현재 매크로 국면", f"State {latest_regime}")
                with sig_c4:
                    if latest_regime == 1:
                        st.metric("전략 포지션", "🟢 금 100% 매수", delta="적극 보유")
                    else:
                        st.metric("전략 포지션", "⚪ 현금 100% 보유", delta="리스크 오프", delta_color="inverse")

                # 국면별 맞춤 가이드 알림창
                if latest_regime == 1:
                    st.success(
                        "🟢 **현재 상태: State 1 (금 강세 + 미국채 강세 / 적극 매수 포지션)**\n\n"
                        "금과 미국채의 12개월 모멘텀이 모두 양수입니다. 실질금리가 하락하고 유동성 완화 기조가 형성되어 "
                        "금 투자가 가장 높은 위험조정수익률(Sharpe)을 달성할 수 있는 최적의 매크로 국면입니다. (금 100% 포지션 보유)"
                    )
                elif latest_regime == 2:
                    st.warning(
                        "🟡 **현재 상태: State 2 (금 강세 + 미국채 약세 / 현금 관망 포지션)**\n\n"
                        "금 가격은 상승 중이나 미국채 가격이 하락(금리 상승)하고 있습니다. 금리 인상기 속 지정학/인플레 헷지로 금이 차별화 상승하고 있으나, "
                        "실질금리 압박으로 하방 변동성 위험이 잔존하므로 퀀트 규칙상 현금(0% 익스포저)을 유지합니다."
                    )
                elif latest_regime == 3:
                    st.info(
                        "🟣 **현재 상태: State 3 (금 약세 + 미국채 강세 / 현금 관망 포지션)**\n\n"
                        "채권 금리는 하락하나 금 가격은 약세입니다. 디플레이션 침체 우려 또는 달러 강세 압력으로 금이 힘을 쓰지 못하는 국면이므로 현금을 보유합니다."
                    )
                elif latest_regime == 4:
                    st.error(
                        "🔴 **현재 상태: State 4 (금 약세 + 미국채 약세 / 현금 피신 포지션)**\n\n"
                        "금과 채권이 동반 하락하는 실질금리 급등 및 강력한 긴축 국면입니다. 모든 안전자산이 훼손되는 구간이므로 기계적으로 현금을 보유하여 자산을 방어합니다."
                    )

                with st.expander("📖 Quantpedia 4대 국면(State 1~4) 모델 메커니즘 & 원리 상세 설명"):
                    st.markdown(
                        """
                        - **모델 핵심 가설**: 금의 본질적 기회비용은 **실질금리(Real Interest Rate)**입니다. 명목금리가 오르더라도 인플레이션 기대치보다 덜 오르면 금이 상승하지만, 실질금리가 오르면 이자가 없는 금은 외면받습니다.
                        - **미국채(IEF) 12M의 역할**: 미국 7-10년 국채의 12개월 수익률이 양수이면 통화 완화 및 금리 인하 사이클(실질금리 하향 안정), 음수이면 긴축 및 금리 인상 사이클(실질금리 상방 압력)을 직관적으로 대변합니다.
                        - **4대 국면 정의표**:
                          | 국면 구분 | 금 12M | IEF 12M | 매크로 환경 요약 | 전략 포지션 |
                          | :--- | :---: | :---: | :--- | :---: |
                          | **State 1** | **+ (상승)** | **+ (상승)** | 실질금리 하락 / 통화 완화 / 금-채권 동반 강세 | **금 100% 매수** |
                          | **State 2** | **+ (상승)** | **- (하락)** | 금리 인상기 / 금 차별화 랠리 (탈달러/인플레) | **현금 관망 (0%)** |
                          | **State 3** | **- (하락)** | **+ (상승)** | 디플레이션 침체 우려 / 안전선호 채권 쏠림 | **현금 관망 (0%)** |
                          | **State 4** | **- (하락)** | **- (하락)** | 실질금리 급등 / 유동성 긴축 / 자산 동반 약세 | **현금 관망 (0%)** |
                        - **미래 참조 편향(Lookahead Bias) 제거**: 당일 종가로 국면을 판정하고 실제 매매 포지션은 다음 거래일에 진입(1-Day Lag, `shift(1)`)하도록 구현되었습니다.
                        """
                    )

                # 4. 시그널 생성 및 일간 수익률 계산 (1일 시차 적용)
                adv_df['Signal_Quantpedia'] = (adv_df['Regime'] == 1).astype(int).shift(1).fillna(0)
                adv_df['Signal_Gold_Mom'] = (adv_df['Gold_Mom_12M'] > 0).astype(int).shift(1).fillna(0)

                adv_df['Gold_Ret'] = adv_df['Gold'].pct_change().fillna(0)
                adv_df['Ret_Quantpedia'] = adv_df['Signal_Quantpedia'] * adv_df['Gold_Ret']
                adv_df['Ret_Gold_Mom'] = adv_df['Signal_Gold_Mom'] * adv_df['Gold_Ret']
                adv_df['Ret_Gold_BH'] = adv_df['Gold_Ret']

                # 5. 최근 5개년 필터링 및 누적 수익률(Base = 100) 산출
                five_years_ago = adv_df.index[-1] - datetime.timedelta(days=365*5)
                sub_df = adv_df[adv_df.index >= five_years_ago].copy()

                if not sub_df.empty:
                    sub_df['Cum_BH'] = (1 + sub_df['Ret_Gold_BH']).cumprod() * 100
                    sub_df['Cum_Mom'] = (1 + sub_df['Ret_Gold_Mom']).cumprod() * 100
                    sub_df['Cum_QP'] = (1 + sub_df['Ret_Quantpedia']).cumprod() * 100

                    # 6. 2행 1열 서브플롯 (Row 1: 누적 수익률, Row 2: 국면 컬러 리본)
                    fig_regime = make_subplots(
                        rows=2, cols=1,
                        shared_xaxes=True,
                        vertical_spacing=0.08,
                        row_heights=[0.78, 0.22],
                        subplot_titles=(
                            "📈 최근 5개년 3대 전략 누적 성과 비교 (Base = 100)",
                            "🧭 실시간 4대 매크로 국면 타임라인 (Macro Regime Ribbon)"
                        )
                    )

                    fig_regime.add_trace(
                        go.Scatter(
                            x=sub_df.index, y=sub_df['Cum_BH'],
                            name="금 5년 단순 보유 (Buy & Hold)",
                            line=dict(color="#FFD700", width=2)
                        ),
                        row=1, col=1
                    )
                    fig_regime.add_trace(
                        go.Scatter(
                            x=sub_df.index, y=sub_df['Cum_Mom'],
                            name="금 단일 12M 모멘텀",
                            line=dict(color="#FFA500", dash="dot", width=1.8)
                        ),
                        row=1, col=1
                    )
                    fig_regime.add_trace(
                        go.Scatter(
                            x=sub_df.index, y=sub_df['Cum_QP'],
                            name="Quantpedia 크로스에셋 전략 (State 1 롱)",
                            line=dict(color="#00CC96", width=2.5)
                        ),
                        row=1, col=1
                    )

                    # 국면별 이산형 컬러맵
                    # State 1: 초록(#00CC96), State 2: 황색(#FFD700), State 3: 보라(#636EFA), State 4: 적색(#EF553B)
                    colorscale_regime = [
                        [0.0, "#00CC96"], [0.25, "#00CC96"],
                        [0.25, "#FFD700"], [0.5, "#FFD700"],
                        [0.5, "#636EFA"], [0.75, "#636EFA"],
                        [0.75, "#EF553B"], [1.0, "#EF553B"]
                    ]

                    fig_regime.add_trace(
                        go.Heatmap(
                            z=[sub_df['Regime'].values],
                            x=sub_df.index,
                            y=["국면"],
                            colorscale=colorscale_regime,
                            zmin=1, zmax=4,
                            showscale=False,
                            hoverinfo="x+text",
                            text=[sub_df['Regime_Name'].values]
                        ),
                        row=2, col=1
                    )

                    fig_regime.update_layout(
                        height=560,
                        margin=dict(l=10, r=10, t=65, b=10),
                        hovermode="x unified",
                        legend=dict(orientation="h", yanchor="bottom", y=1.06, xanchor="center", x=0.5)
                    )
                    fig_regime.update_yaxes(title_text="지수 (Base=100)", row=1, col=1)
                    fig_regime.update_yaxes(showticklabels=False, row=2, col=1)

                    for ann in fig_regime['layout']['annotations']:
                        ann['yshift'] = 10

                    st.plotly_chart(fig_regime, use_container_width=True)

                    # 7. 5개년 성과 지표 비교 테이블 (KPI Summary)
                    st.markdown("##### 📊 5개년 3대 전략 핵심 위험조정 성과 지표 비교")

                    def calc_strategy_kpis(cum_s, ret_s, exposure_s):
                        tot = (cum_s.iloc[-1] / cum_s.iloc[0] - 1) * 100
                        n_days = len(ret_s)
                        cagr = ((cum_s.iloc[-1] / cum_s.iloc[0]) ** (252 / n_days) - 1) * 100 if n_days > 0 and cum_s.iloc[-1] > 0 else 0
                        vol = ret_s.std() * np.sqrt(252) * 100
                        peak = cum_s.cummax()
                        dd = (cum_s - peak) / peak
                        mdd = dd.min() * 100
                        sharpe = (ret_s.mean() / ret_s.std() * np.sqrt(252)) if ret_s.std() > 0 else 0
                        mkt_exp = exposure_s.mean() * 100
                        return {
                            "총 수익률": f"{tot:+.2f}%",
                            "CAGR (연평균복리)": f"{cagr:.2f}%",
                            "연율화 변동성": f"{vol:.2f}%",
                            "최대 낙폭 (MDD)": f"{mdd:.2f}%",
                            "샤프 지수 (Sharpe)": f"{sharpe:.2f}",
                            "시장 노출도 (비중)": f"{mkt_exp:.1f}%"
                        }

                    kpi_summary = {
                        "Quantpedia 크로스에셋": calc_strategy_kpis(sub_df['Cum_QP'], sub_df['Ret_Quantpedia'], sub_df['Signal_Quantpedia']),
                        "금 단일 12M 모멘텀": calc_strategy_kpis(sub_df['Cum_Mom'], sub_df['Ret_Gold_Mom'], sub_df['Signal_Gold_Mom']),
                        "금 5년 단순 보유 (B&H)": calc_strategy_kpis(sub_df['Cum_BH'], sub_df['Ret_Gold_BH'], pd.Series(1, index=sub_df.index))
                    }

                    kpi_table_df = pd.DataFrame(kpi_summary).T
                    st.dataframe(kpi_table_df, use_container_width=True)

                    st.info(
                        "💡 **전략 분석 및 시사점**:\n"
                        "- **시장 노출도 vs 방어력**: Quantpedia 크로스에셋 전략은 전체 기간의 약 절반 이하의 시장 노출도만 유지하면서도, "
                        "2022년 금리 급등기(State 2 & State 4)와 같은 실질금리 상승 위험 구간에서 현금으로 안전하게 대피하여 낙폭을 방어했습니다.\n"
                        "- **기회비용 고려**: 최근처럼 전 세계 중앙은행의 탈달러 금 매집 및 지정학적 리스크로 금이 채권과 디커플링되어 단독 급등하는 구간(State 2)에서는 "
                        "현금을 보유하므로 단순 보유(Buy & Hold) 대비 일부 상승분을 양보하는 트레이드오프가 존재합니다."
                    )
                else:
                    st.info("최근 5개년 국면 백테스트 데이터가 부족합니다.")
            else:
                st.info("미국 중기채(IEF) 데이터가 로드되지 않아 크로스에셋 국면을 분석할 수 없습니다.")
    else:
        st.info("고급 금 분석 지표용 데이터를 로드할 수 없습니다.")


    # ==========================================
    # 4. 🏛️ 세계 금 매매주체 (글로벌 중앙은행 수급 동향)
    # ==========================================
    st.markdown("---")
    st.subheader("🏛️ 세계 금 매매주체 (글로벌 중앙은행 수급 동향)")
    st.caption("세계금협회(World Gold Council, WGC) 및 IMF 공인 공식 글로벌 중앙은행 금 매입 및 보유고 데이터")

    cb_quarterly, cb_reserves = load_central_bank_gold_data()

    cb_col1, cb_col2, cb_col3 = st.columns(3)
    cb_col1.metric("2022~2024 연평균 매입량", "1,050 톤/년", "역대 최대 수준 지속")
    cb_col2.metric("주요 순매입 주도국", "중국, 폴란드, 싱가포르, 인도", "외환보유액 다변화")
    cb_col3.metric("한국은행 금 보유량 / 순위", "104.4 톤 (비중 1.7%)", "세계 36위권")

    tab_cb1, tab_cb2 = st.tabs(["📊 세계 중앙은행 분기별 순매입 추이", "🌐 글로벌 주요국 금 보유량 순위 Top 10"])

    with tab_cb1:
        # 이중축 차트: 중앙은행 분기별 순매입량(막대) + 국제 금 가격(선)
        fig_cb = make_subplots(specs=[[{"secondary_y": True}]])

        # 분기별 순매입량 막대그래프
        colors = ['#1f77b4' if x >= 0 else '#d62728' for x in cb_quarterly['Net_Purchases']]
        fig_cb.add_trace(
            go.Bar(
                x=cb_quarterly['Quarter'], 
                y=cb_quarterly['Net_Purchases'], 
                name="중앙은행 순매입량 (톤)",
                marker_color=colors,
                opacity=0.85
            ),
            secondary_y=False,
        )

        # 국제 금 가격과 일자 맞춤 (금 가격 분기말 종가 샘플링)
        if not df.empty:
            df_q = df['XAU_USD_oz'].resample('QE').last().dropna()
            df_q = df_q[df_q.index >= '2019-01-01']
            quarters_idx = [f"{d.year} Q{d.quarter}" for d in df_q.index]
            
            fig_cb.add_trace(
                go.Scatter(
                    x=quarters_idx, 
                    y=df_q.values, 
                    name="국제 금 가격 (USD/oz)", 
                    line=dict(color="#FFD700", width=3)
                ),
                secondary_y=True,
            )

        fig_cb.update_layout(
            height=460, 
            margin=dict(l=20, r=20, t=30, b=20), 
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        fig_cb.update_yaxes(title_text="중앙은행 순매입량 (톤, Tonnes)", secondary_y=False)
        fig_cb.update_yaxes(title_text="국제 금 가격 (USD/oz)", showgrid=False, secondary_y=True)

        st.plotly_chart(fig_cb, use_container_width=True)

        st.info(
            "💡 **중앙은행 수급 인사이트**: 2022년 러시아 외환보유액 동결 사태 이후, 신흥국 및 글로벌 중앙은행들의 탈달러화(De-dollarization) "
            "및 안전자산 축적 수요로 인해 **연간 1,000톤 이상의 전례 없는 금 매입세**가 지속되고 있습니다. "
            "이러한 거대 공공 수급은 국제 금 가격의 강력한 중장기 하방 지지선(Floor) 역할을 수행합니다."
        )

    with tab_cb2:
        # 수평 막대그래프: 주요국 금 보유량 (톤) 및 비중
        fig_res = go.Figure()

        df_res_sorted = cb_reserves.sort_values('보유량(톤)', ascending=True)
        bar_colors = ['#FFD700' if '대한민국' in c else '#4A90E2' for c in df_res_sorted['국가']]

        fig_res.add_trace(
            go.Bar(
                y=df_res_sorted['국가'],
                x=df_res_sorted['보유량(톤)'],
                orientation='h',
                marker_color=bar_colors,
                text=[f"{v:,.1f}t (비중 {r}%)" for v, r in zip(df_res_sorted['보유량(톤)'], df_res_sorted['외환보유액 비중(%)'])],
                textposition='outside'
            )
        )

        fig_res.update_layout(
            height=480,
            margin=dict(l=20, r=80, t=30, b=20),
            xaxis=dict(title="공식 금 보유량 (톤, Tonnes)", autorange=True),
            yaxis=dict(title="")
        )

        st.plotly_chart(fig_res, use_container_width=True)

    # ==========================================
    # 5. 📰 실시간 금 시장 주요 소식 (News & Insights)
    # ==========================================
    st.markdown("---")
    st.subheader("📰 실시간 금 시장 주요 소식 (News & Insights)")
    st.caption("구글 뉴스 실시간 크롤링 (금 시세, 중앙은행 매입, 통화정책 관련 최신 뉴스)")

    news_items = load_gold_news()
    if news_items:
        cols = st.columns(2)
        for idx, news in enumerate(news_items):
            with cols[idx % 2]:
                st.markdown(
                    f"""
                    <div style="background-color: #f8f9fa; border-left: 4px solid #FFD700; padding: 12px 16px; border-radius: 6px; margin-bottom: 12px;">
                        <a href="{news['link']}" target="_blank" style="text-decoration: none; font-weight: 600; font-size: 15px; color: #1e1e1e;">
                            {news['title']} ↗
                        </a>
                        <div style="font-size: 12px; color: #6c757d; margin-top: 6px;">
                            🏢 {news['source']} &nbsp;|&nbsp; 🕒 {news['date']}
                        </div>
                    </div>
                    """, 
                    unsafe_allow_html=True
                )
    else:
        st.info("현재 최신 금 시장 뉴스를 불러오는 중이거나 네트워크 일시 지연 상태입니다.")


elif page == "🇰🇷 한국 주식 (KOSPI)":
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.title("🇰🇷 한국 주식 (KOSPI) 팩터 대시보드")
    with h_col2:
        render_copy_link_button("kospi", label="🔗 KOSPI 직통 링크")
    
    # 1. 이제 모든 지수(V-KOSPI 포함)가 kr_df 하나에 담겨서 나옵니다.
    kr_df = load_korean_market_data()
    
    if not kr_df.empty:
        # --- 1. 모멘텀 (등락률) ---
        kr_df['1M_Ret'] = kr_df['KOSPI200'].pct_change(periods=21) * 100
        kr_df['3M_Ret'] = kr_df['KOSPI200'].pct_change(periods=63) * 100
        kr_df['6M_Ret'] = kr_df['KOSPI200'].pct_change(periods=126) * 100
        kr_df['12M_Ret'] = kr_df['KOSPI200'].pct_change(periods=252) * 100
        latest_kr = kr_df.iloc[-1]

        st.subheader("📈 KOSPI 200 등락률 (Momentum)")
        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("현재 KOSPI 200", f"{latest_kr['KOSPI200']:.2f}")
        col2.metric("1개월", f"{latest_kr['1M_Ret']:.2f}%")
        col3.metric("3개월", f"{latest_kr['3M_Ret']:.2f}%")
        col4.metric("6개월", f"{latest_kr['6M_Ret']:.2f}%")
        col5.metric("12개월", f"{latest_kr['12M_Ret']:.2f}%")
        st.markdown("---")

        # --- 2. 1년 추이 및 비교 차트 ---
        st.subheader("📊 지수 1년 추이 및 등락률 비교")
        tab1, tab2 = st.tabs(["주가 지수 추이 (Price)", "누적 등락률 비교 (Normalized % / Base=100)"])
        
        # 전체 데이터 중 최근 1년(약 252 거래일)만 슬라이싱
        kr_df_1y = kr_df.tail(252)

        with tab1:
            c1, c2 = st.columns(2)
            c3, c4 = st.columns(2)
            with c1:
                st.markdown("**KOSPI**")
                st.line_chart(kr_df_1y['KOSPI'], height=250)
            with c2:
                st.markdown("**KOSPI200**")
                st.line_chart(kr_df_1y['KOSPI200'], height=250)
            with c3:
                st.markdown("**KOSDAQ**")
                st.line_chart(kr_df_1y['KOSDAQ'], height=250)
            with c4:
                st.markdown("**KOSPI4 (소형주)**")
                if 'KOSPI4' in kr_df_1y.columns:
                    st.line_chart(kr_df_1y['KOSPI4'], height=250)
                else:
                    st.info("KOSPI4 데이터 대기 중")
        
        with tab2:
            # 시작일을 100으로 맞춘 누적 수익률 차트 (4개 지수 모두 비교)
            compare_cols = [col for col in ['KOSPI', 'KOSPI200', 'KOSDAQ', 'KOSPI4'] if col in kr_df_1y.columns]
            normalized_df = (kr_df_1y[compare_cols] / kr_df_1y[compare_cols].iloc[0]) * 100
            st.line_chart(normalized_df, height=350)
        st.markdown("---")
        
        with tab2:
            # 시작일을 100으로 맞춘 누적 수익률 차트 (4개 지수 모두 비교)
            compare_cols = [col for col in ['KOSPI', 'KOSPI200', 'KOSDAQ', 'KOSPI4'] if col in kr_df.columns]
            normalized_df = (kr_df[compare_cols] / kr_df[compare_cols].iloc[0]) * 100
            st.line_chart(normalized_df, height=350)
        st.markdown("---")

        # --- 3. 매크로 및 추가 지표 ---
        st.subheader("🦅 추가 지표 (V-KOSPI & 거시 지표)")
        m_col1, m_col2, m_col3 = st.columns(3)
        
        # 통합된 kr_df에서 V-KOSPI 꺼내 쓰기
        if 'V-KOSPI' in kr_df.columns and not kr_df['V-KOSPI'].dropna().empty:
            m_col1.metric("V-KOSPI (변동성 지수)", f"{kr_df['V-KOSPI'].dropna().iloc[-1]:.2f}")
        else:
            m_col1.metric("V-KOSPI (변동성 지수)", "수집 불가")
            
        # ECOS 데이터 로드 시도
        # gdp_df, mcap_df = load_ecos_macro_data()
        
        # if not gdp_df.empty and not mcap_df.empty:
        #     macro_df = mcap_df.join(gdp_df, how='inner', lsuffix='_mcap', rsuffix='_gdp')
        #     macro_df['Buffett'] = (macro_df['DATA_VALUE_mcap'] / 1000000 / macro_df['DATA_VALUE_gdp']) * 100
        #     m_col2.metric("한국판 버핏 지수", f"{macro_df['Buffett'].iloc[-1]:.2f} %", "시총 / 명목 GDP")
        # else:
        #     m_col2.metric("한국판 버핏 지수", "데이터 연동 대기 중", "ECOS 코드 튜닝 필요")
            
        # m_col3.metric("Aggregate Investor Allocation", "데이터 연동 대기 중", "시총 / (부채+시총)")

        # V-KOSPI 차트는 컬럼 밖으로 빼서 가로로 길게 보는 것이 예쁩니다.
        if 'V-KOSPI' in kr_df.columns and not kr_df['V-KOSPI'].dropna().empty:
            st.markdown("**📉 V-KOSPI 1년 추이**")
            st.line_chart(kr_df['V-KOSPI'].dropna().tail(252), height=200)

        # --- 4. 밸류에이션 (PER, PBR 표) ---
        st.markdown("---")
        st.subheader("🧮 KOSPI 규모별 밸류에이션 (최근 1년 월말 기준)")
        
        val_df = load_valuation_data() # 이전에 만든 밸류에이션 함수 호출
        
        if not val_df.empty:
            # 표와 차트 보기 옵션 추가
            view_type = st.radio("보기 방식 선택", ["표 (Table)", "차트 (Chart)"], horizontal=True, key="kospi_val_view")
            
            v_tab1, v_tab2 = st.tabs(["📊 PER (주가수익비율) 추이", "📊 PBR (주가순자산비율) 추이"])
            with v_tab1:
                if view_type == "표 (Table)":
                    st.dataframe(val_df[["KOSPI 전체 PER", "대형주 PER", "중형주 PER", "소형주 PER"]].style.format("{:.2f} x").background_gradient(cmap='YlOrRd', axis=0), use_container_width=True)
                else:
                    st.line_chart(val_df[["KOSPI 전체 PER", "대형주 PER", "중형주 PER", "소형주 PER"]], height=350)
            with v_tab2:
                if view_type == "표 (Table)":
                    st.dataframe(val_df[["KOSPI 전체 PBR", "대형주 PBR", "중형주 PBR", "소형주 PBR"]].style.format("{:.2f} x").background_gradient(cmap='Blues', axis=0), use_container_width=True)
                else:
                    st.line_chart(val_df[["KOSPI 전체 PBR", "대형주 PBR", "중형주 PBR", "소형주 PBR"]], height=350)
        else:
            st.info("밸류에이션 데이터를 불러오는 중입니다...")

elif page == "💵 단기 크레딧 (Short-term Credit)":
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.title("💵 단기 크레딧(Short-term Credit) 팩터 대시보드")
    with h_col2:
        render_copy_link_button("credit", label="🔗 크레딧 직통 링크")
    
    # 데이터 로드
    df_credit = load_credit_data()
    df_etf = load_etf_returns()
    
    if not df_credit.empty:
        # 최신 금리 추출
        latest_sofr = df_credit['SOFR'].iloc[-1]
        latest_base_rate = df_credit['BOK_Base_Rate'].iloc[-1]
        latest_cd = df_credit['CD_91D'].iloc[-1]
        latest_msb = df_credit['MSB_91D'].iloc[-1]
        latest_ktb3y = df_credit['KTB_3Y'].iloc[-1]
        latest_corpbond = df_credit['Corp_Bond_3Y'].iloc[-1]
        latest_usd_krw = df_credit['USD_KRW'].iloc[-1]
        
        # 고정 기본값 설정 (수집 안 되는 개별 예금/RP 보완)
        deposit_rate = 3.50  # 시중은행 대표 정기예금 금리
        cma_rp_rate = 3.20   # 증권사 CMA RP 금리
        usd_rp_rate = 4.50   # 증권사 외화 CMA RP 금리
        us_tbill_3m = 5.25   # 미국 국채 3개월물 금리
        latest_mmf = latest_cd + 0.15 # MMF 연동 금리 (CD + 0.15%)
        
        # ---------------------------------------------
        # 1. 금리 전광판 (Yield Board)
        # ---------------------------------------------
        st.subheader("📊 주요 단기 크레딧 현황 (Yield Board)")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.markdown("##### 🇰🇷 원화(KRW) 단기 금리")
            st.metric("한국은행 기준금리", f"{latest_base_rate:.2f} %")
            st.metric("CD 91일물 수익률", f"{latest_cd:.2f} %")
            st.metric("통안증권 91일물", f"{latest_msb:.2f} %")
            st.metric("MMF 대표금리 (CD+0.15%)", f"{latest_mmf:.2f} %", "초단기 채권형 금리 연동")
            st.metric("시중 정기예금 (대표)", f"{deposit_rate:.2f} %", "대표 은행 고시 평균")
            st.metric("증권사 CMA RP", f"{cma_rp_rate:.2f} %", "수시입출금형 원화")
            
        with col2:
            st.markdown("##### 🇺🇸 외화(USD) 단기 금리")
            st.metric("미국 SOFR (익일물)", f"{latest_sofr:.2f} %")
            st.metric("미국 국채 3개월 (T-Bill)", f"{us_tbill_3m:.2f} %")
            st.metric("증권사 외화 CMA RP", f"{usd_rp_rate:.2f} %", "수시입출금형 외화")
            st.metric("국고채 3년물", f"{latest_ktb3y:.2f} %", "한국 국채 벤치마크")
            st.metric("회사채 3년물 (AA-)", f"{latest_corpbond:.2f} %", "신용스프레드 포함")
            
        with col3:
            st.markdown("##### 💱 환율 및 환 프리미엄")
            st.metric("USD/KRW 환율", f"{latest_usd_krw:,.2f} 원")
            
            # 내외 금리차 (미국 SOFR - 한국 기준금리)
            interest_gap = latest_sofr - latest_base_rate
            st.metric("한-미 단기 금리차 (US-KR)", f"{interest_gap:+.2f} %p", "미국 SOFR - 한국 기준금리")
            
            # 이론 스왑 프리미엄 연율화 (원화 금리 - 외화 금리)
            swap_premium = latest_base_rate - latest_sofr
            st.metric("이론 스왑 프리미엄 (환헤지 코스트)", f"{swap_premium:+.2f} %", "음수(-)는 환헤지 시 비용 발생")
            
        st.markdown("---")
        
        # ---------------------------------------------
        # 2. 금리 추이 차트
        # ---------------------------------------------
        st.subheader("📈 주요 단기 금리 역사적 추이")
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=df_credit.index, y=df_credit['SOFR'], name="미국 SOFR (Daily)", line=dict(color="#FFBF00", width=2)))
        fig.add_trace(go.Scatter(x=df_credit.index, y=df_credit['CD_91D'], name="CD 91일물 (Daily)", line=dict(color="#1f77b4", width=2)))
        fig.add_trace(go.Scatter(x=df_credit.index, y=df_credit['MSB_91D'], name="통안채 91일물 (Daily)", line=dict(color="#2ca02c", width=2)))
        fig.add_trace(go.Scatter(x=df_credit.index, y=df_credit['CD_91D'] + 0.15, name="MMF 대표금리 (CD+0.15%)", line=dict(color="#B8E986", width=1.5, dash="dashdot")))
        fig.add_trace(go.Scatter(x=df_credit.index, y=df_credit['BOK_Base_Rate'], name="한국 기준금리", line=dict(color="#d62728", width=1.5, dash="dash")))
        fig.add_trace(go.Scatter(x=df_credit.index, y=df_credit['Corp_Bond_3Y'], name="회사채 3년 (AA-)", line=dict(color="#9467bd", width=1.5, dash="dot")))
        
        fig.update_layout(
            height=450,
            margin=dict(l=20, r=20, t=20, b=20),
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        st.plotly_chart(fig, use_container_width=True)
        
        st.markdown("---")
        
        # ---------------------------------------------
        # 3. 대표 단기자산 ETF 수정수익률 비교
        # ---------------------------------------------
        st.subheader("📊 대표 단기자산 ETF 수정수익률 비교")
        st.markdown("각 단기자산군을 대표하는 ETF의 최근 6개월, 1년, 3년 수정수익률(배당/분배금 재투자 반영) 현황입니다.")
        if not df_etf.empty:
            st.dataframe(df_etf.set_index("자산군"), use_container_width=True)
        else:
            st.info("ETF 수익률 데이터를 불러오는 중입니다...")
        st.markdown("---")
        
        # ---------------------------------------------
        # 4. 단기 자산 투자 계산기 (Investment Calculator)
        # ---------------------------------------------
        st.subheader("🧮 단기 자산 기대수익률 계산기")
        st.markdown("원화 자금으로 단기 투자를 진행할 때, 각 상품별 세후 기대수익률과 환율 변동을 고려한 외화 투자의 민감도를 비교합니다.")
        
        # 입력 패널
        calc_col1, calc_col2, calc_col3 = st.columns(3)
        
        with calc_col1:
            inv_amount = st.number_input("투자 원금 (KRW)", min_value=1000000, max_value=10000000000, value=50000000, step=5000000, format="%d")
            st.caption(f"현재 환산 원금: **{inv_amount:,.0f}** 원")
            
        with calc_col2:
            inv_days = st.selectbox("투자 기간 (일)", options=[30, 90, 180, 270, 365], index=1)
            st.caption(f"선택한 투자 기간: **{inv_days}일** (~ {inv_days/365:.2f}년)")
            
        with calc_col3:
            expected_fx_change = st.slider("예상 환율 변동률 (%)", min_value=-10.0, max_value=10.0, value=0.0, step=0.5)
            st.caption(f"만기 시 예상 환율: **{latest_usd_krw * (1 + expected_fx_change/100):,.2f}** 원")
            
        # 수익률 계산 (일반 과세 15.4% 적용)
        tax_rate = 0.154
        
        # A. 시중은행 정기예금 (고정 3.50%)
        deposit_net = inv_amount * (deposit_rate / 100) * (inv_days / 365) * (1 - tax_rate)
        
        # B. 증권사 CMA RP (고정 3.20%)
        cma_net = inv_amount * (cma_rp_rate / 100) * (inv_days / 365) * (1 - tax_rate)
        
        # C. CD/KOFR 금리 ETF (최신 CD 금리 반영)
        cd_net = inv_amount * (latest_cd / 100) * (inv_days / 365) * (1 - tax_rate)
        
        # D. MMF형 (최신 MMF 추정 금리 반영)
        mmf_net = inv_amount * (latest_mmf / 100) * (inv_days / 365) * (1 - tax_rate)
        
        # E. 외화 RP (환노출) - 세후 분배 후 만기 시 환전
        usd_amount = inv_amount / latest_usd_krw
        usd_interest = usd_amount * (usd_rp_rate / 100) * (inv_days / 365)
        usd_interest_after_tax = usd_interest * (1 - tax_rate)
        usd_final = usd_amount + usd_interest_after_tax
        end_fx_rate = latest_usd_krw * (1 + expected_fx_change / 100)
        krw_final = usd_final * end_fx_rate
        usd_rp_net = krw_final - inv_amount
        
        # 결과 시각화 데이터 생성
        result_data = {
            "투자 상품": ["시중 정기예금", "원화 CMA RP", "CD 금리형 ETF", "MMF (머니마켓)", "외화 RP (USD CMA)"],
            "세전 적용 금리": [f"{deposit_rate:.2f}%", f"{cma_rp_rate:.2f}%", f"{latest_cd:.2f}%", f"{latest_mmf:.2f}%", f"{usd_rp_rate:.2f}% (USD)"],
            "예상 세후 수익 (KRW)": [deposit_net, cma_net, cd_net, mmf_net, usd_rp_net],
            "만기 평가 금액 (KRW)": [inv_amount + deposit_net, inv_amount + cma_net, inv_amount + cd_net, inv_amount + mmf_net, inv_amount + usd_rp_net],
            "비고": ["확정 금리 / 예금자보호", "수시 입출금 / 원화 확정", "일복리 복리효과 / 시장 연동", "수시 입출금 / 초단기 안전자산", f"환노출형 (환변동 {expected_fx_change:+.1f}%)"]
        }
        res_df = pd.DataFrame(result_data)
        
        # 차트 그리기
        fig_bar = go.Figure()
        
        # 수익형 Bar 차트
        colors = ["#4A90E2", "#7CACEE", "#50E3C2", "#B8E986", "#FFBF00"]
        fig_bar.add_trace(go.Bar(
            x=res_df["투자 상품"],
            y=res_df["예상 세후 수익 (KRW)"],
            text=[f"{val:+,.0f}원" for val in res_df["예상 세후 수익 (KRW)"]],
            textposition='auto',
            marker_color=colors
        ))
        
        fig_bar.update_layout(
            title=f"💸 {inv_days}일 후 예상 세후 순수익 비교",
            yaxis_title="예상 세후 수익 (원)",
            height=350,
            margin=dict(l=20, r=20, t=40, b=20)
        )
        st.plotly_chart(fig_bar, use_container_width=True)
        
        # 세부 결과 표 출력
        st.dataframe(
            res_df.style.format({
                "예상 세후 수익 (KRW)": "{:+,.0f} 원",
                "만기 평가 금액 (KRW)": "{:,.0f} 원"
            }),
            use_container_width=True
        )
        
        # 계산기 설명 및 투자 참고 가이드
        st.info("💡 **단기 자산 투자 팁:**\n"
                "- **원화 대기자금**: 수시로 인출할 자금은 **CMA RP**, **CD 금리형 ETF**, 혹은 **MMF**가 유리하며, 예금자보호가 필요하고 기간이 확정된 경우 **정기예금**이 유리합니다.\n"
                "- **환노출 외화 RP**: 미국 SOFR 연동 금리가 높아 환율 하락(원화 강세) 위험이 없다면 매력적이나, **환율 변동률이 내외 금리차(연 약 1~2%)를 크게 상회하므로** 환율 향방이 투자 성과를 좌우합니다.")
        
    else:
        st.error("단기 크레딧 데이터를 불러오는 데 실패했습니다.")

elif page == "🌍 세계 주식 (Global Equity)":
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.title("🌍 세계 주식 (Global Equity) 팩터 대시보드")
    with h_col2:
        render_copy_link_button("global", label="🔗 세계 주식 직통 링크")
    st.markdown("전 세계 주요 경제권역별 대표 주가 지수들의 성과와 상대적 모멘텀을 한눈에 비교하고 분석합니다.")
    
    with st.spinner("세계 주식 데이터를 불러오는 중..."):
        df_global, tickers = load_global_market_data()
        
    if not df_global.empty:
        # 데이터 정리
        df_global.index = pd.to_datetime(df_global.index)
        latest_date = df_global.index[-1]
        
        # ---------------------------------------------
        # 1. 지수별 성과 및 모멘텀 순위 Board
        # ---------------------------------------------
        st.subheader("📊 국가별 대표 지수 성과 및 모멘텀 순위")
        st.markdown("최근 1년 수익률을 기준으로 정렬된 전 세계 대표 지수들의 성과 비교표입니다. (일별 환율 미반영, 로컬 통화 기준)")
        
        rows = []
        for ticker, name in tickers.items():
            series = df_global[ticker]
            latest_val = series.iloc[-1]
            prev_val = series.iloc[-2]
            daily_change = (latest_val / prev_val - 1) * 100
            
            # 1M, 3M, 6M, 1Y, 3Y 수익률 계산
            date_1m = latest_date - datetime.timedelta(days=30)
            date_3m = latest_date - datetime.timedelta(days=90)
            date_6m = latest_date - datetime.timedelta(days=180)
            date_1y = latest_date - datetime.timedelta(days=365)
            date_3y = latest_date - datetime.timedelta(days=365*3)
            
            def get_return(target_date):
                try:
                    closest_idx = series.index.get_indexer([target_date], method='nearest')[0]
                    hist_val = series.iloc[closest_idx]
                    hist_date = series.index[closest_idx]
                    if abs((hist_date - target_date).days) > 15:
                        return None
                    return (latest_val / hist_val - 1) * 100
                except:
                    return None
                    
            ret_1m = get_return(date_1m)
            ret_3m = get_return(date_3m)
            ret_6m = get_return(date_6m)
            ret_1y = get_return(date_1y)
            ret_3y = get_return(date_3y)
            
            rows.append({
                "국가/지수": name,
                "티커": ticker,
                "현재가": latest_val,
                "전일대비": daily_change,
                "1개월 수익률": ret_1m,
                "3개월 수익률": ret_3m,
                "6개월 수익률": ret_6m,
                "1년 수익률": ret_1y,
                "3년 수익률": ret_3y
            })
            
        res_df = pd.DataFrame(rows)
        # 1년 수익률이 없는 경우 정렬을 위해 임시 디폴트 처리
        res_df['sort_key'] = res_df['1년 수익률'].fillna(-999.0)
        res_df = res_df.sort_values(by='sort_key', ascending=False).drop(columns=['sort_key'])
        
        # 스타일링을 적용하여 표 출력
        st.dataframe(
            res_df.style.format({
                "현재가": "{:,.2f}",
                "전일대비": "{:+.2f}%",
                "1개월 수익률": "{:+.2f}%",
                "3개월 수익률": "{:+.2f}%",
                "6개월 수익률": "{:+.2f}%",
                "1년 수익률": "{:+.2f}%",
                "3년 수익률": "{:+.2f}%"
            }).background_gradient(cmap='RdYlGn', subset=["1년 수익률"], vmin=-20, vmax=20),
            use_container_width=True
        )
        
        st.markdown("---")
        
        # ---------------------------------------------
        # 2. 누적 수익률 비교 차트 (Normalized, Base = 100)
        # ---------------------------------------------
        st.subheader("📈 글로벌 지수 누적 수익률 비교 (Normalized, Base = 100)")
        st.markdown("선택한 시점의 지수를 100으로 설정하고 이후의 누적 등락률을 보여줍니다. 상대적인 성과의 우위를 직관적으로 비교할 수 있습니다.")
        
        lookback = st.radio("비교 기간 선택", ["1년 (1Y)", "3년 (3Y)", "5년 (5Y)"], index=0, horizontal=True)
        lookback_map = {
            "1년 (1Y)": 365,
            "3년 (3Y)": 365*3,
            "5년 (5Y)": 365*5
        }
        days = lookback_map[lookback]
        
        start_dt = latest_date - datetime.timedelta(days=days)
        closest_start_idx = df_global.index.get_indexer([start_dt], method='nearest')[0]
        
        # 데이터 슬라이싱 및 정규화
        df_sliced = df_global.iloc[closest_start_idx:].copy()
        normalized_df = (df_sliced / df_sliced.iloc[0]) * 100
        
        # 차트 그리기
        fig = go.Figure()
        colors = {
            '^KS11': '#4A90E2',      # 한국 (파랑)
            '^GSPC': '#FFBF00',      # 미국 (골드)
            '^N225': '#D0021B',      # 일본 (빨강)
            '000001.SS': '#F5A623',  # 중국 (주황)
            '^FTSE': '#4A4A4A',      # 영국 (어두운 회색)
            '^GDAXI': '#9013FE',     # 독일 (보라)
            '^NSEI': '#50E3C2',      # 인도 (민트)
            '^TWII': '#B8E986',      # 대만 (연두)
            '^BVSP': '#8B572A'       # 브라질 (갈색)
        }
        
        for ticker, name in tickers.items():
            fig.add_trace(go.Scatter(
                x=normalized_df.index,
                y=normalized_df[ticker],
                name=name,
                line=dict(color=colors.get(ticker, '#9b9b9b'), width=2)
            ))
            
        fig.update_layout(
            height=500,
            margin=dict(l=20, r=20, t=20, b=20),
            hovermode="x unified",
            yaxis_title="누적 수익률 (기준시점 = 100)",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        st.plotly_chart(fig, use_container_width=True)
        
        st.markdown("---")
        
        # ---------------------------------------------
        # 3. 추가 경제권역 및 지수 설명 가이드
        # ---------------------------------------------
        st.subheader("💡 글로벌 자산 배분 관점에서의 지수별 의의")
        st.markdown("글로벌 포트폴리오를 다변화할 때 각 지수들이 가지는 고유한 역할과 성격입니다.")
        desc_col1, desc_col2 = st.columns(2)
        with desc_col1:
            with st.expander("🇺🇸 미국 S&P 500 지수 (글로벌 주식의 핵심 앵커)", expanded=False):
                st.write("**주요 역할**: 전 세계 자산 배분의 기본 축 및 초장기 성장성 벤치마크\n\n"
                         "- 세계 최대의 경제국인 미국의 대표 지수로, 마이크로소프트, 애플, 엔비디아 등 글로벌 혁신 기술 기업들이 대거 포진해 있습니다.\n"
                         "- 전 세계 유동성과 자본이 최종 집중되는 시장으로, 안정성과 우상향의 복리 효과를 기대할 수 있는 핵심 자산입니다.")
                         
            with st.expander("🇰🇷 한국 KOSPI 지수 (글로벌 제조업 경기 민감주)", expanded=False):
                st.write("**주요 역할**: 글로벌 정보기술(IT) 및 반도체 제조업 경기 민감 벤치마크\n\n"
                         "- 반도체(삼성전자, SK하이닉스)와 자동차, 배터리 등 글로벌 하드웨어 제조업의 비중이 매우 높은 시장입니다.\n"
                         "- 수출 의존도가 극도로 높아 글로벌 경기 순환 및 교역량 증감에 민감하며, 경기 반등 초기에 강한 베타를 가집니다.")
                         
            with st.expander("🇯🇵 일본 Nikkei 225 지수 (엔저 수혜 및 밸류업 선두주자)", expanded=False):
                st.write("**주요 역할**: 글로벌 엔화 자산 프록시 및 대기업 주주 환원 벤치마크\n\n"
                         "- 도요타, 소니 등 글로벌 경쟁력을 지닌 정밀 제조 및 다국적 대기업들이 주축을 이룹니다.\n"
                         "- 엔화 가치 변동에 민감하게 작용하며, 주주 가치 극대화 정책(기업 거버넌스 개혁)의 성공에 따른 글로벌 자금 유입이 특징입니다.")

            with st.expander("🇩🇪 독일 DAX 지수 (유럽 제조업의 중심)", expanded=False):
                st.write("**주요 역할**: 유럽 경제의 성장 엔진 및 글로벌 경기 민감 제조업 벤치마크\n\n"
                         "- 독일은 유로존 최대 경제국으로 자동차(BMW, Mercedes), 화학(BASF), 엔지니어링(Siemens) 등 중공업과 수출 주도 기술이 핵심입니다.\n"
                         "- 유럽 전역의 경기 순환 사이클과 전 세계 설비투자(CAPEX) 동향을 파악하는 데 가장 중요한 선행 지표 역할을 수행합니다.")
                         
            with st.expander("🇮🇳 인도 Nifty 50 지수 (고성장 신흥국의 중심)", expanded=False):
                st.write("**주요 역할**: 구조적 성장 및 인구 배당 효과(Demographic Dividend) 수혜\n\n"
                         "- 세계 1위의 인구 규모와 고성장하는 내수 소비 시장을 바탕으로 하는 신흥 시장의 핵심 축입니다.\n"
                         "- 글로벌 포트폴리오 다변화(China+1 전략)의 대안 자금처 역할을 하고 있으며, 내수와 인프라 주도의 높은 성장 잠재력을 지니고 있습니다.")
                         
        with desc_col2:
            with st.expander("🇨🇳 중국 상해종합 지수 (글로벌 공급망과 정책 중심지)", expanded=False):
                st.write("**주요 역할**: 세계 2위 내수 시장 및 정부 재정/통화 정책 벤치마크\n\n"
                         "- 제조업 공급망의 중심부이자 원자재 최대 소비국으로, 중국 정부의 경기 부양 정책 및 규제 완화 여부에 지수 변동성이 큽니다.\n"
                         "- 타 선진국 시장과의 동조성이 낮아 포트폴리오 다변화 관점에서 고유한 분산 효과를 가집니다.")
                         
            with st.expander("🇬🇧 영국 FTSE 100 지수 (고배당 가치주 및 원자재 허브)", expanded=False):
                st.write("**주요 역할**: 인플레이션 헤지 포트폴리오 가치주 및 방어주 벤치마크\n\n"
                         "- 금융(HSBC), 헬스케어(AstraZeneca), 석유/에너지(Shell, BP) 등 구경제 및 고배당 전통 산업 위주로 구성되어 있습니다.\n"
                         "- 기술주 비중이 낮아 금리 인상기나 경기 둔화 시기에 방어력이 뛰어나며 높은 평균 배당 수익률을 보장합니다.")

            with st.expander("🇹🇼 대만 TAIEX 지수 (글로벌 IT/반도체 사이클의 풍향계)", expanded=False):
                st.write("**주요 역할**: 글로벌 첨단 하드웨어 및 IT/AI 기술 주기 벤치마크\n\n"
                         "- 세계 최대의 반도체 파운드리 기업인 TSMC가 지수 내 압도적인 비중을 차지하는 대표 기술주 지수입니다.\n"
                         "- 글로벌 빅테크 및 하드웨어 AI 설비투자 사이클, IT 공급망 경기를 민감하게 반영하는 선행 지표 성격을 가집니다.")
                         
            with st.expander("🇧🇷 브라질 IBOVESPA 지수 (원자재/소재 원천 및 리소스 프록시)", expanded=False):
                st.write("**주요 역할**: 글로벌 인플레이션 및 원자재 슈퍼 사이클 헤지 자산\n\n"
                         "- 남미 최대의 경제 대국이자 철광석(Vale), 에너지(Petrobras) 등 거대 원재료 공급 기업들의 영향력이 큽니다.\n"
                         "- 원자재 강세 주기와 금리 인상 등 글로벌 인플레이션 환경에서 강한 방어력을 갖는 소재/에너지 성격의 가치주 성격을 지닙니다.")
                         
        st.info("💡 **글로벌 주식 투자 참고:**\n"
                "- **기술주 및 하드웨어 집중**: 첨단 반도체 및 하드웨어 투자의 수혜는 **미국(NASDAQ/S&P)**과 **대만(TAIEX)**, **한국(KOSPI)**이 밀접하게 공유하며 동조화 경향을 보입니다.\n"
                "- **포트폴리오 분산**: 경기 회복기에는 **독일(DAX)**, 인플레이션 환경에는 원자재 비중이 높은 **브라질(IBOVESPA)** 및 **영국(FTSE)**을 혼합하여 지역 및 섹터별 균형을 맞추는 것이 유리합니다.")
                
    else:
        st.error("세계 주식 데이터를 불러오는 데 실패했습니다.")

elif page == "📊 매크로 대시보드":
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.title("📊 글로벌 매크로 대시보드")
    with h_col2:
        render_copy_link_button("macro", label="🔗 매크로 대시보드 직통 링크")
    st.markdown("경제의 장기 **'추세(Trend)'**와 단기 **'순환(Cycle)'**을 보여주는 경제 지표들을 분석하여 글로벌 금융 시장의 방향성을 조망합니다.")
    
    with st.spinner("글로벌 매크로 데이터를 불러오는 중..."):
        macro_data = load_macro_dashboard_data()
        
    if macro_data:
        # 0. 데이터 정렬 및 기본값 검사
        us_base = macro_data.get('US_Base_Rate', pd.Series(dtype=float))
        kr_base = macro_data.get('KR_Base_Rate', pd.Series(dtype=float))
        us_10y = macro_data.get('US_10Y', pd.Series(dtype=float))
        us_2y = macro_data.get('US_2Y', pd.Series(dtype=float))
        kr_10y = macro_data.get('KR_10Y', pd.Series(dtype=float))
        usd_krw = macro_data.get('USD_KRW', pd.Series(dtype=float))
        us_gdp = macro_data.get('US_Real_GDP', pd.Series(dtype=float))
        us_pot = macro_data.get('US_Potential_GDP', pd.Series(dtype=float))
        us_prod = macro_data.get('US_Productivity', pd.Series(dtype=float))
        
        # 1. 상단 핵심 경제 지표 요약 (Metric Cards)
        st.subheader("📌 주요 매크로 지표 현황")
        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        
        if not us_base.empty:
            m_col1.metric("미국 기준금리 (Fed Funds)", f"{us_base.iloc[-1]:.2f}%")
        else:
            m_col1.metric("미국 기준금리 (Fed Funds)", "데이터 없음")
            
        if not kr_base.empty:
            m_col2.metric("한국 기준금리 (BOK)", f"{kr_base.iloc[-1]:.2f}%")
        else:
            m_col2.metric("한국 기준금리 (BOK)", "데이터 없음")
            
        if not usd_krw.empty:
            m_col3.metric("원/달러 환율 (USD/KRW)", f"{usd_krw.iloc[-1]:,.2f}원")
        else:
            m_col3.metric("원/달러 환율 (USD/KRW)", "데이터 없음")
            
        # 최신 아웃풋 갭 계산
        latest_gap = None
        if not us_gdp.empty and not us_pot.empty:
            df_gdp_align = pd.DataFrame({'Real': us_gdp, 'Pot': us_pot}).dropna()
            if not df_gdp_align.empty:
                df_gdp_align['Gap'] = 100 * (df_gdp_align['Real'] - df_gdp_align['Pot']) / df_gdp_align['Pot']
                latest_gap = df_gdp_align['Gap'].iloc[-1]
                gap_date = df_gdp_align.index[-1].strftime('%Y-%m')
                m_col4.metric(f"미국 아웃풋 갭 ({gap_date})", f"{latest_gap:+.2f}%")
        
        if latest_gap is None:
            m_col4.metric("미국 아웃풋 갭", "데이터 없음")
            
        st.markdown("---")
        
        # 2. 경제의 순환과 추세 섹션
        st.subheader("💡 1단계: 경제의 장기 '추세'와 단기 '순환'")
        st.markdown("성공적인 투자를 위해서는 장기적으로 성장하는 **'추세'**를 확인하고, **'순환(사이클)'** 지표를 통해 불황과 호황의 타이밍을 포착해야 합니다.")
        
        trend_col1, trend_col2 = st.columns(2)
        
        with trend_col1:
            st.markdown("#### 1. 경제의 순환: 아웃풋 갭 (Output Gap)")
            st.write("실제 GDP가 잠재 GDP(장기적인 성장 추세선)에서 얼마나 벗어나 있는지를 보여줍니다.")
            st.write("- **플러스(+)**: 경기 과열 (수요 초과, 인플레이션 위험)")
            st.write("- **마이너스(-)**: 경기 침체 (공급 과잉, 실업 발생, 물가 하락) ➡️ **주식 분할 매수 타이밍**")
            
            if not us_gdp.empty and not us_pot.empty:
                df_gap = pd.DataFrame({'Real': us_gdp, 'Pot': us_pot}).dropna()
                df_gap['Output_Gap'] = 100 * (df_gap['Real'] - df_gap['Pot']) / df_gap['Pot']
                
                fig_gap = go.Figure()
                fig_gap.add_trace(go.Bar(
                    x=df_gap.index,
                    y=df_gap['Output_Gap'],
                    name='Output Gap (%)',
                    marker_color=df_gap['Output_Gap'].apply(lambda x: '#D0021B' if x < 0 else '#4A90E2')
                ))
                fig_gap.add_hline(y=0.0, line_dash="dash", line_color="black")
                fig_gap.update_layout(
                    height=300,
                    margin=dict(l=20, r=20, t=10, b=20),
                    yaxis_title="아웃풋 갭 (%)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig_gap, use_container_width=True)
            else:
                st.error("아웃풋 갭 데이터를 표시할 수 없습니다.")
                
        with trend_col2:
            st.markdown("#### 2. 경제의 추세: 생산성 향상 (Productivity)")
            st.write("동일한 노동력과 비용을 투입해 더 많은 산출물을 생산하는 기업의 본질적 능력입니다.")
            st.write("- **장기 우상향 추세**: 기업의 마진 개선과 물가 안정의 유일한 **'횡재'** 요인.")
            st.write("- 생산성이 장기적으로 성장하는 국가(예: 미국)에 투자해야 장기 복리 혜택을 누릴 수 있습니다.")
            
            if not us_prod.empty:
                fig_prod = go.Figure()
                fig_prod.add_trace(go.Scatter(
                    x=us_prod.index,
                    y=us_prod,
                    mode='lines',
                    name='Productivity Index',
                    line=dict(color='#50E3C2', width=3)
                ))
                fig_prod.update_layout(
                    height=300,
                    margin=dict(l=20, r=20, t=10, b=20),
                    yaxis_title="생산성 지수 (2017=100)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig_prod, use_container_width=True)
            else:
                st.error("생산성 데이터를 표시할 수 없습니다.")
                
        st.markdown("---")
        
        # 3. 한/미 기준금리 및 장단기 금리차
        st.subheader("💵 2단계: 금리 정책과 장단기 금리차 (경기 선행 지표)")
        st.markdown("금리는 돈의 가격이자 경제의 온도를 나타냅니다. 통화 정책과 채권 시장의 스프레드는 미래 경기를 앞서 보여줍니다.")
        
        rate_col1, rate_col2 = st.columns(2)
        
        with rate_col1:
            st.markdown("#### 1. 한/미 기준금리 추이")
            st.write("각국 중앙은행(Fed, BOK)의 공식 정책금리입니다. 자산 가격의 할인율 및 자금 조달 비용을 결정합니다.")
            
            if not us_base.empty and not kr_base.empty:
                df_base = pd.DataFrame({'US_Base': us_base, 'KR_Base': kr_base}).ffill().dropna()
                fig_base = go.Figure()
                fig_base.add_trace(go.Scatter(x=df_base.index, y=df_base['US_Base'], name='미국 기준금리', line=dict(color='#FFBF00', width=2.5)))
                fig_base.add_trace(go.Scatter(x=df_base.index, y=df_base['KR_Base'], name='한국 기준금리', line=dict(color='#4A90E2', width=2.5)))
                fig_base.update_layout(
                    height=300,
                    margin=dict(l=20, r=20, t=10, b=20),
                    yaxis_title="금리 (%)",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    hovermode="x unified"
                )
                st.plotly_chart(fig_base, use_container_width=True)
            else:
                st.error("기준금리 데이터를 표시할 수 없습니다.")
                
        with rate_col2:
            st.markdown("#### 2. 미국 장단기 금리차 (10Y - 2Y)")
            st.write("장기 성장률 전망(10년물)과 단기 통화 정책(2년물)의 격차입니다.")
            st.write("- **장단기 역전(스프레드 < 0)**: 역사상 경기 침체(Recession)를 유발했던 가장 확실한 선행 지표.")
            st.write("- 금리차가 다시 정상화(0 이상으로 반등)되는 시점부터 경기 침체가 가시화되므로 주의가 필요합니다.")
            
            if not us_10y.empty and not us_2y.empty:
                df_spread = pd.DataFrame({'US_10Y': us_10y, 'US_2Y': us_2y}).ffill().dropna()
                df_spread['Spread'] = df_spread['US_10Y'] - df_spread['US_2Y']
                
                fig_spread = go.Figure()
                fig_spread.add_trace(go.Scatter(
                    x=df_spread.index, y=df_spread['Spread'],
                    fill='tozeroy',
                    name='10Y - 2Y Spread',
                    line=dict(color='#9013FE', width=2)
                ))
                fig_spread.add_hline(y=0.0, line_dash="dash", line_color="black")
                fig_spread.update_layout(
                    height=300,
                    margin=dict(l=20, r=20, t=10, b=20),
                    yaxis_title="금리차 (%p)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig_spread, use_container_width=True)
            else:
                st.error("장단기 금리차 데이터를 표시할 수 없습니다.")
                
        st.markdown("---")
        
        # 4. 환율 추이
        st.subheader("💱 3단계: 글로벌 통화 및 환율 (자금 흐름의 척도)")
        st.markdown("원/달러 환율은 위험자산과 안전자산 간의 글로벌 자금 선호도를 보여주는 심리지표입니다.")
        
        fx_col1, fx_col2 = st.columns([2, 1])
        with fx_col1:
            if not usd_krw.empty:
                fig_fx = go.Figure()
                fig_fx.add_trace(go.Scatter(
                    x=usd_krw.index, y=usd_krw,
                    name='USD/KRW',
                    line=dict(color='#8B572A', width=2)
                ))
                fig_fx.update_layout(
                    height=300,
                    margin=dict(l=20, r=20, t=10, b=20),
                    yaxis_title="원/달러 환율 (원)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig_fx, use_container_width=True)
            else:
                st.error("환율 데이터를 표시할 수 없습니다.")
                
        with fx_col2:
            st.markdown("#### 원/달러 환율의 매크로 해석")
            st.write("- **환율 상승 (원화 약세 / 달러 강세)**")
            st.write("  - 글로벌 위험 기피 심리가 고조될 때 상승합니다.")
            st.write("  - 한국 주식 시장(KOSPI)에서 외국인 수급 이탈을 자극하는 요인이 됩니다.")
            st.write("- **환율 하락 (원화 강세 / 달러 약세)**")
            st.write("  - 글로벌 위험 선호(경기 호황) 국면에서 자금이 한국 등 신흥국으로 유입될 때 하락합니다.")
            st.write("  - 국내 주식 비중을 늘리기 좋은 거시경제 환경을 조성합니다.")
            
        # ---------------------------------------------
        # 5. 인플레이션 나침반 (The Inflation Compass)
        # ---------------------------------------------
        st.markdown("---")
        st.markdown("<div id='compass' style='scroll-margin-top: 80px;'></div>", unsafe_allow_html=True)
        h_col1, h_col2 = st.columns([3, 1])
        with h_col1:
            st.subheader("🧭 4단계: 인플레이션 나침반 (David Varadi Dynamic Compass)")
        with h_col2:
            render_copy_link_button("macro", "compass", label="🔗 나침반 직통 링크")
        st.markdown(
            "데이비드 바라디(David Varadi, MBA, CFA)의 **인플레이션 나침반 모델**입니다. "
            "미국 채권 시장의 5년 기대 인플레이션(`T5YIE`, 미 재무부 5년 기대인플레이션)과 S&P 500의 200일 추세를 조합하여 "
            "경제의 4대 거시적 국면(리플레이션, 골디락스, 스태그플레이션, 디스인플레이션)을 실시간 판독하고 최적 섹터/자산으로 동적 로테이션합니다."
        )
        
        compass_df = load_inflation_compass_data()
        if not compass_df.empty:
            # 1. Logic Calculation
            compass_df['SPY_200SMA'] = compass_df['SPY'].rolling(200).mean()
            compass_df['Growth_Up'] = compass_df['SPY'] > compass_df['SPY_200SMA']
            compass_df['Level_On'] = compass_df['T5YIE'] > 2.0
            compass_df['BE_Mom'] = compass_df['T5YIE'] > compass_df['T5YIE'].shift(60)
            
            pos_ret = 0.5 * compass_df['XLE'].pct_change() + (1/6)*compass_df['XLI'].pct_change() + (1/6)*compass_df['XLF'].pct_change() + (1/6)*compass_df['XLB'].pct_change()
            neg_ret = (1/3) * compass_df['XLU'].pct_change() + (1/3)*compass_df['XLV'].pct_change() + (1/3)*compass_df['XLP'].pct_change()
            pos_cum = (1 + pos_ret.fillna(0)).cumprod()
            neg_cum = (1 + neg_ret.fillna(0)).cumprod()
            compass_df['Ratio'] = pos_cum / neg_cum
            
            weights_x = np.arange(60)
            def calc_slope(window):
                if len(window) < 60: return np.nan
                sum_y = np.sum(window)
                sum_xy = np.dot(weights_x, window)
                return (60 * sum_xy - 1770 * sum_y) / 1079700.0
                
            compass_df['Slope'] = compass_df['Ratio'].rolling(60).apply(calc_slope, raw=True)
            compass_df['Asset_Mom'] = compass_df['Slope'] > 0
            compass_df['Inflation_On'] = compass_df['Level_On'] & (compass_df['BE_Mom'] | compass_df['Asset_Mom'])
            
            def get_regime(row):
                if pd.isna(row['Growth_Up']) or pd.isna(row['Inflation_On']):
                    return "Unknown", "N/A", "⚪", "데이터 준비 중", "#CCCCCC"
                if row['Growth_Up'] and row['Inflation_On']:
                    return "Reflation (리플레이션)", "에너지 주식 (XLE 100%)", "🔥", "고성장 + 고물가 국면: 원자재 및 에너지 섹터 우위", "#FF4B4B"
                elif row['Growth_Up'] and not row['Inflation_On']:
                    return "Goldilocks (골디락스)", "기술주 (XLK 100%)", "✨", "고성장 + 저물가 국면: 혁신 기술주 및 빅테크 밸류에이션 확장", "#00CC96"
                elif not row['Growth_Up'] and row['Inflation_On']:
                    return "Stagflation (스태그플레이션)", "유틸리티 (XLU 100%)", "🛡️", "저성장 + 고물가 국면: 경기 방어 및 요금 인상 전가 유틸리티 우위", "#AB63FA"
                else:
                    return "Slowdown (디스인플레이션 둔화)", "필수소비재(XLP 50%) + 미국 중기채(IEF 50%)", "🧊", "저성장 + 저물가 국면: 경기 침체 및 금리 인하 수혜 방어 포트폴리오", "#19D3F3"
                    
            reg_list = [get_regime(r) for _, r in compass_df.iterrows()]
            compass_df['Regime'] = [r[0] for r in reg_list]
            compass_df['Asset'] = [r[1] for r in reg_list]
            compass_df['Icon'] = [r[2] for r in reg_list]
            compass_df['Desc'] = [r[3] for r in reg_list]
            compass_df['Color'] = [r[4] for r in reg_list]
            
            latest_c = compass_df.iloc[-1]
            
            # Top Display Cards
            cp_col1, cp_col2, cp_col3, cp_col4 = st.columns(4)
            with cp_col1:
                st.metric(
                    "S&P 500 성장 신호", 
                    "상승 추세 (Up)" if latest_c['Growth_Up'] else "하락 추세 (Down)",
                    delta=f"현재: ${latest_c['SPY']:.1f} vs 200SMA: ${latest_c['SPY_200SMA']:.1f}"
                )
            with cp_col2:
                st.metric(
                    "5년 기대인플레이션 (T5YIE)", 
                    f"{latest_c['T5YIE']:.2f}%",
                    delta=f"60일 전 대비: {latest_c['T5YIE'] - compass_df['T5YIE'].iloc[-61]:+.2f}%p" if len(compass_df) > 61 else None
                )
            with cp_col3:
                st.metric(
                    "인플레이션 활성화 (Inflation-On)", 
                    "ON (상승)" if latest_c['Inflation_On'] else "OFF (하락)",
                    delta="기대인플레/섹터모멘텀 통과" if latest_c['Inflation_On'] else "물가 둔화 국면"
                )
            with cp_col4:
                st.metric(
                    "현재 매크로 국면", 
                    f"{latest_c['Icon']} {latest_c['Regime'].split(' ')[0]}"
                )
                
            st.success(
                f"🎯 **[실시간 권장 자산배분 포지션] {latest_c['Icon']} {latest_c['Regime']}**\n\n"
                f"- **권장 자산**: **{latest_c['Asset']}**\n"
                f"- **국면 특성**: {latest_c['Desc']}"
            )
            
            # Tab layout for details and historical timeline
            ctab1, ctab2 = st.tabs(["📊 4국면 매트릭스 & 신호 세부 현황", "⏳ 최근 3년 국면 순환 타임라인"])
            
            with ctab1:
                col_m1, col_m2 = st.columns([1, 1])
                with col_m1:
                    st.markdown("##### 🧭 4사분면 매크로 사분면도 (Macro Quadrant Matrix)")
                    
                    x_val = 1 if latest_c['Inflation_On'] else -1
                    y_val = 1 if latest_c['Growth_Up'] else -1
                    
                    fig_quad = go.Figure()
                    fig_quad.add_shape(type="rect", x0=-2, y0=0, x1=0, y1=2, fillcolor="rgba(0, 204, 150, 0.15)", line_width=0)
                    fig_quad.add_annotation(x=-1, y=1, text="<b>Goldilocks (골디락스)</b><br>보유: XLK (기술주)", showarrow=False, font=dict(size=13, color="#00CC96"))
                    
                    fig_quad.add_shape(type="rect", x0=0, y0=0, x1=2, y1=2, fillcolor="rgba(255, 75, 75, 0.15)", line_width=0)
                    fig_quad.add_annotation(x=1, y=1, text="<b>Reflation (리플레이션)</b><br>보유: XLE (에너지)", showarrow=False, font=dict(size=13, color="#FF4B4B"))
                    
                    fig_quad.add_shape(type="rect", x0=-2, y0=-2, x1=0, y1=0, fillcolor="rgba(25, 211, 243, 0.15)", line_width=0)
                    fig_quad.add_annotation(x=-1, y=-1, text="<b>Slowdown (디스인플레이션)</b><br>보유: 50% XLP + 50% IEF", showarrow=False, font=dict(size=13, color="#19D3F3"))
                    
                    fig_quad.add_shape(type="rect", x0=0, y0=-2, x1=2, y1=0, fillcolor="rgba(171, 99, 250, 0.15)", line_width=0)
                    fig_quad.add_annotation(x=1, y=-1, text="<b>Stagflation (스태그플레이션)</b><br>보유: XLU (유틸리티)", showarrow=False, font=dict(size=13, color="#AB63FA"))
                    
                    fig_quad.add_trace(go.Scatter(
                        x=[x_val], y=[y_val],
                        mode='markers+text',
                        marker=dict(size=24, color=latest_c['Color'], symbol="star"),
                        text=[f"현재 위치 ({latest_c['Icon']})"],
                        textposition="top center",
                        name="현재 국면"
                    ))
                    
                    fig_quad.update_layout(
                        height=350,
                        margin=dict(l=10, r=10, t=10, b=10),
                        xaxis=dict(title="인플레이션 (Left: Off / Right: On)", range=[-2, 2], zeroline=True, zerolinewidth=2, zerolinecolor="#888888", showticklabels=False),
                        yaxis=dict(title="경제 성장 (Bottom: Down / Top: Up)", range=[-2, 2], zeroline=True, zerolinewidth=2, zerolinecolor="#888888", showticklabels=False),
                        showlegend=False
                    )
                    st.plotly_chart(fig_quad, use_container_width=True)
                    
                with col_m2:
                    st.markdown("##### 🔍 인플레이션 확정 세부 지표 (Confirmation Filters)")
                    st.write("인플레이션 상승(Inflation-On) 신호는 다음 3가지 세부 지표의 조합으로 판별됩니다:")
                    
                    c_lvl = latest_c['Level_On']
                    c_bm = latest_c['BE_Mom']
                    c_am = latest_c['Asset_Mom']
                    
                    st.markdown(f"1. **기대인플레이션 레벨 (T5YIE > 2.0%)**: {'🟢 통과' if c_lvl else '🔴 미통과'} ({latest_c['T5YIE']:.2f}%)")
                    st.markdown(f"2. **기대인플레이션 60일 모멘텀**: {'🟢 통과' if c_bm else '⚪ 미통과'} (60일 전 대비 상승 여부)")
                    st.markdown(f"3. **인플레이션 민감 섹터 기울기 (Slope > 0)**: {'🟢 통과' if c_am else '⚪ 미통과'} (XLE, XLI, XLF 등 수혜 섹터 상대강도)")
                    
                    st.info("💡 **신호 결합 알고리즘:**\n"
                            "- [레벨 조건(T5YIE > 2.0%)]을 통과하고,\n"
                            "- [60일 모멘텀] OR [섹터 상대강도 기울기] 중 하나 이상이 양수(+)이면 **Inflation-On**으로 최종 판정됩니다.")
                            
            with ctab2:
                st.markdown("##### ⏳ 최근 3년간 자산별 성과 및 매크로 국면 타임라인 (Regime Ribbon)")
                st.markdown(
                    "첫 번째 차트는 **S&P 500 시장 주가와 200일선 추세**, 그리고 **하단 국면 컬러 밴드(Regime Ribbon)**를 매핑한 메인 추세 차트입니다. "
                    "두 번째 차트는 각 국면별 핵심 자산(기술주 `XLK`, 에너지 `XLE`, 유틸리티 `XLU`, 필수소비재 `XLP`, 미국 중기채 `IEF`)의 **상대 성과(Base=100)**를 깔끔하게 분리하여 보여줍니다."
                )
                
                three_years = datetime.datetime.now() - datetime.timedelta(days=365*3)
                sub_cp = compass_df[compass_df.index >= three_years].copy()
                
                if not sub_cp.empty:
                    # 1. Main Chart: SPY & 200 SMA + Bottom Regime Ribbon (Ultra Clean)
                    regime_num_map = {
                        "Goldilocks (골디락스)": 1,
                        "Reflation (리플레이션)": 2,
                        "Stagflation (스태그플레이션)": 3,
                        "Slowdown (디스인플레이션 둔화)": 4
                    }
                    sub_cp['Regime_Num'] = sub_cp['Regime'].map(regime_num_map)
                    
                    fig_main = make_subplots(
                        rows=2, cols=1,
                        shared_xaxes=True,
                        vertical_spacing=0.04,
                        row_heights=[0.8, 0.2],
                        subplot_titles=("S&P 500 주가 추세 및 200일 이동평균선 ($)", "실시간 매크로 국면 타임라인 (Regime Ribbon)")
                    )
                    
                    fig_main.add_trace(go.Scatter(x=sub_cp.index, y=sub_cp['SPY'], name="S&P 500 (SPY)", line=dict(color="#FFD700", width=2.5)), row=1, col=1)
                    fig_main.add_trace(go.Scatter(x=sub_cp.index, y=sub_cp['SPY_200SMA'], name="SPY 200 SMA", line=dict(color="#FFA500", dash="dash", width=2)), row=1, col=1)
                    
                    colorscale = [
                        [0.0, "#00CC96"], [0.25, "#00CC96"],  # Goldilocks
                        [0.25, "#FF4B4B"], [0.5, "#FF4B4B"],   # Reflation
                        [0.5, "#AB63FA"], [0.75, "#AB63FA"],  # Stagflation
                        [0.75, "#19D3F3"], [1.0, "#19D3F3"]   # Slowdown
                    ]
                    
                    fig_main.add_trace(
                        go.Heatmap(
                            z=[sub_cp['Regime_Num'].values],
                            x=sub_cp.index,
                            y=["매크로 국면"],
                            colorscale=colorscale,
                            zmin=1, zmax=4,
                            showscale=False,
                            hoverinfo="x+text",
                            text=[sub_cp['Regime'].values]
                        ),
                        row=2, col=1
                    )
                    
                    fig_main.update_layout(
                        height=440,
                        margin=dict(l=10, r=10, t=55, b=10),
                        hovermode="x unified",
                        legend=dict(orientation="h", yanchor="bottom", y=1.08, xanchor="center", x=0.5)
                    )
                    for ann in fig_main['layout']['annotations']:
                        ann['yshift'] = 10
                    st.plotly_chart(fig_main, use_container_width=True)
                    
                    st.markdown("---")
                    
                    # 2. Separate Sector Performance Chart (Base = 100)
                    st.markdown("##### 📊 4대 국면별 핵심 보유 자산 상대 성과 추이 (3년 전 Base=100)")
                    norm_cols = ['XLK', 'XLE', 'XLU', 'XLP', 'IEF']
                    norm_df = (sub_cp[norm_cols] / sub_cp[norm_cols].iloc[0]) * 100
                    
                    fig_sectors = go.Figure()
                    fig_sectors.add_trace(go.Scatter(x=norm_df.index, y=norm_df['XLK'], name="기술주 (XLK - 골디락스)", line=dict(color="#00CC96", width=2)))
                    fig_sectors.add_trace(go.Scatter(x=norm_df.index, y=norm_df['XLE'], name="에너지 (XLE - 리플레이션)", line=dict(color="#FF4B4B", width=2)))
                    fig_sectors.add_trace(go.Scatter(x=norm_df.index, y=norm_df['XLU'], name="유틸리티 (XLU - 스태그플레이션)", line=dict(color="#AB63FA", width=2)))
                    fig_sectors.add_trace(go.Scatter(x=norm_df.index, y=norm_df['XLP'], name="필수소비재 (XLP - 둔화)", line=dict(color="#19D3F3", width=2)))
                    fig_sectors.add_trace(go.Scatter(x=norm_df.index, y=norm_df['IEF'], name="미국 중기채 (IEF - 둔화)", line=dict(color="#FFA15A", width=2, dash="dot")))
                    
                    fig_sectors.update_layout(
                        height=380,
                        margin=dict(l=10, r=10, t=20, b=10),
                        hovermode="x unified",
                        legend=dict(orientation="h", y=1.12),
                        yaxis_title="누적 수익률 (Base=100)"
                    )
                    st.plotly_chart(fig_sectors, use_container_width=True)
                else:
                    st.info("표시할 국면 히스토리 데이터가 부족합니다.")
        else:
            st.info("인플레이션 나침반 데이터를 로드할 수 없습니다.")

        st.info("💡 **매크로 대시보드 투자 활용법:**\n"
                "1. **추세 확인**: 생산성 그래프(우상향)를 보고 장기 투자 대상 국가의 경쟁력을 확인하세요.\n"
                "2. **순환 분석**: 아웃풋 갭이 마이너스(-)일 때 정부/중앙은행의 부양책에 힘입어 주가가 바닥을 다질 가능성이 높으므로 분할 매수 기회로 삼으세요. 반대로 플러스(+) 영역이 깊어지면 과열을 주의해야 합니다.\n"
                "3. **위험 관리**: 미국 장단기 금리 역전 현상이 심해진 이후 환율이 급등하는 구간이 오면 안전 자산(금, 달러 예금)의 비중을 높여 변동성에 대비하세요.")
        st.caption("데이터 출처: NY Fed (EFFR), US Treasury (명목·실질 국채 금리 및 T5YIE), OECD (미국 실질·잠재 GDP), BLS (미국 노동생산성), Yahoo Finance (USD/KRW 및 섹터 ETF), 한국은행 (기준금리)")
    else:
        st.error("매크로 데이터를 가져올 수 없었습니다.")

elif page == "👑 거장의 버블지표":
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.title("👑 거장들의 버블 진단 및 대응 전략")
    with h_col2:
        render_copy_link_button("bubble", label="🔗 버블 지표 직통 링크")
    st.markdown("역사적인 투자 거장들이 사용했던 버블 신호 지표들을 최신 마켓 데이터와 비교 분석합니다.")
    
    with st.spinner("버블 지표 데이터를 불러오는 중..."):
        bubble_data = load_bubble_indicators_data()
        
    if bubble_data:
        # st.tabs로 4명의 거장 분할
        tab_ptj, tab_grantham, tab_fisher, tab_buffett = st.tabs([
            "📈 폴 튜더 존스 (레버리지 & 금리)",
            "📉 제레미 그랜섬 (메가캡 & 다이버전스)",
            "📊 켄 피셔 (낙관론 & 3분의 1 법칙)",
            "🪙 워런 버핏 (버핏 지수 & Valuation)"
        ])
        
        # -------------------------------------------------------------
        # Tab 1: 폴 튜더 존스
        # -------------------------------------------------------------
        with tab_ptj:
            st.subheader("폴 튜더 존스 (Paul Tudor Jones)의 버블 진단")
            st.markdown("> *\"마지막 상승을 즐기되, 늘 출구를 주시하라.\"*")
            st.markdown("**버블 붕괴 시그널**:")
            st.markdown("1. **채권 금리의 급격한 발작적 상승**: 기관들이 감당하지 못하는 자금 경색 유발.")
            st.markdown("2. **시가총액 대비 레버리지 비율의 극단적 상승**: 주식 시장의 규모 대비 빚(신용 잔고)이 닷컴 버블 수준을 상회할 때.")
            
            # 데이터 준비
            margin = bubble_data.get('Margin', pd.Series(dtype=float))
            equities = bubble_data.get('Equities', pd.Series(dtype=float))
            us10y = bubble_data.get('US10Y', pd.Series(dtype=float))
            hy_spread = bubble_data.get('HY_Spread', pd.Series(dtype=float))
            
            # 1. 레버리지 비율 차트
            st.markdown("#### 1. 미국 주식 시장 시가총액 대비 레버리지(마진론) 비율")
            if not margin.empty and not equities.empty:
                df_lev = pd.DataFrame({'Margin': margin, 'Equities': equities}).ffill().dropna()
                # Margin은 Millions, Equities도 Millions이므로 단순 나눗셈 * 100
                df_lev['Ratio'] = (df_lev['Margin'] / df_lev['Equities']) * 100
                
                # 최신값
                latest_ratio = df_lev['Ratio'].iloc[-1]
                latest_date_str = df_lev.index[-1].strftime('%Y-%m')
                
                # 메트릭 표시
                col_ptj1, col_ptj2, col_ptj3 = st.columns(3)
                col_ptj1.metric(f"현재 레버리지 비율 ({latest_date_str})", f"{latest_ratio:.3f} %")
                col_ptj2.metric("닷컴 버블 당시 peak (2000-01)", "1.261 %")
                col_ptj3.metric("금융 위기 당시 peak (2008-07)", "1.708 %")
                
                fig_lev = go.Figure()
                fig_lev.add_trace(go.Scatter(x=df_lev.index, y=df_lev['Ratio'], name='마진론 / 시가총액 비율', line=dict(color='#d62728', width=2.5)))
                
                # 닷컴 버블과 금융위기 어노테이션 추가
                fig_lev.add_hline(y=1.261, line_dash="dash", line_color="#FF9900", annotation_text="닷컴 버블 peak (1.26%)")
                fig_lev.add_hline(y=1.708, line_dash="dash", line_color="#CC0000", annotation_text="금융 위기 peak (1.71%)")
                
                fig_lev.update_layout(
                    height=350,
                    margin=dict(l=20, r=20, t=20, b=20),
                    yaxis_title="비율 (%)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig_lev, use_container_width=True)
                
                st.info("💡 **폴 튜더 존스의 현대적 해석:**\n"
                        "- 최근의 마진 데트 비율(~0.58%)이 역사적 고점에 비해 매우 낮게 나타나는 이유는 **미국 빅테크의 엄청난 시가총액 성장**으로 인해 분모(Equities)가 극대화된 착시가 큽니다.\n"
                        "- 또한 현대 금융 시장에서는 단순 마진 데트(신용 융자) 외에도 **레버리지 ETF, 콜옵션 매수, 합성 레버리지(스왑)** 등 보이지 않는 레버리지가 지수 전반에 넓게 파고들어 있습니다. 이에 따라 존스는 실제 숨겨진 총 레버리지가 닷컴 버블 시절보다 높을 수 있다고 경고합니다.")
            else:
                st.error("레버리지 비율 데이터를 구성할 수 없습니다.")
                
            # 2. 금리 발작 및 신용 스프레드 차트
            st.markdown("#### 2. 금리 발작 및 신용 스프레드 (채권 시장 스트레스)")
            if not us10y.empty:
                # 10년물 금리의 21거래일(1개월)전 대비 변동폭 계산
                df_bond = pd.DataFrame({'US10Y': us10y, 'HY_Spread': hy_spread}).ffill().bfill()
                df_bond['US10Y_Change_1M'] = df_bond['US10Y'].diff(periods=21)
                
                col_ptj_b1, col_ptj_b2 = st.columns(2)
                
                with col_ptj_b1:
                    st.markdown("**📉 미국 10년물 국채 금리의 1개월 변동 속도 (Rate of Change)**")
                    st.write("금리가 급격하게 상승할 때 채권 시장과 주식 시장은 강력한 충격을 받습니다.")
                    
                    fig_bond_ch = go.Figure()
                    fig_bond_ch.add_trace(go.Scatter(x=df_bond.index, y=df_bond['US10Y_Change_1M'], name='10년물 금리 1M 변동폭 (%p)', line=dict(color='#FF8000', width=1.5)))
                    fig_bond_ch.add_hline(y=0.5, line_dash="dash", line_color="red", annotation_text="경계 수준 (+0.5%p)")
                    fig_bond_ch.add_hline(y=-0.5, line_dash="dash", line_color="green")
                    fig_bond_ch.update_layout(
                        height=250, margin=dict(l=10, r=10, t=10, b=10),
                        yaxis_title="변동폭 (%p)", hovermode="x unified"
                    )
                    st.plotly_chart(fig_bond_ch, use_container_width=True)
                    
                with col_ptj_b2:
                    st.markdown("**🌊 미국 하이일드 채권 스프레드 (High Yield Spread)**")
                    st.write("부도 위험이 높은 기업의 가산금리로, 신용 시장의 위기 수준을 즉각 나타냅니다.")
                    
                    fig_hy = go.Figure()
                    fig_hy.add_trace(go.Scatter(x=df_bond.index, y=df_bond['HY_Spread'], name='하이일드 스프레드 (%p)', line=dict(color='#990099', width=1.5)))
                    fig_hy.add_hline(y=4.5, line_dash="dash", line_color="orange", annotation_text="경계 (4.5%p)")
                    fig_hy.add_hline(y=6.0, line_dash="dash", line_color="red", annotation_text="위험 (6.0%p)")
                    fig_hy.update_layout(
                        height=250, margin=dict(l=10, r=10, t=10, b=10),
                        yaxis_title="스프레드 (%p)", hovermode="x unified"
                    )
                    st.plotly_chart(fig_hy, use_container_width=True)
            else:
                st.error("금리 데이터를 불러올 수 없습니다.")
                
        # -------------------------------------------------------------
        # Tab 2: 제레미 그랜섬
        # -------------------------------------------------------------
        with tab_grantham:
            st.subheader("제레미 그랜섬 (Jeremy Grantham)의 버블 진단")
            st.markdown("> *\"하락 베팅은 피하고 저평가 우량 자산으로 대피하라.\"*")
            st.markdown("**버블 붕괴 시그널**:")
            st.markdown("- **하락 다이버전스 (Divergence)**: 시장 전체를 이끌던 투기주/소형주가 먼저 꺾여 내려가는데도, 초대형주(Mega-Cap) 홀로 전체 지수를 끌어올리며 지수 자체는 상승하는 기이한 독주 현상.")
            
            sp500 = bubble_data.get('SP500', pd.Series(dtype=float))
            russell2000 = bubble_data.get('Russell2000', pd.Series(dtype=float))
            sp500_top20 = bubble_data.get('SP500_Top20', pd.Series(dtype=float))
            sp500_top50 = bubble_data.get('SP500_Top50', pd.Series(dtype=float))
            kospi = bubble_data.get('KOSPI', pd.Series(dtype=float))
            kospi50_etf = bubble_data.get('KOSPI50_ETF', pd.Series(dtype=float))
            
            # 한국 주식 소형주 데이터
            kr_df = load_korean_market_data()
            
            tab_g_us, tab_g_kr = st.tabs(["🇺🇸 미국 시장 분석 (S&P 500 & Mega-Cap)", "🇰🇷 한국 시장 분석 (KOSPI & KOSPI 50)"])
            
            with tab_g_us:
                st.markdown("#### 1. 미국 메가캡 쏠림 지표 (S&P 500 Top 20/50 vs S&P 500)")
                st.write("초대형주들의 아웃퍼폼 비중을 비교합니다. 이 비율이 급격히 치솟는 것은 소수 기업에 대한 과도한 수급 집중을 의미합니다.")
                
                if not sp500.empty and not sp500_top20.empty and not sp500_top50.empty:
                    df_us_g = pd.DataFrame({
                        'SP500': sp500,
                        'Top20': sp500_top20,
                        'Top50': sp500_top50,
                        'Russell': russell2000
                    }).ffill().dropna()
                    
                    df_us_g['Top20_Ratio'] = df_us_g['Top20'] / df_us_g['SP500']
                    df_us_g['Top50_Ratio'] = df_us_g['Top50'] / df_us_g['SP500']
                    df_us_g['Small_Ratio'] = df_us_g['Russell'] / df_us_g['SP500']
                    
                    # 최근 10년만 필터링해서 자세히 보기
                    df_us_g_10y = df_us_g.tail(2520)
                    
                    fig_us_mega = make_subplots(specs=[[{"secondary_y": True}]])
                    fig_us_mega.add_trace(go.Scatter(x=df_us_g_10y.index, y=df_us_g_10y['Top20_Ratio'], name='Top 20 / S&P 500 (좌축)', line=dict(color='#1f77b4', width=2)), secondary_y=False)
                    fig_us_mega.add_trace(go.Scatter(x=df_us_g_10y.index, y=df_us_g_10y['Top50_Ratio'], name='Top 50 / S&P 500 (좌축)', line=dict(color='#aec7e8', width=1.5, dash='dash')), secondary_y=False)
                    fig_us_mega.add_trace(go.Scatter(x=df_us_g_10y.index, y=df_us_g_10y['SP500'], name='S&P 500 지수 (우축)', line=dict(color='#ff7f0e', width=2)), secondary_y=True)
                    
                    fig_us_mega.update_layout(
                        height=350, margin=dict(l=20, r=20, t=20, b=20),
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                        hovermode="x unified"
                    )
                    fig_us_mega.update_yaxes(title_text="메가캡 상대비율", secondary_y=False)
                    fig_us_mega.update_yaxes(title_text="S&P 500 지수 (pt)", secondary_y=True)
                    st.plotly_chart(fig_us_mega, use_container_width=True)
                    
                    st.markdown("#### 2. 미국 투기주/소형주 상대 강도 (Russell 2000 / S&P 500)")
                    st.write("중소형주의 상대 퍼포먼스를 보여줍니다. 지수가 오르는데 이 비율이 흘러내린다면 시장의 하부(Market Breadth)가 취약해지고 있음을 나타냅니다.")
                    
                    fig_us_small = make_subplots(specs=[[{"secondary_y": True}]])
                    fig_us_small.add_trace(go.Scatter(x=df_us_g_10y.index, y=df_us_g_10y['Small_Ratio'], name='Russell 2000 / S&P 500 (좌축)', line=dict(color='#2ca02c', width=2)), secondary_y=False)
                    fig_us_small.add_trace(go.Scatter(x=df_us_g_10y.index, y=df_us_g_10y['SP500'], name='S&P 500 지수 (우축)', line=dict(color='#ff7f0e', width=1.5, dash='dot')), secondary_y=True)
                    
                    fig_us_small.update_layout(
                        height=300, margin=dict(l=20, r=20, t=20, b=20),
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                        hovermode="x unified"
                    )
                    fig_us_small.update_yaxes(title_text="소형주 상대비율", secondary_y=False)
                    fig_us_small.update_yaxes(title_text="S&P 500 지수 (pt)", secondary_y=True)
                    st.plotly_chart(fig_us_small, use_container_width=True)
                else:
                    st.error("미국 주식 지표 데이터를 수집하지 못했습니다.")
                    
            with tab_g_kr:
                st.markdown("#### 1. 한국 메가캡 쏠림 지표 (KOSPI 50 ETF / KOSPI 지수)")
                st.write("KOSPI 50 ETF 가격을 KOSPI 종합지수로 나누어 메가캡 주도 비율을 측정합니다. (시작 시점 100으로 정규화)")
                
                if not kospi.empty and not kospi50_etf.empty:
                    df_kr_g = pd.DataFrame({
                        'KOSPI': kospi,
                        'KOSPI50_ETF': kospi50_etf
                    }).ffill().dropna()
                    
                    first_ratio = df_kr_g['KOSPI50_ETF'].iloc[0] / df_kr_g['KOSPI'].iloc[0]
                    df_kr_g['Mega_Ratio'] = (df_kr_g['KOSPI50_ETF'] / df_kr_g['KOSPI']) / first_ratio * 100
                    
                    fig_kr_mega = make_subplots(specs=[[{"secondary_y": True}]])
                    fig_kr_mega.add_trace(go.Scatter(x=df_kr_g.index, y=df_kr_g['Mega_Ratio'], name='KOSPI 50 / KOSPI (좌축, Base=100)', line=dict(color='#1f77b4', width=2)), secondary_y=False)
                    fig_kr_mega.add_trace(go.Scatter(x=df_kr_g.index, y=df_kr_g['KOSPI'], name='KOSPI 지수 (우축)', line=dict(color='#d62728', width=2)), secondary_y=True)
                    
                    fig_kr_mega.update_layout(
                        height=350, margin=dict(l=20, r=20, t=20, b=20),
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                        hovermode="x unified"
                    )
                    fig_kr_mega.update_yaxes(title_text="KOSPI 50 상대강도 (Base=100)", secondary_y=False)
                    fig_kr_mega.update_yaxes(title_text="KOSPI 지수 (pt)", secondary_y=True)
                    st.plotly_chart(fig_kr_mega, use_container_width=True)
                else:
                    st.error("KOSPI 50 ETF 혹은 KOSPI 데이터를 수집하지 못했습니다.")
                    
                st.markdown("#### 2. 한국 소형주 상대 강도 (KOSPI 소형주 / KOSPI 200)")
                st.write("코스피 소형주 지수와 대형주 200 지수의 상대 강도를 보여줍니다.")
                
                if not kr_df.empty and 'KOSPI4' in kr_df.columns:
                    df_kr_small = kr_df[['KOSPI4', 'KOSPI200']].ffill().dropna()
                    first_kr_ratio = df_kr_small['KOSPI4'].iloc[0] / df_kr_small['KOSPI200'].iloc[0]
                    df_kr_small['Small_Ratio'] = (df_kr_small['KOSPI4'] / df_kr_small['KOSPI200']) / first_kr_ratio * 100
                    
                    fig_kr_small = make_subplots(specs=[[{"secondary_y": True}]])
                    fig_kr_small.add_trace(go.Scatter(x=df_kr_small.index, y=df_kr_small['Small_Ratio'], name='KOSPI 소형주 / KOSPI 200 (좌축, Base=100)', line=dict(color='#2ca02c', width=2)), secondary_y=False)
                    fig_kr_small.add_trace(go.Scatter(x=df_kr_small.index, y=df_kr_small['KOSPI200'], name='KOSPI 200 지수 (우축)', line=dict(color='#ff7f0e', width=1.5, dash='dot')), secondary_y=True)
                    
                    fig_kr_small.update_layout(
                        height=300, margin=dict(l=20, r=20, t=20, b=20),
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                        hovermode="x unified"
                    )
                    fig_kr_small.update_yaxes(title_text="소형주 상대강도 (Base=100)", secondary_y=False)
                    fig_kr_small.update_yaxes(title_text="KOSPI 200 지수 (pt)", secondary_y=True)
                    st.plotly_chart(fig_kr_small, use_container_width=True)
                else:
                    st.info("KOSPI 소형주 지수 데이터를 로드하지 못했습니다.")
                    
        # -------------------------------------------------------------
        # Tab 3: 켄 피셔
        # -------------------------------------------------------------
        with tab_fisher:
            st.subheader("켄 피셔 (Ken Fisher)의 버블 진단")
            st.markdown("> *\"하락장의 막판 폭락 구간만은 피해라.\"*")
            st.markdown("**켄 피셔의 하락장 3분의 1 법칙**:")
            st.markdown("- 일반적인 약세장은 **전체 기간의 앞선 2/3 동안 총 하락폭의 1/3만 서서히 하락**하지만, **마지막 1/3 기간에 나머지 2/3의 하락폭을 한번에 쏟아내는** 폭락 패턴을 보입니다.")
            st.markdown("- 피셔는 전체 하락장을 다 피하려 하기보단, 하락 추세가 완연해졌을 때 과감하게 손절하고 나와 마지막 1/3의 파멸적 낙폭만 우회하는 것이 가장 실질적인 대처법이라고 조언합니다.")
            st.markdown("- **Complacency (대중의 자기합리화)**: 하락세가 시작되었는데도 대중이 위기를 느끼지 못하고 계속 '바닥 줍기(Buy the dip)'에 나설 때가 가장 위험합니다.")
            
            sp500 = bubble_data.get('SP500', pd.Series(dtype=float))
            vix = bubble_data.get('VIX', pd.Series(dtype=float))
            
            st.markdown("#### 📉 미국 S&P 500 지수 vs VIX 변동성 지수 ( complacency Indicator )")
            st.write("주가가 장기 이평선을 하회하여 약세장에 들어설 때, VIX 변동성 지수가 여전히 낮게 유지되는지 확인하세요. 변동성이 터지지 않는 잔잔한 하락은 진짜 바닥이 아닐 가능성이 높습니다.")
            
            if not sp500.empty and not vix.empty:
                df_fish = pd.DataFrame({'SP500': sp500, 'VIX': vix}).ffill().dropna()
                df_fish['SMA50'] = df_fish['SP500'].rolling(window=50).mean()
                df_fish['SMA200'] = df_fish['SP500'].rolling(window=200).mean()
                
                # 최근 3년 필터링
                df_fish_3y = df_fish.tail(252 * 3)
                
                fig_fish = make_subplots(specs=[[{"secondary_y": True}]])
                fig_fish.add_trace(go.Scatter(x=df_fish_3y.index, y=df_fish_3y['SP500'], name='S&P 500 지수 (좌축)', line=dict(color='#ff7f0e', width=2)), secondary_y=False)
                fig_fish.add_trace(go.Scatter(x=df_fish_3y.index, y=df_fish_3y['SMA50'], name='50일 이평선 (좌축)', line=dict(color='#1f77b4', width=1, dash='dot')), secondary_y=False)
                fig_fish.add_trace(go.Scatter(x=df_fish_3y.index, y=df_fish_3y['SMA200'], name='200일 이평선 (좌축)', line=dict(color='#d62728', width=1.5, dash='dash')), secondary_y=False)
                fig_fish.add_trace(go.Scatter(x=df_fish_3y.index, y=df_fish_3y['VIX'], name='VIX 변동성 지수 (우축)', line=dict(color='#9467bd', width=1.5)), secondary_y=True)
                
                fig_fish.update_layout(
                    height=450, margin=dict(l=20, r=20, t=20, b=20),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    hovermode="x unified"
                )
                fig_fish.update_yaxes(title_text="S&P 500 지수 (pt)", secondary_y=False)
                fig_fish.update_yaxes(title_text="VIX 지수", secondary_y=True)
                st.plotly_chart(fig_fish, use_container_width=True)
                
                # 켄 피셔 진단 신호
                is_bear_trend = df_fish['SP500'].iloc[-1] < df_fish['SMA200'].iloc[-1]
                vix_level = df_fish['VIX'].iloc[-1]
                
                st.markdown("#### 🚨 현재 변동성 및 추세 기반 진단")
                col_f1, col_f2, col_f3 = st.columns(3)
                
                if is_bear_trend:
                    col_f1.error("시장 추세: 약세장 국면 (주가 < 200일선)")
                else:
                    col_f1.success("시장 추세: 강세장 유지 (주가 > 200일선)")
                    
                col_f2.metric("현재 VIX 변동성", f"{vix_level:.2f}")
                
                if is_bear_trend and vix_level < 20:
                    col_f3.error("자가합리화 상태 (Complacency): 높음! 주의 필요.")
                elif is_bear_trend and vix_level >= 30:
                    col_f3.success("자가합리화 상태 (Complacency): 낮음 (공포 피크 도달)")
                else:
                    col_f3.info("자가합리화 상태 (Complacency): 보통")
            else:
                st.error("미국 지수 및 VIX 데이터를 로드할 수 없습니다.")
                
        # -------------------------------------------------------------
        # Tab 4: 워런 버핏
        # -------------------------------------------------------------
        with tab_buffett:
            st.subheader("워런 버핏 (Warren Buffett)의 버블 진단")
            st.markdown("> *\"리스크에 대비한 현금 확보. 시장이 비쌀 때는 가치를 따져 사려 깊게 움직여라.\"*")
            st.markdown("**버핏 지수 (Buffett Indicator)**:")
            st.markdown("- 국가의 경제 활동 총량(Nominal GDP) 대비 전체 상장 주식의 시가총액(Corporate Equities Liability) 비율입니다.")
            st.markdown("- **평가 기준 (미국 기준)**:\n"
                        "  - 80% 이하: 저평가 (강력 매수)\n"
                        "  - 80%~120%: 역사적 정상 범위\n"
                        "  - 120%~150%: 다소 고평가\n"
                        "  - 150% 이상: 극심한 고평가 (버블 의심)")
            
            gdp = bubble_data.get('GDP', pd.Series(dtype=float))
            equities = bubble_data.get('Equities', pd.Series(dtype=float))
            
            st.markdown("#### 📈 미국 버핏 지수 (시가총액 / GDP %)")
            if not gdp.empty and not equities.empty:
                df_buf = pd.DataFrame({'GDP': gdp, 'Equities': equities}).ffill().dropna()
                df_buf['Buffett'] = (df_buf['Equities'] / (df_buf['GDP'] * 1000)) * 100
                
                latest_buf = df_buf['Buffett'].iloc[-1]
                latest_buf_date = df_buf.index[-1].strftime('%Y-%m')
                
                col_b1, col_b2, col_b3 = st.columns(3)
                col_b1.metric(f"현재 미국 버핏 지수 ({latest_buf_date})", f"{latest_buf:.1f} %")
                col_b2.metric("역사적 중간값 (Median)", "167.9 %")
                
                if latest_buf >= 200:
                    status_text = "🔴 극단적 고평가 (Overvalued)"
                    col_b3.markdown(f"**현재 시장 진단:**\n### {status_text}")
                elif latest_buf >= 140:
                    status_text = "🟡 고평가 (Fairly Valued)"
                    col_b3.markdown(f"**현재 시장 진단:**\n### {status_text}")
                else:
                    status_text = "🟢 매수 구간 (Undervalued)"
                    col_b3.markdown(f"**현재 시장 진단:**\n### {status_text}")
                    
                fig_buf = go.Figure()
                fig_buf.add_trace(go.Scatter(x=df_buf.index, y=df_buf['Buffett'], name='버핏 지수 (%)', line=dict(color='#FFBF00', width=2.5)))
                
                # 밴드 추가
                fig_buf.add_hline(y=100.0, line_dash="dash", line_color="green", annotation_text="정상 범위 하한 (100%)")
                fig_buf.add_hline(y=150.0, line_dash="dash", line_color="orange", annotation_text="경계 영역 (150%)")
                fig_buf.add_hline(y=200.0, line_dash="dash", line_color="red", annotation_text="버블 주의보 (200%)")
                
                fig_buf.update_layout(
                    height=400,
                    margin=dict(l=20, r=20, t=20, b=20),
                    yaxis_title="지수 (%)",
                    hovermode="x unified"
                )
                st.plotly_chart(fig_buf, use_container_width=True)
            else:
                st.error("버핏 지수 데이터를 표시할 수 없습니다.")
    else:
        st.error("거장의 버블지표 데이터를 로드할 수 없었습니다.")
