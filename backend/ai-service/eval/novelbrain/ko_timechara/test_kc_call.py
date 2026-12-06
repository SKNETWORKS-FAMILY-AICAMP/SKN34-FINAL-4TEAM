import json

from kc_call import cache_key, claude_model, is_limit, parse_reply


def reply(**kw):
    base = {'type': 'result', 'is_error': False, 'result': '{"a":1}', 'stop_reason': 'end_turn',
            'modelUsage': {'claude-sonnet-5-5': {}}}
    return json.dumps(base | kw)


def test_gpt_roles_map_to_claude_models():
    assert claude_model('gpt-6.2-sol') == 'sonnet'
    assert claude_model('gpt-6.1-terra') == 'haiku'
    assert claude_model('haiku') == 'haiku'


def test_cache_key_ignores_effort_but_not_model_or_text():
    a = cache_key('s', 'q', 'sonnet', 'inst', 'text')
    assert a == cache_key('s', 'q', 'sonnet', 'inst', 'text')
    assert a != cache_key('s', 'q', 'haiku', 'inst', 'text')
    assert a != cache_key('s', 'q', 'sonnet', 'inst', 'text2')


def test_parse_reply_success_records_actual_model():
    out = parse_reply(reply())
    assert out == {'status': 'success', 'text': '{"a":1}', 'models': ['claude-sonnet-5-5']}


def test_parse_reply_classifies_failures():
    assert parse_reply('not json')['status'] == 'bad_output'
    assert parse_reply(reply(is_error=True, result="You've hit your usage limit"))['status'] == 'rate_limit'
    assert parse_reply(reply(is_error=True, result='boom'))['status'] == 'error'
    assert parse_reply(reply(result='  '))['status'] == 'incomplete'
    assert parse_reply(reply(stop_reason='max_tokens'))['status'] == 'incomplete'
    assert parse_reply(reply(is_error=True, result='x'))['text'] is None


def test_limit_detection():
    assert is_limit('API Error: 429 rate limit')
    assert is_limit('overloaded')
    assert not is_limit('invalid request')
