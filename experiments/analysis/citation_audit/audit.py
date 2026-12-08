"""Private citation-failure inventory and blinded review packets for selected Codex trials."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'experiments/analysis/stage0'))
import load
from catalog_steward import grading
from catalog_steward.harbor.grade import grade_bundle


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_windows(text, claim, cite, *, radius=2, maximum=8):
    """Short, deterministic windows selected by tokens from the claim and original citation."""
    terms = {x.lower() for x in re.findall(r'[A-Za-z_][A-Za-z_0-9]{4,}', claim + ' ' + cite.get('fact', ''))}
    terms -= {'where', 'which', 'from', 'there', 'their', 'contains', 'model', 'catalog', 'using', 'source'}
    lines = text.splitlines()
    scored = [(len(terms & {t.lower() for t in re.findall(r'[A-Za-z_][A-Za-z_0-9]{4,}', line)}), i)
              for i, line in enumerate(lines)]
    chosen = []
    for score, i in sorted(scored, key=lambda x: (-x[0], x[1])):
        if not score or len(chosen) >= maximum:
            break
        a, b = max(0, i-radius), min(len(lines), i+radius+1)
        if any(a < y and b > x for x, y in chosen):
            continue
        chosen.append((a, b))
    return [{'line_start': a+1, 'line_end': b, 'text': '\n'.join(lines[a:b])} for a,b in sorted(chosen)]


def evidence_for(cite, claim, bundle):
    kind, ref = cite.get('kind'), str(cite.get('ref', ''))
    if kind == 'file':
        text, path = grading._file_text(bundle, ref)
        if text is None:
            return {'availability': 'file text not available in verifier bundle', 'windows': []}
        return {'availability': 'same referenced file; windows selected by token overlap, not adjudication',
                'source_locator': path, 'windows': source_windows(text, claim, cite)}
    if kind == 'command':
        # Match only the exact trusted successful replay used by the verifier, never a similar command.
        matches = [c for c in (bundle.command_replay or []) if c.get('command') == ref and c.get('exit_code') == 0]
        if not matches:
            return {'availability': 'no exact successful command replay in verifier bundle', 'windows': []}
        return {'availability': 'exact successful verifier command replay', 'source_locator': ref,
                'windows': [w for c in matches for w in source_windows(c.get('output', ''), claim, cite)]}
    return {'availability': 'no eligible same-file or same-command source', 'windows': []}


def generate(output, seed):
    output = Path(output).resolve()
    if output == ROOT or ROOT in output.parents:
        raise ValueError('private packets must be written outside the repository')
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(output, 0o700)
    rows = [r for r in load.trials() if r['arm'] in load.CODEX_ARMS]
    if len(rows) != 48 or len({r['task'] for r in rows}) != 24:
        raise ValueError('expected 48 Codex slots on 24 paired tasks')
    cases, slots = [], []
    for row in rows:
        trial = row['dir']
        record_path = trial / 'run_record.json'
        record = json.loads(record_path.read_text())
        if not record.get('accepted'):
            raise ValueError(f'not accepted: {trial}')
        bundle_path = trial / 'verifier/bundle'
        bundle = grading.load_bundle(bundle_path)
        slots.append({'trial': str(trial), 'task': row['task'], 'arm': row['arm'], 'run': row['run'],
                      'project': row['project'], 'plan_sha256': digest(bundle_path/'plan.json') if (bundle_path/'plan.json').is_file() else None,
                      'record_sha256': digest(record_path)})
        if not isinstance(bundle.plan, dict):
            continue
        commands = grading.executed_commands(bundle.events)
        for fi, finding in enumerate(bundle.plan.get('findings', [])):
            for ci, citation in enumerate(finding.get('evidence', [])):
                result = grading.resolve_citation(citation, bundle, commands)
                if result['status'] == 'resolved':
                    continue
                claim = finding.get('claim', '')
                cases.append(({'claim': claim, 'original_citation': citation, 'resolution': result,
                               'evidence': evidence_for(citation, claim, bundle),
                               'limitations': ['Source content or claim may reveal task or model identity; blinding is not guaranteed.',
                                               'Windows are incomplete; absence from them is not proof of absence.']},
                              {'trial': str(trial), 'task': row['task'], 'arm': row['arm'], 'run': row['run'],
                               'finding_index': fi, 'citation_index': ci,
                               'plan_sha256': digest(bundle_path/'plan.json'), 'record_sha256': digest(record_path)}))
    random.Random(seed).shuffle(cases)
    packets, mapping = [], {}
    for n, (case, internal) in enumerate(cases, 1):
        ident = f'C{n:04d}'
        packets.append({'id': ident, **case})
        mapping[ident] = internal
    (output/'packets.json').write_text(json.dumps({'protocol': 'citation-audit/1', 'cases': packets}, indent=2)+'\n')
    (output/'mapping.private.json').write_text(json.dumps({'seed': seed, 'mapping': mapping, 'slots': slots}, indent=2)+'\n')
    for p in (output/'packets.json', output/'mapping.private.json'):
        os.chmod(p, 0o600)
    return {'slots': len(rows), 'tasks': 24, 'failed_citations': len(cases), 'packets': str(output/'packets.json'),
            'mapping': str(output/'mapping.private.json')}


def append_quoted_excerpt(citation, excerpt):
    """Preserve fact verbatim and append a quote the strict extractor parses exactly."""
    fact = citation.get('fact')
    if not isinstance(fact, str):
        raise ValueError('citation fact is not a string')
    for delimiter in ('`', '"', "'"):
        if delimiter in excerpt:
            continue
        candidate = {**citation, 'fact': fact + '\n' + delimiter + excerpt + delimiter}
        if excerpt in grading._excerpts(candidate):
            return candidate['fact']
    raise ValueError('excerpt cannot be represented as an exact parsed quote without changing the original fact')


def replay(mapping_path, reviews_path, output):
    """Replay reviewed excerpt-only repairs in isolated bundle copies, failing closed on provenance or parity."""
    mapping = json.loads(Path(mapping_path).read_text())
    reviews = json.loads(Path(reviews_path).read_text())
    if not isinstance(reviews, dict) or set(reviews) - set(mapping['mapping']):
        raise ValueError('reviews must be an ID-keyed object with known case IDs')
    allowed = {'recoverable+supports', 'recoverable+does not support', 'missing/unrecoverable'}
    for ident, review in reviews.items():
        if review.get('label') not in allowed:
            raise ValueError(f'{ident}: invalid label')
        if review['label'] == 'recoverable+supports' and not isinstance(review.get('excerpt'), str):
            raise ValueError(f'{ident}: supporting review requires an exact source excerpt')
    by_trial = {}
    for ident, review in reviews.items():
        if review['label'] == 'recoverable+supports':
            by_trial.setdefault(mapping['mapping'][ident]['trial'], []).append((ident, review))
    results, repair_results = [], []
    for slot in mapping['slots']:
        trial = Path(slot['trial'])
        bundle = trial/'verifier/bundle'
        key_path = load.KEYS/slot['project']/slot['task']/'tests/key.json'
        inputs = json.loads((bundle/'inputs.json').read_text())
        if digest(trial/'run_record.json') != slot['record_sha256'] or digest(bundle/'plan.json') != slot['plan_sha256']:
            raise ValueError(f'{trial}: record or plan changed after packet generation')
        if digest(key_path) != inputs.get('key_sha256'):
            raise ValueError(f'{trial}: key provenance mismatch')
        for name, sha in inputs.get('files', {}).items():
            target = (bundle/name).resolve()
            if not target.is_relative_to(bundle.resolve()) or not target.is_file() or digest(target) != sha:
                raise ValueError(f'{trial}: bundle provenance mismatch: {name}')
        key = json.loads(key_path.read_text())
        saved = json.loads((trial/'verifier/grade.json').read_text())
        saved.pop('inputs', None)
        with tempfile.TemporaryDirectory(prefix='citation-replay-') as temporary:
            copy = Path(temporary)/'bundle'
            shutil.copytree(bundle, copy)
            baseline = grade_bundle(copy, key)
            if baseline != saved:
                raise ValueError(f'{trial}: unchanged-copy baseline grade does not match saved verifier grade')
            plan = json.loads((copy/'plan.json').read_text())
            for ident, review in by_trial.get(str(trial), []):
                meta = mapping['mapping'][ident]
                citation = plan['findings'][meta['finding_index']]['evidence'][meta['citation_index']]
                before = grading.load_bundle(copy)
                original = grading.resolve_citation(citation, before, grading.executed_commands(before.events))
                if original['status'] == 'resolved':
                    raise ValueError(f'{ident}: citation already resolved')
                excerpt = review['excerpt']
                if len(excerpt.strip()) < grading.MIN_EXCERPT:
                    raise ValueError(f'{ident}: excerpt too short')
                if citation.get('kind') == 'file':
                    text, _ = grading._file_text(before, citation.get('ref', ''))
                    if text is None or excerpt not in text:
                        raise ValueError(f'{ident}: excerpt not verbatim in same referenced file')
                elif citation.get('kind') == 'command':
                    entries = [c for c in (before.command_replay or []) if c.get('command') == citation.get('ref')
                               and c.get('exit_code') == 0]
                    if not any(excerpt in c['output'] for c in entries):
                        raise ValueError(f'{ident}: excerpt not verbatim in exact successful replay output')
                else:
                    raise ValueError(f'{ident}: unsupported citation kind')
                try:
                    corrected = {**citation, 'fact': append_quoted_excerpt(citation, excerpt)}
                except ValueError as exc:
                    repair_results.append({'id': ident, 'applied': False, 'reason': str(exc)})
                    continue
                resolved = grading.resolve_citation(corrected, before, grading.executed_commands(before.events))
                if resolved['status'] != 'resolved':
                    repair_results.append({'id': ident, 'applied': False,
                                           'reason': 'original fact retains quotes that do not resolve under strict verifier'})
                    continue
                citation['fact'] = corrected['fact']
                (copy/'plan.json').write_text(json.dumps(plan))
                repair_results.append({'id': ident, 'applied': True})
            revised = grade_bundle(copy, key)
            if baseline['status'] == 'completed' and revised['status'] == 'invalid_final':
                raise ValueError(f'{trial}: repaired completed plan became invalid_final')
        results.append({'arm': slot['arm'], 'task': slot['task'], 'original_reward': baseline['reward'],
                        'sensitivity_reward': revised['reward'], 'original_status': baseline['status'],
                        'sensitivity_status': revised['status'],
                        'repairs': sum(item['applied'] for item in repair_results
                                       if mapping['mapping'][item['id']]['trial'] == str(trial))})
    summary = {}
    for arm in sorted({r['arm'] for r in results}):
        subset = [r for r in results if r['arm'] == arm]
        summary[arm] = {'slots': len(subset), 'original_pass': sum(r['original_reward'] == 1 for r in subset),
                        'sensitivity_pass': sum(r['sensitivity_reward'] == 1 for r in subset)}
    report = {'interpretation': 'strict offline replay; only explicitly reviewed supporting excerpt repairs',
              'baseline_parity': len(results), 'reviews_received': len(reviews),
              'unreviewed_cases': len(mapping['mapping'])-len(reviews), 'arms': summary, 'slots': results,
              'repairs': repair_results}
    output = Path(output).resolve()
    if output == ROOT or ROOT in output.parents:
        raise ValueError('private report must be written outside the repository')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2)+'\n')
    os.chmod(output, 0o600)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=20261208)
    parser.add_argument('--mapping', type=Path)
    parser.add_argument('--reviews', type=Path)
    args = parser.parse_args()
    if bool(args.mapping) != bool(args.reviews):
        parser.error('--mapping and --reviews must be supplied together')
    print(json.dumps(replay(args.mapping, args.reviews, args.out) if args.mapping else generate(args.out, args.seed), indent=2))


if __name__ == '__main__':
    main()
