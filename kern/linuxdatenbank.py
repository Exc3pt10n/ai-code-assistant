"""Datenbanken und PHP für das Wegwerf-Linux (kern/linux.py), ein eigenes, größeres Abbild auf Wunsch.

Alles kommt fertig aus den offiziellen Abbildern der Hersteller, die App liefert nichts davon mit: PostgreSQL mit den Schemas und
Erweiterungen von Supabase, GoTrue (Anmeldung), die Tabellen von storage-api, MariaDB und PHP. MariaDB und PHP bringen ihre
Bibliotheken in einen eigenen Ordner mit, damit sie sich nicht mit denen des Linux mischen."""
from __future__ import annotations

import json
import re
from pathlib import Path

ABBILD = "aica-linux-db:1"
PLATZ = 12 * 1024 ** 3                 # so viel muss zum Bauen frei sein, fertig sind es etwa 4 GB
LADEN = "1"                            # GB
FASSUNGEN = {"supabase": "17.6.1.136", "postgres": "17.6", "auth": "v2.199.0", "storage": "v1.98.7", "mariadb": "11.8", "php": "8.5"}
# „testdb“ und „docker“ sind kern/linuxdocker.py. Zum Schluss räumt „stop“ auf.
PROBE = "testdb supabase >/dev/null && testdb mariadb >/dev/null && php --version >/dev/null && testdb stop >/dev/null"
REGEL = ("\n- The Linux also has test databases: `testdb supabase` (PostgreSQL 17 with the auth and storage schemas and roles of Supabase), "
         "`testdb postgres` or `testdb mariadb` start a fresh one within seconds and print its address. psql, mysql and PHP 8.5 are installed. "
         "Project scripts that use `docker run` and `docker exec` for such a database work unchanged; there is no real Docker, so no `docker "
         "compose` and no other images. A database is not reachable from commands with internet=true, so install packages first, "
         "then start it. Run database and migration tests of the project there before you say they pass.")
FEHLT = re.compile(r"\b(psql|docker|mysql|mariadb|mysqld|postgres|php)\b[^\n]{0,20}(command )?not found|ECONNREFUSED[^\n]*:(5432|3306)|Can't connect to (local )?MySQL", re.I)
HINWEIS = ("[This Linux has no databases, no docker and no PHP. The user can add PostgreSQL with Supabase, MariaDB and PHP with one click under "
           "Settings › Workflow (German: Einstellungen › Arbeitsweise). If the task needs them, say so in your answer.]")
SKRIPT = Path(__file__).with_name("linuxdocker.py")

_MITNEHMEN = ("mkdir -p /aus/lib && for f in {dateien}; do ldd \"$f\"; done | grep -oE '=> /[^ ]+' | cut -c4- | sort -u "
              "| grep -vE '/(libc|libm|libpthread|libdl|librt|libresolv)\\.so' | xargs -I{{}} cp -L {{}} /aus/lib/")

_ABBILDER = """
FROM docker.io/library/mariadb:{mariadb} AS mariadb
RUN {mit_mariadb} \\
    && mkdir /aus/bin && cp /usr/sbin/mariadbd /usr/bin/mariadb /usr/bin/mariadb-dump /usr/bin/mariadb-admin /aus/bin/ \\
    && cp -r /usr/share/mariadb /aus/share \\
    && mariadb-install-db --no-defaults --user=mysql --datadir=/daten --auth-root-authentication-method=normal --skip-test-db >/dev/null

FROM docker.io/library/wordpress:php{php}-apache AS php
RUN {mit_php}

FROM docker.io/supabase/postgres:{supabase} AS supabase

FROM docker.io/supabase/gotrue:{auth} AS auth

FROM docker.io/supabase/storage-api:{storage} AS storage

FROM basis
USER root
COPY --from=mariadb /aus /opt/mariadb
COPY --from=mariadb /usr/lib/mysql/plugin /opt/mariadb/plugin
COPY --from=mariadb --chown=1000:1000 /daten /opt/aica-db/mariadb
COPY --from=php /aus/lib /opt/php/lib
COPY --from=php /usr/local/bin/php /opt/php/bin/php
COPY --from=php /usr/local/lib/php /usr/local/lib/php
COPY --from=php /usr/local/etc/php/conf.d /usr/local/etc/php/conf.d
COPY --from=supabase /nix /nix
COPY --from=supabase --chown=1000:1000 /etc/postgresql /etc/postgresql
COPY --from=supabase --chown=1000:1000 /etc/postgresql-custom /etc/postgresql-custom
COPY --from=supabase /docker-entrypoint-initdb.d /opt/aica-db/supabase-init
COPY --from=supabase /usr/lib/postgresql/bin/pgsodium_getkey.sh /usr/lib/postgresql/bin/pgsodium_getkey.sh
COPY --from=auth /usr/local/bin/auth /usr/local/bin/gotrue-auth
COPY --from=auth /usr/local/etc/auth/migrations /opt/aica-db/auth/migrations
COPY --from=storage /app/migrations/tenant /opt/aica-db/storage
COPY docker /usr/local/bin/docker
COPY fassungen.json /opt/aica-db/fassungen.json
COPY einrichten.sh /opt/aica-db/einrichten.sh
RUN bash /opt/aica-db/einrichten.sh root
USER 1000:1000
RUN bash /opt/aica-db/einrichten.sh nutzer
WORKDIR /projekt
"""

# Läuft beim Bauen, zuerst als root, dann als der Nutzer des Linux, dem die Datenbanken gehören
EINRICHTEN = r"""set -euo pipefail
if [ "$1" = root ]; then
    chmod 755 /usr/local/bin/docker && ln -s docker /usr/local/bin/testdb
    for p in mariadbd mariadb mariadb-dump mariadb-admin; do
        printf '#!/bin/sh\nexport LD_LIBRARY_PATH=/opt/mariadb/lib\nexec /opt/mariadb/bin/%s "$@"\n' "$p" > /usr/local/bin/$p
        chmod 755 /usr/local/bin/$p
    done
    # nur für den Server: ohne feste Pfade sucht er seine Meldungen und Erweiterungen in Ordnern, die es hier nicht gibt
    printf '#!/bin/sh\nexport LD_LIBRARY_PATH=/opt/mariadb/lib\nn=$1; shift\nexec /opt/mariadb/bin/mariadbd "$n" --lc-messages-dir=/opt/mariadb/share --character-sets-dir=/opt/mariadb/share/charsets --plugin-dir=/opt/mariadb/plugin "$@"\n' > /usr/local/bin/mariadbd
    ln -s mariadb /usr/local/bin/mysql && ln -s mariadb-dump /usr/local/bin/mysqldump && ln -s mariadb-admin /usr/local/bin/mysqladmin
    printf '#!/bin/sh\nLD_LIBRARY_PATH=/opt/php/lib exec /opt/php/bin/php "$@"\n' > /usr/local/bin/php
    chmod 755 /usr/local/bin/php
    printf 'mysqli.default_socket=/run/mysqld/mysqld.sock\npdo_mysql.default_socket=/run/mysqld/mysqld.sock\nmemory_limit=512M\n' > /usr/local/etc/php/conf.d/aica.ini
    for p in postgres psql initdb pg_ctl pg_dump pg_dumpall pg_restore pg_isready createdb dropdb createuser; do
        # kein Verweis: PostgreSQL sucht seine Dateien neben dem Pfad, unter dem es aufgerufen wurde
        printf '#!/bin/sh\nexec /nix/var/nix/profiles/default/bin/%s "$@"\n' "$p" > /usr/local/bin/$p
        chmod 755 /usr/local/bin/$p
    done
    install -d -o 1000 -g 1000 /var/lib/aica-db /run/mysqld /run/postgresql /var/run/postgresql /opt/aica-db/fertig
    mkdir -p /usr/share/postgresql && ln -sfn /nix/var/nix/profiles/default/share/postgresql/extension /usr/share/postgresql/extension
    printf 'local all all trust\nhost all all 127.0.0.1/32 trust\nhost all all ::1/128 trust\n' > /opt/aica-db/pg_hba.conf
    exit
fi
export LOCALE_ARCHIVE=/nix/var/nix/profiles/default/lib/locale/locale-archive LC_ALL=C.UTF-8
f=/opt/aica-db/fertig
initdb -D $f/supabase -U supabase_admin -A trust --allow-group-access --locale-provider=icu --encoding=UTF-8 --icu-locale=en_US.UTF-8 --no-sync >/dev/null
postgres -D $f/supabase -c config_file=/etc/postgresql/postgresql.conf -c data_directory=$f/supabase -c hba_file=/opt/aica-db/pg_hba.conf \
    -c listen_addresses=127.0.0.1 -c unix_socket_directories=/run/postgresql >/tmp/pg.log 2>&1 &
for _ in $(seq 100); do pg_isready -q -h /run/postgresql && break; sleep 0.2; done
POSTGRES_HOST=/run/postgresql POSTGRES_PASSWORD=postgres sh /opt/aica-db/supabase-init/migrate.sh >/tmp/init.log 2>&1 || { tail -20 /tmp/init.log /tmp/pg.log; exit 1; }
kill -INT %1; wait %1 || true
rm -f /tmp/*.log
mariadbd --no-defaults --version
php -r 'exit(extension_loaded("mysqli") && extension_loaded("intl") ? 0 : 1);'
"""


def containerfile(basis: str) -> str:
    """Hängt sich an das Containerfile des Linux an, statt es als Abbild zu holen: So baut es auch, wenn jenes noch fehlt."""
    vorne, letzte = basis.rsplit("\nFROM ", 1)
    kopf, rest = letzte.split("\n", 1)
    return f"{vorne}\nFROM {kopf} AS basis\n{rest}" + _ABBILDER.format(
        mit_mariadb=_MITNEHMEN.format(dateien="/usr/sbin/mariadbd /usr/bin/mariadb /usr/bin/mariadb-dump /usr/bin/mariadb-admin"),
        mit_php=_MITNEHMEN.format(dateien="/usr/local/bin/php /usr/local/lib/php/extensions/*/*.so"), **FASSUNGEN)


def zutaten(ordner: Path) -> None:
    """Was das Containerfile aus dem Ordner kopiert."""
    for name, text in (("docker", SKRIPT.read_text(encoding="utf-8")), ("fassungen.json", json.dumps(FASSUNGEN)), ("einrichten.sh", EINRICHTEN)):
        (ordner / name).write_text(text, encoding="utf-8", newline="\n")
