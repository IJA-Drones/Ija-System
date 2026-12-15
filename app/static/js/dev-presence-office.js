import { WIDTH, HEIGHT, COL, ROW, project, stations } from './dev-office-layout.js';
import { furnishOperations } from './dev-office-operations.js';
import { furnishServices } from './dev-office-services.js';
import { furnishBusiness } from './dev-office-business.js';
import { drawFarm } from './dev-office-farm.js';
import { drawYard } from './dev-office-yard.js';

// Orthographic 2:1 projection. The same grid is used for every piece of furniture.
const ink = '#273849';
const palette = {
  sede: ['#a7d1cf', '#659a9d'], campo: ['#bbced8', '#6c91ac'],
  gestao: ['#cccae1', '#8886aa'], saude: ['#ace0d8', '#5da4a2'],
  financeiro: ['#a8c5de', '#6686ae'],
};

function workstation(ctx, room, index) {
  const theme = palette[room.theme];
  const point = (x, y, z) => [(x + y) * 24, (y - x) * 12 - z * 28];
  function polygon(vertices, color, edge = ink) {
    ctx.beginPath();
    for (const vertex of vertices) ctx.lineTo(...point(...vertex));
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
    if (edge) {
      ctx.strokeStyle = edge;
      ctx.stroke();
    }
  }
  function top(x, y, z, w, d, color, edge) {
    polygon([[x,y,z], [x+w,y,z], [x+w,y+d,z], [x,y+d,z]], color, edge);
  }
  function front(x, y, z, w, h, color, edge) {
    polygon([[x,y,z], [x+w,y,z], [x+w,y,z+h], [x,y,z+h]], color, edge);
  }
  function side(x, y, z, d, h, color, edge) {
    polygon([[x,y,z], [x,y+d,z], [x,y+d,z+h], [x,y,z+h]], color, edge);
  }
  function box(x, y, z, w, d, h, lid, face, end) {
    side(x,y,z,d,h,end);
    front(x,y+d,z,w,h,face);
    top(x,y,z+h,w,d,lid);
  }
  const wood = ['#efa76c','#bb6846','#91503c'];
  const metal = ['#b0c8d7','#8298ad','#5e748e'];
  const dark = ['#50647c','#344158','#263249'];
  const paper = ['#fff5d7','#ddcdb0','#ac9981'];
  function drawers(x, y, height) {
    box(x,y,0,1.15,1.2,height,...metal);
    for(let i=0; i<3; i++) {
      const z = i*height/3;
      front(x+.06,y+1.21,z+.06,1.03,height/3-.11,'#95aabe');
      front(x+.4,y+1.22,z+height/5,.35,.06,'#d5eaf3');
    }
  }
  function monitor(x, y) {
    box(x+.49,y,1.05,.35,.46,.1,...dark);
    box(x+.55,y+.1,1.1,.18,.15,.25,...dark);
    box(x,y,1.3,1.5,.14,.96,...dark);
    front(x+.08,y+.15,1.39,1.34,.78,'#1a3045');
    const bars = ['#74d2dc','#70c699','#f9cb7f','#9bbcea'];
    for(let i=0; i<5; i++) {
      front(x+.18,y+.16,1.51+i*.125,.38+((i*3+index)%5)*.15,.052,bars[i%4],null);
    }
    box(x+.12,y+.78,1.05,1.2,.46,.065,...dark);
    for(let k=0; k<3; k++) top(x+.2,y+.84+k*.13,1.12,1,.055,'#8594a4',null);
  }
  function plant(x, y) {
    box(x,y,0,.62,.62,.64,'#76503f','#cf9064','#9f5b43');
    box(x-.05,y-.05,.54,.72,.72,.14,'#5c503a','#e8b686','#bc7a4d');
    for(let i=0;i<9;i++) {
      const a=i*2.4;
      const dx=Math.sin(a)*.61, dy=Math.cos(a)*.61;
      const h=1.32+(i%3)*.21;
      polygon([[x+.3,y+.3,.65],[x+.16+dx,y+.25+dy,h-.23],[x+.32+dx,y+.37+dy,h],[x+.47+dx,y+.38+dy,h-.35]],
        ['#3d805e','#77b06d','#5b9961'][i%3],'#31594b');
    }
  }
  function chair(x, y) {
    for (let n=0;n<5;n++) {
      const a=n*Math.PI*.4;
      const dx=Math.cos(a)*.53,dy=Math.sin(a)*.53;
      const [px,py]=point(x+dx,y+dy,.09);
      ctx.strokeStyle=ink;
      ctx.lineWidth=3;
      ctx.beginPath();
      ctx.moveTo(...point(x,y,.14));
      ctx.lineTo(px,py);
      ctx.stroke();
      ctx.fillStyle=ink;
      ctx.fillRect(px-3,py-2,6,6);
    }
    ctx.lineWidth=1.4;
    box(x-.09,y-.09,.12,.18,.18,.54,...dark);
    box(x-.53,y-.46,.58,1.06,.96,.2,'#537088','#365068','#29415b');
    box(x-.52,y+.32,.78,1.04,.16,.99,'#7d9cb3','#455e78','#2d455e');
    front(x-.43,y+.5,.88,.86,.76,'#516e89','#334b62');
  }

  function desk(x, y) {
    top(x-.12, y+.12, .01, 4.7, 1.88, '#26375038', null);
    box(x+.14, y+.12, 0, .29, 1.52, .95, ...wood);
    box(x+3.35, y+.12, 0, 1.05, 1.52, .95, ...wood);
    front(x+.42, y+.86, .28, 3.05, .62, '#8c533f');
    box(x, y, .93, 4.55, 1.85, .14, ...wood);
    for (let k=0;k<3;k++) {
      front(x+3.44, y+1.65, .09+k*.27, .87, .23, '#ce8054');
      front(x+3.75, y+1.66, .21+k*.27, .25, .04, '#efc18f', null);
    }
  }


  // Each partition is shared with the next desk. The open end faces the aisle.
  const {span} = room;
  const length = [4.9, 6.5, 5.5, 5.3, 6.8][index%5];
  const high = room.y === 0 ? 2.95 : 1.95;
  const wall = room.x+span === 58 ? 2.95 : 1.95;
  top(.06,.18,0,span-.28,6.55,'#253d5312',null);
  box(0,0,0,span,.2,high,'#dcecf2',theme[0],theme[1]);
  front(.04,.21,.04,span-.1,.16,theme[1]);
  box(0,0,high,span,.21,.105,'#f6faf6','#abcbd5','#729ca8');
  box(span-.19,.18,0,.19,length,wall,'#dcecf2',theme[1],theme[0]);
  side(span-.2,.18,.04,length,.16,'#507b88');
  box(span-.19,.18,wall,.21,length,.1,'#e4edec','#95bdc3','#6c96a4');
  if (room.y === 0) {
    front(.74,.23,1.8,5.8,.94,'#416988');
    for (let i=0;i<3;i++) front(.8+i*1.91,.24,1.88,1.83,.79,'#86b6ce');
  }
  if (room.x+span === 58) {
    side(span-.22,.61,1.33,3,1.23,'#3c6078');
    side(span-.23,.7,1.42,1.34,1.05,'#a4d3d9');
    side(span-.23,2.13,1.42,1.36,1.05,'#8eb8c8');
  }
  const tools = {ctx, point, polygon, top, front, side, box, wood, metal, dark, paper, drawers, monitor, plant, chair, desk};
  const furnish = {sede: furnishOperations, campo: furnishOperations, gestao: furnishServices,
    saude: furnishServices, financeiro: furnishBusiness};
  if (span > COL) {
    // Larger rooms on the far side have a second working surface or visitor seating.
    if (['operations','flights','accounts','finance'].includes(room.key)) {
      desk(7.9,.62);
      monitor(8.3,.86);
      monitor(10.1,.86);
      chair(9.7,3.45);
    } else if (['team','contracts','banking'].includes(room.key)) {
      for (const x of [11.28,9]) chair(x,3.9);
      box(8.21,1.35,0,4,1.54,.92,...dark);
      box(8,1.28,.92,4.4,1.8,.15,...wood);
      box(8.72,1.66,1.07,1.25,.83,.13,...paper);
    } else {
      for (const x of [11.4,10.2,9]) drawers(x,.5,1.94);
      box(9.35,2.8,0,2.12,1.47,.64,...wood);
      box(9.56,3.17,.65,1.3,.85,.6,...metal);
    }
    plant(11.9,5.45);
  }
  furnish[room.theme](room.key, tools);
  if (index%4 === 0) plant(7.45, 5.55);
  else if (index%5 === 3) drawers(7.28, 2.37, 1.72);
}

function floor(ctx) {
  function polygon(vertices,color,edge=ink) {
    ctx.beginPath();
    for (const vertex of vertices) ctx.lineTo(...project(...vertex));
    ctx.closePath();
    ctx.fillStyle=color;
    ctx.fill();
    if (edge) {
      ctx.strokeStyle=edge;
      ctx.stroke();
    }
  }
  function ground(x,y,w,d,color,z=0) {
    polygon([[x,y,z],[x+w,y,z],[x+w,y+d,z],[x,y+d,z]],color,null);
  }

  // The slab and front steps are the only edges that face the camera.
  ctx.lineWidth = 2;
  polygon([[0,0,0],[0,50,0],[0,50,-1.05],[0,0,-1.05]],'#35495b');
  polygon([[0,50,0],[58,50,0],[58,50,-1.05],[0,50,-1.05]],'#4f6472');
  ground(0,0,58,50,'#cfc6b3');
  for (let x=0;x<58;x+=2) ground(x,0,.044,50,'#9d9d91');
  for (let y=0;y<50;y+=2) ground(0,y,58,.044,'#9d9d91');
  const carpet = '#475f79', trim = '#98cfdb';
  ground(27,0,4,50,carpet);
  for (let row=0;row<5;row++) {
    const y = row*ROW;
    ground(0,y+7,58,3,carpet);
    for(const x of [0,31]) {
      ground(x,y+7.12,27,.13,trim);
      ground(x,y+9.76,27,.13,trim);
    }
    ground(27.13,y,.13,7.25,trim);
    ground(30.74,y,.13,7.25,trim);
  }

  for (let i=0;i<6;i++) {
    const y=50+i*.95, z=-i*.205;
    polygon([[26.45,y+.95,z],[31.55,y+.95,z],[31.55,y+.95,z-.2],[26.45,y+.95,z-.2]],'#536f83');
    polygon([[26.45,y,z],[26.45,y+.95,z],[26.45,y+.95,z-.2],[26.45,y,z-.2]],'#374e67');
    ground(26.45,y,5.1,.95,'#b1c3c9',z);
    ground(26.45,y+.78,5.1,.15,'#e1ebea',z);
  }
  for (const x of [26.55,31.25]) {
    polygon([[x,50,0],[x+.23,50,0],[x+.23,50,3.4],[x,50,3.4]],'#8daeba');
    polygon([[x,49.68,0],[x,50,0],[x,50,3.4],[x,49.68,3.4]],'#3b6071');
  }
  polygon([[26.55,50,3.4],[31.48,50,3.4],[31.48,50,3.07],[26.55,50,3.07]],'#264b63');
  ground(26.55,49.68,4.93,.32,'#bed9de',3.4);
  polygon([[27.8,50,3.32],[30.2,50,3.32],[30.2,50,3.17],[27.8,50,3.17]],'#57f5c0',null);
}

export function drawOffice(canvas) {
  canvas.width=WIDTH;
  canvas.height=HEIGHT;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.lineJoin='round';
  drawFarm(ctx);
  floor(ctx);
  drawYard(ctx);
  // Paint the most distant partitions first so near desks occlude them correctly.
  const backToFront = [...stations].sort((a,b) => (a.y-a.x)-(b.y-b.x));
  for (const room of backToFront) {
    ctx.save();
    ctx.translate(...project(room.x, room.y));
    ctx.lineWidth=1.6;
    workstation(ctx,room,stations.indexOf(room));
    ctx.restore();
  }
}
