import * as T from '../../vendor/three/three.module.js';
import {beacon} from './beacon.js';
import {gardens} from './gardens.js';
import {shoreline,kit,paint} from './objects.js';

export function landscape(scene,g) {
  const {box,cyl,cone,beam,ball,random:r,tree,shadow}=g;
  const home=[[-24,-14],[-22,-19],[-17,-21],[-11,-22],[2,-21],[10,-24],[17,-24],[25,-21],[32,-22],[48,-22],[53,-24],[64,-23],[68,-20],[71,-14],[70,-3],[72,6],[71,15],[67,20],[58,21],[47,23],[39,21],[28,22],[19,20],[13,22],[6,24],[-4,24],[-8,22],[-16,22],[-22,18],[-23,11],[-22,5],[-23,-3]];
  const west=[[-76,-14],[-73,-20],[-65,-22],[-54,-22],[-48,-23],[-41,-22],[-36,-19],[-35,-14],[-35,-8],[-36,-3],[-35,3],[-35,13],[-38,19],[-46,22],[-51,21],[-57,22],[-68,22],[-74,19],[-76,12],[-75,3],[-77,-6]];
  const coasts=[];
  function terrain(points,green) {
    coasts.push(points);
    shoreline(scene,points,-1.38,.42,'#6bc9bc','#48abc0',1.95);
    shoreline(scene,points,-1.09,.38,'#eacb94','#cb9561',1.34);
    shoreline(scene,points,-.36,.85,'#bf9066','#996d54',.58);
    shoreline(scene,points,0,.45,green,'#628a42');
  }
  terrain(west,'#88b85a');terrain(home,'#73b26d');
  function bush(x,z,s){
    shadow(x,z,1.05*s,.72*s);
    ball(x,.42*s,z,.95*s,.8*s,.75*s,'#488b50');
    ball(x-.3*s,.82*s,z,.69*s,.53*s,.61*s,r()<.45?'#9fc948':'#75b63d');
    if(r()<.4) for(let j=0;j<3;j++) ball(x+(.6-r())*s,1.24*s,z+(.5-r())*.68*s,.12*s,.13*s,.13*s,'#fff4a6');
  }
  function grove(x,z,k,dx,dz,s=1){
    for(let i=0;i<k;i++){
      const a=x+dx*i+(r()-.5)*1.3,b=z+dz*i+(r()-.5)*1.6;
      if(r()<.14) bush(a,b,.7+r()*.55);
      else tree(a,b,(.69+r()*.59)*s,r()<.5?1:0);
      if(i%2===0)bush(a+.9,b+.65,.45+r()*.57);
    }
  }
  grove(-72,-19,14,2.46,.02,1.2);
  grove(-73,-15,12,.04,2.62,1.08);
  grove(-69,19,12,2.57,.01,.85);
  grove(-38,-15,6,-.06,2.54,.86);
  grove(-38,6,5,-.26,2,.78);
  grove(-20,-16.9,17,2.52,-.17,1.05);
  grove(-21,-14,6,0,2.57,.81);
  grove(-20.6,6.2,5,.12,2.4,.82);
  grove(21.2,-16.6,6,.06,2.57,1.18);
  grove(25,-15,5,.19,2.71,.78);
  grove(25.2,6.2,6,-.12,2.11,.94);
  grove(29,-19.9,16,2.39,.02,.89);
  grove(68,-14,13,.03,2.48,.77);
  grove(33,19.6,14,2.37,-.04,.68);
  for(const [x,z,s] of [[-16,18,1],[-14,17.8,.8],[-5.9,17,.81],[6,16.9,.76],[14.3,17,1],[17.3,18,.68],[20.5,13,.7],[20.9,8,.95],[20.3,15.5,.75]]) tree(x,z,s);
  // Bridge. The handrails leave the whole pedestrian deck free.
  box(-37.8,.052,3,6,.105,3.12,'#d7ab66');
  box(-20,.094,3,4,.19,3.15,'#c8c6a6');
  for(const z of [1.4,4.6]){
    box(-29,-.34,z,15.3,.62,.39,'#754a32');
    box(-29,1.1,z,15.5,.18,.18,'#e1ae6f');
    box(-29,.63,z,15.3,.12,.12,'#b97b4e');
    for(let j=0;j<=7;j++) {
      box(-36.45+j*2.12,-.16,z,.32,2.74,.32,'#805637');
      box(-36.45+j*2.12,1.25,z,.4,.16,.4,'#ffe1a1');
    }
  }
  for(let i=0;i<33;i++)box(-36.4+i*.46,.14,3,.435,.22,3.24,i%3?'#b87f4b':'#d8a562');
  // Access road, paved footpath and lamps.
  box(23.05,.058,3,10.1,.12,3.56,'#c3d0cc');
  box(23.05,.10,3,10.08,.074,3.04,'#4f6874');
  for(let i=0;i<6;i++)box(19.3+i*1.55,.15,3,.85,.027,.08,'#fff3bd');
  for(const x of [-37,-21,21,26.4]) for(const z of [1,5]){
    cyl(x,1.38,z,.055,.12,2.64,'#294554',6);
    cyl(x,2.86,z,.23,.16,.43,'#feefab',6);
    cone(x,3.18,z,.37,.25,'#345461',6);
    bush(x+(x<0?-.2:.3),z+(z===5?.72:-.72),.72);
  }
  // Front garden, a shaded footpath and a little dock.
  box(0,.035,18.4,4,.079,7.2,'#dfe1c7');
  box(0,.046,19.55,22,.085,1.71,'#ded7b9');
  for(let i=-9;i<=9;i++)box(i*1.16,.096,19.55,.038,.012,1.59,'#b4bfa9');
  for (const x of [-9,9]){
    box(x,.31,16.72,5.68,.52,1.26,'#e8dcc0');
    box(x,.66,16.72,5.49,.61,1.13,'#3d7f45');
    for(let i=0;i<11;i++)ball(x-2.45+i*.5,1+r()*.26,16.72,.48,.31,.5,i%2?'#87b94c':'#74a83b');
    for(let i=0;i<10;i++)ball(x-2.25+i*.5,1.42,16.71,.15,.17,.16,i%3?'#fff1a3':'#fb8258');
    for(const a of [-1,1]){ box(x+a*.95,.32,20.92,.16,.62,.74,'#3c5863'); box(x+a*.95,.82,21.23,.16,1.08,.12,'#3c5863'); }
    for(let i=0;i<3;i++)box(x,.66,20.57+i*.24,2.82,.11,.21,'#c08047');
    box(x,1.11,21.26,2.86,.4,.11,'#b67b44');
  }
  for(let j=0;j<15;j++)box(0,-.04,22+j*.54,3.25,.21,.505,j%2?'#b7794e':'#c28e5d');
  for(const x of [-1.74,1.74])for(const z of [22,25.8,29.52])cyl(x,-.74,z,.18,.19,2.8,'#825131',8);
  for (const [x,z,n] of [[-69,23,7],[-74,-23,5],[-23,-20,4],[-23,16,5],[22,-24,8],[38,22,3],[71,18,5],[69,-21,6],[-35,-20,6]]){
    for(let j=0;j<n;j++){
      const s=.46+r()*1.1;
      ball(x+(r()-.5)*6,-1.39,z+(r()-.5)*4,s*1.3,s*.92,s,['#69858b','#899797','#55727b'][j%3]);
    }
  }
  // Low, tree-covered islets around the channel.
  function islet(x,z,s,n){
    const p=Array.from({length:11},(_,i)=>[x+Math.cos(i*.571)*s*(.83+r()*.32),z+Math.sin(i*.571)*s*(.44+r()*.25)]);
    terrain(p,'#77ad60');
    for(let i=0;i<n;i++)tree(x+(r()-.5)*1.32*s,z+(r()-.5)*.59*s,.55+r()*.74,i%2);
  }
  islet(-64,39,7,6);islet(60,-40,8,7);islet(-30,-43,6.8,0);islet(46,46,5,4);
  islet(-91,-18,4.2,3);islet(92,4,5,4);
  beacon(g,-30,-43);
  tree(-34,-43.46,.71,1);tree(-26.38,-43.28,.63,1);
  for(const [x,z,n] of [[-64,39,5],[60,-40,6],[46,46,4],[-30,-43,6],[-91,-18,3],[92,4,3]]) {
    for(let j=0;j<n;j++){
      const angle=j*2.4+.6,a=x+(n+.25)*Math.cos(angle),b=z+n*.53*Math.sin(angle);
      if(j%2) bush(a,b,.49+r()*.32);
      else ball(a,.15,b,.41+r()*.71,.34+r()*.43,.44+r()*.49,'#8c958c');
    }
  }
  gardens(g);
  return coasts;
}

export function sailboat(scene,x,z,scale,angle) {
  const obj=new T.Group(), g=kit(obj);
  const {box,cyl,beam}=g;
  cyl(0,.24,0,.99,.75,.7,'#fff4cf',8);
  box(0,.58,0,1.33,.17,2.46,'#b96c3e');
  box(0,.28,0,1.3,.49,2.76,'#f7f4cf');
  box(0,.11,0,1.3,.16,2.79,'#d14639');
  beam([0,.5,0],[0,5,0],.085,'#6c4735');
  for(const [verts,c] of [[[0,4.9,0,0,1.32,0,0,1.32,1.95],'#fff5db'],[[0,4.5,-.11,0,1.22,-.11,0,1.22,-1.45],'#ffab54']]) {
    const geom=new T.BufferGeometry();geom.setAttribute('position',new T.Float32BufferAttribute(verts,3));geom.computeVertexNormals();
    obj.add(new T.Mesh(geom,new T.MeshBasicMaterial({color:paint(c),side:T.DoubleSide})));
  }
  g.flush(false);scene.add(obj);obj.position.set(x,-1.59,z);obj.scale.setScalar(scale);obj.rotation.y=angle;
  return t=>{obj.rotation.z=.05*Math.sin(t*1.2+z);obj.position.y=-1.57+.088*Math.sin(t*1.4+x);};
}

export function drone(scene,x,z,i){
  const drone=new T.Group();scene.add(drone);
  const g=kit(drone);
  const {box,beam,cyl}=g;
  const props=[];
  for(const a of [-1,1])for(const b of [-1,1]){
    beam([0,0,0],[a*1.26,.08,b*1.03],.17,'#344451');
    cyl(a*1.26,.14,b*1.03,.19,.17,.4,'#263544',10);
    cyl(a*1.26,.36,b*1.03,.125,.125,.1,b<0?'#02edc1':'#ff7452',10);
    const rotor=new T.Mesh(new T.BoxGeometry(1.46,.035,.095),new T.MeshBasicMaterial({color:paint('#172d42')}));
    rotor.position.set(a*1.26,.418,b*1.03);drone.add(rotor);props.push(rotor);
    const disc=new T.Mesh(new T.CircleGeometry(.73,20),new T.MeshBasicMaterial({color:paint('#c1eff2'),transparent:true,opacity:.25,side:T.DoubleSide,depthWrite:false}));
    disc.rotation.x=Math.PI/2;disc.position.copy(rotor.position);drone.add(disc);
    beam([a*.41,0,b*.31],[a*.58,-.65,b*.41],.075,'#26374a');
  }
  for(const a of [-1,1])box(a*.58,-.66,0,.087,.09,1.48,'#182f40');
  box(0,.05,0,1,.52,1.32,'#f2f8fa');box(0,.32,0,.73,.14,1.05,'#e0f1f7');
  box(0,.41,0,.52,.07,.48,'#16bfc8');box(0,-.27,.51,.48,.36,.48,'#102335');
  cyl(0,-.27,.78,.13,.16,.13,'#7df4ff',12,0,Math.PI/2);
  g.flush(false);
  const sh=new T.Mesh(new T.CircleGeometry(1,24),new T.MeshBasicMaterial({color:paint('#102235'),transparent:true,opacity:.27,depthWrite:false}));
  sh.rotation.x=-Math.PI/2;sh.scale.set(1.69,1.26,1);scene.add(sh);
  return t=>{
    const phase=t*(.47+i*.052)+i*2.42;
    const fly=.5+.5*Math.sin(phase*.54);
    const px=x+Math.cos(phase)*fly*3.65;
    const pz=z+Math.sin(phase)*fly*2.57;
    const h=1+fly*4.8+.15*Math.sin(phase*3);
    drone.position.set(px,h,pz); drone.rotation.set(.057*Math.cos(phase),phase*.5,.082*Math.sin(phase));
    sh.position.set(px+.28*h,.255,pz+.1*h);
    props.forEach((prop,j)=>prop.rotation.y=t*(j%2?24:-24)+j);
  };
}
