import * as T from '../../vendor/three/three.module.js';

// A depth-tested cutout shares the depth buffer with the building. Its base is
// the 35th row of the 36-pixel sprite. The small backward tilt gives the head
// and feet some separation when the camera is nearly overhead.
export function makeBodies(scene) {
  const shape=new T.PlaneGeometry(1,1);
  const pos=shape.getAttribute('position'),uv=shape.getAttribute('uv');
  for(let i=0;i<pos.count;i++){
    const vertical=(uv.getY(i)*36-1)/34;
    pos.setXYZ(i,pos.getX(i),1.76*vertical,-.56*vertical);
  }
  shape.computeBoundingSphere();
  const shadeGeometry=new T.CircleGeometry(1,16);
  shadeGeometry.rotateX(-Math.PI/2);
  const shadeMaterial=new T.MeshBasicMaterial({color:0x102033,opacity:.24,transparent:true,depthWrite:false});
  return canvas=>{
    const map=new T.CanvasTexture(canvas);
    map.encoding=T.sRGBEncoding;
    map.generateMipmaps=false;
    map.minFilter=T.LinearFilter;
    map.magFilter=T.NearestFilter;
    const material=new T.MeshBasicMaterial({map,alphaTest:.35,depthWrite:true,depthTest:true,toneMapped:false});
    const mesh=new T.Mesh(shape,material);
    const shade=new T.Mesh(shadeGeometry,shadeMaterial);
    shade.scale.set(.39,1,.27);
    scene.add(mesh,shade);
    return {
      repaint(){map.needsUpdate=true;},
      visible(value){mesh.visible=shade.visible=value;},
      dispose(){
        scene.remove(mesh,shade);
        material.dispose();
        map.dispose();
      },
      place(x,y,z,yaw,width,mirror){
        mesh.position.set(x,y+.015,z);
        mesh.rotation.y=yaw;
        mesh.scale.x=mirror?-width:width;
        shade.position.set(x,y+.008,z);
        shade.rotation.y=yaw;
      }
    };
  };
}
