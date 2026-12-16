import json
import psycopg
from psycopg.types.json import Jsonb

KEYS = ['3M 주문 번호','주문 품목 번호','3M 제품 번호']
OBD = '납품서 (OBD#)'

def identity(row):
    return tuple(str(row.get(k) or '').strip() for k in KEYS)

def merge(old, incoming, today, full):
    rows = {k: dict(v) for k,v in old.items()}
    seen=set(); counts=dict(new=0,updated=0,same=0,missing=0)
    groups={}
    for row in incoming:
        key=identity(row)
        if not all(key): raise ValueError('주문번호, 품목번호, 제품번호가 비어 있습니다.')
        groups.setdefault(key,[]).append(row)
    blocked=set()
    counts['conflicts']=[]
    def ref(r): return str(r.get(OBD) or '').strip()
    def signature(r):
        return tuple(str(r.get(c) or '') for c in ('최신 예상 배송일','최신 예상 출고일','출고 예정 수량 (PGI 전)','출고 수량 (PGI 완료)'))
    for key, batch in groups.items():
        existing=[k for k,v in rows.items() if identity(v['data'])==key]
        available=set(existing); assigned={}
        # Match unique delivery references, then exact shipment signatures.
        for mode in ('ref','signature','quantity'):
            def token(r):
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
        if remaining and available and any(not ref(batch[i]) or any(not ref(rows[k]['data']) for k in available) for i in remaining):
            blocked.update(existing); counts['conflicts'].append(' / '.join(key)); continue
        import uuid
        for i,row in enumerate(batch):
            k=assigned.get(i) or json.dumps([*key,ref(row),uuid.uuid4().hex],ensure_ascii=False)
            seen.add(k); prev=rows.get(k)
            value={'data':row,'review':False}
            counts['new' if prev is None else 'same' if prev==value else 'updated']+=1
            rows[k]=value
    if full:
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

def save(conn, rows, mapping, previous, summary):
    conn.execute('INSERT INTO calendar_history(previous,summary) VALUES (%s,%s)',(Jsonb(previous),Jsonb(summary)))
    conn.execute('UPDATE calendar_state SET orders=%s,mapping=%s WHERE id=1',(Jsonb(rows),Jsonb(mapping)))
