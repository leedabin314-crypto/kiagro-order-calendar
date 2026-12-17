import json
import psycopg
from psycopg.types.json import Jsonb

KEYS = ['3M 주문 번호','주문 품목 번호','3M 제품 번호']
OBD = '납품서 (OBD#)'

def ref(row):
    v = str(row.get(OBD) or '').strip()
    if v.lower() in ('', 'nan', 'none', 'null', 'nat', '0', '0.0', '-'): return ''
    return v[:-2] if v.endswith('.0') and v[:-2].isdigit() else v

def identity(row):
    return tuple(str(row.get(k) or '').strip() for k in KEYS)

def merge(old, incoming, today, full, protected=()):
    rows = {k: dict(v) for k,v in old.items()}
    seen=set(); counts=dict(new=0,updated=0,same=0,missing=0)
    groups={}
    for row in incoming:
        key=identity(row)
        if not all(key): raise ValueError('주문번호, 품목번호, 제품번호가 비어 있습니다.')
        groups.setdefault(key,[]).append(row)
    blocked=set()
    counts['conflicts']=[]
    counts['candidates']=[]
    def signature(r):
        return tuple(str(r.get(c) or '') for c in ('최신 예상 배송일','최신 예상 출고일','출고 예정 수량 (PGI 전)','출고 수량 (PGI 완료)'))
    for key, batch in groups.items():
        # Exact duplicate source rows are ambiguous without a unique delivery reference.
        # Do not silently collapse potentially legitimate split shipments.
        existing=[k for k,v in rows.items() if identity(v['data'])==key]
        if key in protected and sorted(json.dumps(rows[k]['data'],sort_keys=True) for k in existing)!=sorted(json.dumps(r,sort_keys=True) for r in batch):
            blocked.update(existing); counts['conflicts'].append(' / '.join(key)); counts['candidates'].append([list(key),batch]); continue
        if len({json.dumps(r,sort_keys=True) for r in batch}) != len(batch):
            blocked.update(existing); counts['conflicts'].append(' / '.join(key)); counts['candidates'].append([list(key),batch]); continue
        available=set(existing); assigned={}
        # Match unique delivery references, then exact shipment signatures.
        for mode in ('exact','ref','signature','quantity'):
            def token(r):
                if mode=='exact': return json.dumps(r,sort_keys=True)
                if mode=='ref': return ref(r) or None
                if mode=='signature': return signature(r)
                return str(r.get('출고 예정 수량 (PGI 전)')) if r.get('출고 예정 수량 (PGI 전)') is not None else None
            for i,r in enumerate(batch):
                if i in assigned: continue
                t=token(r)
                if t is None: continue
                candidates=[k for k in available if token(rows[k]['data'])==t and (not ref(r) or not ref(rows[k]['data']) or ref(r)==ref(rows[k]['data']))]
                peers=[j for j,x in enumerate(batch) if j not in assigned and token(x)==t]
                if len(candidates)==len(peers)==1:
                    assigned[i]=candidates[0]; available.remove(candidates[0])
        remaining=[i for i in range(len(batch)) if i not in assigned]
        if len(batch)==len(existing)==1 and remaining and available:
            k=next(iter(available)); r=batch[remaining[0]]
            if not ref(r) or not ref(rows[k]['data']) or ref(r)==ref(rows[k]['data']):
                assigned[remaining.pop()]=k; available.remove(k)
        # Do not guess when old and new unreferenced shipments cannot be matched.
        if (remaining and available) or (available and any(not rows[k]['data'].get('실제 출고일') and '취소' not in str(rows[k]['data'].get('라인 상태')) for k in available)):
            blocked.update(existing); counts['conflicts'].append(' / '.join(key)); counts['candidates'].append([list(key),batch]); continue
        import uuid
        for i,row in enumerate(batch):
            k=assigned.get(i) or json.dumps([*key,ref(row),uuid.uuid4().hex],ensure_ascii=False)
            seen.add(k); prev=rows.get(k)
            value={'data':row,'review':False}
            counts['new' if prev is None else 'same' if prev==value else 'updated']+=1
            rows[k]=value
    if full:
        blocked.update(k for k,v in rows.items() if identity(v['data']) in protected)
        for k,v in rows.items():
            r=v['data']; status=str(r.get('라인 상태') or '')+str(r.get('전체 주문 상태') or '')
            if k not in seen and k not in blocked and r.get('기준일자_str','')>=today and not r.get('실제 출고일') and '취소' not in status:
                v['review']=True; counts['missing']+=1
    return rows,counts

def connect(dsn):
    return psycopg.connect(dsn, connect_timeout=10)

def setup(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS calendar_state (id integer PRIMARY KEY, orders jsonb NOT NULL, mapping jsonb NOT NULL)')
    conn.execute("INSERT INTO calendar_state VALUES (1,'{}','{}') ON CONFLICT DO NOTHING")
    conn.execute('CREATE TABLE IF NOT EXISTS calendar_history (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, created_at timestamptz DEFAULT now(), previous jsonb NOT NULL, summary jsonb NOT NULL)')

def read(conn, lock=False):
    return conn.execute('SELECT orders,mapping FROM calendar_state WHERE id=1'+(' FOR UPDATE' if lock else '')).fetchone()

def date_changes(previous, rows):
    from datetime import date
    result=[]
    for k in previous.keys() & rows.keys():
        a,b=previous[k]['data'],rows[k]['data']
        if identity(a)!=identity(b) or b.get('실제 출고일') or '취소' in str(b.get('라인 상태'))+str(b.get('전체 주문 상태')): continue
        try:
            old=date.fromisoformat(a['기준일자_str']); new=date.fromisoformat(b['기준일자_str'])
        except (ValueError,TypeError,KeyError): continue
        if old!=new: result.append(dict(old=str(old),new=str(new),days=(new-old).days,description=b.get('제품 설명'),qty=b.get('출고 예정 수량 (PGI 전)'),unit=b.get('단위 (UOM)'),order=b.get('3M 주문 번호')))
    return result

def recent_changes(conn):
    return conn.execute("SELECT created_at, summary->'date_changes' FROM calendar_history WHERE created_at > now()-interval '48 hours' AND summary ? 'date_changes' ORDER BY id DESC").fetchall()

def save(conn, rows, mapping, previous, summary):
    if 'new' in summary and 'updated' in summary:
        summary={**summary,'date_changes':date_changes(previous,rows)}
    conn.execute('INSERT INTO calendar_history(previous,summary) VALUES (%s,%s)',(Jsonb(previous),Jsonb(summary)))
    conn.execute('UPDATE calendar_state SET orders=%s,mapping=%s WHERE id=1',(Jsonb(rows),Jsonb(mapping)))


def review_setup(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS split_review (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, group_key jsonb NOT NULL, before_rows jsonb NOT NULL, candidate jsonb NOT NULL, status text NOT NULL DEFAULT 'pending', created_at timestamptz DEFAULT now(), after_rows jsonb, reason text, resolved_at timestamptz)")

def group_rows(rows,key):
    return {k:v for k,v in rows.items() if identity(v['data'])==tuple(key)}

def reviews(conn):
    return conn.execute('SELECT id,group_key,before_rows,candidate,status,created_at,after_rows,reason,resolved_at FROM split_review ORDER BY id DESC').fetchall()

def protected_keys(conn):
    return {tuple(r[0]) for r in conn.execute("SELECT DISTINCT group_key FROM split_review WHERE status IN ('pending','hold','applied','kept','restored')").fetchall()}

def record_candidates(conn,old,counts):
    for key,batch in counts.pop('candidates',[]):
        before=group_rows(old,key)
        if conn.execute("SELECT 1 FROM split_review WHERE group_key=%s AND candidate=%s AND before_rows=%s AND status IN ('pending','hold','kept')",(Jsonb(key),Jsonb(batch),Jsonb(before))).fetchone(): continue
        conn.execute("UPDATE split_review SET status='superseded' WHERE group_key=%s AND status IN ('pending','hold')",(Jsonb(key),))
        conn.execute('INSERT INTO split_review(group_key,before_rows,candidate) VALUES (%s,%s,%s)',(Jsonb(key),Jsonb(before),Jsonb(batch)))

def resolve(conn,rid,action,reason,edited=None):
    import uuid
    old,mapping=read(conn,True)
    r=conn.execute('SELECT group_key,before_rows,candidate,status,after_rows FROM split_review WHERE id=%s FOR UPDATE',(rid,)).fetchone()
    if not r: raise ValueError('확인 건이 없습니다.')
    key,before,batch,status,after=r
    current=group_rows(old,key)
    if action=='restore':
        if status!='applied' or current!=after: raise ValueError('이후 변경이 있어 복원할 수 없습니다.')
        replacement=before; target='restored'
    else:
        if status not in ('pending','hold') or current!=before: raise ValueError('일정이 변경되었습니다. 최신 엑셀을 다시 확인하세요.')
        if action=='hold': replacement=current; target='hold'
        elif action=='keep': replacement=current; target='kept'
        elif action=='apply':
            replacement={}; target='applied'
            for row in (edited if edited is not None else batch):
                if identity(row)!=tuple(key): raise ValueError('주문 식별자가 변경되었습니다.')
                replacement[json.dumps([*key,uuid.uuid4().hex],ensure_ascii=False)]={'data':row,'review':False}
        else: raise ValueError('잘못된 처리 방식')
    new={k:v for k,v in old.items() if k not in current}; new.update(replacement)
    save(conn,new,mapping,old,{'split_review':rid,'action':action,'reason':reason})
    conn.execute('UPDATE split_review SET status=%s,after_rows=%s,reason=%s,resolved_at=now() WHERE id=%s',(target,Jsonb(replacement),reason,rid))


def reset_schedule(conn, today, all_rows=False):
    old,mapping=read(conn,True)
    removed={k:v for k,v in old.items() if all_rows or not v['data'].get('기준일자_str') or v['data']['기준일자_str']>=today}
    if not removed: return 0
    keys={identity(v['data']) for v in removed.values()}
    # Save complete state and review status before any deletion, atomically.
    review_backup=conn.execute('SELECT to_jsonb(r) FROM split_review r').fetchall()
    save(conn,{k:v for k,v in old.items() if k not in removed},mapping,old,{'reset':True,'scope':'all' if all_rows else 'future','mapping_backup':mapping,'review_backup':[r[0] for r in review_backup]})
    for key in keys:
        conn.execute("UPDATE split_review SET status='superseded' WHERE group_key=%s AND status IN ('pending','hold','applied','kept','restored')",(Jsonb(list(key)),))
    return len(removed)
