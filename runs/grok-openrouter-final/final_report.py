"""Offline final report for the approved fresh historical-implementation rerun."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
ARCHIVE=ROOT/'archive/openrouter-adaptation-2026-09-20'

def read(path): return json.loads(path.read_text(encoding='utf-8'))
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def prepare():
    target=HERE/'run-manifest.json'
    if target.exists(): return
    source={str(p.relative_to(ARCHIVE)):sha(p) for p in (ARCHIVE/'src').glob('*.py')}
    for rel,value in source.items(): assert sha(HERE/rel)==value
    original={str(p.relative_to(ROOT)):sha(p) for p in list((ROOT/'src').glob('*.py'))+[ROOT/'data/queries.json']+list((ROOT/'output').glob('*')) if p.is_file()}
    archive_outputs={str(p.relative_to(ROOT)):sha(p) for p in (ARCHIVE/'output').glob('*') if p.is_file()}
    assert sha(HERE/'data/queries.json')==sha(ROOT/'data/queries.json')
    target.write_text(json.dumps(dict(recorded_utc=datetime.now(timezone.utc).isoformat(),
        source_sha256=source,protected_root_sha256=original,protected_archive_sha256=archive_outputs,
        dataset_sha256=sha(HERE/'data/queries.json'),source='Exact source copy of archived OpenRouter adaptation',
        cache_policy='Started with no copied cache or results; resume only calls made during this rerun',
        expected=dict(llm_provider='openrouter',llm_model='x-ai/grok-4.6',slm_provider='ollama',
                      slm_max_tokens=160,llm_max_tokens=320,self_consistency_k=3,headline_strictness=4)),indent=2),encoding='utf-8')
    print('Source-copy identity and protected-file hashes recorded.')

def canonical(value):
    from src.grader import normalize
    value=normalize(value)
    if re.fullmatch(r'-?\d[\d,]*(?:\.\d+)?',value):
        try: return str(Decimal(value.replace(',','')).normalize())
        except InvalidOperation: pass
    return value

def main():
    from src.matrix import load
    from src.grader import extract_answer,grade
    from src.verifier import should_escalate
    from src.report import CRITERION
    manifest=read(HERE/'run-manifest.json')
    for group in ['protected_root_sha256','protected_archive_sha256']:
        for rel,value in manifest[group].items(): assert sha(ROOT/rel)==value,rel
    for rel,value in manifest['source_sha256'].items(): assert sha(HERE/rel)==value,rel
    records=load(); data=read(HERE/'output/evaluation.json'); n=len(records)
    items=read(HERE/'data/queries.json')
    assert n==120 and {r['id'] for r in records}=={r['id'] for r in items}
    for key,value in manifest['expected'].items(): assert records[0]['provenance'][key]==value,(key,value)
    assert len({r['llm_generation_id'] for r in records})==n
    assert all(r['llm_cost_source']=='openrouter_usage' and r['llm_provider']=='openrouter' for r in records)
    details=[]
    for r in records:
        escalate,reason=should_escalate(r,r['slm_answer'],r['samples'],4)
        answers={'local':r['slm_answer'],'grok':r['llm_answer'],'router':r['llm_answer'] if escalate else r['slm_answer']}
        whole={k:canonical(extract_answer(a))==canonical(r['gold']) for k,a in answers.items()}
        reviewed=dict(whole)
        # Explicit, report-only semantic alias established in the earlier audit.
        if r['id']=='fac-08':
            for k,a in answers.items():
                if canonical(extract_answer(a))=='pacific ocean': reviewed[k]=True
        details.append(dict(id=r['id'],query=r['query'],gold=r['gold'],answers=answers,
            original_grade={k:grade(a,r['gold']) for k,a in answers.items()},whole_value_grade=whole,
            alias_adjusted_grade=reviewed,escalated=escalate,reason=reason,
            llm_generation_id=r['llm_generation_id'],llm_cost=r['llm_cost'],finish_reason=r['llm_finish_reason']))
    (HERE/'output/grading-audit.json').write_text(json.dumps(details,indent=2),encoding='utf-8')
    b=data['baseline']; c=data['headline']; s=data['all_slm']
    total=sum(r['llm_cost'] for r in records)
    routed=sum(r['llm_cost'] for r,d in zip(records,details) if d['escalated'])
    assert abs(total-b['cost_usd'])<1e-10 and abs(routed-c['cost_usd'])<1e-10
    conn=sqlite3.connect(f'file:{(HERE/"output/cache.sqlite").as_posix()}?mode=ro',uri=True)
    calls=[json.loads(row[0]) for row in conn.execute('select payload from calls')]; conn.close()
    counts=Counter(x['tier'] for x in calls)
    assert counts=={'slm':360,'llm':120},counts
    old=read(ARCHIVE/'output/evaluation.json')
    lines=['# Final report: Qwen + Grok 4.6 through OpenRouter','',
        f'Completed {records[0]["provenance"]["created_utc"]}. Fresh collection of all **120 questions**, using the earlier archived implementation and verifier. The Groq reconstruction and earlier results remain unchanged.',
        '', '## Executive result','',
        f'The configured router reduced modeled API serving cost by **{c["savings"]:.1%}**, from **${total:.5f}** for all-Grok to **${routed:.5f}** for the routed workload. It escalated **{sum(d["escalated"] for d in details)}/{n}** questions.',
        f'Under the original grader, router accuracy is **{c["accuracy"]:.1%}**, versus **{b["accuracy"]:.1%}** for Grok; the difference is **{(c["accuracy"]-b["accuracy"])*100:+.2f} percentage points**. This is an accuracy tradeoff, not a claim of lossless savings.',
        '', '## Accuracy and grading audit','',
        '| Strategy | Original grader | Whole-value match | Whole-value plus reviewed Pacific Ocean alias | API serving cost |',
        '|---|---:|---:|---:|---:|']
    for key,label,cost in [('grok','All Grok',total),('local','All local',0.0),('router','Router, level 4',routed)]:
        scores=[sum(d[g][key] for d in details) for g in ['original_grade','whole_value_grade','alias_adjusted_grade']]
        lines.append(f'| {label} | {scores[0]}/{n} | {scores[1]}/{n} | {scores[2]}/{n} | ${cost:.5f} |')
    local_errors=sum(not d['alias_adjusted_grade']['router'] and not d['escalated'] for d in details)
    fallback_errors=sum(not d['alias_adjusted_grade']['router'] and d['escalated'] for d in details)
    lines += ['', f'The audited router errors comprise {local_errors} wrong answers accepted locally and {fallback_errors} incorrect Grok fallback answers. Reference labels are retained, including the previously noted wording ambiguity in gsm-0037; no question was removed to improve the headline.']
    lines += ['', 'Whole-value matching compares the entire extracted answer instead of accepting a correct substring inside a wrong answer or unfinished explanation. The report-only alias accepts Pacific Ocean for Pacific. It changes no routing decision, source code, saved gold, or original benchmark score. Other valid wording variants can require further semantic review; whole-value matching is not a universal semantic judge.',
        '', '## Money: benchmark collection versus serving','',
        f'- Recorded cost of collecting the {n} new Grok answers: **${total:.5f}**, summed from OpenRouter `usage.cost` receipts.',
        f'- Modeled cost to serve these same questions with the router: **${routed:.5f}**. This selects the receipts for escalated questions; it is not a second charge incurred by offline evaluation.',
        f'- Modeled serving reduction: **${total-routed:.5f}**, or **{c["savings"]:.1%}**.',
        '- The benchmark deliberately calls Grok on every question to measure its comparator. It does not itself avoid those calls. Local API cost is zero in this accounting; hardware and electricity are excluded.',
        '- Collection spanned paused/resumed sessions following provider-capacity errors and connection resets. Completed calls were cached and resumed. Costs above cover received successful-call receipts, not an account-balance reconciliation; an interrupted request without a receipt cannot be independently accounted for here.',
        '- Future costs depend on traffic mix, response lengths, provider pricing, and upstream caching. These are measured receipt-based comparisons for this run, not a guaranteed monthly saving.',
        '', '## Configuration and comparability','',
        '- Local: qwen3.5:4b via Ollama, think=False, 160 requested output tokens.',
        '- Hosted: x-ai/grok-4.6 via OpenRouter, 320 requested output tokens.',
        '- Same system prompt, temperature 0 for primary answers, 0.7 for the two additional local samples, three total samples, verifier level 4.',
        '- Same 120-item dataset: 72 easy, 30 medium, 18 hard; 80 authored (20 printed examples plus 60 exercise-completion items) and 40 GSM8K items.',
        '- No experimental 512-token prompts, new verifier, or holdout questions were substituted into this rerun.',
        '- A separate launcher added HTTP connection pooling, bounded connection retries, and diagnostics. Local and hosted calls were collected independently into the cache before offline matrix assembly. These operational changes do not change the copied generation/routing code or requested model parameters.',
        '', '| Run | Router original-grader accuracy | All-Grok original-grader accuracy | Serving savings |', '|---|---:|---:|---:|',
        f'| Archived run | {old["headline"]["accuracy"]:.1%} | {old["baseline"]["accuracy"]:.1%} | {old["headline"]["savings"]:.1%} |',
        f'| Fresh rerun | {c["accuracy"]:.1%} | {b["accuracy"]:.1%} | {c["savings"]:.1%} |',
        '', 'A fresh stochastic rerun need not reproduce the earlier 69.6% saving exactly. These questions have been evaluated before; this is a replication benchmark, not a new held-out generalization result.',
        '', '## Latency and statistical context','',
        f'Median stored serving latency: all-Grok **{b["p50"]:.2f}s**, local alone **{s["p50"]:.2f}s**, router including local samples and any escalation **{c["p50"]:.2f}s**.',
        f'Original-grader router accuracy bootstrap 95% interval: **{c["ci"][0]:.1%}–{c["ci"][1]:.1%}**. Retention relative to Grok: **{c["retention"]:.3f}**; interval **{c["retention_ci"][0]:.3f}–{c["retention_ci"][1]:.3f}**.',
        'These intervals follow the archived evaluator and its original grader. They do not prove zero accuracy loss or represent a production population.',
        '', '## Original tutorial criterion','', CRITERION,
        f'Result: **{"SUPPORTED" if c["retention_ci"][0]>=.9 and c["llm_rate"]<=.2 else "NOT MET"}**. User acceptance of a practical savings/accuracy tradeoff is distinct from passing this stricter tutorial criterion.',
        '', '## Receipt checks','',
        f'Validated 120 unique dataset IDs and generation IDs; cache contains {counts["llm"]} hosted and {counts["slm"]} local responses. Every hosted result has OpenRouter cost evidence.',
        f'Provider labels observed: {dict(Counter(r.get("llm_upstream_provider") for r in records))}.',
        f'Finish reasons: {dict(Counter(r["llm_finish_reason"] for r in records))}. Completion-token counts above the requested 320: {sum(r["llm_out_tok"]>320 for r in records)}. Cost uses receipts rather than assuming 320 caps all billed tokens.',
        '', '## Router errors under whole-value/alias grading','']
    for d in details:
        if d['alias_adjusted_grade']['router']: continue
        lines += [f'### {d["id"]}', '', d['query'], '',f'Gold: `{d["gold"]}`. Escalated: {d["escalated"]}; reason: {d["reason"] or "accepted"}.','', '```text', d['answers']['router'], '```','']
    lines += ['## Deliverables and integrity','',
        f'Dataset SHA-256: `{manifest["dataset_sha256"]}`.',
        'All copied source files match the archived implementation byte-for-byte. Protected reconstruction and archived outputs passed SHA-256 verification.',
        'Files: final-report.md, final-summary.json, grading-audit.json, results.json, evaluation.json, leaderboard.md, deferral_curve.png, cache.sqlite. The run manifest records provenance and protected hashes; no credentials are included in these artifacts.']
    (HERE/'output/final-report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    summary=dict(n=n,model='x-ai/grok-4.6',provider='openrouter',
        original_grader_accuracy=c['accuracy'],baseline_original_grader_accuracy=b['accuracy'],
        router_audited_correct=sum(d['alias_adjusted_grade']['router'] for d in details),
        baseline_audited_correct=sum(d['alias_adjusted_grade']['grok'] for d in details),
        savings=c['savings'],baseline_recorded_cost=total,router_modeled_cost=routed,
        escalation_count=sum(d['escalated'] for d in details),baseline_preserved=True)
    (HERE/'output/final-summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--prepare',action='store_true'); args=parser.parse_args()
    prepare() if args.prepare else main()
