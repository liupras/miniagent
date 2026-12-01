"""Small valid transcript request from the common Server export."""
import json
from pathlib import Path

def transcript_body(count=2):
    body=json.loads((Path(__file__).parent/'fixtures/unified_trial/civil-transcript.json').read_text(encoding='utf-8'))
    body['stateVersion']=42
    body['speechRecords']=body['speechRecords'][:count]
    for i,rec in enumerate(body['speechRecords']):
        role=['judge','plaintiff','defendant'][i%3]
        rec.update(sequence=i+1,role=role,participantId=next(p['participantId'] for p in body['participants'] if p['role']==role),text=['现在开庭。','请求停止侵权。','我方认为已经获得相关授权。'][i%3])
    return body
