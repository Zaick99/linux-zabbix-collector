<p align="center">
  <img src="assets/zaick-linux.svg" alt="Icona Zaick Linux: una Z e una spia di stato" width="88" height="88">
</p>

<h1 align="center">Linux Zabbix Collector</h1>

<p align="center">
  Collector per host Linux e template per Zabbix 8.0. I profili <b>Homelab</b> ed <b>Enterprise</b> condividono la dashboard in italiano, ma usano soglie di allarme diverse.
</p>

## Installazione rapida del collector

Sull'host Linux deve essere già installato **Zabbix Agent 2**. Se sei già `root` (es. su Proxmox) togli `sudo`.

**VM e container**

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh
```

**Host fisici e Proxmox** (aggiunge SMART, temperature dei dischi, LVM e Ceph)

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh -s -- --with-hardware
```

**NAS** (contano le cartelle esportate, non i dischi dati pieni)

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh -s -- --with-hardware --nas
```

Dopo due minuti **controlla che funzioni**:

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh -s -- --check
```

Per **aggiornare** rilancia il comando di installazione: la configurazione resta. Per **rimuovere** usa `--uninstall` al posto di `--check`, oppure `--purge` per cancellare anche configurazione e dati locali.

Lo script [`get.sh`](get.sh) scarica il pacchetto dell'ultima release, ne verifica l'hash SHA-256 e avvia `install.sh`. Il collector può leggere i log di sistema (gruppo `systemd-journal`): per non concederlo aggiungi `--no-journal`. Con `--with-hardware` attiva un timer eseguito come root e, su Debian/Ubuntu/Proxmox, installa `smartmontools` se manca, lasciando spento il suo servizio `smartd`.

### Scarica il template YAML

Scegli la riga in base alla macchina e la colonna in base al profilo.

| Macchina | Homelab | Enterprise |
|---|---|---|
| **VM e container** | [`zaick-linux-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-homelab.yaml) | [`zaick-linux.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux.yaml) |
| **Bare metal** (server fisici, Proxmox) | [`zaick-linux-baremetal-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-baremetal-homelab.yaml) | [`zaick-linux-baremetal.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-baremetal.yaml) |
| **NAS** (esporta cartelle NFS) | [`zaick-linux-nas-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-nas-homelab.yaml) | [`zaick-linux-nas.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-nas.yaml) |

**Homelab** avvisa quando CPU e RAM restano al 100% per oltre 10 minuti; **Enterprise** già al 90% per circa 5 minuti.

In Zabbix apri **Raccolta dati → Template → Importa** e seleziona il file scaricato.

In Zabbix 8.0 li trovi nel gruppo *Services Custom*, per esempio come **Linux by Zaick (HOMELAB · VM)**. Associa un solo template a ogni host. La copia originale in `src/` serve al generatore: non va importata.

## Scelta e installazione

1. Sull'host Linux configura **Zabbix Agent 2 8.0** in modalità passiva con i soli server/proxy autorizzati, preferibilmente con TLS. Verifica che il servizio giri come `zabbix` e che possa leggere `/var/lib/zaick-linux/{fast,slow}.json`. Il pacchetto non apre porte, non crea utenti, non imposta `Server=` né modifica credenziali o regole di rete.
2. Usa l'[installazione rapida](#installazione-rapida-del-collector) oppure, per procedere a mano, scarica ed estrai [`linux-zabbix-collector.tar.gz`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/linux-zabbix-collector.tar.gz). Servono systemd, Python ≥3.9 in `/usr/bin/python3`, `iproute2` e `util-linux` per i campi avanzati. Dalla cartella estratta, dopo aver esaminato lo script:

   ```sh
   sudo sh install.sh --with-journal              # VM e container
   sudo sh install.sh --with-journal --with-hardware   # host fisici (Proxmox): SMART, LVM, Ceph
   sudoedit /etc/zaick-linux/config.json
   sudo systemctl start zaick-slow.service zaick-fast.service
   sudo sh check.sh
   ```

   `--with-journal` concede **solo al servizio di raccolta rapido** il gruppo supplementare `systemd-journal`. Valuta l'accesso ai log prima di abilitarlo. Per non concederlo, ometti il flag, rimuovi `journal` da `required` se non lo consideri obbligatorio e controlla i permessi esistenti. Se lo avevi già attivato, rimuovi anche `/etc/systemd/system/zaick-fast.service.d/journal.conf` e usa `systemctl daemon-reload`. Il primo ciclo non ha il confronto CPU con il ciclo precedente: riprova dopo due minuti. In caso di errore: `journalctl -u zaick-fast.service -u zaick-slow.service -n 40 --no-pager`.
3. In Zabbix → **Raccolta dati → Template → Importa**, carica il [template adatto alla macchina](#scarica-il-template-yaml). Puoi importarli tutti ma **associane uno solo a ogni host**, tramite la sua interfaccia agent. Non sovrapporre il template Linux originale o altri template con chiavi identiche. Per una migrazione preserva prima i dati e prova su un host di test: scollegare e cancellare gli elementi ereditati può comportare perdita dello storico.
4. Apri **Monitoraggio → Host → Dashboard → Zaick Linux**. Nella pagina «Servizi, log e sicurezza» il riquadro Monitoraggio dice se il collector è attivo. La discovery dei filesystem è ogni 15 minuti; il calcolo dei tassi e le regole dipendenti richiedono più campioni. Una finestra da 48 ore non crea dati retroattivi. I trigger producono eventi: le azioni email/Telegram restano a carico del server.

### Modulo hardware: cosa cambia

Su un host fisico `--with-hardware` attiva un timer eseguito come root. Se `smartctl` manca e il sistema usa APT, lo script installa `smartmontools` e disattiva il demone `smartd` appena installato. Il timer Zaick legge lo stato SMART: non sostituisce le notifiche o gli autotest di `smartd`. Per mantenere anche questi ultimi, configura il demone e riattivalo con `sudo systemctl enable --now smartmontools.service`.

## VM, bare metal e NAS

| | VM e container | Bare metal | NAS |
|---|---|---|---|
| **Dischi locali pieni** | Allarme | Allarme | **Nessun allarme sui dischi dati**; resta su `/`, `/boot`, `/var`, `/usr`, `/tmp`, `/opt` |
| **Mount di rete (NFS, CIFS) quasi pieno** | Critico: Homelab 95%, Enterprise 90% | Come VM | Come VM, se il NAS ne monta |
| **Cartelle esportate via NFS** | – | – | Preavviso (90% / 80%), critico (95% / 90%), previsione di riempimento e cartella sparita |
| **SMART in prima pagina** | No: si legge sull'host fisico | Sì | Sì |
| **Temperatura CPU** | Disattivata: la misura l'host fisico | Sì, con allarme | Sì, con allarme |

Sul NAS il collector legge le cartelle da `/var/lib/nfs/etab` o da `/etc/exports`. Le cartelle che stanno sullo stesso disco o pool (es. mergerfs) si riempiono insieme: generano **un solo allarme**, che le elenca. Preavviso e previsione arrivano solo dal NAS; le macchine che montano la cartella danno solo l'allarme critico.

Installa il collector sul NAS con `--nas`: aggiunge `"role": "nas"` a `/etc/zaick-linux/config.json`, così anche l'indice di salute ignora i dischi dati pieni. Per seguire cartelle non esportate via NFS (es. Samba) elencale in `"shares": ["/srv/dati"]`.

**Passare da un template all'altro:** importa quello nuovo, poi sull'host scegli **Scollega** (non «Scollega e cancella») per il vecchio e associa il nuovo: le chiavi sono le stesse. I template per VM mantengono il nome tecnico dei precedenti `zaick-linux` e `zaick-linux-homelab`: reimportandoli si aggiornano sul posto. Se avevi personalizzato `{$VFS.FS.PUSED.MAX.CRIT}` per un mount di rete, ora usa `{$ZAICK.NFS.PUSED.MAX}`.

## Avvisi con il dettaglio nel titolo

Il titolo dice subito che cosa è successo, per esempio:

- `Systemd: unità fallite: snmpd.service (uscito con errore 1)`
- `SMART sdc: settori in attesa · MODELLO · settori: 8 in attesa, 24 riallocati`
- `Mount di rete /mnt/nas: quasi pieno · 95,2% usato, liberi 690 GB`

Il titolo fotografa il momento in cui l'avviso si apre. Il motivo del guasto di un servizio e i nomi dei processi bloccati richiedono il collector 1.4.0; il resto funziona anche con quello precedente.

## Comportamento e soglie predefinite

| Controllo | Enterprise | Homelab |
|---|---|---|
| CPU e RAM | ≥90% per circa 5 min | 100% per oltre 10 min |
| I/O occupato | ≥90% | ≥100% per oltre 10 min |
| Filesystem locali e inode | 80% preavviso, 90% critico | 100% per oltre 10 min, niente preavviso |
| Rete / swap | 85% / 80% | ≥100% per oltre 10 min |
| Latenza lettura o scrittura | >20 ms, 15 min | >100 ms, 20 min |
| CPU / HDD / SSD | 85 / 50 / 70 °C | 95 / 55 / 80 °C |
| Agent irraggiungibile | 3 min | 10 min |

Le saturazioni usano il **minimo di tutti i campioni**, non la media. A frequenza 60 s: per Enterprise servono 6 campioni in 340 s con distanza tra primo e ultimo di almeno 295 s; per Homelab 12 campioni in 700 s e distanza strettamente superiore a 600 s (normalmente 11 minuti). Una lettura sotto soglia interrompe la sequenza. Non modificare la cadenza senza adeguare `sat()` nel generatore. Si osservano campioni, non ogni istante tra due letture. CPU = 100 − idle; RAM = 100 − percentuale disponibile, non la cache. Il load normalizzato può superare 100%. Lo spazio è misurato rispetto allo spazio effettivamente utilizzabile. Gli inode su FS dinamici o privi di conteggi utili sono esclusi.

**Rischio Homelab:** 99,9% non è 100%. Memoria esaurita, errori di scrittura o banda inferiore al nominale per overhead possono precedere o impedire l'allarme. Errori reali (OOM, SMART negativo, read-only, servizio fallito) sono indipendenti e non aspettano la saturazione. Le soglie termiche vanno adattate ai limiti del produttore: non sono limiti di sicurezza dell'hardware.

### Personalizzazione per host

| Macro | Funzione |
|---|---|
| `{$CPU.UTIL.CRIT}` / `{$MEMORY.UTIL.MAX}` | CPU e RAM, valori da 0 a 100 |
| `{$ZAICK.DISK.BUSY:"sda"}` | Attività I/O del disco |
| `{$VFS.FS.PUSED.MAX.CRIT:"/data"}` | Spazio occupato su /data |
| `{$ZAICK.NFS.PUSED.MAX:"/mnt/nas"}` | Mount di rete: spazio occupato oltre cui avvisare |
| `{$ZAICK.NFS.ALERT:"/mnt/nas"}` | `0` spegne l'allarme su quel mount di rete |
| `{$ZAICK.SHARE.PUSED.WARN:"/srv/nas"}` / `{$ZAICK.SHARE.PUSED.CRIT:"/srv/nas"}` | NAS: preavviso e critico dello spazio condiviso |
| `{$ZAICK.FS.ALERT:"/data"}` | Allarmi di spazio su un filesystem locale: `1` attivi, `0` spenti |
| `{$ZAICK.INODES.CRIT:"/data"}` | Inode occupati |
| `{$IF.UTIL.MAX:"ens18"}` | Soglia banda percentuale |
| `{$ZAICK.IF.BPS:"ens18"}` | Solo se il driver non espone la velocità: es. `1000000000` per 1 Gbit/s |
| `{$IFCONTROL:"ens18"}` | `0` esclude il trigger link down, non la raccolta |
| `{$ZAICK.SYSTEMD.ALERT:"esempio.service"}` | `0` esclude gli alert del prototipo per l'unità, non le statistiche globali |
| `{$ZAICK.BACKUP.MAX:"nas"}` | Età massima backup per ID |
| `{$ZAICK.FAST.REQUIRED}` / `{$ZAICK.SLOW.REQUIRED}` | Avviso "raccolta ferma": **disattivato di default (0)**. Imposta `1` sui singoli host dove il collector è installato |
| `{$ZAICK.EVENT.QUIET}` | Eventi da log e SMART: il problema resta aperto finché non passa questo tempo senza nuove occorrenze (predefinito 24h) |

Le regex `MATCHES`/`NOT_MATCHES` sono configurabili. Le interfacce temporanee, loop, partizioni duplicate, device mapper, pseudo-filesystem e percorsi container più comuni sono esclusi di default. Conservati bridge non effimeri, bond, interfacce VLAN, NVMe, dischi virtuali e array md. Lo spazio si riferisce ai mount, l'I/O ai device. Non sommare dispositivi fisici e logici sovrapposti. La banda è `max(RX, TX) / velocità` in bit/s full duplex, non una misura della velocità Internet. Velocità negativa = N/D. In VM la scheda può annunciare un valore virtuale. L'esclusione di mount con nomi non gestibili dalla chiave è intenzionale.

### Dashboard a colpo d'occhio

La prima pagina («Panoramica») usa schede scritte in italiano semplice, pensate per capire il problema in un secondo:
- **Stato della macchina**: «✔ TUTTO A POSTO» oppure l'elenco delle cose da controllare («Memoria RAM quasi piena (97%)»); accanto ci sono gli avvisi aperti in Zabbix.
- **Valori sempre su totale**: «RAM IN USO 13,1 / 15,5 GB», «SWAP 1,1 / 8,0 GB», «/ 10,1 / 64,2 GB · 16%», con barra e colore (verde, giallo oltre 40, arancione oltre 60, rosso oltre 90, grigio = non disponibile).
- Rete con velocità del collegamento, dischi fisici con salute e temperatura, errori nei log, container/VM, backup, RAID/Ceph e scheda tecnica.
I riquadri piccoli sono colorati per intero; gli elenchi hanno lo sfondo scuro e il colore solo su striscia, valore e barra. Il codice di ogni scheda è in `src/cards/*.js` ed è calcolato dal server Zabbix (preprocessing JavaScript): non servono plugin.

### Avviso «collector non installato»

Se `zaick-linux` non è installato sull'host, il template apre un avviso **Warning** «Monitoraggio: collector Zaick non installato». L'avviso non si può chiudere a mano e si chiude da solo quando il collector viene installato (controllo ogni 10 minuti). Le schede mostrano «Collector non installato» invece di restare vuote.

### Allarmi: un evento, aperto fino alla soluzione

Ogni problema genera **un solo evento** e resta aperto finché la causa non è davvero risolta: niente apri/chiudi a ogni campione.
- Saturazioni e temperature: si chiudono solo quando il massimo degli ultimi 10 min (Homelab 15 min) scende di 5 punti sotto la soglia.
- Agent, raccolta e dati obbligatori: si chiudono dopo 10/15 min di funzionamento continuo.
- Errori nei log, accessi falliti, nuovi settori o errori SMART: restano aperti finché non passa `{$ZAICK.EVENT.QUIET}` senza nuove occorrenze.
- Cambi di nome host, sistema operativo, `/etc/passwd`, pacchetti e riavvii: restano aperti finché non li chiudi tu (*Chiudi problema* nella conferma).
Tutti i problemi si possono chiudere a mano. La ripetizione delle **notifiche** dipende dalle operazioni dell'azione sul server (passi di escalation), non dal template.

### Colori e dashboard

Valori istantanei di utilizzo e temperatura in °C: verde fino a 40, giallo oltre 40, arancione oltre 60, rosso oltre 90. Uplink: rosso sotto 100 Mbit/s, arancione a 100, giallo oltre 100 e sotto 1000, verde da 1 Gbit/s. I widget usano soglie numeriche e il valore non arrotondato; per le linee storiche i colori identificano le serie. Stato OK/KO, copertura e salute hanno scale dedicate. Un campo vuoto, grigio o N/D **non significa OK**.

Le pagine cambiano con il tipo di macchina e mostrano solo l'essenziale:

| Macchina | Pagine |
|---|---|
| VM | Panoramica; Dischi e cartelle di rete; Prestazioni; Servizi, log e sicurezza |
| Bare metal | Panoramica; Dischi; VM, container e backup; Prestazioni; Servizi, log e sicurezza |
| NAS | Panoramica; Cartelle condivise; Dischi; Prestazioni; Servizi, log e sicurezza |

Tutti gli altri dati (GPU, kernel, inodi, singole interfacce…) restano raccolti e con i loro allarmi: li trovi in **Ultimi dati** filtrando per `component` o `risorsa`.

### VM, container e dati non visibili

L'item **Sistema · ambiente e dati non visibili** dice che tipo di macchina è e cosa non può essere misurato dall'interno. In una VM (KVM/Proxmox) temperatura CPU, SMART, temperatura dei dischi e velocità reale dell'uplink appartengono all'host fisico: installa il collector anche sul nodo Proxmox per vederli. Le schede `virtio` non dichiarano la velocità (`-1` → *non dichiarata*, grigio); imposta `{$ZAICK.IF.BPS:"ens18"}` per calcolare la saturazione. Le schede video emulate (QEMU, VirtIO, VMware…) non sono contate come GPU.

**Carico per vCPU** = load medio ÷ vCPU × 100: conta anche i processi in attesa di disco o rete, quindi può superare 100% con CPU poco usata. Per la CPU guarda **CPU · utilizzo**; se il carico è alto e l'utilizzo basso, guarda **Attesa I/O** e **Pressione I/O**. Le condivisioni NFS hanno traffico, latenza e timeout propri (nella VM, pagina Dischi e cartelle di rete); i filesystem NFS/SMB compaiono nella discovery dello spazio.

**Proxmox VE (nodo fisico).** Senza root il collector vede i guest in esecuzione (VM e CT, dai cgroup: CPU, RAM, rete, disco, memoria esaurita) e gli esiti dei backup vzdump dal registro attività di Proxmox (`/var/log/pve/tasks`). Con `--with-hardware` un timer root aggiunge SMART e temperatura dei dischi, LVM/LVM-thin e lo stato del cluster Ceph. Un guest spento resta visibile come *exited* per 7 giorni.

## Raccolta locale e affidabilità

`fast` ogni minuto: inventario, processi, journal, servizi, PSI, rete, stato e copertura. `slow` ogni cinque minuti: moduli hardware ed extra. Le scritture JSON sono atomiche; Agent 2 legge i due file ogni 30/120 secondi. Il template scarta duplicati e snapshot vecchi oltre 180/900 secondi. Non abilita `system.run`, comandi remoti o sudo generico. L'installazione di base **non abilita** i moduli privilegiati. Per avere **salute e temperatura SMART** installa anche `smartmontools` e, dopo aver esaminato la sezione privilegiata di `docs/hardware.md`, copia i due file `agent/zaick-linux-hardware.{service,timer}` in `/etc/systemd/system/` come root e segui le istruzioni di attivazione. I file sono già inclusi, non occorre ricrearli. Per GPU, Docker, backup, sonde e log, consulta:

- [Servizi, processi e log](docs/ops.md)
- [GPU, dischi e pool](docs/hardware.md)
- [Backup, container, sicurezza e sonde](docs/extras.md)

Nel file di configurazione `mounts`, `devices` e `interfaces` sono gli elenchi **attesi** (es. `["/", "/data"]`, `["sda"]`, `["ens18"]`); senza una lista non si può dedurre se una rimozione è intenzionale. La chiave `required` indica quali fonti locali sono obbligatorie. Includi `smart` sui server dotati di dischi SMART, non sulle VM che non li espongono. I filtri Zabbix non modificano la raccolta locale: configura anche il collector per le eccezioni ai servizi. Su host senza un gateway intenzionalmente la componente rete può risultare penalizzata.

Il punteggio è un **indice diagnostico personalizzato**, non una probabilità di guasto. La diagnosi riporta il motivo di ogni voto sotto 100, es. `Risorse 60 (pressione I/O 34%)`. Le categorie senza sensori (hardware in una VM) non ricevono un voto: non valgono 100. Ogni categoria usa il suo indicatore peggiore e i pesi disponibili sono rinormalizzati: servizi 20, storage 20, kernel 15, risorse 15, rete 10, hardware 10, sicurezza 5, backup 5. Con un blocco rilevato (servizio critico assente, root read-only, dispositivo obbligatorio assente, SMART o pool KO) il risultato non supera 25; con una fonte obbligatoria mancante è N/D. La copertura indica il peso dei gruppi valutabili, non quanti sensori siano installati. Il calcolo è locale e separato dai trigger: un filtro sulle notifiche non modifica il punteggio. I widget possono mostrare l'ultimo dato noto quando la raccolta si interrompe: controlla sempre orario, stato agent e allarmi di freschezza.

Le temperature dipendono da hwmon/thermal e dai driver disponibili. La topologia CPU vista da una VM non identifica necessariamente i core dell'hypervisor. Lo storico log conserva per 30 giorni le selezioni ricevute, **non è un archivio integrale o garantito**: uno snapshot non letto prima del ciclo successivo può essere perso. Limitare accesso a log, inventario e cronologia. Le proiezioni lineari sono indicative, usano fino a 7 giorni di dati; la crescita usa fino a 24 ore, 7 giorni o 30 giorni disponibili. I limiti globali di housekeeping del server hanno precedenza.

## Aggiornamento, test e rimozione

Modifiche ai template: `src/build.py` genera i sei template a partire dalla copia esatta dell'allegato `src/linux-original.txt`. Il collector usa la libreria standard; per rigenerare e testare serve anche PyYAML.

```sh
python3 src/build.py
PYTHONPATH=agent python3 -m unittest discover -s tests
```

L’installazione crea il codice in `/usr/local/lib/zaick-linux/`, la configurazione in `/etc/zaick-linux/config.json`, gli snapshot in `/var/lib/zaick-linux/` e le unità in `/etc/systemd/system/`. I moduli opzionali possono anche scrivere in `/run/zaick-linux/`. Un aggiornamento conserva la configurazione esistente.

Per disinstallare dalla cartella del progetto: `sudo sh uninstall.sh`. Per rimuovere **anche configurazione e dati locali**: `sudo sh uninstall.sh --purge`. Nessuno dei due comandi cancella lo storico sul server Zabbix.

Template derivati da Linux by Zabbix agent 8.0-3 di Zabbix SIA, modificati per Zaick. Licenza GNU AGPL v3, vedi LICENSE. Il pacchetto non contiene binari Zabbix o credenziali.