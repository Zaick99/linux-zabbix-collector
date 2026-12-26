# Testing · Zaick Linux 1.0.0

Isolated environment: Debian Linux, PostgreSQL 15, Zabbix 8.0 frontend and server, passive Agent 2 8.0.0. No access was made to the server or to the target machines.

## Result

- Both files were imported and reimported with the PHP frontend's `configuration.import` service, in the same database where the original Linux template is present. One test host per profile, both pointing at the same lab Linux VM.
- Read back from the database: one dashboard per profile, 16 pages and 184 widgets each. Zabbix validated the configuration of all 368 widgets through the frontend modules in view mode (`validate()`): no errors. The grid and references were checked too. This is not a pixel-by-pixel visual comparison.
- Per profile: 152 static items, 11 discovery rules, 114 item prototypes, 12 graphs and 20 graph prototypes. Some items are intermediate, with no history. The actual items change with the number of disks, interfaces and services.
- Two collections with reduced privileges: without access to the journal the score is N/A; with the supplementary journal group and enough samples it becomes available. On both hosts the following were recorded: CPU, RAM, filesystems, inodes, disk activity, PSI, processes, inventory, systemd state and journal, virtual GPU and health. 10 services were detected on the VM. Values that were missing at first for rates and projections were checked again after the first samples by asking for a new run of the calculated items. At the last reading, no item was in the unsupported state on the two hosts. This does not prove that the optional data is present: measurements that are not exposed are discarded.
- Template regeneration, the Python suite, shell syntax and the units (with `systemd-analyze verify`) were checked. The install script was not run on production machines. The timers were checked statically and the collector commands were run directly in the lab.

## Limits of the test

No physical SMART disk, advanced pool or real Docker in the VM. Their parsers have tests with sample data; no test result is distributed as real telemetry. RAM exhaustion, disk failures or long saturation were not provoked. The Homelab rule is checked in the configuration, not with a destructive load. 48 hours were not waited for: the window is configured, and the graphs fill from the moment collection starts. External actions and notifications are not part of the package.
