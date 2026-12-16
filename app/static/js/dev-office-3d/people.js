import {liveWalkers,floorAt} from './walking.js';
import {makeBodies} from './bodies.js';
import {drawGuest,salutePose} from '../dev-presence-avatars.js';
import {presenceNames} from '../dev-presence-names.js';

const by=id=>document.getElementById(id);
function portrait(canvas,p,frame,now) {
  const ctx=canvas.getContext('2d');ctx.clearRect(0,0,32,36);
  drawGuest(ctx,p.id,'online',now.walking?frame%8:Math.floor(frame/2)%8,
    now.walking?'walk':now.activity,p.profile,p.appearance,now.walking?null:salutePose(p.appearance,'online',frame));
}
export function makePeople(select,scene) {
  const walkers=liveWalkers();
  const roster=new Map();
  const body=makeBodies(scene);
  const entrance={x:0,z:17,activity:'welcome',title:'Entrando na sede'};

  function createPerson(id){
    const node=document.createElement('button'),row=document.createElement('button');
    node.className='guest';
    node.append(document.createElement('span'));
    row.innerHTML='<canvas width="32" height="36"></canvas><div><b></b><span></span></div><i class="dot"></i>';
    const canvas=document.createElement('canvas');
    canvas.width=32;canvas.height=36;
    by('screen').append(node);
    const person={id,node,row,canvas,body:body(canvas),detail:row.querySelector('span')};
    row.onclick=node.onclick=()=>select(person);
    roster.set(id,person);
    return person;
  }

  function remove(p){
    p.node.remove();
    p.row.remove();
    p.body.dispose();
    roster.delete(p.id);
  }

  function sync(users,t,snap=false){
    const records=users.filter(u=>u.status==='online').map(u=>({
      id:u.user_id, room:u.room, profile:u.avatar, appearance:u.appearance,
      ...presenceNames(u.name,u.type,null,u.user_id),
    }));
    const online=new Set(records.map(r=>r.id));
    for(const p of roster.values()){
      p.online=online.has(p.id);
      if(!p.online){
        p.row.remove();
        p.node.hidden=true;
        if(snap)remove(p);
      }
    }
    for(const record of records){
      const p=roster.get(record.id)??createPerson(record.id);
      Object.assign(p,record,{online:true,frame:null});
      p.node.firstChild.textContent=p.label;
      p.row.querySelector('b').textContent=p.name;
      if(!p.row.isConnected)by('people').append(p.row);
    }
    walkers.sync(records,t,snap);
    update(t,null);
    for(const p of roster.values())if(p.online)portrait(p.row.firstChild,p,0,p.pos);
  }

  function update(t,selected) {
    const frame=Math.floor(t*8), positions=walkers.advance(t);
    for(const p of roster.values()){
      const current=positions.get(p.id);
      if(!current&&!p.online){remove(p);continue;}
      p.waiting=!current;
      p.body.visible(!p.waiting);
      if(p.waiting)p.node.hidden=true;
      const pos=current??entrance;
      if(pos.title!==p.pos?.title||p.frame===null) {
        p.detail.textContent=pos.title;
        p.node.title=p.name+' · '+pos.title;
        p.node.setAttribute('aria-label',p.node.title);
      }
      p.pos=pos;
      if(p.frame!==frame){portrait(p.canvas,p,frame,pos);p.body.repaint();p.frame=frame;}
      if(selected===p){
        by('subject').querySelector('b').textContent=p.name;
        by('subject').querySelector('span').textContent=pos.title;
        portrait(by('subject').querySelector('canvas'),p,frame,pos);
      }
    }
  }
  function display(project,unit,yaw,width,height,chosen,blocks) {
    // Measure the same projected metres as the doors. Include a small amount
    // of body depth as the camera tilts overhead. The sprite uses 34 of 36 rows.
    const vertical=project(0,0,0)[1]-project(0,1,0)[1];
    const depth=Math.sqrt(Math.max(0,unit*unit-vertical*vertical));
    const size=(1.76*vertical+.56*depth)*36/34;
    const spriteWidth=size*32/36,feet=size*35/36;
    const names=[];
    const coords=Array.from(roster.values(),p=>{
      if(p.waiting)return null;
      const {x,z,dx,dz,walking}=p.pos;
      const y=floorAt(x,z);
      const mirror=walking&&dx*Math.cos(yaw)-dz*Math.sin(yaw)<0;
      p.body.place(x,y,z,yaw,spriteWidth/unit,mirror);
      const [left,top]=project(x,y,z);
      const node=p.node;
      if(p.pos.leaving){node.hidden=true;return null;}
      node.hidden=left<-size||left>width+size||top<0||top>height+size+25;
      node.classList.toggle('following',chosen===p);
      if(node.hidden) return null;
      node.style.width=spriteWidth+'px';node.style.height=size+'px';
      node.classList.toggle('small-sprite',size<34);
      node.style.transform='translate3d('+(left-spriteWidth/2)+'px,'+(top-feet)+'px,0)';
      node.style.zIndex=String(2+Math.round(top));
      return {p,left,top};
    }).filter(Boolean);
    coords.sort((a,b)=>Number(b.p===chosen)-Number(a.p===chosen));
    for(const {p,left,top} of coords){
      const w=13+p.label.length*(width<680?2.6:3.2);
      const a=left-w,b=left+w,c=top-feet-25,d=top-feet-2;
      const blocked=names.concat(blocks).some(([l,r,t,bottom])=>a<r+2&&b>l-2&&c<bottom+1&&d>t-1)
        ||coords.some(o=>o.p!==p&&o.left+size*.26>a&&o.left-size*.26<b&&o.top>d-19&&o.top-size*.92<d);
      const hide=chosen!==p&&(blocked||a<0||b>width||c<56||d>height-60||unit<5);
      p.node.classList.toggle('quiet',hide);
      if(!hide)names.push([a,b,c,d]);
    }
    blocks.push(...names);
    for(const {left,top} of coords)blocks.push([left-size*.24,left+size*.24,top-size*.9,top-2]);
  }
  return {sync,update,display};
}
