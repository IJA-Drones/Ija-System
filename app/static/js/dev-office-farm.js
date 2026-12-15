import { project } from './dev-office-layout.js';

const ink = '#344942';
const timber = ['#e4b579', '#be8052', '#8e583d'];
const cream = ['#fff4d4', '#f4deac', '#c1aa84'];
const steel = ['#b5d4d7', '#7296a1', '#4c697c'];
const green = ['#a8ce69', '#579558', '#36745a'];
const slate = ['#536574', '#354455', '#223449'];

export function drawFarm(ctx) {
  ctx.save();
  ctx.lineWidth = 1.55;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  function polygon(points, fill, edge = ink) {
    ctx.beginPath();
    for (const p of points) ctx.lineTo(...project(...p));
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    if (edge) {
      ctx.strokeStyle = edge;
      ctx.stroke();
    }
  }

  function line(a, b, color, width = 1.5) {
    ctx.beginPath();
    ctx.moveTo(...project(...a));
    ctx.lineTo(...project(...b));
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
    ctx.lineWidth = 1.55;
  }

  function top(x, y, w, d, fill, z = 0, edge = null) {
    polygon([[x,y,z], [x+w,y,z], [x+w,y+d,z], [x,y+d,z]], fill, edge);
  }

  function front(x, y, z, w, h, fill, edge) {
    polygon([[x,y,z], [x+w,y,z], [x+w,y,z+h], [x,y,z+h]], fill, edge);
  }

  function side(x, y, z, d, h, fill, edge) {
    polygon([[x,y,z], [x,y+d,z], [x,y+d,z+h], [x,y,z+h]], fill, edge);
  }

  function box(x, y, z, w, d, h, [lid, face, end]) {
    side(x, y, z, d, h, end);
    front(x, y+d, z, w, h, face);
    top(x, y, w, d, lid, z+h, ink);
  }

  function circle(x, y, z, r, color, edge, horizontal = false) {
    polygon(Array.from({length: 20}, (_, i) => {
      const a = i * Math.PI / 10;
      const s = r * Math.sin(a);
      return [x+r*Math.cos(a), horizontal ? y+s : y, horizontal ? z : z+s];
    }), color, edge);
  }

  // Earth strata, grass cap and the short causeway to the office entrance.
  side(19, -21, -1.05, 18, 1.05, '#805c48');
  front(19, -3, -1.05, 21, 1.05, '#ae7850');
  for (let i = 0; i < 21; i++) {
    const h = .2 + (i*11 % 5) * .05;
    front(19+i, -3, -.85 + h, .54, .09, '#ca9661', null);
    if (i < 18) side(19, i-21, -.64-h/2, .6, .11, '#99694b', null);
  }
  side(19, -21, -.22, 18, .22, '#497c50', null);
  front(19, -3, -.22, 21, .22, '#65934e', null);
  top(19, -21, 21, 18, '#91bd72', 0, ink);
  for (let i = 0; i < 7; i++) top(19 + i*3, -21, 1.5, 18, '#87b56d');
  for (let i = 0; i < 188; i++) {
    const x = 19.24 + (i*317 % 2040)/100;
    const y = -20.7 + (i*179 % 1720)/100;
    const tint = i%2 ? '#658e55' : '#bbd883';
    line([x-.12,y,0], [x,y,.11], tint, 2);
    line([x,y,.11], [x+.12,y+.05,.05], tint, 2);
  }
  side(27.55, -3, -1.05, 3, 1.05, '#8f6446');
  top(27.55, -3, 2.9, 3, '#c39865');
  for (const [x,y,w,d] of [[27.74,-19.8,2.52,19.8], [20,-13.9,19,1.8], [20,-5.5,19,1.8],
    [21.4,-16,2.05,3], [33.93,-15.21,2.17,2.21], [21.78,-8.12,2.52,3.6], [31.12,-8.74,7.65,4.17]]) {
    top(x-.1, y-.09, w+.2, d+.09, '#b3905a');
    top(x, y, w, d, '#deb579');
    top(x+.16, y+.17, w-.32, d-.34, '#eac78a');
  }
  // Shallow wheel grooves break at each junction.
  for (const x of [28.35,29.55]) {
    for (const [y,d] of [[-19,5],[-12,6.4],[-3.63,3.63]]) top(x,y,.105,d,'#d7ae73');
  }
  for (let i = 0; i < 108; i++) {
    const road = [-13,-4.6][i%2];
    const x = 20.2 + (i*79 % 182)/10;
    const y = road + (i*13 % 14)/10 - .7;
    top(x, y, .08 + (i % 4)*.04, .07, i%3 ? '#c5a36b' : '#fff0b9');
  }

  function fence(x, y, dx, dy, count) {
    for (const h of [.31, .7]) {
      line([x,y,h], [x+dx,y+dy,h], '#715340', 5);
      line([x,y,h+.045], [x+dx,y+dy,h+.045], '#efd09a', 2.4);
    }
    for (let i = 0; i <= count; i++) {
      const px = x + dx*i/count, py = y + dy*i/count;
      box(px-.08, py-.08, 0, .16, .16, .95, timber);
      top(px-.1,py-.1,.2,.2,'#ffebbc',.96,ink);
    }
  }
  fence(19.2,-20.8,20.6,0,11);
  fence(39.8,-20.8,0,17.6,9);

  // The apron and the planting beds stay below every upright object.
  top(20,-11.82,7.5,4.33,'#bd9d63');
  top(20.18,-11.68,7.12,4.07,'#d1b478');
  top(30.82,-11.85,8.31,4.92,'#a8a889');
  top(31,-11.71,8,4.7,'#c5bd9c');
  for (let i = 1; i < 4; i++) top(31+i*2,-11.7,.04,4.65,'#a6a18c');
  top(31,-9.3,8,.04,'#a6a18c');

  function field(x, y, rows, length, grain) {
    top(x-.1, y-.12, rows*.92+.2, length+.24, '#815435', .01, '#5c653c');
    for (let row = rows-1; row >= 0; row--) {
      const u = x + row*.92;
      top(u, y, .78, length, row%2 ? '#a87446' : '#b27e4d');
      top(u+.08, y, .12, length, '#d29c5a');
      for (let j = 0; j < 8; j++) {
        const a = u + .41, b = y + .31 + j*(length-.58)/7;
        const h = .43 + ((row*7+j*3)%4)*.045;
        if (grain) {
          for (const k of [-.17, 0, .17]) {
            const tip = [a+k,b,h+k*.7];
            line([a,b,.04], tip, '#547043', 3.6);
            line(tip, [a+k*1.4,b,h+.19+k*.7], j%2 ? '#ffda63' : '#f6b641', 4.1);
          }
        } else {
          for (const k of [-1,1]) {
            polygon([[a,b,.03],[a+k*.35,b-.08,h*.52],[a+k*.35,b-.05,h],
              [a+k*.08,b,h*.63]], k === 1 ? '#c0d860' : '#75a949', '#4e713d');
          }
          line([a,b,.12],[a,b,h+.1],'#d9e575',2.4);
        }
      }
    }
  }
  field(35.45,-20.19,4,5.19,true);
  field(30.92,-20.19,4,5.19,false);

  // Queue by camera depth so the near edge of a plot can hide the one behind it.
  const scenery = [];
  const place = (x,y,paint) => scenery.push({depth:y-x, paint});
  function tree(x, y, scale) {
    circle(x+.12, y+.12, .02, scale*1.13, '#315c473b', null, true);
    place(x, y, () => {
      const s = scale;
      box(x-.15*s,y-.15*s,0,.3*s,.3*s,1.9*s,timber);
      for (const dir of [-1,1]) line([x,y,s],[x+dir*s*.58,y,s*1.74],'#78523b',5*s);
      for (const [dx,dy,z,r] of [[.48,-.22,1.98,.81],[-.51,-.18,1.83,.72],[0,.3,1.87,.84],[0,0,2.61,.88]]) {
        const a = x+dx*s, b = y+dy*s, h = z*s;
        const ring = (radius, high) => Array.from({length:8}, (_, i) => {
          const angle = Math.PI*(i+.5)/4;
          return [a+Math.cos(angle)*radius*r*s, b+Math.sin(angle)*radius*r*s, h+high*r*s];
        });
        const base = ring(.71,-.64), mid = ring(1,0), cap = ring(.63,.72);
        for (let i=1; i<5; i++) {
          polygon([base[i],base[i+1],mid[i+1],mid[i]],'#366d48','#366d48');
          polygon([mid[i],mid[i+1],cap[i+1],cap[i]],['#55944e','#68a451','#579851','#407e4b'][i-1],null);
        }
        polygon(cap,'#8ec45a','#56854a');
      }
    });
  }
  for (const p of [[20,-14.8,.84],[25.8,-19.93,.81],[38.72,-14.06,.83],[20.05,-6.82,.75],
    [26.6,-5.99,.72],[31.35,-10.91,.89],[38.72,-6.16,.67]]) tree(...p);

  function roof(x,y,w,d,eaves,rise,colors) {
    const [lit, shade, edge, tile] = colors;
    const ridge = x+w/2, peak = eaves+rise;
    const back = y-.25, near = y+d+.28;
    const left = x-.26, right = x+w+.26;
    polygon([[left,back,eaves],[ridge,back,peak],[ridge,near,peak],[left,near,eaves]],shade);
    polygon([[right,back,eaves],[ridge,back,peak],[ridge,near,peak],[right,near,eaves]],lit);
    for (let i = 1; i < 6; i++) {
      const f = i/6;
      line([left+(ridge-left)*f,back,eaves+rise*f], [left+(ridge-left)*f,near,eaves+rise*f], tile,1.5);
    }
    for (let i=1; i<10; i++) {
      const v = back+(near-back)*i/10;
      line([left,v,eaves],[ridge,v,peak],tile,1.45);
    }
    for (const u of [left,right]) {
      line([ridge,near,peak],[u,near,eaves],ink,6);
      line([ridge,near,peak],[u,near,eaves],edge,3.4);
    }
    line([left,back,eaves],[left,near,eaves],ink,4);
    line([ridge,back,peak],[ridge,near,peak],ink,5);
    line([ridge,back,peak+.035],[ridge,near,peak+.035],edge,3.1);
  }

  function building(x,y,w,d,style) {
    const home = style === 'home', barn = style === 'barn';
    const eaves = home ? 2.55 : 2.25, rise = home ? 1.13 : 1.27;
    const center = x+w/2, near = y+d;
    const colors = home ? cream : barn ? ['#f1b67b','#c5593d','#993d32'] : steel;
    top(x-.39, y+.05, w+.43, d+.55, '#32493540');
    place(center,y+d/2,() => {
      box(x,y,0,w,d,eaves,colors);
      polygon([[x,near,eaves],[center,near,eaves+rise],[x+w,near,eaves]],colors[1]);
      side(x, y, 0, d, .27, '#716c5d');
      front(x,near,0,w,.27,'#9f8d72');
      if (!home) {
        for (let i=1; i<12; i++) {
          const u = x+w*i/12;
          line([u,near,.28],[u,near,eaves],barn ? '#a3402d' : '#5d8090',1.2);
        }
        for (let i=1; i<10; i++) side(x,y+d*i/10,.28,.036,eaves-.31,barn ? '#82372f' : '#445f76',null);
      }
      for (const u of [x,x+w-.14]) front(u,near,.1,.14,eaves-.1,'#fff2cd');
      side(x,y,.08,.14,eaves-.08,'#d5c099');
      for (let i=0; i<2; i++) {
        const v = y+.39+i*d/2;
        side(x,v,1.03,d*.28,.85,'#f4d699');
        side(x,v+.08,1.11,d*.28-.16,.69,'#416377');
        side(x,v+.1,1.4,d*.28-.2,.33,'#87bfbf',null);
        side(x,v+d*.14-.035,1.09,.07,.72,'#f5e6c1',null);
      }
      if (home) {
        front(center-.59,near,.12,1.18,1.92,'#704930');
        front(center-.48,near,.19,.96,1.75,'#326956');
        front(center-.37,near,1.15,.74,.62,'#98c8bf');
        circle(center-.31,near,.89,.06,'#ffdb7b',null);
        for (const u of [x+.46,x+w-1.48]) {
          front(u-.17,near,.86,1.37,1.07,'#37705c');
          front(u,near,.81,1.03,1.18,'#ffedc5');
          front(u+.09,near,.92,.86,.97,'#497988');
          front(u+.09,near,1.43,.86,.4,'#8cc7cc',null);
          front(u+.49,near,.94,.06,.93,'#ffedc5',null);
        }
        box(x-.14,near,.02,w+.28,.89,.19,cream);
        for (const u of [x+.08,x+w-.24]) box(u,near+.6,.19,.15,.15,1.84,cream);
        polygon([[x-.18,near,2.38],[x+w+.18,near,2.38],[x+w+.18,near+.99,2.03],[x-.18,near+.99,2.03]],'#689c87');
        front(x-.18,near+.99,1.91,w+.36,.12,'#eee1b6');
      } else {
        const dw = w*.68, door = center-dw/2;
        front(door-.12,near,0,dw+.24,2.07,'#fff1d4');
        front(door,near,0,dw,1.9,barn ? '#913e2f' : '#334956');
        if (barn) {
          for (const u of [door,center]) {
            front(u+.04,near,.06,dw/2-.08,1.77,'#bb5039');
            line([u+.1,near,.13],[u+dw/2-.1,near,1.75],'#fde3ad',3.5);
            line([u+.1,near,1.75],[u+dw/2-.1,near,.13],'#fde3ad',3.5);
          }
          front(center-.05,near,0,.1,1.9,'#ffe9cc');
        } else {
          for (let i=0; i<3; i++) front(door,near,1.44+i*.16,dw,.14,'#a8bcc2');
          box(door+.15,near,.01,.82,.45,.81,timber);
          box(door+1.12,near,.01,.71,.48,.52,steel);
        }
      }
      circle(center,near,eaves+.29,.33,'#ffe4b1');
      circle(center,near,eaves+.29,.22,home ? '#518a85' : '#384b4b');
      roof(x,y,w,d,eaves,rise,home
        ? ['#f39356','#cc5b3e','#ffc385','#ad4634']
        : barn ? ['#df8151','#ab4434','#fba96e','#893a32']
          : ['#8db6c3','#49778a','#c6d6cd','#396477']);
      if (home) {
        box(x+1.11,y+.66,eaves+.56,.56,.61,.83,['#df9369','#bd6948','#894736']);
        box(x+1.03,y+.58,eaves+1.39,.72,.77,.15,cream);
      }
    });
  }
  building(20.23,-19.85,4.68,3.68,'home');
  building(20.46,-11.33,4.8,3.49,'barn');
  building(35.04,-11.46,3.67,3.16,'shed');

  // Elevated water tank on a cross-braced frame.
  const towerX = 27.56, towerY = -18.52;
  circle(towerX,towerY,.01,1.45,'#304e443e',null,true);
  place(towerX,towerY,() => {
    const x = towerX, y = towerY;
    for (const a of [.73,-.73]) {
      for (const b of [-.73,.73]) {
        box(x+a-.11,y+b-.11,0,.22,.22,2.59,timber);
        box(x+a-.17,y+b-.17,0,.34,.34,.22,steel);
      }
    }
    for (const h of [.31,2.29]) {
      line([x-.72,y-.72,h],[x-.72,y+.72,2.6-h],'#79523c',4.4);
      line([x-.72,y+.72,h],[x+.72,y+.72,2.6-h],'#98603e',4.4);
    }
    box(x-1.02,y-1.02,2.45,2.04,2.04,.18,timber);
    const rim = (r,z,i) => [x+r*Math.cos(i*Math.PI/8),y+r*Math.sin(i*Math.PI/8),z];
    for (let i=2; i<10; i++) {
      polygon([rim(1.07,2.63,i),rim(1.07,2.63,i+1),rim(1.07,4.07,i+1),rim(1.07,4.07,i)],
        ['#70bbc8','#98d4dc','#8acdd7','#71b3c0','#62a6b7','#5397ac','#4a889e','#42728a'][i-2]);
      for (const h of [2.86,3.84]) line(rim(1.07,h,i),rim(1.07,h,i+1),'#e4f0d8',2.6);
    }
    circle(x,y,4.07,1.19,'#924735',ink,true);
    for (let i=1; i<10; i++) {
      polygon([rim(1.22,4.1,i),rim(1.22,4.1,i+1),[x,y,4.92]],i<6 ? '#e87848' : '#bd5038','#934736');
    }
    line([x,y,4.88],[x,y,5.17],ink,3.6);
  });

  // Freshly packed sacks and a stack of tied straw bales at the barn.
  for (const [x,y,z] of [[26.51,-10.97,0],[26.51,-9.89,0],[26.51,-10.45,.69]]) {
    place(x,y+z*2,() => {
      box(x-.63,y,z,1.26,.94,.68,['#ffe395','#e7b154','#be803a']);
      for (const u of [x-.37,x+.29]) {
        top(u,y,.075,.94,'#96623a',z+.69);
        front(u,y+.94,z,.075,.68,'#8b643f',null);
      }
    });
  }
  for (const [x,y] of [[26.65,-8.27],[26.07,-7.92],[26.81,-7.54]]) {
    place(x,y,() => {
      box(x-.27,y-.27,.02,.54,.54,.62,cream);
      front(x-.21,y+.27,.21,.42,.22,'#669060',null);
      polygon([[x-.27,y+.27,.64],[x+.27,y+.27,.64],[x+.15,y,.89],[x-.15,y,.89]],'#ecdaaa');
      line([x-.15,y,.88],[x+.15,y,.88],'#856444',3);
    });
  }

  // A small field survey table, with the two planted strips shown in plan.
  place(31.7,-15.15,() => {
    for (const x of [30.97,32.66]) box(x,-15.12,0,.12,.16,1.75,timber);
    front(30.74,-15,.78,2.3,1.36,'#fdf2ce');
    front(30.89,-15,.93,.89,1.06,'#77a455');
    front(31.92,-15,.93,.96,1.06,'#ebba5c');
    line([30.91,-15,1.31],[32.83,-15,1.71],'#77bac6',3.1);
  });

  // The tractor faces the aisle. Its far wheels sit behind the chassis.
  place(32.88,-7.93,() => {
    function tyre(x,y,r) {
      circle(x,y,r,r,'#263740');
      circle(x,y,r,r*.78,'#46595d');
      circle(x,y,r,r*.56,'#f7bf4c');
      circle(x,y,r,r*.24,'#b87d36');
      for (let i=0; i<8; i++) {
        const a = i*Math.PI/4;
        line([x+.8*r*Math.cos(a),y,r+.8*r*Math.sin(a)],
          [x+r*Math.cos(a+.19),y,r+r*Math.sin(a+.19)],'#101f2c',2.5);
      }
    }
    tyre(31.73,-9.04,.59);
    tyre(34.05,-9.04,.91);
    box(30.97,-9.1,.5,3.85,1.88,.42,slate);
    box(31.16,-9.02,.92,2.33,1.69,.79,green);
    front(31.2,-7.32,1.29,2.15,.17,'#fadd65',null);
    side(31.15,-8.87,1.01,1.33,.48,'#2a3c45');
    for (let i=0; i<5; i++) side(31.14,-8.8+i*.25,1.04,.065,.39,'#90a29a',null);
    for (const v of [-8.92,-7.78]) side(31.14,v,1.46,.29,.16,'#fff3ba');
    box(32.78,-8.67,1.71,.15,.17,.81,slate);
    box(33.23,-9,1.28,1.51,1.57,1.34,['#a9d6e2','#659eab','#87beca']);
    side(33.22,-8.89,1.76,1.34,.76,'#84bdce');
    side(33.21,-8.28,1.76,.07,.76,'#365369',null);
    line([33.2,-8.77,2.04],[33.2,-8.46,2.43],'#ceedef',2.6);
    front(33.33,-7.42,1.68,1.29,.84,'#b4e0e3');
    front(34.08,-7.41,1.65,.075,.9,ink,null);
    front(33.23,-7.32,1.44,.28,.08,ink,null);
    box(33.09,-9.14,2.62,1.83,1.86,.19,green);
    box(34.16,-8.63,2.81,.24,.25,.21,['#ffe988','#f8aa43','#c26b38']);
    for (const h of [.31,.55]) box(32.56,-7.34,h,.61,.31,.09,steel);
    tyre(34.05,-7.13,.91);
    tyre(31.73,-7.13,.59);
  });

  scenery.sort((a,b) => a.depth-b.depth);
  for (const item of scenery) item.paint();
  fence(19.2,-20.8,0,17.6,9);
  fence(19.2,-3.2,8.15,0,4);
  fence(30.65,-3.2,9.15,0,5);
  ctx.restore();
}
