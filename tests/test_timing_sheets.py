"""校时单：别号解析、唯一归属、4ms 查单、勘误延长与交活幂等。"""
import time

from domain import timing_sheets
from runtime.dispatch import invoke
from runtime.errors import BusinessError
from runtime.storage import connect
from tests.setup_case import Scenario


class TimingSheetTests(Scenario):
    def setUp(self):
        super().setUp()
        # 同版原片上的手形段（0-4s）与口形段（2-6s），挂进北区词的一张单。
        # 码号与 fixtures/day.json 的演示数据错开，避免与种子目录互相影响。
        self.sheet = 'TS-CASE'
        self.hand = 'SEG-CASE-HAND'
        self.mouth = 'SEG-CASE-MOUTH'
        self.call('register-timing-sheet', {
            'code': self.sheet, 'query': 'Q-N', 'asset': 'north-word-master.mp4',
            'edition': 7, 'title': '北区课堂常用词校时单',
        })
        self.call('register-timing-segment', {
            'code': self.hand, 'sheet': self.sheet, 'kind': 'hand',
            'start_ms': 0, 'stop_ms': 4000, 'teacher': '手形老师',
        })
        self.call('register-timing-segment', {
            'code': self.mouth, 'sheet': self.sheet, 'kind': 'mouth',
            'start_ms': 2000, 'stop_ms': 6000, 'teacher': '口形老师',
        })
        self.aliases = [f'CASE-HAND-ALIAS-{index}' for index in range(1, 10)]

    def attach_all_aliases(self):
        for alias in self.aliases:
            self.call('attach-timing-alias', {'alias': alias, 'segment': self.hand})

    def test_aliases_resolve_to_the_full_six_seconds(self):
        self.attach_all_aliases()
        # 手形段挂了九个别号：从任何入口检索，覆盖范围始终是原片头六秒，最后两秒不丢。
        for code in (self.hand, self.mouth, self.sheet, *self.aliases):
            answer = self.call('timing-sheet-assignment', {'code': code}, 'viewer')
            self.assertEqual(answer['coverage_span'], [0, 6000])
            self.assertEqual(answer['sheet'], self.sheet)
            if code == self.mouth:
                self.assertEqual(answer['canonical_segment'], self.mouth)
            elif code == self.sheet:
                self.assertIsNone(answer['canonical_segment'])
            else:
                self.assertEqual(answer['canonical_segment'], self.hand)
            self.assertEqual(len(answer['teachers']), 2)

    def test_every_millisecond_has_exactly_one_owner(self):
        answer = self.call('timing-sheet-assignment', {'code': self.sheet}, 'viewer')
        by_kind = {item['kind']: item for item in answer['teachers']}
        # 手形老师从起手对到收手；口形老师接手其后到收尾，重叠两秒只归一个人。
        self.assertEqual(by_kind['hand']['owned_span'], [0, 4000])
        self.assertEqual(by_kind['mouth']['owned_span'], [4000, 6000])
        # 但每位老师的视图都能看全自己形段的整段素材。
        self.assertEqual(by_kind['hand']['view_span'], [0, 4000])
        self.assertEqual(by_kind['mouth']['view_span'], [2000, 6000])
        owned = sorted(item['owned_span'] for item in answer['teachers'])
        self.assertEqual(owned, [[0, 4000], [4000, 6000]])

    def test_repeated_alias_attachment_is_stable(self):
        alias = self.aliases[0]
        self.call('attach-timing-alias', {'alias': alias, 'segment': self.hand})
        again = self.call('attach-timing-alias', {'alias': alias, 'segment': self.hand})
        self.assertEqual(again['status'], 'already_attached')
        with self.assertRaises(BusinessError) as raised:
            self.call('attach-timing-alias', {'alias': alias, 'segment': self.mouth})
        self.assertEqual(raised.exception.code, 'duplicate_alias')
        self.assertEqual(
            len(self.call('browse-timing-alias', {'segment': self.hand})['aliases']), 1)

    def test_forty_lookups_after_nine_aliases_meet_four_ms_budget(self):
        self.attach_all_aliases()
        entries = [self.hand, self.mouth, *self.aliases]
        durations = []
        with connect(self.path) as conn:
            for _ in range(40):
                code = entries[len(durations) % len(entries)]
                begin = time.perf_counter()
                timing_sheets.assignment(conn, {'code': code}, 'viewer')
                durations.append((time.perf_counter() - begin) * 1000.0)
        under_budget = sum(duration < 4.0 for duration in durations)
        self.assertGreaterEqual(under_budget, 38)
        ordered = sorted(durations)
        self.assertLess(ordered[37], 4.0)  # 第 95 百分位（38/40）也在 4ms 内

    def test_hand_in_and_ownership_driven_pending_work(self):
        hand = self.call('submit-timing-result', {
            'code': 'WORK-CASE-HAND', 'segment': self.hand, 'teacher': '手形老师',
            'start_ms': 0, 'stop_ms': 4000, 'work_ms': 4000,
        }, 'operator')
        self.assertEqual(hand['status'], 'result_recorded')
        mouth = self.call('submit-timing-result', {
            'code': 'WORK-CASE-MOUTH', 'segment': self.mouth, 'teacher': '口形老师',
            'start_ms': 4000, 'stop_ms': 6000, 'work_ms': 2000,
        }, 'operator')
        self.assertEqual(mouth['status'], 'result_recorded')
        answer = self.call('timing-sheet-assignment', {'code': self.sheet}, 'viewer')
        for teacher in answer['teachers']:
            self.assertEqual(teacher['pending_spans'], [])
        # 不能把别人负责的时间轴记到自己名下。
        self.rejected('submit-timing-result', {
            'code': 'WORK-CASE-THEFT', 'segment': self.mouth, 'teacher': '手形老师',
            'start_ms': 4000, 'stop_ms': 5000, 'work_ms': 1000,
        }, 'wrong_teacher', 'operator')
        self.rejected('submit-timing-result', {
            'code': 'WORK-CASE-OUT', 'segment': self.mouth, 'teacher': '口形老师',
            'start_ms': 2000, 'stop_ms': 3000, 'work_ms': 1000,
        }, 'outside_ownership', 'operator')

    def test_erratum_extends_mouth_but_keeps_original_six_seconds_attributed(self):
        self.call('submit-timing-result', {
            'code': 'WORK-CASE-HAND', 'segment': self.hand, 'teacher': '手形老师',
            'start_ms': 0, 'stop_ms': 4000, 'work_ms': 4000,
        }, 'operator')
        self.call('submit-timing-result', {
            'code': 'WORK-CASE-MOUTH', 'segment': self.mouth, 'teacher': '口形老师',
            'start_ms': 4000, 'stop_ms': 6000, 'work_ms': 2000,
        }, 'operator')
        # 晚到的勘误：口形段收尾从第 6 秒改到第 7 秒。
        revised = self.call('revise-timing-segment', {
            'code': self.mouth, 'if_revision': 1, 'sheet': self.sheet, 'kind': 'mouth',
            'start_ms': 2000, 'stop_ms': 7000, 'teacher': '口形老师',
        })
        self.assertEqual(revised['revision'], 2)
        answer = self.call('timing-sheet-assignment', {'code': self.sheet}, 'viewer')
        by_kind = {item['kind']: item for item in answer['teachers']}
        self.assertEqual(answer['coverage_span'], [0, 7000])
        self.assertEqual(by_kind['hand']['owned_span'], [0, 4000])
        self.assertEqual(by_kind['hand']['pending_spans'], [])
        # 头六秒仍记在原作者名下，多出的一秒是口形老师的待校段。
        self.assertEqual(by_kind['mouth']['owned_span'], [4000, 7000])
        self.assertEqual(by_kind['mouth']['completed_spans'], [[4000, 6000]])
        self.assertEqual(by_kind['mouth']['pending_spans'], [[6000, 7000]])
        ledger = self.call('browse-timing-result', {'sheet': self.sheet})['items']
        self.assertEqual([(row['teacher'], row['start_ms'], row['stop_ms']) for row in ledger],
                         [('手形老师', 0, 4000), ('口形老师', 4000, 6000)])

    def test_lost_receipt_retry_does_not_add_work_hours(self):
        payload = {
            'code': 'WORK-CASE-MOUTH', 'segment': self.mouth, 'teacher': '口形老师',
            'start_ms': 4000, 'stop_ms': 6000, 'work_ms': 2000,
        }
        first = invoke('submit-timing-result', payload, 'operator', self.path, request_key='receipt-7')
        self.assertEqual(first['status'], 'result_recorded')
        # 回执丢失，同一单号同一幂等键重试：逐字回放首次回执，不进领域层、不写审计。
        replay = invoke('submit-timing-result', payload, 'operator', self.path, request_key='receipt-7')
        self.assertEqual(replay, first)
        self.assertEqual(self._event_count('submit-timing-result'), 1)
        # 换了幂等键但同一段时间轴再交，台账自然键仍拦住重复工时。
        domain_replay = invoke('submit-timing-result', payload, 'operator', self.path, request_key='receipt-8')
        self.assertEqual(domain_replay['status'], 'result_replayed')
        self.assertEqual(domain_replay['code'], 'WORK-CASE-MOUTH')
        ledger = self.call('browse-timing-result', {'sheet': self.sheet})['items']
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]['work_ms'], 2000)
        self.assertEqual(sum(row['work_ms'] for row in ledger), 2000)

    def test_idempotency_key_rejects_a_different_body(self):
        payload = {
            'code': 'WORK-CASE-MOUTH', 'segment': self.mouth, 'teacher': '口形老师',
            'start_ms': 4000, 'stop_ms': 6000, 'work_ms': 2000,
        }
        invoke('submit-timing-result', payload, 'operator', self.path, request_key='receipt-9')
        with self.assertRaises(BusinessError) as raised:
            invoke('submit-timing-result', {**payload, 'work_ms': 1999}, 'operator',
                   self.path, request_key='receipt-9')
        self.assertEqual(raised.exception.code, 'business_rule')
        self.assertEqual(len(self.call('browse-timing-result', {'sheet': self.sheet})['items']), 1)

    def test_other_commands_still_refuse_replay_keys(self):
        # 非交活命令即使带幂等键也按普通请求处理，service_replies 不留回执。
        answer = invoke('timing-sheet-assignment', {'code': self.sheet}, 'viewer',
                        self.path, request_key='ignored-on-read')
        self.assertEqual(answer['status'], 'timing_assignment')
        with connect(self.path) as conn:
            self.assertEqual(
                conn.execute('SELECT count(*) FROM service_replies').fetchone()[0], 0)
        # 权限判断仍在最前面，带键也不能越权。
        with self.assertRaises(BusinessError) as raised:
            invoke('register-timing-sheet', {
                'code': 'TS-CASE-AGAIN', 'query': 'Q-N', 'asset': 'a.mp4', 'edition': 1, 'title': 'x',
            }, 'viewer', self.path, request_key='blocked')
        self.assertEqual(raised.exception.code, 'forbidden')

    def test_unknown_alias_is_rejected(self):
        self.rejected('timing-sheet-assignment', {'code': 'NO-SUCH-ALIAS'}, 'unknown_reference', 'viewer')

    def test_withdrawn_sheet_and_revision_guard(self):
        self.call('withdraw-timing-sheet', {'code': self.sheet, 'if_revision': 1})
        self.rejected('timing-sheet-assignment', {'code': self.sheet}, 'withdrawn_reference', 'viewer')
        self.rejected('revise-timing-segment', {
            'code': self.hand, 'if_revision': 1, 'sheet': self.sheet, 'kind': 'hand',
            'start_ms': 0, 'stop_ms': 4000, 'teacher': '手形老师',
        }, 'withdrawn_reference')

    def _event_count(self, operation):
        with connect(self.path) as conn:
            return conn.execute(
                'SELECT count(*) FROM service_events WHERE operation=?', (operation,)).fetchone()[0]
