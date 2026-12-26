var G='16A34A',Y='EAB308',O='EA580C',R='DC2626',NA='64748B';
function nd(p){return p===null||p===undefined||isNaN(p);}
function C(p){return nd(p)?NA:p>90?R:p>60?O:p>40?Y:G;}
function W(c){return c===R?'CRITICO':c===O?'ALTO':c===Y?'ATTENZIONE':c===G?'OK':'N/D';}
function F(c){return c===Y?'#1F2937':'#FFFFFF';}
function E(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function N(v,d){return Number(v).toFixed(d).replace('.',',');}
var U=['B','KB','MB','GB','TB','PB'];
function B(b){var i=0;b=Number(b);while(b>=1024&&i<5){b/=1024;i++;}return N(b,(i>0&&b<100)?1:0)+' '+U[i];}
function UT(u,t){var i=0,x=t;while(x>=1024&&i<5){x/=1024;i++;}var k=Math.pow(1024,i),d=(t/k<100)?1:0;return N(u/k,d)+' / '+N(t/k,d)+' '+U[i];}
function AGO(s){return s<3600?Math.round(s/60)+' min fa':s<172800?Math.round(s/3600)+' h fa':Math.round(s/86400)+' giorni fa';}
var FT='font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;box-sizing:border-box;';
function BAR(p,c,bg){return '<div style="margin-top:5px;height:7px;background:'+bg+'"><div style="width:'+Math.min(100,Math.max(0,p))+'%;height:7px;background:'+c+'"></div></div>';}
function K(t,big,sub,p,c,w){c=c||C(p);var f=F(c),n=String(big).replace(/<[^>]*>/g,'').length,bs=n>16?17:n>12?20:24;return '<div style="'+FT+'background:#'+c+';color:'+f+';min-height:112px;padding:10px 14px"><div style="display:flex;justify-content:space-between;gap:8px;font-size:11px;font-weight:700;letter-spacing:.04em;white-space:nowrap"><span style="overflow:hidden;text-overflow:ellipsis">'+t+'</span><span>'+(w||W(c))+'</span></div><div style="font-size:'+bs+'px;font-weight:800;line-height:1.2;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">'+big+'</div>'+(sub?'<div style="font-size:12px;margin-top:1px;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical">'+sub+'</div>':'')+(nd(p)?'':BAR(p,f,'rgba(255,255,255,.35)'))+'</div>';}
function WORST(cs){var o=[R,O,Y,G];for(var i=0;i<o.length;i++)for(var j=0;j<cs.length;j++)if(cs[j]===o[i])return o[i];return NA;}
// Colori leggibili come testo su sfondo scuro.
function TC(c){return c===G?'4ADE80':c===Y?'FACC15':c===O?'FB923C':c===R?'F87171':'CBD5E1';}
var DK='background:#1E242C;color:#F1F5F9;';
function L(t,rows,c,w,empty){var h='<div style="'+FT+DK+'min-height:180px;border-left:6px solid #'+c+'"><div style="padding:9px 14px 5px;font-size:12px;font-weight:700;letter-spacing:.05em;display:flex;justify-content:space-between"><span>'+t+'</span><span style="color:#'+TC(c)+'">'+(w||W(c))+'</span></div>';
if(!rows.length)h+='<div style="padding:4px 14px 10px;font-size:14px">'+empty+'</div>';
for(var i=0;i<rows.length;i++){var r=rows[i];h+='<div style="padding:5px 14px 6px"><div style="display:flex;justify-content:space-between;gap:12px;font-size:14px"><span style="font-weight:600;overflow:hidden;text-overflow:ellipsis">'+r[0]+'</span><span style="color:#'+TC(r[2])+';font-weight:700;text-align:right">'+r[1]+'</span></div>'+(nd(r[3])?'':BAR(r[3],'#'+TC(r[2]),'#3A434F'))+'</div>';}
return h+'</div>';}
function GUARD(v,t,age){var d;try{d=JSON.parse(v);}catch(e){return K(t,'Dati illeggibili','il file del collector è danneggiato',null,NA,'—');}
if(d&&d.missing===1)return K(t,'Collector non installato','installa zaick-linux su questo host',null,O,'DA FARE');
if(d&&d.epoch&&Date.now()/1000-d.epoch>age)return K(t,'Dati fermi','ultimo aggiornamento '+AGO(Date.now()/1000-d.epoch),null,NA,'FERMO');return '';}
