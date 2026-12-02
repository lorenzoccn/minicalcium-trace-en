"""Export MiniAn Zarr v2 results to the offline explorer (numpy, numcodecs, Pillow)."""
import argparse, base64, io, itertools, json
from pathlib import Path
import numpy as np
from numcodecs import get_codec
from PIL import Image

def read_array(path):
    meta = json.loads((path / '.zarray').read_text())
    if meta['zarr_format'] != 2 or meta.get('filters'):
        raise ValueError('Only unfiltered Zarr v2 arrays are supported by this importer')
    shape, chunks = meta['shape'], meta['chunks']
    result = np.empty(shape, dtype=meta['dtype'])
    codec = get_codec(meta['compressor']) if meta.get('compressor') else None
    for index in itertools.product(*(range((s+c-1)//c) for s,c in zip(shape,chunks))):
        file = path / meta.get('dimension_separator','.').join(map(str,index))
        raw = file.read_bytes()  # Missing chunks must not silently become observed data.
        block = np.frombuffer(codec.decode(raw) if codec else raw, dtype=meta['dtype']).reshape(chunks)
        slices = tuple(slice(i*c,min((i+1)*c,s)) for i,c,s in zip(index,chunks,shape))
        result[slices] = block[tuple(slice(0,sl.stop-sl.start) for sl in slices)]
    return result

def export(source, output, fps=None):
    def read(group, field=None):
        return read_array(source / (group+'.zarr') / (field or group))
    ids = read('C','unit_id')
    assert np.array_equal(ids,read('A','unit_id')) and np.array_equal(ids,read('S','unit_id')), 'Cell IDs differ'
    frames = read('C','frame')
    assert np.array_equal(frames,read('S','frame'))
    C,S = read('C'),read('S')
    assert C.shape == S.shape == (len(ids),len(frames))
    assert np.isfinite(C).all() and np.isfinite(S).all()
    # Process spatial components separately: avoid materializing the entire ~830 MB array.
    p=source/'A.zarr'/'A'; meta=json.loads((p/'.zarray').read_text())
    assert meta['chunks'] == [1,*meta['shape'][1:]], 'Spatial importer expects one complete footprint per chunk'
    height,width=meta['shape'][1:]; codec=get_codec(meta['compressor'])
    cells=[]
    for i,uid in enumerate(ids):
        a=np.frombuffer(codec.decode((p/f'{i}.0.0').read_bytes()),dtype=meta['dtype']).reshape(height,width)
        assert np.isfinite(a).all() and a.max()>0
        ys,xs=np.nonzero(a >= .2*a.max()); weights=a[ys,xs]
        cells.append({'id':int(uid),'x':round(float(np.average(xs,weights=weights)),3),'y':round(float(np.average(ys,weights=weights)),3),
                      'footprint':np.column_stack([xs,ys]).tolist()})
    def pack(a): return base64.b64encode(np.ascontiguousarray(a,dtype='<f4').tobytes()).decode()
    centered=C-C.mean(axis=1,keepdims=True); norms=np.linalg.norm(centered,axis=1)
    corr=(centered@centered.T)/np.maximum(norms[:,None]*norms[None,:],1e-30)
    proj=read('max_proj'); lo,hi=np.percentile(proj,[1,99.5]); pix=np.uint8(np.clip((proj-lo)/max(hi-lo,1e-9),0,1)*255)
    buf=io.BytesIO(); Image.fromarray(pix).save(buf,format='PNG')
    data={'schema':'miniscope-explorer-v1','source':str(source),'fps':fps,'timeSource':'AVI nominal frame rate; no acquisition timestamps' if fps else 'frame index',
          'width':width,'height':height,'nFrames':len(frames),'frames':frames.tolist(),'cells':cells,'C':pack(C),'S':pack(S),'correlation':pack(corr),
          'projection':'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode(),'spatialUnit':'pixel','depthKnown':False}
    (output/'dataset.json').write_text(json.dumps(data,separators=(',',':')))
    template=(Path(__file__).parent/'viewer.html').read_text()
    (output/'index.html').write_text(template.replace('/*DATASET*/null',json.dumps(data,separators=(',',':'))))
    report={'cells':len(ids),'frames':len(frames),'dimensions':[width,height],'matching_ids':True,'finite_traces':True,'fps':fps,
            'coordinates':'intensity-weighted centers of pixels >=20% of footprint maximum; pixels; z unknown',
            'network':'Pearson correlation of C over complete recording; exploratory; no significance or causal interpretation',
            'source':str(source)}
    (output/'validation.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('source',type=Path); ap.add_argument('--output',type=Path,default=Path(__file__).parent); ap.add_argument('--fps',type=float)
    args=ap.parse_args()
    if args.fps is not None and args.fps<=0: ap.error('fps must be positive')
    args.output.mkdir(parents=True,exist_ok=True); export(args.source,args.output,args.fps)
