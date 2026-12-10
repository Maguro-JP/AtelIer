"""Final review: a late effect passing cannot erase an earlier stage failure."""
from scipy import ndimage as ndi
import numpy as np

ORDER=("清書","下塗り","影","光","ハイライト","エフェクト")
def final_route(evidence):
    for stage in ORDER:
        row=evidence.get(stage)
        if not row or row["status"] not in ("pass","skip"):
            return {"complete":False,"return_to":stage,
                    "reason":row.get("reasons",[]) if row else ["検品記録がありません"]}
        if row["status"]=="skip" and not row.get("optional",False):
            return {"complete":False,"return_to":stage,"reason":["必須工程をスキップしています"]}
    return {"complete":True,"return_to":None,"reason":[]}

def paint_gaps(flat_alpha, clear_gray, expected):
    """Exclude ink and the outer margin. Keep each local issue separately."""
    a=np.asarray(flat_alpha); ink=np.asarray(clear_gray)
    inside=ndi.distance_transform_edt(np.asarray(expected,bool))>3.2
    # Remove tiny disconnected noise before counting coherent missing paint.
    missing=(a==0)&inside&(ink>220)
    labels,_=ndi.label(missing,np.ones((3,3),np.uint8))
    kept=[]
    for k,box in enumerate(ndi.find_objects(labels),1):
        if box is None:continue
        py,px=box
        size=int((labels[box]==k).sum())
        if size>=15:
            kept.append((size,(px.start,py.start,px.stop,py.stop)))
    return sorted(kept,reverse=True)


def retry_from(names, stage_left, fallback):
    """Return to the earliest affected stage that actually owns drawing."""
    candidates={"清書","下塗り","影","面の光","ハイライト"}
    for i,stage in enumerate(names):
        if stage not in candidates: continue
        bits=stage_left.get(str(i),{})
        if any(bool(x) for x in bits.values()):
            return stage
    return fallback
