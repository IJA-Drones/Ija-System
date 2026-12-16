// Borders of flowering trees frame the three destinations without crowding the paths.
export function gardens(g){
  const {box,ball,shadow,cyl,beam,random:r}=g;
  const spring=[['#a64c67','#db7082','#ffaba0','#ffc6af'],['#a96522','#e39532','#ffc03c','#ffda69'],['#674e8e','#936db3','#bf96d7','#e5c3eb']];
  const leaves=['#32745b','#5a9d4d','#8fbd52','#aacc5b'];
  function ipe(x,z,s,kind){
    const c=spring[kind];
    shadow(x+.27*s,z+.15*s,1.38*s,.91*s);
    cyl(x,1.35*s,z,.14*s,.23*s,2.7*s,'#744933',7);
    for(let i=0;i<5;i++){
      const a=i*2.4+.6,d=.7+r()*.33;
      const u=x+Math.cos(a)*d*s,v=z+Math.sin(a)*d*s,h=(2.72+.74*r())*s;
      beam([x,1.42*s,z],[u,h,v],.15*s,'#724d39');
      ball(u,h-.35*s,v,.87*s,.67*s,.84*s,c[0]);
      ball(u,h+.12*s,v,.88*s,.83*s,.81*s,c[1+i%2]);
    }
    ball(x,3.79*s,z,1.24*s,.94*s,1.21*s,c[2]);
    for(let j=0;j<7;j++){
      const a=j*2.4, d=.6+r()*.7;
      ball(x+Math.cos(a)*d*s,(3.36+r()*.92)*s,z+Math.sin(a)*d*s,.44*s,.42*s,.49*s,c[j%2+2]);
    }
  }
  for(const p of [[-12.9,18,.92,0],[12,18.18,.89,1],[-20.5,-3.9,.85,1],[23.72,-.89,.84,0],
    [-39.2,1.4,.85,1],[-70.94,14.9,1.03,0],[-55.1,-18.87,1.12,1],[-63.7,18.77,.82,1],
    [8.6,-19.41,.97,2],[65.15,17.74,.85,1],[28.5,16.16,.75,1],[35,-18.56,.77,0]])ipe(...p);
  function meadow(x,z,rx,rz,n,palette){
    for(let i=0;i<n;i++){
      const a=2.4*i,d=Math.sqrt(r()),u=x+Math.cos(a)*rx*d,v=z+Math.sin(a)*rz*d;
      const h=.08+r()*.15;
      ball(u,h*.35,v,h*1.85,h,h*1.1,leaves[i%4]);
      if(i%3!==1)ball(u,h*1.5,v,.122,.118,.122,palette[i%palette.length]);
    }
  }
  const daisies=['#ffffdd','#ffd76a','#ffdf7e','#fffceb'],roses=['#ed6947','#fba08a','#ffd290','#fff0be'];
  for(const [x,z,s,d,n] of [[-12.4,20.4,3.2,.83,18],[12.3,20.15,3,.75,16],[-3.9,21.7,1.4,.85,12],[3.9,21.7,1.4,.85,12],
    [-21.3,8.5,1.15,3.14,18],[22,10,1.9,4.2,22],[23,-8.2,1.8,4,21],[-39.6,18.2,2.66,.9,17],[-71.56,8,1.21,3.59,16],
    [-48.8,18.98,3.4,1.32,19],[25.2,18.72,3.3,.9,19],[56.36,17.97,4.3,.83,18]])meadow(x,z,s,d,n,r()>.5?roses:daisies);
  for(const s of [-1,1]){
    for(let j=0;j<3;j++){
      const x=s*2.53,z=16.75+j*2.51;
      cyl(x,.46,z,.1,.18,.97,'#33595b',8);
      cyl(x,1.05,z,.16,.16,.26,'#fff3bf',8);
      cyl(x,1.22,z,.125,.19,.1,'#305067',8);
    }
    for (let j=0;j<4;j++){
      const x=s*(3.3+j*.55);
      ball(x,.35,17.24,.52,.47,.57,leaves[j%3]);
      ball(x,.69,17.24,.39,.25,.38,leaves[2]);
      ball(x,.89,17.25,.13,.13,.13,roses[j]);
    }
    for(const z of [25.8,29.52]){
      const x=s*1.74;
      cyl(x,.66,z,.19,.2,.12,'#533d35',9);
      cyl(x,.81,z,.12,.14,.21,'#fff0a9',9);
      cyl(x,.97,z,.06,.185,.13,'#284056',9);
    }
    beam([s*1.75,.56,22],[s*1.75,.29,23.9],.078,'#e1bc85');
    beam([s*1.75,.29,23.9],[s*1.75,.56,25.8],.078,'#e1bc85');
  }
  // A small landing and mooring cleats, with a lifebuoy beside the handrail.
  for(let j=0;j<6;j++)box(2.96,-.049,28.35+j*.49,2.54,.20,.458,j%2?'#cd955e':'#b78050');
  for(const z of [28.36,30.8])cyl(4.18,-.69,z,.19,.21,2.16,'#805036',9);
  for(let i=0;i<12;i++){
    const a=i*Math.PI/6;
    box(-1.17+.42*Math.cos(a),.16,27.26+.42*Math.sin(a),.252,.168,.167,i%3?'#ff603c':'#fff6d8',-a+Math.PI*.5);
  }
}
