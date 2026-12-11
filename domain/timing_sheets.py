"""同版原片的校时单：分段归属、片号别号解析与追加式校时台账。

手形段与口形段排在同一张单上。每个时间点有且只有一名负责老师：按起手顺序
切分重叠区，先开始的分段一直负责到自己收手，后开始的分段接手之后的时间轴。
老师查单时既能看到自己形段的完整视图，也能看到自己实际负责的归属区间。
"""
import json

from runtime.errors import BusinessError
from runtime.records import expect, pick, read, require, rows


SHEET_FIELDS = ('query', 'asset', 'edition', 'title')
SEGMENT_FIELDS = ('kind', 'start_ms', 'stop_ms', 'teacher')
SHEET_TABLE = 'timing_sheets'
SEGMENT_TABLE = 'timing_segments'
ALIAS_TABLE = 'timing_aliases'
RESULT_TABLE = 'timing_results'


# ---------------------------------------------------------------------------
# 通用修订台账（与其他领域模块保持同一套乐观并发约定）
# ---------------------------------------------------------------------------

def _remember(conn, table, code, role, action):
    item = require(conn, table, code)
    snapshot = json.dumps(item, ensure_ascii=False, sort_keys=True)
    conn.execute(
        f"INSERT INTO {table}_revisions(code, revision, actor_role, action, snapshot) VALUES (?,?,?,?,?)",
        (code, item['revision'], role, action, snapshot),
    )
    return item


def _checked_revision(conn, table, body):
    code = read(body, 'code', 'code')
    previous = require(conn, table, code, live=True)
    expected = read(body, 'if_revision', 'int:1:1000000000')
    if expected != previous['revision']:
        raise BusinessError('Revision moved, refresh before changing this record', code='stale_revision')
    return previous


def _withdraw(conn, table, body, role):
    expect(body, ('code', 'if_revision'))
    previous = _checked_revision(conn, table, body)
    conn.execute(
        f'UPDATE {table} SET withdrawn=1, revision=revision+1 WHERE code=?',
        (previous['code'],),
    )
    return _remember(conn, table, previous['code'], role, 'withdrawn')


# ---------------------------------------------------------------------------
# 校时单
# ---------------------------------------------------------------------------

def sheet_values(conn, body):
    values = {
        'query': read(body, 'query', 'code'),
        'asset': read(body, 'asset', 'code'),
        'edition': read(body, 'edition', 'int:1:1000'),
        'title': read(body, 'title', 'text'),
    }
    require(conn, 'gloss_queries', values['query'], live=True)
    return values


def register_sheet(conn, body, role):
    code = read(body, 'code', 'code')
    expect(body, ('code', *SHEET_FIELDS))
    if pick(conn, SHEET_TABLE, code):
        raise BusinessError('Existing code has its own revision history', code='duplicate_code')
    values = sheet_values(conn, body)
    conn.execute(
        'INSERT INTO timing_sheets(code, query, asset, edition, title) VALUES (?, ?, ?, ?, ?)',
        (code, *(values[name] for name in SHEET_FIELDS)),
    )
    return _remember(conn, SHEET_TABLE, code, role, 'registered')


def revise_sheet(conn, body, role):
    expect(body, ('code', 'if_revision', *SHEET_FIELDS))
    previous = _checked_revision(conn, SHEET_TABLE, body)
    values = sheet_values(conn, {**previous, **body})
    if all(previous[name] == values[name] for name in SHEET_FIELDS):
        return previous
    conn.execute(
        'UPDATE timing_sheets SET query=?, asset=?, edition=?, title=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in SHEET_FIELDS), previous['code']),
    )
    return _remember(conn, SHEET_TABLE, previous['code'], role, 'revised')


def withdraw_sheet(conn, body, role):
    return _withdraw(conn, SHEET_TABLE, body, role)


def withdraw_timing_sheet(conn, body, role):
    return withdraw_sheet(conn, body, role)


def current_sheet(conn, body, role):
    return require(conn, SHEET_TABLE, read(body, 'code', 'code'))


def sheet_revisions(conn, body, role):
    item = current_sheet(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM timing_sheets_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def browse_sheets(conn, body, role):
    limit = read(body, 'limit', 'int:1:100', default=30)
    cursor = read(body, 'after', 'code', default=None)
    where = ['withdrawn=0']
    values = []
    if cursor is not None:
        where.append('code > ?')
        values.append(cursor)
    if 'query' in body:
        where.append('query=?')
        values.append(read(body, 'query', 'code'))
    expect(body, ('limit', 'after', 'query'))
    where_sql = ' AND '.join(where)
    matches = rows(conn, f'SELECT * FROM timing_sheets WHERE {where_sql} ORDER BY code LIMIT ?', (*values, limit + 1))
    return {'items': matches[:limit], 'next': matches[limit-1]['code'] if len(matches) > limit else None}


# ---------------------------------------------------------------------------
# 形段（手形/口形）
# ---------------------------------------------------------------------------

def segment_values(conn, sheet, body):
    values = {
        'kind': read(body, 'kind', 'choice:hand:mouth'),
        'start_ms': read(body, 'start_ms', 'int:0:10000000'),
        'stop_ms': read(body, 'stop_ms', 'int:1:10000000'),
        'teacher': read(body, 'teacher', 'text'),
    }
    if values['stop_ms'] <= values['start_ms']:
        raise BusinessError('A timing segment must end after it starts', code='invalid_field')
    return values


def register_segment(conn, body, role):
    code = read(body, 'code', 'code')
    expect(body, ('code', 'sheet', *SEGMENT_FIELDS))
    if pick(conn, SEGMENT_TABLE, code):
        raise BusinessError('Existing code has its own revision history', code='duplicate_code')
    sheet = require(conn, SHEET_TABLE, read(body, 'sheet', 'code'), live=True)
    values = segment_values(conn, sheet, body)
    duplicate = conn.execute(
        'SELECT 1 FROM timing_segments WHERE sheet=? AND kind=? AND withdrawn=0',
        (sheet['code'], values['kind']),
    ).fetchone()
    if duplicate:
        raise BusinessError('This sheet already carries a live segment of that kind', code='duplicate_segment')
    conn.execute(
        'INSERT INTO timing_segments(code, sheet, kind, start_ms, stop_ms, teacher) VALUES (?, ?, ?, ?, ?, ?)',
        (code, sheet['code'], *(values[name] for name in SEGMENT_FIELDS)),
    )
    return _remember(conn, SEGMENT_TABLE, code, role, 'registered')


def revise_segment(conn, body, role):
    expect(body, ('code', 'if_revision', 'sheet', *SEGMENT_FIELDS))
    previous = _checked_revision(conn, SEGMENT_TABLE, body)
    sheet = require(conn, SHEET_TABLE, previous['sheet'], live=True)
    values = segment_values(conn, sheet, {**previous, **body})
    if values['kind'] != previous['kind']:
        raise BusinessError('A segment keeps its hand/mouth kind across revisions', code='invalid_field')
    if all(previous[name] == values[name] for name in SEGMENT_FIELDS):
        return previous
    conn.execute(
        'UPDATE timing_segments SET kind=?, start_ms=?, stop_ms=?, teacher=?, revision=revision+1 WHERE code=?',
        (*(values[name] for name in SEGMENT_FIELDS), previous['code']),
    )
    return _remember(conn, SEGMENT_TABLE, previous['code'], role, 'revised')


def withdraw_segment(conn, body, role):
    return _withdraw(conn, SEGMENT_TABLE, body, role)


def withdraw_timing_segment(conn, body, role):
    return withdraw_segment(conn, body, role)


def current_segment(conn, body, role):
    return require(conn, SEGMENT_TABLE, read(body, 'code', 'code'))


def segment_revisions(conn, body, role):
    item = current_segment(conn, body, role)
    records = rows(conn, """SELECT revision, actor_role, action, recorded_at, snapshot
        FROM timing_segments_revisions WHERE code=? ORDER BY revision DESC""", (item['code'],))
    for row in records:
        row['snapshot'] = json.loads(row['snapshot'])
    return {'code': item['code'], 'revisions': records}


def browse_segments(conn, body, role):
    sheet = require(conn, SHEET_TABLE, read(body, 'sheet', 'code'), live=True)
    return {'items': rows(conn,
        'SELECT * FROM timing_segments WHERE sheet=? AND withdrawn=0 ORDER BY start_ms, code', (sheet['code'],))}


# ---------------------------------------------------------------------------
# 片号别号：别号只负责解析到规范片号，绝不参与去重截断
# ---------------------------------------------------------------------------

def attach_alias(conn, body, role):
    alias = read(body, 'alias', 'code')
    segment = require(conn, SEGMENT_TABLE, read(body, 'segment', 'code'), live=True)
    expect(body, ('alias', 'segment'))
    existing = conn.execute('SELECT segment FROM timing_aliases WHERE alias=?', (alias,)).fetchone()
    if existing is not None:
        if existing['segment'] != segment['code']:
            raise BusinessError('Alias already points at another canonical segment', code='duplicate_alias')
        return {'alias': alias, 'segment': segment['code'], 'sheet': segment['sheet'], 'status': 'already_attached'}
    conn.execute(
        'INSERT INTO timing_aliases(alias, segment, sheet) VALUES (?, ?, ?)',
        (alias, segment['code'], segment['sheet']),
    )
    return {'alias': alias, 'segment': segment['code'], 'sheet': segment['sheet'], 'status': 'attached'}


def list_aliases(conn, body, role):
    segment = require(conn, SEGMENT_TABLE, read(body, 'segment', 'code'), live=True)
    return {'segment': segment['code'],
            'aliases': [row['alias'] for row in rows(conn,
                'SELECT alias FROM timing_aliases WHERE segment=? ORDER BY alias', (segment['code'],))]}


def resolve_sheet(conn, code):
    """单号、规范片号或别号三种入口都返回同一张完整的单。"""
    sheet = pick(conn, SHEET_TABLE, code)
    if sheet is not None:
        if sheet['withdrawn']:
            raise BusinessError(f'Withdrawn {SHEET_TABLE} reference {code}', code='withdrawn_reference')
        return sheet['code'], None
    segment = pick(conn, SEGMENT_TABLE, code)
    if segment is not None:
        if segment['withdrawn']:
            raise BusinessError(f'Withdrawn {SEGMENT_TABLE} reference {code}', code='withdrawn_reference')
        return segment['sheet'], segment['code']
    alias = conn.execute('SELECT * FROM timing_aliases WHERE alias=?', (code,)).fetchone()
    if alias is None:
        raise BusinessError(f'Unknown timing sheet, segment or alias {code}', 404, code='unknown_reference')
    return alias['sheet'], alias['segment']


# ---------------------------------------------------------------------------
# 归属切分与查单
# ---------------------------------------------------------------------------

def _ownership(segments):
    """按起手顺序切时间轴：重叠区归先开始者，后开始者接手其后的所有点。

    每一段先得到自己的完整形段视图；归属区间则从“上一段收手处”（不早于
    本段起手）切到本段收手处。各归属区间互不重叠且无缝覆盖从最早起到最晚
    止的整条时间轴——每一处有且只有一个人负责。
    """
    ordered = sorted(segments, key=lambda item: (item['start_ms'], item['code']))
    owned, cursor = {}, None
    for segment in ordered:
        begin = max(segment['start_ms'], cursor if cursor is not None else segment['start_ms'])
        end = segment['stop_ms']
        if begin < end:
            owned[segment['code']] = [begin, end]
        cursor = max(cursor if cursor is not None else begin, end)
    return owned


def _completed_ranges(conn, sheet_code, teacher):
    rows_ = rows(conn, """SELECT start_ms, stop_ms FROM timing_results
        WHERE sheet=? AND teacher=? ORDER BY start_ms, stop_ms""", (sheet_code, teacher))
    merged = []
    for row in rows_:
        start, stop = row['start_ms'], row['stop_ms']
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], stop)
        else:
            merged.append([start, stop])
    return merged


def _remaining(owned_range, completed):
    """从归属区间里扣掉已校时间轴，返回仍待校的子区间列表。"""
    if not owned_range:
        return []
    pending = [list(owned_range)]
    for done_start, done_stop in completed:
        next_pending = []
        for start, stop in pending:
            if done_stop <= start or done_start >= stop:
                next_pending.append([start, stop])
            else:
                if start < done_start:
                    next_pending.append([start, done_start])
                if done_stop < stop:
                    next_pending.append([done_stop, stop])
        pending = next_pending
    return pending


def assignment(conn, body, role):
    code = read(body, 'code', 'code')
    sheet_code, canonical = resolve_sheet(conn, code)
    sheet = require(conn, SHEET_TABLE, sheet_code, live=True)
    segments = rows(conn,
        'SELECT * FROM timing_segments WHERE sheet=? AND withdrawn=0 ORDER BY start_ms, code', (sheet_code,))
    if not segments:
        raise BusinessError('This timing sheet has no live segments', code='empty_sheet')
    owned = _ownership(segments)
    teachers = []
    for segment in segments:
        completed = _completed_ranges(conn, sheet_code, segment['teacher'])
        owned_range = owned.get(segment['code'])
        teachers.append({
            'teacher': segment['teacher'],
            'kind': segment['kind'],
            'segment': segment['code'],
            'view_span': [segment['start_ms'], segment['stop_ms']],
            'owned_span': owned_range,
            'completed_spans': completed,
            'pending_spans': _remaining(owned_range, completed),
        })
    cover_start = min(item['start_ms'] for item in segments)
    cover_stop = max(item['stop_ms'] for item in segments)
    return {
        'status': 'timing_assignment',
        'sheet': sheet_code,
        'queried_as': code,
        'canonical_segment': canonical,
        'asset': sheet['asset'],
        'edition': sheet['edition'],
        'coverage_span': [cover_start, cover_stop],
        'teachers': teachers,
    }


# ---------------------------------------------------------------------------
# 追加式校时台账与幂等提交
# ---------------------------------------------------------------------------

def submit_result(conn, body, role):
    segment = require(conn, SEGMENT_TABLE, read(body, 'segment', 'code'), live=True)
    sheet = require(conn, SHEET_TABLE, segment['sheet'], live=True)
    teacher = read(body, 'teacher', 'text')
    start_ms = read(body, 'start_ms', 'int:0:10000000')
    stop_ms = read(body, 'stop_ms', 'int:1:10000000')
    work_ms = read(body, 'work_ms', 'int:1:100000000')
    expect(body, ('code', 'segment', 'teacher', 'start_ms', 'stop_ms', 'work_ms'))
    if stop_ms <= start_ms:
        raise BusinessError('A timed result must cover a positive span', code='invalid_field')
    if teacher != segment['teacher']:
        raise BusinessError('Only the teacher owning this segment may hand in its timing', code='wrong_teacher')
    segments = rows(conn,
        'SELECT * FROM timing_segments WHERE sheet=? AND withdrawn=0 ORDER BY start_ms, code', (sheet['code'],))
    owned = _ownership(segments).get(segment['code'])
    if owned is None or start_ms < owned[0] or stop_ms > owned[1]:
        raise BusinessError('Handed-in span sits outside this teacher-owned timing range', code='outside_ownership')
    duplicate = conn.execute(
        'SELECT * FROM timing_results WHERE sheet=? AND teacher=? AND start_ms=? AND stop_ms=?',
        (sheet['code'], teacher, start_ms, stop_ms),
    ).fetchone()
    if duplicate is not None:
        # 交活回执丢失后的重试：原记录保持不动，不新增已校工时。
        return _result_payload(dict(duplicate), replayed=True)
    code = read(body, 'code', 'code')
    if pick(conn, RESULT_TABLE, code):
        raise BusinessError('Existing code has its own revision history', code='duplicate_code')
    conn.execute(
        'INSERT INTO timing_results(code, sheet, segment, teacher, start_ms, stop_ms, work_ms) VALUES (?, ?, ?, ?, ?, ?, ?)',
        (code, sheet['code'], segment['code'], teacher, start_ms, stop_ms, work_ms),
    )
    return _result_payload(dict(require(conn, RESULT_TABLE, code)), replayed=False)


def _result_payload(row, *, replayed):
    return {
        'status': 'result_replayed' if replayed else 'result_recorded',
        'code': row['code'],
        'sheet': row['sheet'],
        'segment': row['segment'],
        'teacher': row['teacher'],
        'span': [row['start_ms'], row['stop_ms']],
        'work_ms': row['work_ms'],
    }


def browse_results(conn, body, role):
    sheet = require(conn, SHEET_TABLE, read(body, 'sheet', 'code'), live=True)
    return {'sheet': sheet['code'], 'items': rows(conn,
        'SELECT code, segment, teacher, start_ms, stop_ms, work_ms, recorded_at '
        'FROM timing_results WHERE sheet=? ORDER BY start_ms, code', (sheet['code'],))}
