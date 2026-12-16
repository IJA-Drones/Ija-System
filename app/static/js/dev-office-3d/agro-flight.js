import * as T from '../../vendor/three/three.module.js';
import {kit,paint} from './objects.js';

// Farm-local coordinates. Both straight legs cross the three beds. The round
// ends keep the nose tangent to the path and carry no new mist.
const radius=2.12, left=-62.38, right=-36.13, middle=10.79;
const leg=right-left, bend=Math.PI*radius, lap=2*(leg+bend);
const clamp=v=>Math.min(1,Math.max(0,v));
const smooth=v=>{const u=clamp(v);return u*u*(3-2*u);};
const beds=[[-64.7,-52.98,1.49],[-51.4,-45.28,.93],[-44.45,-33.77,1.08]];
function canopy(x){
  for(const [a,b,h] of beds)if(x>=a&&x<=b)return h;
  return .17;
}
function path(t,p){
  const s=((t*2.84+lap*.5+6.22)%lap+lap)%lap;
  const sign=s<leg+bend?1:-1;
  const d=sign===1?s:s-leg-bend;
  const angle=Math.max(0,(d-leg)/radius);
  p.x=d<=leg?(sign>0?left+d:right-d):(sign>0?right:left)+sign*radius*Math.sin(angle);
  p.z=middle-sign*radius*Math.cos(angle);
  p.y=4.55+.074*Math.sin(2.25*t)+.05*Math.cos(t*1.34)+.33*Math.sin(angle);
  p.dx=sign*Math.cos(angle);p.dz=sign*Math.sin(angle);
  p.turn=Math.sin(angle);
  p.flow=smooth(d/.62)*smooth((leg-d)/.55);
  if(p.flow){
    let cover=0;
    for(const [a,b] of beds)cover=Math.max(cover,smooth((p.x-a)/.32)*smooth((b-p.x)/.32));
    p.flow*=cover;
  }
  return p;
}

function aircraft(parent){
  const craft=new T.Group();parent.add(craft);
  const g=kit(craft),{box,cyl,beam}=g;
  const ink='#172d36',graphite='#34424c',mint='#81be2c',lime='#bef34c',white='#f3f6e9',gold='#ffc74c';
  const rotors=[];
  const discGeometry=new T.CircleGeometry(1.01,32);
  const discMaterial=new T.MeshBasicMaterial({color:paint('#ddecf5'),opacity:.22,transparent:true,depthWrite:false,side:T.DoubleSide});
  const rotorGeometry=new T.BoxGeometry(2.02,.028,.112);
  const rotorMaterial=new T.MeshBasicMaterial({color:paint('#1c3443'),opacity:.83,transparent:true,depthWrite:false});
  for(const a of [-1,1]) {
    for(const b of [-1,1]){
      const x=1.53*a,z=1.22*b;
      beam([.28*a,.04,.27*b],[x,.14,z],.158,ink);
      beam([.45*a,.12,.35*b],[.75*a,.14,.61*b],.175,mint);
      cyl(x,.18,z,.198,.17,.29,graphite,10);
      cyl(x,.35,z,.15,.15,.087,b===1?'#7af4cb':'#ff6d43',10);
      const disc=new T.Mesh(discGeometry,discMaterial);
      disc.rotation.x=Math.PI/2;disc.position.set(x,.415,z);craft.add(disc);
      const rotor=new T.Mesh(rotorGeometry,rotorMaterial);
      rotor.position.set(x,.44,z);craft.add(rotor);rotors.push(rotor);
      cyl(x,.49,z,.103,.125,.108,ink,10);
      beam([a*.43,-.05,b*.46],[a*.68,-.92,b*.54],.073,ink);
    }
    box(a*.68,-.92,0,.094,.09,1.57,ink);
    beam([a*.68,-.92,.77],[a*.68,-.8,.94],.09,graphite);
    beam([a*.45,-.29,-.28],[a*.97,-.68,-.38],.083,graphite);
    cyl(a*.97,-.734,-.38,.103,.13,.154,gold,8);
    cyl(a*.97,-.83,-.38,.083,.105,.076,ink,8);
  }
  // Contrasting flight shell, fill cap and faceted pale reservoir.
  cyl(0,-.315,0,.64,.44,.69,white,8,Math.PI/8);
  cyl(0,-.646,0,.445,.38,.094,'#91b6b7',8,Math.PI/8);
  box(0,.04,0,1.32,.27,1.42,ink);
  box(0,.26,.08,1.19,.29,1.29,white);
  box(0,.43,.14,.87,.13,.93,lime);
  box(0,.31,.738,.83,.18,.088,mint);
  box(0,.17,.802,.41,.14,.12,'#182b37');
  box(0,.18,.87,.23,.061,.021,'#99f6f1');
  cyl(0,.57,-.08,.19,.19,.14,ink,10);
  cyl(0,.65,-.08,.153,.153,.045,gold,10);
  g.flush(false);
  return (t,p)=>{
    craft.position.set(p.x,p.y,p.z);
    craft.rotation.set(.051+.009*Math.sin(t*2.25),Math.atan2(p.dx,p.dz),-.135*p.turn+.014*Math.cos(t*2.4),'YXZ');
    rotors.forEach((r,i)=>r.rotation.y=(i===0||i===3?1:-1)*t*27.4+i*1.76);
  };
}

// Positions are evaluated at each droplet's birth time, so a plume stays over
// the plants when the drone moves, and freezes with the rest of the miniature.
function mist(parent) {
  const count=520,geometry=new T.BufferGeometry();
  const positions=new Float32Array(count*3),shape=new Float32Array(count*3);
  const attr=(name,data)=>{
    const a=new T.BufferAttribute(data,3);a.setUsage(T.DynamicDrawUsage);geometry.setAttribute(name,a);return a;
  };
  const points=attr('position',positions),fade=attr('mist',shape);
  const material=new T.ShaderMaterial({
    uniforms:{pixels:{value:1}},
    vertexShader:`attribute vec3 mist; uniform float pixels; varying float alpha;varying float bright;
      void main(){
        vec4 p = modelViewMatrix * vec4(position,1.);
        gl_Position=projectionMatrix*p;
        gl_PointSize=clamp(mist.x*pixels,1.,96.);
        alpha=mist.y;bright=mist.z;
      }`,
    fragmentShader:`varying float alpha;varying float bright;
      void main(){
        vec2 q=gl_PointCoord*2.-1.;
        float falloff=max(0.,1.-dot(q,q));
        gl_FragColor=vec4(mix(vec3(.78,.946,.995),vec3(1.),bright),alpha*falloff*falloff);
      }`,
    transparent:true,depthWrite:false,depthTest:true
  });
  const cloud=new T.Points(geometry,material),viewport=new T.Vector2();
  cloud.frustumCulled=false;cloud.renderOrder=3;
  cloud.onBeforeRender=(renderer,scene,camera)=>{
    material.uniforms.pixels.value=renderer.getDrawingBufferSize(viewport).y/(camera.top-camera.bottom);
  };
  parent.add(cloud);
  let seed=49251;
  const rnd=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
  const drops=Array.from({length:count},(_,i)=>({
    side:i%2===0?1:-1,life:.52+rnd()*.32,phase:rnd(),size:.68+.63*rnd(),
    across:rnd()+rnd()-1,along:rnd()+rnd()-1,spark:i%5<2
  }));
  const p={};
  return t=>{
    for(let i=0;i<count;i++){
      const j=i*3,d=drops[i],age=(t/d.life+d.phase)%1;
      path(t-age*d.life,p);
      if(!p.flow){shape[j+1]=0;continue;}
      const cross=d.side*(.97+.32*age)+d.across*(.06+age*1.27);
      const along=-.36+.32*age+d.along*(.12+age*.95);
      const x=p.x+p.dz*cross+p.dx*along;
      const z=p.z-p.dx*cross+p.dz*along;
      const start=p.y-.84;
      positions[j]=x;
      positions[j+1]=start-(start-canopy(x)+.07)*(.67*age+.33*age*age);
      positions[j+2]=z;
      shape[j]=(d.spark?.098+age*.071:.23+.96*age)*d.size;
      shape[j+1]=p.flow*(d.spark?.8:.105)*(1.-smooth((age-.66)/.34));
      shape[j+2]=d.spark?1:.14;
    }
    fade.needsUpdate=points.needsUpdate=true;
  };
}

export function agroFlight(parent){
  const fly=aircraft(parent),spray=mist(parent),p={};
  const shadow=new T.Mesh(new T.CircleGeometry(1,24),new T.MeshBasicMaterial({
    color:paint('#17312d'),transparent:true,opacity:.24,depthWrite:false
  }));
  shadow.rotation.x=-Math.PI/2;shadow.scale.set(1.41,1.8,1);parent.add(shadow);
  return t=>{
    path(t,p);fly(t,p);spray(t);
    const x=p.x+.87;
    shadow.position.set(x,canopy(x)+.11,p.z-.45);
    shadow.material.opacity=canopy(x)<.5?.08:.24;
  };
}
