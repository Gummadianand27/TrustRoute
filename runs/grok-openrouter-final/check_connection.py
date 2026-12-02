"""Read-only connectivity check; never prints a key or upstream error body."""
import json
import time
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from src.config import OPENROUTER_API_KEY
for index in range(3):
    request=Request('https://openrouter.ai/api/v1/key',headers={'Authorization':'Bearer '+OPENROUTER_API_KEY})
    try:
        with urlopen(request,timeout=30) as response: data=json.load(response)['data']
        print('Authenticated key check:', {k:data.get(k) for k in ['limit','limit_remaining','usage','is_free_tier']},flush=True)
    except HTTPError as exc:
        print('HTTP status:',exc.code,flush=True); exc.close()
    except URLError as exc:
        print('Connection failure:',type(exc.reason).__name__,str(exc.reason),flush=True)
    except TimeoutError:
        print('Connection timed out',flush=True)
    time.sleep(2)
