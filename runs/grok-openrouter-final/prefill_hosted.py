"""Collect only the original hosted calls; can run beside local collection."""
import launch  # bounded connection retries and sanitized diagnostics
import json
import time
from pathlib import Path
from src.matrix import load_items
from src.tiers import call_llm
from src.config import require_keys

if __name__=='__main__':
    require_keys()
    items=load_items()
    consecutive=0
    failed=[]
    for index,item in enumerate(items,1):
        try:
            call_llm(item['query'])
            consecutive=0
            print(f'Hosted answers ready: {index}/{len(items)}',flush=True)
        except RuntimeError as exc:
            detail_path=Path(__file__).resolve().parent/'output/completion-error.json'
            detail=json.loads(detail_path.read_text()) if detail_path.exists() else {}
            if 'completion error' not in str(exc) or (detail.get('error') or {}).get('metadata',{}).get('error_type')!='provider_unavailable':
                raise SystemExit(str(exc)) from None
            failed.append(item['id']); consecutive+=1
            if consecutive>=3:
                raise SystemExit('Provider unavailable on three consecutive questions; stopping hosted collection.')
            time.sleep(5)
    if failed: raise SystemExit(f'Incomplete hosted collection; retry missing items later: {failed}')
