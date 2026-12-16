import * as T from '../../vendor/three/three.module.js';

// Bake the distance to the visible beaches once, in the terrain's own coordinates.
// A single texture lookup then shades all the shallows, including the little islands.
function coastField(contours) {
  const w=1152,h=768,k=4, canvas=document.createElement('canvas');
  canvas.width=w; canvas.height=h;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  ctx.setTransform(k,0,0,k,w/2,h/2);
  for(const loop of contours){
    ctx.beginPath();
    for(const [x,z] of loop)ctx.lineTo(x,z);
    ctx.closePath();ctx.fill();
  }
  const pixels=ctx.getImageData(0,0,w,h).data;
  const d=new Float32Array(w*h),diag=Math.SQRT2;
  for(let i=0;i<d.length;i++)d[i]=pixels[i*4+3]>127?0:200;
  for(let z=1;z<h;z++)for(let x=1,i=z*w+1;x<w-1;x++,i++)
    d[i]=Math.min(d[i],d[i-1]+1,d[i-w]+1,d[i-w+1]+diag,d[i-w-1]+diag);
  for(let z=h-2;z>=0;z--)for(let x=w-2,i=z*w+x;x>0;x--,i--)
    d[i]=Math.min(d[i],d[i+1]+1,d[i+w]+1,d[i+w-1]+diag,d[i+w+1]+diag);
  for(let i=0;i<d.length;i++)pixels[4*i]=Math.min(255,Math.round(255*Math.sqrt(d[i]/(k*36))));
  const tex=new T.DataTexture(new Uint8Array(pixels.buffer),w,h,T.RGBAFormat);
  tex.minFilter=tex.magFilter=T.LinearFilter;tex.needsUpdate=true;
  return tex;
}
export function ocean(scene,contours) {
  const shader=new T.ShaderMaterial({
    uniforms:{clock:{value:0}, coast:{value:coastField(contours)}},
    vertexShader:`varying vec3 p;
      void main(){p=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}`,
    fragmentShader:`varying vec3 p;
    uniform float clock;
    uniform sampler2D coast;
    float hash(vec2 u){
      vec3 p3=fract(vec3(u.xyx)*vec3(.1031,.1030,.0973));
      p3+=dot(p3,p3.yzx+33.33);
      return fract((p3.x+p3.y)*p3.z);
    }
    float glints(vec2 p, float t) {
      vec2 id=floor(p);
      float a=hash(id);
      vec2 q=fract(p)-.5;
      q.y+=.25*sin(t*.7+a*29.);
      q.x+=.07*sin(t+a*88.);
      float d=abs(q.y)+.21*abs(q.x);
      return (1.-smoothstep(.02,.086,d))*smoothstep(.58,.9,a)*pow(.5+.5*cos(t+a*45.),3.);
    }
    void main(){
      vec2 v=p.xz;
      float t=clock*.73;
      float sampleD=texture2D(coast,v/vec2(288.,192.)+.5).r;
      float dist=36.*sampleD*sampleD;
      float swell=sin(v.x*.51+v.y*.13-t*.65)+.49*sin(v.y*.79+v.x*.35+t*.82);
      float ripples=sin(v.y*2.25+cos(v.x*1.11+t)+sin(.49*v.x-.68*t)-.37*t);
      float r=max(0.,dist-1.25+.34*swell+.16*ripples);
      float band=sin(v.x*.18+v.y*.23+.55*sin(v.y*.31+t*.15)+sin(v.x*.31-.22*t));
      vec3 color=mix(vec3(.19,.79,.78),vec3(.025,.525,.629),smoothstep(.1,6.8,r));
      color=mix(color,vec3(.024,.305,.454),smoothstep(2.,13.5,r+1.05*band));
      color=mix(color,vec3(.017,.136,.26),smoothstep(9.,30.,r+1.4*band));
      color+=vec3(.014,.041,.034)*(.5+.5*band);
      float caustic=sin(v.x*2.6+t*.39+swell)+ripples+cos(v.y*2.8+v.x*.9-t*.4);
      color+=vec3(.053,.099,.087)*smoothstep(1.68,2.6,caustic)*(1.-smoothstep(3.,10.,r));
      float pulse=abs(fract(.31*r+.16*t+.05*swell)-.5);
      float foam=(1.-smoothstep(.014,.073,pulse))*(1.-smoothstep(.2,5.,r));
      color+=vec3(.22,.26,.22)*foam*(.53+.46*sin(v.x*.86+v.y*.52+t));
      color+=vec3(.15,.19,.15)*(1.-smoothstep(.0,.49,r));
      float shine=glints(vec2(v.x*.32,v.y*1.21)+.14*swell,t*1.3);
      shine+=.74*glints(vec2(v.x*.61+1.9,v.y*1.67)+.06*ripples,t*1.67);
      color+=vec3(.4,.44,.4)*shine;
      gl_FragColor=vec4(color,1.);
    }`
  });
  const plane=new T.Mesh(new T.PlaneGeometry(1200,1200),shader);
  plane.rotation.x=-Math.PI/2;plane.position.y=-1.6;scene.add(plane);
  return t=>shader.uniforms.clock.value=t;
}
