// Keep type in screen pixels while its anchor follows the 3D view.
const bays=[
 ['Relatórios','Ordens de serviço','Agenda','Operações','Controle de voo'],
 ['Clientes','Administração','Documentos','Manutenção','Frota'],
 ['Tecnologia','Suporte','Treinamentos','Equipe','Estoque'],
 ['Vigilância','LarvaScan','Relatos de saúde','Contratos','Contas'],
 ['Denúncias','Portal do cidadão','Comprovantes','Caixa e bancos','Financeiro']
];
const short={
 'Ordens de serviço':'Ordens','Controle de voo':'Voos','Administração':'Admin.',
 'Documentos':'Docs.','Tecnologia':'TI','Treinamentos':'Treinam.',
 'Relatos de saúde':'Saúde','Portal do cidadão':'Portal','Comprovantes':'Comprov.','Caixa e bancos':'Caixa'
};
const landmarks=[
 ['Celeiro',-58,10.9,-8],['Dodge Ram',-47.25,3.88,-13.1],['Silo',-66.5,8.7,-9.4],
 ['Lavouras',-53.3,.6,16.2],['Máquinas agrícolas',-45,3.5,-2.4],
 ['Torre de controle',33,10.6,-11.3],['Hangar',46.5,7.8,-12.4],
 ['Recarga solar',59.23,4.1,-12.4],['Pista de voo',40.8,.25,15.9],
 ['Helipontos',49.4,.35,6.6],['Hall de entrada',0,.45,16.5],
 ['Ponte',-29,1.22,3],['Píer',0,.4,27.5],['Farol',-30,9.2,-43]
];
const clamp01=v=>Math.max(0,Math.min(v,1));
export function placeNames(root){
  const items=[];
  const layer=document.createElement('div');layer.className='place-names';
  root.prepend(layer);
  const measure=document.createElement('canvas').getContext('2d');
  const cache=new Map();
  function widthOf(t){
    if(!cache.has(t)){measure.font='500 20px Poppins, sans-serif';cache.set(t,measure.measureText(t).width/20);}
    return cache.get(t);
  }
  document.fonts.ready.then(()=>cache.clear());
  function add(t,x,y,z,span=0){
    const node=document.createElement('span');
    node.textContent=t;node.className=span?'inscription':'landmark';
    node.setAttribute('aria-label',t);
    layer.append(node);items.push({t,x,y,z,span,node});
  }
  bays.forEach((row,i)=>row.forEach((t,j)=>add(t,[-15.95,-10.05,-4.15,5.6,14.4][j],.41,[-8,-2.5,3,8.5,14][i],j<3?5.9:8.8)));
  for(const p of landmarks)add(...p);
  return (project,unit,zoom,width,height,blocked)=>{
    const [ax,ay]=project(0,0,0),[bx,by]=project(1,0,0);
    let angle=Math.atan2(by-ay,bx-ax);
    if(angle>Math.PI/2)angle-=Math.PI;
    if(angle< -Math.PI/2)angle+=Math.PI;
    const scale=Math.hypot(by-ay,bx-ax);
    const fade=clamp01((zoom-1.14)/.42);
    const onFloor=Math.abs(angle)<.58;
    for(const {t,node,x,y,z,span} of items) {
      const [cx,cy]=project(x,y,span?z-.27:z);
      const alpha=fade*(span?clamp01((unit-3.8)/3.5):1);
      if(alpha<.03||cx<0||cx>width||cy<68||cy>height-69){
        node.hidden=true;continue;
      }
      const size=span?Math.min(11.3,Math.max(9,unit*.61)):Math.min(11,Math.max(9,unit*.59));
      const tilt=span&&onFloor?angle:0;
      const available=span*scale*.91;
      const label=span&&widthOf(t)*size>available&&short[t]?short[t]:t;
      const fw=widthOf(label)*size+(span?6:11);
      const fh=size+ (span&&onFloor?1:5);
      const w=(fw*Math.cos(tilt)+fh*Math.abs(Math.sin(tilt)))/2;
      const h=(fh*Math.cos(tilt)+fw*Math.abs(Math.sin(tilt)))/2;
      const left=cx-w,right=cx+w,top=cy-h,bottom=cy+h;
      const obstructed=left<6||right>width-6||top<57||bottom>height-(width<671?104:59)
        ||blocked.some(([l,r,u,d])=>left<r+2&&right>l-2&&top<d+1&&bottom>u-1);
      if(obstructed){node.hidden=true;continue;}
      node.hidden=false;
      if(node.textContent!==label)node.textContent=label;
      node.classList.toggle('crosswise',!!span&&(!onFloor||unit<14));
      node.style.fontSize=size+'px';
      node.style.opacity=alpha;
      node.style.transform='translate3d('+cx+'px,'+cy+'px,0) translate(-50%,-50%) rotate('+tilt+'rad)';
      blocked.push([left,right,top,bottom]);
    }
  };
}
