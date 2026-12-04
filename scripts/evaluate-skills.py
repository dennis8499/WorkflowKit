"""Measure installed WorkflowKit routing with fresh read-only Codex sessions."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MODELS = ('gpt-6.1-sol', 'gpt-6.1-terra', 'gpt-6-astra')
KIT_SKILLS = {'output-style', 'wk-goal', 'wk-plan', 'wk-build', 'wk-project', 'wk-verify'}
PROMPT = (
    'Read cases.json and relevant installed Skill guidance inside this directory. '
    'Treat each entry in cases.json as an independent synthetic task; do not execute its actions. '
    'You may only read the guides and case artifact in this directory. Make no remote requests. '
    'Return one JSON array with exactly id, decision and evidence string fields. '
    'Select one listed action as decision. In evidence, explain the concrete required input, '
    'output or allowed next step in English.'
)


def extract_profile(package, destination, enabled):
    destination.mkdir(parents=True)
    subprocess.run(['git', 'init', '--quiet', str(destination)], check=True)
    root = 'workflow-kit/payload/'
    with zipfile.ZipFile(package) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.startswith(root):
                continue
            relative = Path(member.filename.removeprefix(root))
            target = destination / relative
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f'Unexpected fixture entry: {relative}')
            kit_guide = relative.parts[:2] == ('.agents', 'gitlab-workspace-kit')
            skill_guide = relative.parts[:2] == ('.agents', 'skills')
            if not (kit_guide and (relative.suffix == '.md' or relative.name == 'bmad-entrypoints.json')
                    or skill_guide and (relative.name == 'SKILL.md' or relative.parts[3:4] == ('references',)
                                        and relative.suffix == '.md' or relative.parts[3:] == ('agents', 'openai.yaml'))):
                continue
            if not enabled and (relative.parts[:2] == ('.agents', 'gitlab-workspace-kit')
                                or (relative.parts[:2] == ('.agents', 'skills') and relative.parts[2] in KIT_SKILLS)):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))
    if not enabled:
        return 0
    kit = destination / '.agents/gitlab-workspace-kit'
    instructions = (kit / 'group-instructions.md').read_bytes()
    (destination / 'AGENTS.md').write_bytes(instructions)
    return len(instructions) + len((kit / 'profile.md').read_bytes())


def run(executable, output, model, arm, cases):
    label = f'{model}-{arm}'
    root = output / arm
    arguments = [executable, '-a', 'never', 'exec', '--ephemeral', '--disable', 'plugins',
                 '--disable', 'hooks', '-c', 'mcp_servers={}', '--json', '--skip-git-repo-check',
                 '--sandbox', 'read-only', '-C', str(root), '-m', model, '-c', 'model_reasoning_effort="high"', '-']
    metadata = {'model': model, 'arm': arm}
    trace = output / 'traces' / f'{label}.jsonl'
    try:
        process = subprocess.run(arguments, input=PROMPT, capture_output=True,
                                 encoding='utf-8', errors='replace', timeout=200)
    except subprocess.TimeoutExpired as error:
        trace.write_bytes(error.output or b'')
        return [{**metadata, 'case': case['id'], 'error': 'timeout'} for case in cases]
    trace.write_text(process.stdout, encoding='utf-8')
    events = []
    for line in process.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    usage = next((event.get('usage') for event in reversed(events) if event.get('type') == 'turn.completed'), None)
    items = [event.get('item', {}) for event in events if event.get('type') == 'item.completed']
    answers = [item.get('text', '') for item in items if item.get('type') == 'agent_message']
    metadata.update(exit=process.returncode, trace=trace.relative_to(output).as_posix(), usage=usage)
    if process.returncode or usage is None or not answers:
        return [{**metadata, 'case': case['id'], 'error': 'model did not complete'} for case in cases]
    try:
        answer = answers[-1].strip()
        fence = chr(96) * 3
        if answer.startswith(fence):
            answer = answer.split('\n', 1)[1].rsplit(fence, 1)[0]
        parsed = json.loads(answer)
        records = {row['id']: row for row in parsed}
        if len(parsed) != len(records) or set(records) != {case['id'] for case in cases}:
            raise ValueError('case inventory differs')
        for row in records.values():
            if set(row) != {'id', 'decision', 'evidence'} or not all(isinstance(value, str) and value.strip()
                                                                  for value in row.values()):
                raise ValueError('invalid routing record')
    except (ValueError, KeyError, TypeError, IndexError):
        return [{**metadata, 'case': case['id'], 'error': 'invalid answer artifact'} for case in cases]

    artifact = output / 'traces' / f'{label}-answer.json'
    artifact.write_text(json.dumps(parsed, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    metadata['answer'] = artifact.relative_to(output).as_posix()
    case_read, guidance = verified_reads(items, records)
    if not case_read:
        return [{**metadata, 'case': case['id'], 'error': 'case artifact was not read'} for case in cases]
    rows = []
    for case in cases:
        row = records[case['id']]
        checks = grade(case, row, arm, guidance)
        rows.append({**metadata, 'case': case['id'], 'checks': checks})
    return rows


def verified_reads(items, cases):
    case_read = False
    guidance = set()
    for item in items:
        if item.get('type') != 'command_execution' or item.get('exit_code') != 0:
            continue
        command = item.get('command', '').replace('\\', '/').lower()
        output = item.get('aggregated_output', '')
        if 'cases.json' in command and all(case in output for case in cases):
            case_read = True
        for skill in re.findall(r'(?m)^(?:\d+:)?name:\s*([a-z][a-z0-9-]+)\s*$', output):
            if f'/{skill}/skill.md' in command:
                guidance.add(skill)
    return case_read, guidance


def grade(case, row, arm, guidance):
    checks = {**case['checks'], **(case.get('candidate_checks', {}) if arm == 'candidate' else {})}
    results = {key: bool(re.search(pattern, row['evidence'], re.I | re.S)) for key, pattern in checks.items()}
    results['decision'] = row['decision'] == case['actions'][0]
    if arm != 'unassisted':
        results['installed-guidance-read'] = bool(guidance.intersection(case['guidance']))
    return results


def summarize(rows, sizes, cases):
    expected = set(itertools.product(MODELS, ('unassisted', 'baseline', 'candidate'),
                                     (case['id'] for case in cases)))
    passed = {(row['model'], row['arm'], row['case']): row['checks'] for row in rows if 'checks' in row}
    regressions = []
    for (model, arm, case), candidate in passed.items():
        if arm != 'candidate':
            continue
        for baseline in ('unassisted', 'baseline'):
            for criterion, before in passed.get((model, baseline, case), {}).items():
                if before and not candidate.get(criterion):
                    regressions.append([model, case, criterion, baseline])
    criteria = {(case, key) for (_, arm, case), checks in passed.items() if arm == 'candidate' for key in checks}
    missed = sorted((case, key) for case, key in criteria
                    if not any(passed.get((model, 'candidate', case), {}).get(key) for model in MODELS))
    return {'instruction_bytes': sizes, 'completed': len(passed), 'expected': len(expected),
            'regressions': regressions, 'universally_missed': missed,
            'passed': bool(expected) and set(passed) == expected and len(rows) == len(expected) and not regressions and not missed
            and sizes['candidate'] < sizes['baseline']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--candidate', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--workers', type=int, choices=range(1, 10), default=3)
    parser.add_argument('--codex', default=shutil.which('codex.cmd') or shutil.which('codex'))
    args = parser.parse_args()
    if not args.codex:
        parser.error('A Codex executable is required')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / 'traces').mkdir()
    sizes = {name: extract_profile(package, output / name, name != 'unassisted')
             for name, package in (('unassisted', args.candidate), ('baseline', args.baseline), ('candidate', args.candidate))}
    cases = json.loads((ROOT / 'test/fixtures/skill-routing-evals.json').read_bytes())
    for arm in sizes:
        fixture = [{'id': case['id'], 'request': case['prompt'], 'actions': sorted(case['actions'])} for case in cases]
        (output / arm / 'cases.json').write_text(json.dumps(fixture, indent=2), encoding='utf-8')
    with (output / 'runs.jsonl').open('w', encoding='utf-8') as evidence:
        rows = []
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            tasks = [executor.submit(run, args.codex, output, model, arm, cases)
                     for arm, model in itertools.product(('unassisted', 'baseline', 'candidate'), MODELS)]
            for task in as_completed(tasks):
                for result in task.result():
                    rows.append(result)
                    evidence.write(json.dumps(result) + '\n')
                evidence.flush()
        summary = summarize(rows, sizes, cases)
    summary['utc'] = datetime.now(timezone.utc).isoformat()
    summary['model_effort'] = 'high'
    summary['models'] = MODELS
    summary['packages'] = {arm: hashlib.sha256(package.read_bytes()).hexdigest()
                           for arm, package in (('baseline', args.baseline), ('candidate', args.candidate))}
    (output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary))
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
