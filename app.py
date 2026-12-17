import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from io import BytesIO
import json, hmac
from storage import connect, setup, read, save, merge, KEYS, review_setup, reviews, protected_keys, record_candidates, resolve, recent_changes, reset_schedule

# 페이지 설정
st.set_page_config(page_title="3M 입고 일정 캘린더 관리 시스템", layout="wide")


# 모바일 전용 레이아웃 (PC 레이아웃 유지)
st.html("""
<style>
.mobile-nav { display: none !important; }
.st-key-voice_panel, [data-testid="stElementContainer"]:has(.st-key-voice_panel), [data-testid="stElementContainer"]:has(.voice-launch) { position: fixed !important; width: 0 !important; height: 0 !important; min-height: 0 !important; margin: 0 !important; padding: 0 !important; overflow: visible !important; z-index: 1001; }
.voice-launch { position: fixed; top: 65px; right: 28px; width: 44px; height: 44px; display: grid; place-items: center; border-radius: 50%; background: #1769aa; color: white !important; text-decoration: none !important; font-size: 23px; z-index: 1002; }
@media (max-width: 767px) { .voice-launch { display: none !important; } }

#calendar-top, #today-schedule, #product-search { scroll-margin-top: 5rem; }
#product-search { scroll-margin-top: 4.5rem; }
@media (max-width: 767px) {
  .stMainBlockContainer { padding: 3.5rem 0.85rem 5.5rem !important; }
  .stMain h1 { font-size: 1.45rem !important; line-height: 1.4 !important; }
  .stMain h2 { font-size: 1.15rem !important; line-height: 1.4 !important; }
  .stMain h3 { font-size: 1.05rem !important; line-height: 1.4 !important; }
  .stMain [data-testid="stMarkdownContainer"] p { font-size: 0.88rem; line-height: 1.55; overflow-wrap: anywhere; word-break: keep-all; }
  .stMain [data-testid="stMarkdownContainer"] h1,
  .stMain [data-testid="stMarkdownContainer"] h2,
  .stMain [data-testid="stMarkdownContainer"] h3 { overflow-wrap: anywhere; word-break: keep-all; }
  .stMain [data-testid="stButton"] button,
  .stMain [data-testid="stDownloadButton"] button { min-height: 44px; width: 100%; white-space: normal; }
  .stMain [data-testid="stTabs"] [role="tablist"] { overflow-x: auto; gap: 0.4rem; }
  .stMain [data-testid="stTabs"] [role="tab"] { flex-shrink: 0; }
  .st-key-calendar_layout > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"],
  .st-key-calendar_controls > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; }
  .st-key-calendar_layout > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
  .st-key-calendar_controls > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex: 1 1 100% !important; width: 100% !important; min-width: 0 !important; }
  [class*="st-key-day_card_"] [data-testid="stHorizontalBlock"] { display: grid !important; grid-template-columns: minmax(0,1fr) auto; gap: 0.35rem 0.65rem !important; }
  [class*="st-key-day_card_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { width: 100% !important; min-width: 0 !important; }
  [class*="st-key-day_card_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) { grid-area: 1 / 1; }
  [class*="st-key-day_card_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { grid-area: 2 / 1 / 3 / 3; }
  [class*="st-key-day_card_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { grid-area: 1 / 2; text-align: right; }
  .mobile-nav { display: flex !important; position: fixed; left: 12px; right: 12px; bottom: calc(100px + env(safe-area-inset-bottom, 0px)); background: var(--background-color, white); border: 1px solid #9ca3af; border-radius: 14px; box-shadow: 0 3px 15px #0003; z-index: 999; padding: 5px; gap: 4px; }
  .mobile-nav a { flex: 1; min-width: 0; min-height: 48px; display: flex; flex-direction: column; align-items: center; justify-content: center; color: inherit !important; text-decoration: none !important; font-size: 10px; font-weight: 600; }
  .mobile-nav a span { font-size: 20px; line-height: 1.3; }
  .stMainBlockContainer { padding-bottom: 12rem !important; }
  [data-testid="stExpander"] summary { min-height: 44px; }

}
</style>
""")

title_slot = st.container()
st.markdown("사무실 직원 공유용 실무 대시보드 | 취소 건 빨간색 강조 및 오늘 기준 정렬")

# 세션 스테이트 초기화
if 'model_mapping' not in st.session_state:
    st.session_state.model_mapping = {}

if 'expand_days' not in st.session_state:
    st.session_state.expand_days = 0 

if 'show_past' not in st.session_state:
    st.session_state.show_past = False

# 사이드바 설정
st.sidebar.header("⚙️ 설정 및 공유 안내")
st.sidebar.info(
    "💡 **사무실 직원 공유 방법**\n"
    "1. Streamlit Cloud에 배포하면 사내 전용 웹 링크(URL)가 생성됩니다.\n"
    "2. 직원들은 링크로 접속해 최신 엑셀을 업로드하고 실시간으로 일정을 확인할 수 있습니다."
)

uploaded_file = st.sidebar.file_uploader("📁 원본 주문 엑셀 파일 업로드 (.xlsx)", type=["xlsx"])

# 대한민국 법정 공휴일 및 명칭 정의 (2026년 기준)
HOLIDAYS_2026_INFO = {
    "2026-01-01": "신정",
    "2026-02-16": "설날 연휴",
    "2026-02-17": "설날",
    "2026-02-18": "설날 연휴",
    "2026-03-01": "삼일절",
    "2026-03-02": "대체공휴일",
    "2026-05-05": "어린이날",
    "2026-05-24": "부처님오신날",
    "2026-05-25": "대체공휴일",
    "2026-06-06": "현충일",
    "2026-08-15": "광복절",
    "2026-08-17": "대체공휴일",
    "2026-09-24": "추석 연휴",
    "2026-09-25": "추석",
    "2026-09-26": "추석 연휴",
    "2026-10-03": "개천절",
    "2026-10-05": "대체공휴일",
    "2026-10-09": "한글날",
    "2026-12-25": "크리스마스"
}

base_date = datetime.now(ZoneInfo("Asia/Seoul")).replace(hour=0,minute=0,second=0,microsecond=0,tzinfo=None)
st.sidebar.caption(f"오늘 (한국 시간): {base_date:%Y-%m-%d}")
def read_last_excel_update(conn):
    # Only Excel import history, not model mapping or cancellation actions.
    return conn.execute("""SELECT created_at, summary FROM calendar_history
        WHERE summary ? 'new' AND summary ? 'updated' AND summary ? 'same'
        ORDER BY id DESC LIMIT 1""").fetchone()

def show_last_excel_update():
    if last_excel_update is None:
        st.caption("🕒 마지막 일정 업데이트: 저장 이력 없음")
    else:
        saved_at, summary = last_excel_update
        saved_at = saved_at.astimezone(ZoneInfo("Asia/Seoul"))
        st.caption(f"🕒 마지막 일정 업데이트: {saved_at:%Y-%m-%d %H:%M:%S} (한국 시간)")
        n = sum(r[4] in ("pending","hold") for r in review_items)
        if n: st.warning(f"분할 배송 확인 필요 {n}건 · 분할 배송 관리 탭에서 확인하세요.")
        elif summary.get("conflicts") and not review_items: st.warning("이전 충돌 상세가 없습니다. 마지막 엑셀을 다시 저장하세요.")

stage = "SECRETS"
try:
    dsn = st.secrets["DATABASE_URL"]
    admin_pin = str(st.secrets["ADMIN_PIN"])
    if not admin_pin or not isinstance(dsn, str) or not dsn.strip():
        raise ValueError("invalid settings")
    stage = "URI"
    from psycopg.conninfo import conninfo_to_dict
    params = conninfo_to_dict(dsn)
    if not all(params.get(k) for k in ("host", "user", "password", "dbname")):
        raise ValueError("missing connection parameters")
    stage = "CONNECT"
    with connect(dsn) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        stage = "SETUP"
        setup(conn)
        review_setup(conn)
        stage = "READ"
        orders, mapping = read(conn)
        last_excel_update = read_last_excel_update(conn)
        review_items = reviews(conn)
        change_items = recent_changes(conn)
        stage = "COMMIT"
except Exception as exc:
    # Never print exception text, DSN, credentials or traceback.
    import logging
    msg = str(exc).lower()
    code = getattr(exc, "sqlstate", None)
    if code == "28P01" or "password authentication failed" in msg:
        reason = "AUTH_PASSWORD"
    elif "tenant or user not found" in msg:
        reason = "POOLER_USER"
    elif "could not translate host" in msg or "name or service not known" in msg:
        reason = "DNS"
    elif "ssl" in msg or "certificate" in msg:
        reason = "SSL"
    elif "timeout" in msg or "timed out" in msg:
        reason = "TIMEOUT"
    elif code == "42501" or "permission denied" in msg:
        reason = "PERMISSION"
    elif "connection refused" in msg or "network is unreachable" in msg:
        reason = "NETWORK"
    else:
        reason = "OTHER"
    logging.getLogger("calendar").warning("DB_DIAG stage=%s reason=%s", stage, reason)
    st.error("영구 데이터베이스 연결 설정을 확인하세요. 기존 데이터는 변경하지 않았습니다.")
    st.info(f"진단 코드: {stage} / {reason}")
    st.stop()
st.session_state.model_mapping = mapping
pin = st.sidebar.text_input("관리자 PIN", type="password")
admin = hmac.compare_digest(pin.encode(), admin_pin.encode())
full = st.sidebar.checkbox("전체 주문 현황 파일입니다", value=False)
def determine_target_date(row):
    h_req = pd.to_datetime(row.get('헤더 납품요청일'), errors='coerce')
    latest_del = pd.to_datetime(row.get('최신 예상 배송일'), errors='coerce')
    obd = row.get('납품서 (OBD#)')
    confirmed = pd.notna(obd) and str(obd).strip().lower() not in ('', 'nan', 'none', 'null', 'nat', '0', '0.0', '-')
    if confirmed and pd.notna(latest_del):
        return latest_del
    if pd.isna(h_req):
        return latest_del
    if pd.isna(latest_del):
        return h_req
    return max(h_req, latest_del)

if st.sidebar.button("엑셀 변경사항 저장", disabled=not admin or uploaded_file is None):
    try:
        incoming = pd.read_excel(uploaded_file, dtype={k:str for k in KEYS + ['납품서 (OBD#)']})
        incoming.columns = incoming.columns.str.strip()
        required = KEYS + ['제품 설명','실제 출고일','헤더 납품요청일','최신 예상 배송일','출고 예정 수량 (PGI 전)','단위 (UOM)','납품처 이름','고객 이름','라인 상태']
        if any(k not in incoming for k in required) or incoming.empty: raise ValueError("필수 열 누락 또는 빈 파일")
        incoming.columns = incoming.columns.str.strip()
        dates = pd.to_datetime(incoming.apply(determine_target_date, axis=1), errors='coerce')
        incoming['기준일자_str'] = dates.dt.strftime('%Y-%m-%d')
        if incoming['기준일자_str'].isna().any(): raise ValueError("예정일 누락 행을 확인하세요.")
        records = json.loads(incoming.to_json(orient='records',date_format='iso',force_ascii=False))
        with connect(dsn) as conn:
            old, mapping = read(conn,True)
            new_orders, counts = merge(old,records,base_date.strftime('%Y-%m-%d'),full,protected_keys(conn))
            record_candidates(conn,old,counts)
            save(conn,new_orders,mapping,old,counts)
            new_update = read_last_excel_update(conn)
            review_items = reviews(conn)
            change_items = recent_changes(conn)
        orders = new_orders
        last_excel_update = new_update
        st.sidebar.success(f"신규 {counts['new']} / 수정 {counts['updated']} / 유지 {counts['same']} / 확인 {counts['missing']}")
        if counts.get("conflicts"):
            st.sidebar.warning("분할 배송 변경 확인 필요 (기존 기록 유지): " + "; ".join(counts["conflicts"]))
    except ValueError as e: st.sidebar.error(str(e))
    except Exception: st.sidebar.error("저장 실패: 데이터베이스 또는 파일 형식을 확인하세요.")
if admin:
    with st.sidebar.expander("⚠️ 일정 초기화 (관리자 전용)"):
        scope = st.radio("초기화 범위", ["오늘 및 미래 일정", "전체 일정"], key="reset_scope")
        st.warning("선택 범위의 주문을 삭제합니다. 제품명 매핑은 유지되며 기존 상태는 DB 이력에 백업됩니다. 초기화 후 최신 엑셀을 저장하세요.")
        confirm = st.text_input("확인 문구: 일정 초기화", key="reset_confirm")
        if st.button("일정 초기화 실행", disabled=confirm != "일정 초기화", key="reset_execute"):
            try:
                with connect(dsn) as conn:
                    n = reset_schedule(conn, base_date.strftime('%Y-%m-%d'), scope == "전체 일정")
                st.session_state['reset_notice'] = f"{n}건 초기화 완료. 최신 엑셀을 저장하세요."
                st.rerun()
            except Exception:
                st.error("초기화 실패: 데이터베이스를 확인하세요.")
    if 'reset_notice' in st.session_state:
        st.sidebar.success(st.session_state.pop('reset_notice'))
    pending={k:v for k,v in orders.items() if v.get('review')}
    if pending:
        st.sidebar.warning(f"누락 주문 확인 {len(pending)}건")
        choice=st.sidebar.selectbox("확인할 주문",list(pending),format_func=lambda k: str(pending[k]['data'].get('3M 주문 번호'))+' / '+str(pending[k]['data'].get('제품 설명')))
        if st.sidebar.button("선택 주문 취소 확정"):
            with connect(dsn) as conn:
                old,mapping=read(conn,True)
                if old.get(choice,{}).get('review'):
                    import copy
                    orders=copy.deepcopy(old)
                    orders[choice]['data']['라인 상태']='관리자 확인 취소'
                    orders[choice]['review']=False
                    save(conn,orders,mapping,old,{'cancelled':choice})
            st.rerun()
def export_excel(frame):
    out=BytesIO()
    frame.to_excel(out,index=False)
    return out.getvalue()

from change_ui import render_changes
with title_slot:
    change_count = render_changes(st, change_items, mapping)
    st.title("📦 3M 입고 일정 캘린더 자동 생성기")

if orders:
    df = pd.DataFrame([{**v['data'], '_review': bool(v.get('review'))} for v in orders.values()])
    
    def extract_short_model(desc):
        if not isinstance(desc, str):
            return "기타"
        if desc in st.session_state.model_mapping:
            return st.session_state.model_mapping[desc]
        parts = desc.split(',')
        main_part = parts[0].replace("3M™", "").replace("3M", "").strip()
        return main_part

    df['단축모델명'] = df['제품 설명'].apply(extract_short_model)
    
    # Use the saved date so display and change history agree; re-upload applies new rules.
    df['기준일자'] = pd.to_datetime(df.get('기준일자_str', df.apply(determine_target_date, axis=1)), errors='coerce')
    
    df_filtered = df[(df['실제 출고일'].isna()) | (df['기준일자'] < base_date)].copy()
    df_filtered = df_filtered.dropna(subset=['기준일자'])
    df_filtered['기준일자_str'] = df_filtered['기준일자'].dt.strftime('%Y-%m-%d')

    from pathlib import Path
    import streamlit.components.v1 as components
    import math
    voice_rows = []
    for _, r in df_filtered.iterrows():
        try:
            qty = float(r['출고 예정 수량 (PGI 전)'])
            if not math.isfinite(qty): qty = None
        except (ValueError, TypeError): qty = None
        voice_rows.append(dict(model=str(r['단축모델명']), code=str(r.get('3M 제품 번호','')), date=str(r['기준일자_str']), qty=qty, unit=str(r['단위 (UOM)']), cancel=('취소' in str(r.get('라인 상태','')) or '취소' in str(r.get('전체 주문 상태',''))), review=bool(r.get('_review',False))))
    updated = '마지막 일정 업데이트: 저장 이력 없음' if last_excel_update is None else '마지막 일정 업데이트: '+last_excel_update[0].astimezone(ZoneInfo('Asia/Seoul')).strftime('%Y년 %m월 %d일 %H시 %M분')+' 한국 시간'
    payload = json.dumps(dict(rows=voice_rows,today=base_date.strftime('%Y-%m-%d'),updated=updated), ensure_ascii=True).replace('<', '\\u003c')
    with st.container(key='voice_panel'):
        components.html(Path(__file__).with_name('voice.html').read_text(encoding='utf-8').replace('__DATA__',payload), height=0, scrolling=True)

    tab1, tab2, tab3, tab4 = st.tabs(["📅 입고 캘린더 메인", "🏷️ 모델명 매핑 관리", "📋 파싱된 원본 데이터", f"⚠️ 분할 배송 관리 ({sum(r[4] in ('pending','hold') for r in review_items)})"])
    
    with tab1:
        with st.container(key="calendar_layout"):
            col_left, col_right = st.columns([7, 3])
        
        with col_left:
            st.subheader("🗓️ 입고 일정 캘린더 (오늘 기준 정렬)", anchor="calendar-top")
            

            
            with st.container(key="calendar_controls"):
                c_b1, c_b2, c_b3 = st.columns([2, 2, 2])
            with c_b1:
                past_btn_label = "📂 과거 이력 숨기기" if st.session_state.show_past else "📁 과거 이력 펼쳐보기 (최근 7일)"
                if st.button(past_btn_label):
                    st.session_state.show_past = not st.session_state.show_past
                    st.rerun()
            with c_b2:
                if st.button("➕ 이후 일정 10일 더 펼치기"):
                    st.session_state.expand_days += 1
                    st.rerun()
            with c_b3:
                if st.session_state.expand_days > 0 or st.session_state.show_past:
                    if st.button("🔄 기본 보기로 초기화"):
                        st.session_state.expand_days = 0
                        st.session_state.show_past = False
                        st.rerun()

            weekdays_kr = {'Mon': '월', 'Tue': '화', 'Wed': '수', 'Thu': '목', 'Fri': '금', 'Sat': '토', 'Sun': '일'}
            
            past_date_list = []
            if st.session_state.show_past:
                past_date_list = [base_date - timedelta(days=i) for i in range(7, 0, -1)]
            
            future_days_range = 10 + (st.session_state.expand_days * 10)
            future_date_list = [base_date + timedelta(days=i) for i in range(future_days_range)]
            
            display_date_list = past_date_list + future_date_list

            st.markdown("---")
            
            def render_date_card(d):
                d_str = d.strftime('%Y-%m-%d')
                w_eng = d.strftime('%a')
                w_kr = weekdays_kr.get(w_eng, w_eng)
                
                is_sat = (w_eng == 'Sat')
                is_sun = (w_eng == 'Sun')
                holiday_name = HOLIDAYS_2026_INFO.get(d_str, None)
                
                date_title = f"**{d.strftime('%m/%d')} ({w_kr})**"
                if d_str == base_date.strftime('%Y-%m-%d'):
                    date_title = f"⭐ **{d.strftime('%m/%d')} ({w_kr}) [오늘]**"
                    
                if is_sun or holiday_name:
                    h_text = f" ({holiday_name})" if holiday_name else ""
                    date_title = f":red[**{d.strftime('%m/%d')} ({w_kr}){h_text}**]"
                    if d_str == base_date.strftime('%Y-%m-%d'):
                        date_title = f":red[⭐ **{d.strftime('%m/%d')} ({w_kr}) [오늘]{h_text}**]"
                elif is_sat:
                    date_title = f":blue[**{d.strftime('%m/%d')} ({w_kr})**]"
                    if d_str == base_date.strftime('%Y-%m-%d'):
                        date_title = f":blue[⭐ **{d.strftime('%m/%d')} ({w_kr}) [오늘]**]"
                
                day_items = df_filtered[df_filtered['기준일자_str'] == d_str]
                
                today = d == base_date
                if today:
                    st.html('<div id="today-schedule"></div>')
                    show_last_excel_update()
                label = f"{d:%m/%d} ({w_kr}) · {len(day_items)}건"
                label = ("🔵 오늘 · " if today else "🟢 " if d > base_date else "⚪ ") + label
                if holiday_name:
                    label += f" · {holiday_name}"
                with st.expander(label, expanded=True):
                    if day_items.empty:
                        st.caption("입고 예정 없음")
                    for _, row in day_items.sort_values('단축모델명').iterrows():
                        cancelled = '취소' in str(row.get('라인 상태','')) or '취소' in str(row.get('전체 주문 상태',''))
                        status = ':red[**취소**]' if cancelled else ':orange[**확인 필요**]' if row.get('_review') else ':blue[**오늘**]' if today else '' if d > base_date else '과거 일정'
                        prefix = f"{status} · " if status else ""
                        st.markdown(f"{prefix}**{row['단축모델명']}** / {row['출고 예정 수량 (PGI 전)']} {row['단위 (UOM)']}")

            if st.session_state.show_past and past_date_list:
                st.markdown("### 📂 [과거 이력 내역]")
                for d in past_date_list:
                    render_date_card(d)
                st.markdown("---")
                st.markdown("### 📅 [오늘 및 향후 입고 일정]")

            for d in future_date_list:
                render_date_card(d)

            def extend_calendar():
                st.session_state.expand_days += 1

            st.button("➕ 이후 일정 10일 더 펼치기", key="calendar_more_bottom", on_click=extend_calendar, use_container_width=True)
            
            st.markdown("---")
            st.subheader("📌 범위 외 잔여 및 익월 입고 예정 일정")
            max_future_date = future_date_list[-1]
            future_items = df_filtered[df_filtered['기준일자'] > max_future_date]
            if not future_items.empty:
                summary_future = future_items[['기준일자_str', '단축모델명', '출고 예정 수량 (PGI 전)', '단위 (UOM)', '납품처 이름']].copy()
                summary_future.columns = ['예정일자', '단축모델명', '수량', '단위', '납품처']
                st.dataframe(summary_future, use_container_width=True)
            else:
                st.info("현재 표시된 기간 이후의 추가 입고 예정 건이 없습니다.")

            st.markdown("---")
            st.download_button(
                label="📥 현재 정리된 캘린더/일정표 엑셀로 다운로드",
                data=export_excel(df_filtered.drop(columns=['_review'], errors='ignore')),
                file_name="입고일정표_정리완료.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        with col_right:
            st.subheader("🔍 제품별 입고 일정 검색", anchor="product-search")
            st.html('''<nav class="mobile-nav" aria-label="빠른 이동"><a href="#today-schedule"><span aria-hidden="true">📅</span>오늘 일정</a><a href="#product-search"><span aria-hidden="true">🔍</span>제품 검색</a><a href="#voice-assistant"><span aria-hidden="true">🎙</span>음성 비서</a><label class="change-mobile-launch" for="change-popup-toggle"><span aria-hidden="true">📆</span>일정 변동</label><a href="#calendar-top"><span aria-hidden="true">↑</span>맨 위로</a></nav>''')
            st.markdown("<p style='font-size: 13px; color: #666;'>특정 제품의 예정된 입고 일정을 전부 조회합니다. (지난 일정 제외)</p>", unsafe_allow_html=True)
            
            query = st.text_input("통합 검색", placeholder="제품명, 제품 번호, 주문 번호, 납품처")
            search_frame = df_filtered[df_filtered['기준일자'] >= base_date].copy()
            if query.strip():
                fields = ['단축모델명','제품 설명','3M 제품 번호','3M 주문 번호','납품처 이름','고객 이름']
                haystack = search_frame.reindex(columns=fields).fillna('').astype(str).agg(' '.join, axis=1)
                search_frame = search_frame[haystack.str.contains(query.strip(), case=False, regex=False)]
            unique_models = sorted(search_frame['단축모델명'].dropna().unique().tolist())
            selected_model = st.selectbox("조회할 제품 선택", options=["-- 전체 제품 선택 --"] + unique_models)
            
            if selected_model != "-- 전체 제품 선택 --" or query.strip():
                today_str = base_date.strftime('%Y-%m-%d')
                product_schedules = search_frame if selected_model == '-- 전체 제품 선택 --' else search_frame[search_frame['단축모델명'] == selected_model]
                product_schedules = product_schedules.sort_values(by='기준일자')
                
                st.markdown(f"**📦 [{selected_model}] 입고 예정 내역 ({len(product_schedules)}건)**")
                
                if not product_schedules.empty:
                    for _, prow in product_schedules.iterrows():
                        p_date = prow['기준일자_str']
                        p_qty = prow['출고 예정 수량 (PGI 전)']
                        p_uom = prow['단위 (UOM)']
                        p_client = prow['납품처 이름']
                        
                        line_status = str(prow.get('라인 상태', ''))
                        total_status = str(prow.get('전체 주문 상태', ''))
                        is_cancelled = ('취소' in line_status) or ('취소' in total_status)
                        
                        if is_cancelled:
                            st.info(f"📅 **{p_date} · {prow['단축모델명']}**\n\n- 수량: :red[**[취소됨] {p_qty} {p_uom}**]\n- 납품처: {p_client}")
                        else:
                            st.info(f"📅 **{p_date} · {prow['단축모델명']}**\n\n- 수량: **{p_qty} {p_uom}**\n- 납품처: {p_client}")
                else:
                    st.warning("해당 제품의 향후 입고 예정 일정이 없습니다.")
            else:
                st.info("위에서 제품을 선택하시면 예정된 모든 입고 일정이 이 곳에 표시됩니다.")

            with st.expander("📱 스마트폰 홈 화면에 추가하는 방법"):
                st.markdown("**안드로이드:** Chrome에서 앱 주소를 열고 ⋮ 메뉴 → 홈 화면에 추가.\n\n**아이폰:** Safari에서 앱 주소를 열고 공유 버튼 → 홈 화면에 추가.\n\n카카오톡 내부 브라우저에서는 먼저 외부 브라우저로 열어 주세요.")

    with tab2:
        st.subheader("🏷️ 단축 모델명 매핑 관리 (직접 수정)")
        unique_descs = df['제품 설명'].dropna().unique()
        mapping_data = []
        for desc in unique_descs:
            current_short = st.session_state.model_mapping.get(desc, extract_short_model(desc))
            mapping_data.append({"제품 설명": desc, "지정된 단축 모델명": current_short})
            
        map_df = pd.DataFrame(mapping_data)
        edited_df = st.data_editor(map_df, key="model_editor", num_rows="dynamic", use_container_width=True)
        
        if st.button("💾 매핑 변경사항 저장", disabled=not admin):
            new_mapping = {}
            for _, row in edited_df.iterrows():
                new_mapping[row['제품 설명']] = row['지정된 단축 모델명']
            with connect(dsn) as conn:
                old, previous_mapping = read(conn,True)
                save(conn,old,new_mapping,old,{"previous_mapping":previous_mapping})
            st.rerun()

    with tab3:
        st.subheader("📋 파싱된 전체 주문 데이터")
        st.dataframe(df_filtered[['고객 이름', '납품처 이름', '3M 주문 번호', '단축모델명', '출고 예정 수량 (PGI 전)', '단위 (UOM)', '헤더 납품요청일', '최신 예상 배송일', '기준일자_str', '라인 상태']], use_container_width=True)

    with tab4:
        st.subheader("분할 배송 확인 관리")
        if not admin:
            st.info("관리자 PIN을 입력하면 상세 비교 및 처리가 가능합니다.")
        else:
            from review_ui import render_reviews
            render_reviews(st, pd, dsn, review_items, export_excel)

else:
    st.warning("⚠️ 좌측 사이드바에서 원본 엑셀 파일을 업로드해 주세요.")