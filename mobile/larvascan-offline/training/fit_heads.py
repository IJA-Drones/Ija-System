"""Update one output per scale with local, reviewed boxes. No inference graph changes.
Input rows: os, split, path, xyxy (normalized), optional crop (x,y,w,h in pixels).
An empty list means a reviewed negative. Unmarked objects in positive images are ignored.
"""
from pathlib import Path
import argparse
import hashlib
import json
import cv2
import numpy as np
import onnx
from onnx import numpy_helper
import onnxruntime as ort

cv2.setNumThreads(2)

def load_image(row):
    img = cv2.imread(row["path"])
    if img is None:
        raise ValueError("Missing review image")
    if "crop" in row:
        x, y, w, h = row["crop"]
        img = img[y:y+h, x:x+w]
        assert img.shape[:2] == (h, w)
    h, w = img.shape[:2]
    scale = min(1., 640 / max(h, w), (125000 / (h*w)) ** .5)
    return cv2.resize(img, (int(w*scale), int(h*scale))), np.array(row["xyxy"]).reshape(-1, 4)

def variants(img, truth):
    yield img, truth
    for flip, gain, lift in [(True, 1., 0), (False, .83, 9), (True, 1.13, -6)]:
        other = np.clip(img.astype(np.float32) * gain + lift, 0, 255).astype(np.uint8)
        boxes = truth.copy()
        if flip:
            other = cv2.flip(other, 1)
            boxes[:, [0, 2]] = 1 - truth[:, [2, 0]]
        yield other, boxes

def prep(img, person):
    edge = 416 if person else 640
    h, w = img.shape[:2]
    ratio = edge / max(w, h)
    rnd = int if person else round
    a, b = max(1,rnd(w*ratio)), max(1,rnd(h*ratio))
    l, t = ((edge-a)//2,(edge-b)//2) if person else (0,0)
    pixels = np.full((edge,edge,3), 0 if person else 114, dtype=np.float32)
    pixels[t:t+b,l:l+a] = cv2.resize(img,(a,b))
    if person:
        pixels = (pixels[:,:,::-1] - np.float32([103.53,116.28,123.675])) / np.float32([57.375,57.12,58.395])
    return pixels.transpose(2,0,1)[None], np.array([l,t,l,t]), np.array([a,b,a,b])

def overlap(boxes, ref):
    dr = np.maximum(0, np.minimum(boxes[:,2:],ref[2:]) - np.maximum(boxes[:,:2],ref[:2]))
    inter = dr[:,0]*dr[:,1]
    area = np.maximum(0, boxes[:,2:] - boxes[:,:2]).prod(axis=1)
    return inter / np.maximum(1e-8,area+(ref[2]-ref[0])*(ref[3]-ref[1])-inter)

def head_names(person):
    return [('head.gfl_cls.' if person else 'head.obj_preds.')+str(i) for i in range(3)]

def open_features(source, person):
    # Only the in-memory copy exposes intermediate features. Never export its extra outputs.
    m = onnx.load(source)
    taps = []
    for head in head_names(person):
        node = next(n for n in m.graph.node if n.op_type=='Conv' and n.input[1] == head+'.weight')
        assert node.input[2] == head+'.bias'
        taps.append(node.input[0])
        m.graph.output.append(onnx.helper.make_tensor_value_info(node.input[0],onnx.TensorProto.FLOAT,[1,None,None,None]))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    opts.log_severity_level=3
    return ort.InferenceSession(m.SerializeToString(),opts,providers=["CPUExecutionProvider"])

def predictions(session, img, person):
    x,offset,size=prep(img,person)
    output=session.run(None,{session.get_inputs()[0].name:x})
    start=0
    for k,tap in enumerate(output[-3:]):
        stride=8<<k
        n=tap.shape[2]*tap.shape[3]
        features=tap[0].reshape(tap.shape[1],n).T
        if person:
            prob=output[k][0,:,0]
            distribution=output[k+3][0].reshape(n,4,8)
            exp=np.exp(distribution-distribution.max(axis=2,keepdims=True))
            dist=exp.dot(np.arange(8))/exp.sum(axis=2)*stride
            y,x=np.indices(tap.shape[-2:]).reshape(2,-1)*stride+(stride-1)*.5
            boxes=np.stack([x,y,x,y],1)+dist*[-1,-1,1,1]
            aux=np.ones(n)
        else:
            raw=output[0][0,start:start+n]
            prob=raw[:,4]
            aux=raw[:,5]
            boxes=np.hstack([raw[:,:2]-.5*raw[:,2:4],raw[:,:2]+.5*raw[:,2:4]])
        start+=n
        yield features,prob,aux,np.clip((boxes-offset)/size,0,1)

def train_rows(session, items, person):
    records=[[] for _ in range(3)]
    for idx,row in enumerate(items):
        for img,truth in variants(*load_image(row)):
            for k,(features,p,aux,boxes) in enumerate(predictions(session,img,person)):
                score=p*aux
                # Up to two strong anchors per confirmed object. Never infer a negative
                # simply because a nearby object wasn't annotated in a positive image.
                pos=set()
                for ref in truth:
                    iou=overlap(boxes,ref)
                    good=np.where((iou>=(.40 if person else .24)) & (score>(.035 if person else .06)))[0]
                    priority=iou[good]*np.sqrt(score[good])
                    pos.update(good[np.argsort(priority)[-2:]].tolist())
                neg=np.argsort(score)[-8:] if not len(truth) else []
                examples=[(i,1) for i in pos]+[(i,-1) for i in neg if score[i]>.035]
                # Penalize changes away from reviewed targets using representative activations.
                examples.extend((i,0) for i in np.argsort(score)[-42:] if i not in pos)
                for i,label in examples:
                    records[k].append((features[i].copy(),p[i],aux[i],label,idx))
    return records

def solve(samples, person, penalty):
    """Ridge fit to a residual in log-odds, with priors for unlabelled activations."""
    x,p,aux,labels,index=map(np.asarray,zip(*samples))
    x=np.column_stack([x,np.ones(len(x))])
    pos,neg,prior=labels==1,labels==-1,labels==0
    if len(set(index[pos]))<2 or not neg.any():
        return np.zeros(x.shape[1])
    goal=(.54 if person else .34)
    logit=lambda a: np.log(a/(1-a))
    target=np.clip(goal/np.maximum(aux,1.e-5),.01,.90)
    y=np.zeros(len(labels))
    y[pos]=np.clip((logit(target)-logit(np.clip(p,.001,.999)))[pos],.02,1.35)
    y[neg]=-np.clip(p[neg]*aux[neg]/goal,.2,1.2)
    w=pos/max(1,pos.sum())+.65*neg/max(1,neg.sum())+2*prior/max(1,prior.sum())
    gram=(x.T*w)@x
    reg=penalty*np.trace(gram)/len(gram)
    return np.linalg.solve(gram+reg*np.eye(len(gram)), (x.T*w)@y)

def export(source, output, person, slopes, strength):
    model=onnx.load(source)
    entries={v.name:v for v in model.graph.initializer}
    for name,coef in zip(head_names(person),slopes):
        for sub,delta in [(".weight",coef[:-1]),(".bias",coef[-1:])]:
            tensor=entries[name+sub]
            values=numpy_helper.to_array(tensor).copy()
            values[0:1]+=strength*delta.reshape(values[0:1].shape)
            tensor.CopyFrom(numpy_helper.from_array(values,name+sub))
    onnx.checker.check_model(model)
    onnx.save(model,output)

def main():
    arg=argparse.ArgumentParser()
    arg.add_argument("stage",choices=["larvas","pessoas"])
    arg.add_argument("source",type=Path)
    arg.add_argument("manifest",type=Path)
    arg.add_argument("out",type=Path)
    a=arg.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    person=a.stage=="pessoas"
    rows=json.loads(a.manifest.read_text())
    train=[r for r in rows if r["split"]=="train"]
    groups={r["os"] for r in train}
    if groups & {r["os"] for r in rows if r["split"]!="train"}:
        raise ValueError("OS compartilhada entre treino e avaliação")
    if len({r["os"] for r in train if r["xyxy"]})<2 or all(r["xyxy"] for r in train):
        raise ValueError("Insufficient reviewed positive or negative examples")
    session=open_features(a.source,person)
    records=train_rows(session,train,person)
    stats=dict(stage=a.stage,os=sorted(groups),images=len(train),objects=sum(len(r["xyxy"]) for r in train),
               controls=sum(not r["xyxy"] for r in train),sha256=hashlib.sha256(a.source.read_bytes()).hexdigest(),
               matches=[sum(1 for row in rec if row[3]==1) for rec in records])
    print(stats)
    (a.out/'fit.json').write_text(json.dumps(stats,indent=2))
    if not any(stats['matches']):
        raise ValueError("No matched positive anchors")
    for penalty in (.1,1.,8.):
        slopes=[solve(rec,person,penalty) for rec in records]
        print(penalty,[round(float(np.linalg.norm(b)),5) for b in slopes])
        for strength in (.3,.6,1.):
            export(a.source,a.out/f"{a.stage}-{penalty}-{strength}.onnx",person,slopes,strength)

if __name__=="__main__":
    main()
