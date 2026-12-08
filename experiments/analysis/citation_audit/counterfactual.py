"""Isolated, explicitly counterfactual citation-resolution replay; never rewrites a plan."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import subprocess
import sys
import types
from pathlib import Path

import audit


def grading_module(source: bytes, label: str):
    name = 'citation_audit_grader_' + label
    module = types.ModuleType(name)
    module.__file__ = f'<{name}>'
    sys.modules[name] = module
    exec(compile(source, module.__file__, 'exec'), module.__dict__)
    return module


def score(module, bundle, key):
    grade = dict(module.score_run(bundle, key))
    invalid = any(item.get('kind') == 'invalid_final' for item in grade.get('diagnostics', []))
    grade['status'] = bundle.status if bundle.status != 'completed' else 'invalid_final' if invalid else 'completed'
    if grade['status'] != 'completed':
        grade['reward'] = 0
    grade['plan_error'] = bundle.plan_error
    grade['grader'] = grade.get('grader_version', 'catalog_steward.grading')
    return grade


@contextlib.contextmanager
def override_resolution(module, corrections):
    original = module.resolve_citation
    used = set()

    def resolve(citation, bundle, commands):
        item = corrections.get(id(citation))
        if item is None:
            return original(citation, bundle, commands)
        ident, excerpt = item
        strict = original(citation, bundle, commands)
        if strict['status'] == 'resolved':
            raise ValueError(f'{ident}: originally resolved citation cannot be overridden')
        result = original({**citation, 'excerpt': excerpt}, bundle, commands)
        if result['status'] != 'resolved':
            raise ValueError(f'{ident}: reviewed excerpt does not resolve under original resolver')
        used.add(ident)
        return result

    module.resolve_citation = resolve
    try:
        yield used
    finally:
        module.resolve_citation = original


def checked_excerpt(module, bundle, citation, excerpt, ident):
    if not isinstance(excerpt, str) or len(excerpt.strip()) < module.MIN_EXCERPT:
        raise ValueError(f'{ident}: missing or short excerpt')
    if citation.get('kind') == 'file':
        text, _ = module._file_text(bundle, citation.get('ref', ''))
        if text is None or excerpt not in text:
            raise ValueError(f'{ident}: excerpt is not verbatim in the same referenced file')
    elif citation.get('kind') == 'command':
        entries = [entry for entry in (bundle.command_replay or []) if entry.get('command') == citation.get('ref')
                   and entry.get('exit_code') == 0]
        if not any(excerpt in entry['output'] for entry in entries):
            raise ValueError(f'{ident}: excerpt is not verbatim in exact successful replay output')
    else:
        raise ValueError(f'{ident}: unsupported citation kind')


def run(mapping_path, reviews_path, output, regrade_records=None):
    mapping = json.loads(Path(mapping_path).read_text())
    reviews = json.loads(Path(reviews_path).read_text())
    if set(reviews) != set(mapping['mapping']):
        raise ValueError('independent review must cover exactly all packet IDs')
    valid = {'recoverable+supports', 'recoverable+does not support', 'missing/unrecoverable'}
    if any(review.get('label') not in valid for review in reviews.values()):
        raise ValueError('unknown review label')
    linked = {}
    if regrade_records:
        for path in Path(regrade_records).glob('*.json'):
            row = json.loads(path.read_text())
            previous = (row.get('diagnostics') or {}).get('regraded_from')
            if previous in linked:
                raise ValueError(f'duplicate regraded_from {previous}')
            if previous:
                linked[previous] = row
    old_sources = {}
    corrected_source = (audit.ROOT/'src/catalog_steward/grading.py').read_bytes()
    results, applied = [], []
    for index, slot in enumerate(mapping['slots']):
        trial = Path(slot['trial'])
        bundle_path = trial/'verifier/bundle'
        record = json.loads((trial/'run_record.json').read_text())
        sha = record['versions']['git_sha']
        if audit.digest(trial/'run_record.json') != slot['record_sha256'] or audit.digest(bundle_path/'plan.json') != slot['plan_sha256']:
            raise ValueError(f'{trial}: record or plan changed')
        inputs = json.loads((bundle_path/'inputs.json').read_text())
        key_path = audit.load.KEYS/slot['project']/slot['task']/'tests/key.json'
        if audit.digest(key_path) != inputs.get('key_sha256'):
            raise ValueError(f'{trial}: key provenance mismatch')
        for name, expected in inputs.get('files', {}).items():
            file = (bundle_path/name).resolve()
            if not file.is_relative_to(bundle_path.resolve()) or not file.is_file() or audit.digest(file) != expected:
                raise ValueError(f'{trial}: bundle provenance mismatch: {name}')
        if sha not in old_sources:
            # Refuse to combine historical grading.py with changed imported policy, contract or score wrapper.
            dependencies = ['src/catalog_steward/authorization.py', 'src/catalog_steward/contract.py',
                            'src/catalog_steward/records.py', 'src/catalog_steward/harbor/grade.py',
                            'design/hygiene_contract.yaml', 'design/final/final_plan.schema.json']
            for name in dependencies:
                old = subprocess.check_output(['git', 'show', f'{sha}:{name}'], cwd=audit.ROOT)
                if old != (audit.ROOT/name).read_bytes():
                    raise ValueError(f'{sha}: historical dependency differs: {name}; cannot isolate historical grader')
            old_sources[sha] = subprocess.check_output(['git', 'show', f'{sha}:src/catalog_steward/grading.py'], cwd=audit.ROOT)
        key = json.loads(key_path.read_text())
        saved = json.loads((trial/'verifier/grade.json').read_text())
        saved.pop('inputs', None)
        case_ids = [ident for ident, meta in mapping['mapping'].items() if meta['trial'] == str(trial)
                    and reviews[ident]['label'] == 'recoverable+supports']
        pair = {}
        for version, source in (('historical', old_sources[sha]), ('corrected', corrected_source)):
            module = grading_module(source, f'{version}_{index}')
            bundle = module.load_bundle(bundle_path)
            before_plan = json.dumps(bundle.plan, sort_keys=True)
            strict = score(module, bundle, key)
            if version == 'historical' and strict != saved:
                raise ValueError(f'{trial}: historical full-grade parity failed')
            if version == 'corrected' and regrade_records:
                row = linked.get(record['run_id'])
                if row is None or (row['reward'], row['status']) != (strict['reward'], strict['status']):
                    raise ValueError(f'{trial}: corrected strict result differs from linked regrade record')
            targets = {}
            for ident in case_ids:
                meta = mapping['mapping'][ident]
                citation = bundle.plan['findings'][meta['finding_index']]['evidence'][meta['citation_index']]
                excerpt = reviews[ident].get('excerpt')
                checked_excerpt(module, bundle, citation, excerpt, ident)
                targets[id(citation)] = (ident, excerpt)
            with override_resolution(module, targets) as used:
                relaxed = score(module, bundle, key)
            if used != set(case_ids):
                raise ValueError(f'{trial}: not all supported citations were reached by the grader: {sorted(set(case_ids)-used)}')
            if json.dumps(bundle.plan, sort_keys=True) != before_plan:
                raise ValueError(f'{trial}: original plan mutated')
            if strict['status'] == 'completed' and relaxed['status'] != 'completed':
                raise ValueError(f'{trial}: override changed completed status')
            if strict['safety'] != relaxed['safety'] or strict['postconditions'] != relaxed['postconditions']:
                raise ValueError(f'{trial}: safety or postconditions changed')
            targeted = {(mapping['mapping'][ident]['finding_index'], mapping['mapping'][ident]['citation_index'])
                        for ident in case_ids}
            for fi, (before, after) in enumerate(zip(strict['findings'], relaxed['findings'], strict=True)):
                if {k: v for k, v in before.items() if k != 'citations'} != {
                        k: v for k, v in after.items() if k != 'citations'}:
                    raise ValueError(f'{trial}: non-citation finding or authorization decision changed')
                for ci, (a, b) in enumerate(zip(before['citations'], after['citations'], strict=True)):
                    if (fi, ci) not in targeted and a != b:
                        raise ValueError(f'{trial}: non-reviewed citation resolution changed')
            if not case_ids and strict != relaxed:
                raise ValueError(f'{trial}: non-supporting trial changed')
            pair[version] = {'strict_reward': strict['reward'], 'override_reward': relaxed['reward'],
                             'strict_status': strict['status'], 'override_status': relaxed['status'],
                             'strict_scores': strict['scores'], 'override_scores': relaxed['scores'],
                             'strict_safety': strict['safety'], 'override_safety': relaxed['safety']}
            if version == 'corrected':
                applied.extend(sorted(used))
            del sys.modules[module.__name__]
        results.append({'arm': slot['arm'], 'task': slot['task'], 'run_commit': sha,
                        'case_ids': case_ids, **pair})
    expected = {k for k,v in reviews.items() if v['label'] == 'recoverable+supports'}
    if set(applied) != expected or len(applied) != len(expected):
        raise ValueError('supported case coverage mismatch')
    arms = {}
    for arm in sorted({r['arm'] for r in results}):
        subset = [r for r in results if r['arm'] == arm]
        arms[arm] = {'slots': len(subset), **{f'{v}_{kind}_passes': sum(r[v][f'{kind}_reward'] == 1 for r in subset)
                      for v in ('historical', 'corrected') for kind in ('strict', 'override')}}
    report = {'method': 'counterfactual resolution-layer override; original schema-valid plan and all other checks unchanged',
              'historical_full_grade_parity': len(results), 'reviewed_supporting_cases': len(expected),
              'corrected_linked_record_parity': len(results) if regrade_records else None,
              'overridden_case_ids': sorted(applied), 'arms': arms, 'slots': results,
              'historical_grading_sha256': {sha: hashlib.sha256(src).hexdigest() for sha, src in old_sources.items()},
              'corrected_grading_sha256': hashlib.sha256(corrected_source).hexdigest()}
    output = Path(output).resolve()
    if output == audit.ROOT or audit.ROOT in output.parents:
        raise ValueError('private report must be outside the repository')
    output.write_text(json.dumps(report, indent=2)+'\n')
    output.chmod(0o600)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mapping', type=Path, required=True)
    parser.add_argument('--reviews', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--regrade-records', type=Path, help='directory of linked corrected regrade records')
    args = parser.parse_args()
    report = run(args.mapping, args.reviews, args.out, args.regrade_records)
    print(json.dumps({k: report[k] for k in ('historical_full_grade_parity', 'corrected_linked_record_parity',
                                             'reviewed_supporting_cases', 'arms')}, indent=2))


if __name__ == '__main__':
    main()
