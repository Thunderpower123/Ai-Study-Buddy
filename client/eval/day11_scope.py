"""Measured Day 11 scoped, whole-file, and citation checks against the eval namespace."""
import asyncio
from eval.common import EVAL_DIR, RESULTS_DIR, SESSION_ID, read_json, write_json
from eval.score import contains
from rag.long_context import choose_scope_rows, fetch_scope_rows
from rag.vector_store import search_vectors
from llm.openai_client import get_embedding


async def main():
    gold = read_json(EVAL_DIR / 'gold_set.json')
    rows_by_doc = {}
    for key in gold['docs']:
        rows_by_doc[key] = await fetch_scope_rows(SESSION_ID, [f'eval-{key}'], 'eval', None)
    ppt_rows = rows_by_doc['ppt']
    ppt_content = [row for row in ppt_rows if row.get('chunkType') != 'summary']
    ppt_selected = choose_scope_rows(ppt_rows)
    dbms_rows = rows_by_doc['dbms']
    dbms_selected = choose_scope_rows(dbms_rows)
    mach_rows = rows_by_doc['mach']
    mach_selected = choose_scope_rows(mach_rows)
    keys = sorted({row['chapterKey'] for row in dbms_rows if row.get('chapterKey')})
    chapter = keys[0] if keys else None
    chapter_rows = await fetch_scope_rows(SESSION_ID, ['eval-dbms'], 'eval', chapter) if chapter else []
    forbidden = await fetch_scope_rows(SESSION_ID, ['eval-dbms'], 'wrong-owner', None)
    vector = await get_embedding(gold['items'][0]['q'])
    scoped_hits = await search_vectors(SESSION_ID, vector, top_k=8, score_threshold=-1,
                                       owner='eval', source_keys=['eval-dbms'])
    citation_total = citation_matched = 0
    for item in gold['items']:
        key = item.get('doc')
        if not key:
            continue
        for expected_page, snippet in item.get('evidence', []):
            if not isinstance(expected_page, int):
                continue
            matches = [row for row in rows_by_doc[key] if row.get('chunkType') != 'summary'
                       and contains(row.get('text', ''), snippet)]
            if not matches:
                continue
            citation_total += 1
            citation_matched += any(row.get('pageStart') == expected_page for row in matches)
    report = {
        'ppt_content_chunks': len(ppt_content), 'ppt_whole_selected': len(ppt_selected or []),
        'ppt_whole_complete': len(ppt_selected or []) == len(ppt_content),
        'dbms_content_chunks': sum(row.get('chunkType') != 'summary' for row in dbms_rows),
        'dbms_selected': len(dbms_selected or []),
        'dbms_selection_types': sorted({row.get('summaryLevel', 'content') for row in dbms_selected or []}),
        'mach_content_chunks': sum(row.get('chunkType') != 'summary' for row in mach_rows),
        'mach_selected': len(mach_selected or []),
        'mach_selection_types': sorted({row.get('summaryLevel', 'content') for row in mach_selected or []}),
        'chapter_key': chapter, 'chapter_rows': len(chapter_rows),
        'chapter_filter_valid': bool(chapter_rows) and all(row.get('chapterKey') == chapter for row in chapter_rows),
        'wrong_owner_rows': len(forbidden),
        'scoped_hits': len(scoped_hits),
        'scoped_filter_valid': bool(scoped_hits) and all(row.get('sourceKey') == 'eval-dbms' for row in scoped_hits),
        'citation_gold_with_indexed_evidence': citation_total,
        'citation_page_matches': citation_matched,
    }
    write_json(RESULTS_DIR / 'day11-scope.json', report)
    print(report)
    assert report['ppt_whole_complete']
    assert report['dbms_selection_types'] == ['content']
    assert report['mach_selection_types'] == ['section']
    assert report['chapter_filter_valid']
    assert report['wrong_owner_rows'] == 0
    assert report['scoped_filter_valid']
    assert citation_total > 0 and citation_matched == citation_total

if __name__ == '__main__':
    asyncio.run(main())
