// The application supplies only the Java bridge and numeric arguments. No user script is evaluated.
if (!Array.prototype.at) Array.prototype.at = function(index) {
    return this[index<0 ? this.length+index : index];
};
const performance={now:()=>bridge.millis()};
let lastMessage, lastError;
const self={
    postMessage(message) {
        if(message.type==='result' || message.type==='error') lastMessage=message;
    }
};
const console={warn(){},error(e){lastError=String(e);}};
class OffscreenCanvas {
    constructor(w,h) {this.width=w;this.height=h;}
    getContext() {return this;}
    fillRect() {bridge.clear();}
    drawImage(bitmap,x,y,w,h,dx,dy,dw,dh) {
        if(this===context) bridge.draw(x,y,w,h,dx,dy,dw,dh);
        else this.region=[x,y,w,h];
    }
    getImageData(x,y,w,h) {
        const raw=bridge.rgba(...this.region,w,h);
        const data=new Uint8Array(raw.length);
        for(let i=0;i<data.length;i++) data[i]=raw.charCodeAt(i)-1;
        return {data};
    }
}
function detectInput(stage,region,ratio,proposalScore) {
    const index=stage===stages.areas?0:stage===stages.areasAproximacao?1:stage===stages.aguaRasa?2:3;
    const data=Float32Array.from(JSON.parse(bridge.infer(index)));
    const stride=5+stage.labels.length;
    return decodeDetections({data,dims:[1,data.length/stride,stride]},stage,region,ratio,proposalScore);
}
/* IJA_FRAME_PATH */
for(const stage of Object.values(stages)) stage.session=true;
stages.areas.minScore=.29;
stages.areas.minScores={agua_visivel:.22};
stages.larvas.minScore=/* LARVA_THRESHOLD */;
function androidFrame(width,height,mode,at,generation,detail,recorded) {
    const bitmap={width,height,close(){}};
    lastMessage=lastError=undefined;
    if(mode===1 || mode===2) {
        const stage=mode===1 ? stages.areasAproximacao : stages.aguaRasa;
        lastMessage={boxes:detect(bitmap,{x:0,y:0,width,height},stage)};
    } else {
        // The monitor can skip multiple seconds between inferences. Use the shared detail scan
        // on each sampled larval frame without stopping playback. Review all visual candidates.
        runFrame({type:'frame',id:1,bitmap,buscarLarvas:mode===3,detalhe:detail || mode===3,
            videoGravado:recorded,geracao:generation,tempoVideo:at/1000});
    }
    if(!lastMessage || !lastMessage.boxes) throw new Error(lastError||'No frame result');
    const boxes=lastMessage.boxes;
    // Reserve space for larvae when a frame contains both water and a large cluster.
    return boxes.filter(b=>b.label==='larva').concat(boxes.filter(b=>b.label!=='larva'))
        .slice(0,24).map(b=>[b.label==='larva'?2:b.label==='agua_visivel'?0:1,b.score,
            b.x/width,b.y/height,(b.x+b.width)/width,(b.y+b.height)/height].join(',')).join('|');
}
