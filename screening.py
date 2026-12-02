"""Auditable, bounded coordinate search using complete MiniAn runs.
The ranking is an exploratory reconstruction proxy, never a neuron accuracy metric.
"""
import copy,json,re,subprocess,sys,traceback
from pathlib import Path
import minian_defaults

def defaults():
    return json.loads(json.dumps({k:v for k,v in vars(minian_defaults).items() if k.startswith('param_')}))

def alternatives(key,value):
    # Structural methods are held fixed by this adapter; all are still editable.
    if key in ('method','dim','chunk'):return []
    if key=='noise_range':return [[.03,.5],[.1,.5]]
    if key=='size_thres':return [[max(1,round(value[0]*f)),value[1]] for f in (.7,1.3)]
    if not isinstance(value,(int,float)):return []
    vals=[]
    for factor in (.75,1.25):
        v=value*factor
        if isinstance(value,int):
            v=max(1,round(v))
            if key in ('ksize','max_wnd'):v=v//2*2+1
        else:
            v=round(v,5)
            if key in ('thres_corr','jac_thres','sig'):v=min(.99,max(.001,v))
            if key=='noise_freq':v=min(.49,max(.001,v))
        if v!=value and v not in vals:vals.append(v)
    return vals

def catalog(parameters):
    return [{'group':g,'key':k,'value':v,'candidates':alternatives(k,v),
             'status':'pending' if alternatives(k,v) else 'fixed for this search; manually editable'} for g,opts in parameters.items() for k,v in opts.items()]

def reference(files):
    import cv2,numpy as np
    counts=[]
    for file in files:
        cap=cv2.VideoCapture(str(file));counts.append(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)));cap.release()
    if min(counts)<1:raise ValueError('Could not count video frames')
    indices=np.unique(np.linspace(0,sum(counts)-1,min(48,sum(counts)),dtype=int));frames=[];offset=0
    for file,count in zip(files,counts):
        cap=cv2.VideoCapture(str(file))
        for idx in indices[(indices>=offset)&(indices<offset+count)]:
            cap.set(cv2.CAP_PROP_POS_FRAMES,int(idx-offset));ok,frame=cap.read()
            if not ok:raise ValueError('Could not read a reference frame')
            frames.append(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY))
        cap.release();offset+=count
    array=np.asarray(frames,dtype=float);rng=np.random.default_rng(2026)
    pixels=rng.choice(array.shape[1]*array.shape[2],min(4096,array.shape[1]*array.shape[2]),replace=False)
    y=array.reshape(len(array),-1)[:,pixels].T;y-=y.mean(axis=1,keepdims=True)
    if np.mean(y*y)<1e-8:raise ValueError('The sample has insufficient temporal variation to compare configurations')
    return pixels,y

def score(out,ref):
    import numpy as np,xarray as xr
    pixels,y=ref
    ds=xr.open_zarr(str(out/'normalized/A.zarr'));a=ds['A'].transpose('unit_id','height','width').values;ds.close()
    x=a.reshape(len(a),-1)[:,pixels].T
    x=x/np.maximum(np.linalg.norm(x,axis=0),1e-12)
    # Background fluctuations are fitted with one spatially uniform nuisance column.
    x=np.column_stack([x,np.ones(len(x))/np.sqrt(len(x))]);cut=len(x)//2
    weights=np.linalg.solve(x[:cut].T@x[:cut]+.01*np.eye(x.shape[1]),x[:cut].T@y[:cut])
    error=float(np.mean((y[cut:]-x[cut:]@weights)**2)/max(np.mean(y[cut:]**2),1e-12))
    penalty=.01*len(a)/cut;total=error+penalty
    if not np.isfinite(total):raise ValueError('Non-finite metric')
    return {'score':total,'normalized_validation_error':error,'complexity_penalty':penalty,'components':len(a)}

def run(config):
    from natsort import natsorted
    out=Path(config['output']).resolve()
    if out.exists() and any(out.iterdir()):raise ValueError('Output folder must be empty')
    params=defaults()
    for g,v in config.get('parameters',{}).items():
        if g not in params or not isinstance(v,dict) or set(v)-set(params[g]):raise ValueError('Unknown parameter: '+g)
        params[g].update(v)
    rows=catalog(params);limit=max(1,int(config.get('screen_trials',3)))
    files=natsorted([p for p in Path(config['input']).iterdir() if p.is_file() and re.search(config['pattern'],p.name)])
    if not files:raise ValueError('No videos found')
    ref=reference(files);out.mkdir(parents=True,exist_ok=True)
    report={'method':'Bounded coordinate search; lower reconstruction error on held-out pixels plus a complexity penalty. Fixed raw reference: up to 48 frames and 4096 pixels. Does not measure neuronal accuracy or guarantee a global optimum.',
            'files':[{'path':str(p.resolve()),'bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in files],
            'coverage':rows,'trials':[],'parameters':params,'selected_dataset':None,'state':'running'}
    def save():
        temporary=out/'screening.tmp';temporary.write_text(json.dumps(report,indent=2,ensure_ascii=False));temporary.replace(out/'screening.json')
    best=float('inf');count=0
    def trial(candidate,label):
        nonlocal count,best,params
        directory=out/f'trial-{count:03d}';cfg={**config,'parameters':candidate,'output':str(directory)};count+=1
        cfgfile=out/f'config-{count:03d}.json';cfgfile.write_text(json.dumps(cfg))
        print(f'NUCLEO_PROGRESS {int((count-1)/limit*100)} Trial {count}/{limit} · {label}',flush=True)
        record={'label':label,'parameters':copy.deepcopy(candidate),'output':str(directory)}
        with (out/f'trial-{count:03d}.log').open('w') as log:
            result=subprocess.Popen([sys.executable,'-u',str(Path(__file__).with_name('process_raw.py')),str(cfgfile)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            for line in result.stdout:
                log.write(line)
                if line.startswith('NUCLEO_PROGRESS '):print('  '+line.strip().split(' ',2)[2],flush=True)
            result.wait()
        try:
            if result.returncode:raise RuntimeError('MiniAn failed; see the trial log')
            record.update(score(directory,ref));accepted=record['score']<best;record['accepted']=accepted
            if accepted:
                best=record['score'];params=copy.deepcopy(candidate);report['parameters']=params;report['selected_dataset']=str(directory/'dataset.json')
            print(f"Decision: {label} · score {record['score']:.5f} · {'selected' if accepted else 'previous configuration retained'}",flush=True)
        except Exception as exc:record['error']=str(exc);print(f'Trial without result: {label}: {exc}',flush=True)
        report['trials'].append(record);save()
    save();trial(params,'Baseline')
    for row in rows:
        if not row['candidates']:continue
        tested=0
        for value in row['candidates']:
            if count>=limit:break
            candidate=copy.deepcopy(params);candidate[row['group']][row['key']]=value
            trial(candidate,f"{row['group']}.{row['key']} = {value}");tested+=1
        row['status']='tested' if tested==len(row['candidates']) else ('partial' if tested else 'not tested: trial limit')
        save()
    report['state']='complete' if report['selected_dataset'] else 'failed';save()
    if not report['selected_dataset']:raise RuntimeError('No trial produced a comparable result')
    print('NUCLEO_PROGRESS 100 Search complete · recommendation ready for review',flush=True)

if __name__=='__main__':
    try:run(json.loads(Path(sys.argv[1]).read_text()))
    except Exception:traceback.print_exc();sys.exit(1)
