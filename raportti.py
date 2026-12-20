"""HTML-raportti: mitattu maanpinta ja tasoitettu ratalinja."""
import json
from pathlib import Path

SIVU = r"""<!DOCTYPE html>
<html lang="fi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Radan korkeusprofiili</title><style>
:root{color-scheme:light;--pinta:#fff;--teksti:#191919;--teksti2:#666;--viiva:#e4e4e4;--maa:#257de0;--kisko:#f47230;--alue:#eee}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--pinta:#191919;--teksti:#efefef;--teksti2:#9c9c9c;--viiva:#333;--maa:#338ced;--kisko:#e76624;--alue:#2a2a2a}}
body{font:15px/1.5 system-ui,sans-serif;background:var(--pinta);color:var(--teksti);margin:0 auto;max-width:1200px;padding:24px 16px}
h1{font-size:22px;margin:0}h2{font-size:18px;margin:36px 0 4px}.p{color:var(--teksti2);margin:0 0 8px}
.demo{border:2px solid var(--kisko);padding:8px 12px;margin:12px 0;font-weight:600}
.sel{display:flex;gap:18px;flex-wrap:wrap;color:var(--teksti2);font-size:13px}.sel i{display:inline-block;width:18px;vertical-align:middle;margin-right:6px}
.kuva{position:relative;overflow-x:auto}svg{display:block;width:100%;min-width:700px}text{fill:var(--teksti2);font-size:12px}
.vihje{position:absolute;pointer-events:none;background:var(--pinta);border:1px solid var(--viiva);padding:6px 10px;font-size:13px;white-space:nowrap;display:none}
.vihje b{font-weight:600}table{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}td,th{padding:3px 12px 3px 0;text-align:right;border-bottom:1px solid var(--viiva)}
details{margin-top:8px}.ls{max-height:360px;overflow:auto}
</style></head><body><h1>Radan korkeusprofiili simulaattorissa</h1><p class="p" id="aika"></p><div id="runko"></div>
<script>
const D=__DATA__;const NS='http://www.w3.org/2000/svg';
const f=(v,n=1)=>v==null?'–':v.toLocaleString('fi-FI',{minimumFractionDigits:n,maximumFractionDigits:n});
function el(t,a={},x){const e=document.createElement(t);Object.assign(e,a);if(x!=null)e.textContent=x;return e}
function sv(t,a,x){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(x!=null)e.textContent=x;return e}
document.getElementById('aika').textContent=D.aika;const R=document.getElementById('runko');
if(D.demo)R.append(el('div',{className:'demo'},'DEMO: korkeudet ovat keksittyjä, eivät simulaattorista mitattuja.'));
for(const o of D.osuudet){
 R.append(el('h2',{},o.nimi));const t=o.luvut;
 R.append(el('p',{className:'p'},`Mitattu ${t.mitattu}/${t.pisteita} pistettä. Maanpinnan ero ratalinjaan: mediaani ${f(t.ero_mediaani,2)} m, 95 % alle ${f(t.ero_p95,2)} m, suurin ${f(t.ero_max,2)} m. Jyrkin kaltevuus ${f(t.kaltevuus_max)} ‰.`));
 if(o.epaluotettava)R.append(el('div',{className:'demo'},'Tarkistusmittaus ei täsmännyt: näihin korkeuksiin ei voi luottaa.'));
 const sel=el('div',{className:'sel'});
 for(const [c,n,h] of [['--maa','Simun maanpinta','2px'],['--kisko','Tasoitettu ratalinja','2px'],['--alue','Silta tai tunneli (maanpintaa ei käytetä)','12px']]){const s=el('span'),i=el('i');i.style.cssText=`height:${h};background:var(${c})`;s.append(i,n);sel.append(s)}
 R.append(sel);
 const W=1160,H=330,L=48,B=28,T=22,k=el('div',{className:'kuva'}),g=sv('svg',{viewBox:`0 0 ${W} ${H}`,role:'img','aria-label':'Korkeusprofiili '+o.nimi});
 const ys=o.maa.concat(o.kisko).filter(v=>v!=null);let a=Math.min(...ys),b=Math.max(...ys);const st=[1,2,5,10,20,50].find(q=>(b-a)/q<=7)||100;a=Math.floor(a/st)*st;b=Math.max(a+st,Math.ceil(b/st)*st);
 const S=o.s[o.s.length-1],X=s=>L+s/S*(W-L-8),Y=v=>T+(b-v)/(b-a)*(H-T-B);
 for(const r of o.rakenteet){if(r.tyyppi=='ylikulku')continue;const e=sv('rect',{x:X(r.alku),y:T,width:Math.max(3,X(r.loppu)-X(r.alku)),height:H-T-B,fill:'var(--alue)'});e.append(sv('title',{},r.nimi));g.append(e)}
 for(let v=a;v<=b+1e-6;v+=st){g.append(sv('line',{x1:L,x2:W-8,y1:Y(v),y2:Y(v),stroke:'var(--viiva)'}),sv('text',{x:L-8,y:Y(v)+4,'text-anchor':'end'},f(v,0)))}
 const ks=S>6000?1000:500;for(let s=0;s<=S;s+=ks)g.append(sv('text',{x:X(s),y:H-8,'text-anchor':s?'middle':'start'},f(s/1000,ks<1000?1:0)+(s?'':' km')));
 g.append(sv('text',{x:0,y:12},'Korkeus merenpinnasta, m'));
 const P=v=>{let d='',up=true;v.forEach((q,i)=>{if(q==null){up=true;return}d+=(up?'M':'L')+X(o.s[i]).toFixed(1)+' '+Y(q).toFixed(1);up=false});return d};
 for(const [v,c] of [[o.maa,'--maa'],[o.kisko,'--kisko']])g.append(sv('path',{d:P(v),fill:'none',stroke:`var(${c})`,'stroke-width':2,'stroke-linejoin':'round'}));
 const h=sv('line',{y1:T,y2:H-B,stroke:'var(--teksti2)',visibility:'hidden'});g.append(h);const vi=el('div',{className:'vihje'});k.append(g,vi);R.append(k);
 const rak=s=>o.rakenteet.filter(r=>s>=r.alku-10&&s<=r.loppu+10).map(r=>r.nimi).join(', ');
 k.onpointermove=e=>{const q=g.getBoundingClientRect(),x=(e.clientX-q.left)/q.width*W,i=Math.max(0,Math.min(o.s.length-1,Math.round((x-L)/(W-L-8)*(o.s.length-1))));
  h.setAttribute('x1',X(o.s[i]));h.setAttribute('x2',X(o.s[i]));h.setAttribute('visibility','visible');vi.replaceChildren();
  for(const [v,n] of [[f(o.maa[i],2)+' m','simun maanpinta'],[f(o.kisko[i],2)+' m','ratalinja'],[f(o.s[i]/1000,2)+' km',rak(o.s[i])]]){const d=el('div');d.append(el('b',{},v),' '+n);vi.append(d)}
  vi.style.display='block';const px=X(o.s[i])/W*q.width;vi.style.left=(px>q.width/2?px-vi.offsetWidth-12:px+12)+'px';vi.style.top='30px'};
 k.onpointerleave=()=>{vi.style.display='none';h.setAttribute('visibility','hidden')};
 const d=el('details'),ls=el('div',{className:'ls'}),tb=el('table');d.append(el('summary',{},'Näytä taulukkona'),ls);ls.append(tb);
 const rivi=(c,t)=>{const r=el('tr');c.forEach(v=>r.append(el(t,{},v)));tb.append(r)};rivi(['km','Maanpinta m','Ratalinja m','Ero m','Koneesta km','Rakenne'],'th');
 o.s.forEach((s,i)=>rivi([f(s/1000,2),f(o.maa[i],2),f(o.kisko[i],2),o.maa[i]==null?'–':f(o.kisko[i]-o.maa[i],2),f(o.etaisyys[i]==null?null:o.etaisyys[i]/1000,1),rak(s)],'td'));R.append(d);
}
</script></body></html>"""


def kirjoita(tiedosto, osuudet, aika, demo=False):
    data = json.dumps({"osuudet": osuudet, "aika": aika, "demo": demo}, ensure_ascii=False)
    Path(tiedosto).write_text(SIVU.replace("__DATA__", data.replace("</", "<\\/")), encoding="utf8")
