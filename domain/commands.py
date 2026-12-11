"""Operating permissions and route names for the service."""
from domain import teaching_clips, gloss_queries, gloss_judgments, shadow_rankings, candidate_gates, timing_sheets

ALL = ('admin', 'operator', 'viewer')
TEAM = ('admin', 'operator')
ADMIN = ('admin',)

OPERATIONS = {
    'register-gloss-clip': (teaching_clips.register, TEAM),
    'revise-gloss-clip': (teaching_clips.revise, TEAM),
    'withdraw-gloss-clip': (teaching_clips.withdraw, ADMIN),
    'browse-gloss-clip': (teaching_clips.browse, ADMIN),
    'revisions-gloss-clip': (teaching_clips.revisions, ADMIN),
    'get-gloss-clip': (teaching_clips.current, ADMIN),
    'clip-location': (teaching_clips.evaluate, ALL),
    'register-gloss-query': (gloss_queries.register, TEAM),
    'revise-gloss-query': (gloss_queries.revise, TEAM),
    'withdraw-gloss-query': (gloss_queries.withdraw, ADMIN),
    'browse-gloss-query': (gloss_queries.browse, ALL),
    'revisions-gloss-query': (gloss_queries.revisions, TEAM),
    'get-gloss-query': (gloss_queries.current, ALL),
    'gloss-query-terms': (gloss_queries.evaluate, ALL),
    'register-gloss-label': (gloss_judgments.register, TEAM),
    'revise-gloss-label': (gloss_judgments.revise, TEAM),
    'withdraw-gloss-label': (gloss_judgments.withdraw, ADMIN),
    'browse-gloss-label': (gloss_judgments.browse, ALL),
    'revisions-gloss-label': (gloss_judgments.revisions, TEAM),
    'get-gloss-label': (gloss_judgments.current, ALL),
    'ready-dialect-labels': (gloss_judgments.evaluate, ALL),
    'register-shadow-request': (shadow_rankings.register, TEAM),
    'revise-shadow-request': (shadow_rankings.revise, TEAM),
    'withdraw-shadow-request': (shadow_rankings.withdraw, ADMIN),
    'browse-shadow-request': (shadow_rankings.browse, ALL),
    'revisions-shadow-request': (shadow_rankings.revisions, TEAM),
    'get-shadow-request': (shadow_rankings.current, ALL),
    'compare-shadow-query': (shadow_rankings.evaluate, TEAM),
    'register-release-gate': (candidate_gates.register, TEAM),
    'revise-release-gate': (candidate_gates.revise, TEAM),
    'withdraw-release-gate': (candidate_gates.withdraw, ADMIN),
    'browse-release-gate': (candidate_gates.browse, ALL),
    'revisions-release-gate': (candidate_gates.revisions, TEAM),
    'get-release-gate': (candidate_gates.current, ALL),
    'resolve-live-gloss': (candidate_gates.evaluate, ALL),
    'register-timing-sheet': (timing_sheets.register_sheet, TEAM),
    'revise-timing-sheet': (timing_sheets.revise_sheet, TEAM),
    'withdraw-timing-sheet': (timing_sheets.withdraw_timing_sheet, ADMIN),
    'browse-timing-sheet': (timing_sheets.browse_sheets, ALL),
    'revisions-timing-sheet': (timing_sheets.sheet_revisions, TEAM),
    'get-timing-sheet': (timing_sheets.current_sheet, ALL),
    'register-timing-segment': (timing_sheets.register_segment, TEAM),
    'revise-timing-segment': (timing_sheets.revise_segment, TEAM),
    'withdraw-timing-segment': (timing_sheets.withdraw_segment, ADMIN),
    'browse-timing-segment': (timing_sheets.browse_segments, ALL),
    'revisions-timing-segment': (timing_sheets.segment_revisions, TEAM),
    'get-timing-segment': (timing_sheets.current_segment, ALL),
    'attach-timing-alias': (timing_sheets.attach_alias, TEAM),
    'browse-timing-alias': (timing_sheets.list_aliases, ALL),
    'timing-sheet-assignment': (timing_sheets.assignment, ALL),
    # 交活需要幂等回执：同一 Idempotency-Key 重试只回放原结果，不新增已校工时。
    'submit-timing-result': (timing_sheets.submit_result, TEAM),
    'browse-timing-result': (timing_sheets.browse_results, ALL),
}

# Mutable evidence, revocations and revisions must be checked on every request.
# submit-timing-result is deliberately excluded: its service_replies replay is
# the lost-receipt retry path and its natural key guards the ledger itself.
NO_REPLAY = frozenset(name for name in OPERATIONS if name != 'submit-timing-result')
