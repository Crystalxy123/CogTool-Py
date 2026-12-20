"""Post-hoc diagnosis tests, not an independent human/reference validation set."""
import math
from dataclasses import replace
from pathlib import Path
import pytest
from cogtool_py.engine import predict
from cogtool_py.io import load_project
from cogtool_py.models import ModelError

FIXTURES=Path(__file__).parent/'fixtures/review_20260929'

def result(name): return predict(load_project(FIXTURES/(name+'.json'))).to_dict()

def test_ir_c1_restores_actual_post_wait_events_not_a_total_offset():
    d=result('IR-C1')
    assert d['completion_status']=='complete'
    assert d['model_stop_time_s']==5.451
    assert d['last_device_output_time_s']==5.511
    assert d['last_manual_release_time_s']==5.601
    assert d['predicted_time_s']==6.331
    phases=[(e['event_type'],e['end_s']) for e in d['vision_events'] if e['start_s']>=6.261]
    assert phases==[('visual_attention_request',6.261),('eye_preparation_complete',6.261),
                    ('visual_encoding_complete',6.289),('eye_movement_complete',6.331),
                    ('visual_buffer_write',6.289)]

def test_ir_l1_remains_unchanged():
    d=result('IR-L1');assert d['completion_status']=='complete';assert d['predicted_time_s']==5.465

@pytest.mark.parametrize('initiation',[0.04,0.05,0.08])
def test_post_wait_saccade_obeys_effective_parameters(initiation):
    p=load_project(FIXTURES/'IR-C1.json')
    p=replace(p,parameters=p.parameters.override('eye_initiation_s',initiation,
              source='Review-only sensitivity test; not calibration'))
    d=predict(p).to_dict();assert d['completion_status']=='complete'
    end=max(e['end_s'] for e in d['events'] if e['event_type']=='system_wait_end')
    req=[e for e in d['vision_events'] if e['event_type']=='visual_attention_request' and e['start_s']>=end]
    if initiation == 0.04:
        # Changed earlier interleaving clears the retained target; this is a
        # negative trigger case, NOT a failed duration fit or an extra offset.
        display=next(e for e in d['events'] if e['event_type']=='proc_display'
                     and e['details'].get('reason')=='system_wait_complete')
        assert display['state_after']['vision']['attended_target'] is None
        assert req == []
        assert d['predicted_time_s'] == end
        return
    assert len(req)==1;assert req[0]['details']['distance_px']==0
    expected=round((initiation+p.parameters.value('eye_saccade_base_s'))*1000)/1000
    assert d['predicted_time_s']-end==pytest.approx(expected,abs=1e-12)

@pytest.mark.parametrize('frequency',[0.01,0.05,0.1])
def test_redisplay_encoding_uses_frequency_not_a_fixed_duration(frequency):
    p=load_project(FIXTURES/'IR-C1.json')
    p=replace(p,parameters=p.parameters.override('visual_object_frequency',frequency,
              source='Review-only sensitivity test; not calibration'))
    d=predict(p).to_dict();assert d['completion_status']=='complete'
    end=max(e['end_s'] for e in d['events'] if e['event_type']=='system_wait_end')
    enc=[e for e in d['vision_events'] if e['event_type']=='visual_encoding_complete' and e['start_s']>=end]
    assert len(enc)==1
    # Retained target is under the eye (zero eccentricity) in these fixtures.
    expected=round(-p.parameters.value('visual_encoding_factor_s')*math.log(frequency)*1000)/1000
    assert enc[0]['end_s']-end==pytest.approx(expected,abs=1e-12)

@pytest.mark.parametrize('size,when,execution',[(96,14.772,'free'),(144,5.360,'busy')])
def test_cross_frame_boundaries_are_not_disabled(size,when,execution):
    d=result(f'wizard-{size}')
    assert d['completion_status']=='partial'; assert d['predicted_time_s'] is None
    assert d['simulation_end_time_s']==when
    guard=next(e for e in d['events'] if e['event_type']=='unsupported_integrated_path')
    v=guard['state_after']['vision']; assert v['attended_target'] is not None
    assert v['visual_execution']==execution

@pytest.mark.parametrize('payload',['[]','[[]]','null','42'])
def test_parsed_non_project_json_keeps_path_in_error(payload,tmp_path):
    p=tmp_path/'invalid_project.json';p.write_text(payload)
    with pytest.raises(ModelError,match='invalid_project.json.*project: expected an object'):
        load_project(p)
