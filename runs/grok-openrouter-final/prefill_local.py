"""Collect the unchanged local calls while the hosted provider is at capacity."""
from src.matrix import load_items
from src.tiers import call_slm,preflight
from src.config import SELF_CONSISTENCY_K

if __name__=='__main__':
    preflight()
    items=load_items()
    for index,item in enumerate(items,1):
        for sample in range(SELF_CONSISTENCY_K): call_slm(item['query'],sample=sample)
        print(f'Local answers ready: {index}/{len(items)}',flush=True)
