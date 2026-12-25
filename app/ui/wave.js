// The wave slider: how much detail in Euler, how thorough in Benchmark. The wave follows the thumb. Taken from docs/design/wellen-schieber/index.html.
"use strict";

/** id: prefix of the elements. levels: [, {n: name, s: short text, p: height of the wave, 1 to 4}]. done(level) runs when the user lets go. wake() makes the water move for a few seconds, busy(true) as long as it lasts. */
window.detailWave = (done, { id = 'eu', levels } = {}) => {
const C=[,['#3f728f','#8fbdd6'],['#33759f','#74b3da'],['#1f5a88','#559fd3'],['#113f6d','#3d8fce']];
const L=levels||[,{n:'Ripple',s:'Simple shapes',p:1},{n:'Wave',s:'Balanced',p:2},{n:'Surge',s:'Rich detail',p:3},{n:'The Great Wave',s:'Everything we’ve got',p:4}],N=L.length-2;
const $=i=>document.getElementById(id+'-'+i),calm=matchMedia('(prefers-reduced-motion:reduce)'),TAU=Math.PI*2,box=$('box');
let level=2,pw=L[2].p,working=false;
/* the slider is water: sharp crests behind the thumb, spray, and at the top level a claw that breaks over it */
const wc=$('wave'),x=wc.getContext('2d'),UP=96,drops=[];let pos=1/N,amp=8,push=0,claw=0,aim=1/N,held=false,snap=0,woke=0,live=0,clk=1.3,ph=0;
/* moves only while someone uses it: after a few seconds the water settles and drawing stops */
const wake=()=>{woke=performance.now()};

const dark=()=>matchMedia('(prefers-color-scheme:dark)').matches;
let tone='#33759f',rest='#ccc';
function paint(){const d=dark();tone=C[pw][+d];rest=d?'#39424c':'#d5dade';box.style.setProperty('--w',tone)}
const blend=(h,w,k)=>{const f=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)),A=f(h),B=f(w);return`rgb(${A.map((v,i)=>v+(B[i]-v)*k|0)})`};
function spray(X,Y,n,v){if(calm.matches)return;for(let i=0;i<n&&drops.length<170;i++){const a=-Math.PI*(.12+Math.random()*.62),q=v*(.35+Math.random()*.8);drops.push([X+(Math.random()-.5)*14,Y,Math.cos(a)*q,Math.sin(a)*q,1+Math.random()*2.6,1])}}
function step(d,go){const n=ph+d;if(!go&&ph<=.42&&n>.42){ph=.42;return ph}if(go||ph!==.42)ph=n%1;return ph}
let key='';
function wave(t,dt){const tr=$('track'),W=$('box').clientWidth,hT=tr.offsetHeight,Y=hT+UP,r=Math.min(devicePixelRatio||1,2),top=tr.offsetTop-UP;
 if($('pop')?.hidden){if(wc.width>1){wc.width=1;drops.length=0}return}
 const k=[W,Y,top,level,tone,aim,held].join();if(k===key&&!live&&!drops.length&&t-woke>4500&&(pw<4||ph===.42||calm.matches)&&Math.abs(aim-pos)<.0005&&claw%1<.004)return;key=k;
 wc.style.top=top+'px';wc.style.height=Y+'px';if(wc.width!==(W*r|0)||wc.height!==(Y*r|0)){wc.width=W*r;wc.height=Y*r}x.setTransform(r,0,0,r,0,0);x.clearRect(0,0,W,Y);
 if(held)woke=t;const go=!calm.matches&&t-woke<4500;live+=((go?1:0)-live)*Math.min(1,dt*(go?9:1.1));if(live<.004)live=0;clk+=dt*live;
 const q=calm.matches?1:Math.min(1,dt*(held?22:9)),T=clk,want=aim,x0=tr.offsetLeft,w=tr.offsetWidth;push=Math.max(push*(1-Math.min(1,dt*1.7)),Math.min(1,Math.abs(want-pos)*2.2));pos+=(want-pos)*q;amp+=([0,4,9,17,24][pw]*(1+push*.6)-amp)*q;claw+=((pw===4?1:0)-claw)*Math.min(1,dt*(calm.matches?99:3.4));if(claw<.004)claw=0;if(claw>.997)claw=1;
 const X=x0+13+pos*(w-26),m=Y-22,foot=Y-3,d=dark(),white=d?'#eaf4fa':'#fff';x.lineJoin=x.lineCap='round';
 x.strokeStyle=rest;x.lineWidth=4;x.beginPath();x.moveTo(X,m);x.lineTo(x0+w-3,m);x.stroke();
 for(let i=1;i<=N;i++){const u=x0+13+i/N*(w-26);if(u>X+4){x.fillStyle=rest;x.beginPath();x.arc(u,m,4.5,0,TAU);x.fill()}}
 /* trochoid layers: points run in circles, so crests turn sharp */
 const layer=(k,a,len,sp,lift)=>{const P=[],K=TAU/len;for(let u=x0-len;u<=X+len;u+=3){const n=Math.max(0,(u-x0)/Math.max(30,X-x0)),e=a*Math.min(1,Math.max(0,.22+.95*n**1.3)),f=u*K-T*sp+k*2.1,g=.72+.28*Math.sin(u*K*.37+T*1.1+k),st=Math.min(.92/K,e*1.25);P.push([u-Math.sin(f)*st*.8,m-lift-Math.cos(f)*e*g-e*.35,Math.cos(f),e])}return P};
 const body=(P,c)=>{x.beginPath();x.moveTo(P[0][0],Y+9);for(const q of P)x.lineTo(q[0],q[1]);x.lineTo(P.at(-1)[0],Y+9);x.closePath();x.fillStyle=c;x.fill()};
 x.save();x.beginPath();x.roundRect(x0,0,Math.max(4,X-x0),foot,[0,0,4,11]);x.clip();
 const S=1.8+pw*.95+push*3,fr=[layer(0,amp*1.15,58,S*.7,7),layer(1,amp,74,S*1.05,2),layer(2,amp*.72,50,S*1.4,-5)];
 fr.forEach((P,k)=>{body(P,blend(tone,'#ffffff',[.5,.25,0][k]));x.strokeStyle=white;x.lineWidth=[1.4,2,2.6][k];x.beginPath();P.forEach((q,i)=>i?x.lineTo(q[0],q[1]):x.moveTo(q[0],q[1]));x.stroke();
  if(pw>1){x.fillStyle=white;P.forEach((q,i)=>{if(q[2]>.8&&i%2===0){x.beginPath();x.arc(q[0]+2,q[1]+1,Math.min(5,q[3]*.17)*(.6+.4*Math.sin(i*1.7+T*5)**2),0,TAU);x.fill()}})}
  /* streaks inside the wave, as cut into a woodblock */
  if(k<2&&pw>2){x.strokeStyle=blend(tone,'#ffffff',[.68,.45][k]);x.lineWidth=1.3;for(const o of[6,12]){x.beginPath();let on=0;P.forEach(q=>{if(q[2]>-.2&&q[3]>8){on?x.lineTo(q[0]-o*.5,q[1]+o):x.moveTo(q[0]-o*.5,q[1]+o);on=1}else on=0});x.stroke()}}});
 x.restore();
 if(!calm.matches&&pw>1&&Math.random()<dt*live*(pw*5+push*60)){const c=fr[1].filter(q=>q[2]>.93&&q[0]<X&&q[0]>x0+(X-x0)*.35),z=c[Math.random()*c.length|0];if(z)spray(z[0],z[1],1+pw/2|0,55+pw*22)}
 /* the claw: rises, leans over the thumb, crashes, again */
 if(claw>.02){const C=3.1,p=calm.matches?.5:step(dt/C,go),rise=p<.55?1-(1-p/.55)**3:p<.72?1:1-((p-.72)/.28)**2*.62,lean=p<.45?0:p<.75?((p-.45)/.3)**2:1-(p-.75)/.25,h=(hT*.92)*claw*(.38+.62*rise),g=h/112;if(p>.74&&!wave.hit){wave.hit=1;spray(X-6,m-20,34,210);if(!wave.shook){wave.shook=1;$('box').classList.add('hit')}}if(p<.5)wave.hit=0;
  x.save();x.beginPath();x.rect(0,0,W,foot);x.clip();x.translate(Math.min(X-46*g,W-122*g),foot);x.transform(1,0,-lean*.16,1,0,0);
  x.beginPath();x.moveTo(-150*g,8);x.bezierCurveTo(-92*g,-6*g,-66*g,-78*g,-14*g,-104*g);x.bezierCurveTo(18*g,-120*g,62*g,-108*g,70*g,(-70+lean*16)*g);x.bezierCurveTo(50*g,-88*g,14*g,-80*g,10*g,-48*g);x.bezierCurveTo(8*g,-24*g,26*g,-6*g,52*g,8);x.closePath();x.fillStyle=tone;x.fill();
  x.strokeStyle=blend(tone,'#ffffff',.55);x.lineWidth=2*Math.max(.6,g);for(let i=0;i<5;i++){x.beginPath();x.moveTo((-112+i*25)*g,4);x.bezierCurveTo((-66+i*17)*g,-14*g,(-50+i*11)*g,(-66+i*7)*g,(-12+i*4.5)*g,(-92+i*11)*g);x.stroke()}
  /* foam fingers along the lip */
  const lip=[[-34,-92],[-18,-105],[0,-112],[20,-114],[40,-108],[56,-97],[67,-82],[70,-67],[58,-76],[44,-82],[28,-80]];x.fillStyle=white;x.strokeStyle=blend(tone,'#ffffff',.3);x.lineWidth=1;lip.forEach(([a,b],i)=>{const o=Math.sin(T*7+i*1.9)*1.6,R=(5.5+(i*7%4)*1.3)*g;x.beginPath();x.arc(a*g+o,(b+(i>5?lean*16:0))*g,R,0,TAU);x.fill();x.stroke();if(i>3){for(let j=1;j<4;j++){x.beginPath();x.arc((a+j*5+o)*g,(b+j*(6+lean*4)+(i>5?lean*16:0))*g,(3.6-j*.85)*g,0,TAU);x.fill()}}});x.restore();
  if(!calm.matches&&Math.random()<dt*26*rise*live)spray(X+14,m-h*.72,1,85)}
 for(let i=drops.length;i--;){const p=drops[i];p[3]+=330*dt;p[0]+=p[2]*dt;p[1]+=p[3]*dt;p[5]-=dt*.75;if(p[5]<=0||p[1]>foot-4){drops.splice(i,1);continue}x.globalAlpha=Math.min(1,p[5]*1.6);x.beginPath();x.arc(p[0],p[1],p[4],0,TAU);x.fillStyle=white;x.fill();x.strokeStyle=tone;x.lineWidth=1.1;x.stroke()}x.globalAlpha=1}
function icon(l){const a=[0,1.4,3,4.6,6.2][l];let d='';for(let i=0;i<=24;i++)d+=(i?'L':'M')+(1+i)+' '+(8+Math.sin(i/12*TAU)*a).toFixed(2);$('ic').setAttribute('d',d)}
function set(l){const old=pw;level=+l;wake();const o=L[level];pw=o.p;if(!held){$('level').value=level;aim=(level-1)/N}$('level').setAttribute('aria-valuetext',o.n+', '+o.s);
 for(const i of['name','cn'])if($(i))$(i).textContent=o.n;$('sub').textContent=o.s;if($('chip')){icon(level);$('chip').classList.toggle('top',pw===4)}paint();box.style.setProperty('--h',[0,50,62,88,122][pw]+'px');if(pw===4&&old!==4){ph=0;wave.hit=0;wave.shook=0;box.classList.remove('hit')}}
const lv=$('level');
lv.oninput=()=>{held=true;cancelAnimationFrame(snap);aim=(lv.value-1)/N;const n=Math.round(lv.value);if(n!==level){set(n);try{navigator.vibrate?.(pw===4?[12,30,26]:9)}catch{}}};
lv.onchange=()=>{held=false;const a=+lv.value,b=level,t0=performance.now();if(calm.matches){lv.value=b;aim=(b-1)/N;done(level);return}(function go(){const k=Math.min(1,(performance.now()-t0)/420),e=1-Math.exp(-7*k)*Math.cos(9*k),v=k<1?a+(b-a)*e:b;lv.value=v;aim=(v-1)/N;if(k<1)snap=requestAnimationFrame(go);else done(level)})()};
lv.onkeydown=e=>{const d={ArrowRight:1,ArrowUp:1,ArrowLeft:-1,ArrowDown:-1,PageUp:1,PageDown:-1}[e.key],n=e.key==='Home'?1:e.key==='End'?N+1:d?Math.min(N+1,Math.max(1,level+d)):0;if(!n)return;e.preventDefault();held=false;if(n!==level){set(n);done(level)}};
matchMedia('(prefers-color-scheme:dark)').addEventListener('change',paint);
let last=performance.now(),shown=false;(function loop(t){const dt=Math.min(.05,Math.max(0,(t-last)/1000));last=t;if(!box.isConnected)return;const seen=!!box.offsetParent;if(seen){if(working||!shown)wake();wave(t,dt)}shown=seen;requestAnimationFrame(loop)})(last);
set(2);
return{get level(){return level},set,wake,busy:b=>{working=b}};
};
