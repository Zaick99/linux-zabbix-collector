# Hardware: dischi, GPU e pool

`agent/hardware.py` richiede Python ≥ 3.9 e solo la libreria standard. Il
collector `slow` lo chiama ogni cinque minuti come `zabbix`. Non servono
`sudo`, `system.run`, accesso ai dischi per l’agente o collegamenti di rete.
Per disattivarlo, impostare `"enable_hardware": false` nel file JSON esistente
`/etc/zaick-linux/config.json`. Il modulo non ricava dal file comandi, argomenti
né percorsi. **SMART è facoltativo e rimane vuoto senza uno snapshot valido.**

Verifica locale, come utente dell’agente, dalla directory che contiene `hardware.py`:

```sh
python3 -B -c 'import hardware, json; print(json.dumps(hardware.collect({}), indent=2))'
```

Il risultato include sempre `smart`, `gpu`, `pools` (liste), `gpu_count` (numero)
e `gpu_models` (stringa). Una lista vuota indica che non sono stati rilevati
oggetti: non dimostra che siano sani. Una metrica non disponibile **manca**;
non sostituirla con zero nei controlli Zabbix. Gli ID sono univoci per lista e
usano solo `[-a-zA-Z0-9._:+]`. I nomi di dispositivo, a differenza dei numeri
di serie, possono cambiare dopo un riavvio o una sostituzione.

## Raccolta senza privilegi

- **GPU**: `id` è l’indirizzo PCI, es. `0000:01:00.0`. `nvidia-smi` fornisce
  i dati NVIDIA, sysfs quelli AMD (`gpu_busy_percent`, VRAM, `temp1_input`).
  Per gli altri controller video PCI il modulo usa `lspci` se presente, altrimenti
  il nome esposto dal kernel o gli ID del produttore e del dispositivo. Anche
  display virtuali e controller di gestione possono apparire nell’inventario.
  `model`, `temp` (°C), `util` (%), `vram` e `used` (byte), `pused` (% della
  VRAM) dipendono dal driver. La `vram` complessiva compare solo se la capacità
  è nota per **tutte** le GPU e ne è presente almeno una.
- **Pool**: `id` include `kind`; `state` descrive lo stato, `ok` vale 1 per uno
  stato considerato regolare, 0 per un problema rilevato. `pused`, `metadata` e
  `progress` sono percentuali. `errors` ha un significato diverso per ciascun
  tipo: valutarlo separatamente da `ok`. `detail` riporta i dati tecnici.

| Tipo e ID | Fonti e interpretazione |
| --- | --- |
| `md:md0` | `/sys/block/md*/md`: stato dell’array, livello, membri, dischi mancanti, operazione, velocità e avanzamento della sincronizzazione. Degradato o inattivo → `ok=0`; `errors` è `mismatch_cnt`, non un conteggio di dischi guasti. Nessuna percentuale di riempimento del filesystem. |
| `zfs:tank` | `zpool list` e `zpool status -p`: allocato/dimensione, salute, scrub o resilver con avanzamento e tempo se disponibili. `errors` somma READ/WRITE/CKSUM della riga del pool, senza sommare di nuovo i vdev. Stato diverso da ONLINE o errori dati permanenti → `ok=0`. Solo pool importati. |
| `btrfs:<UUID>` | `/sys/fs/btrfs`: una voce per filesystem con statistiche di allocazione. `pused` stima i byte fisici usati (dati, metadati e sistema, incluse copie) rispetto alla capacità dei dispositivi; non equivale a `df`, specie con partizioni parzialmente utilizzate o profili misti. `metadata` è la quota usata dei blocchi logici di metadati allocati. `errors` somma i contatori persistenti dei dispositivi se completi. Dispositivi mancanti, errori o errori non correggibili nell’ultimo scrub → `ok=0`. Se leggibile, `/var/lib/btrfs/scrub.status.<UUID>` v1 descrive l’ultimo scrub registrato: `incomplete` non prova che sia ancora in esecuzione. |
| `lvm:vg:lv` | `lvs --reportformat json`: thin pool, cache, cache pool, mirror e RAID visibili, non singoli LV lineari o thin. Percentuali dati/metadati e copia, sincronizzazione e mismatch RAID se esposti. LV inattivo, flag di salute anomalo o thin pool pieno → `ok=0`. |

Gli strumenti esterni sono opzionali. Il limite è 1,5 s per comando, con un
budget complessivo di 5 s per i processi esterni della raccolta ordinaria.
Il limite non copre letture bloccate nel kernel. Strumenti assenti, opzioni
non supportate, permessi insufficienti o timeout possono dare risultati
parziali. Nessun comando avvia scrub, ricostruzioni o test SMART.

## Snapshot privilegiato opzionale

Non è installato né attivato automaticamente. Se serve, usare il runner
separato `hardware.py --snapshot` con `smartctl` dotato di output JSON
(smartmontools); raccoglie anche ZFS e LVM se gli strumenti sono presenti.
Il runner non accetta altri argomenti. L’agente non richiama il runner né
`smartctl`. Il timer non raccoglie dati GPU e non modifica il sistema di storage.

Lo snapshot è un oggetto JSON UTF-8 con le liste normalizzate `smart` e `pools`.
È possibile produrlo anche con un servizio locale fidato rispettando lo stesso
schema, non con l’output grezzo di `smartctl`. Il percorso è fisso:
`/run/zaick-linux/hardware.json`. Directory e file devono appartenere a root,
non essere link e non essere scrivibili da gruppo o altri. Il lettore ignora
file non regolari, maggiori di 1 MiB, più vecchi di 900 s o con data futura
oltre 30 s. La pubblicazione usa un file temporaneo nella stessa directory e
`os.replace`. A parità di ID prevale il record del pool raccolto direttamente.
Un ID ripetuto nello snapshot viene contato una volta sola.

**SMART**: il runner legge da `/sys/block` solo i dischi `sd[a-z]+` di tipo
SCSI 0 e il primo namespace in ordine lessicografico per ciascun `nvmeX`.
Sono esclusi partizioni, loop, device mapper, array md e controller RAID che
richiedono opzioni specifiche. `-n standby` per i dischi `sd*` limita i
risvegli, ma alcuni bridge USB o controller possono comunque svegliare un
disco. I dischi in standby o senza misure utili possono mancare. Il runner
limita ogni comando a 5 s e l’insieme dei comandi a 110 s; con molti dischi
lenti gli ultimi potrebbero non essere interrogati.

- `id` (es. `sda`), `model`, `kind` (`HDD`, `SSD` o `NVMe` quando identificabile).
- `ok`: 1 se SMART ha restituito un esito positivo, 0 se negativo; non viene
  dedotto dal solo codice di uscita. `temp` in °C, `hours` in ore, `powercycles`
  in cicli di alimentazione.
- `reallocated`, `pending`, `uncorrectable`, `crc`: valori grezzi ATA degli
  attributi 5, 197, 198 e 199. Verificarne la semantica per il modello usato.
- `wear`: percentuale di vita consumata riportata dal dispositivo (può superare
  100). Per SSD con `Media_Wearout_Indicator`, in assenza della percentuale
  esplicita, è una stima pari a 100 meno il valore normalizzato.
- NVMe: `spare` (% di riserva), `critical` (maschera di avviso), `media_errors`
  ed `unsafe` (errori dei supporti e arresti non sicuri).

### Attivazione manuale su systemd

Verificare il percorso di Python, l’esistenza del gruppo `zabbix` e la proprietà
root del modulo e delle directory che lo contengono: **nessun utente non
privilegiato deve poterli modificare**. Riservare `/run/zaick-linux` a dati
pubblicati da root; non usarla come cache scrivibile dall’agente. Salvare i
due esempi seguenti come file di root nella directory `/etc/systemd/system/`.

`zaick-linux-hardware.service`:

```ini
[Unit]
Description=Zaick Linux - snapshot SMART e pool

[Service]
Type=oneshot
User=root
Group=zabbix
UMask=0027
RuntimeDirectory=zaick-linux
RuntimeDirectoryMode=0750
RuntimeDirectoryPreserve=yes
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/zaick-linux/hardware.py --snapshot
TimeoutStartSec=130s
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=full
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_NETLINK
```

`zaick-linux-hardware.timer`:

```ini
[Unit]
Description=Zaick Linux - aggiorna hardware ogni cinque minuti

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
AccuracySec=15s
Unit=zaick-linux-hardware.service

[Install]
WantedBy=timers.target
```

Da una shell di amministrazione, **solo se si vuole il timer**:

```sh
systemctl daemon-reload
systemctl start zaick-linux-hardware.service
stat -c '%U:%G %a %n' /run/zaick-linux /run/zaick-linux/hardware.json
systemctl enable --now zaick-linux-hardware.timer
```

Attesi `root:zabbix` e permessi `750` sulla directory, `640` sul file. Ripetere
la verifica del collector come `zabbix`. In caso di problemi controllare
`journalctl -u zaick-linux-hardware.service` e l’accesso agli strumenti. Un
file vuoto di misure è possibile anche con servizio riuscito. Per disattivare:
`systemctl disable --now zaick-linux-hardware.timer`; lo snapshot residuo
scade da solo. Disabilitare il modulo nel collector non arresta il timer.

### Test senza hardware dedicato

Dalla radice del progetto, senza privilegi e senza dipendenze Python esterne:

```sh
python3 -B -m unittest discover -s tests -p test_hardware.py -v
```

I test usano dati di prova locali e simulano i programmi esterni; non leggono
né modificano i dischi dell’host e non installano unità.

### smartd

Se `install.sh --with-hardware` installa `smartmontools`, spegne il demone `smartd` che il pacchetto avvia da solo:
senza un programma di posta prova a mandare email a root e scrive nel journal errori critici («Your system does not have /usr/bin/mail»).
I controlli SMART li fa il timer `zaick-linux-hardware`. Se `smartd` era già installato prima, resta com'è.
Per riattivarlo: `systemctl enable --now smartmontools`.
