// Local +Z is the nose. The truck is parked diagonally in the old mill clearing.
export function pickup(g) {
  const yaw = -.47, c = Math.cos(yaw), s = Math.sin(yaw), pi = Math.PI;
  const point = (x,y,z) => [-42.25 + x*c + z*s, y, -12.75 + z*c - x*s];
  const box = (x,y,z,w,h,d,color,rx=0,rz=0) =>
    g.box(...point(x,y,z),w,h,d,color,yaw,rx,rz);
  const bar = (a,b,w,color) => g.beam(point(...a),point(...b),w,color);
  const pearl = '#fffef4', white = '#e8eff2', shade = '#c7d5df', chrome = '#b4c6d1';
  const tire = '#18232f', black = '#0b1826', rim = '#445465', steel = '#768c9e';
  const window = '#14324c', reflection = '#366382', lamp = '#e3ffff', red = '#e43b36';

  // Compact gravel turnout with a narrow, irregular edge and a contact shadow.
  for (const [w,d,h] of [[4.13,5.34,.006],[3.58,6.14,.009],[2.53,7.03,.012]]) {
    box(0,h/2,.18,w,h,d,'#d9bc92');
  }
  for (let i=0;i<35;i++) {
    const x=(i%2 ? 1 : -1)*(1.42+(i*17%13)*.046);
    const z=-2.24+(i*11%37)*.139;
    box(x,.022,z,.065+(i%4)*.04,.03,.092,i%3?'#bda47f':'#f2d5a4');
  }
  for (const z of [-1.83,-.01,1.85]) {
    const [x,,v]=point(.11,0,z);
    g.shadow(x,v,1.46,1.44);
  }
  box(0,.53,0,1.68,.39,6.17,black);
  box(0,.85,0,1.79,.46,6.21,rim);

  function wheel(side,z) {
    const y=.56;
    const disk=(x,r,w,color,n=16) =>
      g.cyl(...point(side*x,y,z),r,r,w,color,n,yaw,0,pi/2);
    disk(1.057,.542,.422,tire);
    disk(1.261,.457,.054,black);
    disk(1.291,.343,.042,steel);
    disk(1.316,.307,.038,tire);
    disk(1.351,.117,.045,rim,8);
    disk(1.383,.066,.024,chrome,8);
    const polar=(x,r,a)=>[side*x,y+r*Math.sin(a),z+r*Math.cos(a)];
    for (let i=0;i<6;i++) {
      const a=i*pi/3;
      bar(polar(1.343,.08,a),polar(1.343,.286,a+.16),.059,steel);
    }
    for (let i=0;i<16;i++) {
      const a=i*pi/8;
      box(...polar(1.06,.524,a),.438,.051,.115,black,pi/2-a);
    }
    // Faceted wheel arch and flared fender lip around a recessed wheel well.
    for (let i=0;i<10;i++) {
      const a=i*pi/10, b=a+pi/10;
      bar(polar(1.222,.624,a),polar(1.222,.624,b),.133,tire);
      bar(polar(1.22,.716,a),polar(1.22,.716,b),.091,white);
    }
  }

  // The bed has its own floor, wheel tubs, side rails and ribbed dark liner.
  box(0,1.045,-2.2,2.29,.19,1.92,black);
  for (let i=-5;i<=5;i++) box(i*.164,1.159,-2.16,.066,.047,1.69,rim);
  box(0,1.05,-3.096,2.35,.93,.17,white);
  box(0,1.484,-3.109,2.37,.091,.19,black);
  box(0,1.337,-3.196,.52,.124,.065,black);
  box(0,.591,-3.171,2.44,.245,.27,chrome);
  box(0,.717,-3.221,2.42,.08,.19,rim);
  box(0,.562,-3.311,.55,.17,.04,black);
  box(0,.989,.061,2.38,.886,2.867,white);
  box(0,1.466,.042,2.328,.176,2.888,pearl);

  // Crew cab, inclined windshield, rear glass and panoramic roof.
  box(0,1.92,-.054,2.074,.792,2.147,window);
  box(0,1.918,1.212,2.09,.96,.115,window,-.56);
  box(0,2.169,1.125,1.914,.084,.025,reflection,-.56);
  box(0,1.93,-1.157,2.08,.81,.095,window,.173);
  box(0,2.341,-.07,2.175,.151,2.196,white);
  box(0,2.427,-.072,2.047,.064,2.023,pearl);
  box(0,2.463,.212,1.624,.029,.894,black);
  box(0,2.483,.212,1.509,.022,.79,window);
  box(0,2.494,.493,1.508,.01,.076,reflection);
  box(0,2.357,-1.184,.649,.092,.051,red);

  // High hood with a raised central section and recessed cooling intake.
  box(0,1.312,2.274,2.386,.487,1.808,white);
  box(0,1.55,2.288,2.225,.133,1.684,pearl,.045);
  box(0,1.64,2.194,1.462,.142,1.476,white,.066);
  box(0,1.688,2.208,1.284,.074,1.383,pearl,.066);
  box(0,1.631,2.934,.988,.082,.049,rim,.066);

  for (const side of [-1,1]) {
    const panel=(x,y,z,w,h,d,color,rx=0)=>box(side*x,y,z,w,h,d,color,rx);
    for (const z of [-2.095,2.092]) {
      // The side of the bed and front wings rise above the wheel openings.
      for (let i=-4;i<=4;i++) {
        const t=i*.162, bottom=.56+Math.sqrt(Math.max(0,.69*.69-t*t));
        panel(1.099,(1.494+bottom)/2,z+t,.245,1.494-bottom,.166,white);
      }
      wheel(side,z);
    }
    panel(1.098,1.04,-2.941,.244,.916,.437,white);
    panel(1.098,1.04,2.961,.244,.916,.472,white);
    panel(1.109,1.425,-2.19,.251,.181,1.864,pearl);
    panel(1.106,1.536,-2.2,.26,.056,1.864,black);
    panel(.936,1.241,-2.091,.211,.245,.949,rim);
    panel(1.033,1.11,-3.199,.298,.647,.115,red);
    panel(1.033,1.07,-3.263,.275,.098,.044,lamp);
    panel(1.197,1.131,-3.061,.064,.595,.223,red);
    panel(1.194,1.491,2.213,.108,.118,1.67,pearl);
    panel(1.176,1.065,.027,.068,.927,2.742,white);
    panel(1.208,.734,.036,.055,.115,2.746,shade);
    panel(1.228,.503,.043,.266,.117,2.633,black);
    panel(1.356,.521,.044,.041,.047,2.584,chrome);
    for (const z of [-1.268,-.098,1.312]) panel(1.216,1.087,z,.021,.797,.029,steel);
    for (const z of [-.981,.177]) {
      panel(1.244,1.296,z,.089,.079,.298,rim);
      panel(1.279,1.321,z,.036,.035,.24,chrome);
    }
    panel(1.058,1.93,-1.162,.135,.858,.174,pearl,.171);
    panel(1.063,1.943,-.101,.113,.77,.135,black);
    panel(1.061,1.93,1.213,.122,.984,.129,pearl,-.56);
    panel(1.088,1.572,.081,.127,.057,2.61,black);
    for (let i=0;i<5;i++) {
      const d=.365-i*.073;
      panel(1.011,1.637+i*.116,1.002+d/2,.069,.119,d,window);
    }
    for (const z of [-.619,.497]) panel(1.051,2.175,z,.032,.061,.81,reflection);
    bar([side*1.069,1.605,1.09],[side*1.394,1.763,1.058],.087,black);
    panel(1.4,1.829,1.079,.32,.245,.209,black);
    panel(1.4,1.913,1.088,.325,.102,.219,pearl);
    panel(1.402,1.798,.966,.26,.116,.034,reflection);
    panel(1.415,1.806,1.194,.238,.047,.025,lamp);
  }

  // Deep grille with a raised, three-letter chrome badge and bracket-shaped LEDs.
  box(0,1.032,3.112,2.29,.95,.215,white);
  box(0,1.213,3.219,1.717,.869,.14,chrome);
  box(0,1.21,3.261,1.607,.769,.119,black);
  for (let i=-3;i<=3;i++) box(0,1.21+i*.099,3.325,1.529,.021,.023,'#28394a');
  box(0,1.21,3.349,1.447,.462,.052,black);
  box(0,.655,3.196,2.419,.31,.271,chrome);
  box(0,.715,3.333,1.344,.158,.045,black);
  box(0,.506,3.192,1.614,.125,.201,rim);
  for (const side of [-1,1]) {
    const front=(x,y,z,w,h,d,color)=>box(x*side,y,z,w,h,d,color);
    front(1.025,1.315,3.239,.413,.4,.155,black);
    front(1.024,1.441,3.325,.366,.064,.038,lamp);
    front(1.024,1.2,3.325,.366,.052,.036,lamp);
    front(1.174,1.319,3.325,.064,.228,.038,lamp);
    front(.979,1.327,3.328,.169,.113,.038,chrome);
    front(1.219,1.327,3.242,.04,.238,.167,'#ffae35');
    front(.951,.753,3.319,.364,.159,.071,black);
    front(.951,.753,3.361,.231,.078,.028,lamp);
  }
  const stroke=(x0,y0,x1,y1)=>bar([x0,1.204+y0,3.403],[x1,1.204+y1,3.403],.069,pearl);
  // R
  stroke(-.645,-.165,-.645,.165);
  stroke(-.668,.145,-.371,.145);
  stroke(-.367,.161,-.367,-.007);
  stroke(-.63,.008,-.364,.008);
  stroke(-.504,.006,-.335,-.16);
  // A
  stroke(-.201,-.162,-.061,.158);
  stroke(-.081,.145,.052,.145);
  stroke(.029,.158,.177,-.162);
  stroke(-.113,-.043,.101,-.043);
  // M
  stroke(.303,-.162,.303,.163);
  stroke(.294,.146,.476,-.038);
  stroke(.444,-.038,.63,.146);
  stroke(.619,.163,.619,-.162);
}
