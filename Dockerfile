ARG POSTGRES_MAJOR=16
ARG PGAUDIT_BRANCH=REL_16_STABLE

FROM postgres:${POSTGRES_MAJOR}-bookworm AS pgaudit-build
ARG POSTGRES_MAJOR
ARG PGAUDIT_BRANCH

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        git \
        libkrb5-dev \
        "postgresql-server-dev-${POSTGRES_MAJOR}" \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch "${PGAUDIT_BRANCH}" https://github.com/pgaudit/pgaudit.git /tmp/pgaudit \
    && make -C /tmp/pgaudit USE_PGXS=1 PG_CONFIG="/usr/bin/pg_config" \
    && make -C /tmp/pgaudit USE_PGXS=1 PG_CONFIG="/usr/bin/pg_config" install \
    && mkdir -p /out/lib /out/extension \
    && cp "$(/usr/bin/pg_config --pkglibdir)/pgaudit.so" /out/lib/ \
    && cp "$(/usr/bin/pg_config --sharedir)/extension/pgaudit"* /out/extension/

FROM postgres:${POSTGRES_MAJOR}-bookworm

ARG POSTGRES_MAJOR
COPY --from=pgaudit-build /out/lib/ /usr/lib/postgresql/${POSTGRES_MAJOR}/lib/
COPY --from=pgaudit-build /out/extension/ /usr/share/postgresql/${POSTGRES_MAJOR}/extension/

RUN install -d -o postgres -g postgres /var/lib/postgresql/wal_archive
