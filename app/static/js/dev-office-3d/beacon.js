// A tapered masonry tower with an open gallery and a faceted lantern.
export function beacon(g,x,z) {
  const {box,cyl,ball,beam,shadow} = g;
  const pi = Math.PI;
  const chalk = '#fff7df', coral = '#e85642', navy = '#163853';
  const brass = '#f6ac38', slate = '#46637a', stone = '#afb9b4';
  const ring = (y,top,bottom,height,color,n=16) =>
    cyl(x,y,z,top,bottom,height,color,n,pi/n);
  const radial = (r,y,a) => [x+Math.sin(a)*r,y,z+Math.cos(a)*r];
  const disk = (r,y,a,size,depth,color) =>
    cyl(...radial(r,y,a),size,size,depth,color,12,a,pi/2);

  shadow(x+.12,z+.04,1.93,1.62);
  ring(.106,1.64,1.78,.212,'#858f8b');
  ring(.259,1.55,1.65,.094,'#e3d6ba');
  ring(.398,1.32,1.42,.184,slate);
  const radius = y => 1.32-(y-.49)*.108;
  const levels = [.49,1.98,2.91,3.97,4.87,5.09];
  for (let i=1;i<levels.length;i++) {
    const low = levels[i-1], high = levels[i];
    ring((low+high)/2,radius(high),radius(low),high-low,i%2 ? chalk : coral);
  }

  // Recessed blue door, sandstone arch and a brass-rimmed round window.
  box(x,.114,z+1.73,1.13,.228,.46,stone);
  box(x,.238,z+1.51,1.02,.22,.46,'#efe4cb');
  box(x,.91,z+1.232,.87,1.1,.24,slate);
  disk(1.232,1.45,0,.435,.24,slate);
  box(x,.911,z+1.346,.687,1.08,.09,navy);
  disk(1.343,1.446,0,.346,.1,navy);
  disk(1.409,1.411,0,.18,.06,brass);
  disk(1.446,1.411,0,.116,.045,'#8fe1ec');
  ball(x+.21,.89,z+1.417,.061,.061,.061,brass);
  for (const [a,y] of [[pi/2,1.39],[-pi/2,1.39],[0,3.4],[pi,3.4],[pi/2,4.44],[-pi/2,4.44]]) {
    const r = radius(y);
    disk(r,y,a,.255,.115,y>4 ? chalk : slate);
    disk(r+.065,y,a,.194,.082,navy);
    disk(r+.11,y,a,.119,.046,'#78bed1');
  }

  // A continuous handrail follows the perimeter of the gallery.
  ring(5.19,1.22,.825,.25,slate);
  ring(5.36,1.39,1.35,.16,navy);
  ring(5.476,1.37,1.39,.072,chalk);
  for (let i=0;i<12;i++) {
    const a = (i+.5)*pi/6, b = a+pi/6;
    cyl(...radial(1.289,5.815,a),.036,.041,.65,navy,6);
    beam(radial(1.289,6.14,a),radial(1.289,6.14,b),.071,navy);
    beam(radial(1.289,5.8,a),radial(1.289,5.8,b),.04,slate);
  }

  // Nested warm bands suggest a lit Fresnel lens without a light or glow mesh.
  ring(5.635,.916,.956,.28,coral,8);
  ring(5.81,.921,.949,.12,navy,8);
  ring(6.306,.792,.792,.945,'#ffb032',8);
  ring(6.318,.8,.8,.638,'#ffdb50',8);
  ring(6.324,.806,.806,.346,'#fff7ae',8);
  for (let i=0;i<8;i++) {
    const a = (i+.5)*pi/4;
    cyl(...radial(.798,6.305,a),.05,.057,.97,navy,6);
  }
  ring(6.817,.936,.92,.109,brass,8);
  ring(6.926,1.085,1.048,.137,navy,12);
  ring(7.209,.47,1.075,.444,'#214769',12);
  ring(7.507,.193,.47,.157,navy,12);
  ring(7.676,.073,.093,.22,brass,8);
  ball(x,7.818,z,.155,.157,.155,brass);

  for (const [u,v,r,h,c] of [
    [-2.31,.25,.72,.57,'#758c91'],[-1.97,1.03,.48,.34,stone],
    [-2.82,.97,.28,.23,'#939f9a'],[-1.37,-1.15,.58,.45,'#778989'],
    [1.69,-.92,.56,.54,'#96a7a4'],[2.51,-.69,.6,.39,'#687e83'],
    [1.53,1.19,.39,.26,stone],[2.64,.78,.28,.23,'#77888f'],
  ]) ball(x+u,.85*h,z+v,r,h,.89*r,c);

  for (const [u,v,s] of [[-2.38,-.8,.94],[2.13,.44,1],[-1.28,1.42,.62]]) {
    ball(x+u,.36*s,z+v,.58*s,.45*s,.51*s,'#26765c');
    ball(x+u-.24*s,.48*s,z+v+.05,.37*s,.41*s,.41*s,'#5fa04f');
    ball(x+u+.15*s,.64*s,z+v,.41*s,.33*s,.38*s,'#93bc51');
    ball(x+u+.19*s,.75*s,z+v+.23*s,.1*s,.1*s,.092*s,'#ffdc67');
  }
}
