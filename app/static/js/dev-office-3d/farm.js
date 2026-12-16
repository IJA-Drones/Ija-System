import {pickup} from './pickup.js';
// All geometry is local to this miniature. Y is up and the front gate faces east.
export function farm(g) {
  const {box, cyl, cone, ball, beam, tree, shadow} = g;
  const pi = Math.PI;
  const ivory = '#fff0ce', timber = '#995838', oak = '#c5894b';
  const red = '#b64434', terra = '#de4936', garnet = '#892f2c';
  const ink = '#243e47', glass = '#579da9', brass = '#f6ae3c';
  const dirt = '#ddb47b', sand = '#edcc90';

  // The road borders remain level across the two visitors' standing positions.
  function patch(x,z,w,d,color,top = .045) {
    box(x,top/2,z,w,top,d,color);
  }
  patch(-45.8,3,27.6,4.05,'#bd9461');
  patch(-45.8,3,27.6,3.72,dirt,.06);
  patch(-53,-1.22,6.45,6.2,dirt,.055);
  patch(-39.3,-2.5,9.3,8.1,dirt,.05);
  patch(-58.35,-2.26,5.1,8.2,dirt,.05);
  for (const z of [2.16,3.84]) patch(-45.7,z,27.4,.4,sand,.075);
  for (let i=0; i<32; i++) {
    const x = -59.28 + (i*73%265)/10;
    const z = 3 + (i%2 ? 1 : -1)*(1.19 + i%5*.13);
    box(x,.08,z,.16 + (i%3)*.1,.04,.12,i%3 ? '#c69764' : '#fee1ab', i*.4);
  }
  for (const x of [-55.1,-50.9]) patch(x,-1.06,.2,4.7,'#cf9f67',.077);

  function fence(x1,z1,x2,z2,n) {
    for (let i=0; i<=n; i++) {
      const x = x1+(x2-x1)*i/n, z = z1+(z2-z1)*i/n;
      box(x,.59,z,.23,1.18,.23,timber);
      box(x,1.19,z,.27,.11,.27,ivory);
    }
    for (const y of [.35,.85]) beam([x1,y,z1],[x2,y,z2],.13,'#f1ce93');
  }
  fence(-65.52,-17.5,-32.53,-17.5,12);
  fence(-65.52,-17.5,-65.52,16.4,12);
  fence(-32.53,-17.5,-32.53,.6,7);
  fence(-32.53,5.47,-32.53,16.4,4);
  fence(-65.52,16.4,-53.4,16.4,5);
  fence(-50.97,16.4,-32.53,16.4,7);
  for (const z of [.6,5.47]) {
    box(-32.53,.78,z,.42,1.56,.42,timber);
    box(-32.53,1.53,z,.53,.18,.53,ivory);
    ball(-32.53,1.78,z,.16,.21,.16,brass);
  }

  for (const [x,z,s,t] of [
    [-63.6,-15.3,1.12,1],[-61.2,-15.8,.76,0],[-58.5,-14.85,1.04,1],
    [-55.85,-15.6,.83,0],[-51.95,-15.39,1.08,1],[-48.14,-15.33,.88,0],
    [-45.26,-15.46,.84,1],[-37.98,-15.6,1.04,1],[-35,-14.64,1.15,0],
    [-34.17,-11.75,.88,1],[-63.6,-4.97,.89,0],[-63.23,-1.88,1.06,0],
    [-63.89,1.05,.83,1],[-62.06,3.55,.64,0],[-34.14,-1.69,.67,1],
  ]) tree(x,z,s,t);

  // The barn's two slopes per side give it a broad hayloft under the ridge.
  function barn() {
    const x = -53, z = -8.07, face = z+4.3;
    shadow(x,z,7.06,6.08);
    box(x,.23,z,10.75,.46,9.07,'#97857a');
    box(x,2.44,z,10.4,4.14,8.6,red);
    const eaves = 4.5, shoulder = 6.63, peak = 7.88;
    const height = u => u<3.7 ? peak - u*(peak-shoulder)/3.7
      : shoulder - (u-3.7)*(shoulder-eaves)/1.5;
    for (let i=0; i<26; i++) {
      const u = (i-12.5)*.4, h = height(Math.abs(u));
      for (const s of [-1,1]) {
        box(x+u,(h+.41)/2,z+s*4.32,.397,h-.41,.11,
          ['#bb4034','#c74a37','#ce5037','#b83d31'][i%4]);
      }
    }
    for (const s of [-1,1]) {
      for (let j=0; j<14; j++) {
        box(x+s*5.22,2.37,z-3.98+j*.612,.11,4.03,.1,'#da5b42');
      }
      for (const f of [-1,1]) box(x+s*5.18,2.39,z+4.32*f,.26,4.2,.28,ivory);
      box(x+s*5.24,.47,z,.17,.19,8.7,ivory);
      box(x,4.39,z+s*4.41,10.52,.22,.17,ivory);
    }

    function windowPane(u,v,h,side = false,normal = 1) {
      const part = (dx,dy,dz,w,t,d,c) => side
        ? box(u+normal*dz,h+dy,v+dx,d,t,w,c)
        : box(u+dx,h+dy,v+normal*dz,w,t,d,c);
      part(0,0,.05,1.64,1.65,.16,ivory);
      part(0,0,.14,1.37,1.37,.08,ink);
      part(0,.12,.19,1.22,1.02,.05,glass);
      part(0,0,.25,.095,1.39,.08,ivory);
      part(0,.05,.25,1.4,.095,.08,ivory);
      part(0,-.84,.19,1.89,.16,.46,'#f5d3a2');
    }
    for (const s of [-1,1]) {
      windowPane(x+s*3.86,face+.08,2.61);
      windowPane(x+s*3.44,z-4.38,2.61,false,-1);
      for (const dz of [-2.64,0,2.64]) windowPane(x+s*5.27,z+dz,2.58,true,s);
    }
    windowPane(x,face+.08,5.81);
    windowPane(x,z-4.38,5.81,false,-1);
    for (const s of [-1,1]) {
      const u = x+s*1.22;
      box(u,2.05,face+.15,2.38,3.5,.22,garnet);
      for (let j=-2; j<=2; j++) box(u+j*.449,2.05,face+.28,.411,3.34,.08,'#a42f2c');
      for (const f of [-1,1]) {
        beam([u-f*1.07,.43,face+.35],[u+f*1.07,3.68,face+.35],.17,ivory);
        box(u+f*1.14,2.05,face+.37,.14,3.55,.14,ivory);
      }
      for (const y of [.39,3.74]) box(u,y,face+.35,2.39,.18,.14,ivory);
      box(x+s*.25,2,face+.49,.12,.53,.13,ink);
      box(x+s*2.86,3.44,face+.22,.35,.55,.36,ink);
      box(x+s*2.86,3.44,face+.4,.26,.34,.12,'#ffd273');
    }
    box(x,3.99,face+.38,5.55,.16,.23,ink);
    box(x,.14,face+.57,5.32,.28,1.12,'#cfb592');

    for (const s of [-1,1]) {
      for (const [u,h,v,k,color] of [[0,peak,3.7,shoulder,terra],[3.7,shoulder,5.52,eaves-.45,'#c43b30']]) {
        const a = Math.atan2(k-h,v-u)*s, length = Math.hypot(v-u,k-h);
        const mid = x+s*(u+v)/2, y = (h+k)/2;
        box(mid,y,z,length+.13,.23,9.72,color,0,0,a);
        for (let j=-5; j<=5; j++) {
          box(mid-Math.sin(a)*.125,y+Math.cos(a)*.125,z+j*.89,length+.11,.075,.08,'#f76749',0,0,a);
        }
        for (const f of [-1,1]) box(mid,y,z+f*4.88,length+.15,.24,.19,ivory,0,0,a);
      }
      box(x+s*5.5,4.03,z,.2,.18,9.88,garnet);
    }
    box(x,peak+.07,z,.32,.26,9.88,garnet);
    // Ventilated cupola with a brass finial and a tiny wind vane.
    box(x,8.29,z-.43,1.56,1.45,1.65,ivory);
    for (let i=0; i<3; i++) {
      box(x,8.2+i*.235,z+.42,1.14,.13,.07,ink);
      box(x+.795,8.2+i*.235,z-.43,.07,.13,1.15,ink);
    }
    cyl(x,9.39,z-.43,.09,1.51,.82,garnet,4,pi/4);
    cyl(x,10.18,z-.43,.048,.048,.84,ink,6);
    ball(x,10.62,z-.43,.135,.135,.135,brass);
    box(x,10.31,z-.43,1.47,.065,.072,ink);
    box(x-.61,10.31,z-.43,.4,.35,.075,brass);
    for (const s of [-1,1]) beam([x+.74,10.31,z-.43],[x+.41,10.31+s*.17,z-.43],.07,brass);
  }
  barn();

  function silo(x,z) {
    shadow(x,z,2.98,2.88);
    cyl(x,.24,z,2.56,2.66,.48,'#8d897b',16);
    cyl(x,3.61,z,2.26,2.26,6.54,'#c3d8d6',20);
    for (let i=0; i<20; i++) {
      const a = pi*i/10;
      cyl(x+Math.cos(a)*2.25,3.5,z+Math.sin(a)*2.25,.039,.039,6.19,'#95afaf',5);
    }
    for (const h of [.65,1.93,3.24,4.55,5.86,6.84]) {
      cyl(x,h,z,2.32,2.32,.135,'#728e9a',20);
    }
    cyl(x,6.27,z,2.29,2.29,.52,'#d4593f',20);
    cyl(x,7.53,z,.67,2.48,1.34,'#92afbb',20);
    cyl(x,8.34,z,.46,.52,.4,'#587d8a',12);
    cone(x,8.72,z,.74,.48,'#de5239',12);
    for (const dx of [-.4,.4]) cyl(x+dx,3.73,z+2.38,.055,.055,7.06,ink,8);
    for (let i=0; i<13; i++) box(x,.54+i*.54,z+2.39,.87,.065,.08,'#576771');
    cyl(x+1.9,1.36,z+1.45,.17,.17,2.23,'#78909b',8);
    beam([x+1.92,2.45,z+1.45],[x+2.73,1.81,z+1.89],.35,'#6b8691');
  }
  silo(-61.53,-9.42);

  pickup(g);

  function tractor(x,z) {
    const green = '#62a541', light = '#96ca45', dark = '#2a7042';
    shadow(x,z,4.69,2.32);
    const part = (dx,y,dz,w,h,d,color) => box(x+dx,y,z+dz,w,h,d,color);
    function wheel(dx,dz,r,s) {
      const u = x+dx, v = z+dz, h = r+.11, thickness = r*.64;
      const disc = (radius,length,offset,color) =>
        cyl(u,h,v+s*offset,radius,radius,length,color,16,0,pi/2);
      disc(r,thickness,0,'#22323a');
      disc(r*.78,.11,thickness/2,'#36444b');
      disc(r*.57,.16,thickness/2+.07,'#f4b536');
      disc(r*.31,.19,thickness/2+.14,'#db832d');
      disc(r*.16,.19,thickness/2+.2,ink);
      for (let i=0; i<14; i++) {
        const a = i*pi/7;
        box(u+Math.cos(a)*r,h+Math.sin(a)*r,v,.135,.17*r,thickness*1.06,'#172830',0,0,a);
      }
    }
    part(0,1.08,0,6.36,.68,2.04,ink);
    part(1.25,1.96,0,3.58,1.32,2.17,green);
    part(1.35,2.68,0,3.5,.22,2.3,light);
    part(3.11,1.95,0,.15,.95,1.79,ink);
    for (let j=-3; j<=3; j++) part(3.22,1.95,j*.21,.07,.76,.064,'#87a8a5');
    part(3.38,.93,0,.73,.56,2.61,'#3b5057');
    part(-1.52,1.98,0,2.56,.84,2.48,dark);
    part(-1.41,3.43,0,2.47,2.12,2.26,'#6aabb8');
    for (const s of [-1,1]) {
      part(1.56,2.28,s*1.1,2.75,.22,.09,'#ffe16c');
      part(-1.5,3.57,s*1.14,2.27,1.65,.12,'#9bdce0');
      part(-1.67,2.89,s*1.72,3.05,.21,1.3,light);
      for (const u of [-2.61,-1.13,-.21]) part(u,3.47,s*1.19,.13,2.01,.13,dark);
      part(3.23,2.41,s*.8,.19,.31,.4,'#ffe5a2');
      part(-3.19,2.9,s*1.71,.18,.2,.33,'#db512b');
      for (const h of [.68,1.01]) part(-.04,h,s*1.41,.8,.12,.61,'#586a64');
      wheel(-1.94,s*1.73,1.29,s);
      wheel(2.11,s*1.45,.88,s);
    }
    part(-1.42,4.58,0,3.04,.28,2.93,green);
    part(-1.42,4.76,0,2.82,.13,2.74,light);
    cyl(x-2.42,5.01,z+.88,.17,.19,.41,'#ff9c24',8);
    cyl(x+.32,3.57,z-.67,.12,.14,1.8,ink,8);
    cyl(x+.32,4.46,z-.67,.2,.17,.14,'#566267',8);
  }
  tractor(-39.97,-3.33);

  function hay(x,y,z) {
    box(x,y+.6,z,2.15,1.2,1.44,'#ecac43');
    box(x,y+1.22,z,2.07,.12,1.39,'#fbd16a');
    for (const dx of [-.63,.63]) box(x+dx,y+.665,z,.11,1.31,1.49,'#ac703a');
  }
  shadow(-59.97,-1.24,2.8,1.45);
  hay(-61.02,0,-1.35);
  hay(-58.76,0,-1.35);
  hay(-59.94,1.28,-1.35);
  hay(-46.27,0,-4.77);
  for (const [x,z] of [[-46.85,-3.01],[-45.68,-3.05],[-46.36,-2.07]]) {
    cyl(x,.58,z,.45,.56,1.16,'#efe0ba',8);
    cyl(x,.56,z,.53,.54,.32,'#629a67',8);
    cyl(x,1.26,z,.16,.48,.26,'#e4c892',8);
    cyl(x,1.43,z,.27,.16,.16,'#9a7544',8);
  }

  // Furrows, raised beds and rows of wheat, squash and leaf crops.
  function plot(x,z,rows,spacing,depth,plant) {
    patch(x,z,rows*spacing+.2,depth+.2,'#875436',.12);
    for (let i=0; i<rows; i++) {
      const u = x + (i-(rows-1)/2)*spacing;
      box(u,.17,z,spacing*.79,.16,depth,'#ab7144');
      for (let j=0; j<8; j++) {
        const v = z+(j-3.5)*(depth-.72)/7;
        plant(u,v,i,j);
      }
    }
  }
  plot(-58.85,10.77,9,1.29,9.1,(x,z,i,j) => {
    const h = .73 + ((i*9+j*7)%5)*.072;
    box(x,.23+h/2,z,.61,h,.69,(i+j)%3 ? '#d9a438' : '#edb83b');
    for (const s of [-1,1]) {
      box(x+s*.17,.27+h,z+s*.13,.26,.46,.36,
        (i+2*j)%3 ? '#ffda57' : '#ffe695',0,0,-s*.26);
    }
  });
  plot(-48.34,10.8,4,1.49,9.08,(x,z,i,j) => {
    const h = .37 + ((i*3+j*5)%3)*.055;
    for (const s of [-1,1]) ball(x+s*.28,.38,z-s*.12,.39,.21,.39,'#4c884e');
    if ((j+i)%2) {
      ball(x,.55,z,h+.14,h,h+.09,'#ed8025');
      cyl(x,.54+h,z,.075,.11,.23,'#734828',6);
    } else ball(x,.57,z,.43,.39,.42,'#a3be4a');
  });
  plot(-39.11,10.81,8,1.31,9.07,(x,z,i,j) => {
    const h = .58 + ((i*7+j*2)%4)*.086;
    for (const s of [-1,1]) {
      box(x+s*.18,.27+h*.45,z,.34,h,.71,s===1 ? '#5ca548' : '#398552',0,0,-s*.46);
    }
    box(x,.35+h*.71,z,.32,.57,.5,(i+j)%3 ? '#bdd956' : '#8ec84d');
  });

  // Smaller kitchen garden and an orchard behind the equipment shed.
  for (let i=0; i<5; i++) {
    const x = -38.28+i*.82;
    patch(x,-9.68,.71,4.11,'#96603a',.09);
    for (let j=0; j<5; j++) {
      ball(x,.3,-11.17+j*.77,.37,.29,.38, i%2 ? '#91c556' : '#5c9b57');
    }
  }
  for (const [x,z,count] of [[-62.16,5.29,5],[-51.74,5.49,4],[-44.64,5.44,4],[-36.5,5.47,6],
      [-57.92,-14.06,4],[-48.1,-14.46,4],[-39.88,-7.39,6],[-47.41,-8.66,4]]) {
    for (let i=0; i<count; i++) {
      const u = x+i*.44, v = z+Math.sin(i*1.5)*.2;
      ball(u,.33,v,.43,.37,.44,i%3 ? '#4f944f' : '#6eac4c');
      if (i%2) ball(u,.66,v,.15,.15,.15,i%3 ? '#ffe098' : '#f4785c');
    }
  }
}
