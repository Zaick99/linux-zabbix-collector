// source: fast · title: Overall status
var d=JSON.parse(value);
if(d.missing===1)return '<div style="'+FT+DK+'border-left:10px solid #'+O+';min-height:180px;padding:12px 18px"><div style="font-size:26px;font-weight:800">⚠ MONITORING INCOMPLETE</div><div style="font-size:15px;font-weight:600;margin-top:2px">The zaick-linux collector is not installed on this host</div><div style="font-size:14px;margin-top:4px">Without the collector there is no temperature, disk health, services, logs or backups. Install the package: sudo sh install.sh --with-journal</div></div>';
var stalled=d.epoch&&Date.now()/1000-d.epoch>360;
if(stalled)return '<div style="'+FT+DK+'border-left:10px solid #'+NA+';min-height:180px;padding:12px 18px"><div style="font-size:26px;font-weight:800">⏸ DATA STALLED</div><div style="font-size:15px;font-weight:600;margin-top:2px">The collector has not updated for '+AGO(Date.now()/1000-d.epoch).replace(/ ago$/,'')+'</div><div style="font-size:14px;margin-top:4px">Check the timers: systemctl list-timers \'zaick-*\'</div></div>';
var h=d.health||{},is=h.issues,cr=0,wa=0,i;
if(!is){is=[];var ps=String(h.summary||'').split(' · ');for(i=0;i<ps.length;i++){var m=ps[i].match(/^(\S+) (\d+) \((.+)\)$/);if(m&&Number(m[2])<100)is.push({level:Number(m[2])<50?'crit':'warn',text:m[1]+': '+m[3]});}
if(/^(Mancano|Missing): /.test(h.summary||''))is.push({level:'info',text:'Missing data: '+String(h.summary).split(' · ')[0].replace(/^(Mancano|Missing): /,'')});}
for(i=0;i<is.length;i++){if(is[i].level=='crit')cr++;else if(is[i].level=='warn')wa++;}
var c=cr?R:wa?O:is.length?NA:G,t=cr?'✖ PROBLEM':wa?'⚠ WARNING':is.length?'… DATA ON THE WAY':'✔ ALL GOOD';
var n=cr+wa,big=n?(n==1?'1 thing to check':n+' things to check'):(is.length?'collection in progress':'no faults detected on the machine · any open alerts are on the right');
var li='';for(i=0;i<is.length&&i<5;i++)li+='<li style="margin-top:3px">'+E(is[i].text)+'</li>';
var sc=(nd(h.score)||h.score<0)?'':'<span style="font-size:13px;font-weight:600;white-space:nowrap">health index '+h.score+'/100</span>';
return '<div style="'+FT+DK+'border-left:10px solid #'+c+';min-height:180px;padding:10px 18px 12px"><div style="font-size:11px;font-weight:700;letter-spacing:.06em;opacity:.9">MACHINE STATUS</div><div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px"><span style="font-size:26px;font-weight:800;color:#'+TC(c)+'">'+t+'</span>'+sc+'</div><div style="font-size:15px;font-weight:600;margin-top:2px">'+big+'</div>'+(li?'<ul style="margin:6px 0 0 18px;padding:0;font-size:15px">'+li+'</ul>':'')+'</div>';
