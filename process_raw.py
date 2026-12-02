"""Run the MiniAn pipeline in an isolated output directory, then export a viewer dataset."""
import os
for name in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[name]='1'
import argparse,json,re,subprocess,sys,traceback
from pathlib import Path

def probe(path):
    d=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate,nb_frames','-of','json',str(path)]))['streams'][0]
    a,b=map(float,d['r_frame_rate'].split('/'));return int(d['width']),int(d['height']),a/b

def run(config):
    import numpy as np
    import xarray as xr
    import dask
    from dask.distributed import Client,LocalCluster
    from natsort import natsorted
    import minian_defaults
    from minian_stages import IMPORTS,STAGES
    from prepare import export
    source=Path(config['input']).resolve();out=Path(config['output']).resolve()
    if not source.is_dir():raise ValueError('Input folder does not exist')
    files=natsorted([p for p in source.iterdir() if p.is_file() and re.search(config['pattern'],p.name)])
    if not files:raise ValueError('No videos match the provided pattern')
    info=[probe(p) for p in files]
    if any(i!=info[0] for i in info):raise ValueError('Videos must have the same resolution and nominal frame rate for this import')
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new or empty output folder')
    out.mkdir(parents=True,exist_ok=True);work=out/'intermediate';work.mkdir();results=out/'minian';results.mkdir()
    os.environ['MINIAN_INTERMEDIATE']=str(work)
    (out/'import.json').write_text(json.dumps({**config,'files':[str(p) for p in files],'nominal_fps':info[0][2]},indent=2))
    env={'np':np,'xr':xr,'os':os,'dpath':str(source),'intpath':str(work),'subset':{'frame':slice(None)},'subset_mc':None,'rechunk_mem_limit':'512MB',
         'param_save_minian':{'dpath':str(results),'meta_dict':{},'overwrite':True},
         'param_load_videos':{'pattern':config['pattern'],'dtype':np.uint8,'downsample':{'frame':1,'height':1,'width':1},'downsample_strategy':'subset'}}
    for k,v in vars(minian_defaults).items():
        if k.startswith('param_'):env[k]=dict(v)
    for k,v in config.get('parameters',{}).items():
        if k not in env or not k.startswith('param_') or k in ['param_save_minian','param_load_videos']:raise ValueError('Parameter not allowed: '+k)
        if not isinstance(v,dict) or set(v)-set(env[k]):raise ValueError('Invalid options in '+k)
        env[k].update(v)
    exec(IMPORTS,env)
    # Compatibility adapter: MiniAn's plugin accesses Dask's retired private fields.
    # Keep annotations using the public fields exposed by the installed Dask.
    class CompatibleAnnotations(env['TaskAnnotation']):
        def update_graph(self,scheduler,client,tasks,**kwargs):
            registry=getattr(scheduler,'tasks',None)
            if registry is None:return super().update_graph(scheduler,client,tasks,**kwargs)
            for key in tasks:
                state=registry.get(key)
                if state is None:continue
                for pattern,annotation in self.annt_dict.items():
                    if re.search(pattern,str(key)):
                        if annotation.get('resources'):state.resource_restrictions=annotation['resources']
                        if annotation.get('priority') and state.priority:
                            priority=list(state.priority);priority[0]=-annotation['priority'];state.priority=tuple(priority)
    dask.config.set({'distributed.worker.memory.terminate':False})
    with LocalCluster(n_workers=int(config.get('workers',2)),threads_per_worker=1,memory_limit=config.get('memory','2GB'),resources={'MEM':1},dashboard_address=None,local_directory=str(out/'dask-work')) as cluster:
        cluster.scheduler.add_plugin(CompatibleAnnotations())
        with Client(cluster):
            for index,(cell,code) in enumerate(STAGES):
                print(f'NUCLEO_PROGRESS {int(index/len(STAGES)*85)} MiniAn · stage {index+1}/{len(STAGES)}',flush=True)
                exec(compile(code,f'MiniAn etapa {cell}','exec'),env)
            # Normalize final component arrays to the importer's explicit Zarr v2 contract.
            normalized=out/'normalized';normalized.mkdir()
            for name in ['A','C','S','max_proj']:
                arr=env[name].rename(name)
                chunks={dim:(1 if dim=='unit_id' else -1) for dim in arr.dims}
                arr.chunk(chunks).to_dataset().to_zarr(str(normalized/(name+'.zarr')),mode='w',zarr_version=2)
    print('NUCLEO_PROGRESS 88 Preparing viewer',flush=True)
    export(normalized,out,fps=info[0][2])
    data=json.loads((out/'dataset.json').read_text());data['source']=str(source);data['rawFiles']=[str(p) for p in files];data['processing']='MiniAn; automated output pending scientific review';data['video']='recording.mp4'
    # Supply video paths to ffmpeg via an escaped concat manifest; never through a shell.
    manifest=out/'videos.txt';manifest.write_text(''.join("file '"+str(p).replace("'","'\\''")+"'\n" for p in files))
    print('NUCLEO_PROGRESS 93 Preparing video',flush=True)
    subprocess.run(['ffmpeg','-v','error','-f','concat','-safe','0','-i',str(manifest),'-c:v','libx264','-crf','24','-preset','fast','-pix_fmt','yuv420p','-movflags','+faststart',str(out/'recording.mp4')],check=True)
    (out/'dataset.json').write_text(json.dumps(data,separators=(',',':')))
    template=(Path(__file__).parent/'viewer.html').read_text().replace('src="demo.mp4"','src="recording.mp4"')
    (out/'index.html').write_text(template.replace('/*DATASET*/null',json.dumps(data,separators=(',',':'))))
    print('NUCLEO_PROGRESS 100 Completed · review the identified cells',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('config',type=Path);args=p.parse_args()
    try:run(json.loads(args.config.read_text()))
    except Exception:traceback.print_exc();sys.exit(1)
