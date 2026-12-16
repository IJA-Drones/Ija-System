// World coordinates are shared with the office, the walking pilot and the flight paths.
export function airfield(g) {
  const {box, cyl, cone, ball, beam, tree, shadow} = g;
  const white = '#fffdf1', pearl = '#e1edf0', steel = '#8098a9', dark = '#183954';
  const sea = '#096594', blue = '#138ac0', sky = '#73d7e4', glass = '#215777';
  const gold = '#ffcf43', coral = '#fc6743', mint = '#a5fff0', rubber = '#283e50';
  const apron = '#8297a2', tar = '#44596a', verge = '#6eaa7e';
  const pi = Math.PI;
  const slab = (x1, z1, x2, z2, color, height = .12) =>
    box((x1+x2)/2, height/2, (z1+z2)/2, x2-x1, height, z2-z1, color);
  const paint = (x,z,w,d,color=white) => box(x,.128,z,w,.014,d,color);
  const disk = (x,z,r,top,color) => cyl(x,top-.005,z,r,r,.01,color,48);

  // Mown grass, a pedestrian link to the tower, and an unobstructed west entrance.
  slab(28,-17.9,65.9,16.9,verge,.006);
  for (let i=0;i<7;i++) slab(28.2+5.4*i,-17.8,30.9+5.4*i,16.8,'#7ab685',.012);
  slab(28,1.5,35.6,4.5,tar);
  slab(31.95,-7.8,34.05,1.5,'#bacac9');
  slab(30.5,-16.8,63.8,-7.8,'#9bafb7');
  slab(35.6,-7.8,56.8,8.4,apron);
  slab(56.8,-7.8,63.8,8.4,'#8ba0aa');
  slab(53.9,8.4,63.8,12.9,apron);
  for (const z of [1.68,4.32]) paint(31.8,z,7.45,.09);
  for (let i=0;i<6;i++) paint(33,-7.1+i*1.4,2.1,.045,steel);
  for (const z of [1.1,4.9]) {
    for (const x of [28.6,35.1]) {
      cyl(x,.44,z,.11,.15,.8,dark,8);
      cyl(x,.71,z,.122,.122,.14,gold,8);
    }
  }
  // Taxiway centerlines end under the touchdown markings.
  paint(38.2,3,5.2,.16,gold);
  paint(46.5,3,11,.16,gold);
  paint(52,.5,.16,5,gold);
  paint(55.5,3,7,.16,gold);
  paint(59,5.5,.16,5,gold);
  paint(46.5,5.7,.16,5.4,gold);
  paint(46.5,-2.25,.16,10.5,gold);
  paint(36,-2.95,.1,9.05);
  paint(36,6.3,.1,3.55);
  paint(41,8,10.1,.1);
  paint(50.8,8,7.7,.1);
  paint(63.4,2.55,.1,19.8);
  paint(58.9,12.5,9.1,.1);

  function light(x,z,color) {
    cyl(x,.17,z,.18,.23,.16,rubber,8);
    cyl(x,.29,z,.115,.16,.12,color,8);
  }
  function helipad(x,z) {
    // Small, independent height steps keep the painted rings crisp at a distance.
    cyl(x,.126,z,4.24,4.3,.038,tar,48);
    disk(x,z,4.06,.148,white);
    disk(x,z,3.96,.151,'#354f65');
    disk(x,z,3.6,.154,gold);
    disk(x,z,3.31,.157,'#455f74');
    disk(x,z,2.77,.16,white);
    disk(x,z,2.66,.163,'#3c556b');
    for (const dx of [-1.05,1.05]) box(x+dx,.173,z,.65,.014,3.55,white);
    box(x,.173,z,1.46,.014,.64,white);
    for (let i=0;i<4;i++) {
      const a = i*pi/2;
      box(x+3.82*Math.cos(a),.174,z+3.82*Math.sin(a),.81,.012,.24,gold,-a);
      light(x+3.13*Math.cos(a)-3.13*Math.sin(a),z+3.13*Math.sin(a)+3.13*Math.cos(a),mint);
    }
  }
  helipad(41,3);
  helipad(52,-2);
  helipad(59,8);

  // Short marked strip on the south side, with alternating threshold lights.
  slab(29.2,9.6,52.4,15.1,tar);
  slab(45.2,8.4,47.8,9.6,apron);
  paint(46.5,9.25,.16,1.7,gold);
  for (const z of [9.87,14.83]) {
    paint(40.8,z,22.9,.12);
    for (let i=0;i<10;i++) light(29.65+i*2.48,z===9.87?9.42:15.28,i===0||i===9?coral:sky);
  }
  for (const x of [30.45,51.15]) {
    for (let i=0;i<8;i++) paint(x,10.55+i*.515,1.65,.27);
  }
  for (let i=0;i<6;i++) paint(34.8+i*2.4,12.35,1.36,.18);
  // Reciprocal runway designators 09 and 27, readable from opposing approaches.
  function numeral(x,z,sign,segments) {
    for (const i of segments) {
      if (i<3) paint(x+sign*(1-i)*.71,z,.16,.82);
      else paint(x+sign*(i<5?.36:-.36),z+sign*(i%2?.34:-.34),.62,.15);
    }
  }
  numeral(32.55,11.77,1,[0,2,3,4,5,6]);
  numeral(32.55,12.93,1,[0,1,2,3,4,5]);
  numeral(49.05,12.93,-1,[0,1,2,3,6]);
  numeral(49.05,11.77,-1,[0,3,5]);

  // A deep, open maintenance bay with sliding doors and a ribbed gabled roof.
  function hangar() {
    const x=46.5, z=-12.4, front=-8.23;
    shadow(x+.35,z+.7,8.5,5.2);
    box(x,.22,z,14.7,.2,8.4,'#c7d5dc');
    box(x,.329,z-.16,13.8,.018,7.69,'#839bab');
    for (const side of [-1,1]) box(x+side*1.74,.342,z, .09,.012,7.51,gold);
    box(x,2.48,z-3.95,14.6,4.55,.32,glass);
    for (const side of [-1,1]) {
      const wall=x+side*7.12;
      box(wall,2.42,z,.33,4.38,8.14,pearl);
      box(wall,1.03,z,.4,1.45,8.2,sea);
      for (let i=0;i<5;i++) {
        box(wall,3.14,z-3.16+i*1.57,.42,1.06,1.28,glass);
        box(wall,3.46,z-3.16+i*1.57,.44,.22,1.29,sky);
      }
      const door=x+side*5.39;
      box(door,2.34,front,3.57,4.13,.24,white);
      box(door,1.02,front+.05,3.56,1.42,.29,sea);
      for (let i=-2;i<=2;i++) box(door+i*.62,2.32,front+.145,.065,3.95,.065,'#b2c9d4');
      box(door,3.01,front+.195,3.28,.85,.1,dark);
      for (let i=-1;i<=1;i++) box(door+i*1.04,3.03,front+.26,.95,.64,.04,sky);
      box(x+side*3.57,2.27,front+.22,.16,4.1,.22,blue);
      box(x+side*3.57,1.02,front+.24,.22,1.45,.25,gold);
      for (let i=0;i<3;i++) box(x+side*3.57,.55+i*.45,front+.25,.23,.17,.27,dark);
      // Interior support posts and overhead fluorescent strips.
      for (let i=0;i<3;i++) box(x+side*6.77,2.44,z-3+i*3,.38,4.5,.31,steel);
      box(x+side*2.5,4.4,z,.32,.1,5.62,white);
      const pitch = -side*Math.atan(1.4/7.6);
      box(x+side*3.8,5.35,z,7.78,.24,8.96,sea,0,0,pitch);
      for (let i=0;i<10;i++) {
        box(x+side*3.8,5.5,z-4.28+i*.95,7.76,.085,.087,blue,0,0,pitch);
      }
      for (let i=0;i<3;i++) {
        const skylightZ=z-2.85+i*2.85;
        box(x+side*3.28,5.685,skylightZ,3.7,.14,1.55,dark,0,0,pitch);
        box(x+side*3.28,5.77,skylightZ,3.53,.07,1.35,sky,0,0,pitch);
        box(x+side*3.28,5.82,skylightZ,.12,.08,1.37,white,0,0,pitch);
      }
      for (const end of [-1,1]) {
        beam([x,6.08,z+end*4.48],[x+side*7.7,4.65,z+end*4.48],.29,white);
      }
    }
    box(x,6.12,z,.44,.25,9,blue);
    box(x,4.52,front,14.7,.52,.48,blue);
    for (let i=0;i<6;i++) {
      for (const end of [-1,1]) box(x,4.78+i*.21,z+end*4.09,13.4-2.15*i,.22,.16,pearl);
    }
    // Wing badge on the front fascia.
    box(x,4.93,front+.12,3.65,.93,.28,sea);
    cyl(x,4.96,front+.3,.31,.31,.14,gold,12,0,pi/2);
    for (const side of [-1,1]) {
      for (let i=0;i<3;i++) box(x+side*(1.08-i*.1),5.17-i*.2,front+.28,1.17-i*.21,.12,.1,white);
    }
    // Yellow workbench, battery cabinets and equipment cases inside the open bay.
    box(x,.77,-15.14,5.6,.97,1.18,sea);
    box(x,1.32,-15.14,5.8,.18,1.32,gold);
    for (let i=-2;i<=2;i++) {
      box(x+i,.82,-14.52,.86,.68,.09,blue);
      box(x+i,.97,-14.45,.46,.07,.08,pearl);
      box(x+i,1.72,-15.2,.64,.59,.59,rubber);
      box(x+i,1.81,-14.89,.28,.11,.05,mint);
    }
    for (const side of [-1,1]) {
      box(x+side*2.64,.65,-10.36,1.15,.72,1.62,dark);
      box(x+side*2.64,1.04,-10.36,1.22,.16,1.68,blue);
      box(x+side*2.64,.82,-9.51,.49,.15,.09,gold);
    }
  }
  hangar();

  function tower() {
    const x=33, z=-11.3;
    shadow(x+.4,z+.7,3.54,3.45);
    box(x,1.39,z,4.8,2.56,5.19,pearl);
    box(x,2.71,z,5.16,.32,5.5,sea);
    box(x,1.3,z+2.62,1.52,2.39,.19,glass);
    box(x,1.78,z+2.73,1.16,.95,.07,sky);
    box(x,2.31,z+2.97,2.1,.14,.92,blue);
    for (const side of [-1,1]) {
      box(x+side*1.53,1.63,z+2.61,.83,.99,.16,glass);
      box(x+side*1.53,1.93,z+2.71,.84,.15,.09,sky);
    }
    cyl(x,4.67,z,1.23,1.66,3.73,white,8,pi/8);
    cyl(x,5.35,z,1.41,1.48,.77,blue,8,pi/8);
    cyl(x,6.33,z,2.95,1.36,1.15,sea,8,pi/8);
    cyl(x,6.95,z,3.13,3.13,.24,white,8,pi/8);
    cyl(x,7.98,z,2.86,2.29,1.91,glass,8,pi/8);
    cyl(x,8.37,z,2.78,2.64,.42,'#4299b5',8,pi/8);
    for (let i=0;i<8;i++) {
      const angle=(i+.5)*pi/4, dx=Math.sin(angle), dz=Math.cos(angle);
      beam([x+2.29*dx,7.04,z+2.29*dz],[x+2.9*dx,8.98,z+2.9*dz],.14,pearl);
    }
    cyl(x,9.03,z,3.18,3.18,.24,white,8,pi/8);
    cyl(x,9.37,z,2.18,3.12,.48,blue,8,pi/8);
    cyl(x,9.67,z,1.29,1.29,.25,dark,12);
    ball(x,10.05,z,1.13,.92,1.13,white);
    cyl(x+1.73,10.68,z,.075,.115,2.2,pearl,8);
    for (const y of [10.18,10.99,11.69]) cyl(x+1.73,y,z,.118,.118,.27,coral,8);
    ball(x+1.73,11.93,z,.17,.21,.17,gold);
  }
  tower();

  // Solar charging shelter and ground support equipment, east of the main bay.
  shadow(59.2,-12.39,4.27,3.09);
  for (const x of [56.22,62.18]) {
    for (const z of [-14.7,-10.1]) box(x,1.64,z,.23,3.02,.23,white);
  }
  box(59.2,3.23,-12.4,7.8,.3,5.75,pearl);
  for (let i=0;i<5;i++) {
    for (let j=0;j<3;j++) {
      const x=56.22+i*1.49, z=-14.17+j*1.77;
      box(x,3.45,z,1.39,.14,1.65,glass);
      box(x,3.53,z,1.39,.03,.07,'#65b5cd');
    }
  }
  for (const x of [57.25,59.2,61.15]) {
    box(x,1.12,-13.65,1.54,2.05,1.07,sea);
    box(x,1.2,-13.06,1.29,1.63,.15,white);
    box(x,1.59,-12.96,.87,.38,.09,dark);
    box(x,1.62,-12.89,.58,.11,.06,mint);
    for (let i=0;i<3;i++) box(x,.62+i*.17,-12.95,.74,.065,.08,steel);
    paint(x,-10.89,.1,2.39,gold);
    paint(x,-9.71,1.28,.11,gold);
  }

  // Small electric tug with a flatbed of flight cases, parked clear of the centerlines.
  function tug(x,z) {
    for (const side of [-1,1]) {
      paint(x,z+side*1.44,4.96,.08,white);
      for (const dx of [-1.19,1.17]) {
        cyl(x+dx,.52,z+side*.84,.4,.4,.28,rubber,10,0,pi/2);
        cyl(x+dx,.52,z+side*.99,.2,.2,.04,pearl,10,0,pi/2);
      }
    }
    paint(x-2.44,z,.08,2.89,white);
    box(x,.57,z,3.96,.32,1.57,dark);
    box(x,.86,z,3.83,.36,1.68,gold);
    box(x-.93,1.2,z,1.63,.46,1.47,sea);
    for (const dx of [-1.34,-.54]) {
      box(x+dx,1.48,z,.73,.16,1.5,dark);
      box(x+dx,1.58,z,.28,.065,.13,steel);
    }
    box(x+.81,1.46,z,1.28,.99,1.5,glass);
    box(x+.87,1.87,z,1.39,.17,1.53,sky);
    for (const side of [-1,1]) {
      for (const dx of [.14,1.47]) box(x+dx,1.54,z+side*.75,.105,1.08,.105,pearl);
      box(x+1.94,.9,z+side*.54,.11,.22,.27,white);
    }
    box(x+.8,2.09,z,1.71,.16,1.84,white);
    cyl(x+.8,2.31,z,.13,.19,.29,coral,8);
  }
  tug(59.45,-5.04);

  // Monitoring mast and a striped, tapered windsock hanging off its swivel.
  const pole=63.89, z=-2.75;
  shadow(pole,z,.76,.68);
  cyl(pole,.29,z,.51,.76,.47,steel,8);
  cyl(pole,3.31,z,.075,.133,5.92,white,8);
  for (let i=0;i<4;i++) cyl(pole,1.12+i*1.32,z,.141,.141,.49,coral,8);
  ball(pole,6.33,z,.17,.17,.17,gold);
  beam([pole,6.04,z],[pole-.64,6.48,z],.054,steel);
  beam([pole,6.04,z],[pole-.64,5.48,z],.054,steel);
  for (let i=0;i<6;i++) {
    const s=(i+.5)*.58;
    cyl(pole-.64-s*Math.cos(.22),5.98-s*Math.sin(.22),z,.49-.051*(i+1),.49-.051*i,
      .592,i%2?white:coral,12,0,0,pi/2+.22);
  }

  function lamp(x,z,side) {
    shadow(x,z,.47,.42);
    cyl(x,.32,z,.27,.35,.55,steel,8);
    cyl(x,2.22,z,.073,.108,3.87,dark,8);
    beam([x,3.81,z],[x+side*.76,4.35,z],.115,dark);
    box(x+side*.94,4.35,z,.83,.2,.47,steel);
    box(x+side*.94,4.21,z,.72,.095,.38,'#fff3ba');
  }
  for (const [x,z,side] of [[35.22,-5.5,1],[35.23,7.58,1],[54.8,-7.1,1],[64.35,10.9,-1]]) lamp(x,z,side);
  for (const [x,z] of [[38.3,-7.2],[39.14,-7.2],[53.81,-7.2],[54.5,9.59],[54.5,10.39]]) {
    box(x,.165,z,.47,.13,.47,rubber);
    cone(x,.54,z,.218,.67,coral,8);
    cyl(x,.54,z,.085,.146,.16,white,8);
  }
  // Low perimeter rail and groups of trees leave the approaches clear.
  for (let i=0;i<=10;i++) {
    const z=-16.92+3.21*i;
    box(65.6,.51,z,.17,1,.17,pearl);
    if (i<10) box(65.6,.78,z+1.605,.13,.14,3.21,steel);
  }
  for (const [x,z,s,type] of [
    [29.36,-15.96,.8,1],[29.58,-12.85,.79,0],[29.93,-7.72,.94,1],[29.47,-4.82,.85,0],
    [30.71,-1.97,.63,0],[29.45,7.43,.73,1],[32.06,7.61,.73,0],[54.88,15.15,.87,1],
    [57.08,15.36,.59,0],[62.35,15.07,.81,0],[64.48,13.95,.73,1],[64.65,-15.75,.8,1],
    [64.58,-8.81,.69,0],
  ]) tree(x,z,s,type);
}
