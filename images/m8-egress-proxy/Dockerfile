FROM docker.io/library/ubuntu@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd

ARG SQUID_VERSION=7.7-0ubuntu0.26.04.2

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && apt-get install --no-install-recommends -y "squid=${SQUID_VERSION}" \
    && rm -f /usr/bin/pebble \
    && rm -rf /var/lib/apt/lists/*

USER 13:13
WORKDIR /tmp

ENTRYPOINT ["/usr/sbin/squid"]
CMD ["-N", "-f", "/etc/squid/squid.conf"]
