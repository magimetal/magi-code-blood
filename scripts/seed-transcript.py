"""Create two signed-out replay sessions in a fresh disposable home for #52."""
import json
from pathlib import Path
import runpy
import tempfile

root = Path(tempfile.mkdtemp(prefix='magi-review-')).resolve()
project = root/'ember'
sessions = root/'state/sessions'
for path in [project/'.agents/skills', root/'home/.agents/skills', sessions]:
    path.mkdir(parents=True)
(root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='high')))
# Reuse the two-omission input, never the interactive harness or its login.
fixture = runpy.run_path(str(Path(__file__).with_name('check-https.py')))
fixture['diagnostic_history'](sessions/'diagnostic.jsonl', project)
code = "const run = bash('./test routes');\nfor (const f of ['src/route2','src/route3','src/route4']) read(f);\nreturn run"
result = dict(code=1, output='packages passed\nroute failed: **literal**\nexpected 200, got 404',
              timed_out=False, dropped=0)
events = [dict(Opened=dict(id='mixed', cwd=str(project), at_ms=2)), 'TurnStarted',
          dict(Said=dict(role='User', text='Check the route before changing it.')),
          dict(Called=dict(id='a', name='code_mode', args=json.dumps(dict(code=code))))]
for i, detail in enumerate(['./test routes', 'src/route2', 'src/route3', 'src/route4'], 1):
    events += [dict(ToolStep=dict(call_id='a', tool='bash' if i == 1 else 'read', detail=detail)),
               dict(ToolOutcome=dict(call_id='a', ordinal=i, status='Failed' if i == 1 else 'Completed',
                                     elapsed_ms=81 if i == 1 else 2))]
events += [dict(Returned=dict(id='a', output=json.dumps(result), ok=True)),
           dict(Used=dict(input=302561, cached=299000, output=76551)),
           dict(Thought=dict(text='**Inspecting the route**')),
           dict(Said=dict(role='Assistant', text="## Route check\n- Check `src/routes` first.\n- Keep the **old handler**.\n```js\n  return '**literal**';\n```")),
           dict(TurnEnded=dict(end='Done'))]
(sessions/'mixed.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
print(root)
