// source: fsget · title: Disk space
var a=JSON.parse(value),rows=[],cs=[],i;var ok=/^(btrfs|ext2|ext3|ext4|xfs|zfs|f2fs|bcachefs|reiserfs|jfs|vfat|exfat|ntfs3?|fuseblk|nfs4?|cifs|smb3)$/,sk=/^\/(dev|sys|run|proc|snap)(\/|$)|\/shm$|^\/var\/lib\/(docker|kubelet|containers)\//;
for(i=0;i<a.length;i++){var x=a[i],b=x.bytes||{};if(!ok.test(x.fstype)||sk.test(x.fsname)||!b.total)continue;var u=b.used,tt=b.used+b.free,p=tt?100*u/tt:null,free=NAS&&!/^\/(boot|boot\/efi|efi|usr|var|var\/log|tmp|opt)?$/.test(x.fsname),c=free?NA:C(p);rows.push([E(x.fsname)+' <span style="opacity:.7;font-weight:400">'+E(x.fstype)+'</span>',UT(u,tt)+' · '+N(p,0)+'%',c,p]);if(!free)cs.push(c);}
rows.sort(function(m,n){return n[3]-m[3];});return L('DISK SPACE',rows.slice(0,8),WORST(cs),null,'No disks detected');
