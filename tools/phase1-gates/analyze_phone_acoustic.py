#!/usr/bin/env python3
"""Analyze phone/second-mic recording against Pi acoustic-session telemetry."""
import argparse
import json
import math
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--phone-wav", required=True, help="16 kHz mono 16-bit WAV converted from phone recording")
ap.add_argument("--metrics", required=True, help="JSONL slice from acoustic session metrics_offset..end_offset")
ap.add_argument("--session-report", required=True, help="phase1-1b-acoustic-session-*.json report")
ap.add_argument("--ttfa-report", required=True, help="phase1-1c-ab-*.json report")
ap.add_argument("--output", default="phase1-acoustic-phone-report.json", help="Output JSON report path")
ap.add_argument("--phone-note", default="converted to 16 kHz mono 16-bit WAV", help="Source note stored in report")
args = ap.parse_args()

PHONE_WAV = args.phone_wav
METRICS = args.metrics
SESSION = args.session_report
TTFA = args.ttfa_report
OUT = Path(args.output)

with wave.open(PHONE_WAV,'rb') as w:
    sr=w.getframerate(); x=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)
hp=sosfiltfilt(butter(4,150/(sr/2),btype='highpass',output='sos'),x).astype(np.float32)
F=0.005; frame=int(sr*F); n=len(hp)//frame
fr=hp[:n*frame].reshape(n,frame).astype(np.float64)
db=20*np.log10(np.sqrt(np.mean(fr**2,axis=1)+1e-12)/32768.0+1e-12)
t=np.arange(n)*F
# click extraction highpass
hpc=sosfiltfilt(butter(4,1200/(sr/2),btype='highpass',output='sos'),x).astype(np.float32)
CF=0.002; cframe=int(sr*CF); cn=len(hpc)//cframe
cr=np.sqrt(np.mean(hpc[:cn*cframe].reshape(cn,cframe).astype(np.float64)**2,axis=1)+1e-12)
ct=np.arange(cn)*CF

rows=[json.loads(l) for l in open(METRICS) if l.strip()]
rep=json.load(open(SESSION))
by={}; order=[]
for e in rows:
    tid=e.get('turn_id')
    if not tid: continue
    if tid not in by: by[tid]=[]; order.append(tid)
    by[tid].append(e)
def ets(g,name): return next((e['ts'] for e in g if e.get('event')==name),None)
def eobj(g,name): return next((e for e in g if e.get('event')==name),None)

trials=[]
for info in rep['trials']:
    pw=info['prompt_start_wall']; ptid=None
    for tid in order:
        g=by[tid]; rs=[e for e in g if e.get('event')=='recording_started']
        if rs and abs(rs[0]['ts']-pw)<0.35 and ets(g,'tts_first_audio') is not None:
            ptid=tid; break
    assert ptid
    g=by[ptid]
    tts=ets(g,'tts_first_audio')
    co=eobj(g,'turn_cancel_completed')
    cancel_start=co['ts']-float(co.get('latency_ms',0.0))/1000.0
    ctid=None
    for tid in order:
        rs=[e for e in by[tid] if e.get('event')=='recording_started']
        if rs and abs(rs[0]['ts']-info['interrupt_wall'])<0.25 and tid!=ptid:
            ctid=tid; break
    assert ctid
    trec=ets(by[ctid],'recording_stopped')
    # release click align nearest S0
    S0=1798141857.6
    exp=trec-S0
    i0=max(0,int((exp-0.12)/CF)); i1=min(cn,int((exp+0.12)/CF))
    j=i0+int(np.argmax(cr[i0:i1])); click=float(ct[j])
    trials.append({'trial':info['trial'],'tts_first_audio':tts,'cancel_completed':co['ts'],'cancel_latency_ms':float(co.get('latency_ms',0.0)),'cancel_start':cancel_start,'recording_stopped':trec,'release_click_phone':click,'S_trial':trec-click,'interrupt_wall':info['interrupt_wall']})
Svals=[tr['S_trial'] for tr in trials]
S=float(np.median(Svals))
resid_ms=[(v-S)*1000.0 for v in Svals]
inliers=[v for v in Svals if abs(v-S)<0.05]
resid_in_ms=[(v-S)*1000.0 for v in inliers]

def detect_onset(expected, thr, pre=0.18, post=0.45, hold=0.02):
    i0=max(0,int((expected-pre)/F)); i1=min(n,int((expected+post)/F)); need=max(1,int(round(hold/F)))
    for i in range(i0,i1-need):
        if np.all(db[i:i+need]>thr): return i*F
    idx=np.where(db[i0:i1]>thr)[0]
    return (i0+int(idx[0]))*F if len(idx) else None

def detect_end(cancel_phone, click_phone, thr, before=0.5, after=0.35):
    end_limit=min(n-1,int((min(cancel_phone+after, click_phone-0.04))/F))
    start_limit=max(0,int((cancel_phone-before)/F))
    idx=np.where(db[start_limit:end_limit]>thr)[0]
    if len(idx)==0: return None
    j=start_limit+int(idx[-1])
    return (j+1)*F

L_THR=-40.0; D_THR=-45.0
out_trials=[]
for tr in trials:
    tts_phone=tr['tts_first_audio']-S
    onset=detect_onset(tts_phone,L_THR)
    cancel_phone=tr['cancel_start']-S
    offset=detect_end(cancel_phone,tr['release_click_phone'],D_THR)
    L_ms=round((S+onset-tr['tts_first_audio'])*1000.0,1)
    D_raw_ms=round((S+offset-tr['cancel_start'])*1000.0,1)
    D_ms=max(0.0,D_raw_ms)
    out_trials.append({
        'trial':tr['trial'],
        'tts_first_audio_wall':round(tr['tts_first_audio'],4),
        'cancel_start_wall':round(tr['cancel_start'],4),
        'release_click_phone_s':round(tr['release_click_phone'],3),
        'acoustic_onset_phone_s':round(onset,3),
        'acoustic_silence_phone_s':round(offset,3),
        'output_latency_ms':L_ms,
        'acoustic_silence_after_cancel_start_ms':D_ms,
        'raw_silence_after_cancel_start_ms':D_raw_ms,
    })
def p(vals,q): return round(float(np.percentile(vals,q)),1)
Ls=[x['output_latency_ms'] for x in out_trials]
Ds=[x['acoustic_silence_after_cancel_start_ms'] for x in out_trials]
D_raw=[x['raw_silence_after_cancel_start_ms'] for x in out_trials]

# 1C acoustic TTFA
ttfa=json.load(open(TTFA))
L_cal=p(Ls,95)  # conservative p95 output pipeline latency
def gate_pct(vals,p):
    vals=sorted(vals); rank=max(1,min(len(vals),int(math.ceil(p/100.0*len(vals))))); return round(vals[rank-1],2)
summary={}
for mode in ('nonstream','streaming'):
    arr=ttfa[mode]
    base=[x['ttfa_mono_ms'] for x in arr if isinstance(x.get('ttfa_mono_ms'),(int,float))]
    acoustic=[v+L_cal for v in base]
    summary[mode]={
        'n':len(base),
        'server_ttfa_p50_ms':gate_pct(base,50),'server_ttfa_p95_ms':gate_pct(base,95),
        'acoustic_ttfa_p50_ms':gate_pct(acoustic,50),'acoustic_ttfa_p95_ms':gate_pct(acoustic,95),
    }
base_p95=summary['nonstream']['acoustic_ttfa_p95_ms']; stream_p95=summary['streaming']['acoustic_ttfa_p95_ms']
summary['output_pipeline_latency_calibration_p95_ms']=L_cal
summary['improvement_p95_pct']=round((base_p95-stream_p95)/base_p95*100.0,1)
summary['pass_ge_25pct']=summary['improvement_p95_pct']>=25.0

report={
 'gate':'phone_acoustic_calibration_1B_1C',
 'phone_file_note':args.phone_note,
 'phone_duration_s':round(len(x)/sr,2),
 'phone_to_pi_alignment':{
   'method':'release-click transients aligned to recording_stopped metrics; one click-detection outlier expected; median offset used',
   'offset_S_wall_minus_phone_s':round(S,4),
   'residual_ms_all':[round(v,1) for v in resid_ms],
   'inlier_residual_p95_abs_ms':round(float(np.percentile(np.abs(resid_in_ms),95)),1) if resid_in_ms else None,
   'uncertainty_note':'includes button-release detection/handler offset (~<=15 ms)',
 },
 'output_pipeline_latency':{
   'threshold_dbfs':L_THR,
   'count':len(Ls),'p50_ms':p(Ls,50),'p95_ms':p(Ls,95),'min_ms':min(Ls),'max_ms':max(Ls),
   'calibration_used_for_ttfa_ms':L_cal,
 },
 'k1_acoustic_silence':{
   'threshold_dbfs':D_THR,
   'reference':'cancel_start = turn_cancel_completed.ts - latency_ms/1000',
   'count':len(Ds),'p50_ms':p(Ds,50),'p95_ms':p(Ds,95),'max_ms':max(Ds),
   'raw_unclamped_min_ms':min(D_raw),'raw_unclamped_max_ms':max(D_raw),
   'pass_le_200ms':p(Ds,95)<=200.0,
   'trials':out_trials,
 },
 'acoustic_ttfa_1C':summary,
 'overall_pass': bool(p(Ds,95)<=200.0 and summary['pass_ge_25pct']),
}
OUT.write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items() if k not in ('k1_acoustic_silence',)},indent=2))
print('K1 summary',json.dumps({k:v for k,v in report['k1_acoustic_silence'].items() if k!='trials'},indent=2))
for r in out_trials:
    print(f"trial {r['trial']:2d} L={r['output_latency_ms']:5.1f}ms D={r['acoustic_silence_after_cancel_start_ms']:6.1f}ms raw={r['raw_silence_after_cancel_start_ms']:6.1f}ms")
