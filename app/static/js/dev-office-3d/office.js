// One unit is approximately a metre. Each bay opens to the aisle in front of it.
export function office(g) {
  const {box, cyl, cone, ball, beam} = g;
  const floor = .36, half = Math.PI / 2;
  const navy = '#15334e', steel = '#36566c', slate = '#55748a', silver = '#9bafba';
  const trim = '#e2ebec', white = '#f8faf6', glass = '#9bd7e0', sea = '#068999';
  const oak = '#e6bc85', edge = '#b27f52', darkOak = '#995c3d', mint = '#55dbbc';
  const blue = '#217cab', azure = '#65cbe1', gold = '#efb74e', red = '#ed7057';
  const leaf = '#358b69', fern = '#79b75e', paper = '#fff7e5', graphite = '#243a4b';
  const cols = [-15.95, -10.05, -4.15, 5.60, 14.40];
  const aisles = [-8, -2.5, 3, 8.5, 14];
  const rooms = [
    'reports', 'orders', 'agenda', 'operations', 'flights',
    'clients', 'admin', 'documents', 'repair', 'fleet',
    'tech', 'support', 'training', 'team', 'stock',
    'surveillance', 'lab', 'health', 'contracts', 'accounts',
    'complaints', 'portal', 'receipts', 'banking', 'finance',
  ];
  const accents = [
    blue, '#298898', '#6b85b0', sea, '#2777ac',
    '#6487b5', '#6387ad', '#7884a7', '#c38344', '#388399',
    '#156890', '#6185ae', '#507ba3', '#188f90', '#aa804e',
    '#319485', '#1597a7', '#2d9f90', '#43688c', '#307da1',
    '#408c83', '#33918f', '#48749b', '#296793', '#25678e',
  ];

  // The floor is cut round the three landings so that all stairs meet the lawn.
  function slab(x,z,w,d) {
    box(x,.13,z,w,.26,d,steel);
    box(x,.30,z,w,.12,d,'#eee4d1');
  }
  slab(0,-6.45,37.96,17.04);
  slab(0,3,36.64,1.86);
  slab(0,9.11,37.96,10.36);
  for (const sign of [-1,1]) {
    slab(sign*10.21,14.63,17.54,.68);
    for(let j=0;j<3;j++) {
      const h=.27-.09*j;
      box(0,h/2,14.405+.23*j,2.88,h,.23,'#cedade');
      box(sign*(18.43+.22*j),h/2,3,.22,h,1.86,'#cedade');
    }
  }
  // Inlaid navy runners with a woven teal edge. A lighter square marks a crossing.
  for (const z of aisles) {
    const width = z===3 ? 36.64 : 37.86;
    const panels = z === 14 ? [[-10.20,17.46],[10.20,17.46]] : [[0,width]];
    for(const [x,w] of panels) box(x,floor,z,w,.012,1.80,'#366281');
    for (const side of [-1,1]) {
      for(const [x,w] of panels) box(x,floor+.008,z+side*.8,w,.01,.05,'#7ebcc9');
      for (const x of [3.15, 10.1, 16.9]) {
        box(side*x,floor+.012,z,.31,.012,.045,'#6597a9');
      }
    }
  }
  box(0,.366,-.34,2.4,.019,29.26,'#275373');
  for (const x of [-1.11,1.11]) box(x,.38,-.34,.048,.014,29.26,'#81d9d1');
  for (const z of aisles.slice(0,-1)) {
    box(0,.38,z,2.4,.016,1.4,'#316282');
    box(0,.394,z,.56,.012,.56,'#5c9cae',Math.PI/4);
    box(0,.403,z,.32,.011,.32,'#346483',Math.PI/4);
  }

  // Floor-to-ceiling glazing only at the rear, interrupted by an open passage.
  for(const side of [-1,1]) {
    const x = side*10.13;
    box(x,.91,-14.84,17.46,1.12,.22,trim);
    box(x,2.15,-14.84,17.46,1.47,.13,'#9ed5e1');
    box(x,2.93,-14.83,17.54,.16,.29,navy);
    box(x,1.44,-14.75,17.52,.09,.25,steel);
    for (let j=0;j<7;j++) box(side*(1.46+j*2.89),2.13,-14.72,.09,1.55,.15,white);
    // Low front balustrade keeps all working spaces visible from the street.
    box(x,.65,14.86,17.42,.59,.21,trim);
    box(x,.96,14.86,17.44,.09,.25,steel);
    box(x,.52,14.975,17.38,.12,.03,sea);
    for(const [z,d] of [[-6.48,16.8],[9.42,10.82]]) {
      box(side*18.86,.68,z,.22,.64,d,trim);
      box(side*18.86,1.15,z,.11,.32,d,glass);
      box(side*18.86,1.34,z,.2,.08,d,steel);
      for (let j=0;j<=4;j++) box(side*18.86,1.15,z-d/2+d*j/4,.15,.37,.09,silver);
    }
    for (const z of [1.97,4.03]) {
      box(side*18.79,.98,z,.33,1.27,.28,navy);
      box(side*18.79,1.66,z,.33,.12,.28,mint);
    }
    box(side*1.52,1.56,-14.77,.22,2.4,.25,steel);
    box(side*1.52,1.56,14.78,.22,2.4,.25,steel);
    box(side*1.52,1.51,14.935,.09,1.76,.045,mint);
    // Recessed flower beds flanking the front steps.
    for (const x0 of [7.5,14.4]) {
      box(side*x0,.89,14.68,3.6,.58,.42,'#ad7750');
      box(side*x0,1.19,14.68,3.7,.09,.45,oak);
      for (let j=0;j<6;j++) ball(side*x0-1.46+.58*j,1.33,14.68,.285,.19+(j%2)*.08,.18,j%2?leaf:fern);
    }
  }
  box(0,2.75,14.73,3.29,.23,.47,navy);
  box(0,2.76,14.976,2.26,.068,.026,mint);
  box(0,2.61,14.72,2.82,.05,.22,paper);

  // The entrance sign is built out of strokes and stays sharp at any zoom.
  function sign(x,y,z,s) {
    box(x,y,z,5.2*s,1.72*s,.25,navy);
    box(x,y-.83*s,z+.14,5.2*s,.07*s,.07,mint);
    const stroke = (a,b,c,d,col=white,th=.175) =>
      beam([x+a*s,y+b*s,z+.17],[x+c*s,y+d*s,z+.17],th*s,col);
    stroke(-.62,-.48,-.62,.5);
    stroke(.42,.56,.42,-.31);
    stroke(.42,-.31,.23,-.5);
    stroke(.23,-.5,-.05,-.5);
    stroke(-.05,-.5,-.21,-.29);
    stroke(.75,-.53,1.26,.54);
    stroke(1.26,.54,1.76,-.53);
    stroke(.96,-.13,1.55,-.13);
    stroke(-2.13,.23,-1.58,.54,mint,.14);
    stroke(-1.58,.54,-1.04,.23,mint,.14);
    stroke(-2.13,-.1,-1.58,.21,azure,.14);
    stroke(-1.58,.21,-1.04,-.1,azure,.14);
    stroke(-1.58,.18,-1.58,-.49,mint,.14);
  }
  sign(0,3.36,-14.64,1.13);
  sign(-3.32,1.21,14.67,.63);

  // Helpers use a bay's centreline and the inside face of its back partition.
  for (let index=0;index<rooms.length;index++) {
    const col=index%5, row=Math.floor(index/5), wide=col>2;
    const x0=cols[col], z0=aisles[row]-4.55, span=wide?8.8:5.9;
    const accent=accents[index], right=span/2;
    const B=(x,y,z,w,h,d,c,...a)=>box(x0+x,floor+y,z0+z,w,h,d,c,...a);
    const C=(x,y,z,t,b,h,c,n=12,...a)=>cyl(x0+x,floor+y,z0+z,t,b,h,c,n,...a);
    const O=(x,y,z,a,b,d,c)=>ball(x0+x,floor+y,z0+z,a,b,d,c);
    const L=(p,q,w,c)=>beam([x0+p[0],floor+p[1],z0+p[2]], [x0+q[0],floor+q[1],z0+q[2]],w,c);
    const plaque=(x,y,z,w,h,c)=>B(x,y,z,w,h,.045,c);
    const disc=(x,y,z,r,c,n=16)=>C(x,y,z,r,r,.05,c,n,0,half);
    function plant(x,z,s=1,y=0) {
      C(x,y+s*.24,z,.30*s,.22*s,.47*s,white,9);
      C(x,y+s*.48,z,.29*s,.29*s,.055*s,darkOak,9);
      for(let j=0;j<5;j++) {
        const a=j*2.51, tx=Math.sin(a)*s*(j===0?.08:.22), tz=Math.cos(a)*s*.2;
        O(x+tx,y+(.98-.075*j)*s,z+tz,.18*s,(.51-j*.053)*s,.18*s,[leaf,fern,'#2d9678','#8bbf65',leaf][j]);
      }
    }
    function counter(x,z,w,d=.87,h=.86,front=white) {
      B(x,.013,z+.09,w+.08,.022,d+.13,'#d4c5af');
      B(x,h*.45,z,w-.19,h*.9,d-.15,front);
      B(x,.09,z+d/2-.07,w-.15,.12,.04,steel);
      B(x,h-.05,z,w,.1,d,oak);
      B(x,h-.115,z+d*.5-.036,w-.03,.04,.053,edge);
    }
    function desk(x,z,w=3.25,d=1.02,h=.82) {
      B(x,.012,z+.12,w,.021,d,'#d9cdb7');
      for(const i of [-1,1]) B(x+i*(w/2-.19),h*.46,z,.14,h*.92,d-.14,white);
      B(x,h*.6,z-.3,w-.25,.39,.1,edge);
      B(x,h-.064,z,w,.125,d,oak);
      B(x,h-.098,z+d/2,w,.045,.02,edge);
    }
    function monitor(x,z,y=.82,s=1,chart=true) {
      B(x,y+.035,z,.53*s,.064,.32*s,steel);
      B(x,y+.21*s,z,.11*s,.38*s,.1,steel);
      B(x,y+.57*s,z,1.13*s,.72*s,.11,graphite);
      plaque(x,y+.58*s,z+.061,.995*s,.58*s,'#194366');
      if (chart) {
        for(let j=0;j<4;j++) {
          const h=[.16,.28,.21,.41][j]*s;
          plaque(x+(-.35+.23*j)*s,y+.35*s+h/2,z+.092,.13*s,h,j%2?azure:mint);
        }
      } else {
        for(let j=0;j<3;j++) plaque(x-.09*s,y+(.72-j*.14)*s,z+.09,(.73-.13*j)*s,.055*s,j===1?mint:azure);
      }
      B(x,y+.031,z+.41*s,.83*s,.05,.24*s,slate);
    }
    function seat(x,z,c=accent,angle=0,s=1) {
      C(x,.22*s,z,.08*s,.12*s,.44*s,steel,8);
      C(x,.064*s,z,.32*s,.29*s,.06*s,steel,6);
      B(x,.48*s,z,.7*s,.18*s,.64*s,c,angle);
      B(x+.3*Math.sin(angle)*s,.81*s,z+.3*Math.cos(angle)*s,.7*s,.68*s,.15*s,c,angle);
    }
    function sofa(x,z,w,c=accent) {
      B(x,.18,z,w-.18,.29,.78,steel);
      B(x,.43,z,w,.35,.91,c);
      B(x,.82,z-.36,w,.7,.25,c);
      for(const i of [-1,1]) {
        B(x+i*(w*.5-.1),.61,z,.21,.53,.93,c);
        B(x+i*(w*.5-.33),.77,z-.13,.34,.38,.22,i===1?gold:paper,0,-.22,.13*i);
      }
    }
    function folders(x,y,z,n=5) {
      const colors=[accent,white,sea,gold,'#5484ab',red];
      for(let j=0;j<n;j++) {
        const h=.45+.055*(j%3);
        B(x+j*.21,y+h/2,z,.18,h,.41,colors[j%6]);
        plaque(x+j*.21,y+.15,z+.21,.099,.09,white);
      }
    }
    function cabinet(x,z,w=1.5) {
      B(x,.72,z,w,1.44,.68,'#adbec7');
      B(x,1.45,z,w+.06,.09,.74,oak);
      for(let j=0;j<3;j++) {
        plaque(x,.28+.44*j,z+.36,w-.12,.392,white);
        B(x,.32+.44*j,z+.399,.34,.065,.052,steel);
      }
    }
    function files(x,z,w=2.24,n=2) {
      B(x,.75,z,w,1.5,.52,edge);
      for(let j=0;j<n;j++) {
        const y=.1+j*.68;
        B(x,y,z+.04,w,.08,.6,oak);
        B(x,y+.34,z+.19,w-.12,.59,.21,'#976c4b');
        folders(x-w/2+.24,y+.04,z+.25,Math.min(Math.floor((w-.34)/.21),7));
      }
      B(x,1.5,z,w+.06,.09,.59,oak);
    }
    function coffee(x,y,z) {
      C(x,y+.104,z,.112,.098,.2,white,9);
      C(x,y+.212,z,.092,.092,.024,darkOak,9);
      O(x+.106,y+.114,z,.065,.066,.035,white);
    }
    function sheets(x,y,z) {
      B(x,y+.024,z,.65,.046,.48,accent,.18);
      B(x+.04,y+.064,z,.58,.033,.44,paper,-.11);
      B(x-.09,y+.09,z-.06,.23,.015,.035,slate,-.11);
    }
    function lamp(x,y,z) {
      C(x,y+.03,z,.19,.2,.064,navy,10);
      L([x,y+.04,z],[x-.16,y+.64,z],.06,steel);
      L([x-.16,y+.64,z],[x+.24,y+.83,z],.06,steel);
      C(x+.24,y+.73,z,.1,.24,.24,gold,10);
      C(x+.24,y+.60,z,.21,.21,.03,paper,10);
    }
    function board(x,y,w,h,surface=white,z=.215) {
      B(x,y,z,w+.16,h+.16,.113,steel);
      plaque(x,y,z+.078,w,h,surface);
      B(x,y-h*.5-.06,z+.098,w+.16,.071,.18,edge);
    }
    function bars(x,z= .33, y=1.12, s=1) {
      const series=[.34,.53,.46,.76,.69,.94];
      series.forEach((v,i)=>plaque(x+(.43*i-1.08)*s,y+v*s/2,z,.28*s,v*s,i<3?blue:sea));
      for (let j=0;j<5;j++) L([x+(.43*j-1.08)*s,y+(series[j]+.21)*s,z+.04],
        [x+(.43*j-.65)*s,y+(series[j+1]+.21)*s,z+.04],.052*s,gold);
    }
    function map(x,risk=false) {
      board(x,1.68,3.84,1.68,'#bedbbf');
      for(const [u,v,w,h] of [[-.96,.43,1.25,.53],[.76,-.33,1.41,.47],[1.47,.33,.48,.59],[-.26,-.36,.72,.44]])
        plaque(x+u,1.68+v,.326,w,h,'#95c8ae');
      L([x-1.83,1.16,.36],[x-.44,1.86,.36],.11,white);
      L([x-.45,1.86,.36],[x+1.77,1.44,.36],.11,white);
      L([x-.29,1,.38],[x+.68,2.42,.38],.12,azure);
      for(const [u,v,r] of [[-1.14,1.72,.18],[.56,1.53,.23],[1.06,1.97,.132],[-.22,2.08,.13]]) {
        disc(x+u,v,.413,risk?r:.10,risk&&r>.17?red:gold);
        if(!risk) disc(x+u,v,.455,.053,navy);
      }
    }
    function printer(x,z,y=.82) {
      B(x,y+.19,z,1.04,.38,.69,steel);
      B(x,y+.41,z,.99,.21,.68,white);
      B(x,y+.62,z-.2,.69,.34,.028,paper,0,-.12);
      B(x,y+.21,z+.36,.83,.1,.1,navy);
      B(x,y+.216,z+.49,.61,.032,.27,paper);
      plaque(x+.34,y+.4,z+.354,.14,.063,mint);
    }
    function parcel(x,y,z,w=.78) {
      B(x,y+w*.36,z,w,w*.72,w*.81,'#c8915d');
      B(x,y+w*.73,z,.14,w*.035,w*.83,'#f0d395');
      plaque(x+.12,y+w*.38,z+w*.413,.24,.17,paper);
    }
    function drone(x,y,z) {
      for (const u of [-1,1]) for(const v of [-1,1]) {
        L([x,y+.18,z],[x+u*.66,y+.26,z+v*.43],.087,navy);
        C(x+u*.66,y+.31,z+v*.43,.29,.29,.052,steel,10);
        C(x+u*.66,y+.37,z+v*.43,.066,.066,.085,red,8);
      }
      B(x,y+.2,z,.55,.33,.74,white);
      B(x,y+.22,z+.36,.41,.18,.091,graphite);
      B(x,y+.38,z,.2,.04,.59,red);
    }

    // Short shared partitions, with an open threshold spanning each full bay.
    B(0,.012,1.88,span-.19,.022,3.57,index%3===2?'#eae0cf':'#f1e7d5');
    B(0,.45,0,span-.03,.9,.14,trim);
    B(0,1.094,0,span-.05,.403,.09,glass);
    B(0,1.32,0,span,.064,.155,steel);
    B(0,.36,.087,span-.08,.09,.025,accent);
    B(0,.037,3.53,1.31,.034,.086,accent);
    for (const u of [-.31,.31]) B(u*span,1.09,.053,.045,.44,.027,white);
    if(col!==4) {
      B(right-.07,.36,1.67,.13,.72,3.34,trim);
      B(right-.07,.936,1.67,.072,.43,3.34,glass);
      B(right-.07,1.18,1.67,.154,.077,3.4,steel);
      B(right-.07,.93,3.32,.13,.47,.13,accent);
    }
    if(col===3) {
      B(-right+.07,.42,1.67,.13,.83,3.34,trim);
      B(-right+.07,.93,1.67,.08,.29,3.34,glass);
      B(-right+.07,1.1,1.67,.16,.069,3.39,steel);
    }
    if(row===0) {
      // Low built-in shelving fills the deep window recess along the north side.
      B(0,.56,-1.23,span-.17,1.05,1.46,'#ccdad9');
      B(0,1.1,-1.23,span-.1,.1,1.52,oak);
      plant(right-.76,-1.09,.73,1.15);
      for(const u of [-1.88,-1.37,-.86]) {
        B(u,1.36,-1.28,.41,.42,.58,white);
        plaque(u,1.39,-.98,.19,.061,accent);
      }
    }

    switch (rooms[index]) {
      case 'reports':
        desk(-.49,1.21,3.54); monitor(-.89,.98,.82,1.12,false);
        cabinet(1.96,.61,1.24); printer(1.96,.59,1.49);
        sheets(.61,.82,1.44); coffee(-1.88,.82,1.21);
        seat(-.68,2.06,accent,-.24); plant(2.28,2.65,.95);
        break;
      case 'orders':
        board(-.29,1.71,3.86,1.56,'#eee0bd');
        for(let i=0;i<3;i++) {
          const x=-1.53+i*1.24;
          plaque(x,2.29,.339,.99,.11,[red,gold,sea][i]);
          for (let j=0;j<[3,2,1][i];j++) {
            plaque(x,1.99-j*.36,.35,.96,.283,white);
            plaque(x-.32,1.99-j*.36,.391,.14,.14,[red,gold,sea][i]);
          }
        }
        desk(-.19,1.29,3.79);
        sheets(-.83,.82,1.26); sheets(.06,.82,1.4);
        lamp(1.13,.82,1.05);
        seat(-1.98,2.02,sea,.46); plant(2.27,1.18,1.27);
        break;
      case 'agenda':
        board(.37,1.69,3.34,1.72);
        plaque(.37,2.31,.33,3.31,.42,accent);
        for(let i=0;i<5;i++) for(let j=0;j<3;j++)
          plaque(-.86+i*.61,1.85-j*.364,.342,.54,.30,(j*5+i)%6===2?gold:(j*5+i)%7===1?sea:trim);
        for(const u of [-.98,.98]) B(.36+u,2.51,.32,.09,.33,.113,graphite);
        counter(.66,.97,3.22,.78,.73);
        folders(.97,.73,.91); sheets(-.32,.73,.95);
        sofa(-1.91,1.73,1.53); plant(2.27,2.53,.83);
        break;
      case 'operations':
        map(.14); desk(.07,1.51,5.36);
        monitor(-1.8,1.23,.82,.96); monitor(1.91,1.23,.82,.96,false);
        sheets(-.32,.82,1.55); coffee(.63,.82,1.51);
        seat(-2.23,2.44,navy,.39); seat(2.25,2.44,navy,-.28);
        plant(-3.67,.95,1.24); cabinet(3.49,.72,1.27);
        break;
      case 'flights':
        board(-1.06,1.62,4.04,1.62,navy);
        disc(-1.62,1.59,.354,.68,mint,24); disc(-1.62,1.59,.40,.61,steel,24);
        disc(-1.62,1.59,.45,.39,sea,18); disc(-1.62,1.59,.49,.32,steel,18);
        L([-1.62,1.59,.54],[-1.07,1.90,.54],.05,mint);
        for(const [dx,dy] of [[.22,-.14],[-.31,.28],[.09,.43]]) disc(-1.62+dx,1.59+dy,.56,.067,gold);
        for(let j=0;j<5;j++) plaque(.18,2.07-j*.24,.35,.96-j*.09,.094,j%2?azure:mint);
        counter(-1.24,1.41,4.02,1,.82,slate);
        monitor(-2.39,1.14,.82,.9,false); monitor(.03,1.14,.82,.9);
        seat(-2.23,2.4,blue,.22);
        B(2.8,.04,1.48,2.61,.055,2.52,steel);
        C(2.8,.088,1.48,1.1,1.1,.052,gold,24);
        C(2.8,.126,1.48,1,1,.03,slate,24);
        for (const u of [-.34,.34]) B(2.8+u,.152,1.48,.14,.018,1.13,white);
        B(2.8,.152,1.48,.69,.018,.15,white); drone(2.8,.18,1.48);
        break;
      case 'clients':
        counter(-.57,1.67,3.44,.9,1.02,accent);
        B(-.61,.60,2.04,2.91,.08,.083,azure);
        monitor(-.89,1.52,1.02,.86,false); sheets(.48,1.02,1.73);
        seat(-.76,.84,navy,Math.PI);
        sofa(1.96,1.12,1.43,'#75b9b7'); plant(-2.42,.86,1.24);
        C(2.12,.29,2.36,.093,.16,.55,steel);
        C(2.12,.6,2.36,.42,.42,.08,oak); coffee(2.12,.65,2.36);
        break;
      case 'admin':
        files(-1.79,.47,1.72); desk(.53,1.52,3.55);
        seat(.67,.69,steel,Math.PI); lamp(-.91,.82,1.41); sheets(.14,.82,1.6);
        B(1.41,.852,1.54,.88,.05,.56,steel);
        B(1.41,1.14,1.25,.88,.56,.06,graphite,0,-.17);
        plaque(1.41,1.14,1.31,.76,.42,blue);
        plant(2.20,2.66,.96);
        break;
      case 'documents':
        files(-1.42,.53,2.47); files(1.16,.53,2.4);
        cabinet(-1.98,1.66,1.15); cabinet(1.96,1.66,1.15);
        parcel(-1.98,1.52,1.6,.72); sheets(1.9,1.51,1.71);
        break;
      case 'repair':
        board(-.55,1.57,4.77,1.58,steel);
        for(let j=0;j<6;j++) {
          const x=-2.37+.73*j;
          const h=.79-(j%3)*.15;
          B(x,1.87-h/2,.39,.08,h,.07,silver);
          B(x,1.9,.396,j%2?.43:.24,.16,.11,j%2?silver:oak);
          B(x,1.78-h,.40,.17,.37,.11,j%2?red:gold);
        }
        counter(-.66,1.38,5.11,1.28,.83,steel);
        drone(-1.58,.84,1.4);
        B(.98,1.09,1.43,1.19,.48,.68,red);
        B(.98,1.32,1.43,1.25,.09,.72,navy);
        B(.98,1.41,1.43,.47,.12,.1,silver);
        for (let j=0;j<3;j++) {
          B(3.03,.32+j*.55,1.18,1.78,.514,.89,red);
          B(3.03,.41+j*.55,1.64,1.11,.074,.072,silver);
        }
        B(3.03,1.71,1.18,1.86,.08,.93,navy);
        C(-2.92,.65,2.59,.36,.36,.14,gold); C(-2.92,.32,2.59,.09,.24,.62,steel);
        break;
      case 'fleet':
        // A small service van in a marked bay, spare wheels and a charging post.
        B(-.85,.035,1.24,4.51,.05,2.12,'#809097');
        for(const u of [-2.95,1.22]) B(u,.067,1.23,.09,.015,2.06,gold);
        B(-.87,.57,1.21,3.58,.67,1.48,white);
        B(-.49,1.04,1.21,2.48,.84,1.41,white);
        B(-2.03,1.03,1.21,.57,.56,1.41,glass,0,0,-.3);
        B(-1.53,1.13,1.932,.77,.45,.06,navy);
        B(-.78,.63,1.966,2.86,.165,.056,sea);
        for(const u of [-2.03,.32]) for(const v of [.48,1.97]) {
          disc(u,.4,v,.35,graphite); disc(u,.4,v+.036,.166,silver);
        }
        for(let j=0;j<3;j++) {
          C(2.66,.17+j*.34,1.07,.64,.65,.30,graphite);
          C(2.66,.34+j*.34,1.07,.31,.31,.055,silver);
        }
        for(const u of [2.23,3.38]) {
          B(u,.066,2.48,.56,.132,.56,navy);
          cone(x0+u,floor+.53,z0+2.48,.26,.83,red,8);
          C(u,.49,2.48,.134,.178,.151,white,8);
        }
        break;
      case 'tech':
        for(let j=0;j<2;j++) {
          const x=-2.08+j*1.11;
          B(x,1.14,.63,1.03,2.26,.89,graphite);
          for(let i=0;i<6;i++) {
            plaque(x,.31+i*.33,1.09,.90,.255,steel);
            plaque(x-.18,.31+i*.33,1.127,.39,.046,slate);
            plaque(x+.31,.31+i*.33,1.133,.076,.066,(i+j)%3?mint:gold);
          }
        }
        desk(1.07,1.18,2.87); monitor(.42,.91,.82,.93,false); monitor(1.72,.91,.82,.93);
        seat(2.22,2.17,blue,-.36); plant(-2.15,2.56,.93);
        break;
      case 'support':
        desk(-.41,1.32,3.72); monitor(-.6,1.02,.82,1.06,false);
        seat(-2.18,2.19,accent,.28);
        board(0,1.91,3.11,.81,navy);
        for(let i=0;i<13;i++) plaque(-1.28+i*.21,1.92,.34,.11,.15+.52*Math.abs(Math.sin(i*.83)),i%3?mint:azure);
        B(.83,.95,1.43,.61,.2,.45,navy);
        B(.83,1.1,1.44,.7,.13,.16,slate);
        for(const u of [.54,1.12]) B(u,1.09,1.44,.16,.2,.27,graphite);
        cabinet(2.07,.65,1.08); plant(2.07,.67,.81,1.5);
        break;
      case 'training':
        board(0,1.64,4.17,1.72); bars(-.33,.345,1.02,1.09);
        B(0,2.59,.2,4.56,.11,.19,navy);
        for (let j=0;j<2;j++) for(const u of [-1.66,-.54,.54,1.66])
          seat(u,1.03+.93*j,j===0?sea:blue,0,.81);
        B(2.29,.61,1.54,.56,1.14,.61,edge);
        B(2.29,1.23,1.54,.78,.12,.71,oak,0,.17);
        break;
      case 'team':
        B(-.21,.035,1.37,6.3,.05,2.48,'#b1d1cf');
        for (const u of [-1.28,1.28]) C(u,.4,1.27,.15,.33,.72,steel);
        B(0,.81,1.27,3.91,.139,1.08,oak);
        for(const u of [-1.96,1.96]) C(u,.81,1.27,.54,.54,.14,oak,14);
        for(const u of [-1.49,-.49,.49,1.49]) {
          seat(u,.46,sea,Math.PI,.92); seat(u,2.08,blue,0,.92);
        }
        sheets(-.86,.88,1.26); coffee(.71,.88,1.26); plant(-3.72,.83,1.31);
        counter(3.28,1.12,1.46,.8,.88);
        B(3.24,1.27,1.12,.79,.76,.58,steel); plaque(3.24,1.24,1.432,.61,.43,navy);
        coffee(3.24,.98,1.5);
        break;
      case 'stock':
        for(const y of [.14,1.06,1.98]) B(-.97,y,.75,5.55,.11,1.04,steel);
        for(const u of [-3.66,-.98,1.71]) B(u,1.03,1.23,.1,2.11,.12,gold);
        for(let j=0;j<2;j++) for(let i=0;i<5;i++) parcel(-3.02+i*1.01,.20+j*.92,.74,.89);
        B(2.91,.1,1.49,1.73,.19,1.7,edge);
        for (const u of [2.52,3.29]) for(const v of [1.08,1.81]) parcel(u,.21,v,.73);
        parcel(2.91,.75,1.41,.91);
        break;
      case 'surveillance':
        map(-.32,true);
        desk(-.14,1.45,3.84); sheets(-1.08,.82,1.3); monitor(.86,1.21,.82,.84);
        seat(-2.16,2.15,sea,.36); plant(2.33,.97,1.44);
        break;
      case 'lab':
        // LarvaScan's mark is entirely inside the inspection monitor.
        counter(0,1.03,4.22,1.28,.78,white);
        B(0,1.14,.72,.19,.7,.22,graphite);
        board(0,1.87,3.15,1.79,'#174a60',.72);
        for(const sign of [-1,1]) {
          O(sign*.31,2.08,.86,.32,.23,.072,glass);
          for(let k=0;k<3;k++) {
            const x=sign*(.57+.16*k), y=1.65+(k-1)*.25;
            L([0,1.88,.97],[x,y+.12,.97],.053,mint);
            L([x,y+.12,.97],[sign*(1.05+.074*k),y-.12,.97],.048,mint);
          }
        }
        O(0,1.79,1,.097,.41,.09,gold); disc(0,2.22,.96,.115,paper);
        L([0,2.25,.95],[.18,2.54,.95],.03,paper);
        B(0,.85,1.38,1.21,.06,.31,slate);
        break;
      case 'health':
        sofa(-1.92,.72,1.46,sea);
        counter(.59,1.62,3.49,.92,.96,white);
        plaque(.59,.59,2.087,3.26,.47,'#75c5bc');
        disc(.47,1.75,.22,.82,white,24);
        plaque(.47,1.75,.26,1.06,.33,sea); plaque(.47,1.75,.291,.33,1.06,sea);
        B(1.53,1.29,1.6,1,.66,.48,red);
        B(1.53,1.66,1.6,.45,.13,.11,steel);
        plaque(1.53,1.29,1.858,.45,.14,white); plaque(1.53,1.29,1.886,.14,.45,white);
        sheets(-.46,.96,1.65); plant(-2.27,2.3,.95);
        break;
      case 'contracts':
        files(-3.03,.47,1.94); cabinet(3.31,.72,1.56); plant(3.28,.72,.82,1.49);
        desk(.02,1.45,4.47,1.28);
        seat(-.96,.52,steel,Math.PI); seat(.96,.52,steel,Math.PI);
        seat(-2.22,2.33,accent,.23); seat(2.22,2.33,accent,-.23);
        sheets(-1,.82,1.34); sheets(.93,.82,1.45); coffee(.14,.82,1.13);
        B(.04,.87,1.72,.44,.077,.26,red); C(.04,1.01,1.72,.084,.091,.25,darkOak);
        break;
      case 'accounts':
        board(.05,1.7,4.55,1.63,navy);
        for(let j=0;j<4;j++) {
          plaque(-1.37,2.19-.31*j,.338,1.19-.12*(j%3),.13,azure);
          plaque(.34,2.19-.31*j,.34,1.22+.23*(j%2),.13,mint);
          plaque(1.73,2.19-.31*j,.34,.45,.13,j===2?red:gold);
        }
        desk(-.21,1.58,4.29);
        monitor(-1.33,1.36,.82,.89); monitor(.99,1.36,.82,.89,false);
        seat(-2.22,2.32,steel,.2); seat(2.22,2.32,steel,-.2);
        plant(-3.35,1.17,1.25); cabinet(3.27,.75,1.55); folders(2.76,1.5,.71);
        break;
      case 'complaints':
        board(-.13,1.67,3.47,1.61,'#c78e56');
        for(const [x,y,c] of [[-1.17,1.88,paper],[-.19,1.53,white],[.89,1.86,'#fff2b1']]) {
          plaque(x,y,.34,.78,.56,c);
          for(const u of [-1,1]) L([x+.33*u,y+.19,.385],[x,y-.04,.385],.037,edge);
          disc(x,y+.26,.412,.063,red);
        }
        desk(-.14,1.21,3.3); lamp(-1.17,.82,1); sheets(.21,.82,1.24);
        seat(-2.18,2.19,sea,.32);
        B(2.11,.73,1.51,.98,1.44,.84,accent);
        B(2.11,1.45,1.51,1.1,.12,.97,oak);
        plaque(2.11,1.13,1.936,.68,.114,navy);
        break;
      case 'portal':
        sofa(.93,.81,2.89,'#64b3bb');
        C(.92,.31,1.94,.17,.31,.56,steel);
        C(.92,.62,1.94,.59,.59,.085,oak); sheets(.92,.68,1.94);
        B(-1.62,.18,1.7,1.33,.23,.85,steel);
        B(-1.62,.98,1.7,1.04,1.54,.66,white);
        B(-1.62,1.83,1.7,1.38,1.18,.37,navy);
        plaque(-1.62,1.84,1.91,1.13,.94,sea);
        for(let j=0;j<3;j++) plaque(-1.62,2.11-.263*j,1.96,.81,.13,j===0?mint:white);
        B(-1.62,1.17,2.01,1.13,.093,.49,slate);
        plant(2.36,2.68,1.08);
        break;
      case 'receipts':
        cabinet(-2.02,.59,1.27); printer(-2.02,.56,1.49);
        desk(.62,1.35,3.32); monitor(.11,1.11,.82,.91,false);
        B(1.39,.87,1.47,.53,.1,.76,steel);
        for(let i=0;i<3;i++) for(let j=0;j<3;j++) B(1.23+i*.16,.94,1.36+j*.16,.11,.042,.115,i===2?gold:white);
        B(1.39,.947,1.19,.43,.033,.1,mint);
        seat(2.25,2.3,accent,-.42); plant(-2.2,2.57,.93);
        break;
      case 'banking':
        B(-2.45,1.27,.73,2.64,2.52,1.13,steel);
        disc(-2.45,1.32,1.338,1.09,silver,24);
        disc(-2.45,1.32,1.39,.88,slate,24);
        disc(-2.45,1.32,1.45,.63,steel,20);
        for(let j=0;j<6;j++) {
          const a=j*Math.PI/3;
          L([-2.45,1.32,1.54],[-2.45+Math.cos(a)*.56,1.32+Math.sin(a)*.56,1.54],.089,trim);
        }
        disc(-2.45,1.32,1.59,.19,gold);
        counter(1.64,1.59,4.17,.9,1.01,accent);
        monitor(.72,1.37,1.01,.86); sheets(2.04,1.01,1.54);
        for(const u of [-.28,1.7,3.55]) B(u,1.61,1.95,.063,1.22,.063,steel);
        for(const u of [.72,2.63]) B(u,1.85,1.95,1.84,.59,.053,glass);
        plant(-3.49,2.78,.85);
        break;
      case 'finance':
        board(.03,1.67,4.62,1.72,white); bars(.34,.334,1.02,1.15);
        desk(.24,1.5,4.97,1.13); monitor(-1.46,1.2,.82,.87,false);
        lamp(1.99,.82,1.38); coffee(.88,.82,1.48); sheets(-.12,.82,1.52);
        seat(-2.13,2.33,navy,.24);
        plant(-3.53,1.17,1.33); cabinet(3.51,.67,1.12);
        C(3.51,1.65,.67,.095,.29,.29,edge);
        O(3.51,2.11,.67,.49,.49,.49,blue); O(3.6,2.24,1.04,.24,.23,.12,mint);
        break;
    }
  }
}
