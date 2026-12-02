"""Exercise exact Server exports with real local MiniAgent services and a fake model."""
import json
import sys
from pathlib import Path
from pytest import MonkeyPatch
from app.test.test_unified_trial import Runner, client, endpoint, valid_output, PREFIX, HEADERS

root=Path(sys.argv[1]).resolve();passed=0
with MonkeyPatch.context() as monkeypatch:
    for path in sorted(root.glob('*.json')):
        if path.stem.endswith(('-snapshot','-case','-events','-initial','-final')) or '.response' in path.stem or path.stem in ('summary','civil-summary','criminal-summary'): continue
        body=json.loads(path.read_text(encoding='utf-8-sig'))
        runner=Runner([valid_output(path.stem,body)])
        api,_=client(monkeypatch,runner)
        response=api.post(PREFIX+endpoint(path.stem),json=body,headers=HEADERS)
        if response.status_code!=200:
            raise RuntimeError(path.stem+': '+response.text)
        path.with_name(path.stem+'.response.json').write_text(response.text,encoding='utf-8')
        passed+=1
print(f'MiniAgent local HTTP/service round trips passed: {passed}. Model Runner replaced; no external model or business DB used.')
