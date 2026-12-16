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
    for key, batch in groups.items():
        existing=[k for k,v in rows.items() if identity(v['data'])==key]
        refs=[str(r.get(OBD) or '').strip() for r in batch]
        if len(batch)>1 and (not all(refs) or len(set(refs))!=len(refs)):
            raise ValueError(f'분할 배송 식별 불가: {key}. 원본을 확인하세요.')
        for row,ref in zip(batch,refs):
            matches=[k for k in existing if ref and str(rows[k]['data'].get(OBD) or '').strip()==ref]
            if len(matches)>1: raise ValueError(f'중복 식별: {key}')
            if not matches and len(batch)==1 and len(existing)==1:
                candidate=existing[0]; prior=str(rows[candidate]['data'].get(OBD) or '').strip()
                if not ref or not prior: matches=[candidate]
            if not matches and existing and (not ref or any(not rows[k]['data'].get(OBD) for k in existing)):
                raise ValueError(f'분할 배송 변경 확인 필요: {key}')
            k=matches[0] if matches else json.dumps([*key,ref],ensure_ascii=False)
            if k in seen: raise ValueError(f'중복 주문: {key}')
            seen.add(k); prev=rows.get(k)
            value={'data':row,'review':False}
            counts['new' if prev is None else 'same' if prev==value else 'updated']+=1
            rows[k]=value
    if full:
        for k,v in rows.items():
            r=v['data']; status=str(r.get('라인 상태') or '')+str(r.get('전체 주문 상태') or '')
            if k not in seen and r.get('기준일자_str','')>=today and not r.get('실제 출고일') and '취소' not in status:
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
