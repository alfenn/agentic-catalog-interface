"""Build the cost/behavior figures and mechanically auditable multi-label taxonomy.

Run after stage0.build: uv run --group report python -m experiments.analysis.stage0.cost_behavior.generate
No network or model calls; reads the committed trial artifacts (see load.py) and stage0/data CSVs.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from experiments.analysis.stage0 import build, load

HERE = Path(__file__).parent
DATA = HERE.parent / 'data'
ARMS = ['selective-sol','eager-luna','ci-rules','selective-luna','codex-sol','toolsonly-luna','codex-luna','gx-only']
COL = {'eager-luna':'#2563a5','selective-sol':'#007f74','selective-luna':'#7bbdd8','toolsonly-luna':'#a3cee0',
       'codex-sol':'#bd4d16','codex-luna':'#e49668','ci-rules':'#696969','gx-only':'#9b9b9b'}
T = list(csv.DictReader(open(DATA/'trials.csv', newline='')))
A = list(csv.DictReader(open(DATA/'actions.csv', newline='')))
D = {(r['task'],r['arm']):r for r in T}
R = {(r['task'],r['arm']):r for r in load.trials()}
assert len(D) == 192 and all(sum(r['arm']==a for r in T)==24 for a in ARMS)


def val(r,k):
    return None if not r.get(k) else float(r[k])


def validate_telemetry():
    """Reject missing source telemetry rather than accepting zero-filled upstream exports."""
    for (task, arm), row in R.items():
        if arm in load.STEWARD_ARMS:
            ledger = load.jl(load.trusted(row['dir'])/'lm/ledger.jsonl')
            if not ledger or any(x.get(k) is None for x in ledger
                                 for k in ('cost_usd', 'input_tokens', 'output_tokens', 'cached_tokens')):
                raise ValueError(f'Incomplete steward telemetry: {task} {arm}')
        elif arm in load.CODEX_ARMS:
            usage = (load.jd(load.trusted(row['dir'])/'harness.json') or {}).get('usage') or {}
            if any(usage.get(k) is None for k in ('input_tokens', 'output_tokens', 'cached_input_tokens')):
                raise ValueError(f'Incomplete Codex usage: {task} {arm}')
            record = load.jd(row['dir']/'run_record.json')
            items = []
            for db in load.ledgers(row['root']):
                with sqlite3.connect(db) as conn:
                    items += conn.execute(
                        "select status,actual from attempts where id like ?",
                        (record['run_id'] + '/%',),
                    ).fetchall()
            if not items or any(status != 'settled' or actual is None for status, actual in items):
                raise ValueError(f'Incomplete Codex cost: {task} {arm}')
            if val(D[task, arm], 'cost_usd') is None:
                raise ValueError(f'Missing exported cost: {task} {arm}')


def repeated_sequences(task, arm):
    """Full-command duplicates, or same native tool and arguments excluding reason."""
    calls = []
    if arm in load.CODEX_ARMS:
        for i, event in enumerate(load.jl(load.trace(R[task, arm]['dir'], 'codex_events.jsonl'))):
            item = event.get('item') or {}
            if event.get('type') == 'item.completed' and item.get('type') == 'command_execution':
                calls.append((i, build.f1.unwrap_command(item.get('command', '')).strip()))
    elif arm in load.STEWARD_ARMS:
        for event in load.jl(load.trace(R[task, arm]['dir'], 'steward/transcript.jsonl')):
            if event.get('type') == 'tool_call':
                calls.append((event['seq'], build.args_key(event['name'], event.get('arguments'))))
    seen, repeats = {}, []
    for seq, call in calls:
        if call in seen:
            repeats.append((seen[call], seq))
        else:
            seen[call] = seq
    return repeats


def cost_plot(slide=False):
    """Two x panels retain a true pass-count y-axis while showing zero-dollar baselines."""
    fig=plt.figure(figsize=(16,9) if slide else (8,5.8))
    gs=fig.add_gridspec(1,2,width_ratios=[1.1,5],left=.13,right=.96,top=.82,bottom=.23,wspace=.05)
    zero=fig.add_subplot(gs[0]); ax=fig.add_subplot(gs[1],sharey=zero)
    for a in ARMS:
        rows=[r for r in T if r['arm']==a]; costs=[val(r,'cost_usd') for r in rows]
        if any(x is None for x in costs): raise ValueError(f'{a}: missing cost coverage')
        cost=sum(costs)/24; passes=sum(int(r['reward']) for r in rows)
        target=zero if cost==0 else ax
        target.scatter(cost,passes,s=150 if slide else 58,c=COL[a],edgecolors='black',zorder=3)
        if cost==0:
            target.annotate(f'{a}\n$0  •  {passes}/24',(0,passes),xytext=(5,0),textcoords='offset points',fontsize=11 if slide else 7.5,va='center')
        else:
            offset = (6, -22 if slide else -18) if a == 'toolsonly-luna' else (6, 6)
            target.annotate(f'{a}\n${cost:.4f}  •  {passes}/24',(cost,passes),xytext=offset,textcoords='offset points',fontsize=11 if slide else 7.5,weight='bold' if a in ('eager-luna','selective-sol','codex-sol') else 'normal')
    zero.set_xlim(-.03,.8);zero.set_xticks([0],['$0']);zero.set_ylim(0,21);zero.set_yticks(range(0,21,3));zero.set_ylabel('Provisional passes / 24');zero.grid(axis='y',alpha=.2);zero.set_title('Zero model\ncost',fontsize=12 if slide else 9)
    ax.set_xscale('log');ax.set_xlim(.0009,.33);ax.tick_params(axis='y',left=False,labelleft=False);ax.grid(alpha=.2);ax.set_xlabel('Realized model / relay USD per trial (mean; log scale)');ax.set_title('Paid model arms',fontsize=12 if slide else 9)
    fig.suptitle('Cost versus passes: all eight arms',fontsize=22 if slide else 14,weight='bold')
    fig.text(.13,.13,'Same Luna: eager 16/24 vs selective 10/24  •  Same Sol: selective 18/24 vs Codex 9/24',fontsize=13 if slide else 8.4,weight='bold')
    fig.text(.13,.075,'n=24 per arm, one replicate; pre-adjudication and pre-verifier-fix. Model prices differ; infrastructure excluded.',fontsize=10 if slide else 7.5,color='#555')
    name='cost_passes_slide' if slide else 'cost_passes'
    fig.savefig(HERE/f'{name}.png',dpi=150 if slide else 220);fig.savefig(HERE/f'{name}.pdf');plt.close(fig)


def fig_cost():
    cost_plot()

def fig_cases():
    tasks=['t_8af6dc1f77b0','t_72fd1591ed83']; arms=['eager-luna','codex-sol','selective-sol']
    fig=plt.figure(figsize=(14,8)); gs=fig.add_gridspec(2,4,width_ratios=[1.1,1.2,1.25,1.4],left=.17,right=.97,top=.86,bottom=.14,hspace=.55,wspace=.42)
    for i,task in enumerate(tasks):
        for j,(key,title) in enumerate([('cost_usd','Realized USD'),('in_tokens','Input tokens'),('out_tokens','Output tokens'),('actions','Tool / shell calls')]):
            ax=fig.add_subplot(gs[i,j]); rows=[D[task,a] for a in arms]; vals=[val(r,key) for r in rows]
            # One stack per arm: failed actions are a subset of calls, repeats overlap both.
            for k,(a,r,v) in enumerate(zip(arms,rows,vals)):
                if v is None:
                    ax.text(.02,k,'N/A',transform=ax.get_yaxis_transform(),va='center',fontsize=8); continue
                if key=='actions':
                    fail=val(r,'failed_actions'); repeat=len(repeated_sequences(task,a)); ok=v-fail
                    ax.barh(k,ok,color=COL[a],height=.55); ax.barh(k,fail,left=ok,color='#bd3f3c',height=.55)
                    label=f'{int(ok)} ok + {int(fail)} failed; {int(repeat)} repeat*'
                else:
                    ax.barh(k,v,color=COL[a],height=.55); label=f'${v:.4f}' if key=='cost_usd' else f'{v:,.0f}'
                ax.text(v,k,'  '+label,va='center',fontsize=7.4)
            vmax=max((x for x in vals if x is not None),default=1); ax.set_xlim(0,(vmax if vmax else 1)*1.7); ax.invert_yaxis()
            ax.set_yticks(range(3), [f"{a}  {'PASS' if D[task,a]['reward']=='1' else 'FAIL'}" for a in arms] if j==0 else [])
            ax.grid(axis='x',alpha=.18); ax.set_axisbelow(True)
            if i==0: ax.set_title(title,fontsize=10,weight='bold')
            if j==0: ax.set_ylabel(('S0 lifecycle\n'+task) if i==0 else ('S1 owner\n'+task),fontsize=9,weight='bold',labelpad=10)
    fig.suptitle('Matched tasks: what the higher-cost arms actually did',fontsize=15,weight='bold')
    fig.text(.17,.07,'All 6 selected trials: cost, input/output tokens and call counts available (6/6). Tokens are trial-level provider telemetry, not apportioned to events.',fontsize=8.5)
    fig.text(.17,.035,'*Repeat = same full command or same tool + arguments (except reason); overlaps calls and is not necessarily waste. Protocol errors excluded.',fontsize=8.5)
    fig.savefig(HERE/'matched_behavior.png',dpi=180); fig.savefig(HERE/'matched_behavior.pdf'); plt.close(fig)


def lua_evidence():
    result={}
    for arm in ('eager-luna','selective-luna'):
        counts=Counter()
        for r in [x for x in load.trials() if x['arm']==arm]:
            key=load.key(r['task']); required=set().union(*(set(x['evidence_requirements']) for x in key['required_findings'])) if key['required_findings'] else set()
            if not required: continue
            ret=load.jl(load.trusted(r['dir'])/'steward/retrieval.jsonl')
            pre={x.get('kind') for x in ret if x.get('phase')=='initial' and x.get('kind')!='scope_index'}
            fetched={x.get('kind') for x in ret if x.get('phase')=='fetch' and x.get('outcome')=='ok'}
            g=load.jd(r['dir']/'verifier/grade.json'); cited={k for f in g['findings'] for c in f['citations'] if c['status']=='resolved' for k in c['kinds']}
            counts['required']+=len(required); counts['pre']+=len(required&pre); counts['fetch_only']+=len((required&fetched)-pre); counts['cited']+=len(required&cited)
        result[arm]=counts
    assert all(x['required']==68 for x in result.values())
    return result


def fig_luna():
    arms=['eager-luna','selective-luna']; ev=lua_evidence()
    pairs=Counter((D[t,arms[0]]['reward'],D[t,arms[1]]['reward']) for t in {r['task'] for r in T})
    fig=plt.figure(figsize=(7,7.3)); gs=fig.add_gridspec(3,1,height_ratios=[.65,1,1.45],left=.18,right=.96,top=.90,bottom=.09,hspace=.7)
    ax=fig.add_subplot(gs[0]);left=0
    for name,n,c in [('both pass',pairs['1','1'],'#318b56'),('eager only',pairs['1','0'],'#397eb9'),('selective only',pairs['0','1'],'#e19a51'),('neither',pairs['0','0'],'#929292')]:
        ax.barh(0,n,left=left,color=c,height=.45,label=name);ax.text(left+n/2,0,str(n),ha='center',va='center',color='white',fontsize=9,weight='bold');left+=n
    ax.set_xlim(0,24);ax.set_yticks([]);ax.set_xlabel('Paired tasks (n=24)',fontsize=8);ax.set_title('(a) Eager 16/24 vs selective 10/24',fontsize=10,weight='bold');ax.legend(loc='upper center',bbox_to_anchor=(.5,-.44),ncol=4,fontsize=7,frameon=False)
    ax=fig.add_subplot(gs[1]);y=np.arange(2);pre=[ev[a]['pre'] for a in arms];fetch=[ev[a]['fetch_only'] for a in arms];cited=[ev[a]['cited'] for a in arms]
    ax.barh(y-.16,pre,height=.27,color='#4b8bc2',label='preloaded');ax.barh(y-.16,fetch,left=pre,height=.27,color='#89c7e0',label='fetched only');ax.barh(y+.16,cited,height=.27,color='#287c61',label='cited + resolved')
    for i in range(2):
        ax.text(pre[i]+fetch[i]+1,i-.16,f'{pre[i]} + {fetch[i]}',va='center',fontsize=8);ax.text(cited[i]+1,i+.16,str(cited[i]),va='center',fontsize=8)
    ax.set_xlim(0,77);ax.set_yticks(y,['eager-luna','selective-luna'],fontsize=8);ax.invert_yaxis();ax.set_xlabel('Required task–kind pairs (68 over 20 seeded tasks)',fontsize=8);ax.set_title('(b) Evidence: common denominator',fontsize=10,weight='bold');ax.legend(loc='upper center',bbox_to_anchor=(.5,-.38),ncol=3,fontsize=7,frameon=False)
    ax=fig.add_subplot(gs[2]);ax.axis('off')
    lines=[('(c) S0 t_33e43a00a706: eager pass / selective fail','#2563a5',True),
           ('Eager [1] reports lifecycle issue using preloaded IDs.','#222',False),
           ('Selective [1]: “evidence was not available”; no tool calls.','#222',False),
           ('S1 t_d841ac719ab9: eager fail / selective pass','#b45c21',True),
           ('Eager [1] reports a concern; extra awaits review.','#222',False),
           ('Selective [5] rejected; [6] retries; [26] empty final.','#222',False)]
    for i,(line,color,bold) in enumerate(lines): ax.text(0,1-i*.145,line,transform=ax.transAxes,color=color,fontsize=8.3,weight='bold' if bold else 'normal',va='top')
    fig.suptitle('Same-model Luna: evidence policy and outcome',fontsize=12,weight='bold')
    fig.text(.18,.045,'Delivered kinds include missing-marked items; citations are resolved in any finding.',fontsize=7)
    fig.text(.18,.02,'One replicate; provisional, pre-adjudication and pre-verifier-fix. Mechanisms are hypotheses.',fontsize=7,color='#555')
    fig.savefig(HERE/'luna_eager_selective.png',dpi=220);fig.savefig(HERE/'luna_eager_selective.pdf');plt.close(fig)


def fig_luna_slide():
    arms=['eager-luna','selective-luna']; ev=lua_evidence()
    pairs=Counter((D[t,arms[0]]['reward'],D[t,arms[1]]['reward']) for t in {r['task'] for r in T})
    fig=plt.figure(figsize=(16,9));gs=fig.add_gridspec(2,2,height_ratios=[1,1],left=.09,right=.94,top=.82,bottom=.14,hspace=.55,wspace=.37)
    ax=fig.add_subplot(gs[0,0]); left=0
    for name,n,c in [('Both pass',pairs['1','1'],'#318b56'),('Eager only',pairs['1','0'],'#397eb9'),('Selective only',pairs['0','1'],'#e19a51'),('Neither',pairs['0','0'],'#929292')]:
        ax.barh(0,n,left=left,color=c,height=.5,label=name);ax.text(left+n/2,0,str(n),ha='center',va='center',fontsize=18,weight='bold',color='white');left+=n
    ax.set_xlim(0,24);ax.set_yticks([]);ax.set_xlabel('24 paired tasks',fontsize=15);ax.set_title('Eager 16/24   |   Selective 10/24',fontsize=18,weight='bold');ax.legend(loc='upper center',bbox_to_anchor=(.5,-.22),ncol=2,fontsize=12)
    ax=fig.add_subplot(gs[0,1]); y=np.arange(2);pre=[ev[a]['pre'] for a in arms];fetch=[ev[a]['fetch_only'] for a in arms];cited=[ev[a]['cited'] for a in arms]
    ax.barh(y-.15,pre,height=.25,color='#4b8bc2',label='preloaded');ax.barh(y-.15,fetch,left=pre,height=.25,color='#89c7e0',label='fetched only');ax.barh(y+.15,cited,height=.25,color='#287c61',label='cited + verified')
    for i in range(2):
        ax.text(pre[i]+fetch[i]+1,i-.15,f'{pre[i]} + {fetch[i]}',va='center',fontsize=13);ax.text(cited[i]+1,i+.15,str(cited[i]),va='center',fontsize=13)
    ax.set_xlim(0,80);ax.set_yticks(y,['Eager Luna','Selective Luna'],fontsize=13);ax.invert_yaxis();ax.set_xlabel('68 required task–kind pairs',fontsize=13);ax.set_title('Evidence: shared denominator',fontsize=18,weight='bold');ax.legend(fontsize=11,loc='upper center',bbox_to_anchor=(.5,-.22),ncol=2)
    ax=fig.add_subplot(gs[1,:]);ax.axis('off')
    ax.text(0,.94,'A selective miss: t_33e43a00a706',fontsize=19,weight='bold',color='#2563a5')
    ax.text(0,.68,'Eager [1]: lifecycle finding with preloaded evidence → pass',fontsize=16)
    ax.text(0,.45,'Selective [1]: “evidence was not available”; zero tool calls → fail',fontsize=16)
    ax.text(0,.12,'Counterexample: clean t_d841ac719ab9 — selective passes; eager extra pending review.',fontsize=15,color='#95520e')
    fig.suptitle('Same Luna model, different evidence policy',fontsize=25,weight='bold')
    fig.text(.09,.045,'One replicate per task; scores provisional and pre-adjudication. Delivered includes missing-marked evidence; association is not causal proof.',fontsize=11,color='#555')
    fig.savefig(HERE/'luna_eager_selective_slide.png',dpi=140);fig.savefig(HERE/'luna_eager_selective_slide.pdf');plt.close(fig)


def fig_cost_slide():
    cost_plot(slide=True)


def taxonomy():
    """Independent, overlapping observation flags; indices refer to native transcript seq or Codex JSONL line."""
    out=[]
    byactions=defaultdict(list)
    for a in A: byactions[(a['task'],a['arm'])].append(a)
    for key,r in sorted(R.items()):
        task,arm=key; t=r['dir']; tr=D[key]; grade=load.jd(t/'verifier/grade.json'); v3=grade['scores']['final-score-v3']; acts=byactions[key]
        unresolved=[(f['index'],i,c['status']) for f in grade['findings'] for i,c in enumerate(f['citations']) if c['status']!='resolved']
        protocol=[a['seq'] for a in acts if a['kind']=='reply_rejected']
        failed=[a['seq'] for a in acts if a['kind'] in ('tool','shell') and a['ok']=='False']
        repeat=repeated_sequences(task, arm)
        output={'stage':r['stage'],'task':task,'arm':arm,'reward':tr['reward'],'grader_status':grade['status'],
                'unresolved_citation':bool(unresolved),'unresolved_finding_citation_indices':json.dumps(unresolved),
                'wrong_target_grain_scope':tr['failure_category'] in ('wrong_asset','wrong_field','wrong_family_label'),
                'wrong_target_basis':tr['failure_category'] if tr['failure_category'] in ('wrong_asset','wrong_field','wrong_family_label') else '',
                'protocol_rejection':bool(protocol),'protocol_rejection_indices':','.join(protocol),
                'failed_tool_or_shell':bool(failed),'failed_call_indices':','.join(failed),
                'exact_repeat':bool(repeat),'repeat_indices':json.dumps(repeat),
                'premature_stop_candidate':bool(arm in load.CODEX_ARMS | {'selective-luna', 'selective-sol', 'toolsonly-luna'} and tr['clean']=='0' and tr['failure_category']=='missed_no_finding' and not [a for a in acts if a['kind'] in ('tool','shell')]),
                'pending_review':bool(v3['components'].get('pending_extras') or v3['components'].get('pending_description_reviews')),
                'pending_extras':v3['components'].get('pending_extras',0),'pending_descriptions':v3['components'].get('pending_description_reviews',0),
                'scoring_value_mismatch':tr['failure_category']=='value_mismatch','primary_grade_category':tr['failure_category']}
        out.append(output)
    with (HERE/'taxonomy.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=out[0],lineterminator='\n');w.writeheader();w.writerows(out)
    return out


if __name__=='__main__':
    validate_telemetry()
    rows=taxonomy(); fig_cost();fig_cases();fig_luna();fig_luna_slide();fig_cost_slide()
    print('taxonomy rows',len(rows),'flags',dict(Counter(k for r in rows for k in ('unresolved_citation','wrong_target_grain_scope','protocol_rejection','failed_tool_or_shell','exact_repeat','premature_stop_candidate','pending_review','scoring_value_mismatch') if r[k])))
    print('Luna evidence:',{k:dict(v) for k,v in lua_evidence().items()})
