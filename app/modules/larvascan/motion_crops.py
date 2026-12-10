"""Recortes estabilizados para revisão de movimento pela OpenAI."""

import math
from io import BytesIO
from typing import NamedTuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

cv2.setNumThreads(2)

class RegisteredFrame(NamedTuple):
    image: np.ndarray
    coverage: np.ndarray


class MotionCrops(NamedTuple):
    proposals: list
    sheets: list
    frames: list


def gray(frame):
    return cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)

def registration(previous, current):
    height, width = current.shape[:2]
    shape = (min(640, width), min(360, height))
    older, fresh = (cv2.resize(gray(f), shape, interpolation=cv2.INTER_AREA) for f in (previous, current))
    criteria = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 35, .00014)

    def fit(initial):
        try:
            agreement, transform = cv2.findTransformECC(fresh, older, initial, cv2.MOTION_AFFINE, criteria, None, 5)
        except cv2.error:
            return None
        if agreement >= .90 and .75 < np.linalg.det(transform[:, :2]) < 1.33:
            return transform
        return None

    a = fit(np.eye(2, 3, dtype=np.float32))
    if a is None:
        window = cv2.createHanningWindow(shape, cv2.CV_32F)
        (dx, dy), response = cv2.phaseCorrelate(fresh.astype(np.float32), older.astype(np.float32), window)
        if response >= .06 and abs(dx) < shape[0] * .18 and abs(dy) < shape[1] * .18:
            a = fit(np.float32([[1, 0, dx], [0, 1, dy]]))
    if a is None:
        return None
    scale = np.float32([width / shape[0], height / shape[1]])
    a[:, :2] *= scale[:, None] / scale[None, :]
    a[:, 2] *= scale
    image = cv2.warpAffine(previous, a, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                           borderMode=cv2.BORDER_REPLICATE)
    limits = np.float32([[[0, 0], [width-1, 0], [width-1, height-1], [0, height-1]]])
    coverage = cv2.transform(limits, cv2.invertAffineTransform(a))[0] / np.float32([width, height])
    return RegisteredFrame(image, coverage)


def coverage_mask(registered, size, *, origin=(0, 0), dimensions=None):
    width, height = size
    vertices = np.round(registered.coverage * (dimensions or size) - origin).astype(np.int32)
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.fillConvexPoly(mask, vertices, 1)
    return mask


def motion_coverage(registered, size):
    # O filtro de contraste usa a vizinhança do alvo. Exclui a transição na borda da sobreposição.
    return cv2.erode(coverage_mask(registered, size), np.ones((17, 17), np.uint8),
                     borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0


def crop_frame(frame, x, y, width, height, dimensions):
    if not isinstance(frame, RegisteredFrame):
        return Image.fromarray(frame[y:y+height, x:x+width])
    region = frame.image[y:y+height, x:x+width].copy()
    valid = coverage_mask(frame, (width, height), origin=(x, y), dimensions=dimensions)
    region[valid == 0] = (40, 44, 48)
    return Image.fromarray(region)

def refine(frame, point, expected):
    """Ajusta a caixa aos pixels do corpo no último quadro."""
    height, width = frame.shape[:2]
    x, y = point
    radius = min(95, max(28, round(expected * 2.4)))
    left, top = max(0, x-radius), max(0, y-radius)
    roi = gray(frame[top:min(height, y+radius+1), left:min(width, x+radius+1)])
    contrast = cv2.GaussianBlur(roi.astype(np.float32), (0, 0), 12) - roi
    mask = (contrast > max(4.5, contrast.max()*.22)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3,3), np.uint8))
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
    viable = []
    for (sx, sy, w, h, area), (cx, cy) in zip(stats[1:], centers[1:]):
        dist = math.hypot(left+cx-x, top+cy-y)
        if 12 <= area <= 2200 and 5 <= max(w,h) <= 125 and dist <= max(20, expected*.78):
            viable.append((dist, sx, sy, w, h))
    if viable:
        _, sx, sy, w, h = min(viable)
        margin = max(3, round(max(w,h)*.10))
        x1, y1 = max(0,left+sx-margin), max(0,top+sy-margin)
        x2, y2 = min(width,left+sx+w+margin), min(height,top+sy+h+margin)
    else:
        half = max(9, min(42, round(expected*.73)))
        x1, y1 = max(0,x-half), max(0,y-half)
        x2, y2 = min(width,x+half), min(height,y+half)
    return [x1/width,y1/height,(x2-x1)/width,(y2-y1)/height]

def candidates(current, recent, limit):
    height, width = current.shape[:2]
    if not recent:
        return []
    ratio = min(1, 1920 / width)
    size = (round(width*ratio), round(height*ratio))
    def reduced(im):
        return cv2.GaussianBlur(cv2.resize(gray(im),size,interpolation=cv2.INTER_AREA),(5,5),1.05).astype(np.float32)
    target = reduced(current)
    dark = cv2.GaussianBlur(target,(0,0),10)-target
    ranked = []
    for old in recent:
        valid = motion_coverage(old, size)
        diff = target - reduced(old.image)
        diff -= cv2.GaussianBlur(diff,(0,0),8)
        diff[~valid] = 0
        mask = ((diff < -2.9) & (dark > 4.8)).astype(np.uint8)
        _, components, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
        for j,(x,y,w,h,area) in enumerate(stats[1:],1):
            if not (5 <= area <= 360 and 4 <= max(w,h) <= 66):
                continue
            mx,my = (round(v) for v in centers[j])
            if not (21 < mx < size[0]-21 and 21 < my < size[1]-21):
                continue
            local = diff[my-18:my+19,mx-18:mx+19]
            bright = np.count_nonzero(local>3.2)
            if not max(3,area*.12) < bright < max(275,area*5):
                continue
            if np.count_nonzero(np.abs(local)>5.5)>590:
                continue
            amp = -(diff[y:y+h,x:x+w])[components[y:y+h,x:x+w]==j].mean()
            score = amp * math.sqrt(area) / (1 + .026*max(w,h))
            ranked.append((float(score),round(mx/ratio),round(my/ratio),max(w,h)/ratio))
    selected = []
    min_dist = max(42,width*.016)
    for score,x,y,span in sorted(ranked,reverse=True):
        if any(math.hypot(x-proposal['x'],y-proposal['y'])<min_dist for proposal in selected):
            continue
        selected.append(dict(x=x,y=y,score=round(score,3),box=refine(current,(x,y),span)))
        if len(selected) == limit:
            break
    return selected

def extend_box(current, box):
    """Expande sobre pixels conectados de menor contraste, mantendo a âncora."""
    height, width = current.shape[:2]
    x, y, w, h = [round(v*d) for v,d in zip(box,(width,height,width,height))]
    mx, my = x+w/2, y+h/2
    margin = max(10,round(max(w,h)*.80))
    x0,y0=max(0,x-margin),max(0,y-margin)
    x1,y1=min(width,x+w+margin),min(height,y+h+margin)
    levels=gray(current[y0:y1,x0:x1]).astype(np.float32)
    if levels.size==0:
        return box
    response=cv2.GaussianBlur(levels,(0,0),max(6.0,min(16.0,max(w,h)/2)))-levels
    anchor=response[y-y0:y-y0+h,x-x0:x-x0+w]
    if anchor.size==0 or float(anchor.max())<5:
        return box
    threshold=max(3.1,float(np.percentile(anchor,94))*.30)
    mask=cv2.morphologyEx((response>=threshold).astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    _, components, stats, _ = cv2.connectedComponentsWithStats(mask,8)
    anchor_labels=components[y-y0:y-y0+h,x-x0:x-x0+w]
    ids,counts=np.unique(anchor_labels[anchor_labels>0],return_counts=True)
    if not len(ids):
        return box
    j=ids[counts.argmax()]
    X,Y,W,H,area=stats[j]
    if area<10 or W>max(26,w*2.15) or H>max(26,h*2.15):
        return box
    center=(x0+X+W/2, y0+Y+H/2)
    if math.dist(center,(mx,my))>max(10,max(w,h)*.63):
        return box
    pad=max(3,round(max(W,H)*.08))
    X,Y=max(0,x0+X-pad),max(0,y0+Y-pad)
    right,bottom=min(width,x0+stats[j,0]+W+pad),min(height,y0+stats[j,1]+H+pad)
    if right-X<w*.70 or bottom-Y<h*.70:
        return box
    return [X/width,Y/height,(right-X)/width,(bottom-Y)/height]

def make_sheet(proposals, frames, when, *, closeup=False):
    panel_width, panel_height = (236, 176) if closeup else (168, 118)
    minimum, width_factor, height_factor = (112, 3.9, 5) if closeup else (160, 3.6, 4.7)
    heading=21
    height,width=frames[-1].shape[:2]
    canvas=Image.new('RGB',(len(frames)*panel_width,len(proposals)*(heading+panel_height)), '#12171b')
    draw=ImageDraw.Draw(canvas)
    for row,proposal in enumerate(proposals):
        X,Y,W,H=proposal['box']
        rw=min(width,max(minimum,round(width*W*width_factor),round(height*H*height_factor)))
        rh=min(height,round(rw*panel_height/panel_width))
        x=max(0,min(width-rw,round(width*(X+W/2)-rw/2)))
        y=max(0,min(height-rh,round(height*(Y+H/2)-rh/2)))
        top=row*(heading+panel_height)
        draw.text((4,top+3),f'{proposal["id"]} · {when:.3f} s',fill='white')
        for i,frame in enumerate(frames):
            img=crop_frame(frame,x,y,rw,rh,(width,height))
            thumb=img.resize((panel_width-2,panel_height-2),Image.Resampling.BILINEAR)
            left=i*panel_width
            canvas.paste(thumb,(left,top+heading))
            if i!=len(frames)-1:
                continue
            sx,sy=thumb.width/rw,thumb.height/rh
            bx,by=left+(X*width-x)*sx,top+heading+(Y*height-y)*sy
            br,bb=bx+W*width*sx,by+H*height*sy
            leg=max(2,min(6,int(min(br-bx,bb-by)/3)))
            for px,py,horizontal,vertical in ((bx,by,1,1),(br,by,-1,1),(bx,bb,1,-1),(br,bb,-1,-1)):
                draw.line((px+leg*horizontal,py,px,py,px,py+leg*vertical),fill='#65eaff',width=1)
    stream=BytesIO()
    canvas.save(stream,format='JPEG',quality=92)
    return stream.getvalue()


def shape_candidates(current, registered):
    """Recupera corpos alongados que ficaram fora dos maiores sinais de movimento."""
    height, width = current.shape[:2]
    ratio = min(1, 1920 / max(height, width))
    size = (round(width * ratio), round(height * ratio))

    def reduced(image):
        levels = cv2.resize(gray(image), size, interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(levels, (3, 3), .65).astype(np.float32)

    now = reduced(current)
    dark = cv2.GaussianBlur(now, (0, 0), 9) - now
    motion = np.zeros_like(now)
    for earlier in registered:
        delta = reduced(earlier.image) - now
        change = delta - cv2.GaussianBlur(delta, (0, 0), 9)
        change[~motion_coverage(earlier, size)] = 0
        motion = np.maximum(motion, change)
    mask = cv2.morphologyEx((dark > 6).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, components, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
    ranked = []
    for idx, ((x, y, w, h, area), (cx, cy)) in enumerate(zip(stats[1:], centers[1:]), 1):
        if not (9 <= area <= 1700 and 8 <= max(w, h) <= 105 and w * h <= 3900):
            continue
        part = components[y:y+h, x:x+w] == idx
        change = motion[y:y+h, x:x+w][part]
        moving = np.mean(change > 5.2)
        if moving < .18:
            continue
        minor, major = np.linalg.eigvalsh(np.cov(np.nonzero(part)))
        if major < max(5, minor * 1.65):
            continue
        pad = max(4, round(max(w, h) * .12))
        left, top = max(0, x - pad), max(0, y - pad)
        right, bottom = min(size[0], x + w + pad), min(size[1], y + h + pad)
        box = [left / size[0], top / size[1], (right - left) / size[0], (bottom - top) / size[1]]
        score = float(np.mean(change) * moving * min(26, np.sqrt(major)) / (1 + .08 * min(w, h)))
        ranked.append({"score": score, "x": round(cx / ratio), "y": round(cy / ratio), "box": box})
    texture = float(np.quantile(np.abs(now - cv2.GaussianBlur(now, (0, 0), 2.2)), .8))
    return sorted(ranked, key=lambda box: box["score"], reverse=True), texture


def group_crops(shapes, frames):
    """Propõe uma área coletiva quando vários corpos aparecem juntos."""
    height, width = frames[-1].shape[:2]
    rows, cols = 3, 4
    regions = [[] for _ in range(rows * cols)]
    for shape in shapes:
        col = min(cols - 1, shape["x"] * cols // width)
        row = min(rows - 1, shape["y"] * rows // height)
        regions[row * cols + col].append(shape["box"])
    dense = sorted(enumerate(regions), key=lambda item: len(item[1]), reverse=True)
    groups = []
    for cell, boxes in dense[:5]:
        if len(boxes) < 7:
            break
        row, col = divmod(cell, cols)
        x, y = max(0, col / cols - .025), max(0, row / rows - .025)
        right, bottom = min(1, (col + 1) / cols + .025), min(1, (row + 1) / rows + .025)
        groups.append({"id": f"G{len(groups) + 1:02}", "box": [x, y, right - x, bottom - y], "group": True})
    if not groups:
        return [], None
    panel_width, panel_height = 352, 236
    sheet = Image.new("RGB", (panel_width * 3, (panel_height + 22) * len(groups)), "#12171b")
    draw = ImageDraw.Draw(sheet)
    for row, marking in enumerate(groups):
        x, y, w, h = marking["box"]
        bounds = (round(x * width), round(y * height), round((x + w) * width), round((y + h) * height))
        top = row * (panel_height + 22)
        draw.text((4, top + 4), marking["id"], fill="white")
        for column, frame in enumerate((frames[0], frames[len(frames) // 2], frames[-1])):
            left, top, right, bottom = bounds
            crop = crop_frame(frame, left, top, right-left, bottom-top, (width, height))
            crop.thumbnail((panel_width - 2, panel_height - 2), Image.Resampling.LANCZOS)
            sheet.paste(crop, (column * panel_width, top + 22))
    stream = BytesIO()
    sheet.save(stream, format="JPEG", quality=92)
    return groups, stream.getvalue()


def motion_crops(frames, time, limit=10):
    """Procura deslocamentos curtos e longos e mantém as caixas no último quadro."""
    current=frames[-1]
    height, width = current.shape[:2]
    if len(frames) < 2 or min(height, width) < 64:
        return MotionCrops([], [], [])
    aligned = [registration(frame, current) for frame in frames[-5:-1]]
    registered = [frame for frame in aligned if frame is not None]
    if not registered:
        return MotionCrops([], [], [])
    short = [frame for frame in aligned[-2:] if frame is not None]
    ranked = candidates(current, short, limit=40)
    proposals = ranked[:min(limit, 8)]
    if len(frames)>3:
        distant = [frame for frame in aligned[:2] if frame is not None]
        more = candidates(current, distant, limit=6)
        proposal_sep=max(22,current.shape[1]*.012)
        for item in more:
            if all(math.hypot(item['x']-p['x'],item['y']-p['y'])>=proposal_sep for p in proposals):
                proposals.append(item)
            if len(proposals)>=limit:
                break
    shapes, texture = shape_candidates(current, registered)
    # Reserva espaço para diferentes regiões, inclusive quando uma área com reflexo domina o ranking.
    shape_regions = set()
    shape_picks = []
    for shape in shapes:
        region = (shape["x"] * 6 // width, shape["y"] * 5 // height)
        if region in shape_regions:
            continue
        shape_picks.append(shape)
        shape_regions.add(region)
        if len(shape_picks) == 10:
            break
    proposals = shape_picks + [p for p in proposals if all(
        math.dist((p["x"], p["y"]), (s["x"], s["y"])) > width * .008 for s in shape_picks
    )]
    motion_regions = set()
    for item in ranked:
        region = (item["x"] * 4 // width, item["y"] * 3 // height)
        if region in motion_regions:
            continue
        motion_regions.add(region)
        if all(math.dist((item["x"], item["y"]), (p["x"], p["y"])) > width * .008 for p in proposals):
            proposals.append(item)
    for index,proposal in enumerate(proposals,1):
        proposal['id']=f'R{index:02}'
        proposal['box']=extend_box(current,proposal['box'])
    aligned_frames = [*registered, current]
    sheet_rows = 8
    sheets = [make_sheet(proposals[index:index + sheet_rows], aligned_frames, time)
              for index in range(0, len(proposals), sheet_rows)]
    if texture <= 2.6:
        groups, group_sheet = group_crops(shapes, aligned_frames)
        if groups:
            proposals.extend(groups)
            sheets.append(group_sheet)
    return MotionCrops(proposals, sheets, aligned_frames)
