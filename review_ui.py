from storage import connect, resolve
from decimal import Decimal
from datetime import date
import json
Q='출고 예정 수량 (PGI 전)'; U='단위 (UOM)'; D='기준일자_str'
def totals(rows):
    result={}
    for r in rows:
        u=str(r.get(U) or ''); result[u]=result.get(u,Decimal(0))+Decimal(str(r.get(Q) or 0))
    return result

def render_reviews(st,pd,dsn,items,export):
    pending=[r for r in items if r[4] in ('pending','hold')]
    st.caption(f'미처리 {len(pending)}건 / 전체 {len(items)}건')
    q=st.text_input('주문 번호 또는 제품명 검색',key='split_search')
    mode=st.selectbox('조회 범위',['미처리','전체','처리 완료'])
    labels={'pending':'확인 필요','hold':'보류','applied':'적용','kept':'기존 유지','restored':'복원','superseded':'새 후보로 대체'}
    st.download_button('확인 및 처리 이력 Excel',export(pd.DataFrame([{'번호':r[0],'주문': ' / '.join(r[1]),'상태':labels[r[4]],'등록':str(r[5]),'처리':str(r[8]),'사유':r[7],'기존':json.dumps(r[2],ensure_ascii=False),'신규':json.dumps(r[3],ensure_ascii=False),'처리 후':json.dumps(r[6],ensure_ascii=False)} for r in items])),file_name='split_review.xlsx')
    selected=[]
    for rid,key,before,batch,status,created,after,reason,resolved in items:
        if mode=='미처리' and status not in ('pending','hold'): continue
        if mode=='처리 완료' and status in ('pending','hold'): continue
        if q.casefold() not in json.dumps([key,batch],ensure_ascii=False).casefold(): continue
        previous=[v['data'] for v in before.values()]
        with st.expander(f"#{rid} · {' / '.join(key)} · {labels[status]}"):
            cols=[D,Q,U,'제품 설명','납품서 (OBD#)','실제 출고일','라인 상태']
            st.write('기존 일정'); st.dataframe(pd.DataFrame(previous).reindex(columns=cols))
            st.write('신규 일정'); st.dataframe(pd.DataFrame(batch).reindex(columns=cols))
            try:
                equal=totals(previous)==totals(batch); st.write('기존 합계',str(totals(previous))); st.write('신규 합계',str(totals(batch)))
                st.info('수량 일치: 분할 및 출고 상태 확인 후 적용 검토' if equal else '수량 차이: 부분 출고, 취소 또는 수량 변경 확인')
            except Exception: equal=False; st.warning('수량 확인 필요')
            if reason: st.caption('처리 사유: '+reason)
            if status not in ('pending','hold','applied'): continue
            if status in ('pending','hold') and equal and st.checkbox('검토 완료 · 일괄 적용 선택',key=f'batch{rid}'): selected.append(rid)
            action=st.selectbox('처리 방식', ['복원'] if status=='applied' else ['신규 적용','기존 유지','보류','직접 수정'],key=f'action{rid}')
            note=st.text_input('처리 사유',key=f'note{rid}')
            edited=None
            if action=='직접 수정':
                table=st.data_editor(pd.DataFrame(batch).reindex(columns=[D,Q]),key=f'edit{rid}')
                edited=[dict(r) for r in batch]
                try:
                    for i,r in enumerate(edited):
                        d=date.fromisoformat(str(table.iloc[i][D])).isoformat(); qty=Decimal(str(table.iloc[i][Q])); assert qty.is_finite() and qty>=0
                        r[D]=d; r['최신 예상 배송일']=d; r[Q]=float(qty)
                except Exception: edited=None
            if st.button('처리 확정',key=f'confirm{rid}',disabled=not note.strip() or (action=='직접 수정' and edited is None)):
                try:
                    with connect(dsn) as conn: resolve(conn,rid,{'복원':'restore','신규 적용':'apply','기존 유지':'keep','보류':'hold','직접 수정':'apply'}[action],note,edited)
                except Exception: st.error('처리 실패: 최신 일정과 충돌하거나 저장 오류가 발생했습니다.')
                else: st.rerun()
    if selected:
        note=st.text_input('일괄 처리 사유')
        if st.button(f'선택 {len(selected)}건 일괄 적용',disabled=not note.strip()):
            try:
                with connect(dsn) as conn:
                    for rid in selected: resolve(conn,rid,'apply',note)
            except Exception: st.error('일괄 처리 실패: 전체 변경을 취소했습니다.')
            else: st.rerun()
