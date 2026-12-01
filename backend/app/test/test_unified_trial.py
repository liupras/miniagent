"""Step 5: exact Server trial exports through real MiniAgent routes/services.

Only the model Runner is replaced. Fixtures come from TrialCase.ContractTests.
"""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.api.integrations.errors import register_integration_exception_handlers
from app.api.integrations.virtual_court.investigation import router as civil_router
from app.api.integrations.virtual_court.criminal_interaction import router as criminal_router
from app.api.integrations.virtual_court.interaction_judge import router as judge_router
from app.api.integrations.virtual_court.criminal_verdict import router as verdict_router
from app.api.integrations.virtual_court.transcript import router as transcript_router
from app.core.config import settings
from app.runtime.agent.execution import AgentExecution
from app.schemas.integrations.virtual_court.participant_interaction import ParticipantInteractionRequest
from app.schemas.integrations.virtual_court.interaction_judge import JudgeDecisionRequest
from app.schemas.integrations.virtual_court.criminal_verdict import CriminalVerdictRequest
from app.schemas.integrations.virtual_court.transcript import TranscriptGenerateRequestV3
from app.services.virtual_court.investigation_service import InvestigationAgentService
from app.services.virtual_court.criminal_interaction_service import CriminalInteractionService
from app.services.virtual_court.interaction_judge_service import InteractionJudgeService
from app.services.virtual_court.criminal_verdict_service import CriminalVerdictService
from app.services.virtual_court.transcript_service import TranscriptService

ROOT=Path(__file__).parent/'fixtures/unified_trial'
PREFIX='/api/v3/integrations/virtual-court'
HEADERS={'Authorization':'Bearer unified-trial-test'}
SAMPLES=sorted(p.stem for p in ROOT.glob('*.json'))


def load(name):
    return json.loads((ROOT/(name+'.json')).read_text(encoding='utf-8'))


def model(name):
    if 'verdict' in name: return CriminalVerdictRequest
    if 'transcript' in name: return TranscriptGenerateRequestV3
    if 'judge' in name: return JudgeDecisionRequest
    return ParticipantInteractionRequest


def endpoint(name):
    if 'verdict' in name: return '/criminal/verdict'
    if 'transcript' in name: return '/common/transcript/generate'
    kind=name.split('-')[0]
    if 'judge' in name: return f'/{kind}/interaction/judge/decision'
    return f'/{kind}/interaction/participant/'+('intent' if 'intent' in name else 'speech')


def valid_output(name,body):
    if 'verdict' in name:
        case=body['basis']['caseContent']
        return {'status':'decision','decision':{
            'findings':[dict(focusId=f['focusId'],conclusion='依据本次正式发言核定。',supportRefs=[],contraryRefs=[]) for f in case['disputeFocuses']],
            'chargeDecisions':[dict(chargeId=c['chargeId'],outcome='acquitted',reason='本测试材料不足。',dispositionText='',legalSourceIds=c['legalSourceIds'],basisRefs=[]) for c in case['criminal']['charges']],
            'pronouncementText':'本次为教学模拟宣判。'}}
    if 'transcript' in name:
        return {'records':[{'sequence':r['sequence'],'text':r['text']} for r in body['speechRecords']]}
    if 'judge' in name: return {'decision':'handoff','reason':'由人工法官决定下一步。'}
    if 'intent' in name: return {'decision':'pass'}
    result={'speech':'仅依据已提供的材料发表意见。'}
    if name.startswith('criminal') and 'witness' not in name: result['evidenceGroupIds']=[]
    return result


class Runner:
    def __init__(self,outputs): self.outputs=iter(outputs);self.calls=[]
    async def execute(self,**kwargs):
        self.calls.append(kwargs)
        return AgentExecution(json.dumps(next(self.outputs),ensure_ascii=False))


class Factory:
    def __init__(self,runner): self.runner=runner;self.names=[]
    async def get_runner_by_name(self,name): self.names.append(name);return self.runner


def client(monkeypatch,runner):
    monkeypatch.setattr(settings,'virtual_court_internal_service_token',SecretStr('unified-trial-test'))
    factory=Factory(runner)
    app=FastAPI()
    register_integration_exception_handlers(app)
    app.state.container=SimpleNamespace(
        investigation_agent_service=InvestigationAgentService(factory),
        criminal_interaction_service=CriminalInteractionService(factory),
        interaction_judge_service=InteractionJudgeService(factory),
        criminal_verdict_service=CriminalVerdictService(factory),
        transcript_service=TranscriptService(factory))
    for r in (civil_router,criminal_router,judge_router,verdict_router,transcript_router): app.include_router(r,prefix=PREFIX)
    return TestClient(app),factory


@pytest.mark.parametrize('name',SAMPLES)
def test_exact_server_export_round_trip(name):
    body=load(name)
    parsed=model(name).model_validate(body)
    assert parsed.model_dump(mode='json',exclude_unset=True)==body
    raw=json.dumps(body)
    assert 'isSimulated' not in raw and 'casePackage' not in raw and 'procedureVersionId' not in raw


@pytest.mark.parametrize('name',SAMPLES)
def test_actual_route_service_and_model_projection(monkeypatch,name):
    body=load(name);out=valid_output(name,body)
    runner=Runner([out]);api,factory=client(monkeypatch,runner)
    result=api.post(PREFIX+endpoint(name),json=body,headers=HEADERS)
    assert result.status_code==200,result.text
    response=result.json()
    assert len(runner.calls)==1
    query=json.loads(runner.calls[0]['query'])
    assert 'roomEpoch' not in query and 'caseRevisionId' not in query
    if 'transcript' in name:
        assert response=={'stateVersion':body['stateVersion'],**out}
        assert query=={'records':[{'sequence':r['sequence'],'text':r['text']} for r in body['speechRecords']]}
        assert '庭前独有观点' not in json.dumps(query,ensure_ascii=False)
    elif 'verdict' in name:
        assert response['basisSha256']==body['basisSha256']
        assert query=={'basis':body['basis']}
    else:
        for key in ('callId','roomEpoch','stepRunId','sourceStateVersion','investigationId','decisionRevision'):
            assert response[key]==body[key]
        if 'summary' in name:
            assert 'caseContent' not in query
            assert query['speechRecords']==[{'role':r['role'],'text':r['text'],'speechKind':r['speechKind'],'evidenceGroupCount':len(r['evidenceGroupIds'])} for r in body['speechRecords']]
        elif 'witness' in name:
            assert 'criminal' not in query['caseContent'] and 'partyPositions' not in query['caseContent']
            profile=query['witnessProfiles'][0]
            assert {m['materialId'] for g in query['caseContent']['evidenceGroups'] for m in g['materials']}==set(profile['statementMaterialIds'])
        else:
            assert query['caseContent']==body['caseContent']
        if 'summary' in name: assert query['speechRecords']==[{'role':r['role'],'text':r['text'],'speechKind':r['speechKind'],'evidenceGroupCount':len(r['evidenceGroupIds'])} for r in body['speechRecords']]
    assert len(factory.names)==1


@pytest.mark.parametrize('name',SAMPLES)
def test_auth_and_old_wire_shape_rejected_before_agent(monkeypatch,name):
    body=load(name);runner=Runner([]);api,_=client(monkeypatch,runner)
    assert api.post(PREFIX+endpoint(name),json=body).status_code==401
    bad=copy.deepcopy(body)
    key='speechRecords'
    holder=bad['basis'] if 'verdict' in name else bad
    holder['records']=holder.pop(key)
    assert api.post(PREFIX+endpoint(name),json=bad,headers=HEADERS).status_code==422
    assert not runner.calls


@pytest.mark.parametrize('name',SAMPLES)
def test_record_identity_and_order_are_authoritative(name):
    body=load(name);holder=body['basis'] if 'verdict' in name else body
    assert holder['speechRecords']
    holder['speechRecords'][0]['participantId']='unknown-participant'
    with pytest.raises(ValidationError): model(name).model_validate(body)
    body=load(name);holder=body['basis'] if 'verdict' in name else body
    holder['speechRecords'].append(copy.deepcopy(holder['speechRecords'][0]))
    with pytest.raises(ValidationError): model(name).model_validate(body)


@pytest.mark.parametrize('name',['civil-speech','criminal-speech','civil-civil_investigation-judge','criminal-verdict','civil-transcript'])
def test_invalid_model_output_repaired_once(monkeypatch,name):
    body=load(name);runner=Runner([{},valid_output(name,body)]);api,_=client(monkeypatch,runner)
    result=api.post(PREFIX+endpoint(name),json=body,headers=HEADERS)
    assert result.status_code==200,result.text
    assert len(runner.calls)==2
    assert runner.calls[1]['history'][0]['content']==runner.calls[0]['query']


@pytest.mark.parametrize('name',['civil-speech','criminal-speech','civil-civil_investigation-judge','criminal-verdict','civil-transcript'])
def test_persistent_bad_model_output_returns_error(monkeypatch,name):
    runner=Runner([{},{}]);api,_=client(monkeypatch,runner)
    result=api.post(PREFIX+endpoint(name),json=load(name),headers=HEADERS)
    assert result.status_code==502,result.text
    assert len(runner.calls)==2


def test_transcript_budget_includes_common_metadata():
    body=load('civil-transcript')
    body['caseInfo']['summary']='x'*64001
    with pytest.raises(ValidationError): TranscriptGenerateRequestV3.model_validate(body)


def test_prompts_name_prepared_and_accepted_content_correctly():
    rows=json.loads((Path(__file__).parents[1]/'infra/db/seed/agent.json').read_text(encoding='utf-8'))
    names={'virtual_court_civil_investigation_party_intent','virtual_court_civil_investigation_party_speech','virtual_court_civil_investigation_judge','virtual_court_criminal_intent','virtual_court_criminal_party_speech','virtual_court_criminal_judge','virtual_court_criminal_verdict'}
    for r in rows:
        if r['name'] in names:
            prompt=r['system_prompt']
            assert 'caseContent' in prompt and 'speechRecords' in prompt
            assert 'case_context' not in prompt and 'caseContext' not in prompt
    for name in ('case-contract.schema.json','criminal-ai-request-v1.schema.json','criminal-verdict-request-v1.schema.json'):
        canonical=Path('D:/project/VirtualCourt/Docs/Contracts')/name
        if canonical.exists():
            assert json.loads(canonical.read_text(encoding='utf-8'))==json.loads((Path(__file__).parents[1]/'schemas/integrations/virtual_court/contracts'/name).read_text(encoding='utf-8'))


def test_smoke_paths_are_registered_on_actual_app():
    from app.main import app
    from scripts.probe_unified_trial import route, PREFIX as smoke_prefix
    paths=app.openapi()['paths']
    for name in SAMPLES:
        assert smoke_prefix+route(name) in paths
        assert 'post' in paths[smoke_prefix+route(name)]


def test_summary_model_never_receives_unspoken_case_details():
    from app.api.integrations.virtual_court.participant_contract import criminal_request
    from app.services.virtual_court.criminal_interaction_service import model_input
    body=load('criminal-summary-prosecutor')
    body['caseContent']['caseInfo']['summary']='案卷中未在庭上宣读的独有细节'
    request=criminal_request(ParticipantInteractionRequest.model_validate(body),'summary_speech')
    projected=model_input(request)
    assert 'caseContent' not in projected and 'witnessProfiles' not in projected
    assert projected['presentedEvidenceGroupCount']==len(request.interaction['presentedEvidenceGroupIds'])
    assert all('participantId' not in r and 'evidenceGroupIds' not in r for r in projected['speechRecords'])
    assert '案卷中未在庭上宣读的独有细节' not in json.dumps(projected,ensure_ascii=False)
    assert projected['speechRecords']==[{'role':r['role'],'text':r['text'],'speechKind':r['speechKind'],'evidenceGroupCount':len(r['evidenceGroupIds'])} for r in body['speechRecords']]


def test_judge_action_name_in_decision_is_rejected_with_specific_field():
    from app.services.virtual_court.interaction_judge_validator import bind_judge_decision
    from app.services.virtual_court.exceptions import InvestigationInvalidResponseError
    request=JudgeDecisionRequest.model_validate(load('civil-civil_investigation-judge'))
    invalid={'decision':'invite_participant','action':{'participantId':'irrelevant'},'utterance':{'mode':'text','text':'请发言。'}}
    with pytest.raises(InvestigationInvalidResponseError) as error:
        bind_judge_decision(json.dumps(invalid),request)
    assert error.value.params['field']=='decision'


def test_summary_model_output_cannot_add_evidence_citations():
    from app.api.integrations.virtual_court.participant_contract import criminal_request
    from app.services.virtual_court.criminal_interaction_service import _model_result
    from app.services.virtual_court.exceptions import InvestigationInvalidResponseError
    body=load('criminal-summary-prosecutor')
    request=criminal_request(ParticipantInteractionRequest.model_validate(body),'summary_speech')
    cited=request.interaction['presentedEvidenceGroupIds'][0]
    with pytest.raises(InvestigationInvalidResponseError):
        _model_result(json.dumps({'speech':'小结。','evidenceGroupIds':[cited]}),request)


def test_summary_retry_does_not_disclose_evidence_ids(monkeypatch):
    body=load('criminal-summary-prosecutor')
    bad={'speech':'小结。','evidenceGroupIds':['invented-id']}
    runner=Runner([bad,{'speech':'本方仅据正式记录发表小结。','evidenceGroupIds':[]}])
    api,_=client(monkeypatch,runner)
    response=api.post(PREFIX+endpoint('criminal-summary-prosecutor'),json=body,headers=HEADERS)
    assert response.status_code==200,response.text
    assert len(runner.calls)==2
    assert '必须为 []' in runner.calls[1]['query']
    for group_id in body['interaction']['presentedEvidenceGroupIds']:
        assert group_id not in runner.calls[1]['query']
