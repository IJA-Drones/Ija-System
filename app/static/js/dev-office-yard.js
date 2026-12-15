import { GATE, WIDTH, HEIGHT, YARD_OFFSET, project } from './dev-office-layout.js';

const pads = [project(37, 59.6), project(52, 59.6)];
const outline = '#354c53';

function polygon(ctx, vertices, color, edge) {
  ctx.beginPath();
  for (const [x, y] of vertices) ctx.lineTo(x, y);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  if (edge) {
    ctx.strokeStyle = edge;
    ctx.stroke();
  }
}

function tile(ctx, x, y, w, d, color, z = 0) {
  polygon(ctx, [project(x,y,z), project(x+w,y,z), project(x+w,y+d,z), project(x,y+d,z)], color);
}

function wall(ctx, x, y, w, d, height = .53) {
  const far = project(x+w, y+d);
  const near = project(x, y+d);
  const end = project(x, y);
  const a = project(x+w, y+d, height);
  const b = project(x, y+d, height);
  const c = project(x, y, height);
  polygon(ctx, [end, near, b, c], '#50666b', outline);
  polygon(ctx, [near, far, a, b], '#829993', outline);
  polygon(ctx, [c, b, a, project(x+w,y,height)], '#d6e4d8', outline);
}

function oval(ctx, x, y, w, h, color, edge) {
  ctx.beginPath();
  ctx.ellipse(x, y, w, h, 0, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.fill();
  if (edge) {
    ctx.strokeStyle = edge;
    ctx.stroke();
  }
}

function tree(ctx, x, y, scale) {
  ctx.save();
  ctx.translate(x,y);
  ctx.scale(scale,scale);
  oval(ctx, 8, 0, 59, 21,'#214e4640');
  ctx.fillStyle = '#604a39';
  ctx.fillRect(-9,-86,18,87);
  ctx.fillStyle = '#aa784a';
  ctx.fillRect(-6,-86,6,85);
  for (const [dx,dy,r] of [[22,-59,33],[-23,-54,34],[0,-94,42],[-20,-82,31],[6,-65,35]]) {
    oval(ctx,dx,dy,r,r,'#28785b','#265944');
    oval(ctx,dx-5,dy-6,r-4,r-5,'#50995c');
    oval(ctx,dx-10,dy-14,r*.6,r*.53,'#81b962');
  }
  ctx.restore();
}

function pad(ctx, x, y) {
  ctx.save();
  ctx.translate(x, y);
  ctx.lineWidth = 2.5;
  oval(ctx, 0, 6, 144, 72, '#465d60', outline);
  oval(ctx, 0, 0, 144, 72, '#8caaa5', outline);
  oval(ctx, 0, 0, 132, 66, '#435d71', '#cdddd4');
  oval(ctx, 0, 0, 108, 54, '#f8c969');
  oval(ctx, 0, 0, 101, 50.5, '#516c7a');
  // Paint the H on the same inclined plane as the office tiles.
  ctx.save();
  ctx.transform(1, -.5, 1, .5, 0, 0);
  ctx.fillStyle = '#ffefbb';
  ctx.fillRect(-36,-44,13,88);
  ctx.fillRect(23,-44,13,88);
  ctx.fillRect(-23,-7,46,14);
  ctx.restore();
  for (const dx of [-98, 98]) {
    for (const dy of [-50, 50]) {
      oval(ctx,dx,dy,12,6,'#253746');
      oval(ctx,dx,dy-3,10,5,'#fff2bc');
    }
  }
  ctx.restore();
}

function windsock(ctx, x, y) {
  ctx.save();
  ctx.translate(x,y);
  oval(ctx,0,0,19,9,'#647b76',outline);
  ctx.fillStyle = '#304a58';
  ctx.fillRect(-4,-101,8,102);
  ctx.fillStyle = '#dbe5dc';
  ctx.fillRect(-2,-99,3,99);
  for (let i = 0; i < 6; i++) {
    const left = i * 11;
    const high = -99 + i * 4;
    const low = -72 + i;
    polygon(ctx, [[left,high], [left+11,high+4], [left+11,low+1], [left,low]],
      i % 2 ? '#fff2cf' : '#ef7543');
  }
  oval(ctx,0,-85,5,14,'#c84e32',outline);
  ctx.restore();
}

function accessPath(ctx) {
  const start = 50;
  const end = start + YARD_OFFSET;
  const edge = GATE - 2.5;
  // The stone deck meets the office slab at the same level as the last aisle.
  polygon(ctx, [project(edge,start), project(edge,end), project(edge,end,-.75),
    project(edge,start,-.75)], '#405966', outline);
  tile(ctx,edge,start,5,YARD_OFFSET,'#657e80');
  const slab = YARD_OFFSET / 6;
  for (let row = 0; row < 6; row++) {
    for (let col = 0; col < 2; col++) {
      const stone = (row + col) % 2 ? '#c8c6b3' : '#d3ceba';
      tile(ctx,GATE-1.48+col*1.5,start+row*slab,1.46,slab-.04,stone);
    }
  }
  for (const side of [1, -1]) {
    const center = GATE + side * 2;
    tile(ctx,center-.45,start,.9,YARD_OFFSET,'#90a797');
    tile(ctx,center+side*.4,start,.085,YARD_OFFSET,'#d7e4d4');
    for (const y of [start+1.24, start+YARD_OFFSET/2, end-1.24]) {
      const [x,py] = project(center,y);
      oval(ctx,x,py,20,10,'#ffed9c55');
      wall(ctx,center-.2,y-.2,.4,.4,.76);
      oval(ctx,x,py-22,12,7,'#233e50');
      oval(ctx,x,py-24,9,5,'#fff1a9');
      oval(ctx,x,py-26,6,3,'#fff9d4');
    }
    for (const y of [start+1.81, end-3.43]) {
      wall(ctx,center-.4,y,.8,1.62,.28);
      tile(ctx,center-.32,y+.08,.64,1.46,'#604c3f',.3);
      for (let i = 0; i < 4; i++) {
        const [x,py] = project(center,y+.25+i*.37,.47);
        oval(ctx,x,py,12,8,'#35735a','#315e4f');
        oval(ctx,x-2,py-4,10,6,i % 2 ? '#7dab57' : '#58a865');
        ctx.fillStyle = i % 2 ? '#fff1ca' : '#ffb38e';
        ctx.fillRect(x-3,py-8,4,4);
      }
    }
  }
}

export function drawYard(ctx) {
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineWidth = 1.6;
  accessPath(ctx);
  ctx.translate(24 * YARD_OFFSET, 12 * YARD_OFFSET);
  tile(ctx,31,50,27,17,'#8ebd7b');
  for (let x = 31; x < 58; x += 4) tile(ctx,x,50,2,17,'#7eaf70');
  // Deterministic grass tufts keep the scenery still between refreshes.
  for (let i = 0; i < 152; i++) {
    const [x,y] = project(31.4 + ((i*179)%262)/10, 50.4 + ((i*449)%162)/10);
    ctx.fillStyle = i % 2 ? '#b0d58b' : '#579265';
    ctx.fillRect(x,y,5,2);
    ctx.fillRect(x+5,y-2,2,3);
  }

  // One paved entrance forks to the two pads and stays clear for the pilots.
  tile(ctx,37,58.12,15,2.96,'#657d75');
  tile(ctx,GATE-1.6,50,3.2,10.9,'#657d75');
  tile(ctx,37,58.24,15,2.72,'#ccc8b3');
  tile(ctx,GATE-1.48,50,2.96,10.82,'#ccc8b3');
  for (let y = 50.8; y < 58.2; y += 1.48) tile(ctx,GATE-1.48,y,2.96,.046,'#a7a693');
  for (let x = 41; x <= 48; x += 1.4) tile(ctx,x,58.24,.045,2.72,'#a7a693');

  wall(ctx,57.7,50,.3,16.92);
  wall(ctx,31,50,11,.3);
  wall(ctx,47,50,11,.3);
  for (const x of [41.48, 47]) {
    wall(ctx,x,50,.52,.54,1.23);
    tile(ctx,x+.08,50.08,.36,.37,'#65f5cf',1.25);
  }
  for (const [x,y,scale] of [[52.5,53.25,.6], [40,54,.64], [55,64,.53], [54.2,65.4,.66]]) {
    tree(ctx,...project(x,y),scale);
  }
  windsock(ctx,...project(33.15,55.3));
  for (const [x, y] of pads) pad(ctx,x,y);

  for (const [x,y,scale] of [[32.25,57.58,.52], [32.21,59.28,.64], [41.7,65.3,.59], [40.3,65.6,.69], [48.8,65.45,.55]]) {
    tree(ctx,...project(x,y),scale);
  }
  wall(ctx,31,50,.3,17);
  wall(ctx,31,66.7,27,.3);
  for (let x = 31; x < 58; x += 3.35) wall(ctx,x,66.54,.46,.46,.71);
  for (let y = 50; y < 66; y += 3.3) wall(ctx,31,y,.46,.46,.71);
  ctx.restore();
}

function drone(ctx, x, y, rotation, flying) {
  const outline = '#1b344f';
  ctx.lineWidth = 3;
  for (const dx of [-58,58]) {
    for (const dy of [-22,22]) {
      ctx.strokeStyle = outline;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.moveTo(x,y);
      ctx.lineTo(x+dx,y+dy);
      ctx.stroke();
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#bacfd5';
      ctx.stroke();
      ctx.save();
      ctx.translate(x+dx,y+dy);
      ctx.scale(1,.42);
      if (flying) oval(ctx,0,0,39,39,'#f2ffff6b','#38546490');
      ctx.rotate(rotation * Math.sign(dx*dy));
      oval(ctx,0,0,39,6,outline);
      oval(ctx,0,0,8,8,dy>0?'#4ef8bb':'#ff8260',outline);
      ctx.restore();
    }
  }
  ctx.lineWidth = 4;
  oval(ctx,x,y,34,20,'#e6f0ed',outline);
  oval(ctx,x,y-4,23,10,'#93bbc6');
  oval(ctx,x,y+15,15,11,outline);
  oval(ctx,x,y+16,8,6,'#83e4eb');
}

// The overlay shares the office canvas coordinates. Each crop contains the
// propellers at both extremes of their orbit, the shadow and the parked drone.
export function drawFlights(canvas, pilots, tick) {
  if (canvas.width !== WIDTH) canvas.width = WIDTH;
  if (canvas.height !== HEIGHT) canvas.height = HEIGHT;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.save();
  ctx.translate(24 * YARD_OFFSET, 12 * YARD_OFFSET);
  pads.forEach(([x, y], index) => {
    ctx.clearRect(x-139,y-145,278,210);
    const flying = pilots > index;
    const angle = tick * .085 + index * 3;
    const dx = flying ? Math.sin(angle) * 44 : 0;
    const dy = flying ? Math.sin(angle * 2) * 13 : 0;
    const altitude = flying ? 72 + Math.cos(angle * 1.7) * 11 : 8;
    ctx.save();
    ctx.translate(x + dx,y + dy);
    ctx.scale(.84,.84);
    oval(ctx,0,0,flying ? 56 : 68,16,'#112b3c42');
    drone(ctx,0,-altitude / .84,flying ? tick*1.22 : .4,flying);
    ctx.restore();
  });
  ctx.restore();
}
