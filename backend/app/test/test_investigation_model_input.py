"""Civil model inputs retain common content/records and omit room controls."""
import copy
import json
from pathlib import Path

from app.schemas.integrations.virtual_court.investigation import JudgeNextActionRequest, ParticipantIntentRequest, ParticipantSpeechRequest
from app.services.virtual_court.investigation_model_input import build_intent_model_input, build_judge_model_input, build_speech_model_input

EXAMPLES=Path(__file__).parent/'fixtures/investigation-v4.examples.json'
def fixture(name): return copy.deepcopy(json.loads(EXAMPLES.read_text(encoding='utf-8'))[name])
def shared(source,projected):
    assert projected['caseContent']==source.caseContent
    assert projected['speechRecords']==[r.model_dump(mode='json') for r in source.speechRecords]
    assert not {'investigation_id','decision_revision','turn_id','roomEpoch','sourceStateVersion'} & set(projected)


def test_intent_keeps_current_turn_and_pending_meaning():
    data=fixture('participantIntentRequest')
    data['investigation']['pendingRequests']=[dict(requestId='request-1',participantId='participant_claimant',speechKind='statement',topicId='topic_authorization',reason='补充说明。',locked=True)]
    request=ParticipantIntentRequest.model_validate(data)
    projected=build_intent_model_input(request);shared(request,projected)
    assert projected['participant_id']==request.participant_id
    assert projected['current_turn']==dict(speakerId='participant_claimant',kind='participant',speechKind='present_evidence',topicId='topic_authorization')
    assert projected['pending_requests']==[dict(participantId='participant_claimant',speechKind='statement',topicId='topic_authorization',reason='补充说明。')]


def test_intent_ready_has_no_current_turn():
    data=fixture('participantIntentRequest');data['investigation'].update(status='ready',activeTurn=None)
    request=ParticipantIntentRequest.model_validate(data)
    assert build_intent_model_input(request)['current_turn'] is None


def test_intent_announcement_does_not_expose_planned_action():
    data=fixture('participantIntentRequest')
    data['investigation']['activeTurn']=dict(turnId='judge-turn',speakerId='judge',kind='announcement',topicId='topic_authorization',plannedAction=dict(type='invite_participant',participantId='participant_claimant',speechKind='statement'),sourceRequestId=None)
    request=ParticipantIntentRequest.model_validate(data)
    assert build_intent_model_input(request)['current_turn']==dict(speakerId='judge',kind='announcement')


def test_speech_uses_authorized_turn_and_exact_official_records():
    data=fixture('participantSpeechRequest');record=fixture('participantIntentRequest')['speechRecords'][0]
    record.update(sequence=1,text='请被告说明授权来源。');data['speechRecords']=[record]
    request=ParticipantSpeechRequest.model_validate(data)
    projected=build_speech_model_input(request);shared(request,projected)
    assert set(projected)=={'caseContent','speechRecords','participant_id','speech_kind','topic_id'}
    assert projected['participant_id']==request.participant_id
    assert projected['speech_kind']==request.investigation.activeTurn.speechKind
    assert projected['topic_id']==request.investigation.activeTurn.topicId
    assert projected['speechRecords'][0]['participantId']=='judge'
    assert projected['speechRecords'][0]['sourceRequestId'] is None


def test_judge_keeps_scope_and_selected_request():
    request=JudgeNextActionRequest.model_validate(fixture('judgeAgentRequest'))
    projected=build_judge_model_input(request);shared(request,projected)
    assert projected['scope']=='auto' and projected['pending_requests']==[]
    request=JudgeNextActionRequest.model_validate(fixture('judgeAdviceRequest'))
    projected=build_judge_model_input(request);shared(request,projected)
    assert projected['scope']=='request' and projected['selected_request_id']==request.request_id
    assert projected['pending_requests'][0]['requestId']==request.request_id
    assert projected['pending_requests'][0]['locked'] is False


def test_judge_other_scopes_do_not_infer_a_selected_request():
    for scope in ('next','summary'):
        data=fixture('judgeAgentRequest');data['scope']=scope
        request=JudgeNextActionRequest.model_validate(data)
        projected=build_judge_model_input(request);shared(request,projected)
        assert projected['scope']==scope and 'selected_request_id' not in projected
