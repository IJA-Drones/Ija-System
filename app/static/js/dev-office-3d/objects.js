import * as T from '../../vendor/three/three.module.js';

const up = new T.Vector3(0,1,0);
export const paint = hex => new T.Color(hex).convertSRGBToLinear();
const geos = new Map();
function geo(key, make) {
  if (!geos.has(key)) {
    let item = make();
    if (item.index) item = item.toNonIndexed();
    item.computeVertexNormals();
    geos.set(key,item);
  }
  return geos.get(key);
}
export function kit(scene,seed=121) {
  const random = () => (seed = (Math.imul(seed,1664525)+1013904223)>>>0) / 4294967296;
  const batches = new Map(), point = new T.Object3D();
  const cube=geo('B',()=>new T.BoxGeometry());
  const sphere=geo('P',()=>new T.IcosahedronGeometry(1,0));
  const shadeGeo=geo('S',()=>new T.CircleGeometry(1,14).rotateX(-Math.PI/2));
  function place(geometry,x,y,z,w,h,d,c,ry=0,rx=0,rz=0,q=null) {
    if (!batches.has(geometry)) batches.set(geometry, []);
    if (q) point.quaternion.copy(q); else point.rotation.set(rx,ry,rz,'YXZ');
    point.position.set(x,y,z);
    point.scale.set(w,h,d);
    point.updateMatrix();
    batches.get(geometry).push([point.matrix.clone(),paint(c)]);
  }
  const box=(x,y,z,w,h,d,c,ry,rx,rz)=>place(cube,x,y,z,w,h,d,c,ry,rx,rz);
  function cyl(x,y,z,r1,r2,h,c,n=12,ry,rx,rz){
    const r=Math.max(r1,r2),a=r1/r,b=r2/r;
    if (!r) return;
    place(geo('C'+[a,b,n].join(':'),()=>new T.CylinderGeometry(a,b,1,n)),x,y,z,r,h,r,c,ry,rx,rz);
  }
  const cone=(x,y,z,r,h,c,n=8)=>cyl(x,y,z,0,r,h,c,n);
  const ball=(x,y,z,rx,ry,rz,c)=>place(sphere,x,y,z,rx,ry,rz,c,random()*Math.PI);
  function beam(a,b,w,c) {
    const v = new T.Vector3().fromArray(b).sub(new T.Vector3().fromArray(a));
    const length=v.length();
    if (length<.001) return;
    const q = new T.Quaternion().setFromUnitVectors(up,v.normalize());
    place(cube,(a[0]+b[0])/2,(a[1]+b[1])/2,(a[2]+b[2])/2,w,length,w,c,0,0,0,q);
  }
  function shadow(x,z,rx,rz){place(shadeGeo,x,.016,z,rx,1,rz,'#152e37');}
  function tree(x,z,s=1,type=0) {
    const mix=()=>random()-.5;
    const tones = [['#1c755c','#449758','#76bc56'],['#337b48','#77ae47','#a8d554'],
                   ['#29796c','#50a362','#7ec451'],['#21735c','#4e9860','#87bd53']];
    const [lo,med,hi]=tones[Math.floor(random()*tones.length)];
    shadow(x+.24*s,z+.1*s,1.37*s,.97*s);
    cyl(x,.81*s,z,.15*s,.24*s,1.66*s,'#7f5239',7);
    if(type===1) {
      const k=random()>.5;
      for(let i=0;i<3;i++) cyl(x,(1.88+i*.86)*s,z,.07*s,(1.31-.26*i)*s,2.1*s,
        (k?['#16584f','#207963','#37976b']:['#185e58','#257866','#4aa26a'])[i],7,i*.42);
    } else {
      ball(x,2.36*s,z,1.54*s,1.45*s,1.43*s,lo);
      ball(x-.5*s,2.91*s,z+.21*s,1.18*s,1.18*s,1.08*s,med);
      ball(x+.61*s,2.77*s,z-.31*s,1.15*s,1.13*s,1.14*s,med);
      ball(x+mix()*.6*s,3.56*s,z+mix()*.65*s,1.12*s,.97*s,1.07*s,hi);
    }
  }
  function flush(shadows=true) {
    const mat=new T.MeshLambertMaterial();
    const smat=new T.MeshBasicMaterial({transparent:true,opacity:.2,depthWrite:false});
    for (const [geometry,items] of batches) {
      const shade=geometry===shadeGeo;
      const mesh = new T.InstancedMesh(geometry, shade?smat:mat, items.length);
      items.forEach(([m,c],i)=>{mesh.setMatrixAt(i,m);mesh.setColorAt(i,c)});
      mesh.frustumCulled=false;
      mesh.receiveShadow=!shade;
      mesh.castShadow=!shade&&shadows;
      scene.add(mesh);
    }
    batches.clear();
  }
  return {box,ball,cyl,cone,beam,tree,shadow,flush,random};
}

export function shoreline(scene, contour, y, thickness, base, edge, outset=0) {
  const xs=contour.map(p=>p[0]), zs=contour.map(p=>p[1]);
  const cx=(Math.min(...xs)+Math.max(...xs))*.5, cz=(Math.min(...zs)+Math.max(...zs))*.5;
  const shape=new T.Shape();
  contour.forEach(([x,z],i)=>{
    const a=Math.atan2(z-cz,x-cx);
    shape[i?'lineTo':'moveTo'](x+outset*Math.cos(a),-z-outset*Math.sin(a));
  });
  shape.closePath();
  const geom=new T.ExtrudeGeometry(shape,{depth:thickness,bevelEnabled:false});
  geom.rotateX(-Math.PI/2);
  const mesh=new T.Mesh(geom,[base,edge].map(c=>new T.MeshLambertMaterial({color:paint(c)})));
  mesh.position.y=y-thickness;
  mesh.receiveShadow=true;
  scene.add(mesh);
}
