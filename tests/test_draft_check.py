"""Tests for scripts/draft_check.py with an explicit rule set (your own config/draft-rules.json is not read).

  python -I tests/test_draft_check.py        exit 0 = pass
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import draft_check as dc  # noqa: E402

RULES = dict(dc.DEFAULTS, sign_off_name='Sam', closers=['Best,'], forbid_semicolons=True, forbid_dashes=True,
             forbidden_words=['thanks'], max_exclamations=1, reply_openers=['Perfect.'], short_confirm_max_words=25,
             error_patterns=[{'regex': r'\bjust circling back\b', 'message': 'circling back'}],
             warn_patterns=[{'regex': r'\b(tomorrow|tonight)\b', 'message': 'relative day'}],
             required_cc={'first': ['partner@example.com']})
GOOD = {'kind': 'first', 'to': ['lee@example.com'], 'cc': ['partner@example.com'], 'subject': 'Quick question',
        'body': 'Hi Lee,\n\nThank you for the talk last week. Could we find 20 minutes in March?\n\nBest,\nSam'}
fails = []


def case(name, form, want_error=None, want_warning=None, ok_expected=None):
    res = dc.check(dict(GOOD, **form), RULES)
    good = True
    if ok_expected is not None:
        good &= res['ok'] == ok_expected
    if want_error:
        good &= any(want_error in e for e in res['errors'])
    if want_warning:
        good &= any(want_warning in w for w in res['warnings'])
    print(('PASS ' if good else 'FAIL ') + name + ('' if good else '  -> %s' % res))
    if not good:
        fails.append(name)


case('a clean first email passes', {}, ok_expected=True)
case('two exclamation points are an error', {'body': GOOD['body'].replace('week.', 'week! Great!')}, 'exclamation')
case('a semicolon is an error', {'body': GOOD['body'].replace('week.', 'week; really.')}, 'Semicolon')
case('an em dash is an error', {'body': GOOD['body'].replace('week.', 'week — really.')}, 'dash')
case('a forbidden word is an error', {'body': GOOD['body'].replace('Thank you', 'Thanks')}, '"thanks"')
case('an error pattern is an error', {'body': GOOD['body'].replace('Thank you for the talk', 'Just circling back')}, 'circling back')
case('a missing Cc is an error', {'cc': []}, 'must be on Cc')
case('the wrong sign-off is an error', {'body': GOOD['body'].replace('Best,\nSam', 'Cheers,\nSam')}, 'Must end with')
case('a raw URL is an error', {'body': GOOD['body'].replace('in March?', 'in March? https://example.com/book')}, 'raw URL')
case('a hedge is an error', {'body': GOOD['body'].replace('Could we', 'No pressure, could we')}, 'Hedge')
case('a warning pattern warns but passes', {'body': GOOD['body'].replace('in March', 'tomorrow')}, None, 'relative day', True)
case('a short "Perfect." reply passes without a greeting',
     {'kind': 'reply', 'subject': 'Re: Quick question', 'body': 'Perfect. See you then.\n\nBest,\nSam'}, ok_expected=True)
case('a long "Perfect." reply warns',
     {'kind': 'reply', 'subject': 'Re: Quick question',
      'body': 'Perfect. ' + 'We will bring the notes and the draft agenda for the meeting and the two follow up items. ' * 2
              + '\n\nBest,\nSam'}, None, 'quick confirm', True)
case('"Perfect." does not replace the greeting on a first email', {'body': 'Perfect. Hello.\n\nBest,\nSam'}, 'greeting')
print('\n%s (%d failure%s)' % ('OK' if not fails else 'FAILED', len(fails), '' if len(fails) == 1 else 's'))
sys.exit(1 if fails else 0)
