# Toolset guard: what Hermes itself would give each platform row and each cron
# job of one agent, compared with the agent's expected_toolsets in
# hermes.config.yml. Read-only: loads config.yaml and jobs.json, writes nothing.
#
# Run by roles/hermes_host/tasks/toolset_guard.yml with the agent's own Python
# (the one its hermes launcher execs), as the agent's user, script on stdin:
#   python3 -I - <hermes-agent checkout> <jobs.json>
# with HERMES_HOME set and the expected lists as JSON in HERMES_TOOLSET_EXPECTED.
#
# Prints log lines on stderr and ONE line on stdout, beginning
# "TOOLSET_GUARD_JSON ", that the task parses. Exit status is 0 whenever that
# line was printed; the task decides pass or fail from it.
#
# Works on 0.23.x and 1.0.x: _resolve_cron_enabled_toolsets is in
# cron/scheduler.py on both; _get_platform_tools moved from
# hermes_cli/tools_config.py (0.23.x) to tools/toolsets.py (1.0.x).
import json
import logging
import os
import sys

for k in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV'):
    os.environ.pop(k, None)
src, jobs_path = sys.argv[1], sys.argv[2]
expected = json.loads(os.environ.get('HERMES_TOOLSET_EXPECTED') or '{}')
sys.path.insert(0, src)
sys._hermes_pin_default_home = True

warnings = []


class _Collect(logging.Handler):
    def emit(self, record):
        if record.levelno >= logging.WARNING:
            warnings.append(f'{record.levelname} {record.name}: {record.getMessage()}')


logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                    format='%(levelname)s %(name)s: %(message)s')
logging.getLogger().addHandler(_Collect())

try:
    import hermes_bootstrap  # noqa: F401  puts the bundled packages on sys.path
except Exception as e:  # an older or a source layout may not have it
    print(f'hermes_bootstrap not imported: {type(e).__name__}', file=sys.stderr)

from cron.scheduler import _resolve_cron_enabled_toolsets  # noqa: E402
from hermes_cli.config import load_config  # noqa: E402

try:
    from tools.toolsets import _get_platform_tools, _plugin_toolset_view
    plugin_keys = sorted(_plugin_toolset_view()[0])
    layout = '1.0'
except ImportError:
    from hermes_cli.tools_config import _get_platform_tools, _get_plugin_toolset_keys
    plugin_keys = sorted(_get_plugin_toolset_keys())
    layout = '0.23'

cfg = load_config() or {}
configured_rows = cfg.get('platform_toolsets') or {}
platforms = sorted(set(configured_rows) | {'slack', 'cron'})
rows = {p: sorted(_get_platform_tools(cfg, p)) for p in platforms}

if os.path.exists(jobs_path):
    with open(jobs_path, encoding='utf-8') as f:
        data = json.load(f)
    job_list = data['jobs'] if isinstance(data, dict) else data
else:
    job_list = []
jobs, ids, duplicates = {}, {}, []
for j in job_list:
    name = j.get('name') or j.get('id')
    if name in jobs:
        duplicates.append(name)
    jobs[name] = sorted(_resolve_cron_enabled_toolsets(j, cfg))
    ids[name] = j.get('id')

problems = []


def compare(kind, got, want):
    for key in sorted(set(got) | set(want)):
        if key not in want:
            problems.append(f'{kind} {key}: not in expected_toolsets (resolves to {got[key]})')
        elif key not in got:
            problems.append(f'{kind} {key}: expected but not found')
        else:
            g, w = set(got[key]), set(want[key] or [])
            if g - w:
                problems.append(f'{kind} {key}: gained {sorted(g - w)}')
            if w - g:
                problems.append(f'{kind} {key}: lost {sorted(w - g)}')


if not expected:
    problems.append('no expected_toolsets for this agent in hermes.config.yml')
else:
    compare('row', rows, expected.get('platforms') or {})
    compare('job', jobs, expected.get('jobs') or {})
for name in duplicates:
    problems.append(f'job {name}: two jobs have this name, so the guard cannot tell them apart')

print('TOOLSET_GUARD_JSON ' + json.dumps({
    'layout': layout,
    'plugin_toolset_keys': plugin_keys,
    'disabled_toolsets': sorted((cfg.get('agent') or {}).get('disabled_toolsets') or []),
    'rows': rows,
    'jobs': jobs,
    'job_ids': ids,
    'warnings': warnings,
    'problems': problems,
}, sort_keys=True))
