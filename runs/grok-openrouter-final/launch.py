"""Run the archived CLI with bounded retries for connection failures only.

No model, prompt, verifier, grader, or source-module files are changed.
"""
import json
import time
import io
import httpx
from pathlib import Path
from urllib.error import URLError, HTTPError
import src.openrouter as adapter

_http_client=httpx.Client(timeout=120.0)
def pooled_urlopen(request,timeout=120):
    """Preserve the request payload and adapter's status handling; reuse TLS sessions."""
    try:
        response=_http_client.request(request.get_method(),request.full_url,
            content=request.data,headers=dict(request.header_items()),timeout=timeout)
    except httpx.RequestError as exc:
        raise URLError(str(exc)) from None
    body=io.BytesIO(response.content)
    if response.status_code>=400:
        raise HTTPError(request.full_url,response.status_code,response.reason_phrase,None,body)
    return body

original_urlopen=pooled_urlopen
log_path=Path(__file__).resolve().parent/'output/connection-retries.jsonl'

def resilient_urlopen(request,timeout=120):
    for attempt in range(4):
        try:
            return original_urlopen(request,timeout=timeout)
        except URLError as exc:
            # HTTP statuses have their own policy in the unchanged adapter.
            if hasattr(exc,'code'): raise
            row={'time':time.time(),'attempt':attempt+1,'reason_type':type(exc.reason).__name__,
                 'reason':str(exc.reason)}
            with log_path.open('a',encoding='utf-8') as handle: handle.write(json.dumps(row)+'\n')
            print(f'Connection interruption ({type(exc.reason).__name__}); attempt {attempt+1}/4 failed.',flush=True)
            if attempt==3: raise
            time.sleep(3*(attempt+1))

adapter.urlopen=resilient_urlopen
original_request=adapter._request
def diagnosed_request(payload):
    response=original_request(payload)
    choices=response.get('choices') or []
    if response.get('error') or not choices or choices[0].get('error'):
        diagnostic={k:response.get(k) for k in ('id','model','provider','error','usage')}
        diagnostic['choice_error']=choices[0].get('error') if choices else None
        diagnostic['finish_reason']=choices[0].get('finish_reason') if choices else None
        from src.config import OPENROUTER_API_KEY
        safe=json.dumps(diagnostic,indent=2).replace(OPENROUTER_API_KEY,'[REDACTED]')
        (log_path.parent/'completion-error.json').write_text(safe,encoding='utf-8')
        with (log_path.parent/'provider-errors.jsonl').open('a',encoding='utf-8') as handle:
            handle.write(json.dumps({'time':time.time(),'response':json.loads(safe)})+'\n')
        print(safe,flush=True)
    return response
adapter._request=diagnosed_request
from src.main import main
if __name__=='__main__': main()
