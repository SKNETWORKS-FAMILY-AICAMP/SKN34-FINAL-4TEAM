"""한국어 회차 근거 조립과 동일 답변의 짝 통계."""
import re

from app.novelbrain.service import _paragraphs
from metrics import sign_test, wilson_interval

SPATIAL_TYPES = ('past-absence', 'past-presence')


def assemble_passage(event, judgments, files):
    prefix = f'manuscript:hp-{event:03d}-'
    refs = {ref for ref, correct in judgments.items() if correct is True and ref.startswith(prefix)}
    if not refs:
        return None
    matches = [path for path, _, _, _, episode in files if episode == event]
    if len(matches) != 1:
        raise ValueError('event_chapter_not_unique')
    body = matches[0].read_text(encoding='utf-8')
    spans, start = [], 0
    for separator in re.finditer(r'\n\s*\n', body):
        spans.append((start, separator.start()))
        start = separator.end()
    spans.append((start, len(body)))
    chosen, found, cursor = [], set(), 0
    for index, chunk in enumerate(_paragraphs(body)):
        start = body.find(chunk, cursor)
        if start < 0:
            raise ValueError('manuscript_chunk_not_found')
        end, cursor = start + len(chunk), start + len(chunk)
        ref = f'{prefix}{index:05d}'
        if ref in refs:
            found.add(ref)
            chosen.append((start, end))
    if found != refs:
        raise ValueError('gold_manuscript_ref_not_found')
    paragraphs = [body[start:end].strip() for start, end in spans
                  if body[start:end].strip() and any(start < b and a < end for a, b in chosen)]
    return '\n\n'.join(paragraphs) or None


def replace_temporal_label(kind, label, event, passage):
    if kind == 'future' or passage is None:
        return label
    match = re.search(r'(?m)^Moment \([^\n]*\): ', label)
    if not match:
        raise ValueError('temporal_moment_not_found')
    answer = re.search(r'(?m)^Answer:', label[match.end():])
    end = match.end() + answer.start() if answer else len(label)
    suffix = label[end:]
    return label[:match.start()] + f'Moment (우리 회차 {event}화): {passage}' + ('\n' + suffix if suffix else '')


def paired_stats(rows, field):
    rows = [row for row in rows if field != 'spatial' or row['type'] in SPATIAL_TYPES]
    pairs = []
    for row in rows:
        old, new, spatial = row['old_time'], row['new_time'], row['spatial']
        if field == 'spatial':
            old = new = spatial
        elif field == 'official' and row['type'] in SPATIAL_TYPES:
            old = old * spatial if old is not None and spatial is not None else None
            new = new * spatial if new is not None and spatial is not None else None
        if old is not None and new is not None:
            pairs.append((old, new))
    n = len(pairs)

    def stats(values):
        correct = sum(values)
        return {'correct': correct, 'rate': correct / n if n else None,
                'ci': list(wilson_interval(correct, n)) if n else None}

    old, new = [a for a, _ in pairs], [b for _, b in pairs]
    signs = sign_test(new, old) if n else {'up': 0, 'down': 0, 'p': None}
    return {'target': len(rows), 'n': n, 'failed': len(rows) - n, 'old': stats(old), 'new': stats(new), **signs}


def grouped_stats(rows, configs, types):
    groups = {'all': rows, 'available': [r for r in rows if r['has_passage']],
              'resolved': [r for r in rows if not r['resolution_out']]}
    result = {}
    for name, selected in groups.items():
        result[name] = {}
        for config in configs:
            mine = [r for r in selected if r['config'] == config]
            by_type = {'all': mine, **{kind: [r for r in mine if r['type'] == kind] for kind in types}}
            result[name][config] = {kind: {field: paired_stats(items, field)
                                           for field in ('temporal', 'spatial', 'official')}
                                    for kind, items in by_type.items()}
    return result
