"""Smoke-test unified trial exports against configured real MiniAgent models.

Uses the real app lifespan, routes, services, factory and Runner. No mock model.
Evidence contains request/response data and status, never internal tokens.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path
from time import perf_counter
from fastapi.testclient import TestClient
from app.core.config import settings

PREFIX = "/api/v3/integrations/virtual-court"


def route(name):
    if 'verdict' in name: return '/criminal/verdict'
    if 'transcript' in name: return '/common/transcript/generate'
    domain=name.split('-')[0]
    if 'judge' in name: return f'/{domain}/interaction/judge/decision'
    return f'/{domain}/interaction/participant/'+('intent' if 'intent' in name else 'speech')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', help='Use an already running MiniAgent instance without opening another business database.')
    parser.add_argument('--fixtures',type=Path,default=Path('app/test/fixtures/unified_trial'))
    parser.add_argument('--only',nargs='+',help='Retest selected fixture names, without the .json extension.')
    parser.add_argument('--output',type=Path,default=Path('Temp')/('unified-trial-live-'+datetime.now().strftime('%Y%m%d-%H%M%S')))
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    token=settings.virtual_court_internal_service_token.get_secret_value()
    if not token: raise RuntimeError('Internal service token is not configured.')
    statuses=[]
    if args.base_url:
        import httpx
        context = httpx.Client(base_url=args.base_url, timeout=240)
    else:
        from app.main import app
        context = TestClient(app, raise_server_exceptions=False)
    with context as client:
        for path in sorted(args.fixtures.glob('*.json')):
            if path.stem.endswith(('-snapshot','-case','-events','-initial','-final')) or '.response' in path.stem or path.stem in ('summary','civil-summary','criminal-summary'): continue
            if args.only and path.stem not in args.only: continue
            body=json.loads(path.read_text(encoding='utf-8-sig'));start=perf_counter()
            response=client.post(PREFIX+route(path.stem),json=body,headers={'Authorization':'Bearer '+token})
            args.output.joinpath(path.name).write_bytes(path.read_bytes())
            args.output.joinpath(path.stem+'.response.json').write_text(response.text,encoding='utf-8')
            statuses.append(dict(name=path.stem,status=response.status_code,seconds=round(perf_counter()-start,2)))
            args.output.joinpath('summary.json').write_text(json.dumps(statuses,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            print(path.stem,response.status_code,flush=True)
    print('Evidence:',args.output.resolve(),flush=True)
    return 0 if statuses and all(row['status']==200 for row in statuses) else 1

if __name__=='__main__': raise SystemExit(main())
