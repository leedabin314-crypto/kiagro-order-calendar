from html import escape
from datetime import timedelta
from zoneinfo import ZoneInfo

def render_changes(st, batches, mapping):
    items=[]
    for at, batch in batches:
        for r in batch or []:
            d=str(r.get('description') or '기타'); model=mapping.get(d,d.split(',')[0].replace('3M™','').replace('3M','').strip())
            items.append((at,r,model))
    def card(at,r,model):
        e=lambda v:escape(str(v))
        color='#b91c1c' if r['days']>0 else '#15803d'
        status=('지연 +' if r['days']>0 else '단축 ')+str(r['days'])+'일'
        return f'<article class="change-card" data-expires="{int((at+timedelta(hours=48)).timestamp())}"><b>{e(r["old"])} → {e(r["new"])}</b> <strong style="color:{color}">{status}</strong><br>{e(model)} · {e(r.get("qty"))} {e(r.get("unit"))}<small>주문 {e(r.get("order"))} · {at.astimezone(ZoneInfo("Asia/Seoul")):%m/%d %H:%M} 반영</small></article>'
    cards=''.join(card(*i) for i in items)
    # Native HTML disclosure and CSS-only ticker; no iframe or external script.
    preview=''.join('<span>'+escape(f'{r["old"][5:]} → {r["new"][5:]} · '+('지연' if r['days']>0 else '단축')+f' {abs(r["days"])}일 · {m} · {r.get("qty")} {r.get("unit")}')+'</span>' for _,r,m in items)
    st.html('''<style>
    .change-wrap {margin:0; font-size:13px} .change-wrap summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:12px;overflow:hidden;border:1px solid #94a3b8;border-radius:8px;padding:8px} .change-track{overflow:hidden;flex:1;white-space:nowrap} .change-track-inner{display:inline-flex;gap:48px;animation:change-scroll 35s linear infinite} .change-wrap:hover .change-track-inner,.change-wrap:focus-within .change-track-inner{animation-play-state:paused} @keyframes change-scroll{from{transform:translateX(0)}to{transform:translateX(-50%)}} .change-card{padding:12px;border-bottom:1px solid #94a3b8} .change-card small{display:block;opacity:.75} .change-list{max-height:65vh;overflow:auto} .change-wrap:target{scroll-margin-top:4rem} @media(min-width:768px){.change-wrap.empty{display:none}} @media(max-width:767px){.change-track{display:none}.change-wrap:not(:target):not([open]){display:none}.change-wrap:target{display:block}} @media(prefers-reduced-motion:reduce){.change-track-inner{animation:none}}
    </style>'''+f'<details id="schedule-changes" class="change-wrap {"empty" if not items else ""}"><summary>📆 일정 변동 {len(items)}건 <div class="change-track"><div class="change-track-inner">{preview}{preview}</div></div> 상세 보기</summary><div class="change-list">{cards or "최근 48시간 내 일정 변동이 없습니다."}</div></details>')
    # Mobile overlay is controlled by a native checkbox, without navigation or rerun.
    st.html('''<style>
    #change-popup-toggle {position:fixed;width:1px;height:1px;opacity:0;pointer-events:none;}
    .change-mobile-overlay {display:none;}
    @media(max-width:767px){
      .change-wrap {display:none !important;}
      body:has(#change-popup-toggle:checked) .change-mobile-overlay {display:flex;}
      .change-mobile-overlay {position:fixed;inset:0;z-index:2147483000;background:rgba(0,0,0,.48);align-items:center;justify-content:center;padding:16px;box-sizing:border-box;}
      .change-mobile-panel {position:relative;display:flex;flex-direction:column;width:100%;max-width:520px;max-height:85vh;max-height:85dvh;background:var(--background-color,#fff);color:var(--text-color,#262730);border-radius:16px;padding:16px;box-shadow:0 8px 32px #0005;box-sizing:border-box;}
      .change-mobile-header {display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;}
      .change-mobile-close {display:flex;align-items:center;justify-content:center;min-height:44px;padding:0 14px;border:1px solid #94a3b8;border-radius:8px;cursor:pointer;}
      .change-mobile-panel .change-list {min-height:0;max-height:none;overflow-y:auto;overscroll-behavior:contain;overflow-wrap:anywhere;}
      .change-mobile-panel .change-card {font-size:14px;}
      .change-mobile-backdrop {position:absolute;inset:0;}
      body:has(#change-popup-toggle:checked) [data-testid="stMain"] {overflow:hidden !important;}
      .mobile-nav label.change-mobile-launch {flex:1;min-width:0;min-height:48px;display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:10px;font-weight:600;cursor:pointer;}
      .mobile-nav label.change-mobile-launch span {font-size:20px;line-height:1.3;}
      body:has(#change-popup-toggle:focus-visible) .change-mobile-launch {outline:2px solid #1769aa;}
    }
    </style>'''+f'<input type="checkbox" id="change-popup-toggle" aria-label="일정 변동 팝업 열기 또는 닫기"><div class="change-mobile-overlay"><label for="change-popup-toggle" class="change-mobile-backdrop" aria-label="팝업 닫기"></label><section class="change-mobile-panel" role="dialog" aria-label="최근 입고 일정 변동"><div class="change-mobile-header"><b>📆 일정 변동 {len(items)}건</b><label for="change-popup-toggle" class="change-mobile-close">✕ 닫기</label></div><small>최근 48시간 이내 변경 내역</small><div class="change-list">{cards or "최근 48시간 내 일정 변동이 없습니다."}</div></section></div>')
    return len(items)
